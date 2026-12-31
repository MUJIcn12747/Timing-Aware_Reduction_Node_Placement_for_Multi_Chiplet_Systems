"""Validate Garnet's actual per-packet paths and produce run summaries."""
from collections import Counter, defaultdict
import configparser
import csv
import hashlib
import gzip
import io
import json
import re
from pathlib import Path

from common import FLITS, chip, mesh_xy
from common import HERE, validate_spec
from traffic import scheduled_flows

FLIT = re.compile(r'PacketId=(\d+)\s+Id=(\d+).*?Size=(\d+)\s+Vnet=(\d+)'
                  r'.*?Src Router=(\d+).*?Dest Router=(\d+)')
ROUTER = re.compile(r'Router\[(\d+)\] Consuming:')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write_csv(path, header, rows):
    buffer = io.StringIO(newline='')
    writer = csv.writer(buffer, lineterminator='\n')
    writer.writerow(header)
    writer.writerows(rows)
    immutable_write_text(path, buffer.getvalue())


def immutable_write_text(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open('x', encoding='utf-8', newline='') as stream:
            stream.write(content)
        return 'created'
    except FileExistsError:
        if path.read_text(encoding='utf-8') != content:
            raise RuntimeError(f'Existing audit output differs and was preserved: {path}')
        return 'verified'


def stat_table(path):
    stats = {}
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        if line.startswith('system.ruby.network.'):
            parts = line.split()
            if len(parts) >= 2:
                stats[parts[0].removeprefix('system.ruby.network.')] = parts[1]
    return stats


def sha256_file(path):
    digest = hashlib.sha256()
    with (gzip.open(path,'rb') if path.suffix=='.gz' else path.open('rb')) as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def input_fingerprint(case):
    case_bytes = json.dumps({k:v for k,v in case.items() if k != 'scenario'},
                            sort_keys=True, separators=(',', ':')).encode()
    scenario_bytes = json.dumps(case['scenario'], sort_keys=True,
                                separators=(',', ':')).encode()
    return hashlib.sha256(case_bytes+scenario_bytes).hexdigest()


def trace_path(out):
    return out/'trace.log.gz' if (out/'trace.log.gz').is_file() else out/'trace.log'


def verify_config(out, routing, vcs=4, depth=4):
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.read(out / 'config.ini', encoding='utf-8')
    network = cfg['system.ruby.network']
    algorithm = 1 if routing == 'xy' else 0
    require(network.getint('routing_algorithm') == algorithm,
            f'Expected routing algorithm {algorithm}, got {network.get("routing_algorithm")}')
    require(network.get('topology') == 'Mesh_XY', 'Expected Mesh_XY topology')
    require(network.getint('number_of_virtual_networks') == 3 and
            network.getint('vcs_per_vnet') == vcs and network.getint('buffers_per_data_vc')==depth,
            f'Expected three vnets, {vcs} VCs per vnet and {depth} buffers per data VC')
    for index in range(16):
        section = f'system.ruby.l1_cntrl{index}.responseFromCache'
        require(section in cfg and cfg[section].getboolean('ordered') is False,
                f'Expected unordered data vnet at {section}')
    link_endpoints = set()
    for section in network['int_links'].split():
        link = cfg[section]
        a = int(cfg[link['src_node']]['router_id'])
        b = int(cfg[link['dst_node']]['router_id'])
        latency = 1 if chip(a) == chip(b) else 4
        require(int(cfg[link['network_link']]['link_latency']) == latency,
                f'Wrong network link latency {a}->{b}')
        require(int(cfg[link['credit_link']]['link_latency']) == latency,
                f'Wrong credit link latency {a}->{b}')
        require(abs(a % 4-b % 4) + abs(a // 4-b // 4) == 1,
                f'Non-neighbor internal link {a}->{b}')
        if routing == 'table':
            require(int(link.get('weight', -1)) == 1,
                    f'TABLE multipath run requires equal link weights, got {a}->{b} weight={link.get("weight")}')
        link_endpoints.add((a, b))
    require(len(link_endpoints) == 48, 'Expected 48 directed mesh links')
    return link_endpoints


def is_minimal_path(path, src, dst):
    if not path or path[0] != src or path[-1] != dst:
        return False
    distance = abs(src % 4-dst % 4) + abs(src // 4-dst // 4)
    if len(path)-1 != distance:
        return False
    for a, b in zip(path, path[1:]):
        if abs(a % 4-b % 4) + abs(a // 4-b // 4) != 1:
            return False
        if (dst % 4 > src % 4 and b % 4 < a % 4) or (dst % 4 < src % 4 and b % 4 > a % 4):
            return False
        if (dst // 4 > src // 4 and b // 4 < a // 4) or (dst // 4 < src // 4 and b // 4 > a // 4):
            return False
    return True


def analyze_run(out, case, repeat):
    spec = case['scenario']
    validate_spec(spec)
    placement = case['placement']
    routing = case['routing']
    links = verify_config(out, routing, case.get('vcs',4), case.get('depth',4))
    log_text = (out/'simulation.log').read_text(encoding='utf-8', errors='replace')
    require('gem5 version 25.1.0.1' in log_text and
            'Ruby main protocol = Garnet_standalone' in log_text,
            'Wrong gem5 version or Ruby protocol')
    require(json.loads((out/'scenario.json').read_text(encoding='utf-8')) == spec,
            'Saved scenario does not match the planned input')
    flows = scheduled_flows(placement, spec)
    expected_pairs = Counter({(f['src'], f['dst']): f['count'] for f in flows})
    expected_packets = sum(expected_pairs.values())

    paths = defaultdict(list)
    arrivals = {}
    packet_meta = {}
    log = trace_path(out)
    with (gzip.open(log,'rt',errors='replace') if log.suffix=='.gz' else log.open(errors='replace')) as trace:
        for line in trace:
            router_match = ROUTER.search(line)
            received = 'Recieved flit:' in line or 'Received flit:' in line
            if not (router_match or received):
                continue
            match = FLIT.search(line)
            require(match is not None, 'Unrecognized flit record: ' + line[:240])
            packet_id, flit_id, size, vnet, src, dst = map(int, match.groups())
            require(size == FLITS and vnet == 2 and 0 <= flit_id < FLITS,
                    f'Unexpected packet size/vnet/flit {size}/{vnet}/{flit_id}')
            key = (src, dst, packet_id)
            if router_match:
                paths[key, flit_id].append(int(router_match[1]))
            else:
                require((key, flit_id) not in arrivals, f'Duplicate receive {key}/{flit_id}')
                tick = int(line.split(':', 1)[0].strip())
                arrivals[key, flit_id] = tick
                packet_meta[key] = (src, dst)

    receive_pairs = Counter()
    packet_paths = {}
    route_counts = Counter()
    link_flits = Counter()
    all_packet_keys = {key for key, _ in arrivals}
    require(len(arrivals) == expected_packets * FLITS,
            f'Expected {expected_packets*FLITS} received flits, got {len(arrivals)}')
    require(len(all_packet_keys) == expected_packets,
            f'Expected {expected_packets} packets, got {len(all_packet_keys)}')
    for key in all_packet_keys:
        src, dst, _ = key
        flit_paths = []
        for flit_id in range(FLITS):
            flit_key = (key, flit_id)
            require(flit_key in arrivals, f'Missing receive {key}/{flit_id}')
            path = paths.get((key, flit_id), [])
            require(path and is_minimal_path(path, src, dst),
                    f'Invalid route for packet {key} flit {flit_id}: {path}')
            flit_paths.append(tuple(path))
            link_flits.update(zip(path, path[1:]))
        require(all(p == flit_paths[0] for p in flit_paths),
                f'Flits of packet {key} used different paths')
        route = flit_paths[0]
        if routing == 'xy':
            require(list(route) == mesh_xy(src, dst), f'XY path mismatch {src}->{dst}: {route}')
        packet_paths[key] = route
        route_counts[src, dst, route] += 1
        receive_pairs[src, dst] += 1
    require(receive_pairs == expected_pairs,
            f'Per-flow packet mismatch expected={expected_pairs} observed={receive_pairs}')
    require(set(link_flits).issubset(links), 'Observed a flit on a non-existent link')

    stats = stat_table(out / 'stats.txt')
    stat_expected = {
        'packets_injected::total': expected_packets,
        'packets_received::total': expected_packets,
        'flits_injected::total': expected_packets*FLITS,
        'flits_received::total': expected_packets*FLITS,
        'int_link_utilization': sum(link_flits.values()),
    }
    for name, expected in stat_expected.items():
        require(name in stats and abs(float(stats[name])-expected) < 1e-9,
                f'Stat {name}: expected {expected}, got {stats.get(name)}')

    tail_ticks = [arrivals[key, FLITS-1] for key in all_packet_keys]
    ready = [int(t) for block in spec['foreground_blocks'] for t in block['start_by_chiplet']]
    origin = min(ready)
    last_tail_tick = max(tail_ticks)
    batch_cycles = last_tail_tick/1000-origin
    per_flow_routes = defaultdict(set)
    for (src, dst, route), count in route_counts.items():
        per_flow_routes[src, dst].add(route)
    unique_routes = sorted({route for route in packet_paths.values()})
    summary = {
        'stage': case['stage'], 'order': case['order'], 'placement': placement,
        'routing': routing, 'repeat': repeat, 'strategies': case['strategies'],
        'injected_packets': expected_packets, 'received_packets': len(all_packet_keys),
        'received_flits': len(arrivals), 'flit_hops': sum(link_flits.values()),
        'cross_chiplet_flit_hops': sum(n for (a,b), n in link_flits.items() if chip(a) != chip(b)),
        'peak_directed_link_flits': max(link_flits.values(), default=0),
        'last_tail_tick': last_tail_tick, 'foreground_origin_cycle': origin,
        'batch_cycles': batch_cycles, 'unique_packet_routes': len(unique_routes),
        'flows_with_multiple_routes': sum(len(v)>1 for v in per_flow_routes.values()),
        'flow_count': len(expected_pairs), 'trace_bytes': log.stat().st_size,
        'trace_sha256': sha256_file(log),
        'input_fingerprint': input_fingerprint(case),
    }
    if 'vcs' in case:
        summary['vcs'] = case['vcs']
    if 'depth' in case:
        summary['depth'] = case['depth']
    if routing == 'table':
        require(summary['flows_with_multiple_routes'] > 0, 'No flow realized multiple paths')
    route_rows = []
    for (src, dst, route), count in sorted(route_counts.items(), key=lambda x:(x[0][0],x[0][1],x[0][2])):
        route_rows.append([src, dst, '->'.join(map(str, route)), count])
    write_csv(out/'route_counts.csv', ['source','destination','route','packets'], route_rows)
    link_rows = [[a,b,int(chip(a) != chip(b)),link_flits[a,b]] for a,b in sorted(links)]
    write_csv(out/'link_flits.csv', ['source','destination','cross_chiplet','observed_flits'], link_rows)
    immutable_write_text(out/'summary.json', json.dumps(summary, indent=2)+'\n')
    return summary
