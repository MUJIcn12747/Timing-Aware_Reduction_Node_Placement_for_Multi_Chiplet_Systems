"""Replay two explicitly named incomplete examples with an extended horizon."""
import subprocess
import tempfile
from pathlib import Path
from model import case, choose
from study import ROOT, GEM, CFG, save, write, check

def counts_at(n, order, seed, stop):
    p = choose(n, order, 'table')[0]['latest']
    s = case(n,order,'table',seed,p)
    s['stop'] = stop
    with tempfile.TemporaryDirectory(prefix='drain-') as tmp:
        path = Path(tmp)
        spec = path/'input.json'
        write(spec,s)
        cmd = ['build/NULL/gem5.opt','-d',tmp,str(CFG),'--case-file',str(spec)]
        r = subprocess.run(cmd,cwd=GEM,capture_output=True,text=True,timeout=240)
        check(r.returncode==0 and 'Network Tester completed simCycles' in r.stdout,r.stderr[-500:])
        stats = {}
        for line in (path/'stats.txt').read_text().splitlines():
            if line.startswith('system.ruby.network.'):
                name,num = line.split()[:2]
                stats[name.split('.')[-1]] = num
        def read(k):
            return int(stats[k+'::total'])
        return dict(n=n,route='table',order=order,seed=seed,policy='latest',
                    stop=stop,expected_packets=196*(n-1),injected=read('packets_injected'),
                    received=read('packets_received'),flits_in=read('flits_injected'),
                    flits_out=read('flits_received'))

def main():
    base = ROOT/'outputs'
    base.mkdir(exist_ok=True)
    d = Path(tempfile.mkdtemp(dir=base,prefix='check-drain-'))
    rows = []
    for n,order,seed in [(8,'F3',503),(16,'F0',307)]:
        for stop in (8192,32768):
            row = counts_at(n,order,seed,stop)
            print(row,flush=True)
            rows.append(row)
    save(d/'drain.csv',rows)
    print(d,flush=True)

if __name__=='__main__':
    main()
