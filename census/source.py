"""Validate and retain exact publisher bytes before building any GIS projection."""

import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()


def decode(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise ValueError("Duplicate JSON key")
            value[key] = item
        return value

    def invalid(_):
        raise ValueError("Non-finite JSON number")

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def coordinate(value):
    if (
        not isinstance(value, list)
        or len(value) != 2
        or any(type(x) not in (int, float) or not math.isfinite(x) for x in value)
    ):
        raise ValueError("Expected finite longitude/latitude pair")
    if not -114.6 <= value[0] <= -113.6 or not 50.6 <= value[1] <= 51.5:
        raise ValueError(
            "Coordinates are outside the declared Calgary source window or axis order"
        )
    return tuple(float(x) for x in value)


def validate_record(name, record):
    if not isinstance(record, dict):
        raise ValueError("Publisher record must be an object")
    key, geometry_key, geometry_type = (
        ("unitid", "point", "Point")
        if name == "signals"
        else ("segment_id", "the_geom", "LineString")
    )
    identifier = record.get(key)
    if not isinstance(identifier, str) or not re.fullmatch(r"[0-9]{1,16}", identifier):
        raise ValueError("Source asset identifier must be a bounded decimal string")
    geometry = record.get(geometry_key)
    if (
        not isinstance(geometry, dict)
        or set(geometry) != {"type", "coordinates"}
        or geometry["type"] != geometry_type
    ):
        raise ValueError("Unexpected source geometry type or missing geometry")
    coordinates = geometry["coordinates"]
    required_text = (
        ("firstroad", "secondroad", "int_type") if name == "signals" else ("full_name",)
    )
    if any(
        not isinstance(record.get(field), str) or not record[field]
        for field in required_text
    ):
        raise ValueError("Required publisher display attribute is missing")
    if name == "signals":
        lon, lat = coordinate(coordinates)
        for field, expected in [("longitude", lon), ("latitude", lat)]:
            value = record.get(field)
            if not isinstance(value, str) or len(value) > 40:
                raise ValueError(
                    "Original coordinate attribute is missing or malformed"
                )
            numeric = float(value)
            if not math.isfinite(numeric) or abs(numeric - expected) > 1e-9:
                raise ValueError("Geometry and original coordinate attributes disagree")
    else:
        if not isinstance(coordinates, list) or not 2 <= len(coordinates) <= 10000:
            raise ValueError("Unsupported source line vertex count")
        for point in coordinates:
            coordinate(point)
    for field, value in record.items():
        if field != geometry_key and (
            not isinstance(value, str)
            or len(value) > 2000
            or any(ord(c) < 32 for c in value)
        ):
            raise ValueError("Unexpected source attribute type or control character")
    return identifier


class Source:
    def __init__(self, directory=None):
        if directory is None:
            pointer = (ROOT / "sources/current.txt").read_text(encoding="utf-8").strip()
            if not re.fullmatch(r"[a-f0-9]{64}", pointer):
                raise ValueError("Invalid source snapshot pointer")
            directory = ROOT / "sources/snapshots" / pointer
        self.directory = Path(directory)
        raw = (self.directory / "manifest.json").read_bytes()
        manifest = decode(raw)
        if not isinstance(manifest, dict) or manifest.get("schema") != 1:
            raise ValueError("Unsupported source manifest")
        identity = dict(manifest)
        self.snapshot = identity.pop("snapshot", None)
        if (
            not isinstance(self.snapshot, str)
            or not re.fullmatch(r"[a-f0-9]{64}", self.snapshot)
            or sha(canonical(identity)) != self.snapshot
        ):
            raise ValueError("Source snapshot identity mismatch")
        if not isinstance(manifest.get("datasets"), dict) or set(
            manifest["datasets"]
        ) != {"signals", "roads"}:
            raise ValueError("Exact source layer inventory required")
        self.bytes = {"manifest.json": raw}
        self.rows = {}
        for name, settings in manifest["datasets"].items():
            if not isinstance(settings, dict):
                raise ValueError("Malformed source layer settings")
            count = settings["rows"]
            if type(count) is not int or not 0 < count <= (
                10000 if name == "signals" else 50000
            ):
                raise ValueError("Source count outside profile")
            expected = {
                f"{name}/{x}"
                for x in [
                    "metadata.json",
                    "metadata-after.json",
                    "count-before.json",
                    "count-after.json",
                ]
            }
            expected.update(
                f"{name}/{offset:06d}.json.gz" for offset in range(0, count, 5000)
            )
            entries = settings.get("files")
            if (
                not isinstance(entries, list)
                or any(not isinstance(v, dict) for v in entries)
                or {v.get("path") for v in entries} != expected
                or len(entries) != len(expected)
            ):
                raise ValueError("Exact publisher-page inventory required")
            rows = []
            for entry in entries:
                if any(
                    type(entry.get(field)) is not int
                    or not 0 < entry[field] <= 40_000_000
                    for field in ("bytes", "raw_bytes")
                ):
                    raise ValueError("Publisher page size outside profile")
                data = (self.directory / entry["path"]).read_bytes()
                if len(data) != entry["bytes"] or sha(data) != entry["sha256"]:
                    raise ValueError("Publisher byte integrity failure")
                if entry["path"].endswith(".gz"):
                    with gzip.GzipFile(fileobj=io.BytesIO(data)) as compressed:
                        expanded = compressed.read(entry["raw_bytes"] + 1)
                else:
                    expanded = data
                if (
                    len(expanded) != entry["raw_bytes"]
                    or sha(expanded) != entry["raw_sha256"]
                ):
                    raise ValueError("Expanded publisher byte integrity failure")
                self.bytes[entry["path"]] = data
            for offset in range(0, count, 5000):
                page = decode(
                    gzip.decompress(self.bytes[f"{name}/{offset:06d}.json.gz"])
                )
                if not isinstance(page, list) or len(page) != min(5000, count - offset):
                    raise ValueError("Publisher page count mismatch")
                rows.extend(page)
            keys = [validate_record(name, row) for row in rows]
            if (
                len(set(keys)) != count
                or sha(canonical(keys)) != settings["source_key_sha256"]
            ):
                raise ValueError("Publisher key identity/count mismatch")
            ordered = [int(v) for v in keys] if name == "roads" else keys
            if ordered != sorted(ordered):
                raise ValueError("Publisher key order mismatch")
            before = decode(self.bytes[f"{name}/metadata.json"])
            after = decode(self.bytes[f"{name}/metadata-after.json"])
            counts = decode(self.bytes[f"{name}/count-before.json"])
            if (
                counts != decode(self.bytes[f"{name}/count-after.json"])
                or int(counts[0]["rows"]) != count
                or int(counts[0]["distinct_ids"]) != count
                or before["rowsUpdatedAt"] != after["rowsUpdatedAt"]
                or before["rowsUpdatedAt"] != settings["rows_updated_at"]
            ):
                raise ValueError("Acquisition reconciliation mismatch")
            self.rows[name] = rows
        licence = manifest["licence"]
        if licence["path"] != "licence-extract.html":
            raise ValueError("Unexpected licence filename")
        data = (self.directory / licence["path"]).read_bytes()
        if len(data) != licence["bytes"] or sha(data) != licence["sha256"]:
            raise ValueError("Licence content identity failure")
        self.bytes[licence["path"]] = data
        self.manifest = manifest

    def record(self, layer, identifier):
        key = "unitid" if layer == "signals" else "segment_id"
        return next(row for row in self.rows[layer] if row[key] == identifier)
