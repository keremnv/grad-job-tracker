"""M6g entity-resolution evaluation: synthetic cases only."""
import importlib.util
from pathlib import Path
import sys
import unittest

ER = Path(__file__).parents[1] / 'docs' / 'ontology' / 'm6' / 'er'
HAVE = all(importlib.util.find_spec(m) for m in ('numpy',))


def load(name):
    """Load a script by path under a private name, so it cannot shadow the M4 scripts of the same kind."""
    sys.path.insert(0, str(ER))
    try:
        spec = importlib.util.spec_from_file_location('m6g_er_' + name, ER / f'{name}.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(ER))


C, intake, review = load('common'), load('intake'), load('review')


class Cycles(unittest.TestCase):
    def test_reads_seasons_months_ranges_and_short_years(self):
        self.assertEqual(intake.cycles('Summer 2027 Analyst'), {(2027, 'summer')})
        self.assertEqual(intake.cycles("Intern, Fall '26"), {(2026, 'autumn')})
        self.assertEqual(intake.cycles('Graduate Scheme 2026/27'), {(2026, 'academic')})
        self.assertEqual(intake.cycles('Placement 2027'), {(2027, None)})
        self.assertEqual(intake.cycles('January or September 2027 start'), {(2027, 1), (2027, 9)})
        self.assertEqual(intake.cycles('Software Engineer 42'), frozenset())

    def test_same_year_can_still_be_two_intakes(self):
        self.assertEqual(intake.compare('Intern Spring 2027', 'Intern Summer 2027'), 'different')
        self.assertEqual(intake.compare('Intern Summer 2027', 'Intern June 2027'), 'same')

    def test_unstated_or_mixed_cycles_are_not_guessed(self):
        self.assertEqual(intake.compare('Graduate Engineer', 'Graduate Engineer 2027'), 'unknown')
        self.assertEqual(intake.compare('Analyst, class of 2027', 'Analyst Summer 2027'), 'unknown')
        self.assertEqual(intake.compare('Intern January and September 2027', 'Intern September 2027'), 'partial')

    def test_academic_year_covers_its_spring_not_the_next_autumn(self):
        self.assertEqual(intake.compare('Scheme 2026/27', 'Scheme Spring 2027'), 'same')
        self.assertEqual(intake.compare('Scheme 2026/27', 'Scheme Autumn 2027'), 'different')

    def test_strip_leaves_the_programme(self):
        self.assertEqual(intake.strip('Graduate Engineer - Summer 2027 intake'), 'graduate engineer')


class Review(unittest.TestCase):
    base = {'employer': 'same', 'role': 'same', 'intake': 'same', 'place': 'different'}

    def test_place_is_a_policy_not_a_label(self):
        self.assertEqual(review.opportunity(self.base), 'same')
        self.assertEqual(review.opportunity(self.base, True), 'different')

    def test_group_membership_and_unknowns_never_become_a_match(self):
        self.assertEqual(review.opportunity({**self.base, 'employer': 'group'}), 'unresolved')
        self.assertEqual(review.opportunity({**self.base, 'intake': 'unknown'}), 'unresolved')
        self.assertEqual(review.opportunity({**self.base, 'role': 'different', 'intake': 'unknown'}), 'different')

    def test_packets_hide_what_would_bias_a_reviewer(self):
        view = {'company': 'Example Ltd', 'title': 'Graduate', 'location': 'Leeds'}
        sheet, key = review.packet([{'left': 'a', 'right': 'b', 'a': view, 'b': view, 'stratum': 'years_differ', 'split': 'test', 'score': .9}], 'unit')
        self.assertEqual(set(sheet['items'][0]), {'item', 'company', 'title', 'location'})
        self.assertEqual(set(key[0]), {'item', 'left', 'right'})

    def test_reviewers_who_disagree_leave_unknown_and_bad_answers_fail(self):
        key = [{'item': 'x', 'left': 'a', 'right': 'b'}]
        self.assertEqual(review.merge(key, {'x': self.base}, {'x': {**self.base, 'role': 'different'}})[0]['role'], 'unknown')
        with self.assertRaises(ValueError):
            review.merge(key, {'x': {**self.base, 'role': 'maybe'}})

    def test_kappa_discounts_chance(self):
        self.assertEqual(review.kappa([('a', 'a'), ('b', 'b')])['kappa'], 1.0)
        self.assertEqual(review.kappa([('a', 'a'), ('a', 'b'), ('b', 'a'), ('b', 'b')])['kappa'], 0.0)


class Statistics(unittest.TestCase):
    def test_bootstrap_resamples_employers_not_pairs(self):
        share = lambda rows: sum(rows) / len(rows) if rows else None
        wide = C.bootstrap({'big': [1] * 98, 'small': [0] * 2}, share, 400)
        self.assertEqual((wide['value'], wide['low'], wide['high'], wide['employers']), (.98, 0., 1., 2))

    def test_core_keeps_names_that_are_only_legal_words(self):
        self.assertEqual(C.core('Example Holdings PLC'), 'example holdings')
        self.assertEqual(C.core('The Company Ltd'), 'the company ltd')


@unittest.skipUnless(HAVE, 'numpy is an evaluation-only dependency')
class Decisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import numpy
        cls.np, cls.m, cls.b = numpy, load('match_postings'), load('evaluate_blocking')

    def query(self, y, s, targets=('t',)):
        a = self.np.array
        return {'targets': list(targets), 'y': a(y, bool), 'twin': a([False] * len(y)), 's': {'x': a(s, float)}}

    def test_a_tie_or_close_rival_is_not_decided(self):
        a = self.np.array
        self.assertIsNone(self.m.decide(a([1., 1.]), .5, .0001))
        self.assertIsNone(self.m.decide(a([.9, .85]), .5, .1))
        self.assertEqual(self.m.decide(a([.2, .9]), .5, .1), 1)
        self.assertIsNone(self.m.decide(a([]), 0, 0))

    def test_a_removed_counterpart_turns_any_link_into_an_error(self):
        q = self.query([1, 0], [.9, .6])
        self.assertEqual(self.m.outcome(q, q['s']['x'], .5, .1), 'link')
        self.assertEqual(self.m.outcome(q, q['s']['x'], .5, .1, True), 'wrong_link')
        self.assertEqual(self.m.outcome(q, q['s']['x'], .7, .1, True), 'correct_none')

    def test_blocking_misses_count_against_recall_only(self):
        q = self.query([0], [.1])
        s = self.m.summary([q], 'x', (.5, 0))
        self.assertEqual((s['missed'], s['recall'], s['precision']), (1, 0., None))

    def test_fused_routes_respect_the_budget(self):
        self.assertEqual(self.b.fuse([['a', 'b', 'c'], ['c', 'd']], 2), ['c', 'a'])

    def test_features_never_see_the_requisition(self):
        for name in self.m.FEATURES + self.m.CONTEXT:
            self.assertNotIn('requisition', name)
        row = {'company': 'Example', 'title': 'Engineer', 'location': 'Leeds', 'requisition': 'R1', 'url': 'https://example.test/R1'}
        self.assertNotIn('R1', repr(self.m.prepare(row)))


if __name__ == '__main__':
    unittest.main()
