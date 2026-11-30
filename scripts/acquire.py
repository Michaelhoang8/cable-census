"""Acquire complete, stably ordered official Calgary pages into an immutable snapshot."""

from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATASETS = {
    "signals": ("qr97-4jvx", "unitid", 10000),
    "roads": ("tqjs-vnhy", "segment_id", 50000),
}
TERMS = "https://data.calgary.ca/stories/s/u45n-7awa/"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fetch(url, maximum=30_000_000):
    with urlopen(
        Request(url, headers={"User-Agent": "CableCensus-source-review/1"}), timeout=40
    ) as response:
        raw = response.read(maximum + 1)
        if len(raw) > maximum:
            raise ValueError(
                "Publisher response exceeds the declared acquisition bound"
            )
        return raw


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


def write(directory, name, raw, url, compressed=False):
    stored = gzip.compress(raw, mtime=0) if compressed else raw
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(stored)
    return {
        "path": name,
        "url": url,
        "bytes": len(stored),
        "sha256": sha(stored),
        "raw_bytes": len(raw),
        "raw_sha256": sha(raw),
    }


def collect(directory, name, dataset, key, bound):
    metadata_url = f"https://data.calgary.ca/api/views/{dataset}.json"
    metadata_raw = fetch(metadata_url)
    metadata = json.loads(metadata_raw)
    base = f"https://data.calgary.ca/resource/{dataset}.json"
    count_url = (
        base
        + "?"
        + urlencode(
            {"$select": f"count(*) as rows,count(distinct {key}) as distinct_ids"}
        )
    )
    count_raw = fetch(count_url)
    count = json.loads(count_raw)[0]
    total = int(count["rows"])
    if not 0 < total <= bound or int(count["distinct_ids"]) != total:
        raise ValueError(f"{name}: count or unique key contract differs")
    files = [
        write(directory, f"{name}/metadata.json", metadata_raw, metadata_url),
        write(directory, f"{name}/count-before.json", count_raw, count_url),
    ]
    observed = []
    for offset in range(0, total, 5000):
        url = (
            base
            + "?"
            + urlencode(
                {"$order": key + " ASC", "$limit": "5000", "$offset": str(offset)}
            )
        )
        raw = fetch(url)
        rows = json.loads(raw)
        if len(rows) != min(5000, total - offset):
            raise ValueError("Incomplete publisher page")
        observed.extend(row[key] for row in rows)
        files.append(write(directory, f"{name}/{offset:06d}.json.gz", raw, url, True))
    ordered = [int(value) for value in observed] if name == "roads" else observed
    if len(set(observed)) != total or ordered != sorted(ordered):
        raise ValueError("Missing, duplicated or out-of-order source key")
    after_raw = fetch(count_url)
    after_meta_raw = fetch(metadata_url)
    after_meta = json.loads(after_meta_raw)
    if json.loads(after_raw) != json.loads(count_raw) or after_meta.get(
        "rowsUpdatedAt"
    ) != metadata.get("rowsUpdatedAt"):
        raise ValueError(
            "Publisher changed during acquisition; retained snapshot is untouched"
        )
    files.extend(
        [
            write(directory, f"{name}/count-after.json", after_raw, count_url),
            write(
                directory, f"{name}/metadata-after.json", after_meta_raw, metadata_url
            ),
        ]
    )
    return {
        "dataset": dataset,
        "title": metadata["name"],
        "key": key,
        "rows": total,
        "rows_updated_at": metadata.get("rowsUpdatedAt"),
        "source_key_sha256": sha(canonical(observed)),
        "files": files,
    }


def main():
    snapshots = ROOT / "sources/snapshots"
    snapshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".acquire-", dir=snapshots) as temporary:
        stage = Path(temporary)
        datasets = {
            name: collect(stage, name, *settings) for name, settings in DATASETS.items()
        }
        # The public story HTML embeds expiring signed image URLs. Retain only
        # its licence HTML components, not page scripts or unrelated tokens.
        terms_raw = fetch(TERMS)
        terms_text = terms_raw.decode("utf-8")
        parts = [
            json.loads(match.group(1))
            for match in re.finditer(
                r'"type":"html","value":("(?:[^"\\]|\\.)*")', terms_text
            )
        ]
        extracted = "\n".join(parts).encode()
        if (
            b"Open Government Licence" not in extracted
            or b"royalty-free" not in extracted
        ):
            raise ValueError(
                "Licence extraction no longer matches the publisher layout"
            )
        licence = write(stage, "licence-extract.html", extracted, TERMS)
        licence.update(
            {
                "extraction": "Decoded html component values only; no page scripts, image URLs or tokens retained",
                "original_response_sha256": sha(terms_raw),
                "original_response_bytes": len(terms_raw),
            }
        )
        manifest = {
            "schema": 1,
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "datasets": datasets,
            "licence": licence,
            "attribution": "Contains information licensed under the Open Government Licence - City of Calgary.",
            "source_crs": "EPSG:4326, GeoJSON longitude/latitude per Socrata datatype specification",
            "metric_crs": "EPSG:32612, WGS84 / UTM zone 12N",
        }
        snapshot = sha(canonical(manifest))
        manifest["snapshot"] = snapshot
        (stage / "manifest.json").write_bytes(canonical(manifest) + b"\n")
        accepted = snapshots / snapshot
        if accepted.exists():
            raise ValueError("Snapshot identity already exists")
        stage.rename(accepted)
        pointer = ROOT / "sources/current.new"
        pointer.write_text(snapshot + "\n", encoding="utf-8")
        os.replace(pointer, ROOT / "sources/current.txt")
        print(
            json.dumps(
                {
                    "snapshot": snapshot,
                    "rows": {key: value["rows"] for key, value in datasets.items()},
                }
            )
        )


if __name__ == "__main__":
    main()
