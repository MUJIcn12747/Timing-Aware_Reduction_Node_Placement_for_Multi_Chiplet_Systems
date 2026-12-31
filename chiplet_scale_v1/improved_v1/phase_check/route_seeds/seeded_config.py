"""Run the original network, seeding the C rand() used by this TABLE implementation."""
from pathlib import Path
import json
import sys
import ctypes
import m5

config_path = Path(__file__).resolve().parents[3] / "scale_config.py"
case_file = Path(sys.argv[sys.argv.index("--case-file") + 1])
seed_value = json.loads(case_file.read_text())["table_seed"]
assert 0 < seed_value < 2**32
libc = ctypes.CDLL(None)
libc.srand.argtypes = [ctypes.c_uint]
libc.srand.restype = None
original_simulate = m5.simulate

def seeded_simulate(*args, **kw):
    print("TABLE C rand seed =", seed_value, flush=True)
    libc.srand(seed_value)
    return original_simulate(*args, **kw)

m5.simulate = seeded_simulate
exec(compile(config_path.read_text(), str(config_path), "exec"), globals())
