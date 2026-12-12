# Native queue results · v0.2

The application now performs durable FIFO admission and reserves each selected
GPU worker before producing an approval ticket. The experiment supplies explicit
scripted approval only when the application presents a review. It does not
perform capacity admission outside the coordinator.

## Eight-project burst

| Total nodes | Qwen + GPU workers | Previous burst completed | Native queue completed, each of two runs | Median batch seconds |
|---|---|---|---|---|
| 2 | 1 + 1 | 1/8 | 8/8 | 13.80 |
| 4 | 2 + 2 | 2/8 | 8/8 | 7.94 |
| 8 | 4 + 4 | 4/8 | 8/8 | 5.50 |
| 16 | 8 + 8 | 8/8 | 8/8 | 4.28 |

All 64 burst projects completed with exactly 64 synthetic generation POSTs,
64 unique worker dispatch/ticket records, no submission refusals and no
reservations left after completion. The previous baseline is commit
`add21bfee3a3aef329afd09c10c3108a9964fe90`; its raw results remain in
`results-run-01/results.json`. The important improvement is reliable admission
of the full burst. The original controlled experiment used a separate admission
driver, so its timing is not a direct scheduler performance comparison.

## Recovery

Four additional single-project cases passed:

- Worker disconnection, worker restart and coordinator restart recovered to
  completion with one POST each.
- A lost submission response remained `needs_attention` / `uncertain` with one
  POST. It was not automatically resubmitted, and its GPU reservation remained.

Across all 68 projects there were 68 synthetic generation POSTs and no duplicate
dispatch/ticket records. See `results-native-queue-release/integrity.json` for
the independent persisted engine/worker-ledger audit.

## Reproduction and limits

From this directory on Windows, using a fresh output name:

```powershell
python -m venv --without-pip .venv
.\.venv\Scripts\python.exe run_queue.py --output results-native-queue-new --repeats 2
```

`results-native-queue-release/results.json` contains all eight batch measurements,
four recovery outcomes, source hashes and inputs. The final run used an isolated
Python 3.14.6 virtual environment on Windows with separate synthetic worker
processes. Programmed service times were 0.06 s planning, 0.35 s writing,
1.20 s GPU work and 0.03 s adapter round trip; approvals had no human delay.

These are software integration measurements on one host. They do not emulate
Pi/BC-250 instruction sets, GPU memory, thermal limits, power use, real network
transport or model performance. There were no real Qwen or Shapecast calls,
assets, credentials, hardware VMs, SSH changes or cloud fallback.

The release also passed 48 Python tests and one frontend HTTP/DOM functional
smoke test. Browser visual inspection remains unavailable because browser
control is disabled. The GPU PC was not accessed or upgraded. Both workers and
coordinator must use the v0.2 worker/2 protocol for live deployment; see
`../QUEUE.md` for upgrade and recovery instructions.
