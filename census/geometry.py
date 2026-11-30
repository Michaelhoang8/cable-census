"""Declared 2-D GIS diagnostics; no utility or road-routing connectivity inference."""

from collections import Counter, defaultdict
import math

import numpy as np
import pyproj
import shapely
from shapely.geometry import LineString, Point, shape
from shapely.strtree import STRtree

from .source import canonical, sha

CRS = "EPSG:32612"
NEAR_GAP_M = 0.25
DISTANT_SIGNAL_M = 25.0
AMBIGUOUS_MARGIN_M = 1.0
PROPOSAL_LIMIT_M = 100.0


class Geometry:
    def __init__(self, source):
        self.source = source
        self.forward = pyproj.Transformer.from_crs(
            "EPSG:4326", CRS, always_xy=True, allow_ballpark=False
        )
        self.inverse = pyproj.Transformer.from_crs(
            CRS, "EPSG:4326", always_xy=True, allow_ballpark=False
        )
        self.road_rows = source.rows["roads"]
        self.road_ids = [row["segment_id"] for row in self.road_rows]
        self.road_index = {value: i for i, value in enumerate(self.road_ids)}
        self.roads = [
            shapely.transform(
                shape(row["the_geom"]), self.forward.transform, interleaved=False
            )
            for row in self.road_rows
        ]
        self.road_tree = STRtree(self.roads)
        self.signals = {row["unitid"]: row for row in source.rows["signals"]}
        self.points = {
            key: Point(*self.forward.transform(*value["point"]["coordinates"]))
            for key, value in self.signals.items()
        }
        for line in self.roads:
            if (
                not isinstance(line, LineString)
                or line.is_empty
                or not line.is_valid
                or not math.isfinite(line.length)
                or line.length == 0
            ):
                raise ValueError(
                    "Source line is empty, invalid or degenerate; import rejected"
                )
        self.road_quality, self.nodes, self.components = self.topology()
        locations = Counter(
            tuple(value["point"]["coordinates"]) for value in self.signals.values()
        )
        self.quality = {}
        for identifier in self.signals:
            value = self.inspect(identifier)
            if locations[tuple(self.signals[identifier]["point"]["coordinates"])] > 1:
                value["flags"].append("coincident_signal")
            self.quality[identifier] = value
        self.summary = {
            "signals": len(self.signals),
            "road_segments": len(self.roads),
            "road_vertices": sum(len(line.coords) for line in self.roads),
            "signal_flags": dict(
                Counter(flag for row in self.quality.values() for flag in row["flags"])
            ),
            "road_flags": dict(
                Counter(
                    flag for row in self.road_quality.values() for flag in row["flags"]
                )
            ),
            "exact_endpoint_nodes": len(self.nodes),
            "exact_endpoint_components": self.components,
            "projection": {
                "source": "EPSG:4326",
                "metric": CRS,
                "always_xy": True,
                "operation": self.forward.description,
                "pipeline": self.forward.definition,
                "network_enabled": pyproj.network.is_network_enabled(),
            },
            "method": {
                "near_endpoint_gap_m": NEAR_GAP_M,
                "distant_signal_m": DISTANT_SIGNAL_M,
                "ambiguous_nearest_margin_m": AMBIGUOUS_MARGIN_M,
                "proposal_limit_m": PROPOSAL_LIMIT_M,
            },
            "scope": "Major-road contextual review only. Proximity and coincident endpoints do not establish utility connections, road accessibility, grade separation, field accuracy or an asset error.",
        }
        self.summary["quality_sha256"] = sha(
            canonical({"signals": self.quality, "roads": self.road_quality})
        )

    def topology(self):
        endpoints = defaultdict(list)
        for identifier, line in zip(self.road_ids, self.roads):
            endpoints[tuple(line.coords[0])].append((identifier, "start"))
            endpoints[tuple(line.coords[-1])].append((identifier, "end"))
        coordinates = sorted(endpoints)
        indices = {point: i for i, point in enumerate(coordinates)}
        points = [Point(*point) for point in coordinates]
        tree = STRtree(points)
        parents = list(range(len(coordinates)))

        def find(value):
            while parents[value] != value:
                parents[value] = parents[parents[value]]
                value = parents[value]
            return value

        for line in self.roads:
            a, b = (
                find(indices[tuple(line.coords[0])]),
                find(indices[tuple(line.coords[-1])]),
            )
            parents[max(a, b)] = min(a, b)
        nodes = []
        for i, point in enumerate(points):
            neighbours = sorted(
                int(j)
                for j in tree.query(point, predicate="dwithin", distance=NEAR_GAP_M)
                if int(j) != i
            )
            nodes.append(
                {
                    "xy": list(coordinates[i]),
                    "incidences": endpoints[coordinates[i]],
                    "degree": len(endpoints[coordinates[i]]),
                    "near_distinct_nodes": [
                        {"index": j, "distance_m": point.distance(points[j])}
                        for j in neighbours
                    ],
                    "component": find(i),
                }
            )
        duplicate = defaultdict(list)
        for identifier, line in zip(self.road_ids, self.roads):
            duplicate[shapely.normalize(line).wkb].append(identifier)
        quality = {}
        for identifier, line in zip(self.road_ids, self.roads):
            start, end = indices[tuple(line.coords[0])], indices[tuple(line.coords[-1])]
            flags = []
            if nodes[start]["degree"] == 1 or nodes[end]["degree"] == 1:
                flags.append("unshared_endpoint")
            if nodes[start]["near_distinct_nodes"] or nodes[end]["near_distinct_nodes"]:
                flags.append("near_endpoint_gap")
            if not line.is_simple:
                flags.append("self_intersection")
            equivalent = duplicate[shapely.normalize(line).wkb]
            if len(equivalent) > 1:
                flags.append("duplicate_geometry")
            quality[identifier] = {
                "length_m": line.length,
                "start_node": start,
                "end_node": end,
                "flags": flags,
                "coincident_geometry_ids": equivalent if len(equivalent) > 1 else [],
            }
        return quality, nodes, len({find(i) for i in range(len(coordinates))})

    def inspect(self, identifier, proposed=None):
        if identifier not in self.signals:
            raise ValueError("Unknown signal asset ID")
        if proposed is not None and (
            not isinstance(proposed, list)
            or len(proposed) != 2
            or any(type(v) not in (float, int) for v in proposed)
            or not 100000 <= proposed[0] <= 1000000
            or not 5000000 <= proposed[1] <= 6000000
        ):
            raise ValueError("Expected finite Calgary UTM easting and northing")
        original = self.points[identifier]
        point = original if proposed is None else Point(*proposed)
        if (
            not point.is_valid
            or point.is_empty
            or original.distance(point) > PROPOSAL_LIMIT_M
        ):
            raise ValueError("Proposed point exceeds the 100 m review bound")
        nearest = int(self.road_tree.nearest(point))
        distance = point.distance(self.roads[nearest])
        options = [
            int(value)
            for value in self.road_tree.query(
                point, predicate="dwithin", distance=max(35.0, distance + 10.0)
            )
        ]
        ranked = sorted(
            (
                (point.distance(self.roads[index]), int(self.road_ids[index]), index)
                for index in options
            )
        )
        candidates = []
        for gap, _, index in ranked[:5]:
            line = self.roads[index]
            location = line.interpolate(line.project(point))
            candidates.append(
                {
                    "id": self.road_ids[index],
                    "name": self.road_rows[index]["full_name"],
                    "distance_m": gap,
                    "nearest_xy": list(location.coords[0]),
                    "length_m": line.length,
                    "flags": self.road_quality[self.road_ids[index]]["flags"],
                }
            )
        flags = []
        if distance > DISTANT_SIGNAL_M:
            flags.append("distant_major_road")
        if (
            len(candidates) > 1
            and candidates[1]["distance_m"] - candidates[0]["distance_m"]
            <= AMBIGUOUS_MARGIN_M
        ):
            flags.append("near_equal_candidates")
        missing = [
            field
            for field in ["pedbuttons", "ped_timer", "accessible_pedestrian_signal"]
            if not self.signals[identifier].get(field)
        ]
        if missing:
            flags.append("missing_equipment_attribute")
        return {
            "id": identifier,
            "source_xy": list(original.coords[0]),
            "review_xy": list(point.coords[0]),
            "movement_m": original.distance(point),
            "nearest_distance_m": distance,
            "candidates": candidates,
            "missing_fields": missing,
            "flags": flags,
        }

    def bbox_roads(self, bounds, maximum=5000):
        if (
            len(bounds) != 4
            or any(type(v) not in (float, int) or not math.isfinite(v) for v in bounds)
            or not bounds[0] < bounds[2]
            or not bounds[1] < bounds[3]
        ):
            raise ValueError("Invalid metric map bounds")
        indices = sorted(
            (int(v) for v in self.road_tree.query(shapely.box(*bounds))),
            key=lambda i: int(self.road_ids[i]),
        )
        if len(indices) > maximum:
            raise ValueError("Map window has too many road segments; zoom in")
        return [
            {
                "id": self.road_ids[i],
                "name": self.road_rows[i]["full_name"],
                "xy": np.asarray(self.roads[i].coords).tolist(),
            }
            for i in indices
        ]
