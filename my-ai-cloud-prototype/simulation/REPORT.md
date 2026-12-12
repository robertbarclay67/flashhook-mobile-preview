# My AI Cloud node-scaling simulation

**Historical pre-queue baseline:** the queue has since been implemented. Read
[QUEUE-RESULTS.md](QUEUE-RESULTS.md) for the current native-queue regression.
The measurements and limitations below describe the original recorded revision.

**Synthetic software integration measurements, not hardware benchmarks.**
The current production coordinator, worker, SQLite state, approval checks and
dependency join ran unchanged inside an isolated Python virtual environment.
Each virtual node was a separate Python process. All processes shared the same
Windows host; no actual VMs, Pi boards, BC-250 boards, GPU hardware, Qwen models,
Shapecast engines, provider credentials, SSH sessions or network settings were used.

## What was held constant

- Eight workflows per batch, each with one asset task and one writing task.
- Synthetic director plan: 0.06 s; adapter round trip: 0.03 s.
- GPU-bound profile: asset service 1.20 s; writing service 0.35 s.
- Qwen-bound profile: asset service 0.30 s; writing service 0.90 s.
- One director; the production eight-thread executor; one active GPU job per
  worker; no automatic re-submission. No CPU/GPU memory-contention penalty,
  thermal/power model, human approval delay or asset-quality metric was assumed.
- Timing includes real process IPC, schema checks, SQLite, planner serialization,
  polls and scheduling. Worker startup is recorded separately and excluded from
  batch duration. All pending synthetic requests were approved by the harness;
  no production approval requirement was removed.

## Controlled admission: GPU-bound workload

These runs used an **experiment-only admission driver** that waited for a free
GPU slot before starting the next approved workflow on that GPU. This is not
an integrated production queue or automatic load balancer. Production routing
remains explicit. Three repeats per topology; every run completed 8/8 projects.
Relative throughput is against one Qwen node plus one GPU node.

| Virtual nodes | Qwen / GPU roles | Eight-project batch, median | Range | Relative throughput |
|---|---:|---:|---:|---:|
| 1 combined | 1 / 1 | 12.05 s | 11.95–12.09 s | 1.00× |
| 2 split | 1 / 1 | 12.04 s | 12.02–12.06 s | 1.00× |
| 3: more Qwen | 2 / 1 | 12.14 s | 12.09–12.16 s | 0.99× |
| 3: more GPU | 1 / 2 | 6.83 s | 6.75–6.89 s | 1.76× |
| 4 balanced | 2 / 2 | 6.80 s | 6.77–6.82 s | 1.77× |
| 6 GPU-heavy | 2 / 4 | 4.18 s | 4.14–4.18 s | 2.88× |
| 8 balanced | 4 / 4 | 4.19 s | 3.76–4.20 s | 2.88× |
| 12 GPU-heavy | 4 / 8 | 2.62 s | 2.59–3.27 s | 4.60× |
| 16 balanced | 8 / 8 | 3.23 s | 3.22–3.29 s | 3.73× |

## Controlled admission: Qwen-bound workload

Two repeats per topology. These change only the stated service-time assumptions,
so they demonstrate why adding the right role matters rather than predicting
what a particular board will achieve. Relative throughput is against the first
topology in this comparison.

| Virtual nodes | Qwen / GPU roles | Eight-project batch, median | Range | Relative throughput |
|---|---:|---:|---:|---:|
| 3: more GPU | 1 / 2 | 9.06 s | 9.03–9.09 s | 1.00× |
| 4 balanced | 2 / 2 | 5.23 s | 5.19–5.26 s | 1.73× |
| 6 GPU-heavy | 2 / 4 | 5.21 s | 5.19–5.24 s | 1.74× |
| 8 balanced | 4 / 4 | 3.43 s | 3.43–3.43 s | 2.64× |

## Existing prototype: unregulated burst

The harness also launched all eight approved workflows immediately, matching
the prototype's existing concurrent dispatch path. A worker with an active job
rejects another generation; the coordinator currently describes this rejection
as uncertain instead of keeping it in a visible capacity queue.

| Topology | Completed projects | Needs attention | Actual synthetic generation POSTs |
|---|---:|---:|---:|
| 2 split | 1/8 | 7 | 1 |
| 4 balanced | 2/8 | 6 | 2 |
| 8 balanced | 4/8 | 4 | 4 |
| 16 balanced | 8/8 | 0 | 8 |

Incomplete burst workflows were not treated as successful throughput. No
generation was automatically retried. The burst results expose a production
gap: **capacity-aware admission and a durable visible queue must be integrated
before using this prototype for unattended multi-project scaling.** Adding
nodes alone does not fix queueing, and adding only director capacity does not
increase the capacity of a fixed GPU pool.

## Failure injection

Each scenario used two virtual processes, one workflow and its durable ledger.

| Scenario | Outcome | Generation POSTs |
|---|---|---:|
| disconnect | completed · writing completed | 1 |
| worker-restart | completed · writing completed | 1 |
| coordinator-restart | completed · writing completed | 1 |
| lost-submit-response | needs_attention · writing completed | 1 |

A lost response after acceptance stayed uncertain and blocked automatic retry;
the writing still completed. It was not counted as an asset success. Reconnect,
adapter-process restart and coordinator restart recovered their existing job
without issuing another generation POST. These are controlled process/protocol
tests, not physical power-loss, router, SSH or distributed-consensus validation.

## Scope of the evidence

39 scaling batches plus 4 failure-injection cases
were run, covering 316 synthetic projects. The coordinator source hashes
are recorded in results-run-01/manifest.json; no production source was changed.
Raw per-run results include completion counts, latency, startup cost, admission
wait, modeled service utilization and worker rejection diagnostics. Utilization
is a fraction of programmed synthetic service time, not measured CPU/GPU load.

The gain from adding GPU workers depends on GPU-bound work and sufficient
parallel projects. Adding Qwen workers helps when writing becomes the bottleneck.
One director, eight executor threads, the eight-open-workflow limit, polling and
storage overhead limit how far this particular prototype can scale. The 12/16
node experiments are deliberately below or at the 16-node config ceiling, not
evidence that 16 physical boards are necessary or economical.

**Next implementation milestone:** a persistent capability-aware queue with
capacity reservation, explicit queued/busy/rejected/uncertain states, admission
before ticket creation, fair scheduling, and polling capacity reserved from
engine tasks. Follow it with two real-host tests before hardware purchases.
