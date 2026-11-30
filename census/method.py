"""Exact analytical and persistence implementation binding."""

from .source import ROOT, canonical, sha

FILES = (
    "census/source.py",
    "census/geometry.py",
    "census/handoff.py",
    "census/store.py",
    "census/service.py",
    "census/cli.py",
    "census/method.py",
    "requirements.txt",
)


def identity():
    files = {
        name: sha((ROOT / name).read_bytes().replace(b"\r\n", b"\n")) for name in FILES
    }
    return {"sha256": sha(canonical(files)), "files": files}
