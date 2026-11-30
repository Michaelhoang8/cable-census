"""Bind an actual browser ZIP to raw-source verification and read-only review state."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import tempfile

from verify_handoff import canonical, read_members, sha, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--publication-id", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{32}", args.publication_id):
        raise ValueError("Expected exact publication ID from the download route")
    raw = args.download.read_bytes()
    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary) / "accepted-download.zip"
        path.write_bytes(raw)
        report = verify(path)
        files = read_members(path)
    receipt = json.loads(files["review.json"])
    with closing(
        sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        publication = db.execute(
            "SELECT * FROM publications WHERE id=?", (args.publication_id,)
        ).fetchone()
        if (
            publication is None
            or publication["state"] != "completed"
            or json.loads(publication["receipt"]) != receipt
            or publication["revision"] != receipt["revision"]
        ):
            raise ValueError(
                "Downloaded receipt differs from the completed SQLite publication"
            )
        workspace = dict(db.execute("SELECT * FROM workspace WHERE id=1").fetchone())
        decisions = {
            row["asset_id"]: json.loads(row["payload"])
            for row in db.execute("SELECT * FROM decisions")
        }
        events = [
            dict(row) for row in db.execute("SELECT * FROM events ORDER BY revision")
        ]
        if (
            workspace["snapshot"] != receipt["snapshot"]
            or workspace["revision"] < receipt["revision"]
        ):
            raise ValueError("Workspace snapshot/revision differs")
        if [row["revision"] for row in events] != list(
            range(1, workspace["revision"] + 1)
        ):
            raise ValueError("Review audit revision sequence differs")
        historical, current = {}, {}
        for event in events:
            value = json.loads(event["payload"])
            current[event["asset_id"]] = value
            if event["revision"] <= receipt["revision"]:
                historical[event["asset_id"]] = value
        if historical != receipt["decisions"] or current != decisions:
            raise ValueError(
                "Independent audit replay disagrees with admitted/current decisions"
            )
        states = {
            row[0]: row[1]
            for row in db.execute(
                "SELECT state,count(*) FROM publications GROUP BY state"
            )
        }
    accepted = args.database.parent / "accepted" / args.publication_id
    for name, expected in files.items():
        if (accepted / name).read_bytes() != expected:
            raise ValueError("Native accepted member differs from browser download")
    report.update(
        {
            "browser_download_sha256": sha(raw),
            "browser_download_bytes": len(raw),
            "publication_id": args.publication_id,
            "receipt_sha256": sha(canonical(receipt)),
            "read_only_sqlite_reconciliation": {
                "passed": True,
                "published_revision": receipt["revision"],
                "current_revision": workspace["revision"],
                "review_events": len(events),
                "current_reviewed_assets": len(decisions),
                "publication_states": states,
                "all_native_accepted_members_exact": True,
            },
            "scope_addition": "Actual downloaded ZIP checked from an owned byte snapshot, then matched to completed SQLite receipt, independently replayed review events and native accepted-folder bytes. No database or service changes.",
            "browser_wrapper_sha256": sha(
                Path(__file__).read_bytes().replace(b"\r\n", b"\n")
            ),
        }
    )
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["read_only_sqlite_reconciliation"]))


if __name__ == "__main__":
    main()
