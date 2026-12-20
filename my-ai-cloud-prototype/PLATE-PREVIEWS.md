# My AI Cloud v0.2.4 — 3MF / build plate previews and No-AMS connector calibration

## Phone workflow

After preserving and upgrading the existing DAMIEN installation as described in
[PRINT-EXPORTS.md](PRINT-EXPORTS.md), use the already configured private HTTPS
address and actual preserved coordinator port (observed 47844, verify locally).
No new provider or firewall configuration, no new lighthouse generation, no
worker protocol or state path change. The original lighthouse GLB stays intact.

1. Select the existing completed lighthouse. Open 3D printing exports.
2. Choose Full color · AMS, X1 Carbon, longest dimension (default 120 mm) and
   available colors. Click **Preview 3MF / plates**. The preview runs the same
   bounded preparation and geometry checks as candidate download. Select the
   assembled model or nominal plate. Color swatches are source solid colors,
   not guaranteed filament mappings. Rotate/zoom on phone.
3. Choose Color-separated · No AMS and A1 Mini, same desired size. Preview
   assembled model, then select each proposed plate in the view menu. Each
   plate contains one existing closed shell, centered on the nominal 180 mm
   square with a 10 mm grid. No slicer layout or supports are generated.
   The individual preview geometry is the same orientation and dimensions
   as the independently normalized parts in the candidate ZIP, just centered
   for inspection. No new holes or connectors are generated in imported models.
4. For native Bambu Studio projects already attached to a print mode, expand
   its prepared project section and **Preview saved plates**. This reads
   supported embedded Metadata/plate_N.png and Metadata/top_N.png images,
   when present. Select the plate or top view. These are original embedded
   images, not re-rendered G-code or guaranteed current plate state. A file
   without images is still downloadable. No native paint or geometry parsing
   is claimed. Candidate previews are interactive 3D; native embedded images
   are static.
5. Download the chosen geometry or saved Bambu 3MF. Review actual plates,
   colors and slicing in Bambu Studio. Neither preview sends print jobs or
   communicates with a printer.

## No-AMS assembly and fit

Under **No-AMS assembly · connector fit**, download an actual standard 3MF
calibration plate with a nominal round peg (default 4 mm diameter, 8 mm length)
and four open through-bore sockets with diametral clearances of +0.20,
+0.30, +0.40 and +0.50 mm. Diameter is selectable 3–8 mm and length 6–16 mm.
The coupon uses independently closed meshes and a 64-segment cross section.
Object names identify clearance, sockets arranged left-to-right. Do not let
auto-arrange obscure which socket is which; label them on removal. Slice
with the actual printer, filament, orientation and profile, test by hand and
select a loose slip fit. Example: 4 mm pin plus 0.40 mm diametral clearance
is a nominal 4.40 mm bore, 0.20 mm radial clearance. This is a test geometry,
not a promised fit; adjust for actual extrusion and shrinkage.

For a real lighthouse assembly, inspect the actual geometry and select
structurally suitable seams. Add matching pegs/sockets and lead-ins on a
copy in a modeling application, check wall stock, insertion depth, rotation
alignment, interference, clearances and assembly order; use measured fit
from the coupon. A small drop of appropriate adhesive may retain a loose fit.
The bridge does **not** automatically drill sockets, insert pegs, perform
Boolean cuts or engineer mating geometry from an arbitrary GLB. The generic
No-AMS ZIP remains explicitly a geometry candidate, not assembly-ready.
Attach the finished, reviewed unsliced Bambu project once ready.

## Safety and test scope

Candidate GLB scenes contain only local generated meshes and nominal bed/grid
geometry, are delivered via authenticated same-origin CSRF-checked POST and
never replace the original GLB. Preview processing shares the existing
single request slot and geometry bounds. Source/config changes clear old
preview. No external image or asset links, CDN, proxy, credentials, toolpath
generation, Bambu login, or automatic cloud transfer. A maximum of 128 part
plates plus assembled scene is supported. Native images are bounded to 4 MiB,
2048×2048, exact recognized names inside validated saved archive; no filesystem
extraction. Embedded metadata may be stale, and preview not print certification.

Test scope uses only synthetic fixtures. It compares interactive preview
coordinates and part dimensions to downloaded standard 3MF coordinates, checks
the separate plate sizes/count, verifies original embedded image bytes,
authentication and refusal paths, and checks closed coupon meshes and
nominal diametral clearances. Actual DAMIEN lighthouse and actual Bambu Studio
slicing / Android rendering still need live qualification.

Reference: Bambu Studio open-source 3MF code uses plate and top thumbnail names:
https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/Format/bbs_3mf.cpp

Development run: **66 Python tests passed**, **four Node GLB parser tests
passed**, **one print UI state test passed**, and the existing synthetic
workflow UI smoke test passed. JavaScript syntax checks passed. No physical
printer, real Bambu project or WebGL phone was accessible in this environment.
