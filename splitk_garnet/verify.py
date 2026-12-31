"""Accept only a complete, correctly routed one-batch Garnet trace."""
from collections import Counter, defaultdict
import configparser
import csv
import json
import re
from traffic import FLITS, TICKS_PER_CYCLE, chip, expected_load, route, workload


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def check_config(out):
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.read(out / 'config.ini', encoding='utf-8')
    network = cfg['system.ruby.network']
    require(network['type'] == 'GarnetNetwork' and network['routing_algorithm'] == '1'
            and network['num_rows'] == '4' and network['ni_flit_size'] == '16', 'Wrong network configuration')
    for section in ('system.clk_domain', 'system.ruby.clk_domain'):
        require(int(cfg[section]['clock']) == TICKS_PER_CYCLE, 'Unexpected clock: ' + section)
    links = {}
    for section in network['int_links'].split():
        link = cfg[section]
        a, b = [int(cfg[link[k]]['router_id']) for k in ('src_node', 'dst_node')]
        latency = 1 if chip(a) == chip(b) else 4
        require(len(route(a, b)) == 2, f'Invalid mesh edge {a}->{b}')
        for kind in ('network_link', 'credit_link'):
            require(int(cfg[link[kind]]['link_latency']) == latency, f'Wrong {kind} latency on {a}->{b}')
        links[a, b] = latency
    require(len(links) == 48, 'Expected 48 directed mesh links')
    return links


def check_stats(out, flows):
    stats = {}
    for line in (out / 'stats.txt').read_text().splitlines():
        if line.startswith('system.ruby.network.'):
            key, val, *_ = line.split()
            stats[key.removeprefix('system.ruby.network.')] = val
    for key, expected in [('packets_injected::total', 12), ('packets_received::total', 12),
                          ('flits_injected::total', 60), ('flits_received::total', 60),
                          ('int_link_utilization', 160)]:
        require(key in stats and float(stats[key]) == expected,
                f'{key}: expected {expected}, got {stats.get(key, "missing")}')
    for src, dst in flows.items():
        key = f'data_traffic_distribution.n{src}.n{dst}'
        require(float(stats.get(key, 0)) == 1, f'Missing or repeated data packet {src}->{dst}')


FLIT = re.compile(r'PacketId=(\d+)\s+Id=(\d+).*?Size=(\d+)\s+Vnet=(\d+).*?Src Router=(\d+).*?Dest Router=(\d+)')
ROUTER = re.compile(r'Router\[(\d+)\] Consuming:')
GENERATED = re.compile(r'system\.cpu(\d+): Generated packet with destination (\d+)')


def analyze(out, placement):
    flows = workload(placement)
    links = check_config(out)
    check_stats(out, flows)
    generated, arrivals, packets = Counter(), {}, {}
    paths = defaultdict(list)
    with (out / 'trace.log').open(errors='replace') as trace:
        for line in trace:
            gen = GENERATED.search(line)
            if gen:
                require(int(line.split(':', 1)[0]) == 0, 'Packets must all be offered at tick 0')
                generated[tuple(map(int, gen.groups()))] += 1
                continue
            router = ROUTER.search(line)
            received = 'Recieved flit:' in line or 'Received flit:' in line
            if not (router or received):
                continue
            match = FLIT.search(line)
            require(match, 'Unrecognized flit trace: ' + line[:220])
            packet, flit, size, vnet, src, dst = map(int, match.groups())
            require(size == FLITS and vnet == 2 and flows.get(src) == dst and 0 <= flit < FLITS,
                    f'Unexpected flit {src}->{dst}, vnet {vnet}, size {size}')
            require(packets.setdefault(src, packet) == packet, 'Extra packet from ' + str(src))
            if router:
                paths[src, flit].append(int(router[1]))
            elif received:
                require((src, flit) not in arrivals, 'Duplicate arrival')
                arrivals[src, flit] = int(line.split(':', 1)[0])
    require(generated == Counter(flows.items()), f'Unexpected generator trace: {generated}')
    require(len(arrivals) == 60 and len(set(packets.values())) == 12,
            f'Expected 60 recorded arrivals and 12 packet IDs, got {len(arrivals)} and {len(set(packets.values()))}')
    counts = Counter()
    for (src, flit), tick in arrivals.items():
        path = paths[src, flit]
        require(path == route(src, flows[src]), f'Unexpected router trace {src}, flit {flit}: {path}')
        counts.update(zip(path, path[1:]))
    require(counts == expected_load(flows), 'Link counts disagree with XY prediction')
    cross = sum(n for (a, b), n in counts.items() if chip(a) != chip(b))
    require(cross == 80 and sum(counts.values()) == 160, 'Unexpected flit-hop count')
    tails = {s: arrivals[s, FLITS - 1] for s in flows}
    require(max(tails.values()) == max(arrivals.values()), 'Last arrival is not a tail flit')
    with (out / 'packets.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['block', 'source', 'destination', 'packet_id', 'route', 'tail_tick', 'tail_cycle'])
        for src, dst in flows.items():
            writer.writerow([2*((src//4)%2)+src%2, src, dst, packets[src],
                             '->'.join(map(str, paths[src, 0])), tails[src], tails[src]/TICKS_PER_CYCLE])
    with (out / 'links.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['source', 'destination', 'cross_chiplet', 'latency_cycles', 'observed_flits'])
        for a, b in sorted(links):
            writer.writerow([a, b, int(chip(a) != chip(b)), links[a, b], counts[a, b]])
    result = dict(placement=placement, injected_packets=12, received_packets=12, received_flits=len(arrivals),
                  flit_hops=sum(counts.values()), cross_chiplet_flit_hops=cross,
                  peak_directed_link_flits=max(counts.values()),
                  busiest_links=[f'{a}->{b}' for (a,b),n in sorted(counts.items()) if n == max(counts.values())],
                  last_tail_tick=max(tails.values()), batch_cycles=max(tails.values()) / TICKS_PER_CYCLE)
    (out / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    return result
