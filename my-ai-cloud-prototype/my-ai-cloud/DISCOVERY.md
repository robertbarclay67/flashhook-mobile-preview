# Hardware and tools

In a managed private workspace, unlock the phone dashboard and open the device directory in Settings. Expand **Hardware & tools** on a device card. The coordinator checks its local adapters on demand. A paired Windows agent must first opt in with **Share hardware and supported tool inventory**. Permission applies only to that pairing. Turn off the checkbox to remove the report on the next poll. Replacing or forgetting the pairing clears consent.

A card can show the OS family, architecture, logical CPU count, total RAM, GPU vendor, total and free VRAM, and a fixed list of tools. Free VRAM reflects a sample. The scheduler still checks resources before dispatch. Missing values mean unknown.

- **Detected only** means a supported install location or local service was present. OrcaSlicer and DaVinci Resolve have no execution adapter in this release.
- **Compatible** means a model or Bambu system profile check passed. It gives no slicing or printing permission.
- **Shared** means an existing approved adapter is enabled. A busy device or mismatched release can still be unavailable.
- **Available** means the adapter reported ready and no known busy condition blocked it at that check. A particular printer still requires its own compatible profile.

Discovery checks fixed locations, local Ollama model tags, Bambu profiles and configured local health adapters. It does not scan the network, install or start tools, upload paths or credentials, or send work. Custom software locations can be missed. Ambiguous GPU memory is omitted. Inventory probes run in the background about once a minute while active. Stale agent reports disappear after 15 seconds. The optional poll field is ignored by older coordinators.

## Simulation

Run `python -B -m unittest discover -s tests -p test_discovery.py` from the app folder. The four fixtures represent an RTX coordinator, a laptop, a Pi and an AMD board. Their values are synthetic. No fixture grants access to a real device. The browser scenario in `tests/agent_ui.cjs` intercepts all app requests and checks the mobile card across a refresh.

## v0.5.1 candidate

On the phone, **Devices > device > Hardware performance** shows CPU and GPU sensor readings, available RAM, dedicated/reported VRAM, AMD GTT (separately, never added to VRAM), free space on the agent's home filesystem and uptime. The **Hardware & tools** detail includes CPU model, physical cores when exposed, logical threads, board/OS/kernel, GPU model/PCI identity and AMD Vulkan-reported active compute units when the driver exposes them. A BC-250 module's nonzero mode is displayed separately; it is not a measured CU count. No root access, register writes or new kernel options are involved. Linux activity includes single-GPU busy percentage when sysfs provides it. Windows uses existing PDH activity and fixed CIM and NVIDIA probes. Windows CPU temperatures and multi-adapter sensors may be unavailable. Device inventory is a background snapshot approximately every 60 seconds; CPU/RAM/GPU utilization continues on normal polls. A timestamp and stale state distinguish snapshot readings from fresh data. Static GPU/CPU identity probes are cached for five minutes.

**Qwen performance** is measured from Ollama's successful plan/write responses: generation token count and nanosecond duration, prompt tokens/duration, total duration and model load duration. The phone calculates tokens/s from the real eval count/duration (not wall-clock duration). The latest valid result is per agent process and is not a persistent benchmark history. It is reported with the next inventory-enabled poll. No prompts, responses, paths or credentials are included in the measurement. Old agents retain their basic views.

**AI Director tool inventory** (Devices and Create) lists detected applications across the fleet, grouped by purpose. Windows checks allowlisted uninstall display names plus fixed program paths; Linux checks fixed executable paths and known Flatpak installations. No application is launched to prove presence, no browser accounts are scanned. Portable/custom installs may be missed. Meshy desktop presence is separate from its web/API service, subscription, or cloud access. New inventory entries (Meshy desktop, Meshmixer, MeshLab, Blender, FreeCAD, OpenSCAD, PrusaSlicer, Cura) and OrcaSlicer are discovery-only. Existing Qwen, Shapecast and Bambu approved adapters retain routing authority. A detected app cannot claim a grant or automatically receive an asset. An offline/old/no-consent device does not establish software absence.

### Qualification path for redundant asset tools

1. Test OrcaSlicer on BC-250 Fedora, initially in the local desktop session. Official Linux distribution: Flathub `com.orcaslicer.OrcaSlicer` (or x86_64 AppImage). Verify GUI rendering, import a known STL, choose verified X1C/A1 Mini profile, slice and export a test file. Keep existing Bambu Studio slicing and 3MF/AMS checks on Windows. Do not assume cross-slicer 3MF settings are interchangeable. No automatic printing.
2. Inventory and qualify Blender/MeshLab/Meshmixer for inspection, repair, simplification, conversions and mesh processing; test FreeCAD/OpenSCAD against parametric dimensional parts. These are distinct operations, not equivalent AI text-to-3D engines.
3. Define bounded, versioned adapters for supported local CLI/API operations, with explicit permissions, per-tool capability and health checks, measured job memory, job lock/queue, file validation, and device selection. Prefer idle qualified local devices; if busy, wait or offer another qualified device. An uncertain submission is never automatically retried on another worker. Different tools must pass same input/output and manufacturing requirements before being interchangeable.
4. Meshy external generation is separate and requires user approval of account/API, network uploads, pricing and privacy. No automatic paid/cloud fallback. Continue using owned local Shapecast license.
5. Validate on physical DAMIEN, LAPTOP, RASPI, BC-250. Confirm delayed telemetry, sensor support, actual Qwen rates on BC-250, and mixed v0.5.0/v0.5.1 worker compatibility. Check 40 CUs independently via `sudo dmesg | grep active_cu_number` and Vulkan diagnostic when available.

Tested in the executor with synthetic/fixture inputs; physical device availability, driver telemetry, Windows CIM/registry and actual browser interaction must still be qualified. No OTA channel update or device installation is performed by this candidate.

### Shared director tool directory

The phone's **AI Director tool inventory** has Flash-Hook, Cortex Workshop and R2 project views of the same 40-tool allowlist. These views are filters, not separate queues or new public integrations. The three existing apps are not modified by this release. Future frontends can consume a versioned, authenticated capability directory and submit approved, typed requests to the same coordinator. Keep each app's own projects, credentials, stock records, machine state, and permissions separate.

- **Flash-Hook:** Qwen for writing and storyboards; ComfyUI (image and video workflows), LTX Desktop and Wan2GP (video generation); OBS, FFmpeg, Resolve, Kdenlive and Shotcut (capture, encoding and editing); Audacity, REAPER and LMMS (owner-supplied/original audio and production); Whisper CLI and Piper (transcription and speech); GIMP/Krita/Inkscape (art); LibreOffice (venture documents); mesh tools and slicers for 3D assets.
- **Cortex Workshop:** Inkscape/GIMP/Krita for SVG and raster preparation; FreeCAD/OpenSCAD for dimensioned parts; MeshLab/Blender/Meshmixer for mesh workflows; Orca and Bambu for print export after qualification. Inventory xTool Studio, legacy xTool Creative Space, LightBurn, Cricut Design Space. xTool's M2 FAQ specifically excludes LightBurn and XCS as M2 control software: use xTool Studio for approved M2 operation, not an alternate controller. Design-only SVG/DXF handoff and a human check of module, material, framing, kerf, settings and enclosure precede laser work. No remote automatic laser start, safety bypass, or printer start.
- **R2 project:** KiCad for schematics and PCB design; Arduino IDE/CLI, PlatformIO and ESP-IDF for ESP32 builds; CAD and mesh tools for droid parts; Qwen, Piper and Whisper for voice experiments on qualified devices. Only source generation, compile and bench-test plans until independently approved. No automatic firmware flashing, motor commands or autonomy activation. Preserve R2-Q5 controls, failsafes and existing ESP-NOW/Bluepad32 architecture.

Known ComfyUI/Wan2GP source checkout locations under home, Documents, Downloads and the default Pinokio API workspace are checked by file presence, not by reading/executing scripts. A recipe alone is not an installed engine. ComfyUI also gets one bounded read-only default loopback API probe (`GET /system_stats` at 127.0.0.1:8188). A responding service is shown as unqualified; no workflows, models, credentials, paths, or generation requests are sent. Custom ports, portable packages and other drive locations can be missed. LTX Desktop/Wan2GP/Pinokio are presence-only, not readiness claims. Pinokio is a launcher; each launched model/app needs independent qualification. Generic Gradio ports are deliberately not treated as evidence of Wan2GP.

LTX Desktop recommends NVIDIA CUDA hardware and 24 GB+ VRAM for local generation, with substantial disk capacity; its optional remote text encoder is unsuitable for silent local-only routing. Wan2GP supports lower-memory configurations for qualified devices/models, but AMD backends are model/driver specific. BC-250 Vulkan Ollama success does not prove ROCm/CUDA or PyTorch compatibility. Prefer qualifying media generation on DAMIEN first once the new inventory reports its actual GPU and VRAM. BC-250 remains Qwen plus potential Linux slicing/mesh worker. RASPI remains an ARM telemetry/coordination or lightweight utility node. No automatic model downloads, installations, cloud API keys, or new adapters are activated by this release.

Official references (checked December 31, 2026):
- https://github.com/OrcaSlicer/OrcaSlicer
- https://docs.comfy.org/installation/system_requirements
- https://github.com/Comfy-Org/docs/blob/main/development/comfyui-server/comms_routes.mdx
- https://github.com/Lightricks/LTX-Desktop
- https://github.com/Lightricks/LTX-Desktop/blob/main/docs/setup-and-settings.md
- https://github.com/Square-Zero-Labs/Wan2GP
- https://github.com/Square-Zero-Labs/Wan2GP/blob/main/docs/GETTING_STARTED.md
- https://support.xtool.com/article/3324
- https://support.xtool.com/article/2909

Release acceptance: verify private phone inventory on all four devices and compare BC-250 driver-reported active CU count with Vulkan-reported count where available. Test Qwen on BC-250 from phone with an actual job and compare displayed tokens/s to Ollama counters. Confirm software tools on the actual machines (no app launches by inventory). Use existing Bambu adapter normally; test Orca manually with a known STL and physical printer profile. The new device tool filters do not execute additional workflows; a v0.5.2 adapter design and qualification milestone can address explicit redundancy and queuing.
