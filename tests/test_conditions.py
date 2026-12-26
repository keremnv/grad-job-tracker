"""Condition reading, mapping and dataflow. Offline; synthetic text only."""
import copy
import importlib.util
import json
from pathlib import Path
import unittest

AVAILABLE = all(importlib.util.find_spec(x) for x in ('hamilton', 'cassis', 'bs4', 'yaml'))
if AVAILABLE:
    from hamilton import driver
    from jobwatch.analysis import condition_cas, contracts, nodes, runtime
    from jobwatch.analysis.common import AnalysisError
    from jobwatch.analysis.condition_mappings import MAPPING
    from jobwatch.analysis.evaluation import MemoryArtifacts

CASES = Path(__file__).parents[1] / 'docs/ontology/m6/workstreams/semantic/synthetic_cases.json'


def document(html, n=1):
    record = {'id': str(n), 'content': html}
    return {'listing_version': f'00000000-0000-0000-0000-{n:012d}', 'retained_document': f'doc{n}', 'capture': 'capture1',
            'member_path': '/jobs/0', 'record': record}


@unittest.skipUnless(AVAILABLE, 'Install .[analysis]')
class ConditionTests(unittest.TestCase):
    def conditions(self, html, store=None, **kwargs):
        report = runtime.run(store or MemoryArtifacts(), document(html), outputs=('conditions',), **kwargs)
        self.assertEqual(report['failures'], {})
        return report['results']['conditions'], [e['node'] for e in report['executions'] if e['outcome'] == 'executed']

    def values(self, html):
        out, _ = self.conditions(html)
        return sorted((c['detail']['kind'], c['detail'].get('availability') or c['detail']['modality']) for c in out['candidates'] if not c['review_reasons'])

    def test_synthetic_competency_cases(self):
        for case in json.loads(CASES.read_text()):
            with self.subTest(case['id']):
                head = f"<h2>{case['heading']}</h2>" if 'heading' in case else ''
                self.assertEqual(self.values(f"{head}<p>{case['text']}</p>"), sorted(map(tuple, case['expect'])))

    def test_every_claim_quotes_its_source_exactly(self):
        html = '<h2>About you</h2><p>You must have the right to work in the UK for the duration of the programme.</p><p>We cannot sponsor visas for this role.</p>'
        report = runtime.run(MemoryArtifacts(), document(html), outputs=('conditions',))
        text = nodes.projection(document(html))['text']
        claims = report['results']['conditions']['candidates']
        self.assertEqual(len(claims), 2)
        for c in claims:
            self.assertLessEqual({'statement', 'target', 'heading'}, {e['role'] for e in c['evidence']})
            for e in c['evidence']:
                self.assertEqual(text[e['start_offset']:e['end_offset']], e['exact_quote'])
        self.assertEqual(claims[0]['detail']['condition_text'], 'for the duration of the programme')
        self.assertEqual(claims[1]['scope_text'], 'for this role')

    def test_silence_questions_and_other_sponsors_make_no_claim(self):
        silent, _ = self.conditions('<p>Based in London.</p>')
        self.assertEqual((silent['candidates'], silent['unresolved']), ([], []))
        asked, _ = self.conditions('<p>Will you require visa sponsorship?</p>')
        self.assertEqual(asked['candidates'], [])
        self.assertEqual([u['reason'] for u in asked['unresolved']], ['unmapped_reading:question'])
        self.assertEqual(self.values('<p>You will manage event sponsorship and executive sponsors.</p>'), [])

    def test_answer_in_the_next_paragraph_keeps_its_question(self):
        out, _ = self.conditions('<p>Can you sponsor visas?</p><p>Unfortunately not at this time.</p>')
        claim, = out['candidates']
        self.assertEqual(claim['detail']['availability'], 'unavailable')
        self.assertEqual([e['exact_quote'] for e in claim['evidence'] if e['role'] == 'prompt'], ['Can you sponsor visas?'])

    def test_country_label_limits_a_listed_benefit(self):
        out, _ = self.conditions('<h2>Benefits</h2><p>France</p><ul><li>Lunch vouchers</li><li>Visa sponsorship</li></ul><p>UK</p><ul><li>Pension</li></ul>')
        claim, = out['candidates']
        self.assertEqual((claim['detail']['availability'], claim['scope_text']), ('offered', 'France'))

    def test_opposite_statements_are_both_kept(self):
        self.assertEqual(self.values('<p>Visa sponsorship is not available for this role.</p><p>We offer visa sponsorship for this role.</p>'),
                         [('sponsorship', 'offered'), ('sponsorship', 'unavailable')])

    def test_mapping_change_reruns_only_the_mapping(self):
        store, html = MemoryArtifacts(), '<p>Active SC clearance is desirable.</p>'
        first, ran = self.conditions(html, store)
        self.assertEqual(ran, ['projection', 'condition_document', 'conditions'])
        self.assertEqual(self.conditions(html, store)[1], [])
        changed = copy.deepcopy(MAPPING)
        changed['revision'] = 'test-map'
        changed['rules'] = [r for r in changed['rules'] if (r['target'], r['reading']) != ('clearance', 'preference')]
        second, ran = self.conditions(html, store, condition_mapping=changed)
        self.assertEqual(ran, ['conditions'])
        self.assertEqual((len(first['candidates']), second['candidates'], len(second['unresolved'])), (1, [], 1))

    def test_mapping_outside_the_ontology_fails_closed(self):
        for change in ({'kind': 'sponsorship', 'availability': 'maybe'}, {'kind': 'sponsorship', 'availability': 'offered', 'modality': 'required'}, {'kind': 'sponsorship'}):
            broken = copy.deepcopy(MAPPING)
            next(r for r in broken['rules'] if (r['target'], r['reading']) == ('sponsorship', 'offer'))['set'] = change
            report = runtime.run(MemoryArtifacts(), document('<p>We can sponsor visas.</p>'), outputs=('conditions',), condition_mapping=broken)
            self.assertEqual(report['failures'], {'conditions': 'analysis_failed'})
        doubled = copy.deepcopy(MAPPING)
        doubled['rules'].append(doubled['rules'][0])
        report = runtime.run(MemoryArtifacts(), document('<p>We can sponsor visas.</p>'), outputs=('conditions',), condition_mapping=doubled)
        self.assertEqual(report['failures'], {'conditions': 'analysis_failed'})

    def test_ontology_change_fails_closed(self):
        graph = driver.Builder().with_modules(nodes).build()
        model = contracts.ontology()
        next(x for x in model['concepts'] if x['name'] == 'ConditionClaim')['requires'].append('ConditionClaim.modality')
        with self.assertRaises(AnalysisError):
            contracts.validate(graph, model)
        contracts.validate(graph)   # The shared parsed model was not altered.

    def test_default_run_does_not_need_conditions(self):
        report = runtime.run(MemoryArtifacts(), document('<p>We can sponsor visas.</p>'))
        self.assertNotIn('conditions', report['results'])
        self.assertNotIn('condition_document', [e['node'] for e in report['executions']])

    def test_readings_are_declared(self):
        self.assertLessEqual({r['reading'] for r in MAPPING['rules']}, set(condition_cas.READINGS))


if __name__ == '__main__':
    unittest.main()
