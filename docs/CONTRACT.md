# Geometry and handoff contract

## Source and diagnostics

IDs remain strings, including in DXF XDATA. Duplicate IDs, unsupported geometry, missing required display attributes, nonfinite/out-of-window coordinates, empty or zero-length lines and malformed fields reject ingestion. Missing optional equipment attributes remain missing; they do not mean “no equipment.”

Source geometry is 2-D EPSG:4326. PROJ transforms it to EPSG:32612 with `always_xy=True`, no ballpark transformation and network disabled. No elevation, grade, direction, utility connection or survey adjustment is inferred.

Signals use a GEOS spatial index followed by exact point-to-polyline distances. Candidates sort by distance, then numeric ID for exactly equal distances. Up to five are shown within at least 35 m or the nearest distance plus 10 m. They are contextual evidence, not assigned connections.

- `distant_major_road`: nearest major-road distance is strictly greater than 25 m.
- `near_equal_candidates`: second candidate is no more than 1 m farther than the first.
- `missing_equipment_attribute`: a configured pedestrian attribute is absent or empty.
- `coincident_signal`: source signals have exactly equal longitude/latitude pairs.

Road nodes use exact projected start/end coordinates without snapping. Degree counts endpoint incidences; closed lines contribute both ends. Components connect endpoints of each line; interior crossings do not become nodes. Near-gap checks use distinct endpoints within 0.25 m. GEOS checks line simplicity and normalized duplicates. Unshared endpoints can be normal termini or dataset boundaries, not defects.

## Review

Decisions are `unreviewed`, `needs_check`, `keep` or `propose`. Only `propose` may carry a coordinate; it needs a note and stays within 100 m of the source. The source record is never rewritten. The UI distinguishes saved, unsaved and not-yet-inspected coordinates. Input changes do not alter accepted packages.

## Export

| GeoPackage layer | Geometry | Meaning |
|---|---|---|
| `roads` | LineString | Complete projected publisher roads |
| `signals_source` | Point | Original signal locations |
| `signals_review` | Point | Original locations plus admitted proposals |
| `road_nodes` | Point | Exact endpoint incidences/components |
| `review_moves` | LineString | Nonzero original-to-proposal movements |

Measurements and coordinates are Double fields; topology counts/components are Integer; IDs are text. Original latitude/longitude stays separate from projected geometry. Every layer uses EPSG:32612.

DXF R2013 uses `$INSUNITS=6`, source/review layers and `CABLE_CENSUS` XDATA IDs. `crs.json` supplies CRS meaning; no native DXF reader inference is claimed. The QGIS XML uses relative GeoPackage paths and project CRS; only XML/reference validity, not desktop GUI execution, is claimed.

The package contains the source manifest, admitted review, diagnostic summary, CRS and SHA-256 inventory. Download re-verifies all members and creates the ZIP from checked bytes. The independent verifier conserves source IDs/layers/attributes, checks all road/signal coordinates, and reconciles every DXF entity exactly. Exhaustive nearest-segment arithmetic covers fixed deterministic signals plus every reviewed asset; it does not independently prove every GEOS topology predicate.
