"""Execute real bounded GIS publication, cancellation and owner-loss probes."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from census.geometry import Geometry  # noqa: E402
from census.method import identity  # noqa: E402
from census.service import Service, worker_runtime  # noqa: E402
from census.source import Source, canonical, sha  # noqa: E402


def wait_terminal(service, identifier):
    deadline = time.monotonic() + 55
    while time.monotonic() < deadline:
        row = service.store.publication(identifier)
        if row["state"] not in {"queued", "running"}:
            return row
        time.sleep(0.05)
    raise AssertionError("Publication did not reach a terminal state")


def envelope(world, revision=0):
    return {
        "request_id": uuid.uuid4().hex,
        "expected_revision": revision,
        "snapshot": world.source.snapshot,
    }


def run(output):
    output.mkdir(parents=True, exist_ok=False)
    world = Geometry(Source())
    checks = {}
    with tempfile.TemporaryDirectory() as temporary:
        state = Path(temporary) / "state"
        service = Service(state, world)
        try:
            identifier = next(iter(world.signals))
            point = world.quality[identifier]["source_xy"]
            saved = service.save(
                {
                    **envelope(world),
                    "asset_id": identifier,
                    "status": "propose",
                    "note": "Authored qualification proposal: 5 metres east, not a field correction.",
                    "proposed": [point[0] + 5, point[1]],
                }
            )
            request = envelope(world, saved["revision"])
            admitted = service.publish(request)
            # A second review during the build must not alter its admitted receipt.
            service.save(
                {
                    **envelope(world, 1),
                    "asset_id": identifier,
                    "status": "keep",
                    "note": "Later authored review retains the original location.",
                    "proposed": None,
                }
            )
            start = time.monotonic()
            completed = wait_terminal(service, admitted["publication_id"])
            assert completed["state"] == "completed", completed
            assert completed["receipt"]["revision"] == 1
            assert completed["receipt"]["decisions"][identifier]["proposed"] == [
                point[0] + 5,
                point[1],
            ]
            assert service.publish(request) == admitted
            archive = service.archive(admitted["publication_id"])
            (output / "authored-proposal-handoff.zip").write_bytes(archive)
            (output / "publication.json").write_bytes(canonical(completed) + b"\n")
            checks["actual_native_handoff"] = {
                "passed": True,
                "elapsed_seconds_after_admission": time.monotonic() - start,
                "review_revision": 1,
                "later_saved_revision": 2,
                "archive_bytes": len(archive),
                "archive_sha256": sha(archive),
                "idempotent_replay_no_second_job": len(service.store.publications())
                == 1,
            }
            cancelled = service.publish(envelope(world, 2))["publication_id"]
            child_identity = service.staging / cancelled / "child-identity.json"
            deadline = time.monotonic() + 10
            while not child_identity.exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            process = service.active
            assert process is not None, "Owned native GIS child never started"
            observed_child = json.loads(child_identity.read_bytes())
            assert observed_child["pid"] == process.pid, (
                "Process handle does not own the analytical Python PID"
            )
            service.cancel(cancelled)
            row = wait_terminal(service, cancelled)
            assert row["state"] == "interrupted" and process.poll() is not None
            assert (
                len(list(service.accepted.iterdir())) == 1
                and service.store.state()["revision"] == 2
            )
            checks["actual_running_child_cancellation"] = {
                "passed": True,
                "child_pid": process.pid,
                "returncode": process.returncode,
                "child_identity": observed_child,
                "terminal_state": row["state"],
                "accepted_packages": 1,
                "saved_revision": 2,
            }
        finally:
            service.close()
        # A real CLI process exits on owner-pipe EOF, independent of the HTTP loop.
        receipt = {
            "schema": 1,
            "snapshot": world.source.snapshot,
            "revision": 0,
            "decisions": {},
            "implementation": identity(),
        }
        request_path = Path(temporary) / "admitted.json"
        request_path.write_bytes(canonical(receipt))
        with (output / "owner-loss.log").open("wb") as log:
            executable, environment = worker_runtime()
            child = subprocess.Popen(
                [
                    executable,
                    "-m",
                    "census.cli",
                    "--receipt",
                    str(request_path),
                    "--output",
                    str(Path(temporary) / "orphan-output"),
                    "--owned-parent",
                ],
                cwd=ROOT,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                time.sleep(0.3)
                assert child.poll() is None
                child.stdin.close()
                result = child.wait(timeout=10)
                assert result == 3, result
                checks["actual_owner_pipe_eof"] = {
                    "passed": True,
                    "pid": child.pid,
                    "exit_code": result,
                    "scope": "Service-launched CLI EOF guard, not machine power loss",
                }
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)
        # A malformed admitted receipt exercises a real child failure, with no accepted output.
        wrong = {**receipt, "implementation": {"sha256": "invalid"}}
        request_path.write_bytes(canonical(wrong))
        failed = subprocess.run(
            [
                sys.executable,
                "-m",
                "census.cli",
                "--receipt",
                str(request_path),
                "--output",
                str(Path(temporary) / "invalid-output"),
            ],
            cwd=ROOT,
            capture_output=True,
            timeout=20,
        )
        assert (
            failed.returncode != 0 and not (Path(temporary) / "invalid-output").exists()
        )
        (output / "rejected-method.log").write_bytes(failed.stdout + failed.stderr)
        checks["actual_changed_method_rejection"] = {
            "passed": True,
            "returncode": failed.returncode,
            "output_created": False,
        }
    report = {
        "passed": True,
        "source_snapshot": world.source.snapshot,
        "implementation": identity(),
        "checks": checks,
        "fixture_scope": "Coordinate edits, cancellation, owner EOF and invalid receipt are deliberate qualification actions. Publisher observations are never modified.",
    }
    (output / "qualification.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.output)["checks"], indent=2))


if __name__ == "__main__":
    main()
