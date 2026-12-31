"""Install the recorded schedule tester only over known upstream v25.1.0.1 files."""
import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil

HERE = Path(__file__).resolve().parents[1] / "third_party" / "gem5-v25.1.0.1"
HASHES = {
    "cc": ("de82a5c17aaf0001a436423c7ec862d9f2d95b6a902bdc94381906e30bcca267",
           "d72db3ff5ab0e0048ce3e7e6ad2af941cfe70e761dcfcaa663a01fb40c60ae9d"),
    "hh": ("b08a9c4c239aa732231bcd11bc0ecf486c59d4fe23deeb6ab718ad5d9af42b55",
           "ecc9d3d313c4c391dea8c41a529e8f2428b2c44a121b5c539c31442091bfea56"),
    "py": ("136dab89c782598a543587d3e182a7ce7b42b2b5cd44a79263f089dba9a1d181",
           "1da0fc354d3dedf2d75f9c132c65d2366bd2b6cc079ab48d4af22184c4f75bac"),
}


def digest(file):
    if not file.is_file() or file.is_symlink():
        raise SystemExit(f"Expected regular file: {file}")
    return sha256(file.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="gem5 source directory")
    parser.add_argument("--check", action="store_true", help="Inspect only, do not install")
    args = parser.parse_args()
    root = args.root.expanduser().resolve()
    directory = root / "src/cpu/testers/garnet_synthetic_traffic"
    if not directory.resolve().is_relative_to(root):
        raise SystemExit("Tester directory outside source tree")
    pending = []
    for ext, (original, modified) in HASHES.items():
        file = directory / ("GarnetSyntheticTraffic." + ext)
        if digest(HERE / file.name) != modified:
            raise SystemExit(f"Packaged tester checksum mismatch: {file.name}")
        actual = digest(file)
        if actual == modified:
            continue
        if actual != original:
            raise SystemExit(f"Unrecognized local change in {file}. No files written.")
        pending.append((file, original, modified))
    if not pending:
        print("Scheduled tester present. Check the compiled binary with examples/run.py gem5.")
        return
    if args.check:
        raise SystemExit(f"{len(pending)} upstream file(s) need installation. No files written.")
    with TemporaryDirectory(dir=directory) as tmp:
        for file, _, modified in pending:
            stage = Path(tmp) / file.name
            shutil.copyfile(HERE / file.name, stage)
            shutil.copymode(file, stage)
            if digest(stage) != modified:
                raise SystemExit("Staged tester checksum mismatch")
        for file, original, _ in pending:
            if digest(file) != original:
                raise SystemExit(f"File changed during installation: {file}")
            (Path(tmp) / file.name).replace(file)
    print("Scheduled tester installed. Build build/NULL/gem5.opt before simulation.")


if __name__ == "__main__":
    main()
