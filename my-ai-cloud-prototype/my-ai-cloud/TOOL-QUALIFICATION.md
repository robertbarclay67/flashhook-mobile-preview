# AI Director qualification — device-by-device

The new Qualification queue is generated from detected but unqualified tool
records, not the complete prospect catalog. Rescan each of the four devices
and export MyAICloud-Qualification-Inventory.json from Settings → AI tool
inventory → Qualification queue. The export contains the bounded device
inventory and performance reports, not project text, tokens, PINs, MAC
addresses or pairing credentials. It is a private owner download.

| Family | Qualification sequence (only if actually detected) |
|---|---|
| CAD/mesh: OpenSCAD, Blender, FreeCAD, MeshLab, Meshmixer | Verify OS/arch and exact version. Generate or open an original small geometry fixture; check output dimensions, manifold geometry, file type and reproducibility. Prefer CLI/headless where supported. |
| Slicers: OrcaSlicer, PrusaSlicer, Cura, Bambu Studio | Verify executable/profile, then use the same known STL, printer and PLA profile. Validate output, layer samples, print time, filament, and no automatic printer connection. Compare usable adapters across devices. |
| Images/video: ComfyUI, LTX Desktop, Wan2GP, Pinokio | Inspect model/backend and GPU memory. For ComfyUI, check local API and required node availability before a small owner-approved image workflow. Pinokio is a launcher, not a GPU engine; never execute installation recipes during discovery. |
| FlashHook media: FFmpeg, OBS, Resolve, Kdenlive, Shotcut, audio and speech | Use an original short local audio/video fixture, verify encode/read/export, speed and output. Separate interactive-only applications from supported headless workflows. |
| Cortex Workshop laser/art: xTool Studio, XCS, LightBurn, Cricut, Inkscape, GIMP, Krita | Test only offline artwork/SVG preparation and export; never send jobs to a physical laser or cutter during qualification. Actual machine control is separately approved and model-specific. |
| R2: KiCad, Arduino, PlatformIO, ESP-IDF | Qualify compile/export against a local synthetic sample; no firmware flash, actuator control, or package installation without approval. |
| Cloud prospects such as Meshy and Videosly.ai | Catalog prospect only unless an actual supported local or approved cloud integration exists. No paid fallback. |

Qualification levels: detected → version/read-only interface verified → sample
workflow passed on a particular device → adapter contract and permissions
approved → eligible for scheduling. Record failures and resource constraints.
A version check is not an execution grant; a single passed device does not
qualify another. Workload contention and node eligibility remain controlled by
the coordinator. BC-250's 40 CUs and local Qwen capability do not prove
Vulkan/ROCm support for another model. Raspberry Pi ARM64 2 GB stays telemetry
only for the existing Qwen worker; future lightweight CPU-only tools require
separate evidence. Do not install unobserved tools simply to fill the list.

## v0.5.5: first evidence pass
Version evidence is gathered without starting installed applications: Windows
uninstall registration DisplayVersion and fixed Linux package metadata queries.
Ambiguous or absent records remain unreported (e.g. portable apps, custom
installs, Flatpak-only packages, multiple versions). The phone shows source and
version, the next proposed offline test for each device/tool, and a read-only
fleet rescan for currently reporting devices. The private export carries this
evidence. No model or user-provided command is executable through this feature;
no new tool is compatible, shared, or available merely because it has version
metadata. Ollama is shown as a dependency, not an additional Qwen execution slot.

## First sample qualification runner (v0.5.8)

The fixed local runner `qualification_checks.py` runs only explicit built-in
tests. No inventory field supplies an executable path, shell command, options
or user data. It finds known installed Windows/Linux executable locations, uses
private temporary files, bounded execution and reports fixed reason codes
rather than paths or subprocess output.

* OpenSCAD: generate a 20 × 20 × 20 mm cube STL, check exactly 12 triangles,
  8 vertices, consistent winding, watertight edges and 8,000 mm³ volume.
* FFmpeg: encode eight original silent 64 × 48 frames to FFV1/Matroska and
  decode them, verify each pixel byte-for-byte. CPU only, no codec/model fetch.

Both were exercised successfully on the development Linux machine, not the
owner's physical agents. Start with OpenSCAD on DAMIEN and Laptop, FFmpeg on
BC-250 and RASPI if fresh shared inventory still confirms detection.
Locally run `python3 -I -B qualification_checks.py all` (Windows Python
launcher `py -3 -I -B qualification_checks.py all`) after explicit approval.
The JSON result distinguishes passed, failed and unavailable. A passed sample
does not change compatible/shared/available or add scheduling permission.
Live application smoke tests are opted in when executing the test file directly with `MYAICLOUD_LIVE_QUALIFICATION=1` in a controlled development test; ordinary unittest discovery contains only synthetic checks, and normal OTA preflight never launches these apps.

The phone queue still does not dispatch these sample tests. The next step is
a separate bounded qualification request/result protocol with owner review,
per-agent opt-in, idle checks, no duplicate dispatch, durable per-device
version evidence and no new general execution permission. Native mobile apps
require the Android agent; the phone and tablet can coordinate and review
results but are not yet native execution workers.
