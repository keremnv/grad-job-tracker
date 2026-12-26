"""Offline M0 hardening tests: host-scoped 429s, Retry-After, dry-run guarantees, allowlisted telemetry."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from email.message import Message
from email.utils import format_datetime
import io
import json
from pathlib import Path
import shlex
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from jobwatch.discovery import directory_discovery as dd
from jobwatch.postgres import auto_activation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'infra/aws/scripts'))
import run_operation  # noqa: E402


def http_429(url, retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers['Retry-After'] = retry_after
    return HTTPError(url, 429, 'Too Many Requests', headers, None)


class RetryAfterTests(unittest.TestCase):
    def test_parses_seconds_dates_and_rejects_garbage(self):
        self.assertEqual(dd.parse_retry_after('7'), 7.0)
        self.assertEqual(dd.parse_retry_after(' 0 '), 0.0)
        self.assertEqual(dd.parse_retry_after(str(10 ** 9)), dd.MAX_RETRY_AFTER_S)
        now = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
        self.assertAlmostEqual(dd.parse_retry_after(format_datetime(now + timedelta(seconds=90), usegmt=True), now=now), 90.0)
        self.assertEqual(dd.parse_retry_after(format_datetime(now - timedelta(hours=1), usegmt=True), now=now), 0.0)
        for bad in (None, '', 'soon', '-5', '1.5'):
            self.assertIsNone(dd.parse_retry_after(bad))

    def test_http_layer_raises_with_host_and_retry_after(self):
        url = 'https://api.lever.co/v0/postings/acme?mode=json'
        with patch.object(dd, 'urlopen', side_effect=http_429(url, '12')):
            with self.assertRaises(dd.DiscoveryRateLimitError) as ctx:
                dd.default_http_get(url)
        self.assertEqual(ctx.exception.host, 'api.lever.co')
        self.assertEqual(ctx.exception.retry_after, 12.0)
        with patch.object(dd, 'urlopen', side_effect=http_429(url)):
            with self.assertRaises(dd.DiscoveryRateLimitError) as ctx:
                dd._http_get_conditional(url, if_none_match='"x"')
        self.assertIsNone(ctx.exception.retry_after)

    def test_stub_transport_429_is_attributed_to_the_probed_host(self):
        def stub(url, **kwargs):
            return 429, b'', url
        with self.assertRaises(dd.DiscoveryRateLimitError) as ctx:
            dd.probe_ats_board('ashby', 'acme', get_bytes=stub)
        self.assertEqual(ctx.exception.host, 'api.ashbyhq.com')
        with self.assertRaises(dd.DiscoveryRateLimitError) as ctx:
            dd.verify_board_identity('greenhouse', 'acme', hosted_website='https://www.acme.example/', get_bytes=stub)
        self.assertEqual(ctx.exception.host, 'www.acme.example')

    def test_lever_page_cap_is_reported(self):
        jobs = [{'id': f'id-{i}', 'text': f'Role {i}', 'categories': {'location': 'Berlin'}, 'hostedUrl': f'https://jobs.lever.co/acme/id-{i}'}
                for i in range(100)]
        probe = dd.probe_ats_board('lever', 'acme', get_bytes=lambda url, **kw: (200, json.dumps(jobs).encode(), url))
        self.assertTrue(probe.truncated_lever_page)
        self.assertEqual(probe.total_vacancies, 100)


class DeactivationDryRunTests(unittest.TestCase):
    def test_report_phase_refuses_apply_and_deactivate_requires_it(self):
        for argv in (['--phase', 'deactivation-report', '--apply'], ['--phase', 'deactivate']):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
                auto_activation.main(argv)
            self.assertEqual(ctx.exception.code, 2)

    def test_scheduled_report_never_applies(self):
        with TemporaryDirectory() as d:
            config = Path(d) / 'aws.json'
            config.write_text(json.dumps({'region': 'eu-north-1', 'log_group': 'g', 'log_stream': 's'}))
            seen = []

            def run(args, **kwargs):
                seen.append(args)
                if args[0] == 'aws':
                    return SimpleNamespace(returncode=0, stdout='', stderr='')
                payload = {'phase': 'deactivation-report', 'dry_run': True, 'flagged': [{'source_id': 1}], 'paused': [],
                           'flag_reasons': {'consecutive_collection_failures': 1, 'Bad Key https://x': 3},
                           'capacity': {'monitored_boards': 37, 'max_monitored_boards': 60, 'monitored_boards_utilisation_pct': 61.7,
                                        'listed_postings': 2854, 'secret': 'x'}}
                return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr='')
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(run_operation.run('auto-deactivation-report', config_path=config, run_command=run), 0)
            command = seen[0]
            self.assertIn('deactivation-report', command)
            self.assertNotIn('--apply', command)
            summary = json.loads(out.getvalue())
            self.assertTrue(summary['dry_run'])
            self.assertEqual(summary['flagged_count'], 1)
            self.assertEqual(summary['flag_reasons'], {'consecutive_collection_failures': 1})
            self.assertEqual(summary['capacity']['max_monitored_boards'], 60)
            self.assertNotIn('secret', summary['capacity'])
            self.assertIn('child_cpu_seconds', summary)
            self.assertIn('child_max_rss_kb', summary)

    def test_report_unit_uses_collector_role_and_has_a_timer(self):
        unit = (ROOT / 'infra/aws/systemd/jobwatch-auto-deactivation-report.service').read_text()
        line = next(v for v in unit.splitlines() if v.startswith('Environment=') and 'JOBWATCH_DATABASE_URL' in v)
        assignments = dict(v.split('=', 1) for v in shlex.split(line[len('Environment='):]))
        self.assertEqual(assignments['JOBWATCH_DATABASE_URL'], 'host=/run/jobwatch-postgresql dbname=jobwatch user=jobwatch_collector')
        self.assertIn('auto-deactivation-report', unit)
        self.assertNotIn('--apply', unit)
        timer = (ROOT / 'infra/aws/systemd/jobwatch-auto-deactivation-report.timer').read_text()
        self.assertIn('Unit=jobwatch-auto-deactivation-report.service', timer)


class TelemetryAllowlistTests(unittest.TestCase):
    def _summary(self, operation, payload):
        with TemporaryDirectory() as d:
            config = Path(d) / 'aws.json'
            config.write_text(json.dumps({'region': 'eu-north-1', 'log_group': 'g', 'log_stream': 's'}))

            def run(args, **kwargs):
                if args[0] == 'aws':
                    return SimpleNamespace(returncode=0, stdout='', stderr='')
                return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr='')
            out = io.StringIO()
            with redirect_stdout(out):
                run_operation.run(operation, config_path=config, run_command=run)
            return json.loads(out.getvalue())

    def test_stage_reports_rejection_reasons_and_capacity(self):
        summary = self._summary('auto-stage', {
            'evaluated': 43, 'eligible': [], 'staged': [], 'deferred': [{'board_key': 'x', 'reasons': ['a']}] * 43,
            'validation_exhausted': ['lever:big'], 'candidate_states': {'pending': 0, 'retryable': 1, 'exhausted': 1},
            'deferral_reasons': {'identity_not_verified_official': 42, 'unreviewed_custom_url_host': 6, 'evil<script>': 1},
            'capacity': {'monitored_boards': 37, 'max_monitored_boards': 60, 'listed_postings': 2854,
                         'max_total_listed_postings': 6000, 'listed_postings_utilisation_pct': 47.6}})
        self.assertEqual(summary['deferral_reasons'], {'identity_not_verified_official': 42, 'unreviewed_custom_url_host': 6})
        self.assertEqual(summary['validation_exhausted_count'], 1)
        self.assertEqual(summary['candidate_states'], {'pending': 0, 'retryable': 1, 'exhausted': 1})
        self.assertEqual(summary['capacity']['listed_postings_utilisation_pct'], 47.6)

    def test_daily_report_counts_sources_whose_identity_is_contradicted(self):
        found = [{'source_id': 7, 'board_key': 'ashby:private-name', 'reasons': ['conflicting_registration_reviews']}]
        summary = self._summary('auto-deactivation-report', {'flagged': [], 'identity_attention': found})
        self.assertEqual(summary['identity_attention_count'], 1)
        self.assertNotIn('private-name', json.dumps(summary))  # the names stay in the report itself

    def test_probe_reports_rate_limit_scope(self):
        summary = self._summary('discover-probe', {
            'boards_probed': 70, 'rate_limit_events': 2, 'retry_after_waits': 1, 'identity_rate_limited': 1,
            'truncated_pages': 3, 'rate_limited_providers': {'lever': 19}, 'halted_reason': None})
        self.assertEqual(summary['rate_limited_providers'], {'lever': 19})
        self.assertEqual(summary['identity_rate_limited'], 1)
        self.assertEqual(summary['truncated_pages'], 3)


if __name__ == '__main__':
    unittest.main()
