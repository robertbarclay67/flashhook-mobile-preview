# My AI Cloud prototype architecture

## v0.2 queue update

`scheduler.py` now implements durable FIFO admission, a uniquely owned GPU
reservation per worker, bounded engine dispatch and an independent status pool.
`coordinator.py` retains the SQLite store and re-exports that scheduler. Review
tickets are created only after capacity is reserved. Terminal state and slot
release commit atomically. Queue intent survives restart, while approval must
be recreated in the new browser session. Known pre-POST refusals are distinct
from uncertain submissions in worker protocol v2. See [QUEUE.md](QUEUE.md).

## Scope and data flow

The first workflow is a two-branch graph:

```text
User brief + locked constraints
               |
       Qwen director (structured plan)
               |
      deterministic plan validation
               |
     FIFO queue + GPU reservation
               |
   live Shapecast schema + payload review
               |
       explicit browser approval
          /                \
 enrolled GPU worker      enrolled Qwen worker
 validated Shapecast POST  project writing task
 persisted job status     persisted writing output
          \                /
            dependency join
       writing + asset job reference
```

Task/worker choices are made by the user from the enrolled configuration. Qwen
decomposes creative work; the deterministic coordinator controls execution.
This prevents model-generated commands from becoming shell or proxy requests.

## Modules and trust boundaries

- `common.py`: versioned JSON protocol, exact plan shape, fixed-model Ollama API.
- `nodes.py`: administrator-authored configuration and local/SSH clients. SSH
  requires pinned known_hosts and key-based access, disables agent forwarding
  and forwarding setup, and never interpolates project/model content in commands.
- `worker.py`: fixed operation allowlist, capability checks, per-node request
  lease, installed credential access, live schema validation, signed single-use
  tickets and durable Shapecast dispatch ownership.
- `coordinator.py`: SQLite project/queue state and atomic reservation ownership.
- `scheduler.py`: FIFO admission, approval owner/expiry, two independent task
  futures, manual/periodic status reconciliation and dependency join.
- `server.py`: reuses the snapshot bridge's session authentication, Host/Origin
  and fetch metadata checks, CSRF, CSP, request limits, literal loopback binding,
  optional exact private HTTPS origin, and exclusive Windows port ownership.
- `web/`: same-origin interface; no credentials or projects in localStorage.

The bundled `local-bridge` folder is a dependency snapshot of the existing
v0.2.1 bridge, schema validator and reviewed Shapecast adapter. Existing bridge
files and live processes are not edited by this prototype.

## Persistence and concurrency

SQLite stores a bounded set of workflow documents, each updated in a short
transaction. Each connection is explicitly closed (important for Windows file
ownership and recovery). The local coordinator holds an exclusive state-folder
lock, so a second instance cannot share its state under a different web port.

Eight engine-call threads handle multiple workflows, with at most one engine
call per enrolled physical node. Waiting work stays in SQLite. Four independent
control threads keep status polling available while inference is busy. A FIFO
queue reserves a GPU slot before live validation creates an approval ticket;
the slot remains held through review and active/uncertain execution. Completion
and release commit atomically. Worker-side SQLite fencing retains GPU dispatches
across process restarts. An asynchronous Shapecast job can continue while Qwen
works; status calls do not start generation.

Approval and dispatch are different records. Reviews are immutable, session-bound
and short-lived. A worker HMAC binds an exact payload hash, full schema hash,
worker ID, nonce and expiry to its current provider credential. Submission first
records that dispatch as uncertain in the worker ledger, then makes one POST.
The unique dispatch ID and consumed ticket prevent duplicate effects on replay.
No distributed transaction with Shapecast is claimed: acceptance without a
received response stays uncertain and requires inspection.

## Failure behavior

| Failure | Behavior |
|---|---|
| Invalid Qwen plan/tool instructions | Reject plan; start neither task |
| Worker busy/offline during validation | Retain queued request and diagnostic; no approval/submission |
| Explicit verified pre-POST busy refusal | Wait under unexpired approval; no duplicate generation |
| Payload, credentials or schema changed | Worker rejects ticket; no generation |
| Submission timeout or missing job ID | Persist uncertainty; block another GPU dispatch |
| Writing fails | Keep tracking the independent GPU job |
| Worker disconnects during status check | Retain last known job/status; no resubmission |
| Coordinator restarts | Retain queue intent/outputs; require fresh reviews; reconcile known dispatches |
| Reference selection required | Show awaiting selection; user acts in Shapecast |
| Both tasks complete | Join writing with the asset job reference |

## Revisit after real qualification

Measure total usable-project time, actual task overlap, GPU memory pressure,
energy and recovery on the director/GPU pair before claiming cluster gains.
Add authenticated Linux worker support before remote Pi/BC-250 deployment.
Future scheduling should use measured capacity and queue depth. Automatic
rerouting needs new approval when worker/schema/settings change. Coordinator
replication needs leases, durable consensus/fencing and failure-injection tests;
multiple unmanaged coordinators must not share one project database.

The current worker is a trusted same-user SSH process, not a restricted OS
sandbox. A hardened deployment should restrict its account/key to the fixed
adapter, protect its installation and state ACLs, bound concurrent sessions and
add explicit revocation/enrollment. None of these account or security changes is
automatically applied here.

Protocol references: [Ollama chat](https://docs.ollama.com/api/chat), including
structured output; Shapecast's installed `/openapi.json` for the generation
contract. [Shapecast's site](https://shapecast.io/) documents the local API/MCP,
but is not a substitute for validating the installed version.
