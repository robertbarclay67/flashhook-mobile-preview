# My AI Cloud · v0.5.8 connectivity-first onboarding

**v0.5.8 test release** — [Tailscale-first onboarding](my-ai-cloud/PRIVATE-NETWORK.md) with a local network preflight, explicit owner-only peer discovery, one reusable workspace PIN, a Windows SSH setup wizard for fresh Linux agents with managed OTA, and a fixed local [qualification sample runner](my-ai-cloud/TOOL-QUALIFICATION.md) for OpenSCAD and FFmpeg. OAuth-assisted device provisioning and phone-dispatched qualification samples are future stages; no new tool execution grants.

**v0.5.7** — [Mobile coordinators](my-ai-cloud/INTERFACE-DEVICES.md) with four device tabs, optional limited browser hardware and web capability reporting, and explicit distinctions between remote project control and native AI execution. Linux OTA pause recovery guidance; native Android agents and independent failover remain separate milestones.

**v0.5.6** — [Browser interface device registration](my-ai-cloud/INTERFACE-DEVICES.md), four device layouts and tablet-responsive workspace. Interface registrations never grant native app access or scheduling rights.

**v0.5.5** — Read-only installed version evidence from Windows registration and Linux package metadata. The phone qualification queue separates Ollama runtime dependencies from candidate adapters, gives the next offline test per tool, and offers a fleet rescan. Coordinator release revision is included in the private report. No new tool execution, sharing permissions or routing.

**v0.5.4** — [Linux OTA setup](my-ai-cloud/LINUX-OTA.md) enables locally opted-in Linux agents to follow the managed coordinator revision through private authenticated source bundles after one local bootstrap. [Tool qualification](my-ai-cloud/TOOL-QUALIFICATION.md) adds the device/tool queue and export; no new execution grants.

**v0.5.3** — [Phone-first navigation and acceptance checklist](PHONE-FIRST.md). The private coordinator root now opens the phone workspace. Use Settings → AI Director for the full advanced workspace. Existing v0.5.2 Linux agents remain compatible; this is not a Linux OTA release.

**v0.2.7.1** — [Managed Windows setup](MANAGED.md) adds saved PIN and private maintenance. The manual launcher below still prompts at each run.
**Private PIN** — With the existing exact HTTPS Tailscale private origin, type four digits at launch and confirm privately. Longer passphrases remain supported. The phone shows a numeric keypad in PIN mode. Five wrong guesses in a rolling 15-minute window block further guesses across all sessions and current native agent enrollments until the oldest expires. Success clears the counter. Each restart asks again. The app checks the configured origin but cannot verify Tailscale access rules or Funnel status. Verify Serve is tailnet-only before use. Never store the PIN in the launcher. The standalone bridge still requires a long passphrase.

**New device setup (v0.5.8):** Connect to private Tailscale first, enter the coordinator address and the same four-digit workspace PIN on the new agent. No temporary code or second owner approval. A distinct device token is generated internally; existing agents retain credentials. Older invitations and USB setup remain optional compatibility paths. Keep Serve private. Windows users can launch Add Linux device from the Agent or download the headless setup wizard under Devices → Pair a device. Native SSH verifies the target, guides official Tailscale setup, then installs the current managed agent, inventory, service and OTA. Existing installations are not overwritten.

**v0.2.6** adds [Prepare for Manufacturing](MANUFACTURING.md). Install its additional dependencies in the coordinator environment for horizontal cutting. Other workflows retain their prior requirements.
Qwen decomposes one project into two independent tasks. After you review and
approve the exact Shapecast request, the coordinator dispatches a GPU asset task
and a Qwen writing task independently. A joined project result becomes ready
only after both tasks report completion.

This is runnable prototype code, not a completed cluster deployment or evidence
of Pi/BC-250 performance. The existing live bridge and diagnostics are untouched.

**v0.2.1 compatibility update:** Qwen writing uses a validated final-text JSON
response, avoiding a real local model's truncated reasoning output. Four real
CPU inference/worker checks and 50 regression tests passed. See
[QWEN-LOCAL-QUALIFICATION.md](QWEN-LOCAL-QUALIFICATION.md). Existing state and
worker/2 protocol are retained; update the coordinator/worker code together.

**New in v0.2:** a durable FIFO queue reserves Shapecast capacity before creating
an approval ticket. Busy workers retain pending projects rather than rejecting
them. Read [QUEUE.md](QUEUE.md) for behavior, recovery and upgrade steps.
Update both the coordinator and enrolled workers to the worker/2 protocol.

**v0.2.5:** Saved editable No-AMS connector revisions with actual blind sockets, chamfered removable dowels, exact preview/download and prior-revision resume. Limited to compatible flat convex solid mating parts. See [ASSEMBLY-REVISIONS.md](ASSEMBLY-REVISIONS.md).

**v0.2.4:** Interactive print candidate and proposed build-plate previews, saved Bambu plate images, and No-AMS connector calibration coupon. See [PLATE-PREVIEWS.md](PLATE-PREVIEWS.md).

**v0.2.3:** Local print candidate exports and owner-attached Bambu 3MF projects, documented in [PRINT-EXPORTS.md](PRINT-EXPORTS.md). No automatic slicing or printing.

**v0.2.2:** Private, owner-attached GLB preview; see [MODEL-PREVIEW.md](MODEL-PREVIEW.md). Worker/2 protocol unchanged.

**Integration candidate:** [FlashHook-to-local workflow and release gate](INTEGRATION-REVIEW.md). The guided interface supports local workshop brief import and completed result receipt download. No public-site or provider API changes.

## Quick start: one Windows AI PC

1. Extract the complete package, keeping **my-ai-cloud** and **local-bridge**
   beside each other. Python 3.11+ is the only runtime dependency.
2. Start the existing Ollama and Shapecast installations. Ollama must have
   **qwen3:4b** installed. Configure the Shapecast API token in Shapecast itself.
   Its configured token is read locally from the current Windows user's
   `AppData/Roaming/Shapecast/settings.json`; it never leaves that PC.
3. Double-click `my-ai-cloud/Start-My-AI-Cloud.cmd`. Create and confirm a new
   session passphrase in the launch window. Nothing is echoed or saved.
4. Open **http://127.0.0.1:47841/** and unlock the coordinator. For the full advanced workflow in the following steps, choose Settings → AI Director → Full advanced controls.
5. Check nodes, describe a project, select its workers, and ask Qwen to plan.
6. Read the worker's live Shapecast schema. Supply any desired supported request
   settings in the JSON editor; the director's prompt and your original locked
   constraints fill the `prompt` field. Empty `{}` adds no extra settings.
7. Queue the request for validation. When the selected GPU slot is reserved,
   inspect the exact request, then approve both tasks. Watch the independent task
   lanes, queue position and durable workflow board.

The local configuration represents one physical PC with both capabilities.
Only one engine request is issued to that node at a time; read-only status
requests have separate control capacity. Once Shapecast has
accepted its asynchronous job, Qwen may work while the job continues. Both
engines still compete for that PC's resources. No speedup is promised.

The console must remain open. Ctrl+C stops the coordinator. Existing Shapecast
jobs continue in Shapecast; stopping the coordinator does not cancel them.

## Separate Qwen director and GPU PC

Use this arrangement to avoid making Qwen and Shapecast share one GPU:

```text
My AI Cloud coordinator + Qwen director
  |-- Qwen writing task on the selected Qwen node
  |-- authenticated SSH stdin -> enrolled GPU worker -> local Shapecast
  `-- join the writing result with the completed asset job reference
```

1. Put the complete package on the GPU PC in a separate folder, for example
   `C:\Users\YOUR_USER\FlashHook-My-AI-Cloud`. Do not replace the existing bridge.
2. Use an **existing, authorized, key-based SSH connection** to that PC. Create
   a personal SSH profile named `flashhook-gpu`, using the intended account and
   identity file. Verify the host-key fingerprint against the GPU PC before
   enrolling it in known_hosts. This prototype never accepts unknown/changed
   host keys, prompts for passwords, creates keys, changes SSH/firewall settings,
   or copies Windows or provider credentials between machines.
3. Copy `my-ai-cloud/config.cluster.example.json` to
   `my-ai-cloud/config.cluster.json`. Replace its GPU worker's `python` and
   `root` paths with the actual absolute Windows paths. Keep `sshAlias` equal
   to your verified SSH profile. The GPU script runs as that enrolled account;
   its Shapecast token and installation must belong to that account.
4. On the director PC run:

   ```powershell
   python .\my-ai-cloud\server.py --config .\my-ai-cloud\config.cluster.json
   ```

5. Use Check nodes before planning. The SSH worker has **no listening port**.
   SSH starts its fixed Python adapter for each request and carries bounded JSON
   on stdin. All engine requests stay on the worker's own loopback interfaces.

The current SSH command adapter targets Windows workers. The coordinator and
local Qwen adapter use portable Python; Linux/Pi/BC-250 director hardware still
needs real runtime qualification. Remote Linux worker command support is a
future adapter, not implemented here.

For an existing, separately approved private HTTPS setup, `server.py` accepts
`--private-origin` with the exact supported Tailscale HTTPS device URL. It reuses
the bridge's Secure-cookie/origin boundary. This command does not configure a
proxy, enroll devices, expose APIs publicly, or alter network settings.

## Adding nodes and workflows

The explicit configuration accepts up to 16 enrolled nodes. Each declares only
its supported `qwen` and/or `shapecast` capabilities. Select the worker for each
task in the UI. Additional nodes allow separate workflows to execute on separate
resources, subject to the eight-thread prototype executor and per-node request
locks. One Shapecast dispatch at a time is allowed by each worker's ledger.

Stop the coordinator before editing its trusted config; restart to load it.
Use one entry per actual physical host/profile, with all capabilities in that
entry. Do not create alternate aliases for the same GPU to invent extra capacity.
Workers need unique stable IDs and one persistent state folder each.

This version has one coordinator, a maximum of eight open workflows and 100
saved workflows, manual worker selection, and two task types. It does not yet
provide automatic load balancing, peer discovery/enrollment, a distributed
consensus system, coordinator failover, arbitrary AI tool execution or a general
workflow editor. New engines require a separately implemented validated adapter.

## Approval, recovery and outputs

- Qwen only returns `summary`, `assetPrompt` and `writingTask`. It cannot choose
  a shell command, endpoint, credential, engine setting or unregistered node.
- The Shapecast worker validates its live installed contract using the bundled
  conservative validator and reviewed 0.3.31 adapter. Unsupported contracts or
  failed live authentication checks disable submission.
- Approval binds the exact payload, worker identity, installed schema, provider
  credential and five-minute expiry. The browser must explicitly approve it.
  The worker signs a bounded single-use ticket; the coordinator never gets the
  provider token. Tickets are stored as short-lived capabilities, not credentials
  that grant general provider access.
- Both coordinator and worker persist dispatch identity **before** submission.
  Replayed tickets or dispatches cannot cause a second POST. If acceptance is
  uncertain, the worker blocks further generation until the real job is
  reconciled. No automatic generation retry, migration to another worker or paid
  fallback exists.
- Restarting clears unsubmitted approvals, retains pending settings and FIFO
  order, preserves completed writing and job IDs, and reconciles submitted asset
  records without resubmission. Resume pending requests in the new session.
  An interrupted
  writing task is marked interrupted; it is not silently rerun. A never-submitted
  reviewed plan can be reviewed again after restart.
- When Shapecast reaches **awaiting selection**, use Shapecast on the GPU PC to
  choose/approve the reference. This prototype cannot skip that approval stage.
- A joined result contains the writing and the Shapecast worker/job reference.
  It does not automatically export or verify a 3D file. Once the asset job is
  completed, export it in Shapecast and attach the self-contained GLB in the 3D
  model preview section. Authenticated sessions can rotate, zoom or download it.
  A reported completed job or attached file is not independent asset validation.
- Cancel before dispatch removes the pending workflow approval. Once dispatched,
  inspect/cancel the real job in Shapecast; closing the browser does not cancel it.

State defaults to `my-ai-cloud/state/` on the coordinator and the configured
`worker-state/` on remote workers. It contains project text, results, job IDs and
temporary approval tickets. Keep these folders private to the OS account. This
is a single-owner personal prototype, not an account-isolated public service.
Every authenticated browser session on this installation shares its projects;
generation approvals remain session-bound. Do not delete worker ledgers to retry
an uncertain job. Stop processes before backing up complete state folders.

## Test and safe simulation

```powershell
cd .\my-ai-cloud
python -m unittest discover -s tests -v
node --check web/app.js
node --check web/model-preview.js
node --test tests/model_preview.cjs
node --test tests/print_preview_ui.cjs
```

Node is optional; it is used for JavaScript checks. For the clearly labeled
synthetic interface demonstration:

```powershell
python tests/preview_demo.py
```

Open **http://127.0.0.1:47842/**. Its printed passphrase is disposable demo data:
`synthetic-demo-only-123`. Both engines are synthetic; no real credentials,
models, GPUs, network workers or assets are used. Stop it with Ctrl+C.

With that simulation running, `node tests/ui_smoke.cjs` tests the actual frontend
script against its HTTP server using a minimal DOM harness. It checks plan,
review, approval invalidation, simultaneous task lanes and the dependency join.
It is a functional test, **not** browser layout or visual verification.

Read [ARCHITECTURE.md](ARCHITECTURE.md), [QUEUE.md](QUEUE.md) and [TEST-RESULTS.md](TEST-RESULTS.md)
for the design boundaries and actual verification results.
