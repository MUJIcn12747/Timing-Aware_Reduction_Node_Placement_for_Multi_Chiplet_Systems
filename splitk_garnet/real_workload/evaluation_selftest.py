"""Artificial measurements test evaluation logic and provide no performance evidence."""
import unittest

from evaluate import evaluate, ranks, spearman
from generate import build_spec
from strategy import PLACEMENTS


def fixture(shared=False):
    cases, rows = [], []
    for phase, selected in [('cyclic', '2301'), ('cyclic_reverse', '3012')]:
        spec = build_spec(phase=phase)
        cases.append(dict(name=spec['name'], spec=spec))
        winner = '0123' if shared else selected
        for placement in PLACEMENTS:
            measured = 100 if placement == winner else 120
            rows.append(dict(scenario=spec['name'], role='oracle', policy='oracle', placement=placement,
                             batch_cycles=measured, predicted_finish_cycle=measured))
        for policy, placement in [('volume', '0123'), ('temporal_finish', selected)]:
            measured = 100 if placement == winner else 120
            rows.append(dict(scenario=spec['name'], role='policy', policy=policy, placement=placement,
                             batch_cycles=measured, predicted_finish_cycle=measured))
    return rows, cases


class EvaluationTests(unittest.TestCase):
    def test_tied_ranks(self):
        self.assertEqual(ranks([2, 1, 2]), [2.5, 1, 2.5])
        self.assertAlmostEqual(spearman([1, 2, 2], [2, 1, 1]), -1)
        self.assertIsNone(spearman([1, 1], [2, 3]))

    def test_need_to_adapt_when_optima_differ(self):
        report = evaluate(*fixture())
        self.assertTrue(report['adaptation']['fixed_placement_link_volumes_identical'])
        self.assertEqual(report['adaptation']['best_fixed_mean_cycles'], 110)
        self.assertEqual(report['adaptation']['adaptive_oracle_mean_cycles'], 100)
        self.assertAlmostEqual(report['adaptation']['maximum_adaptation_gain_percent'], 100/11)
        self.assertEqual(report['adaptation']['shared_optimal_placements'], [])

    def test_shared_optimum_means_no_adaptation_space(self):
        report = evaluate(*fixture(shared=True))
        self.assertEqual(report['adaptation']['shared_optimal_placements'], ['0123'])
        self.assertEqual(report['adaptation']['maximum_adaptation_gain_percent'], 0)
        self.assertLess(report['adaptation']['temporal_finish_gain_vs_best_fixed_percent'], 0)

    def test_reject_incomplete_enumeration(self):
        rows, cases = fixture()
        with self.assertRaisesRegex(ValueError, '24 measured'):
            evaluate(rows[1:], cases)


if __name__ == '__main__':
    unittest.main(verbosity=2)
