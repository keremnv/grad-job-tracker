#!/usr/bin/env python3
"""Run the existing collector/backup; emit counts and exit status, never raw errors/notes."""
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import time


OPERATIONS = ('collect', 'backup', 'discover-refresh', 'discover-probe', 'auto-stage', 'auto-validate', 'auto-activate',
              'auto-deactivation-report')
# Condition workers run without network access. Their reporter unit publishes the outcome that systemd
# recorded, so a crash, timeout or memory kill is reported as well.
WORKERS = {'jobwatch-conditions.service': 'conditions', 'jobwatch-workday-conditions.service': 'workday-conditions'}
# Internal reason/status codes only (never provider text): lowercase identifiers.
CODE = re.compile(r'[a-z][a-z0-9_]{0,63}')


def _code_counts(value):
    """Allowlist a {reason_code: count} mapping, dropping anything that is not a plain code."""
    if not isinstance(value, dict):
        return None
    out = {k: v for k, v in value.items()
           if isinstance(k, str) and CODE.fullmatch(k) and isinstance(v, int) and not isinstance(v, bool)}
    return out


def _numbers(value, keys):
    if not isinstance(value, dict):
        return None
    out = {}
    for k in keys:
        v = value.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = v
    return out


def _reason(row):
    value = row['error'].get('reason') if isinstance(row.get('error'), dict) else None
    return {'reason': value} if isinstance(value, str) and CODE.fullmatch(value) else {}


CAPACITY_KEYS = ('monitored_boards', 'max_monitored_boards', 'monitored_boards_utilisation_pct',
                 'listed_postings', 'max_total_listed_postings', 'listed_postings_utilisation_pct')


def _child_usage():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime, usage.ru_maxrss


def run(operation, *, config_path=Path('/etc/jobwatch/aws.json'), run_command=subprocess.run):
    config = json.loads(config_path.read_text())
    release = Path(__file__).resolve().parents[3]
    if operation == 'collect':
        command = [sys.executable, '-m', 'jobwatch.postgres.operations', 'scan',
                   '--actor', 'scheduled:systemd', '--format', 'json']
        source = os.environ.get('JOBWATCH_CAPTURE_GREENHOUSE_SOURCE_ID')
        if source is not None:
            if not re.fullmatch(r'[1-9][0-9]{0,17}', source):
                raise ValueError('Expected one explicit Greenhouse source ID')
            command.extend(['--capture-greenhouse', source])
    elif operation == 'backup':
        command = [sys.executable, str(release / 'infra/aws/scripts/database_backup.py'), 'backup', '--upload',
                   '--receipt', '/var/lib/jobwatch-backup/latest.json']
    elif operation == 'discover-refresh':
        command = [sys.executable, '-m', 'jobwatch.postgres.directory_discovery',
                   '--refresh-only', '--providers', 'greenhouse,ashby,lever', '--max-requests', '10']
    elif operation == 'discover-probe':
        command = [sys.executable, '-m', 'jobwatch.postgres.directory_discovery',
                   '--no-refresh', '--providers', 'greenhouse,ashby,lever',
                   '--scheduler', 'prioritized', '--exploration-ratio', '0.90',
                   '--max-boards', '100', '--max-requests', '220', '--max-bytes', '33554432',
                   '--verify-limit', '15', '--delay', '0.35',
                   '--auto-steady-state', '--steady-state-max-boards', '20',
                   '--steady-state-exploration-ratio', '0.40']
    elif operation == 'auto-stage':
        command = [sys.executable, '-m', 'jobwatch.postgres.auto_activation', '--phase', 'stage', '--apply']
    elif operation == 'auto-validate':
        command = [sys.executable, '-m', 'jobwatch.postgres.auto_activation', '--phase', 'validate']
    elif operation == 'auto-activate':
        command = [sys.executable, '-m', 'jobwatch.postgres.auto_activation', '--phase', 'activate', '--apply']
    elif operation == 'auto-deactivation-report':
        # Read-only by construction: never `--apply`; the phase itself refuses --apply.
        command = [sys.executable, '-m', 'jobwatch.postgres.auto_activation', '--phase', 'deactivation-report']
    else:
        raise ValueError(f'Unsupported operation: {operation!r}')
    started = time.monotonic()
    cpu_before, _ = _child_usage()
    result = run_command(command, capture_output=True, text=True, timeout=2600)
    cpu_after, max_rss_kb = _child_usage()
    # The collector's exit code is authoritative; a logging error never masks a collection error.
    summary = {'operation': operation, 'exit_code': result.returncode,
               'elapsed_seconds': round(time.monotonic()-started),
               # Resource evidence for capacity decisions (Linux ru_maxrss is KiB; peak across children).
               'child_cpu_seconds': round(max(cpu_after - cpu_before, 0.0), 2),
               'child_max_rss_kb': int(max_rss_kb)}
    if operation == 'collect':
        try:
            data = json.loads(result.stdout)
            # Deliberately allowlist counters. No source text, DSN, owner notes or exception strings.
            for field in ('counts', 'selected_sources', 'positive_only', 'absence_safe', 'admitted_agent_vacancies', 'request_attempts'):
                value = data.get(field)
                if isinstance(value, int) or (isinstance(value, dict) and all(isinstance(v, int) for v in value.values())):
                    summary[field] = value
            reasons = _code_counts(data.get('failure_reasons'))
            if reasons:
                summary['failure_reasons'] = reasons
            summary['sources'] = [
                {**{k: row.get(k) for k in ('source_id', 'status', 'vacancies', 'coverage')}, **_reason(row),
                 **_numbers(row, ('request_attempts', 'captured_bytes', 'failed_days'))}
                for row in data.get('sources', [])[:1000]]
        except (ValueError, TypeError):
            summary['summary_available'] = False
    elif operation in ('discover-refresh', 'discover-probe'):
        try:
            data = json.loads(result.stdout)
            for field in ('boards_probed', 'unique_boards_newly_probed', 'unique_employers_with_uk_relevant',
                          'conditional_304_hits', 'total_directory_boards', 'unprobed_remaining',
                          'effective_max_boards', 'candidates_inserted', 'candidates_updated',
                          'priority_vacancies', 'review_vacancies', 'requests_made', 'bytes_read',
                          'identity_rate_limited', 'rate_limit_events', 'retry_after_waits', 'truncated_pages'):
                value = data.get(field)
                if isinstance(value, int) and not isinstance(value, bool):
                    summary[field] = value
            for field in ('status_counts', 'identity_checks', 'selection_reasons', 'provider_probes', 'rate_limited_providers'):
                value = data.get(field)
                if isinstance(value, dict) and all(isinstance(k, str) and isinstance(v, int) for k, v in value.items()):
                    summary[field] = value
            if data.get('scheduler') in ('prioritized', 'fifo'):
                summary['scheduler'] = data.get('scheduler')
            if data.get('discovery_phase') in ('backfill', 'steady_state'):
                summary['discovery_phase'] = data.get('discovery_phase')
            if isinstance(data.get('locked_by_concurrent_run'), bool):
                summary['locked_by_concurrent_run'] = data.get('locked_by_concurrent_run')
            if data.get('halted_reason') in (None, 'max_requests_reached', 'max_bytes_reached', 'rate_limited_429', 'locked_by_concurrent_run'):
                summary['halted_reason'] = data.get('halted_reason')
            dirs = data.get('directories')
            if isinstance(dirs, dict):
                summary['directories'] = {
                    str(prov): {k: v for k, v in stats.items() if k in ('total', 'inserted', 'updated', 'already_registered', 'unknown_boards', 'skipped_invalid') and isinstance(v, int)}
                    for prov, stats in dirs.items() if isinstance(stats, dict)
                }
        except (ValueError, TypeError):
            summary['summary_available'] = False
    elif operation in ('auto-stage', 'auto-validate', 'auto-activate', 'auto-deactivation-report'):
        try:
            data = json.loads(result.stdout)
            for field in ('evaluated', 'checked', 'skipped_exhausted'):
                if isinstance(data.get(field), int) and not isinstance(data.get(field), bool):
                    summary[field] = data[field]
            for list_field in ('eligible', 'staged', 'validated', 'failed', 'activated', 'deferred',
                               'validation_exhausted', 'flagged', 'paused', 'identity_attention'):
                if isinstance(data.get(list_field), list):
                    summary[list_field + '_count'] = len(data[list_field])
            for field in ('deferral_reasons', 'failure_statuses', 'flag_reasons', 'candidate_states'):
                counts = _code_counts(data.get(field))
                if counts is not None:
                    summary[field] = counts
            capacity = _numbers(data.get('capacity'), CAPACITY_KEYS)
            if capacity:
                summary['capacity'] = capacity
            if isinstance(data.get('dry_run'), bool):
                summary['dry_run'] = data['dry_run']
            if isinstance(data.get('locked_by_concurrent_run'), bool):
                summary['locked_by_concurrent_run'] = data['locked_by_concurrent_run']
        except (ValueError, TypeError):
            summary['summary_available'] = False
    publish(summary, config, run_command=run_command)
    return result.returncode


def worker_result(environ, *, config_path=Path('/etc/jobwatch/aws.json'), run_command=subprocess.run):
    """Publish one finished worker's exit status. Success needs systemd's explicit success result."""
    operation = WORKERS.get(environ.get('MONITOR_UNIT'))
    if operation is None:
        raise ValueError('Expected a finished condition worker')
    result = environ.get('MONITOR_SERVICE_RESULT', '')
    status = environ.get('MONITOR_EXIT_STATUS', '')  # a signal name when the worker was killed
    if result == 'success' and status == '0':
        code = 0
    else:
        code = int(status) if re.fullmatch(r'[1-9][0-9]{0,2}', status) else 1
    summary = {'operation': operation, 'exit_code': code,
               'service_result': result if re.fullmatch(r'[a-z][a-z-]{0,31}', result) else 'unknown'}
    # A lost success would look like a missed run, so make failed delivery visible on the reporter too.
    return 0 if publish(summary, json.loads(config_path.read_text()), run_command=run_command) else 1


def publish(summary, config, *, run_command=subprocess.run):
    """Publish an already allowlisted summary to the existing restricted log stream."""
    message = json.dumps(summary, sort_keys=True)
    print(message, flush=True)
    try:
        logged = run_command(['aws', 'logs', 'put-log-events', '--region', config['region'],
                              '--log-group-name', config['log_group'], '--log-stream-name', config['log_stream'],
                              '--log-events', json.dumps([{'timestamp': int(time.time()*1000), 'message': message}])],
                             capture_output=True, text=True, timeout=30)
        if logged.returncode == 0:
            return True
    except (OSError, subprocess.SubprocessError):
        pass
    print('Operational log delivery failed; inspect local journal', file=sys.stderr)
    return False


if __name__ == '__main__':
    try:
        if sys.argv[1:] == ['worker-result']:
            raise SystemExit(worker_result(os.environ))
        if len(sys.argv) != 2 or sys.argv[1] not in OPERATIONS:
            raise ValueError('Expected one of: ' + ', '.join(OPERATIONS))
        raise SystemExit(run(sys.argv[1]))
    except (OSError, ValueError, subprocess.SubprocessError):
        # Do not expose command environment, libpq or AWS error messages.
        print('Operation failed before a confirmed result; inspect database run state', file=sys.stderr)
        raise SystemExit(2)
