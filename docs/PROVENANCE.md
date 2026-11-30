# Source provenance

| Layer | Official dataset | Frozen grain |
|---|---|---|
| Traffic Signals | `qr97-4jvx` | 1,822 unique string `unitid` records |
| Major Road Network | `tqjs-vnhy` | 19,416 unique string `segment_id` records, 177,602 line vertices |

Accepted snapshot: `1025d1aeb4811b49b2f53f7b8eaf0635965bbc0bb66974c3d726ff3484aaac28`. `sources/current.txt` points to its content-addressed directory. Its manifest records retrieval time, exact official queries, row/update markers, compressed and expanded byte hashes, ordered key hashes and attribution.

`scripts/acquire.py` fetches counts and distinct-key counts, ordered 5,000-row pages, then counts and metadata again. It requires identical update markers and complete distinct keys before atomically replacing the current pointer. Failed acquisition preserves the previous snapshot. This detects observed paging instability; it does not claim a remote transaction spanning public API calls.

The [Socrata Point specification](https://dev.socrata.com/docs/datatypes/point.html) defines WGS84 longitude/latitude, EPSG:4326. Point geometry also agrees with original coordinate attributes within the declared 1e-9-degree tolerance. All points and lines are bounded to the Calgary source window before projection.

Analysis uses EPSG:32612, WGS84 / UTM zone 12N, explicit longitude-first axis order, and network-disabled PROJ. No NAD83 transformation is inferred. Calgary extends slightly west of the usual zone boundary; one continuous city-wide projected system is used without claiming cadastral or survey accuracy. The independent series follows [Snyder, USGS Professional Paper 1395](https://pubs.usgs.gov/pp/1395/report.pdf), section 8; it is a bounded numerical cross-check, not a replacement for maintained PROJ.

## Licence and authored material

Contains information licensed under the **Open Government Licence – City of Calgary**. [Official terms](https://data.calgary.ca/stories/s/u45n-7awa/) are linked in the manifest. The licence webpage includes signed image URLs and unrelated scripts; acquisition retains only its decoded HTML licence-text components. Original response and extracted-text hashes/lengths are distinguished explicitly. No original whole-page archive is claimed.

No restricted streetlight or design-consultant utility files are used. Original municipal road records may include public road-address ranges; there are no private persons in this dataset.

Coordinate proposals, notes and qualification faults are authored examples, not publisher corrections. Accepted inventories bind the original source snapshot and admitted review revision.

Epilogue and Cousine are locally bundled under SIL Open Font License 1.1. `web/fonts/manifest.json` pins upstream commits, URLs, hashes and original notices. `requirements.txt` pins GIS distributions; each handoff reports actual GDAL, PROJ and GEOS versions.
