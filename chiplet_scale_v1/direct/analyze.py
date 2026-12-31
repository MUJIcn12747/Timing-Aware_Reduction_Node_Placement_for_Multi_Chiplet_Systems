"""Recompute paired results. Never impute a latency for an undrained run."""
import csv
import sys
from collections import defaultdict
from statistics import mean
from pathlib import Path

def summarize(rows):
    grouped = defaultdict(dict)
    for r in rows:
        n,route,seed = int(r['n']),r['route'],int(r['seed'])
        assert r['status'] in ('ok','incomplete')
        if r['status']=='ok':
            assert int(r['cycles'])==max(int(r['tail']),int(r['local']))
            assert int(r['packets'])==(n-1)*196 and int(r['flits'])==5*int(r['packets'])
            assert int(r['cycles'])<=8192
        else:
            assert not r['cycles']
        group = grouped[n,route,seed,r['order']]
        for p in r['policies'].split('+'):
            assert p not in group
            group[p] = r
    for group in grouped.values():
        assert set(group)=={'volume','latest','gated'}
        r = group['gated']
        assert r is group['latest' if int(r['span'])>int(r['threshold']) else 'volume']
    out = []
    for n,route in sorted(set(k[:2] for k in grouped)):
        seeds = sorted(set(k[2] for k in grouped if k[:2]==(n,route)))
        for seed in ['all']+(seeds if route=='table' else []):
            trials = [g for (m,r,s,o),g in grouped.items()
                      if (n,route)==(m,r) and seed in ('all',s)]
            for strategy in ['gated','latest']:
                def valid(t,p):
                    return t[p]['status']=='ok'
                pairs = [t for t in trials if valid(t,'volume') and valid(t,strategy)]
                def values(p):
                    return [int(t[p]['cycles']) for t in pairs]
                base,policy = values('volume'),values(strategy)
                win = sum(v>b for v,b in zip(base,policy))
                tie = sum(v==b for v,b in zip(base,policy))
                out.append(dict(n=n,route=route,seed=seed,policy=strategy,
                         planned=len(trials),volume_ok=sum(valid(t,'volume') for t in trials),
                         policy_ok=sum(valid(t,strategy) for t in trials),paired=len(pairs),
                         volume_mean=round(mean(base),6) if base else '',
                         policy_mean=round(mean(policy),6) if policy else '',
                         gain_pct=round(100*(1-sum(policy)/sum(base)),6) if pairs else '',
                         wins=win,ties=tie,losses=len(pairs)-win-tie))
    return out

if __name__=='__main__':
    with Path(sys.argv[1]).open(newline='') as f:
        result = summarize(list(csv.DictReader(f)))
    writer = csv.DictWriter(sys.stdout,fieldnames=list(result[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(result)
