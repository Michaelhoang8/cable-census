# Runbook

Install `requirements.txt` in Python 3.13, then run `serve.py --port 8922 --state .runtime/review`. Use the virtual environment's interpreter explicitly: `Scripts/python.exe` on Windows, `bin/python` on Linux/macOS.

Do not edit frozen pages in place. `scripts/acquire.py` can acquire a new official snapshot; inspect its manifest and use a new review directory. Existing state rejects a different snapshot rather than silently merging reviews.

1. Select a signal by map click, ID/road search or review queue.
2. Expand its review. Read the original fields and contextual road gaps.
3. Enter projected coordinates only for an explicit proposal, inspect, explain and save. No automatic snapping occurs.
4. Build the saved revision. Keep the GeoPackage, DXF, QGIS and CRS/audit files together.
5. A stale-save conflict retains the draft. Preserve useful notes, then explicitly reload before deciding again.

Staging logs remain under `.runtime/review/staging/<id>/worker.log`; they are not accepted data. Restart reconciles a completed atomic rename or marks incomplete work interrupted. Preserve invalid accepted artifacts for diagnosis rather than changing hashes to force acceptance.

A second owner cannot open the same state directory. Use another `--state` and unused loopback port for an independent demonstration. Stop only this project's foreground server with Ctrl+C.

```text
python -m unittest discover -s tests -p "test_*.py" -v
npm ci
npm test
npm run check
python scripts/qualify.py --output .runtime/qualification-new
python scripts/verify_handoff.py --package .runtime/qualification-new/authored-proposal-handoff.zip --report .runtime/qualification-new/independent-verification.json
```

Qualification requires a new output directory to preserve earlier evidence. The verifier requires the receipt's source implementation; regenerate after analytical changes rather than relabelling old native output. The GitHub browser workflow retains real screenshots, trace, recording and native download; local screenshots are captured separately from the running application.
