"""No gem5 results generated. Tests for new registration, measurements and reports."""
import unittest
from extend_pacing import (REG, build, read, STAGES, baseline, case_spec, check_isolation,
                           scheduled_flows, BOTH, FWD, REV, render, input_case, designs)


class ExtensionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle=build()

    def test_registered(self):
        self.assertEqual(read(REG/'design.json'),self.bundle)
        self.assertTrue(all(len(v['predictions'])==4 for v in self.bundle['stages'].values()))

    def test_one_block_intervention(self):
        for p in BOTH:
            for t in (1,5):
                a=scheduled_flows(p,input_case(FWD,t))
                b=scheduled_flows(p,case_spec('isolate',FWD,t))
                for f,g in zip(a,b):
                    self.assertEqual(dict(f,start=f['start']+(1200 if f['block']==2 else 0)),g)

    def test_guard(self):
        spec=case_spec('isolate',FWD,1)
        first=min(spec['foreground_blocks'][2]['start_by_chiplet'])
        with self.assertRaises(ValueError):
            check_isolation(spec,dict(foreground_block_last_tail_cycles={'3':first}))

    def test_scale(self):
        for p in BOTH:
            spec=case_spec('scale',FWD,5)
            self.assertEqual(sum(f['count'] for f in scheduled_flows(p,spec)),1176)
            self.assertEqual([b['start_by_chiplet'] for b in spec['foreground_blocks']],
                             [b['start_by_chiplet'] for b in input_case(FWD,5)['foreground_blocks']])

    def test_matrix_coverage(self):
        new={(s,t,p) for s,t,ps in designs('matrix') for p in ps}
        old=[baseline(s,t,p) for s in (FWD,REV) for t in (1,2,5) for p in BOTH if (s,t,p) not in new]
        self.assertEqual(len(old),8)

    def test_rendering_on_artificial_records(self):
        for stage in STAGES:
            rows=[dict(r,actual=999,estimate=998,error=-1,dst=13,first=23,idle=137)
                  for r in self.bundle['stages'][stage]['predictions']]
            self.assertIn('1.00', render(stage,rows))
            with self.assertRaises(ValueError):
                render(stage,rows[:-1])


if __name__=='__main__':
    unittest.main(verbosity=2)
