"""One source-bound export in an owned process; no listener or native descendants."""

import argparse
import os
from pathlib import Path
import threading
import sys

from .geometry import Geometry
from .handoff import build
from .method import identity
from .source import Source, canonical, decode

LOADED = identity()


def watch_owner():
    while os.read(0, 4096):
        pass
    os._exit(3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--owned-parent", action="store_true")
    args = parser.parse_args()
    if args.owned_parent:
        threading.Thread(target=watch_owner, daemon=True).start()
    receipt = decode(args.receipt.read_bytes())
    if receipt["implementation"] != LOADED or identity() != LOADED:
        raise ValueError("Admitted analytical implementation differs from loaded files")
    (args.output.parent / "child-identity.json").write_bytes(
        canonical(
            {
                "pid": os.getpid(),
                "parent_pid": os.getppid(),
                "executable": sys.executable,
            }
        )
        + b"\n"
    )
    world = Geometry(Source())
    build(args.output, world, receipt)
    if identity() != LOADED:
        raise ValueError(
            "Implementation changed while exporting; output is not accepted"
        )


if __name__ == "__main__":
    main()
