# My AI Cloud v0.3.1 preview

This revision includes the managed launcher and phone UI. See OTA.md for the one-time supervised bootstrap. A review branch is not an OTA release. Keep a running coordinator until idle checks pass. The Windows owner must verify the pinned checkout, existing state, private origin and backup. No change to the standalone bridge, Tailscale routes or installed providers is needed.

## Recover an out-of-memory prop

1. Open the failed project. Confirm that writing completed and the original job ID matches the one on the GPU host.
2. Tap **Check saved reference**. This checks the existing dispatch ledger, Shapecast job, multipart contract, bearer challenge and selected file. Compare the image to the one you chose. The selected file ID is authoritative even if the thumbnail order changes.
3. Select **Geometry only** for a first mesh test, or **Standard detail with textures**. Both use one uploaded image, standard detail, 15,000 target triangles, no rig and no provider queue. These are test settings. A lower triangle target does not guarantee lower memory use during shape generation.
4. Tap **Queue image retry for review**. The failed asset moves to attempt history in the same project. The plan and completed text stay in place. No Qwen worker is required to retry. Cancellation before dispatch restores the failed asset.
5. Review the file ID, SHA-256, byte count, destination, settings and expiration. Only **Approve image retry** authorizes the new job. A new job ID is expected. This does not resume an internal mesh checkpoint.
6. If status is uncertain, reconcile the existing dispatch and inspect Shapecast. Do not retry the POST. A successful API job still needs actual GLB export and inspection.

Recovery is restricted to local Shapecast prop jobs confirmed failed with out_of_vram. The original image must still be retrievable on the worker. No automatic re-generation, fallback, process termination or model unloading. For the failed tugboat, use the selected second reference already stored by Shapecast. No private job IDs or images are bundled.

## Memory admission

The local Shapecast node samples GPU totals approximately every five seconds using a single NVIDIA GPU or an explicit byte/MiB Shapecast response. Unknown units and stale readings block submission. The dashboard also shows Ollama GPU allocations when available. No app names or prompts are sent to an external telemetry service.

Initial admission requires 75% of total VRAM free. This is a conservative starting heuristic, not a Shapecast requirement. Comparable prior successes raise the minimum to the observed peak increase plus 512 MiB when higher. Measured out-of-memory failures raise it to the prior starting free memory plus 512 MiB, capped at total memory. This can intentionally hold an attempt indefinitely. Matching is by device, memory size and generation profile. Measurements cover the whole device and can miss short spikes. Older jobs without measurements do not supply estimates.

The scheduler checks before review and the worker checks again before POST. A busy local Ollama GPU allocation holds the queue. Local Qwen planning and writing wait for Shapecast reservations to clear. A paired laptop can work independently. Approval expires normally while waiting. Remote SSH GPU nodes do not have this local guard.

## Verification boundary

Regression tests exercise failure recovery, job identity, cancellation, image changes, missing authentication, schema drift, multipart payloads, ambiguous submissions, pressure after approval, previous job retention and phone review with synthetic providers. Confirm live configuration on the intended computer before relying on hardware counters.
