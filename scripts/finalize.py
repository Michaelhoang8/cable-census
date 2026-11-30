"""Inventory exact deliverable working-tree bytes; no Git operations or test claims."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {".git", ".runtime", "runtime", "node_modules", ".ruff_cache", "__pycache__"}
OUTPUT = ROOT / "evidence/file-inventory.json"


def main():
    files = {}
    for path in sorted(ROOT.rglob("*")):
        relative = path.relative_to(ROOT)
        if (
            not path.is_file()
            or any(part in EXCLUDED for part in relative.parts)
            or path == OUTPUT
            or path.suffix == ".pyc"
        ):
            continue
        raw = path.read_bytes()
        if len(raw) >= 50_000_000:
            raise ValueError(f"Deliverable exceeds the 50 MB bound: {relative}")
        files[relative.as_posix()] = {
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    report = {
        "schema": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Exact current deliverable working-tree bytes. No Git-filtered or hosted-execution claim; the inventory excludes itself and documented local dependency/runtime directories.",
        "files": files,
        "file_count": len(files),
        "total_bytes": sum(value["bytes"] for value in files.values()),
    }
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"files": len(files), "bytes": report["total_bytes"]}))


if __name__ == "__main__":
    main()
