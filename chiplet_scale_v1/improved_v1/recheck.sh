#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
ulimit -c 0
if [[ "${1:-}" == "--full" ]]; then
    python3 -B freeze.py --jobs 4
    python3 -B guarded.py
    python3 -B - <<'PY'
from evaluate import work,HERE
from recover import target,save,read,root,json
previous={}
for group in ['0b37ee7c314b37','712683bdb1d09c']:
    for f in (HERE.parent/'runs'/group).glob('*/case.json'):
        if (f.parent/'result.json').exists():
            s=read(f)
            previous[s['n'],s['phase'],s['route'],s['order'],tuple(s['owners'])]=str(f.parent.relative_to(HERE.parent))
out=target()
for row in read(root()[0]/'decisions.json'):
    t=row['task']
    if t['cohort']=='existing':
        r=work((out,row,previous))
        save(out/('eval_'+'_'.join(str(t[k]) for k in ('n','phase','route','order'))+'.json'),
            json.dumps(r,indent=1,sort_keys=True)+'\n')
PY
    python3 -B recover.py
    python3 -B confirm.py --jobs 4
    python3 -B xy_swap.py --jobs 4
fi
python3 -B compare.py
python3 -B plot.py
