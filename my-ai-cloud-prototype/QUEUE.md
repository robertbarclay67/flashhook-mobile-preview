# Durable admission queue · prototype v0.2

The queue is now part of the application. Projects wait in FIFO order for their
selected Shapecast worker instead of sending competing generation requests.
Node selection remains explicit and capability-checked; approved work is never
silently rerouted to another machine.

## User flow

1. Select workers, ask Qwen to plan, and enter supported request settings.
2. Choose **Queue for validation and review**. The board shows the request's
   position on that GPU queue. Busy/offline workers retain their pending requests.
3. When capacity is available, a durable GPU reservation is recorded. Only then
   does the worker validate its installed schema and create a five-minute ticket.
4. Review and explicitly approve the exact payload. The reservation covers the
   review window and the subsequent GPU job. Cancel or let an unsubmitted review
   expire to release the slot to the next project.
5. Approval queues asset dispatch and writing independently. A submitted,
   reference-selection or uncertain GPU job retains ownership until reconciled.
6. Terminal status and reservation release are stored in one transaction. Late
   status/failure responses cannot reopen a completed job or reclaim its slot.

A reservation means one **Shapecast worker job slot**, not guaranteed physical
VRAM. It covers jobs known to that worker ledger. Other programs, direct
Shapecast use and Qwen on a shared GPU may still consume resources. Real hardware
capacity and memory contention remain unqualified.

## Persistence and recovery

The existing projects database gains a uniquely keyed `gpu_reservations` table.
Queue settings, selected node and original FIFO timestamp remain in workflow
records. The server's exclusive state-folder lock still enforces one coordinator.
This is not a replicated multi-coordinator queue or consensus service.

After restart, potentially submitted jobs recover their reservations first and
are reconciled from durable worker records, never resubmitted. Pending requests
retain settings and order, but previous session approvals are invalidated. Use
the queue/review button in the new authenticated session to resume a request.
Interrupted writing is not silently rerun; completed writing is retained.

An uncertain or missing dispatch record is not permission to repost a generation.
Its reservation remains blocked until inspected and reconciled. There is no
generic reset button that discards uncertainty. Cancelling is allowed until a
durable dispatch marker is written; submitted jobs must be inspected/cancelled
in Shapecast. If writing already started, it may finish after cancellation and
its output is retained; the UI does not claim to interrupt a running inference.

## Worker upgrade

**Update coordinator and enrolled workers together.** This release uses
`flashhook-worker/2`, adds read-only capacity checks, and verifies explicit
not-submitted refusals against the worker identity and protocol. Old workers fail
closed. No compatibility fallback bypasses approval or admission.

Only an authenticated, explicit pre-submission busy refusal is eligible to wait
and attempt dispatch again under the same still-valid approval. Changed schema
or credentials require a fresh review. Generic transport failures and a lost
acceptance response remain uncertain and are never automatically retried.

Stop the coordinator and let its adapter calls exit before replacing code on the
coordinator and each worker. Back up state folders while writers are stopped.
Preserve node IDs, SSH profiles, paths and **all existing worker-state ledgers**.
The underlying Shapecast jobs may continue; stopping the coordinator does not
cancel them. Restart, check workers, reconcile existing jobs and explicitly resume
pending reviews. Never delete a ledger to clear an uncertain job.

The separate original bridge, firewall, SSH enrollment, account-security settings
and cloud routing are not changed by this package.

## Scheduling limits

- FIFO per selected GPU; independent GPU queues do not block each other.
- Eight engine-call threads with at most one engine request per physical node.
  Waiting work stays in SQLite rather than occupying threads blocked on node locks.
- Four separate control threads for status checks. A manual refresh during an
  in-flight poll requests a fresh follow-up instead of losing that refresh.
- Eight open workflows and 100 retained workflows remain prototype limits.
- No automatic cross-node balancing, arbitrary AI commands, concept approval,
  paid fallback or asset-file retrieval was added.

The new regressions cover FIFO admission, ownership, expiry/cancellation, restart
retention, unknown dispatches, independent queues, offline/busy workers, terminal
state fencing and reserved polling capacity. The process-isolated simulation in
`simulation/run_queue.py` enqueues all eight requests immediately and only
approves application-created reviews. It does not track or reserve GPU capacity
outside the application. See `simulation/QUEUE-RESULTS.md` for measured results.
