"""Tests of queue accounting, prospective scoring, and input consistency."""
import unittest
from flit_model import simulate, predict
from pacing_check import prepare, score
from screen_pacing import input_case
from evaluate import link_counts
from strategy import PLACEMENTS


class ModelTests(unittest.TestCase):
    def test_valid_credit_and_spacing(self):
        flows = [dict(src=2,dst=0,kind='B',count=7,start=3,period=18)]
        events = simulate(flows)['received']['B',2,0]
        self.assertEqual(events[::5],[17+18*i for i in range(7)])
        self.assertEqual(len(set(events)),35)

    def test_sink_serialization(self):
        streams = [dict(src=s,dst=0,kind='F',count=20,start=0,period=1) for s in (2,8,10)]
        rx = simulate(streams)['received']
        self.assertEqual(len({t for seq in rx.values() for t in seq}),300)

    def test_translate_start(self):
        s = input_case('cyclic',3)
        expected = predict('0123',s)
        for block in s['foreground_blocks']:
            block['start_by_chiplet'] = [t+120 for t in block['start_by_chiplet']]
        self.assertEqual(predict('0123',s),expected)

    def test_local_bound(self):
        spec=dict(foreground_blocks=[dict(count=1,start=0) for _ in range(4)])
        spec['foreground_blocks'][0]['start_by_chiplet']=[300,0,0,0]
        self.assertEqual(predict('0123',spec),300)

    def test_negative_period(self):
        with self.assertRaises(ValueError):
            simulate([dict(src=0,dst=2,count=1,start=0,period=-1,kind='F')])

    def test_totals(self):
        for p in PLACEMENTS:
            self.assertEqual(link_counts(p,input_case('cyclic',1)),
                             link_counts(p,input_case('cyclic_reverse',16)))

    def test_registration_and_nonzero_error(self):
        rows=prepare()['predictions']
        self.assertEqual(len(rows),8)
        for r in rows:
            r.update(gem5_cycles=r['model_cycles']+1,absolute_error=1,
                     mismatched_receive_slots=0,mismatched_source_head_slots=0)
        result=score(rows)
        self.assertEqual(result['mae'],1)
        self.assertEqual(result['exact_completion_matches'],0)
        with self.assertRaises(ValueError):
            score(rows[:-1]+[rows[0]])


if __name__=='__main__':
    unittest.main(verbosity=2)
