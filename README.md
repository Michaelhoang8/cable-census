# Cable Census

Review Calgary traffic-signal locations against the city's published major-road geometry, record explicit decisions, and publish a versioned GIS/CAD handoff. Linked maps keep the publisher location and the authored review layer separate.

**1,822 signals Ã‚Â· 19,416 road segments Ã‚Â· 177,602 original road vertices.** No invented utility assets, electrical connections, surveyed corrections or private streetlight data. The original minimum-spanning-forest study remains at `/legacy/`.

The implementation uses **GDAL, PROJ and GEOS** through pinned Python bindings, plus **ezdxf**. It actually writes and independently checks GeoPackage, DXF and QGIS project files. QGIS and AutoCAD desktop execution is not claimed.

## Run locally

Python 3.13 and Node 24 are used for verification. Node runs the preserved legacy tests, client-state regressions and formatting; the new browser interface has no build step.

```powershell
python -m venv .runtime/venv
.runtime/venv/Scripts/python.exe -m pip install -r requirements.txt
.runtime/venv/Scripts/python.exe serve.py --port 8922 --state .runtime/review
```

On Linux/macOS use `.runtime/venv/bin/python`. Open `http://127.0.0.1:8922`. The service binds only to loopback, uses local files, and needs no account, map tile service, API key or cloud resource. Ordinary runs are offline.

Choose **Review selected asset** to inspect candidates or edit a decision. A coordinate proposal needs an explanatory note and stays within 100 metres of the original. **Inspect proposal** updates the draft map; **Save review** records it. **GIS handoff** publishes the saved revision into an immutable package. Later edits do not alter that package.

## Review and export

- Distances are two-dimensional WGS84 / UTM zone 12N measurements. Original longitude/latitude and decoded source-record hashes remain available.
- Large road gaps, near-equal road candidates and missing equipment attributes are review prompts. The source excludes local-road context; these flags do not establish an asset error.
- Exact endpoint incidence, geometric components, unshared endpoints, near-distinct endpoints, self-intersections and coincident line geometry are checked without snapping. None establishes at-grade road or electrical connectivity.
- GeoPackage separates `signals_source` and `signals_review`; proposal movement lines are explicit. Asset IDs remain text; coordinates, counts and measurements are numeric GIS fields.
- DXF contains metre coordinates, separate source/review layers and source IDs in XDATA. Its mandatory CRS sidecar supplies EPSG:32612; native DXF georeferencing is not assumed.
- Expected revisions reject stale saves. Body-bound request IDs make exact retries idempotent. An OS lifetime lock prevents two owners from recovering the same workspace.

## Source and job context

The frozen snapshot comes from Calgary's [Traffic Signals](https://data.calgary.ca/Health-and-Safety/Traffic-Signals/qr97-4jvx/about_data) and [Major Road Network](https://data.calgary.ca/Transportation-Transit/Major-Road-Network/tqjs-vnhy) datasets under the [Open Government Licence Ã¢â‚¬â€œ City of Calgary](https://data.calgary.ca/stories/s/u45n-7awa/). Exact response pages, count reconciliation, metadata, licence extraction and SHA-256 hashes are retained under `sources/`.

The project follows selected duties in [Greater Sudbury Utilities' GIS Technician posting](https://gsuinc.ca/wp-content/uploads/2026/06/1-GIS-Technician-Posting-External-2026-06-15.pdf): maintaining GIS/CAD asset records, checking field updates and preparing mapping data. **This historical reference closed July 7, 2026.** The date embedded in its filename is filename evidence, not an inferred publication date. It asks for relevant education and two years of experience; this project does not claim employment or certification.

See [job evidence](docs/job-source.json), [provenance](docs/PROVENANCE.md), [geometry/export contract](docs/CONTRACT.md), [architecture](docs/ARCHITECTURE.md), [runbook](docs/RUNBOOK.md), and [interview guide](docs/INTERVIEW.md).

## Verification

```powershell
npm ci
npm test
npm run check
.runtime/venv/Scripts/python.exe -m unittest discover -s tests -p "test_*.py" -v
.runtime/venv/Scripts/python.exe scripts/qualify.py --output .runtime/my-qualification
.runtime/venv/Scripts/python.exe scripts/verify_handoff.py --package .runtime/my-qualification/authored-proposal-handoff.zip --report .runtime/my-verification.json
```

The independent verifier imports no application helpers, GDAL, GEOS, PROJ or ezdxf. It reads publisher JSON, parses GeoPackage WKB and ASCII DXF itself, evaluates a separate WGS84 transverse-Mercator series, and exhaustively searches road segments for a fixed set of signals plus every reviewed asset. DXF coordinates must equal their GeoPackage counterparts exactly. Independent UTM agreement allows 1 mm over this corpus; that is not a survey-accuracy claim.

Qualification runs a real GIS child, changes a review during export, cancels an active child, closes an ownership pipe, rejects an invalid implementation receipt and tests atomic-publication recovery. All authored edits and fault actions are labelled separately from publisher records.

The [workflow](.github/workflows/test.yml) runs Windows/Linux native checks and a real Chromium review/download/conflict workflow. All three jobs passed in [the retained hosted run](https://github.com/Michaelhoang8/cable-census/actions/runs/46346174202). See [hosted evidence](docs/CI-EVIDENCE.md) and [local validation](docs/VALIDATION.md).

The [actual browser download](evidence/browser-handoff.zip) contains a clearly labelled workflow-test proposal, 8 m east and 4 m north of signal `1109001256`. Its [independent verification](evidence/browser-download-verification.json) reconciles all source fields and geometry, the saved revision, the review audit and all eight native accepted files. The publisher location is unchanged; this is not a field correction.

## Running workflows

[Watch the corrected browser workflow](evidence/ci/46347406539/browser-workflow.mp4) (16.32 seconds). The [original WebM](evidence/ci/46347406539/actual-browser-workflow/video/78d1b74b78a4f73d5cca185ba20bfc92.webm), short companion-tab recording, trace, eight PNGs and native export are retained. The MP4 preserves all 408 frames and their presentation times. Earlier successful and failed runs remain available in the evidence history.

These are captures of the actual local application. The [capture manifest](docs/screenshots/manifest.json) binds each image to the client version and records the status-message fix made during browser review. The [browser session](evidence/browser-session.json) distinguishes observed interactions, authored proposals and independent download checks.

The later [note/inspection race correction](evidence/note-inspection-race-followup.json) preserves these captures and their exact client bindings. It changes asynchronous draft ownership, with no map, source-data or native-export change.

![Linked publisher and review maps](docs/screenshots/overview.jpg)

<details>
<summary>Source, proposal, version conflict, native handoff and mobile workflows</summary>

![Publisher datasets and coordinate reference systems](docs/screenshots/source.jpg)

![Selected asset and decoded source attributes](docs/screenshots/asset-record.jpg)

![Authored coordinate proposal before saving](docs/screenshots/proposal.jpg)

![Stale revision rejected while preserving the draft](docs/screenshots/revision-conflict.jpg)

![Saved proposal compared with unchanged source geometry](docs/screenshots/saved-comparison.jpg)

![Road candidates and exact endpoint topology](docs/screenshots/candidates.jpg)

![Completed immutable native GIS and CAD handoff](docs/screenshots/handoff.jpg)

![Linked maps and contextual review on mobile](docs/screenshots/mobile.jpg)

![Saved source and proposal maps stacked on mobile](docs/screenshots/mobile-comparison.jpg)

![Saved review fields and keyboard focus on mobile](docs/screenshots/mobile-editor.jpg)

![Preserved minimum-spanning-forest study](docs/screenshots/legacy.jpg)

</details>

## Original study

The original exact integer minimum-spanning-forest engine and exhaustive fixture tests remain intact. Run `python run.py --port 8000` for its static entry point, or visit `/legacy/` through the GIS server. Both use the bundled fonts and dark presentation. See [original documentation](docs/LEGACY.md).

Application code is MIT licensed. Publisher data and bundled fonts retain separate licences and attribution.
