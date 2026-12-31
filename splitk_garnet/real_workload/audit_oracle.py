"""Revalidate all raw oracle outputs and summarize observed injection delays."""
import argparse
import contextlib
import csv
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from statistics import mean, median
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from traffic import scheduled_flows
from verify_schedule import verify

runner_spec = importlib.util.spec_from_file_location('model_workload_runner', HERE/'run.py')
runner = importlib.util.module_from_spec(runner_spec)
runner_spec.loader.exec_module(runner)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def percentile(values, fraction):
    return sorted(values)[min(len(values)-1, int((len(values)-1)*fraction))]


def audit(folder):
    marker = json.loads((folder/'complete.json').read_text(encoding='utf-8'))
    plan = json.loads((folder/'plan.json').read_text(encoding='utf-8'))
    with (folder/'results.csv').open(newline='', encoding='utf-8') as stream:
        results = list(csv.DictReader(stream))
    if marker['status'] != 'COMPLETE' or len(results) != marker['result_rows']:
        raise ValueError('Campaign is incomplete or row count disagrees')
    records, binaries = [], set()
    for case in plan['cases']:
        oracle = [r for r in results if r['scenario'] == case['name'] and r['role'] == 'oracle']
        if len(oracle) != 24 or len({r['placement'] for r in oracle}) != 24:
            raise ValueError('Missing or duplicate oracle placement in ' + case['name'])
        for row in oracle:
            placement = row['placement']
            out = folder/'runs'/case['name']/placement
            fingerprint = json.loads((out/'input_fingerprint.json').read_text(encoding='utf-8'))
            for name, expected in fingerprint['versions']['scripts'].items():
                if digest(ROOT/name) != expected:
                    raise ValueError('Core script changed since simulation ' + name)
            if digest(HERE/'run.py') != fingerprint['versions']['real_workload_runner_sha256']:
                raise ValueError('Runner changed since simulation')
            spec = json.loads((out/'scenario.json').read_text(encoding='utf-8'))
            if spec != fingerprint['spec'] or spec != case['spec']:
                raise ValueError('Input mismatch in ' + str(out))
            binaries.add(fingerprint['versions']['binary_sha256'])
            previous = json.loads((out/'scheduled_summary.json').read_text(encoding='utf-8'))
            with contextlib.redirect_stdout(io.StringIO()):
                measured = verify(out)
            if measured != previous:
                raise ValueError('Derived trace summary changed in ' + str(out))
            runner.validate_stats(out, measured)
            metrics = json.loads((out/'run_metrics.json').read_text(encoding='utf-8'))
            if metrics['gem5_return_code'] != 0:
                raise ValueError('Unsuccessful gem5 exit in ' + str(out))
            # Check both policy and oracle rows against the raw trace result.
            for reported in [r for r in results if r['scenario'] == case['name'] and r['placement'] == placement]:
                for column, field in [('batch_cycles','foreground_batch_cycles'),
                                      ('foreground_packets','foreground_packets'),
                                      ('flit_hops','flit_hops'),
                                      ('cross_chiplet_flit_hops','cross_chiplet_flit_hops'),
                                      ('peak_link_flits','peak_directed_link_flits')]:
                    if float(reported[column]) != measured[field]:
                        raise ValueError('CSV field disagrees with raw trace ' + column)
            generation_lags, head_lags, ready_to_head = [], [], []
            latest_generation, latest_head, latest_request = 0, 0, 0
            for flow in scheduled_flows(placement, spec):
                pair = f"{flow['src']}->{flow['dst']}"
                releases = [flow['start']+i*flow['period'] for i in range(flow['count'])]
                generation = measured['injection_cycles'][flow['kind']+':'+pair]
                heads = measured['actual_first_hop_cycles'][pair]
                if not (len(releases) == len(generation) == len(heads)):
                    raise ValueError('Head count mismatch in ' + pair)
                generation_lags.extend(g-r for g,r in zip(generation,releases))
                head_lags.extend(h-g for h,g in zip(heads,generation))
                ready_to_head.extend(h-r for h,r in zip(heads,releases))
                latest_request = max(latest_request,max(releases))
                latest_generation = max(latest_generation,max(generation))
                latest_head = max(latest_head,max(heads))
            records.append(dict(
                scenario=case['name'],placement=placement,batch_cycles=measured['foreground_batch_cycles'],
                last_request_cycle=latest_request,last_generated_cycle=latest_generation,
                last_source_head_cycle=latest_head,
                request_to_generation_mean=mean(generation_lags),request_to_generation_max=max(generation_lags),
                generation_to_source_head_mean=mean(head_lags),generation_to_source_head_max=max(head_lags),
                request_to_source_head_p95=percentile(ready_to_head,0.95),
                local_ready_cycle=measured['foreground_local_ready_cycle'],
                gem5_seconds=metrics['gem5_elapsed_seconds'],
                peak_rss_mib=metrics['gem5_peak_rss_kib']/1024,
                trace_mib=(out/'trace.log').stat().st_size/2**20,
                foreground_packets=measured['foreground_packets'],
                cross_chiplet_flit_hops=measured['cross_chiplet_flit_hops'],
                flit_hops=measured['flit_hops']))
        print('PASS 24 raw traces revalidated for',case['name'],flush=True)
    if len(records) != marker['unique_gem5_runs'] or len(binaries) != 1:
        raise ValueError('Run count or recorded binary consistency failed')
    report = dict(status='PASS',validated_unique_runs=len(records),result_rows=len(results),
                  binary_sha256_recorded=list(binaries),
                  binary_rehashed=False,
                  binary_note='Recorded binary hashes agree. WSL executable is not accessible to this audit process.',
                  new_simulations=0,
                  resource_summary=dict(total_gem5_seconds=sum(r['gem5_seconds'] for r in records),
                                        min_seconds=min(r['gem5_seconds'] for r in records),
                                        median_seconds=median(r['gem5_seconds'] for r in records),
                                        max_seconds=max(r['gem5_seconds'] for r in records),
                                        max_peak_rss_mib=max(r['peak_rss_mib'] for r in records),
                                        total_trace_gib=sum(r['trace_mib'] for r in records)/1024),
                  delay_note='Requested release to tester generation, then to source-router head consumption. '
                             'These markers are not exact NI residence or isolated router queue measurements.',
                  records=records)
    (folder/'audit.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    with (folder/'injection_diagnostics.csv').open('w',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    return report


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--input',type=Path,default=HERE/'results_s16_v1')
    args=parser.parse_args()
    report=audit(args.input.expanduser().resolve())
    print(json.dumps({k:v for k,v in report.items() if k!='records'},indent=2))
