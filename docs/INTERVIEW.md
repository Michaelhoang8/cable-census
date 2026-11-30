# Explaining the project

“I built a GIS handoff review tool with real Calgary signal and major-road data. The interesting part is keeping source truth, proposals and exported files consistent. I validate the publisher snapshot, transform it with PROJ, inspect geometry with GEOS and let a reviewer record an explicit decision. Original and reviewed coordinates stay visible side by side. A saved revision becomes a GeoPackage, DXF and QGIS project. I tested concurrent edits, retries and interrupted publication, and wrote a separate parser to check the native exports against raw data.”

Demonstrate a source record, a labelled proposal, its saved revision and the handoff. Use two tabs to show a stale-save conflict. Explain that a large gap to a major-road dataset does not establish a misplaced signal: local streets are missing from that context.

**Why this CRS?** Source coordinates are WGS84 longitude/latitude. EPSG:32612 gives one explicit metric system for analysis and CAD. Calgary extends slightly beyond its nominal zone boundary; it is not a survey-accuracy claim or an invented NAD83 transformation.

**What is topology here?** Exact endpoint incidence and geometric components. Interior crossings do not imply junctions, grade separation or electrical connectivity. Near gaps and duplicates remain review prompts.

**Why separate layers?** An authored proposal is not a publisher correction. Original locations, reviewed locations and movement lines remain independently inspectable.

**What makes retries safe?** Each request ID binds its full body and expected revision. Identical retries reuse the original result; changed content conflicts. Publication captures its revision before the worker starts.

**What if the process dies?** Incomplete staging stays unaccepted. A verified folder is atomically renamed before SQLite completion. Restart reconciles that exact boundary. An OS lock prevents concurrent owners; a private pipe terminates an orphaned analytical child.

**How independent are the checks?** The verifier imports neither the app nor its GIS readers. It parses publisher JSON, WKB and DXF, uses a separate UTM series, compares every exported coordinate, and exhaustively searches segments for fixed signals plus reviewed assets. This does not independently establish physical asset accuracy or every GEOS predicate.

This is a portfolio implementation, not utility employment, a licensed survey or GIS-desktop certification. The job reference is closed; authored proposals and failure actions are labelled separately from real publisher observations.
