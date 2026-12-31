"""Small, gem5-free checks for planned workloads and multipath scoring."""
from collections import Counter
from pathlib import Path
import uuid

from common import (MAIN, PLACEMENTS, case_list, choose_timing_table,
                    choose_volume_table, route_edge_probabilities, scenario,
                    strategy_placements)
from prepare import check_model, write_manifest
from run_campaign import claim_attempt_directory, execute, validate_fresh_output


def main():
    check_model()
    spec = scenario('F0', MAIN)
    expected = route_edge_probabilities(0, 10)
    assert abs(sum(expected.values())-4.0) < 1e-10
    assert expected[0, 1] == 0.5 and expected[0, 4] == 0.5
    assert choose_volume_table(spec) in PLACEMENTS
    assert choose_timing_table(spec) in PLACEMENTS
    mapping = strategy_placements('F0')
    assert {'round_robin','fixed_2301_reference','timing_xy',
            'volume_table_expected','timing_table_tiebreak'} == set(mapping)
    for stage in ('smoke','pilot','main','oracle'):
        cases = case_list(stage)
        assert len(cases) == len({(c['order'],c['placement'],c['routing']) for c in cases})
        route_counts = Counter(c['routing'] for c in cases)
        if stage in ('smoke','pilot','main'):
            assert route_counts['xy'] == route_counts['table']
    check_immutable_outputs()
    print('PASS multipath_v1 Python-only tests')


def check_immutable_outputs():
    root = Path(__file__).resolve().parents[3]/'outputs'/'tmp'
    token = 'multipath-safe-write-'+uuid.uuid4().hex
    path, status, count = write_manifest('smoke', root, filename_prefix=token+'-repeat-')
    original = path.read_bytes()
    assert status == 'Created' and count == 2
    path_again, status_again, _ = write_manifest('smoke', root, filename_prefix=token+'-repeat-')
    assert path_again == path and status_again == 'Verified existing'
    assert path.read_bytes() == original

    conflict_path, _, _ = write_manifest('smoke', root, filename_prefix=token+'-conflict-')
    conflict_path.chmod(0o666)
    conflict_path.write_bytes(b'keep original plan bytes\n')
    try:
        write_manifest('smoke', root, filename_prefix=token+'-conflict-')
    except RuntimeError:
        pass
    else:
        raise AssertionError('A conflicting immutable plan was accepted')
    assert conflict_path.read_bytes() == b'keep original plan bytes\n'

    base = root/f'{token}-rep_00'
    base.mkdir()
    sentinel = base/'scenario.json'
    sentinel.write_text('{"old":"preserved"}\n', encoding='utf-8')
    assert claim_attempt_directory(base, 0) is None
    next_attempt = claim_attempt_directory(base, 1)
    assert next_attempt == base.with_name(base.name+'_attempt_01')
    assert sentinel.read_text(encoding='utf-8') == '{"old":"preserved"}\n'

    log = next_attempt/'simulation.log'
    log.write_text('existing log must remain\n', encoding='utf-8')
    try:
        validate_fresh_output(next_attempt)
    except RuntimeError as exc:
        assert 'only its two planned input files' in str(exc)
    else:
        raise AssertionError('gem5 output validation accepted a pre-existing simulation log')
    assert log.read_text(encoding='utf-8') == 'existing log must remain\n'
    log.unlink()
    (next_attempt/'case.json').write_text('{}\n', encoding='utf-8')
    (next_attempt/'scenario.json').write_text('{}\n', encoding='utf-8')
    validate_fresh_output(next_attempt)
    (next_attempt/'unplanned.txt').write_text('preserve\n', encoding='utf-8')
    try:
        validate_fresh_output(next_attempt)
    except RuntimeError as exc:
        assert 'only its two planned input files' in str(exc)
    else:
        raise AssertionError('gem5 output validation accepted an unplanned file')
    assert not log.exists()

    # Remove only artifacts created under this unique self-test token.
    (next_attempt/'unplanned.txt').unlink()
    (next_attempt/'case.json').unlink()
    (next_attempt/'scenario.json').unlink()
    next_attempt.rmdir()
    sentinel.unlink()
    base.rmdir()
    path.unlink()
    conflict_path.chmod(0o666)
    conflict_path.unlink()
    print('PASS immutable plan reuse and conflict preservation')
    print('PASS occupied run directories receive a new attempt')
    print('PASS gem5 refuses pre-existing simulation logs')


if __name__ == '__main__':
    main()
