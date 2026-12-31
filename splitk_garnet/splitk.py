"""Run from the gem5 source root via run.py, using gem5 v25.1.0.1."""
import argparse
import json
from pathlib import Path
import sys

import m5
from m5.defines import buildEnv

protocol = buildEnv.get('PROTOCOL')
print('Ruby main protocol =', protocol, flush=True)
if '--check-only' in sys.argv:
    print('SPLITK_PROTOCOL=' + str(protocol))
    sys.exit(0)
if protocol != 'Garnet_standalone':
    raise RuntimeError('This experiment requires PROTOCOL=Garnet_standalone')

sys.path.insert(0, str(Path.cwd() / 'configs'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from m5.objects import (AddrRange, GarnetSyntheticTraffic, Root, SrcClockDomain,
                        System, VoltageDomain)
from common import Options
from ruby import Ruby
from traffic import CYCLE_LIMIT, TICKS_PER_CYCLE, chip, source_schedules, workload

parser = argparse.ArgumentParser()
Options.addNoISAOptions(parser)
Ruby.define_options(parser)
parser.add_argument('--placement', default='0000')
parser.add_argument('--scheduled-scenario', choices=('A', 'B'))
parser.add_argument('--scheduled-fg-packets', type=int, default=1)
parser.add_argument('--traffic-json')
parser.add_argument('--splitk-data-depth', type=int, choices=(2,4,8), default=None,
                    help='override per-data-VC buffer depth for the fixed-capacity comparison')
parser.add_argument('--equal-link-weights', action='store_true',
                    help='set all internal Mesh_XY link weights to one for TABLE multipath experiments')
parser.set_defaults(num_cpus=16, num_dirs=16, network='garnet', topology='Mesh_XY',
                    mesh_rows=4, routing_algorithm=1, router_latency=1,
                    link_latency=1, link_width_bits=128, cacheline_size=64,
                    sys_clock='1GHz', ruby_clock='1GHz', mem_type='SimpleMemory',
                    xor_low_bit=0, protocol=protocol)
args = parser.parse_args()
flows = workload(args.placement)
if args.scheduled_fg_packets < 1:
    parser.error('--scheduled-fg-packets must be positive')
stop = CYCLE_LIMIT * TICKS_PER_CYCLE
schedule_by_source = [[] for _ in range(16)]
traffic_spec = None
if args.traffic_json:
    with open(args.traffic_json, encoding='utf-8') as stream:
        traffic_spec = json.load(stream)
elif args.scheduled_scenario:
    bg1_tick, bg2_tick = ((0, 8) if args.scheduled_scenario == 'A' else (8, 0))
    traffic_spec = {
        'foreground_packets': args.scheduled_fg_packets,
        'foreground_period': 1,
        'background': [
            {'src': 1, 'dst': 15, 'count': 2, 'start': bg1_tick, 'period': 1},
            {'src': 8, 'dst': 5, 'count': 2, 'start': bg2_tick, 'period': 1},
        ],
    }

if traffic_spec:
    try:
        schedule_by_source = source_schedules(args.placement, traffic_spec)
        cycles = int(traffic_spec.get('sim_cycles', CYCLE_LIMIT))
        if cycles < 1:
            raise ValueError('sim_cycles must be positive')
        if any(row[0] >= cycles for schedule in schedule_by_source for row in schedule):
            raise ValueError('Requested injection is outside sim_cycles')
        stop = cycles * TICKS_PER_CYCLE
    except (KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))
# v25.1.0.1 compares curTick() with the tester's sim_cycles value.
testers = [GarnetSyntheticTraffic(
    single_dest=flows.get(i, 0),
    num_packets_max=(0 if traffic_spec else int(i in flows)),
    inj_rate=(0.0 if traffic_spec else 1.0),
    traffic_schedule=';'.join(f'{cycle}:{dst}:{count}:{kind}'
                              for cycle, dst, count, kind in schedule_by_source[i]),
    inj_vnet=2, precision=7, block_offset=6,
    num_dest=16, sim_cycles=stop, traffic_type='uniform_random',
) for i in range(16)]
system = System(cpu=testers, mem_ranges=[AddrRange(args.mem_size)],
                cache_line_size=64, mem_mode='timing')
system.voltage_domain = VoltageDomain(voltage=args.sys_voltage)
system.clk_domain = SrcClockDomain(clock=args.sys_clock, voltage_domain=system.voltage_domain)
# The legacy v25.1 Garnet config passes obsolete controller parameters.
# Construct the modern, protocol-prefixed controllers locally.
import importlib
from m5.objects import MessageBuffer, RubyCache, RubySequencer
import m5.objects as objects

def create_standalone(options, full_system, system, dma_ports, bootmem, ruby_system, cpus):
    L1 = objects.Garnet_standalone_L1Cache_Controller
    Directory = objects.Garnet_standalone_Directory_Controller
    sequencers, controllers, directories = [], [], []
    for i in range(16):
        cache = RubyCache(size='64KiB', assoc=2, block_size='64B')
        seq = RubySequencer(version=i, dcache=cache, garnet_standalone=True, ruby_system=ruby_system)
        ctrl = L1(version=i, sequencer=seq, ruby_system=ruby_system,
                  mandatoryQueue=MessageBuffer())
        for name in ('requestFromCache', 'forwardFromCache', 'responseFromCache'):
            buf = MessageBuffer()
            setattr(ctrl, name, buf)
            buf.out_port = ruby_system.network.in_port
        setattr(ruby_system, 'l1_cntrl' + str(i), ctrl)
        controllers.append(ctrl)
        sequencers.append(seq)
    for i in range(16):
        ctrl = Directory(version=i, ruby_system=ruby_system)
        for name in ('requestToDir', 'forwardToDir', 'responseToDir'):
            buf = MessageBuffer()
            setattr(ctrl, name, buf)
            buf.in_port = ruby_system.network.out_port
        setattr(ruby_system, 'dir_cntrl' + str(i), ctrl)
        directories.append(ctrl)
    ruby_system.network.number_of_virtual_networks = 3
    return sequencers, directories, Ruby.create_topology(controllers + directories, options)

importlib.import_module('ruby.Garnet_standalone').create_system = create_standalone
Ruby.create_system(args, False, system)
system.ruby.clk_domain = SrcClockDomain(clock=args.ruby_clock, voltage_domain=system.voltage_domain)
net = system.ruby.network
if args.splitk_data_depth is not None:
    net.buffers_per_data_vc = args.splitk_data_depth
if len(net.routers) != 16 or len(net.int_links) != 48 or len(net.ext_links) != 32:
    raise RuntimeError('Unexpected topology')
if args.equal_link_weights:
    if args.routing_algorithm != 0:
        raise RuntimeError('--equal-link-weights is only valid with TABLE routing (routing_algorithm=0)')
    for link in net.int_links:
        link.weight = 1
    print('TABLE equal-link weights enabled for all internal links', flush=True)
for i, port in enumerate(system.ruby._cpu_ports):
    port.version = i
    testers[i].test = port.in_ports
for link in net.int_links:
    a, b = int(link.src_node.router_id), int(link.dst_node.router_id)
    link.latency = 1 if chip(a) == chip(b) else 4
root = Root(full_system=False, system=system)
m5.ticks.setGlobalFrequency('1ps')
m5.instantiate()
print('Split-K placement:', args.placement, 'source -> destination:', sorted(flows.items()))
if traffic_spec:
    print('Scheduled traffic spec:', json.dumps(traffic_spec, sort_keys=True))
exit_event = m5.simulate(stop + TICKS_PER_CYCLE)
print('Simulation stop tick:', m5.curTick(), exit_event.getCause())
