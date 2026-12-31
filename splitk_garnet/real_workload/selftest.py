"""Offline tests with fabricated flit traces. No gem5 measurements are made."""
from collections import Counter, defaultdict
import ast
import contextlib
import io
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from traffic import foreground_ready_times, route, scheduled_flows, source_schedules
from strategy import PLACEMENTS, choose, injection_events, predict, volume_score
from verify_schedule import verify
# Import the parent fixture helper without shadowing this selftest module.
import importlib.util
module_spec = importlib.util.spec_from_file_location('splitk_fixture', HERE.parent / 'selftest.py')
fixture_module = importlib.util.module_from_spec(module_spec)
module_spec.loader.exec_module(fixture_module)
from generate import build_spec, screen, write_profiles
runner_spec = importlib.util.spec_from_file_location('real_workload_runner', HERE / 'run.py')
runner_module = importlib.util.module_from_spec(runner_spec)
runner_spec.loader.exec_module(runner_module)
make_plan, validate_stats = runner_module.make_plan, runner_module.validate_stats


def write_trace(out, placement, spec):
    (out / 'placement.txt').write_text(placement)
    (out / 'scenario.txt').write_text(spec.get('name', 'fixture'))
    (out / 'scenario.json').write_text(json.dumps(spec))
    lines = []
    for packet_id, (cycle, src, dst, kind) in enumerate(injection_events(placement, spec)):
        lines.append(f'{cycle * 1000}: cpu: Scheduled class={kind} cycle={cycle} source={src} destination={dst}')
        for flit in range(5):
            for hop, router in enumerate(route(src, dst)):
                tick = (cycle + hop + flit + 1) * 1000
                lines.append(f'{tick}: net: Router[{router}] Consuming: PacketId={packet_id} Id={flit} '
                             f'Type=2 Size=5 Vnet=2 Src Router={src} Dest Router={dst}')
            tick = (cycle + len(route(src, dst)) + flit + 1) * 1000
            lines.append(f'{tick}: net: Recieved flit: PacketId={packet_id} Id={flit} Type=2 Size=5 Vnet=2 '
                         f'Src Router={src} Dest Router={dst}')
    (out / 'trace.log').write_text('\n'.join(lines))


class WorkloadTests(unittest.TestCase):
    def test_python310_source_compatibility(self):
        paths = sorted(HERE.parent.glob('*.py')) + sorted(HERE.glob('*.py'))
        for path in paths:
            with self.subTest(script=path.name):
                tree = ast.parse(path.read_text(encoding='utf-8'),
                                 filename=str(path), feature_version=(3, 10))
                # Newer ast parsers do not reliably reject PEP 646 subscript
                # unpacking under feature_version=3.10. Keep keys explicit.
                for node in ast.walk(tree):
                    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Tuple):
                        self.assertFalse(
                            any(isinstance(item, ast.Starred) for item in node.slice.elts),
                            f'Unpacked subscript needs Python 3.10 review at {path.name}:{node.lineno}')

    def test_real_shape_and_volume(self):
        for layout in ('quadrants', 'stripes'):
            small = build_spec(layout, 'cyclic')
            full = build_spec(layout, 'cyclic', stride=1)
            self.assertEqual(small['workload']['simulated_foreground_packets'], 588)
            self.assertEqual(full['workload']['simulated_foreground_packets'], 9408)
            self.assertEqual(sum(x['height'] * x['width'] for x in small['workload']['tiles']), 196)
            self.assertEqual(16 * 588, 9408)

    def test_uniform_blocks_backward_compatible(self):
        spec = dict(foreground_packets=2, foreground_start=4, foreground_period=3)
        rows = scheduled_flows('0123', spec)
        self.assertEqual(sum(x['count'] for x in rows), 24)
        self.assertTrue(all((x['start'], x['period']) == (4, 3) for x in rows))

    def test_all_placements_conserve_volume(self):
        for layout in ('quadrants', 'stripes'):
            screened = screen(build_spec(layout, 'cyclic'))
            self.assertTrue(screened['equal_flit_hops'])
            self.assertTrue(screened['equal_cross_chiplet_flit_hops'])
            self.assertEqual({x['packets'] for x in screened['candidates']}, {588})

    def test_timing_swap_keeps_each_link_volume(self):
        first, second = build_spec(phase='cyclic'), build_spec(phase='cyclic_reverse')
        def counts(placement, spec):
            result = Counter()
            for flow in scheduled_flows(placement, spec):
                path = route(flow['src'], flow['dst'])
                for edge in zip(path, path[1:]):
                    result[edge] += flow['count']
            return result
        for placement in PLACEMENTS:
            self.assertEqual(counts(placement, first), counts(placement, second))

    def test_controlled_source_order_separates_some_candidates(self):
        first, second = build_spec(phase='cyclic'), build_spec(phase='cyclic_reverse')
        self.assertNotEqual(choose('temporal_finish', first)[0], choose('temporal_finish', second)[0])
        self.assertEqual(choose('volume', first), choose('volume', second))
        self.assertEqual(choose('volume', first)[1], 16)

    def test_completion_objective_is_first(self):
        spec = build_spec(phase='cyclic_reverse')
        placement, _, _ = choose('temporal_finish', spec)
        self.assertEqual(predict(placement, spec)[1], min(predict(p, spec)[1] for p in PLACEMENTS))

    def test_source_schedule_and_prediction_request_order(self):
        spec = dict(foreground_start=4, foreground_packets=3,
                    background=[dict(src=1, dst=15, count=3, start=4, period=1)])
        schedules = source_schedules('0123', spec)
        actual = sorted(injection_events('0123', spec))
        by_source = defaultdict(list)
        for row in actual:
            by_source[row[1]].append(row)
        for src, schedule in enumerate(schedules):
            next_cycle = 0
            expected = []
            for requested, dst, count, kind in schedule:
                cycle = max(next_cycle, requested)
                expected.append((cycle, src, dst, kind))
                next_cycle = cycle + 1
            self.assertEqual(by_source[src], expected)

    def test_no_background_and_local_readiness(self):
        spec = dict(name='fixture', foreground_blocks=[dict(count=2, start=0) for _ in range(4)])
        spec['foreground_blocks'][0]['start_by_chiplet'] = [100, 0, 0, 0]
        with fixture_module.synthetic_directory() as out:
            write_trace(out, '0123', spec)
            with contextlib.redirect_stdout(io.StringIO()):
                result = verify(out)
            self.assertIsNone(result['background_last_tail_cycle'])
            self.assertEqual(result['foreground_packets'], 24)
            self.assertEqual(result['foreground_batch_cycles'], 100)
            self.assertEqual(result['foreground_local_ready_cycle'], 100)
            self.assertTrue((out / 'link_activity.csv').is_file())

    def test_duplicate_and_early_arrival_rejections(self):
        spec = dict(name='fixture', foreground_start=10)
        with fixture_module.synthetic_directory() as out:
            write_trace(out, '0123', spec)
            trace = out / 'trace.log'
            original = trace.read_text()
            arrival = next(line for line in original.splitlines() if 'Recieved' in line)
            trace.write_text(original + '\n' + arrival)
            with self.assertRaisesRegex(ValueError, 'Duplicate'):
                verify(out)
            trace.write_text(original.replace('cycle=10', 'cycle=0', 1))
            with self.assertRaisesRegex(ValueError, 'before'):
                verify(out)

    def test_invalid_input_rejections(self):
        for blocks in ([dict(count=0)] * 4, [dict(start_by_chiplet=[0, 1])] * 4):
            with self.assertRaises(ValueError):
                scheduled_flows('0123', dict(foreground_blocks=blocks))
        with self.assertRaises(ValueError):
            scheduled_flows('0123', dict(background=[dict(src=2, dst=0, count=2, start=0)]))

    def test_manifest_and_staged_plan(self):
        with fixture_module.synthetic_directory() as out:
            write_profiles(out)
            smoke = make_plan(out)
            self.assertEqual(sum(len(x['requests']) for x in smoke), 6)
            self.assertEqual(sum(len({r['placement'] for r in x['requests']}) for x in smoke), 4)
            oracle = make_plan(out, stage='oracle')
            self.assertEqual(sum(len(x['requests']) for x in oracle), 54)
            self.assertEqual(sum(len({r['placement'] for r in x['requests']}) for x in oracle), 48)
            path = Path(smoke[0]['path'])
            path.write_text(path.read_text() + '\n')
            with self.assertRaisesRegex(ValueError, 'manifest'):
                make_plan(out)


if __name__ == '__main__':
    unittest.main(verbosity=2)
