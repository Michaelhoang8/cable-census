# Architecture

`Source` validates exact publisher bytes before `Geometry` creates the projected index. The HTTP service owns one SQLite directory through an OS lifetime lock. No external database, tile service or GIS desktop is required.

```mermaid
flowchart LR
    P[Publisher pages] --> S[Validated snapshot]
    S --> G[PROJ + GEOS]
    G --> U[Source / review maps]
    U --> D[Version-fenced decisions]
    D --> R[Immutable admitted receipt]
    R --> W[Owned GDAL / DXF child]
    W --> A[Atomic accepted folder]
    A --> Z[Checked ZIP download]
    P --> O[Independent WKB / DXF verifier]
    Z --> O
```

## Consistency and recovery

Saves and publication admission use `BEGIN IMMEDIATE`. Request IDs bind the full body including expected revision. Exact retries return their original response before the revision check; changed payloads fail. Standalone state reads use a transaction so revision and decisions cannot come from different snapshots.

Publication captures the saved review and source inventory before starting a worker. Later edits do not alter it. The browser fences asynchronous map, selection and inspection results. Draft input and accepted output remain distinct.

A supervisor owns one Python GIS child with a 45-second deadline. Windows uses the base interpreter plus explicit virtual-environment packages, avoiding a handle to only a venv launcher. The child records its actual PID. A private stdin pipe signals owner lifetime; EOF terminates service-launched children. Generic CLI execution installs this guard only with `--owned-parent`.

Loaded source is checked at admission and publication. The child checks the same identity before and after writing. Verified output is atomically renamed into a unique accepted folder under a lock, then SQLite records completion. Restart recognizes a completed rename even if the owner died before that final record; earlier work becomes interrupted. Invalid accepted bytes fail closed.

Cancellation before rename kills/reaps the real child and preserves existing reviews/packages. Completed publication rejects cancellation. These controlled process tests do not certify machine-power-loss or storage-hardware durability.

## HTTP scope

The server allows only loopback Host/port and same-origin requests. Eight request slots, absolute header/body deadlines, an 8 KiB JSON limit and explicit asset routes bound work. Duplicate keys, nonfinite values and unsupported fields reject input. Downloads have attachment headers. This is a single-user local tool, not an authenticated internet service.
