"""Standalone scale variant adapted from splitk.py, using gem5 v25.1.0.1."""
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
from m5.objects import (AddrRange, GarnetSyntheticTraffic, Root, SrcClockDomain,
                        System, VoltageDomain)
from common import Options
from ruby import Ruby

parser=argparse.ArgumentParser()
Options.addNoISAOptions(parser)
Ruby.define_options(parser)
parser.add_argument('--case-file',required=True)
parser.set_defaults(network='garnet', topology='Mesh_XY', router_latency=1, link_latency=1,
    link_width_bits=128, cacheline_size=64, sys_clock='1GHz',ruby_clock='1GHz',
    mem_type='SimpleMemory',xor_low_bit=0,protocol=protocol,vcs_per_vnet=4)
args=parser.parse_args()
spec=json.loads(Path(args.case_file).read_text())
n=spec['n']
assert n in (4,8,16)
total=4*n
cols=4 if n==4 else 8
rows=total//cols
args.num_cpus=args.num_dirs=total
args.mesh_rows=rows
args.routing_algorithm=int(spec['route']=='xy')
def chip(a):
    return (a//cols//2)*(cols//2)+(a%cols//2)
stop=spec['stop']*1000
sources = [[] for _ in range(total)]
for f in sorted(spec['flows'], key=lambda f: (f['start'], f['block'])):
    sources[f['src']].append(f)
assert len(spec['flows']) == len(spec['owners'])*(n-1)
testers=[]
for i in range(total):
    schedule = ';'.join("{start}:{dst}:{count}:F".format(**f) for f in sources[i])
    testers.append(GarnetSyntheticTraffic(single_dest=0,num_packets_max=0,inj_rate=0.0,
        traffic_schedule=schedule, inj_vnet=2,precision=7,block_offset=6,num_dest=total,
        sim_cycles=stop,traffic_type='uniform_random'))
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
    for i in range(total):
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
    for i in range(total):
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

assert len(net.routers)==total and len(net.int_links)==4*total-2*(rows+cols)
assert len(net.ext_links)==2*total
if spec['route']=='table':
    for link in net.int_links:
        link.weight=1
for i, port in enumerate(system.ruby._cpu_ports):
    port.version = i
    testers[i].test = port.in_ports
for link in net.int_links:
    a, b = int(link.src_node.router_id), int(link.dst_node.router_id)
    link.latency = 1 if chip(a) == chip(b) else 4
root = Root(full_system=False, system=system)
m5.ticks.setGlobalFrequency('1ps')
m5.instantiate()

if spec.get('table_seed'):
    import ctypes
    libc = ctypes.CDLL(None)
    libc.srand.argtypes = [ctypes.c_uint]
    libc.srand.restype = None
    libc.srand(spec['table_seed'])
exit_event=m5.simulate(stop+1000)
print('Simulation stop tick:',m5.curTick(),exit_event.getCause())
