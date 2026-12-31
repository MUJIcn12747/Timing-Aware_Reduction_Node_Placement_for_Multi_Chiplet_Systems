"""Build small, explicitly scaled ResNet-50 operator communication experiments."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from strategy import PLACEMENTS, choose, predict, volume_score
from traffic import chip, route, scheduled_flows


def build_spec(layout='stripes', phase='staggered', stride=16, accumulator_bytes=4,
               profile=None):
    if stride < 1 or accumulator_bytes not in (2, 4):
        raise ValueError('stride must be positive and accumulator bytes must be 2 or 4')
    if layout not in ('stripes', 'quadrants') or phase not in ('sync', 'staggered', 'cyclic', 'cyclic_reverse'):
        raise ValueError('Unknown layout or phase')
    if profile and (profile['input_shape'] != [1, 256, 14, 14] or
                    profile['output_shape'] != [1, 256, 14, 14]):
        raise ValueError('Expected a stride-one 256-channel 14x14 convolution')
    tiles = [(3, 14), (3, 14), (4, 14), (4, 14)] if layout == 'stripes' else [(7, 7)] * 4
    starts = [0, 0, 0, 0] if phase == 'sync' else [0, 16, 40, 80]
    readiness = [[start] * 4 for start in starts]
    task_durations = [(height * width * 32 + 48) // 49 for height, width in tiles]
    if phase in ('cyclic', 'cyclic_reverse'):
        for chiplet in range(4):
            elapsed = 0
            order = [(chiplet + step) % 4 for step in range(4)]
            if phase == 'cyclic_reverse':
                order = list(reversed(order))
            for block in order:
                elapsed += task_durations[block]
                readiness[block][chiplet] = elapsed
        earliest = min(min(row) for row in readiness)
        readiness = [[value - earliest for value in row] for row in readiness]
    blocks, metadata = [], []
    for index, ((height, width), start) in enumerate(zip(tiles, starts)):
        byte_count = height * width * 256 * accumulator_bytes
        raw_packets = (byte_count + 63) // 64
        count = (raw_packets + stride - 1) // stride
        blocks.append(dict(start=min(readiness[index]), start_by_chiplet=readiness[index], count=count, period=1))
        metadata.append(dict(block=index, height=height, width=width,
                             partial_sum_bytes_per_source=byte_count,
                             raw_packets_per_source=raw_packets,
                             simulated_packets_per_source=count,
                             represented_bytes=count * stride * 64))
    total_packets = 3 * sum(x['count'] for x in blocks)
    # Conservative drain budget, not a predicted completion time.
    cycles = max(2048, max(max(row) for row in readiness) + total_packets * 10 + 256)
    return {
        'name': f'r50_conv4_3x3_{layout}_{phase}_s{stride}',
        'foreground_blocks': blocks,
        'background': [],
        'sim_cycles': cycles,
        'workload': {
            'model': 'ResNet-50', 'operator': 'conv4_x 3x3, stride 1',
            'input_shape': [1, 256, 14, 14], 'output_shape': [1, 256, 14, 14],
            'kernel': [3, 3], 'gemm_MKN': [196, 2304, 256],
            'split_k_chiplets': 4, 'accumulator_bytes': accumulator_bytes,
            'payload_bytes_per_simulated_packet': 64, 'flits_per_packet': 5,
            'packet_count_scale': stride, 'simulated_foreground_packets': total_packets,
            'raw_foreground_packets': 3 * sum(x['raw_packets_per_source'] for x in metadata),
            'layout': layout, 'tiles': metadata,
            'task_order': phase, 'controlled_compute_duration_by_block': task_durations,
            'compute_schedule_note': 'Cyclic chiplet-local tile order. Duration proportional to tile area with an assumed 32-cycle 7x7 tile. Controlled schedule, not accelerator calibration.',
            'timing_origin': 'Controlled phase variable. Not measured DNN execution timing.',
            'scaling_note': 'Packet-count scaling reduces absolute network load. Full-scale latency cannot be inferred by multiplying cycles.',
            'model_evidence': profile or {
                'status': 'Published architecture dimensions only; no model file verified',
                'source': 'https://arxiv.org/abs/1512.03385',
            },
        },
    }


def screen(spec):
    rows = []
    for placement in PLACEMENTS:
        flows = scheduled_flows(placement, spec)
        link_counts = Counter()
        for flow in flows:
            path = route(flow['src'], flow['dst'])
            for edge in zip(path, path[1:]):
                link_counts[edge] += flow['count'] * 5
        wait, finish, total_wait = predict(placement, spec)
        rows.append(dict(placement=placement, volume_score=volume_score(placement, spec),
                         legacy_temporal_score=[wait, finish, total_wait],
                         temporal_finish_score=[finish, wait, total_wait, *volume_score(placement, spec)],
                         packets=sum(x['count'] for x in flows),
                         flit_hops=sum(link_counts.values()),
                         cross_chiplet_flit_hops=sum(n for (a, b), n in link_counts.items() if chip(a) != chip(b))))
    selected = {}
    for policy in ('volume', 'temporal', 'temporal_finish'):
        placement, ties, score = choose(policy, spec)
        selected[policy] = dict(placement=placement, tie_count=ties, score=score)
    selected['round_robin'] = dict(placement='0123', tie_count=1)
    first_finish = min(row['temporal_finish_score'][0] for row in rows)
    volume_best = min(row['volume_score'] for row in rows)
    return dict(status='Python predictions only. No gem5 latency results.',
                selections=selected, candidates=rows,
                minimum_predicted_finish=first_finish,
                primary_finish_tie_count=sum(row['temporal_finish_score'][0] == first_finish for row in rows),
                volume_optimal_placements=[row['placement'] for row in rows if row['volume_score'] == volume_best],
                equal_flit_hops=len({r['flit_hops'] for r in rows}) == 1,
                equal_cross_chiplet_flit_hops=len({r['cross_chiplet_flit_hops'] for r in rows}) == 1)


def write_profiles(output, stride=16, accumulator_bytes=4, profile=None):
    output.mkdir(parents=True, exist_ok=True)
    entries = []
    for layout in ('quadrants', 'stripes'):
        for phase in ('sync', 'staggered', 'cyclic', 'cyclic_reverse'):
            spec = build_spec(layout, phase, stride, accumulator_bytes, profile)
            path = output / (spec['name'] + '.json')
            path.write_text(json.dumps(spec, indent=2) + '\n', encoding='utf-8')
            screening = screen(spec)
            (output / (spec['name'] + '.screen.json')).write_text(
                json.dumps(screening, indent=2) + '\n', encoding='utf-8')
            entries.append(dict(name=spec['name'], layout=layout, phase=phase,
                                path=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                foreground_packets=spec['workload']['simulated_foreground_packets'],
                                selections=screening['selections']))
    manifest = dict(format_version=1, packet_count_scale=stride,
                    accumulator_bytes=accumulator_bytes, profiles=entries)
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=HERE / 'profiles_s16')
    parser.add_argument('--packet-scale', type=int, default=16)
    parser.add_argument('--accumulator-bytes', type=int, choices=(2, 4), default=4)
    parser.add_argument('--model-profile', type=Path)
    args = parser.parse_args()
    profile = json.loads(args.model_profile.read_text(encoding='utf-8')) if args.model_profile else None
    manifest = write_profiles(args.output, args.packet_scale, args.accumulator_bytes, profile)
    for entry in manifest['profiles']:
        print(entry['name'], 'packets=', entry['foreground_packets'], entry['selections'])
    print('Generated profiles and static screening. No gem5 runs have been performed.')


if __name__ == '__main__':
    main()
