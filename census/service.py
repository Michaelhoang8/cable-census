"""One owned GIS child and atomic accepted-directory publication with restart recovery."""

import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import zipfile
from io import BytesIO

from .method import identity
from .source import ROOT, canonical, decode, sha
from .store import Conflict, Store

LOADED = identity()
EXPECTED = {
    "handoff.gpkg",
    "handoff.dxf",
    "handoff.qgs",
    "quality.json",
    "review.json",
    "source-manifest.json",
    "crs.json",
}


def worker_runtime():
    """Own the real Python process rather than Windows' venv redirector."""
    environment = os.environ.copy()
    environment["PROJ_NETWORK"] = "OFF"
    if os.name == "nt":
        environment["PYTHONPATH"] = os.pathsep.join(
            (str(ROOT), str(Path(sys.prefix) / "Lib/site-packages"))
        )
        return sys._base_executable, environment
    return sys.executable, environment


def verify(directory, receipt):
    manifest_raw = (directory / "manifest.json").read_bytes()
    manifest = decode(manifest_raw)
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema") != 1
        or manifest.get("snapshot") != receipt["snapshot"]
        or manifest.get("review_revision") != receipt["revision"]
        or manifest.get("review_sha256") != sha(canonical(receipt))
        or not isinstance(manifest.get("files"), dict)
        or set(manifest["files"]) != EXPECTED
    ):
        raise ValueError("Accepted handoff receipt or inventory mismatch")
    snapshots = {"manifest.json": manifest_raw}
    for name in sorted(EXPECTED):
        entry = manifest["files"][name]
        if (
            not isinstance(entry, dict)
            or set(entry) != {"bytes", "sha256"}
            or type(entry["bytes"]) is not int
            or not 0 < entry["bytes"] <= 40_000_000
        ):
            raise ValueError("Malformed or oversized handoff member")
        raw = (directory / name).read_bytes()
        if len(raw) != entry["bytes"] or sha(raw) != entry["sha256"]:
            raise ValueError("Accepted handoff bytes changed")
        snapshots[name] = raw
    if decode(snapshots["review.json"]) != receipt:
        raise ValueError("Accepted review differs from admission")
    return manifest, snapshots


class Service:
    def __init__(self, directory, world, start=True):
        self.world = world
        self.store = Store(directory, world)
        self.directory = self.store.directory
        self.accepted = self.directory / "accepted"
        self.staging = self.directory / "staging"
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.cancellations = set()
        self.active = None
        try:
            self.accepted.mkdir(exist_ok=True)
            self.staging.mkdir(exist_ok=True)
            for item in self.store.publications():
                if item["state"] in {"queued", "running"}:
                    accepted = self.accepted / item["id"]
                    if accepted.exists():
                        verify(accepted, self.store.publication(item["id"])["receipt"])
                        self.store.transition(
                            item["id"],
                            "completed",
                            "Recovered verified handoff after atomic publication",
                        )
                    else:
                        self.store.transition(
                            item["id"],
                            "interrupted",
                            "Previous owner ended before an accepted handoff; source and reviews retained",
                        )
        except Exception:
            self.store.close()
            raise
        self.worker = threading.Thread(
            target=self.work, daemon=True, name="owned-gis-export"
        )
        if start:
            self.worker.start()

    def ensure_current(self):
        if self.stop.is_set():
            raise ValueError("Service is closing")
        if identity() != LOADED:
            raise ValueError(
                "Loaded source differs from disk; restart before changing reviews"
            )

    def save(self, value):
        with self.lock:
            self.ensure_current()
            return self.store.save(value)

    def publish(self, value):
        with self.lock:
            self.ensure_current()
            result = self.store.publish(value, LOADED)
            self.wake.set()
            return result

    def cancel(self, identifier):
        with self.lock:
            item = self.store.publication(identifier)
            if item["state"] not in {"queued", "running"}:
                raise Conflict("Handoff is already terminal")
            self.cancellations.add(identifier)
            self.wake.set()

    def work(self):
        while not self.stop.is_set():
            self.wake.wait(0.5)
            self.wake.clear()
            item = next(
                (
                    v
                    for v in reversed(self.store.publications())
                    if v["state"] == "queued"
                ),
                None,
            )
            if item:
                self.execute(item["id"])

    def execute(self, identifier):
        process = None
        directory = self.staging / identifier
        try:
            with self.lock:
                if identifier in self.cancellations or self.stop.is_set():
                    self.store.transition(
                        identifier,
                        "interrupted",
                        "Cancelled before GIS export; review retained",
                    )
                    return
                self.ensure_current()
                self.store.transition(
                    identifier, "running", "Writing GeoPackage, DXF and QGIS handoff"
                )
                receipt = self.store.publication(identifier)["receipt"]
            directory.mkdir(exist_ok=False)
            receipt_file = directory / "admitted.json"
            receipt_file.write_bytes(canonical(receipt) + b"\n")
            log = (directory / "worker.log").open("wb")
            try:
                executable, environment = worker_runtime()
                process = subprocess.Popen(
                    [
                        executable,
                        "-m",
                        "census.cli",
                        "--receipt",
                        str(receipt_file),
                        "--output",
                        str(directory / "output"),
                        "--owned-parent",
                    ],
                    cwd=ROOT,
                    env=environment,
                    stdin=subprocess.PIPE,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
                self.active = process
                (directory / "process.json").write_bytes(
                    canonical({"pid": process.pid, "kind": "owned Python GIS worker"})
                    + b"\n"
                )
                deadline = time.monotonic() + 45
                while process.poll() is None:
                    if self.stop.is_set() or identifier in self.cancellations:
                        process.kill()
                        process.wait(timeout=5)
                        raise InterruptedError(
                            "Handoff cancelled; accepted results and reviews retained"
                        )
                    if time.monotonic() >= deadline:
                        process.kill()
                        process.wait(timeout=5)
                        raise TimeoutError(
                            "GIS export exceeded its 45-second process deadline"
                        )
                    time.sleep(0.05)
                if process.returncode:
                    raise RuntimeError(
                        "GIS writer failed; inspect the retained local worker log"
                    )
            finally:
                if process and process.stdin:
                    process.stdin.close()
                log.close()
            verify(directory / "output", receipt)
            with self.lock:
                self.ensure_current()
                if identifier in self.cancellations:
                    raise InterruptedError(
                        "Handoff cancelled before publication; reviews retained"
                    )
                os.replace(directory / "output", self.accepted / identifier)
                self.store.transition(
                    identifier, "completed", "Immutable handoff accepted"
                )
        except Exception as error:
            with self.lock:
                item = self.store.publication(identifier)
                if item["state"] in {"queued", "running"}:
                    if (self.accepted / identifier).exists():
                        verify(self.accepted / identifier, item["receipt"])
                        self.store.transition(
                            identifier,
                            "completed",
                            "Handoff was published; completion receipt reconciled",
                        )
                    else:
                        self.store.transition(
                            identifier,
                            "interrupted"
                            if isinstance(error, InterruptedError)
                            else "failed",
                            str(error),
                        )
        finally:
            if process and process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            self.active = None
            self.cancellations.discard(identifier)

    def archive(self, identifier):
        item = self.store.publication(identifier)
        if item["state"] != "completed":
            raise Conflict("Only an accepted handoff can be downloaded")
        _, files = verify(self.accepted / identifier, item["receipt"])
        buffer = BytesIO()
        with zipfile.ZipFile(
            buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as package:
            for name, raw in sorted(files.items()):
                package.writestr(name, raw)
        return buffer.getvalue()

    def close(self):
        with self.lock:
            self.stop.set()
            self.wake.set()
        if self.worker.is_alive():
            self.worker.join(timeout=10)
        if self.worker.is_alive():
            raise RuntimeError("Owned GIS worker still active; retaining state lock")
        self.store.close()
