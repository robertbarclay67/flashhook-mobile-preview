# My AI Cloud v0.2.3 — print exports (release candidate)

## Lighthouse test from your phone

Preserve the existing lighthouse workflow and GLB. This release is an additive
upgrade of v0.2.2; no provider generation or export call, state reset, worker
protocol change, public exposure or print command is introduced.

1. On DAMIEN discover actual installed configuration, application, state and
   running coordinator. Check the real job has completed. Stop the coordinator
   gracefully and back up code/config, entire state, ledgers and SQLite sidecars.
   Keep the previously verified GLB stored in its database. Stage the full package
   separately, preserving the sibling local-bridge dependency. Run regression
   tests. Do not overwrite a custom installation or worker identity.
2. Preserve the **actual** running port and exact private HTTPS origin. Bob's
   observed Tailscale Serve configuration is port **47844**, not the software
   default 47841. Confirm it on DAMIEN; do not replace an existing Serve route,
   enable Funnel or expose any other service. Launch with the existing config,
   state, port and private-origin values. Enter the session passphrase privately.
3. On the phone, reconnect to the same private HTTPS URL and unlock. Select the
   existing lighthouse. The saved GLB should still preview and download.
4. In **3D printing exports**, choose **Full color · AMS**, X1 Carbon, 120 mm
   longest dimension (editable), available spool count (1–16); choose Download
   geometry candidate. If the GLB uses texture/vertex colors or is not made of
   independently closed solid-color shells, a precise refusal is expected.
   Do not regenerate the lighthouse; use a copy in a modeling editor.
5. Choose **Color-separated · No AMS**, A1 Mini, same size, and Download
   geometry candidate. A successful ZIP contains separate closed shells, a color
   name for each, an assembled reference and notes. Inspect on laptop in Bambu
   Studio. If refused, create actual solid color-region parts with engineered
   assembly joints/tolerances before saving the real No-AMS Bambu project.
6. For true Bambu Studio project files, open the candidates (or prepared geometry)
   in Bambu Studio. Verify filament mapping and plates, slice and inspect every
   plate. Save an **unsliced .3mf project**, not a .gcode.3mf toolpath package.
   In the bridge choose the matching print method, open the prepared project
   section, select that file and confirm its identity. Attach once, then download
   from the phone. The other print mode can have a different file.
7. Manual filament-change projects are owner-prepared in the slicer, not
   automatically generated. Single color and universal STL candidates are
   available for geometry that passes the basic checks.

## What is and is not implemented

- Standard 3MF with named objects, color group resources and millimeter scaling;
  glTF Y-up becomes printing Z-up. This is not a generated Bambu-native print
  profile. Slicer may ignore display color or require manual filament mapping.
- No-AMS candidates are existing independently closed shells, one 3MF per shell
  with a shared assembled reference; no automatic texture segmentation, new
  joints, Boolean cuts, wall-thickness repair, multi-plate layout or clearance.
  For actual multi-plate Bambu format, attach a project prepared in Bambu Studio.
- Basic edge incidence/orientation, degenerate triangles, positive volume and
  nominal build-volume checks. These do NOT prove watertight vertex topology,
  self-intersection freedom, non-overlap, printability, real fit or support needs.
  Always inspect/slice. 150,000 triangle / 128 shell limit; unsupported extensions,
  animation skin/morph geometry, sparse accessors and invalid data refused.
- Texture and vertex colors deliberately omitted in single/STL mode and refused
  in automatic colored mode. The original GLB is unchanged.
- Native project attachment is immutable per workflow / mode, preserved in
  an additive SQLite table, bound to the confirmed existing job. Format markers
  checked; mode label and project provenance supplied by the owner. Archive kept
  as original bytes, never extracted or executed. Unsafe ZIP paths, duplicates,
  external relationships, DTD/entity declarations and toolpath files refused.
  32 MiB compressed file limit, 192 MiB total uncompressed archive limit and
  32 MiB XML member limit. One prep/download request in flight. At up to four
  saved projects per workflow and 100 workflows, allow additional disk/backup
  space (up to about 12.5 GiB plus overhead). No public route or cloud transfer.
- Requires unlocked session, same origin and CSRF token on all print routes.
  No synthetic demo attachments. GLB-only interactive preview remains unchanged;
  3MF/plate/exploded visualization was future work in v0.2.3; see [PLATE-PREVIEWS.md](PLATE-PREVIEWS.md) for the v0.2.4 preview and calibration addition.

## Evidence

60 Python tests passed in Linux, including seven print tests covering standard
3MF colors/scale, No-AMS package, refusal on unsupported geometry and build
volume, STL, native structure checks/persistence, and authenticated second-session
download of both modes with no engine POST. Three Node GLB parser tests and
JavaScript syntax checks passed. All data used for tests was synthetic; no actual
Bambu Studio slicer or DAMIEN runtime was available here. Actual lighthouse
geometry and phone download of print files are not yet verified. Do not claim
actual slicer or printer qualification from these tests.

Reference: 3MF Consortium specification and Materials & Properties Extension:
https://3mf.io/spec/
Bambu Studio source (native project file markers):
https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/Format/bbs_3mf.cpp
