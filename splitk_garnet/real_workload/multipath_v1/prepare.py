"""Create immutable experiment manifests and check the path model."""
import argparse
import json
from pathlib import Path

from common import (HERE, STAGES, PLACEMENTS, case_list, minimal_next_hops,
                    route_edge_probabilities, strategy_placements, validate_spec,
                    campaign_id)
from audit_run import immutable_write_text


def check_model():
    for src in range(16):
        for dst in range(16):
            if src == dst:
                continue
            probs = route_edge_probabilities(src, dst)
            distance = abs(src % 4-dst % 4) + abs(src // 4-dst // 4)
            if abs(sum(probs.values())-distance) > 1e-10:
                raise AssertionError((src, dst, probs, distance))
            for (a, b), probability in probs.items():
                if probability <= 0 or abs(abs(a % 4-b % 4)+abs(a // 4-b // 4)-1) != 0:
                    raise AssertionError(('invalid edge probability', src, dst, a, b, probability))
    if minimal_next_hops(0, 10) != [1, 4]:
        raise AssertionError('Expected two minimal choices from router 0 to 10')
    for stage in STAGES:
        expected_min = {'smoke':2, 'pilot':10, 'oracle':192}.get(stage,40)
        cases = case_list(stage)
        keys = {(x['order'], x['placement'], x['routing']) for x in cases}
        if len(keys) != len(cases) or len(cases) != expected_min:
            raise AssertionError((stage, len(cases), expected_min))
        for case in cases:
            validate_spec(case['scenario'])
            if stage.startswith('fixed') and case['vcs']*case['depth'] != 16:
                raise AssertionError('Incorrect data capacity')
    choices = {order: strategy_placements(order) for order in ('F0', 'F1', 'F2', 'F3',
                                                               'R0', 'R1', 'R2', 'R3')}
    if set(choices) != {'F0','F1','F2','F3','R0','R1','R2','R3'}:
        raise AssertionError('Missing main schedules')
    print('PASS: 240 non-local source/destination expected-route checks')
    print('PASS: all experiment manifests and traffic specifications')
    print('Expected route-aware and timing placements:')
    print(json.dumps(choices, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stage', choices=STAGES)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if args.check:
        check_model()
    if args.stage:
        output, status, count = write_manifest(args.stage)
        print(f'{status} immutable plan with {count} cases at {output}')


def write_manifest(stage, plans_root=None, filename_prefix=''):
    """Create a plan without changing any existing manifest."""
    cases = case_list(stage)
    manifest = {
        'stage': stage,
        'campaign_id': campaign_id(stage),
        'gem5_config': 'Garnet_standalone, Mesh_XY, 4x4, link latency 1/4 cycles, TABLE uses equal internal link weights',
        'xy_routing_algorithm': 1,
        'table_minimal_multipath_algorithm': 0,
        'cases': [{k: v for k, v in c.items() if k != 'scenario'} for c in cases],
    }
    root = Path(plans_root) if plans_root is not None else HERE / 'plans'
    output = root / f'{filename_prefix}{stage}-{manifest["campaign_id"]}.json'
    status = immutable_write_text(output, json.dumps(manifest, indent=2) + '\n')
    return output, 'Created' if status == 'created' else 'Verified existing', len(cases)


if __name__ == '__main__':
    main()
