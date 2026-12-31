"""Shared planning and minimal-route calculations for the multipath study."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REAL = HERE.parent
PROJECT = REAL.parent
sys.path.insert(0, str(REAL))
sys.path.insert(0, str(PROJECT))

from timing_policy import (FALLBACK, MAIN, ORDERS, PERIOD, scenario, choose_timing)
from traffic import FLITS, CHIPLETS, chip, foreground_ready_times, scheduled_flows
from strategy import PLACEMENTS

ROUTES = ('xy', 'table')
ROTATION = '0123'
STAGES = ('smoke','pilot','main','oracle','vc2','vc8','fixed2','fixed8')
CAMPAIGN_SCHEMA = 'multipath_equal_link_weight_v2'


def mesh_xy(src, dst):
    """The dimension-order path used by the current XY experiment."""
    path = [src]
    x, y = src % 4, src // 4
    dx, dy = dst % 4, dst // 4
    while x != dx:
        x += 1 if dx > x else -1
        path.append(4*y+x)
    while y != dy:
        y += 1 if dy > y else -1
        path.append(4*y+x)
    return path


def minimal_next_hops(node, dst):
    """Equal-weight TABLE choices in Mesh_XY that retain shortest distance."""
    x, y = node % 4, node // 4
    dx, dy = dst % 4, dst // 4
    result = []
    if x != dx:
        result.append(node + (1 if dx > x else -1))
    if y != dy:
        result.append(node + (4 if dy > y else -4))
    return result


def route_edge_probabilities(src, dst):
    """Expected edge traversals for TABLE's equal-choice random minimal routing.

    The route table chooses uniformly among minimum-weight next-hop links at
    each router. The resulting complete paths are not generally equiprobable.
    """
    edge_prob = defaultdict(float)

    def visit(node, mass):
        if node == dst:
            return
        choices = minimal_next_hops(node, dst)
        probability = mass / len(choices)
        for nxt in choices:
            edge_prob[node, nxt] += probability
            visit(nxt, probability)

    visit(src, 1.0)
    return dict(edge_prob)


def expected_packet_load(placement, spec):
    """Expected directed-link packet count under equal-choice TABLE routing."""
    load = defaultdict(float)
    for flow in scheduled_flows(placement, spec):
        if flow['kind'] != 'F':
            raise ValueError('Expected foreground-only Split-K traffic')
        for edge, probability in route_edge_probabilities(flow['src'], flow['dst']).items():
            load[edge] += flow['count'] * probability
    return dict(load)


def volume_score_table(placement, spec):
    load = expected_packet_load(placement, spec)
    if not load:
        return 0.0, 0.0
    return round(max(load.values()), 12), round(sum(v*v for v in load.values()), 12)


def choose_volume_table(spec):
    """Choose placement from expected multipath volume only."""
    return min(PLACEMENTS, key=lambda p: (*volume_score_table(p, spec), p))


def choose_timing_table(spec):
    """Existing readiness rule with expected TABLE-volume tie breaking."""
    ready = foreground_ready_times(spec)
    blocks = spec['foreground_blocks']
    counts = [int(b['count']) for b in blocks]
    max_count = max(counts)
    span = max(max(row)-min(row) for row, count in zip(ready, counts) if count == max_count)
    threshold = 2 * FLITS * max_count
    if span <= threshold:
        return FALLBACK
    return min(PLACEMENTS, key=lambda p: (-sum(ready[b][int(c)] for b, c in enumerate(p)),
                                          *volume_score_table(p, spec), p))


def strategy_placements(order):
    spec = scenario(order, MAIN)
    return {
        'round_robin': ROTATION,
        'fixed_2301_reference': FALLBACK,
        'timing_xy': choose_timing(spec),
        'volume_table_expected': choose_volume_table(spec),
        'timing_table_tiebreak': choose_timing_table(spec),
    }


def case_list(stage):
    """Cases are unique per order, placement and routing mode.

    Repetitions are added by the runner and remain separate run directories.
    """
    if stage == 'smoke':
        orders = ('F0',)
        labels = {'timing_xy': choose_timing(scenario('F0', MAIN))}
        route_modes = ('xy', 'table')
        placements_by_order = {o: labels for o in orders}
    elif stage == 'pilot':
        orders = ('F0', 'R0')
        route_modes = ROUTES
        placements_by_order = {
            o: {k: v for k, v in strategy_placements(o).items()
                if k in ('round_robin', 'fixed_2301_reference', 'timing_xy', 'timing_table_tiebreak')}
            for o in orders
        }
    elif stage in ('main','vc2','vc8','fixed2','fixed8'):
        orders = ORDERS
        route_modes = ROUTES
        placements_by_order = {o: strategy_placements(o) for o in orders}
    elif stage == 'oracle':
        orders = ORDERS
        route_modes = ('table',)
        placements_by_order = {o: {f'enumerated_{p}': p for p in PLACEMENTS} for o in orders}
    else:
        raise ValueError(f'Invalid stage {stage}')

    cases = []
    for order in orders:
        spec = scenario(order, MAIN)
        by_placement = defaultdict(list)
        for label, placement in placements_by_order[order].items():
            by_placement[placement].append(label)
        for placement, labels in sorted(by_placement.items()):
            for route_mode in route_modes:
                cases.append({
                    'stage': stage,
                    'order': order,
                    'placement': placement,
                    'routing': route_mode,
                    'strategies': sorted(labels),
                    'scenario': spec,
                })
    if stage in ('vc2','vc8','fixed2','fixed8'):
        for case in cases:
            case['vcs'] = int(stage[-1])
            if stage.startswith('fixed'):
                case['depth'] = 16 // case['vcs']
    return cases


def campaign_id(stage):
    """Stable content ID so changed plans get separate, non-overwriting folders."""
    payload = json.dumps({'schema': CAMPAIGN_SCHEMA, 'stage': stage, 'cases': case_list(stage)}, sort_keys=True,
                         separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()[:16]


def validate_spec(spec):
    ready = foreground_ready_times(spec)
    if len(ready) != 4 or any(len(row) != 4 for row in ready):
        raise ValueError('Expected four by four readiness matrix')
    if any(int(b['period']) != PERIOD for b in spec['foreground_blocks']):
        raise ValueError('Unexpected packet period')
    if spec.get('background'):
        raise ValueError('Multipath v1 is foreground-only')
