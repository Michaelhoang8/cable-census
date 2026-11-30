"""Independent raw-publisher / GeoPackage WKB / ASCII DXF reconciliation.

No census, GDAL, GEOS, PROJ or ezdxf imports. The WGS84 transverse-Mercator
series is an independent millimetre-scale check, not a survey transformation.
"""

import argparse
from collections import defaultdict
from contextlib import closing
import gzip
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import struct
import tempfile
import xml.etree.ElementTree as ET
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MEMBERS = {
    "handoff.gpkg",
    "handoff.dxf",
    "handoff.qgs",
    "quality.json",
    "review.json",
    "source-manifest.json",
    "crs.json",
    "manifest.json",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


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


def project(coordinates):
    """Snyder USGS PP1395 UTM series, WGS84, central meridian -111 degrees."""
    xy = np.asarray(coordinates, dtype=np.float64)
    longitude, latitude = np.deg2rad(xy[:, 0]), np.deg2rad(xy[:, 1])
    a, flattening, k0 = 6378137.0, 1 / 298.257223563, 0.9996
    e2 = flattening * (2 - flattening)
    ep2 = e2 / (1 - e2)
    sin, cos, tan = np.sin(latitude), np.cos(latitude), np.tan(latitude)
    n = a / np.sqrt(1 - e2 * sin * sin)
    t, c, aa = tan * tan, ep2 * cos * cos, cos * (longitude - np.deg2rad(-111))
    meridian = a * (
        (1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256) * latitude
        - (3 * e2 / 8 + 3 * e2**2 / 32 + 45 * e2**3 / 1024) * np.sin(2 * latitude)
        + (15 * e2**2 / 256 + 45 * e2**3 / 1024) * np.sin(4 * latitude)
        - 35 * e2**3 / 3072 * np.sin(6 * latitude)
    )
    east = 500000 + k0 * n * (
        aa
        + (1 - t + c) * aa**3 / 6
        + (5 - 18 * t + t * t + 72 * c - 58 * ep2) * aa**5 / 120
    )
    north = k0 * (
        meridian
        + n
        * tan
        * (
            aa * aa / 2
            + (5 - t + 9 * c + 4 * c * c) * aa**4 / 24
            + (61 - 58 * t + t * t + 600 * c - 330 * ep2) * aa**6 / 720
        )
    )
    return np.column_stack((east, north))


def geometry(raw):
    """Decode the exact two-dimensional GeoPackage/WKB Point or LineString profile."""
    require(raw[:2] == b"GP" and raw[2] == 0, "Bad GeoPackage geometry header")
    flags = raw[3]
    require(
        flags & 0b11100000 == 0 and flags & 0b10000 == 0,
        "Unsupported empty/extended geometry",
    )
    endian = "<" if flags & 1 else ">"
    require(struct.unpack(endian + "i", raw[4:8])[0] == 32612, "Geometry CRS differs")
    envelope = (flags >> 1) & 7
    require(envelope in (0, 1), "Only XY envelope is supported")
    offset = 8 + (32 if envelope else 0)
    require(len(raw) > offset + 5 and raw[offset] in (0, 1), "Truncated WKB")
    endian = "<" if raw[offset] else ">"
    kind = struct.unpack(endian + "I", raw[offset + 1 : offset + 5])[0]
    offset += 5
    if kind == 1:
        count = 1
    else:
        require(kind == 2, "Unsupported WKB geometry type")
        count = struct.unpack(endian + "I", raw[offset : offset + 4])[0]
        offset += 4
    require(
        0 < count <= 10000 and len(raw) == offset + 16 * count,
        "WKB shape/length differs",
    )
    coordinates = np.frombuffer(raw, dtype=endian + "f8", offset=offset).reshape(
        count, 2
    )
    require(np.isfinite(coordinates).all(), "Non-finite WKB")
    return kind, coordinates


def load_source():
    pointer = (ROOT / "sources/current.txt").read_text(encoding="utf-8").strip()
    require(
        len(pointer) == 64 and set(pointer) <= set("0123456789abcdef"),
        "Source pointer malformed",
    )
    folder = ROOT / "sources/snapshots" / pointer
    manifest = json.loads((folder / "manifest.json").read_bytes())
    identity = dict(manifest)
    identity.pop("snapshot")
    require(
        sha(canonical(identity)) == pointer == manifest["snapshot"],
        "Source manifest identity mismatch",
    )
    data = {}
    for name, key in (("roads", "segment_id"), ("signals", "unitid")):
        settings = manifest["datasets"][name]
        rows = []
        for entry in sorted(settings["files"], key=lambda value: value["path"]):
            raw = (folder / entry["path"]).read_bytes()
            require(
                sha(raw) == entry["sha256"] and len(raw) == entry["bytes"],
                "Original page bytes differ",
            )
            expanded = gzip.decompress(raw) if entry["path"].endswith(".gz") else raw
            require(
                sha(expanded) == entry["raw_sha256"]
                and len(expanded) == entry["raw_bytes"],
                "Original expanded response differs",
            )
            if entry["path"].endswith(".gz"):
                rows.extend(json.loads(expanded))
        require(
            len(rows) == settings["rows"] and len({v[key] for v in rows}) == len(rows),
            "Source row/key conservation failed",
        )
        require(
            sha(canonical([v[key] for v in rows])) == settings["source_key_sha256"],
            "Source order differs",
        )
        data[name] = rows
    return manifest, data


def read_members(path):
    if path.is_dir():
        return {name: (path / name).read_bytes() for name in MEMBERS}
    raw = path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        require(
            len(archive.namelist()) == len(MEMBERS)
            and set(archive.namelist()) == MEMBERS,
            "ZIP inventory differs",
        )
        require(
            all(0 < v.file_size <= 40_000_000 for v in archive.infolist()),
            "ZIP member bound",
        )
        return {name: archive.read(name) for name in MEMBERS}


def dxf_entities(raw):
    lines = raw.decode("utf-8").splitlines()
    require(len(lines) % 2 == 0, "Odd DXF group-code stream")
    pairs = [
        (int(lines[i].strip()), lines[i + 1].strip()) for i in range(0, len(lines), 2)
    ]
    require(
        any(
            pairs[i] == (9, "$INSUNITS") and pairs[i + 1] == (70, "6")
            for i in range(len(pairs) - 1)
        ),
        "DXF metre units missing",
    )
    inside, current, entities = False, [], []
    for index, pair in enumerate(pairs):
        if pair == (0, "SECTION") and pairs[index + 1] == (2, "ENTITIES"):
            inside = True
            continue
        if not inside:
            continue
        if pair[0] == 0:
            if current:
                entities.append(current)
            current = []
            if pair[1] == "ENDSEC":
                break
        if pair == (2, "ENTITIES") and not current:
            continue
        current.append(pair)
    result = {}
    for entity in entities:
        require(
            entity[0][0] == 0 and entity[0][1] in {"POINT", "LWPOLYLINE"},
            "Unexpected DXF entity",
        )
        values = defaultdict(list)
        for code, value in entity[1:]:
            values[code].append(value)
        require(
            values[1001] == ["CABLE_CENSUS"] and len(values[1000]) in (2, 3),
            "DXF source XDATA missing",
        )
        layer, identifier = values[8][0], values[1000][1]
        require((layer, identifier) not in result, "Duplicate DXF asset entity")
        require(len(values[10]) == len(values[20]), "DXF coordinate component mismatch")
        result[layer, identifier] = np.column_stack(
            ([float(v) for v in values[10]], [float(v) for v in values[20]])
        )
    return result


def verify(path):
    files = read_members(path)
    manifest = json.loads(files["manifest.json"])
    require(
        set(manifest["files"]) == MEMBERS - {"manifest.json"},
        "Handoff member inventory differs",
    )
    for name, entry in manifest["files"].items():
        require(
            sha(files[name]) == entry["sha256"] and len(files[name]) == entry["bytes"],
            "Handoff member hash/size differs",
        )
    receipt = json.loads(files["review.json"])
    source, rows = load_source()
    require(
        json.loads(files["source-manifest.json"]) == source
        and manifest["snapshot"] == receipt["snapshot"] == source["snapshot"],
        "Handoff source differs",
    )
    require(
        manifest["review_sha256"] == sha(canonical(receipt))
        and manifest["review_revision"] == receipt["revision"],
        "Review receipt binding differs",
    )
    method = receipt["implementation"]
    require(
        sha(canonical(method["files"])) == method["sha256"], "Method identity differs"
    )
    require(
        set(method["files"])
        == {
            "census/source.py",
            "census/geometry.py",
            "census/handoff.py",
            "census/store.py",
            "census/service.py",
            "census/cli.py",
            "census/method.py",
            "requirements.txt",
        },
        "Method inventory differs",
    )
    for name, digest in method["files"].items():
        require(
            sha((ROOT / name).read_bytes().replace(b"\r\n", b"\n")) == digest,
            "Method source changed after handoff",
        )
    crs = json.loads(files["crs.json"])
    require(
        crs["authority"] == "EPSG:32612"
        and crs["units"] == "metres"
        and crs["axis_order"] == ["easting", "northing"],
        "CRS sidecar differs",
    )
    qgis = ET.fromstring(files["handoff.qgs"])
    expected_layers = {
        "roads",
        "signals_source",
        "signals_review",
        "review_moves",
        "road_nodes",
    }
    require(
        {v.text for v in qgis.findall("./projectlayers/maplayer/datasource")}
        == {f"./handoff.gpkg|layername={name}" for name in expected_layers},
        "QGIS layer bindings differ",
    )
    roads = {v["segment_id"]: v for v in rows["roads"]}
    signals = {v["unitid"]: v for v in rows["signals"]}
    require(
        not (set(receipt["decisions"]) - set(signals)), "Review contains foreign assets"
    )
    max_projection_error = 0.0
    vertex_count, numeric_count = 0, 0
    gpkg_geometries = {}
    layer_counts = {}
    all_starts, all_ends, owners = [], [], []
    exact_endpoints = defaultdict(list)
    with tempfile.TemporaryDirectory() as temporary:
        db_path = Path(temporary) / "handoff.gpkg"
        db_path.write_bytes(files["handoff.gpkg"])
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            require(
                db.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "GeoPackage SQLite integrity failed",
            )
            layers = {
                v["table_name"]: dict(v)
                for v in db.execute("SELECT * FROM gpkg_geometry_columns")
            }
            require(
                set(layers) == expected_layers
                and all(
                    v["srs_id"] == 32612 and v["column_name"] == "geom"
                    for v in layers.values()
                ),
                "GeoPackage layer/CRS contract differs",
            )
            for name in expected_layers:
                layer_counts[name] = db.execute(
                    f'SELECT count(*) FROM "{name}"'
                ).fetchone()[0]
            require(layer_counts == manifest["layers"], "Layer count manifest differs")
            for row in db.execute("SELECT * FROM roads"):
                identifier = row["asset_id"]
                require(identifier in roads, "Unknown GeoPackage road")
                original = roads[identifier]
                kind, xy = geometry(row["geom"])
                expected = project(original["the_geom"]["coordinates"])
                require(
                    kind == 2 and xy.shape == expected.shape,
                    "Road shape/vertex count differs",
                )
                error = np.max(np.abs(xy - expected))
                max_projection_error = max(max_projection_error, float(error))
                require(
                    error < 0.001,
                    "Independent UTM road projection differs by more than 1 mm",
                )
                length = np.sqrt(np.sum(np.diff(xy, axis=0) ** 2, axis=1)).sum()
                require(
                    abs(length - row["length_m"]) < 1e-8,
                    "Road length accounting differs",
                )
                require(
                    row["name"] == original["full_name"]
                    and row["source_record_sha256"] == sha(canonical(original)),
                    "Road attributes/source binding differ",
                )
                gpkg_geometries["ROADS", identifier] = xy.copy()
                vertex_count += len(xy)
                numeric_count += 2 * len(xy) + 1
                all_starts.extend(xy[:-1])
                all_ends.extend(xy[1:])
                owners.extend([identifier] * (len(xy) - 1))
                exact_endpoints[tuple(xy[0])].append(identifier)
                exact_endpoints[tuple(xy[-1])].append(identifier)
            require(
                layer_counts["roads"]
                == len(roads)
                == len([key for key in gpkg_geometries if key[0] == "ROADS"]),
                "Road IDs/count differ",
            )
            source_schema = {
                v[1]: v[2] for v in db.execute("PRAGMA table_info(signals_source)")
            }
            require(
                source_schema["source_longitude"]
                == source_schema["source_latitude"]
                == "REAL"
                and source_schema["asset_id"] == "TEXT",
                "Signal coordinate/ID SQL types differ",
            )
            for table, layer in (
                ("signals_source", "SIGNALS_SOURCE"),
                ("signals_review", "SIGNALS_REVIEW"),
            ):
                seen = set()
                for row in db.execute(f'SELECT * FROM "{table}"'):
                    identifier = row["asset_id"]
                    require(
                        identifier in signals and identifier not in seen,
                        "Unknown/duplicate signal ID",
                    )
                    seen.add(identifier)
                    original = signals[identifier]
                    kind, xy = geometry(row["geom"])
                    require(kind == 1, "Signal is not Point")
                    expected = project([original["point"]["coordinates"]])
                    decision = receipt["decisions"].get(
                        identifier,
                        {"status": "unreviewed", "note": "", "proposed": None},
                    )
                    if table == "signals_review" and decision["proposed"] is not None:
                        expected = np.asarray([decision["proposed"]], dtype=float)
                        require(
                            decision["status"] == "propose",
                            "Unexpected reviewed coordinate",
                        )
                    error = float(np.max(np.abs(xy - expected)))
                    max_projection_error = max(max_projection_error, error)
                    require(error < 0.001, "Signal source/proposal projection differs")
                    require(
                        row["source_record_sha256"] == sha(canonical(original)),
                        "Signal record hash differs",
                    )
                    if table == "signals_source":
                        require(
                            row["source_longitude"] == float(original["longitude"])
                            and row["source_latitude"] == float(original["latitude"]),
                            "Original geographic attributes differ",
                        )
                        require(
                            row["first_road"] == original["firstroad"]
                            and row["second_road"] == original["secondroad"]
                            and row["signal_type"] == original["int_type"],
                            "Source text attributes differ",
                        )
                    else:
                        require(
                            row["decision"] == decision["status"]
                            and row["note"] == decision["note"],
                            "Saved review attributes differ",
                        )
                        source_xy = gpkg_geometries["SIGNALS_SOURCE", identifier][0]
                        movement = float(np.linalg.norm(xy[0] - source_xy))
                        require(
                            abs(movement - row["movement_m"]) < 1e-8
                            and movement <= 100,
                            "Movement accounting/bound differs",
                        )
                        require(
                            row["geometry_kind"]
                            == (
                                "authored_proposal"
                                if decision["proposed"] is not None
                                else "publisher_location"
                            ),
                            "Geometry provenance label differs",
                        )
                    gpkg_geometries[layer, identifier] = xy.copy()
                    numeric_count += 2
                require(seen == set(signals), "Signal ID conservation failed")
            proposed = {
                key
                for key, value in receipt["decisions"].items()
                if value["proposed"] is not None
                and not np.array_equal(
                    gpkg_geometries["SIGNALS_SOURCE", key],
                    gpkg_geometries["SIGNALS_REVIEW", key],
                )
            }
            seen_moves = set()
            for row in db.execute("SELECT * FROM review_moves"):
                identifier = row["asset_id"]
                require(identifier in proposed, "Unexpected movement entity")
                kind, xy = geometry(row["geom"])
                expected = np.vstack(
                    (
                        gpkg_geometries["SIGNALS_SOURCE", identifier],
                        gpkg_geometries["SIGNALS_REVIEW", identifier],
                    )
                )
                require(
                    kind == 2 and np.array_equal(xy, expected),
                    "Movement line differs from original/proposal pair",
                )
                require(
                    abs(np.linalg.norm(xy[1] - xy[0]) - row["movement_m"]) < 1e-8,
                    "Movement distance differs",
                )
                gpkg_geometries["REVIEW_MOVES", identifier] = xy.copy()
                seen_moves.add(identifier)
            require(seen_moves == proposed, "Movement ID conservation failed")
            node_schema = {
                v[1]: v[2] for v in db.execute("PRAGMA table_info(road_nodes)")
            }
            require(
                all(
                    node_schema[name] == "INTEGER"
                    for name in ("degree", "component", "near_gap_count")
                ),
                "Topology integer SQL types differ",
            )
            require(
                layer_counts["road_nodes"] == len(exact_endpoints),
                "Endpoint node count differs",
            )
            for row in db.execute("SELECT * FROM road_nodes"):
                kind, xy = geometry(row["geom"])
                require(
                    kind == 1
                    and tuple(xy[0]) in exact_endpoints
                    and row["degree"] == len(exact_endpoints[tuple(xy[0])]),
                    "Endpoint incidence accounting differs",
                )
    dxf = dxf_entities(files["handoff.dxf"])
    require(set(dxf) == set(gpkg_geometries), "DXF/GPKG asset layer inventories differ")
    for key, xy in gpkg_geometries.items():
        require(np.array_equal(dxf[key], xy), f"DXF/GPKG coordinates differ: {key}")
    starts, ends = np.asarray(all_starts), np.asarray(all_ends)
    vector = ends - starts
    denominator = np.sum(vector * vector, axis=1)
    owner_ids = np.asarray(owners)
    # Fixed evenly spaced source IDs plus every explicit proposal, not cherry-picked matches.
    chosen = sorted(set(list(signals)[::51]) | set(receipt["decisions"]), key=int)
    nearest_checks = 0
    with tempfile.TemporaryDirectory() as temporary:
        db_path = Path(temporary) / "handoff.gpkg"
        db_path.write_bytes(files["handoff.gpkg"])
        with closing(sqlite3.connect(db_path)) as db:
            db.row_factory = sqlite3.Row
            for identifier in chosen:
                point = gpkg_geometries["SIGNALS_REVIEW", identifier][0]
                fraction = np.divide(
                    np.sum((point - starts) * vector, axis=1),
                    denominator,
                    out=np.zeros_like(denominator),
                    where=denominator != 0,
                )
                points = starts + np.clip(fraction, 0, 1)[:, None] * vector
                distances = np.sqrt(np.sum((points - point) ** 2, axis=1))
                least = float(distances.min())
                tied = np.flatnonzero(np.abs(distances - least) <= 1e-9)
                row = db.execute(
                    "SELECT nearest_road,road_gap_m FROM signals_review WHERE asset_id=?",
                    (identifier,),
                ).fetchone()
                require(
                    abs(row["road_gap_m"] - least) <= 2e-9
                    and row["nearest_road"] in owner_ids[tied],
                    "Independent exhaustive segment search differs",
                )
                nearest_checks += 1
    return {
        "passed": True,
        "snapshot": source["snapshot"],
        "review_revision": receipt["revision"],
        "implementation_sha256": method["sha256"],
        "layer_counts": layer_counts,
        "road_vertices": vertex_count,
        "projected_coordinate_and_length_comparisons": numeric_count,
        "max_independent_utm_axis_error_m": max_projection_error,
        "utm_tolerance_m": 0.001,
        "dxf_entities_exactly_reconciled": len(dxf),
        "nearest_signal_queries_exhaustively_checked": nearest_checks,
        "all_publisher_record_hashes_and_attributes_checked": True,
        "package_member_sha256": {name: sha(raw) for name, raw in files.items()},
        "scope": "Independent raw publisher projection/identity, stdlib SQLite/WKB and ASCII DXF readers, NumPy segment projection, QGIS XML paths. No app helpers or GDAL/PROJ/GEOS/ezdxf imports.",
        "limits": "Not survey validation, road routing, electrical connectivity, QGIS/AutoCAD GUI execution or field correction approval. UTM series agreement is bounded to 1 mm over this corpus; DXF-to-GPKG coordinate equality is exact.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    result = verify(args.package)
    result["verifier_sha256"] = sha(Path(__file__).read_bytes().replace(b"\r\n", b"\n"))
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                key: value
                for key, value in result.items()
                if key != "package_member_sha256"
            }
        )
    )


if __name__ == "__main__":
    main()
