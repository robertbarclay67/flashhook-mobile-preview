# Private automatic model previews

## Phone workflow after job completion

1. Use the existing private HTTPS coordinator address on the phone and unlock it.
   New launches use a four-digit PIN and a numeric phone keypad. Five incorrect
   entries lock PIN unlock across sessions for ten minutes. PINs are held as a
   salted session hash in memory; HTTPS, Tailscale isolation, session rotation,
   CSRF checks, and exact-request approvals remain in place. The PIN is separate
   from the Windows account password used for administrative SSH access.
2. Leave **Let Shapecast choose the reference automatically** selected for a
   static phone-preview workflow. The exact reviewed request includes
   `concept_auto: true` and `rig: false`; the worker validates both fields against
   the installed schema. Review and approve that request. Approval also covers GLB
   export and private preview storage after that asset completes.
3. Once the worker confirms completion, the coordinator prepares the preview in
   the background. The phone shows **Preparing preview**, then **Model ready**.
4. Tap **View saved model**. Drag to orbit, pinch to zoom, or use the zoom/reset
   buttons. **Download GLB** retrieves the saved original bytes separately from
   the project text receipt.

No desktop export or browser file upload is required for this completion-to-view
path. Older completed workflows with a tracked worker dispatch offer **Prepare
preview** on the phone. Historical workflows are not silently exported at upgrade.
Manual attachment remains a fallback for legacy records without a worker ledger.

Turning automatic reference choice off can still require desktop selection in
Shapecast. Rigged/animated models and interactive rig editing are outside this
static preview workflow. The installed API documents the automatic-reference
option; its behavior in a real phone-started generation remains to be qualified.

## Failed asset jobs and phone recovery

Approval covers at most three total 3D asset attempts using the same exact
payload, schema, and worker during the current coordinator run. Confirmed failed
jobs may retry automatically after 20 and 60 seconds. Writing is retained and
never rerun for an asset retry. Intermediate failures stay in ordinary retry
progress; failure details and manual recovery appear when the budget is exhausted
or verification cannot safely continue. This is a local Shapecast retry budget,
with no paid-provider fallback.

Each automatic attempt first rereads the exact failed provider job, obtains a new
worker ticket, and checks it against the approved payload/schema/node. Missing or
changed job IDs, uncertain submissions, changed request/schema, expired approval,
and coordinator restarts pause automatic retries. The automatic approval grant is
memory-only and lasts at most 24 hours; restart requires fresh user approval.

The asset lane shows classified failure details and an inline, timestamped result
when **Check existing job record** finishes. Checks read the exact provider job,
including terminal failures; unavailable checks preserve the original failure and
completed writing. Provider logs, paths, and credentials are not sent to the phone.
The installed provider's `complete` status is normalized to `completed`.

After automatic retries finish, **Review 3D asset retry** verifies that the worker ledger and that same provider
job both still report failure. It retains the old attempt and dispatch, preserves
writing, and queues a fresh exact-request review for a new bounded run. Only that
new approval starts its retry budget; writing is not rerun. Unknown/uncertain submissions, missing
job IDs, changed provider states, and failed verification cannot enter this retry
path. Up to ten old attempts are retained per workflow. A renderer/export failure
on an otherwise completed asset continues to use **Prepare preview**, rather than
generating another asset.

## Installed provider contract and identity

Read-only inspection over the existing, host-key-verified DAMIEN connection on
2026-12-19 returned Shapecast Core **0.3.33**. The reviewed export contract is
`my-ai-cloud/shapecast-export-0.3.33.json`. It contains API definitions only, with
no machine address, credential, private project, or provider file path.

The worker first checks its durable dispatch record and the exact completed
provider job. It reuses a unique GLB belonging to that job when available. Otherwise
it requires one library asset with the same job ID, verifies export authentication,
and requests only `{"formats":["glb"]}` at the documented asset export route.
It never selects the latest library asset, starts another generation, modifies
the model, follows a redirect, or opens a provider `storage_key` as a local path.
Ambiguous models and changed contracts stop with a diagnostic.

Export intent commits to the worker ledger before the export POST. A timeout or
restart checks the existing asset files rather than repeating that POST. If an
export never becomes available, an operator must reconcile it; the phone's retry
button resumes inspection/transfer and does not blindly export or generate again.

## Transfer, persistence and limits

- GLB download uses the authenticated provider file-ID route on worker loopback.
  Provider credentials stay on DAMIEN. No cloud storage or public provider proxy.
- The worker validates the GLB container, caches its bytes in an additive
  `model_exports` table, and serves 256 KiB chunks over the existing local/SSH
  worker transport. The coordinator checks job identity, offsets, size and SHA-256
  before atomically attaching the validated bytes to that same completed job.
- At most two coordinator preview transfers run at once. Worker requests retain
  the existing lease. Preview failures do not erase completed writing or change
  generation status. Five bounded preparation attempts precede a phone retry.
- Existing attachments are immutable and preserved. Coordinator restarts can
  resume pending transfers. Existing worker/2 operations are retained; both worker
  and coordinator must be upgraded for the new model operations.
- One GLB per workflow, up to 32 MiB, with at most 100 cached worker models and
  100 coordinator workflows. Both copies can use about 6.4 GiB plus SQLite
  overhead. Preserve coordinator/worker databases and WAL/SHM during backup.
- Session, origin, CSRF and private HTTPS boundaries apply to preview information,
  preparation, manual attachment and binary reads. No Tailscale, firewall, SSH,
  Funnel or public-site network settings are changed by this feature.

## Viewer compatibility

The viewer supports static triangle meshes, node transforms, base colors and
embedded PNG/JPEG base-color textures. It requires WebGL 2. Compression, skins,
morph targets, advanced PBR materials and animation are unsupported. Limits:
1M vertices, 3M indices, 128 primitives, 4096px texture dimensions and 16M total
texture pixels. A valid container can still fail browser rendering; this is shown
on the phone rather than reported as verified mesh quality.

## Validation and rollout

- Seven automatic-preview regressions cover exact identity/auth checks, ambiguous
  files and changed contracts, export-once behavior, lost-response/restart
  recovery, existing-GLB reuse, multichunk transfer, background attachment, and
  approval-to-preview completion without manual attachment.
- Existing queue, worker, HTTP, persistence, parser and synthetic UI checks remain
  part of validation. The synthetic browser instance displayed the automatically
  attached model at a 390px viewport without horizontal overflow.
- Real Shapecast export/download compatibility and physical phone testing remain
  pending. The provider API was inspected; no live generation, export, deployment,
  service restart or job mutation was performed for this implementation.

Stage only after the current DAMIEN job is completed/reconciled and state backups
are ready. Keep this PR unmerged until owner review and real device qualification.
