"""Test the verifier with synthetic fixtures. No gem5 measurements are produced."""
import configparser
from itertools import product
from pathlib import Path
import sys
from contextlib import contextmanager
import shutil
from uuid import uuid4

sys.dont_write_bytecode = True
from traffic import FLITS, chip, expected_load, route, workload
from verify import analyze


@contextmanager
def synthetic_directory():
    parent = Path(__file__).resolve().parent
    out = parent / ('synthetic_test_' + uuid4().hex)
    out.mkdir()  # Default permissions also work with Windows controlled execution.
    try:
        yield out
    finally:
        if out.resolve().parent != parent or not out.name.startswith('synthetic_test_'):
            raise RuntimeError('Refusing to remove an unexpected test directory')
        shutil.rmtree(out)

def fixture(out, placement):
    flows = workload(placement)
    cfg = configparser.ConfigParser()
    cfg['system.ruby.network'] = dict(type='GarnetNetwork', routing_algorithm='1',
                                     num_rows='4', ni_flit_size='16', int_links='')
    for name in ('system.clk_domain', 'system.ruby.clk_domain'):
        cfg[name] = dict(clock='1000')
    for router in range(16):
        cfg[f'r{router}'] = dict(router_id=str(router))
    names = []
    for a in range(16):
        for b in range(16):
            if len(route(a, b)) != 2:
                continue
            name = f'l{a}_{b}'
            names.append(name)
            cfg[name] = dict(src_node=f'r{a}', dst_node=f'r{b}',
                             network_link=name+'n', credit_link=name+'c')
            for suffix in ('n', 'c'):
                cfg[name+suffix] = dict(link_latency=str(1 if chip(a) == chip(b) else 4))
    cfg['system.ruby.network']['int_links'] = ' '.join(names)
    with (out / 'config.ini').open('w') as f:
        cfg.write(f)
    stats = dict(packets_injected__total=12, packets_received__total=12,
                 flits_injected__total=60, flits_received__total=60,
                 int_link_utilization=160)
    lines = [f'system.ruby.network.{k.replace("__", "::")} {v}' for k, v in stats.items()]
    lines += [f'system.ruby.network.data_traffic_distribution.n{s}.n{d} 1' for s,d in flows.items()]
    (out / 'stats.txt').write_text('\n'.join(lines)+'\n')
    trace = []
    for packet, (src, dst) in enumerate(flows.items()):
        trace.append(f'0: system.cpu{src}: Generated packet with destination {dst}, embedded in address 0')
        for flit in range(FLITS):
            text = (f'[flit:: PacketId={packet} Id={flit} Type=1 Size=5 Vnet=2 VC=8 '
                    f'Src NI={src} Src Router={src} Dest NI={dst} Dest Router={dst} Set Time=0 Width=128 ]')
            for step, router in enumerate(route(src, dst)):
                trace.append(f'{(step+flit+1)*1000}: system.ruby.network: Router[{router}] Consuming:North Width: 128 Flit:{text}')
            trace.append(f'{(len(route(src, dst))+flit+2)*1000}: system.ruby.network.netifs{dst}: Recieved flit:{text}')
    (out / 'trace.log').write_text('\n'.join(trace)+'\n')


def main():
    for ids in product('0123', repeat=4):
        counts = expected_load(workload(''.join(ids)))
        assert sum(counts.values()) == 160
        assert sum(n for (a,b),n in counts.items() if chip(a) != chip(b)) == 80
    with synthetic_directory() as temp:
        out = Path(temp)
        for placement in ('0000', '0123'):
            fixture(out, placement)
            result = analyze(out, placement)
            assert result['received_flits'] == 60
            assert result['batch_cycles'] == 11
        mutations = {
            'missing flit': lambda text: '\n'.join(line for line in text.splitlines() if not ('Recieved flit:' in line and 'PacketId=0 Id=0 ' in line)),
            'wrong route': lambda text: text.replace('Router[2]', 'Router[15]', 1),
            'delayed generation': lambda text: text.replace('0: system.cpu2:', '1000: system.cpu2:', 1),
        }
        for name, mutate in mutations.items():
            fixture(out, '0000')
            trace = out / 'trace.log'
            trace.write_text(mutate(trace.read_text()))
            try:
                analyze(out, '0000')
            except ValueError:
                print('PASS rejection:', name)
            else:
                raise AssertionError('Verifier accepted ' + name)
    print('PASS synthetic verifier tests and static invariants for 256 placements')
    print('These tests do not run gem5 or provide measured network latency.')


if __name__ == '__main__':
    main()
