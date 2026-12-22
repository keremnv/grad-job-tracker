"""M4 pair-experiment controls on synthetic records. No database, network or model."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ER = Path(__file__).parents[1] / 'docs' / 'ontology' / 'm4' / 'er'
AVAILABLE = all(importlib.util.find_spec(x) for x in ('hamilton', 'cassis', 'bs4', 'yaml', 'httpx', 'psycopg'))
if AVAILABLE:
    sys.path.insert(0, str(ER))
    import adjudicate
    import arms
    import dataset
    import labels as L
    sys.path.remove(str(ER))
    from jobwatch.analysis.common import AnalysisError, digest
    from jobwatch.resolution import matching

TEXT = 'Build reliable engineering systems with a friendly team in the city. ' * 12


def row(i, **c):
    native = {'requisition': str(i), 'job': str(i), 'created': f'2026-10-0{i}', 'unit': 'Eng', 'contract': None, **c.pop('native', {})}
    return {'version': str(i), 'key': f'greenhouse:x:{i}', 'provider': 'greenhouse', 'board': 'greenhouse:x', 'company': 'Example', 'employer': 'example',
            'agency': False, 'title': 'Graduate Software Engineer', 'location': 'Leeds', 'runs': ['r'], 'first_seen': '2026-10-01', 'last_seen': '2026-10-09',
            'missing': False, 'current': True, 'text': 'h', 'at': '2026-10-01T00:00:00+00:00', 'epoch': i, 'native': native, **c}


def record(i, **c):
    return {'version': str(i), 'key': f'greenhouse:x:{i}', 'cross_site_key': '', 'company': 'Example', 'title': 'Graduate Software Engineer', 'location': 'Leeds',
            'url': f'https://example.org/{i}', 'application_url': '', 'description': TEXT, 'description_truncated': False, 'origin': 'collector',
            'evidence_digest': digest(i), 'artifacts': [], **c}


def pair(a, b, split='development'):
    return {'left': str(a), 'right': str(b), 'split': split}


def ref(a, b, label, **c):
    return {'left': str(a), 'right': str(b), 'relation': 'opportunity', 'label': label, **c}


def answer(q, same, different):
    return {'status': 'ok', 'request_digest': digest(q), 'model': q['model'], 'scores': {'same': same, 'different': different}}


@unittest.skipUnless(AVAILABLE, 'Install .[analysis,acquisition,postgres]')
class LabelTests(unittest.TestCase):
    def test_identifiers_alone_decide_nothing(self):
        shared = {'requisition': '7', 'job': '7'}
        self.assertEqual(L.label(row(1, native=shared), row(2, native=shared, title='Graduate Physicist'))['label'], 'unresolved')
        self.assertEqual(L.label(row(1), row(2))['label'], 'unresolved')                      # Different ids, same advert.
        self.assertEqual(L.label(row(1, native=shared), row(2, native=shared))['label'], 'same')

    def test_same_key_needs_an_unchanged_creation_record(self):
        old = row(1)
        self.assertEqual(L.label(old, {**old, 'version': '9'})['label'], 'same')
        self.assertEqual(L.label(old, {**old, 'version': '9', 'native': {**old['native'], 'created': 'later'}})['label'], 'unresolved')
        self.assertEqual(L.label(old, {**old, 'version': '9', 'native': dict.fromkeys(old['native'])})['label'], 'unresolved')

    def test_intake_conflict_beats_a_shared_key(self):
        a = row(1, title='Graduate Engineer (2026 start)')
        self.assertEqual(L.label(a, {**a, 'version': '2', 'title': 'Graduate Engineer (2027 start)'})['label'], 'different')
        self.assertEqual(L.label(a, row(2, title='Graduate Engineer (2026 or 2027 start)'))['label'], 'unresolved')

    def test_relocated_listing_and_placeholder_identifiers_are_not_evidence(self):
        a = row(1, location='Toronto, Canada')
        self.assertEqual(L.label(a, {**a, 'version': '9', 'location': 'Remote US'})['rule'], 'same_key_relocated')
        self.assertEqual(L.label(a, {**a, 'version': '9', 'location': 'Toronto'})['label'], 'same')
        rows = [row(i, native={'requisition': 'See Opening ID'}) for i in range(1, 13)]
        dataset.drop_placeholders(rows)
        self.assertEqual({r['native']['requisition'] for r in rows}, {None})
        self.assertEqual(rows[0]['native']['job'], '1')

    def test_location_variants_stay_unresolved(self):
        shared = {'requisition': None, 'job': None}
        self.assertEqual(L.label(row(1, native=shared), row(2, native=shared, location='York'))['rule'], 'location_variant_definition_gap')
        self.assertEqual(L.places('Madrid, Barcelona'), L.places('Barcelona, Madrid'))


@unittest.skipUnless(AVAILABLE, 'Install .[analysis,acquisition,postgres]')
class ArmTests(unittest.TestCase):
    def setUp(self):
        self.records = [record(1), record(2), record(3, title='Chef', description='Cook seasonal food for hungry guests. ' * 20, location='Paris'),
                        record(4, key='greenhouse:x:1')]
        self.frozen = arms.freeze(self.records, [pair(1, 2), pair(1, 3, 'employer'), pair(1, 4)])

    def test_freeze_detects_changed_evidence_and_pairs(self):
        with self.assertRaises(AnalysisError):
            arms.check(self.frozen, [record(1, title='Edited'), *self.records[1:]])
        with self.assertRaises(AnalysisError):
            arms.check({**self.frozen, 'pairs': self.frozen['pairs'][:1]}, self.records)
        with self.assertRaises(AnalysisError):
            arms.freeze(self.records, [pair(1, 2), pair(2, 1)])

    def test_one_receipt_serves_both_model_arms(self):
        calls = []
        def provider(q):
            calls.append(q)
            return answer(q, .97, .01)
        r = arms.run(self.frozen, self.records, arms.B_DEFAULT, provider=provider)
        self.assertEqual(len(calls), 3)
        by = {tuple(x['pair'][:2]): x['verdicts'] for x in r['rows']}
        self.assertEqual(by[('1', '4')]['rules'], 'same')
        self.assertEqual(by[('1', '2')], {'rules': 'unresolved', 'similarity': 'same', 'jev_all': 'same', 'rules_jev': 'same'})
        self.assertEqual(by[('1', '3')]['similarity'], 'different')

    def test_rule_decision_overrides_jev_only_in_the_combined_arm(self):
        r = arms.run(self.frozen, self.records, arms.B_DEFAULT, provider=lambda q: answer(q, .01, .97))
        v = next(x['verdicts'] for x in r['rows'] if x['pair'][:2] == ['1', '4'])
        self.assertEqual((v['jev_all'], v['rules_jev']), ('different', 'same'))

    def test_offline_run_never_reports_model_metrics(self):
        r = arms.run(self.frozen, self.records, arms.B_DEFAULT)
        out = arms.report(r, [ref(1, 2, 'same', basis='hidden')])
        self.assertEqual(out['groups']['all']['jev_all'], 'not_run')
        self.assertEqual(out['groups']['basis:hidden']['similarity']['true_positive'], 1)

    def test_tuning_refuses_held_out_labels_and_small_samples(self):
        with self.assertRaises(AnalysisError):
            arms.tune(self.frozen, self.records, [ref(1, 3, 'different')])
        self.assertIn('insufficient', arms.tune(self.frozen, self.records, [ref(1, 2, 'same')])['source'])

    def test_tuning_uses_enough_development_labels(self):
        n = arms.MIN_CLASS
        recs = [record(i) for i in range(2 * n)] + [record(i, title='Chef', description='Cook food daily here. ' * 20) for i in range(2 * n, 4 * n)]
        good, bad = [(i, i + n) for i in range(n)], [(i, i + 2 * n) for i in range(n)]
        frozen = arms.freeze(recs, [pair(*p) for p in good + bad])
        c = arms.tune(frozen, recs, [ref(*p, 'same') for p in good] + [ref(*p, 'different') for p in bad])
        self.assertEqual((c['source'], c['development_utility']), ('development_grid', 2 * n))

    def test_estimate_counts_pairs_times_replicates(self):
        e = arms.estimate(self.frozen, self.records, .021)
        self.assertEqual((e['C_all_pairs']['calls'], e['D_if_run_alone']['calls']), (9, 6))
        self.assertGreater(e['C_all_pairs']['client_reservation_usd'], e['C_all_pairs']['cautious_usd'])


@unittest.skipUnless(AVAILABLE, 'Install .[analysis,acquisition,postgres]')
class DatasetTests(unittest.TestCase):
    def test_sampling_is_deterministic_and_unique_per_listing_pair(self):
        rows = [row(i) for i in range(1, 9)]
        frame = {'similar_distinct': [(a, b) for a in rows for b in rows if a['version'] < b['version']], 'ambiguous_repost': [(rows[0], rows[1])]}
        x, _ = dataset.sample(frame, 's', 10)
        y, _ = dataset.sample({k: v[::-1] for k, v in frame.items()}, 's', 10)
        self.assertEqual(x, y)
        self.assertEqual(len({(p['left'], p['right']) for p in x}), len(x))

    def test_split_separates_employer_time_and_crossing_history(self):
        rows = [row(1), row(2), row(3, at='2026-12-01T00:00:00+00:00'), {**row(4, at='2026-12-02T00:00:00+00:00'), 'key': 'greenhouse:x:2'}]
        pairs = [{'left': '1', 'right': '2', 'employers': ['example']}, {'left': '1', 'right': '3', 'employers': ['example']}]
        dataset.split(pairs, rows, 's', '2026-11-15T00:00:00+00:00', share=.4)
        self.assertEqual([p['split'] for p in pairs], ['evaluation_context', 'later'])

    def test_blind_packet_hides_origin_and_unquoted_answers_fall_back(self):
        rows = [row(1), row(2)]
        items = [{**ref(1, 2, 'unresolved', rule='secret_rule'), 'purpose': 'adjudicate'}]
        sheet, key = adjudicate.packet(rows, [record(1), record(2)], items, 's')
        for hidden in ('secret_rule', 'greenhouse:x', 'stratum', 'https://example.org'):
            self.assertNotIn(hidden, str(sheet))
        i = key[0]['item']
        quote = [{'side': s, 'field': 'title', 'quote': 'Graduate Software Engineer'} for s in ('left', 'right')]
        yes, bare = {i: {'label': 'same', 'evidence': quote}}, {i: {'label': 'same', 'evidence': quote[:1]}}
        self.assertEqual(adjudicate.merge(sheet, key, [yes, yes])[0][0]['label'], 'same')
        self.assertEqual(adjudicate.merge(sheet, key, [yes, bare])[0][0]['label'], 'unresolved')
        single, summary = adjudicate.merge(sheet, key, [yes])
        self.assertEqual((single[0]['rule'], summary['agreement']), ('single_reviewer', None))
        for reviews in ([], [{}]):
            with self.assertRaises(AnalysisError):
                adjudicate.merge(sheet, key, reviews)

    def test_audit_contradiction_withdraws_an_automatic_label(self):
        automatic = [ref(1, 2, 'same', rule='r'), ref(1, 3, 'different', rule='r'), ref(1, 4, 'unresolved', rule='r')]
        reviewed = [{**ref(1, 2, 'different'), 'purpose': 'audit'}, {**ref(1, 3, 'unresolved'), 'purpose': 'audit'},
                    {**ref(1, 4, 'same'), 'purpose': 'adjudicate'}]
        self.assertEqual([x['label'] for x in adjudicate.finalise(automatic, reviewed)], ['unresolved', 'different', 'same'])

    def test_result_tally_separates_errors_from_abstention(self):
        import results
        label = {1: 'same', 2: 'same', 3: 'different', 4: 'different'}
        t = results.tally([1, 2, 3, 4], {1: 'same', 2: 'different', 3: 'same', 4: 'unresolved'}, label)
        self.assertEqual((t['same_found'], t['false_different'], t['false_same'], t['abstained'], t['correct_share']), (1, 1, 1, 1, .25))
        self.assertEqual(results.auc([1, 2, 3, 4], {1: .9, 2: .5, 3: .5, 4: .1}, label), .875)


if __name__ == '__main__':
    unittest.main()
