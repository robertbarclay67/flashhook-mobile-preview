# No-AMS assembly revisions · v0.2.5 candidate

## User workflow
1. Open the existing completed project with its attached GLB; select Color-separated · No AMS. Set printer, longest dimension in mm and available filament colors.
2. Open **No-AMS assembly · prepare and revise joints** and select **Find compatible joints**.
3. Select a listed mating pair. Default metric trial dimensions: pin diameter 4 mm, length 8 mm, diametral clearance 0.40 mm, per-socket end clearance 0.30 mm. Add/resize the joint. Repeat for other supported pairs.
4. **Build and save test revision** creates real blind sockets and a separate dowel with 0.3 mm lead-ins. Review the saved assembly/individual proposed plate previews or download the exact test ZIP.
5. Open the individual part and dowel 3MF files in Bambu Studio, review orientation/supports/filament and slice at 100% scale. Dry fit before using adhesive. Use the separate fit calibration coupon if necessary.
6. Return to the same project on an unlocked device. Select a saved revision, then **Resume / modify joints**. Adjust diameter, length, clearance, or remove and stage a different supported pair. Select Add/resize and save a new revision. Both old and new versions stay available.

The ZIP includes independently normalized part/dowel 3MF files, an assembled reference (not a print plate), print settings, editable joint parameters and numbered assembly instructions. Proposed previews are geometry, not slicer toolpaths. No automatic printing or provider requests.

## Engineering scope and limitations
- Existing closed, outward-oriented, distinctly colored solid shells are required by the conservative print candidate pipeline. Textured single meshes cannot automatically become separate solids.
- The first automatic case is convex part pairs with matching horizontal extrema and overlapping planar faces. One removable round dowel at the automatically selected center per mating face; one to twelve joints. At most 24 input parts and bounded convexity verification. No arbitrary mesh cuts, free-form/nonconvex mating surfaces, keyed pins, automatic repair or semantic color segmentation.
- Actual nominal diameter/length and clearance are stored in mm. The hole diameter is pin diameter plus diametral clearance; each socket is pin length / 2 plus end clearance. Verify a minimum 1.2 mm nominal stock around each drilled cavity analytically against the original convex planes, including blind depth and opposing sockets. Cap triangulation requires positive orientation and edited meshes require closed directed edges and positive volume. This does not prove the overall assembly is collision-free, structurally strong, or printable; calibrate real fit.
- Default fit settings are trial values, not a universal printer guarantee. Increase clearance in a new revision if tight or reduce if excessive play. Review the exact mesh and real physical print.
- If unsupported, stop rather than fabricate a joint. Preserve the attached asset and previous revisions; use CAD-prepared solids for complex parts. The lighthouse has not yet been qualified.
- Source/job binding, SHA-256 source identity, exact output files, parent revision, settings and joint parameters are saved additively in the existing coordinator database. Existing projects and worker ledgers are not migrated or reset. Each successful revision is immutable; stale concurrent saves are rejected. Limit: 10 revisions per asset and 512 MiB total assembly output storage. No automatic deletion. Back up the complete state as usual, including database WAL/SHM if present.
- Revisions reconstruct only local print geometry from the same immutable GLB, not the Shapecast generation. Unchanged parts preserve their original local mesh geometry at the saved scale. Old revisions remain downloadable and reusable as parents. Never submit a new asset job simply to adjust a connector.
- All endpoints use the existing authenticated same-origin POST boundary and bounded preparation slot. Provider adapters, worker/2, Tailscale origin and Serve configuration remain unchanged.

## Local validation
70 Python tests passed, including 4 new tests for actual bore geometry, refusal, immutable revisions/reload and authenticated cross-session preview/download without provider calls. Node syntax and 5 model parser/UI state tests passed. Synthetic stacked blocks only; no real lighthouse, real printer or Android browser test performed here.
