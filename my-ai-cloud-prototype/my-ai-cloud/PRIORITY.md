# Shapecast priority · v0.3.2 preview

After installing the managed preview, unlock the coordinator and open Settings & connections → Shapecast priority. Check the device label before enabling the saved, per-node preference. The setting defaults off. It can be changed while the coordinator is running. Existing reservation safety checks always apply.

1. Choose the paired laptop for Qwen and the local GPU host for Shapecast. Selecting priority never silently reroutes prompts.
2. Queue validation or an image retry. The local scheduler lets current work finish, holds new Qwen work even between GPU capacity polls, and defers validation while an existing print build finishes. A new heavy print request is declined with an explanation and must be requested again later.
3. Monitor the host card. Standby means there is no work requiring priority. A hold may include a memory wait, approval, reference selection or an uncertain dispatch. Existing same-host inference requests already ask Ollama to unload their model when finished. Other apps can still use memory. A separate approval can request that eligible desktop apps close. See GPU-APPS.md.
4. Approve the exact request and, when required, select a reference. Before sending a selection the app checks GPU telemetry and holds if it detects local Ollama VRAM use. Shapecast can already hold VRAM at this step, so the initial free-memory threshold applies only before new job submission.
5. After the final reservation and eligible GPU queue clear, pending local Qwen work resumes automatically. A failed generation is never automatically repeated. Investigate uncertain submissions rather than clearing reservations. If a pre-submission wait stalls, inspect the memory readings or cancel that queued request.

This is application-level scheduling. Priority alone never closes apps. The scheduler never force-quits or suspends processes, changes a GPU driver, or guarantees that a job will fit. Keep unrelated GPU-intensive tools idle while testing. Use OTA.md and RECOVERY.md for setup and retry procedures.
