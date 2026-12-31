"""Hold C1 fixed while varying other blocks on the 16-chiplet XY mesh."""
from probe import HERE,test,export,ProcessPoolExecutor
if __name__=='__main__':
    with ProcessPoolExecutor(3) as pool:
        rows=list(pool.map(test,[(16,'matched',s) for s in ('1','12','13')]))
    export(HERE,'control',rows)
    for r in rows: print(r['active'],r['last'],r['idle'])
