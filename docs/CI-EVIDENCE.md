# Hosted workflow evidence

[Run 46346174202](https://github.com/Michaelhoang8/cable-census/actions/runs/46346174202) passed all three jobs at commit `6d007f5b79f640112691d35014114f8e746d14e9`: Windows native GIS, Linux native GIS, and actual Chromium review/download checks.

The [run receipt](../evidence/ci/46346174202/run.json) retains GitHub job and artifact metadata. All three original artifact ZIPs were downloaded and verified against GitHub SHA-256 digests; [the member inventory](../evidence/ci/46346174202/original-artifact-files.json) records their exact extracted bytes.

The browser saved an explicitly authored 5 m east proposal, built a real GIS handoff, downloaded it, rejected a stale second-tab save, and tested authored HTTP inspection/reload failures. These fault responses are test actions, not altered publisher data. It then checked the phone layout and preserved network study. The hosted native source/CRS verifier checked 381,908 coordinate/length values and 23,061 DXF entities. Fresh root rechecks independently accepted the browser ZIP and both native platform ZIPs. This is separate from the root browser's 8 m east / 4 m north proposal.

The [22.04-second MP4](../evidence/ci/46346174202/browser-workflow.mp4) is a compatibility conversion of the original main-tab WebM, with all 551 frames, the original 800 x 554 recording dimensions and frame presentation times preserved. Both files fully decoded without errors. The [conversion receipt](../evidence/ci/46346174202/video-conversion.json) gives hashes and exact checks. The original 1.56-second companion-tab WebM is retained separately; the recordings were not spliced. Still screenshots were captured at the original page sizes, independently of the recorder size.

The hosted temporary SQLite workspace was not uploaded. The actual browser ZIP, native qualification exports, raw job output, trace and recordings are retained. QGIS and AutoCAD desktop execution remains outside this project's evidence.

## Note-edit race follow-up

[The retention rerun](https://github.com/Michaelhoang8/cable-census/actions/runs/46346652784) passed both native jobs but exposed an intermittent client race before the first save: typing the note invalidated a pending coordinate preview. Its five original browser artifact files, including the partial recording and failure trace, are retained under `evidence/ci/46346652784`. They are not presented as a complete workflow.

The [follow-up receipt](../evidence/note-inspection-race-followup.json) records a deterministic regression against the preserved old client and the correction. Note edits now preserve geometric requests; coordinate and decision edits still reject obsolete results. [Run 46347406539](https://github.com/Michaelhoang8/cable-census/actions/runs/46347406539) then passed all three jobs with the unchanged browser workflow. Its original artifact, independently rechecked download and complete 16.32-second recording are retained. The new compatibility MP4 preserves all 408 frames, 800 x 554 dimensions and every presentation time; both originals and conversions fully decoded without errors. Earlier evidence remains unchanged.
