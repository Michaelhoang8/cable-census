"""Real GDAL GeoPackage and DXF handoff, with explicit CRS and source/review separation."""

from datetime import datetime, timezone
from pathlib import Path
import xml.etree.ElementTree as ET

import ezdxf
import numpy as np
import pyogrio
from pyogrio import raw
import pyproj
import shapely
from shapely.geometry import LineString, Point

from .geometry import CRS
from .source import canonical, sha


def write_layer(path, name, geometries, attributes, fields, geometry_type):
    arrays = []
    for field in fields:
        values = [row[field] for row in attributes]
        if field in {"degree", "component", "near_gap_count"}:
            dtype = "int64"
        elif field.endswith("_m") or field in {
            "easting",
            "northing",
            "source_longitude",
            "source_latitude",
        }:
            dtype = "float64"
        else:
            dtype = "object"
        arrays.append(np.asarray(values, dtype=dtype))
    raw.write(
        path,
        np.asarray([geometry.wkb for geometry in geometries], dtype=object),
        arrays,
        fields,
        layer=name,
        driver="GPKG",
        geometry_type=geometry_type,
        crs=CRS,
        dataset_metadata={
            "source": "City of Calgary Open Data",
            "scope": "Public municipal demonstration; review proposals are not surveyed corrections",
        },
    )


def qgis_project(path):
    project = ET.Element(
        "qgis", {"version": "3.40.0", "projectname": "Cable Census handoff"}
    )
    title = ET.SubElement(project, "title")
    title.text = "Calgary signal and major-road review"
    settings = ET.SubElement(project, "projectCrs")
    reference = ET.SubElement(settings, "spatialrefsys", {"nativeFormat": "Wkt"})
    ET.SubElement(reference, "wkt").text = pyproj.CRS(CRS).to_wkt()
    ET.SubElement(reference, "authid").text = CRS
    ET.SubElement(reference, "description").text = "WGS 84 / UTM zone 12N"
    ET.SubElement(reference, "projectionacronym").text = "utm"
    ET.SubElement(reference, "ellipsoidacronym").text = "EPSG:7030"
    ET.SubElement(reference, "geographicflag").text = "false"
    tree = ET.SubElement(
        project,
        "layer-tree-group",
        {"name": "", "checked": "Qt::Checked", "expanded": "1"},
    )
    layers = ET.SubElement(project, "projectlayers")
    for name, geometry, color in [
        ("roads", "Line", "91,110,117,255"),
        ("road_nodes", "Point", "158,139,101,255"),
        ("signals_source", "Point", "239,219,157,255"),
        ("signals_review", "Point", "122,215,209,255"),
        ("review_moves", "Line", "227,128,157,255"),
    ]:
        identity = "cable_" + name
        ET.SubElement(
            tree,
            "layer-tree-layer",
            {
                "id": identity,
                "name": name,
                "checked": "Qt::Checked",
                "expanded": "0",
                "source": f"./handoff.gpkg|layername={name}",
                "providerKey": "ogr",
            },
        )
        layer = ET.SubElement(
            layers,
            "maplayer",
            {
                "type": "vector",
                "geometry": geometry,
                "hasScaleBasedVisibilityFlag": "0",
            },
        )
        ET.SubElement(layer, "id").text = identity
        ET.SubElement(layer, "layername").text = name
        ET.SubElement(layer, "datasource").text = f"./handoff.gpkg|layername={name}"
        ET.SubElement(layer, "provider", {"encoding": "UTF-8"}).text = "ogr"
        renderer = ET.SubElement(
            layer, "renderer-v2", {"type": "singleSymbol", "symbollevels": "0"}
        )
        symbols = ET.SubElement(renderer, "symbols")
        symbol = ET.SubElement(
            symbols,
            "symbol",
            {
                "name": "0",
                "type": "line" if geometry == "Line" else "marker",
                "alpha": "1",
            },
        )
        style = ET.SubElement(
            symbol,
            "layer",
            {
                "class": "SimpleLine" if geometry == "Line" else "SimpleMarker",
                "enabled": "1",
            },
        )
        options = ET.SubElement(style, "Option", {"type": "Map"})
        ET.SubElement(
            options,
            "Option",
            {
                "name": "line_color" if geometry == "Line" else "color",
                "value": color,
                "type": "QString",
            },
        )
        ET.SubElement(
            options,
            "Option",
            {
                "name": "line_width" if geometry == "Line" else "size",
                "value": "0.3" if geometry == "Line" else "2",
                "type": "QString",
            },
        )
    ET.indent(project)
    ET.ElementTree(project).write(path, encoding="utf-8", xml_declaration=True)


def build(directory, world, receipt):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    if receipt["snapshot"] != world.source.snapshot:
        raise ValueError("Handoff receipt belongs to a different source snapshot")
    decisions = receipt["decisions"]
    if not isinstance(decisions, dict) or set(decisions) - set(world.signals):
        raise ValueError("Handoff contains an unknown asset decision")
    for identifier, decision in decisions.items():
        if (
            not isinstance(decision, dict)
            or set(decision) != {"status", "note", "proposed"}
            or decision["status"]
            not in {"unreviewed", "needs_check", "keep", "propose"}
            or not isinstance(decision["note"], str)
            or len(decision["note"]) > 1000
            or any(ord(c) < 32 and c != "\n" for c in decision["note"])
            or (
                decision["status"] == "propose"
                and (decision["proposed"] is None or len(decision["note"].strip()) < 8)
            )
            or (decision["status"] != "propose" and decision["proposed"] is not None)
        ):
            raise ValueError("Malformed handoff decision")
        world.inspect(identifier, decision["proposed"])
    package = directory / "handoff.gpkg"
    doc = ezdxf.new("R2013")
    doc.units = 6
    doc.header["$MEASUREMENT"] = 1
    doc.appids.new("CABLE_CENSUS")
    for name, color in [
        ("ROADS", 8),
        ("SIGNALS_SOURCE", 2),
        ("SIGNALS_REVIEW", 4),
        ("REVIEW_MOVES", 6),
    ]:
        doc.layers.new(name, dxfattribs={"color": color})
    model = doc.modelspace()
    road_attributes = []
    for row, line in zip(world.road_rows, world.roads):
        identifier = row["segment_id"]
        road_attributes.append(
            {
                "asset_id": identifier,
                "name": row["full_name"],
                "length_m": line.length,
                "flags": ",".join(world.road_quality[identifier]["flags"]),
                "source_record_sha256": sha(canonical(row)),
            }
        )
        entity = model.add_lwpolyline(list(line.coords), dxfattribs={"layer": "ROADS"})
        entity.set_xdata("CABLE_CENSUS", [(1000, "road"), (1000, identifier)])
    write_layer(
        package,
        "roads",
        world.roads,
        road_attributes,
        ["asset_id", "name", "length_m", "flags", "source_record_sha256"],
        "LineString",
    )
    (
        original,
        reviewed,
        original_attributes,
        reviewed_attributes,
        moves,
        move_attributes,
    ) = [], [], [], [], [], []
    for identifier, row in world.signals.items():
        source_point = world.points[identifier]
        decision = decisions.get(
            identifier, {"status": "unreviewed", "note": "", "proposed": None}
        )
        proposed = decision["proposed"]
        review_point = source_point if proposed is None else Point(*proposed)
        analysis = world.inspect(identifier, proposed)
        original.append(source_point)
        reviewed.append(review_point)
        source_attributes = {
            "asset_id": identifier,
            "first_road": row["firstroad"],
            "second_road": row["secondroad"],
            "signal_type": row["int_type"],
            "source_longitude": row["longitude"],
            "source_latitude": row["latitude"],
            "source_record_sha256": sha(canonical(row)),
        }
        original_attributes.append(source_attributes)
        reviewed_attributes.append(
            {
                "asset_id": identifier,
                "decision": decision["status"],
                "note": decision["note"],
                "movement_m": analysis["movement_m"],
                "nearest_road": analysis["candidates"][0]["id"],
                "road_gap_m": analysis["nearest_distance_m"],
                "geometry_kind": "authored_proposal"
                if proposed is not None
                else "publisher_location",
                "source_record_sha256": source_attributes["source_record_sha256"],
            }
        )
        for label, point in [
            ("SIGNALS_SOURCE", source_point),
            ("SIGNALS_REVIEW", review_point),
        ]:
            entity = model.add_point(point.coords[0], dxfattribs={"layer": label})
            entity.set_xdata(
                "CABLE_CENSUS",
                [
                    (1000, "signal"),
                    (1000, identifier),
                    (
                        1000,
                        decision["status"]
                        if label == "SIGNALS_REVIEW"
                        else "publisher_location",
                    ),
                ],
            )
        if proposed is not None and source_point.distance(review_point) > 0:
            movement = LineString([source_point.coords[0], review_point.coords[0]])
            moves.append(movement)
            move_attributes.append(
                {"asset_id": identifier, "movement_m": movement.length}
            )
            entity = model.add_lwpolyline(
                list(movement.coords), dxfattribs={"layer": "REVIEW_MOVES"}
            )
            entity.set_xdata(
                "CABLE_CENSUS", [(1000, "proposal_movement"), (1000, identifier)]
            )
    write_layer(
        package,
        "signals_source",
        original,
        original_attributes,
        list(original_attributes[0]),
        "Point",
    )
    write_layer(
        package,
        "signals_review",
        reviewed,
        reviewed_attributes,
        list(reviewed_attributes[0]),
        "Point",
    )
    write_layer(
        package,
        "review_moves",
        moves,
        move_attributes,
        ["asset_id", "movement_m"],
        "LineString",
    )
    nodes = [Point(*row["xy"]) for row in world.nodes]
    node_attributes = [
        {
            "node_id": str(i),
            "degree": row["degree"],
            "component": row["component"],
            "near_gap_count": len(row["near_distinct_nodes"]),
        }
        for i, row in enumerate(world.nodes)
    ]
    write_layer(
        package,
        "road_nodes",
        nodes,
        node_attributes,
        ["node_id", "degree", "component", "near_gap_count"],
        "Point",
    )
    doc.saveas(directory / "handoff.dxf")
    qgis_project(directory / "handoff.qgs")
    for name, value in [
        ("review.json", receipt),
        ("source-manifest.json", world.source.manifest),
        ("quality.json", world.summary),
        (
            "crs.json",
            {
                "authority": CRS,
                "units": "metres",
                "axis_order": ["easting", "northing"],
                "source": "EPSG:4326 longitude/latitude",
                "wkt": pyproj.CRS(CRS).to_wkt(),
                "dxf_scope": "DXF has metre units and projected coordinates; CRS is supplied by this mandatory sidecar, not inferred from native DXF georeferencing.",
            },
        ),
    ]:
        (directory / name).write_bytes(canonical(value) + b"\n")
    manifest = {
        "schema": 1,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "snapshot": world.source.snapshot,
        "review_revision": receipt["revision"],
        "review_sha256": sha(canonical(receipt)),
        "tools": {
            "GDAL": pyogrio.__gdal_version_string__,
            "pyogrio": pyogrio.__version__,
            "PROJ": pyproj.proj_version_str,
            "pyproj": pyproj.__version__,
            "GEOS": shapely.geos_version_string,
            "shapely": shapely.__version__,
            "ezdxf": ezdxf.__version__,
        },
        "layers": {
            "roads": len(world.roads),
            "signals_source": len(original),
            "signals_review": len(reviewed),
            "road_nodes": len(nodes),
            "review_moves": len(moves),
        },
        "attribution": world.source.manifest["attribution"],
        "qgis_scope": "Import-ready relative-path QGIS XML; QGIS GUI execution is not claimed.",
        "files": {
            p.name: {"bytes": p.stat().st_size, "sha256": sha(p.read_bytes())}
            for p in sorted(directory.iterdir())
            if p.is_file()
        },
    }
    (directory / "manifest.json").write_bytes(canonical(manifest) + b"\n")
    return manifest
