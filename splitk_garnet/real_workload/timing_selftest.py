"""Tests with model-only inputs. No fake or live gem5 results are written."""
import ast
from collections import Counter
from pathlib import Path
from statistics import mean
import unittest
from unittest.mock import patch

from timing_policy import (COLUMNS, ORDERS, MAIN, ZERO, SPREADS, PLACEMENTS, FALLBACK,
                           choose_last, choose_timing, scenario, delay_masks, foreground_ready_times)
from timing_study import RING, order_error, DATA
from run_timing import plan, score, report, simple_bound, SIZES, HERE
from traffic import scheduled_flows, source_schedules, route, chip
from screen_pacing import input_case
from audit_pacing import csvread


class TimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.design = plan()

    def test_ubuntu_python(self):
        for fn in ('run_timing.py','timing_policy.py','timing_study.py','audit_extension.py','timing_selftest.py'):
            ast.parse((HERE/fn).read_text(encoding='utf-8'),feature_version=(3,10))

    def test_original_controls(self):
        for o,ph in [('F0','cyclic'),('R0','cyclic_reverse')]:
            for p in PLACEMENTS:
                self.assertEqual(scheduled_flows(p,scenario(o,1)),scheduled_flows(p,input_case(ph,1)))
        for o in ORDERS:
            self.assertEqual(choose_timing(scenario(o,1)),FALLBACK)

    def test_ready(self):
        self.assertEqual(len(COLUMNS),48)
        release = set()
        for o in COLUMNS:
            s = scenario(o,MAIN)
            mat = foreground_ready_times(s)
            release.add(tuple(map(tuple,mat)))
            for c in range(4):
                self.assertEqual(max(row[c] for row in mat),816)
                free = -224
                for b in sorted(range(4),key=lambda j:mat[j][c]):
                    free += (224,224,296,296)[b]
                    self.assertEqual(free,mat[b][c])
            self.assertEqual(choose_timing(s),''.join(str(row.index(max(row))) for row in mat))
        self.assertEqual(len(release),48)

    def test_injector(self):
        counts = Counter()
        for r in self.design['predictions']:
            spec = self.design['cases'][r['scenario']]
            p = r['placement']
            schedules = source_schedules(p,spec)
            self.assertEqual(sum(map(len,schedules)),588)
            hops, cross = 0,0
            for s,events in enumerate(schedules):
                self.assertEqual(len({e[0] for e in events}),len(events))
                for t,d,n,kind in events:
                    self.assertTrue(0<=t<spec['sim_cycles'] and kind=='F' and n==1)
                    path = route(s,d)
                    hops += len(path)-1
                    cross += sum(chip(a)!=chip(b) for a,b in zip(path,path[1:]))
            self.assertEqual((5*hops,5*cross),(7840,3920))
            counts[r['stage']] += 1
        self.assertEqual(dict(counts),dict(pilot=4,ideal=16,order=12,all=14,masks=70))

    def test_fixed_bound(self):
        for row in csvread(DATA/'model_grid.csv')+csvread(DATA/'extra_grid.csv'):
            spec = scenario(row['order'],int(row['k']))
            self.assertLessEqual(simple_bound(spec,row['placement']),int(row['bound']))
            self.assertLessEqual(int(row['bound']),int(row['model_cycles']))

    def test_model_not_read_by_selector(self):
        with patch('timing_policy.predict',side_effect=RuntimeError('model access')):
            self.assertEqual(choose_timing(scenario('F0',8)),'1230')
            self.assertEqual(choose_timing(scenario('R0',8)),'0123')

    def test_no_lookahead(self):
        for r in self.design['predictions']:
            pick = self.design['policy'][r['order']]
            self.assertEqual(pick,choose_timing(scenario(r['order'],MAIN)))
        for j in SPREADS[1:]:
            self.assertEqual(len(delay_masks(j)),6)
            for d in delay_masks(j):
                self.assertEqual(mean(d),j/2)
                self.assertEqual(sum(v!=0 for v in d),2)

    def test_analytic_error(self):
        with self.assertRaises(ValueError):
            order_error({})
        a = {(o,p):(100 if self.design['policy'][o]==p else 200) for o in ORDERS for p in RING}
        d = order_error(a)
        self.assertAlmostEqual(d['threshold_2301'],.75)
        self.assertEqual(mean(d['readiness_mae_by_rotation']),325)
        self.assertIsNone(order_error({k:100 for k in a})['threshold_2301'])

    def test_stages(self):
        # In-memory model values exercise analysis only; nothing is published.
        rows = [dict(r,gem5_cycles=r['predicted'],absolute_error=0) for r in self.design['predictions']]
        for key,n in SIZES.items():
            result = score(rows[:n],self.design['policy'])
            self.assertIn(str(n)+' 次独立实测',report(result))
            if n>=20:
                self.assertLessEqual(result['gain_lower_bound_pct'],result['ideal2301']['gain_pct'])
                self.assertAlmostEqual(result['ideal2301']['timing'],1087.25)
            if n>=32:
                self.assertAlmostEqual(result['order_error']['uncorrelated'],1221.9375)
            if n==46:
                self.assertAlmostEqual(result['delay01']['timing'],1620)
        with self.assertRaises(ValueError):
            score(rows+[rows[0]],self.design['policy'])


if __name__=='__main__':
    unittest.main(verbosity=2)
