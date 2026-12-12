# Isolated virtual-node simulation

**Current queue regression:** run `.\.venv\Scripts\python.exe run_queue.py --output results-native-queue-release --repeats 2`.
This uses the application's native admission queue and only supplies scripted
human approval when a real review appears. Read [QUEUE-RESULTS.md](QUEUE-RESULTS.md).

The original experiments and measurements below target the pre-queue prototype,
commit `add21bfee3a3aef329afd09c10c3108a9964fe90`. Use that revision to reproduce
those baseline experiments; their historical measurements remain unchanged. They are
not a claim that the newer application still lacks a queue.

This runs the existing My AI Cloud coordinator and worker code with synthetic
engine responses in separate Python processes. A Python virtual environment
isolates the run. It does **not** start hardware VMs, emulate Pi/BC-250 hardware,
load real AI models, generate real assets or contact external services.

The actual unmodified coordinator, SQLite workflow state, worker approval
tickets/ledgers and task join are exercised. Engine time and adapter round-trip
time are explicit programmed inputs. All virtual workers share the execution
host's CPU, memory, disk and clock. In that historical baseline, the controlled
experiment driver performed capacity admission outside the application. The
current `run_queue.py` instead exercises the application's native queue.

## Repeat the experiment

From this folder on Windows:

```powershell
python -m venv --without-pip .venv
.\.venv\Scripts\python.exe run_scaling.py --output results-run-01 --repeats 3
.\.venv\Scripts\python.exe run_qwen_bound.py --output results-qwen-bound
.\.venv\Scripts\python.exe summarize.py
```

Use a fresh output folder for each run; the scripts refuse to overwrite an
existing one. The summary script reads the two folder names shown above. No
third-party packages or downloads are required. The primary comparison runs
eight projects per batch on 1, 2, 3, 4, 6, 8, 12 and 16 virtual-node arrangements,
with an additional three-node role comparison. Each has three repeats. It also
tests four burst topologies and four controlled failure/recovery cases. The
Qwen-bound comparison uses four topologies with two repeats each.

`run_scaling.py` supports `--plan`, `--write`, `--gpu`, and `--rtt` seconds to
explore different service-time assumptions. These parameters are workload
assumptions, not board performance estimates. Approvals use disposable fixture
data and do not weaken any real application's approval gate.

## Outputs

- `REPORT.md`: readable findings, assumptions and limits.
- `summary.csv` / `summary.json`: topology-level medians and ranges.
- `results-run-01/results.json` and `runs.csv`: raw primary measurements.
- `results-run-01/manifest.json`: isolation flag, timing assumptions and exact
  production source hashes.
- `results-qwen-bound/results.json`: the second workload's measurements.
- Each case folder retains its synthetic SQLite state and engine ledger for
  inspection. No real secrets or user project content are used.

Do not include `.venv/` or per-case fixture databases when sharing the compact
results package. Keep the scripts next to the prototype's `my-ai-cloud/` and
`local-bridge/` directories to rerun them.
