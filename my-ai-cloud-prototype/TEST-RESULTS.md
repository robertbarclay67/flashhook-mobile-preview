# Build-session verification

## v0.2.1 real local Qwen qualification

50 Python tests and four real local Qwen health/inference/worker checks passed.
Writing now validates a single-field final-text JSON response. Read
[QWEN-LOCAL-QUALIFICATION.md](QWEN-LOCAL-QUALIFICATION.md) for the initial failure,
compatibility fix, exact observed timings and remaining live-system limits.
The v0.2 queue measurements below retain their original source hashes.

## v0.2 native queue verification

The current release passes 48 Python tests, including 16 queue/protocol
regressions, plus the frontend functional smoke test. The application now owns
FIFO admission, GPU reservations, expiry/cancellation, restart retention and
separate polling capacity. See QUEUE.md and simulation/QUEUE-RESULTS.md for the
process-isolated native-queue results. Workers and coordinator must both use the
new worker/2 protocol. Historical synthetic scaling results are retained as a
baseline; no result is a Pi/BC-250 hardware benchmark or real asset validation.

Environment: Windows, Python 3.14.6, Node 24.24.0.

## Passed

- **48 Python tests**, `python -m unittest discover -s tests -v` from my-ai-cloud.
- **One frontend functional smoke test**, `node tests/ui_smoke.cjs`, against the
  clearly labeled synthetic preview HTTP server. It completed in about 24 s.
- JavaScript syntax check, `node --check web/app.js`.
- Python compilation of the coordinator, protocol, worker, transport and server.

The synthetic end-to-end test exercises the real coordinator, SQLite stores,
worker ticket generation/consumption, HTTP session authentication, frontend
script and separate execution threads. It demonstrates Qwen-plan-shaped output,
request review, explicit approval, overlapping GPU/writing lanes and a dependency
join. Both provider responses are fixtures; no real Qwen inference or asset
generation is represented by these results.

Coverage includes invalid model plans, unsupported capabilities/commands,
unregistered routes, SSH command interpolation rejection, pinned-host flags,
response identity mismatch, per-worker busy handling, immutable approved
payloads, expired/cross-session approval, schema/credential changes, worker
ticket replay, dispatch deduplication across worker reconstruction, persisted
uncertainty, blocking another GPU dispatch while a job is unresolved, restart
reconciliation without resubmission, interrupted writing, task dependency join,
node disconnection, original locked-constraint inclusion, cancellation boundaries,
single coordinator state ownership, CSP, literal loopback binding, session/CSRF/
Host/Origin checks, legacy generation route rejection, and no request logging.

A fixture using the bundled, fingerprinted Shapecast 0.3.31 JobCreate schema
passes through the actual compatibility adapter with a synthetic auth verifier.
This exercises that adapter's integration; it does not validate the currently
installed live Shapecast API or credential.

## Limits and live checks

This session is connected to DESKTOP-9HBFAVV. Ollama port 11434 and Shapecast port
47607 timed out during the read-only local checks. The prototype has not been
deployed to the GPU PC, and live SSH transport, two-machine inference, GPU memory
behavior, real asset generation and Pi/BC-250 performance remain unverified.

Browser control is disabled in Work settings. No security setting was changed,
and no alternative browser-control route was used. The interface was tested
with a minimal DOM harness executing its real JavaScript, not a rendered browser;
visual layout and accessibility still require a browser review.

Early runs exposed a SQLite connection-lifetime bug on Windows; the stores now
close every connection explicitly. They also exposed reset sockets when rejecting
unread POST bodies; bounded, correctly framed JSON is read without side effects
before applying the API boundary. Regression checks pass. Restricted Windows
temporary-directory ACLs required disposable test folders with ordinary inherited
workspace permissions; no real credentials were used in those fixtures.

No live bridge was modified, no real generation was submitted, no firewall or
account-security change was made, and no paid/cloud fallback was used. The
temporary synthetic listener was stopped after verification.
