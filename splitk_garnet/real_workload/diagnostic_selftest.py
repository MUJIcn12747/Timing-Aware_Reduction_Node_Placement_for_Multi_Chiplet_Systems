"""Synthetic fixture tests. No gem5 performance measurements."""
import json
import importlib.util
from pathlib import Path
import unittest

from calibrate import DESIGNS, PLACEMENT, SENTINEL_START, build_spec, prepare, summarize_case
from endpoint_diagnostics import destination_rows, receive_events
from traffic import scheduled_flows, source_schedules

fixture_spec = importlib.util.spec_from_file_location(
    'diagnostic_fixture', Path(__file__).resolve().parent.parent / 'selftest.py')
fixture = importlib.util.module_from_spec(fixture_spec)
fixture_spec.loader.exec_module(fixture)
synthetic_directory = fixture.synthetic_directory


def receiving_line(cycle, packet, flit, src=2, dst=0):
    return (f'{cycle * 1000}: net: Recieved flit: PacketId={packet} Id={flit} '
            f'Type=2 Size=5 Vnet=2 Src Router={src} Dest Router={dst}')


class DiagnosticTests(unittest.TestCase):
    def test_six_specs_and_nonoverlapping_requests(self):
        with synthetic_directory() as directory:
            cases = prepare(Path(directory))
            self.assertEqual(len(cases), 6)
            self.assertEqual([sum(f['count'] for f in scheduled_flows(PLACEMENT, c['spec'])
                                  if f['kind'] == 'B') for c in cases], [56, 56, 56, 112, 168, 168])
            for case in cases:
                flows = scheduled_flows(PLACEMENT, case['spec'])
                bg = [f for f in flows if f['kind'] == 'B']
                self.assertEqual(sum(f['count'] for f in flows if f['kind'] == 'F'), 12)
                self.assertLess(max(f['start'] + (f['count']-1)*f['period'] for f in bg), SENTINEL_START)
                self.assertTrue(all(f['dst'] == 0 for f in bg))
                for source in source_schedules(PLACEMENT, case['spec']):
                    self.assertEqual(source, sorted(source, key=lambda row: (row[0], row[3] != 'F', row[1])))

    def test_receiving_statistics_allow_parallel_events(self):
        with synthetic_directory() as directory:
            path = Path(directory) / 'trace.log'
            lines = [receiving_line(10+f, p, f, src) for p, src in [(1, 2), (2, 8)] for f in range(5)]
            path.write_text('\n'.join(lines))
            row = destination_rows(receive_events(path, {(2, 0), (8, 0)}))[0]
            self.assertEqual(row['received_flits'], 10)
            self.assertEqual(row['receive_span_cycles'], 5)
            self.assertEqual(row['max_received_flits_per_cycle'], 2)
            self.assertEqual(row['active_cycle_fraction'], 1)

    def test_duplicate_and_incomplete_packets_rejected(self):
        with synthetic_directory() as directory:
            path = Path(directory) / 'trace.log'
            lines = [receiving_line(10+f, 1, f) for f in range(5)]
            path.write_text('\n'.join(lines + [lines[0]]))
            with self.assertRaisesRegex(ValueError, 'Duplicate'):
                receive_events(path, {(2, 0)})
            path.write_text('\n'.join(lines[:-1]))
            with self.assertRaisesRegex(ValueError, 'Incomplete'):
                receive_events(path, {(2, 0)})

    def test_isolation_guard_rejects_overlap(self):
        with synthetic_directory() as directory:
            out = Path(directory)
            spec = build_spec(*DESIGNS[0])
            summary = dict(background_packets=56, foreground_packets=12,
                           background_last_tail_cycle=SENTINEL_START,
                           injection_cycles={'F:2->8': [SENTINEL_START]})
            (out / 'scheduled_summary.json').write_text(json.dumps(summary))
            with self.assertRaisesRegex(ValueError, 'overlaps'):
                summarize_case(out, spec)

    def test_isolated_fixture_summary(self):
        with synthetic_directory() as directory:
            out = Path(directory)
            spec = build_spec(*DESIGNS[0])
            lines = [receiving_line(10+5*p+f, p, f) for p in range(56) for f in range(5)]
            (out / 'trace.log').write_text('\n'.join(lines))
            summary = dict(background_packets=56, foreground_packets=12, background_last_tail_cycle=289,
                           injection_cycles={'F:1->11': [2048], 'B:2->0': list(range(56))},
                           actual_first_hop_cycles={'2->0': [5*p for p in range(56)]})
            (out / 'scheduled_summary.json').write_text(json.dumps(summary))
            (out / 'run_metrics.json').write_text(json.dumps(dict(gem5_elapsed_seconds=1, gem5_peak_rss_kib=1024)))
            row, flows = summarize_case(out, spec)
            self.assertEqual(row['measurement_done_cycle'], 289)
            self.assertEqual(row['received_flits'], 280)
            self.assertEqual(row['receive_span_cycles'], 280)
            self.assertEqual(row['max_received_flits_per_cycle'], 1)
            self.assertEqual(row['request_to_generation_max'], 0)
            self.assertEqual(len(flows), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
