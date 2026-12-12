"""Summarize measured synthetic integration runs; no hardware extrapolation."""
import csv
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parent


def groups(records, mode='controlled'):
    out = []
    for label in dict.fromkeys(r['scenario'] for r in records if r['mode'] == mode):
        rows = [r for r in records if r['scenario'] == label and r['mode'] == mode]
        first = rows[0]
        out.append({'scenario': label, 'nodes': first['nodes'], 'qwen': first['qwenNodes'], 'gpu': first['gpuNodes'],
            'repeats': len(rows), 'completedPerRun': [r['completed'] for r in rows],
            'medianBatchSeconds': statistics.median(r['batchSeconds'] for r in rows),
            'minBatchSeconds': min(r['batchSeconds'] for r in rows), 'maxBatchSeconds': max(r['batchSeconds'] for r in rows),
            'medianP95WorkflowSeconds': statistics.median(r['p95WorkflowSeconds'] for r in rows if r['p95WorkflowSeconds'] is not None),
            'medianThroughputPerMinute': statistics.median(r['throughputPerMinute'] for r in rows),
            'medianPlanningSeconds': statistics.median(r['planningPhaseSeconds'] for r in rows),
            'medianStartupSeconds': statistics.median(r['startupSeconds'] for r in rows),
            'generationPosts': [r['generationPosts'] for r in rows]})
    return out


def table(summary):
    lines = ['| Virtual nodes | Qwen / GPU roles | Eight-project batch, median | Range | Relative throughput |',
             '|---|---:|---:|---:|---:|']
    base = next((r['medianBatchSeconds'] for r in summary if r['scenario'] == '2 split'), summary[0]['medianBatchSeconds'])
    for row in summary:
        lines.append(f"| {row['scenario']} | {row['qwen']} / {row['gpu']} | {row['medianBatchSeconds']:.2f} s | {row['minBatchSeconds']:.2f}–{row['maxBatchSeconds']:.2f} s | {base/row['medianBatchSeconds']:.2f}× |")
    return '\n'.join(lines)


def main():
    first = json.loads((ROOT / 'results-run-01' / 'results.json').read_text())
    second = json.loads((ROOT / 'results-qwen-bound' / 'results.json').read_text())
    main_summary = groups(first['runs'])
    qwen_summary = groups(second['runs'])
    burst = [r for r in first['runs'] if r['mode'] == 'burst']
    total = len(first['runs']) + len(second['runs'])
    projects = sum(r['workflows'] for r in first['runs'] + second['runs']) + len(first['resilience'])
    summary = {'syntheticOnly': True, 'controlledAdmissionNotIntegrated': True,
        'gpuBound': main_summary, 'qwenBound': qwen_summary,
        'burst': [{k:r[k] for k in ('scenario','nodes','completed','needsAttention','generationPosts','clientErrors')} for r in burst],
        'resilience': first['resilience'], 'scalingBatches': total, 'syntheticProjects': projects}
    (ROOT / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    scalar_fields = ['scenario','nodes','qwen','gpu','repeats','medianBatchSeconds','minBatchSeconds','maxBatchSeconds','medianThroughputPerMinute','medianP95WorkflowSeconds','medianPlanningSeconds','medianStartupSeconds']
    with (ROOT / 'summary.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=['profile'] + scalar_fields); writer.writeheader()
        for profile, rows in [('gpu-bound', main_summary), ('qwen-bound', qwen_summary)]:
            for row in rows: writer.writerow(dict(profile=profile, **{k: row[k] for k in scalar_fields}))
    report = f'''# My AI Cloud node-scaling simulation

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

{table(main_summary)}

## Controlled admission: Qwen-bound workload

Two repeats per topology. These change only the stated service-time assumptions,
so they demonstrate why adding the right role matters rather than predicting
what a particular board will achieve. Relative throughput is against the first
topology in this comparison.

{table(qwen_summary)}

## Existing prototype: unregulated burst

The harness also launched all eight approved workflows immediately, matching
the prototype's existing concurrent dispatch path. A worker with an active job
rejects another generation; the coordinator currently describes this rejection
as uncertain instead of keeping it in a visible capacity queue.

| Topology | Completed projects | Needs attention | Actual synthetic generation POSTs |
|---|---:|---:|---:|
'''
    report += '\n'.join(f"| {r['scenario']} | {r['completed']}/8 | {r['needsAttention']} | {r['generationPosts']} |" for r in burst)
    report += '''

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
'''
    report += '\n'.join(f"| {r['scenario']} | {r['state']} · writing {r['writing']} | {r['generationPosts']} |" for r in first['resilience'])
    report += f'''

A lost response after acceptance stayed uncertain and blocked automatic retry;
the writing still completed. It was not counted as an asset success. Reconnect,
adapter-process restart and coordinator restart recovered their existing job
without issuing another generation POST. These are controlled process/protocol
tests, not physical power-loss, router, SSH or distributed-consensus validation.

## Scope of the evidence

{total} scaling batches plus {len(first['resilience'])} failure-injection cases
were run, covering {projects} synthetic projects. The coordinator source hashes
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
'''
    (ROOT / 'REPORT.md').write_text(report, encoding='utf-8')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__': main()
