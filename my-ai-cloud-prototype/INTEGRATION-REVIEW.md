# FlashHook → My AI Cloud → local engines → FlashHook
Integration candidate · 2026-12-19. Based on the v0.2.1 backend and the guided interface review. The live Windows build under test is not replaced by this branch.

## One user workflow

1. Capture an idea in FlashHook and complete the 3D studio creative worksheet.
2. Use **Download brief** in the workshop. Open the locally running My AI Cloud coordinator (default http://127.0.0.1:47841/ on its host).
3. Open **New** in Projects. Choose the downloaded UTF-8 .txt brief with the brief editor empty. The browser reads it into the editable brief field without invoking a provider or a workflow API. A BOM, surrounding whitespace and line endings are normalized; unsupported, oversized or binary-like text is rejected, not silently truncated. Maximum 4,000 UTF-16 code units and 16,000 input bytes. Review all imported notes, remove unnecessary details and add any essential locked constraints. File reading is not a security review of the text; only trusted project notes should be used.
4. In Settings & connections, check the enrolled workers. Pick the Shapecast and Qwen writing workers. Start the Qwen plan explicitly.
5. Queue validation. Inspect the exact request and its worker and expiry, then explicitly approve the request and independent writing task.
6. Watch both task lanes. Use the actual Shapecast UI for reference selection if required. For uncertain acceptance, reconcile the existing dispatch and job; never start a replacement simply to clear the queue.
7. If both tasks report completion, download the plain-text project result. It contains the brief, locked constraints, generated writing, workflow/job reference and worker labels. It does not serialize approval tickets, schemas, credentials, state, SSH configuration or private API data. The download is explicit and local. Treat the result and brief as private project data.
8. Inspect/export the asset on the Shapecast PC. The result receipt is not a 3D file, a mesh check, or proof of export.
9. Use FlashHook's existing file import and project assignment to attach the result text to the chosen project. No automated account sync is enabled by this candidate. If the user has independently enabled FlashHook sync, imported files may be synchronized under that setting; use local storage only for data that must remain private.

## Components and boundaries

| Component | Implementation / evidence | Remaining validation |
|---|---|---|
| FlashHook public workshop | Existing downloadable brief + file/project assignment | physical laptop and phone round trip |
| Brief and result handoff | Browser-local text import/export; no new API | visual/file-picker test in actual browser |
| Secure local bridge dependency | Reviewed Shapecast adapter and schema validator; loopback and session security | live installed version/schema authentication |
| Qwen planning + writing | Real laptop CPU checks; 50 Python tests previously passed | actual DAMIEN Qwen configuration |
| Coordinator / FIFO queue | Durable reservations, explicit review, restart-safe ownership | live run + existing job reconciliation |
| Shapecast worker | Fixed dispatch contract, job tracking and refusal on uncertainty | real job completion and inspection |
| Guided interface | Settings, project selection, five workflow stages, independent lanes | rendered desktop/mobile review |
| SSH worker | Pin/identity checks, protocol v2; user demonstrated laptop SSH to DAMIEN | actual coordinator-to-worker key-authenticated transport |
| DaVinci/Four Editors | Separate existing tools; deferred | real editing workflow when a project needs it |
| Raspberry Pi / BC-250 | Candidate nodes, not yet qualified | real model/runtime/resource tests |
| Cloud providers | Not connected, no fallback | explicit provider and privacy policy design |

No direct public-site-to-loopback request, API proxy, firewall change, host enrollment, public exposure, automatic cloud routing, asset-file retrieval or automatic generation retry is introduced.

## Integration release gate

- Verify the actual DAMIEN test on the current installed revision: workflow ID, asset and writing states, Shapecast job ID, time overlap, and separate inspection/export result. Do not claim a finished asset based solely on the API status.
- Let any running test complete or reconcile the same submitted job before changing the coordinator. Keep existing Shapecast and Ollama processes and state intact. Backup the coordinator and all worker state directories and actual configuration, including any SQLite WAL/SHM files, while writers are stopped. Preserve IDs and ledgers.
- Review and qualify this candidate in an isolated checkout using a disposable synthetic fixture. Do not start two coordinators against the same DB. No permission to merge main or deploy to production is implied.
- Only following owner review, stage the complete candidate package (both sibling directories), retain the trusted configuration/state paths and start the single coordinator with its preserved config. Recheck worker/2, provider contracts and results. The frontend-only flow does not modify the backend or migrate state.
- Later: authorize a private second-device path separately; use a trusted SSH profile and never expose localhost provider ports. Keep any optional public FlashHook account sync distinct from local processing.

## Candidate test run

50 Python tests passed (7.629 s) in a Linux scratch environment; Node syntax and the extended HTTP/DOM synthetic smoke passed (26.372 s). The smoke test verifies local import (no automatic plan), preserving existing text, size, invalid file type and binary rejection, explicitly approved generation, overlapping simulated task lanes, completed result receipt, and existing project navigation. No live DAMIEN test or visual browser verification was performed here.
