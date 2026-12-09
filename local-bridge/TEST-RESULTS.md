# Actual validation — December 8, 2026 (America/Phoenix)

Environment: Windows, Python 3.14.6, Node 24.22.1.

- `python -m unittest discover -s tests -v`: **37 tests passed**.
- `node --check web/app.js`: passed.
- Python source compilation: passed.
- Real Chrome browser smoke check: local bridge shell loaded, session unlock
  succeeded, live missing-engine/missing-token diagnostics displayed, drafting
  and submission controls stayed disabled, and Lock manager returned to the
  unlock screen. Interface screenshot saved with the delivered local files.
- Real Windows HTTP listener tested on loopback. Tests exercise Host/Origin/
  fetch-metadata boundaries, CSRF, session rotation/expiry/rate limit, limits,
  credential header injection, logging/redaction, conservative schema discovery,
  payload constraints, missing models, immutable/expiring approvals, schema and
  credential changes, replay prevention, uncertain-submit behavior, owned jobs,
  fixed outbound routes and redirect rejection.
- Qwen draft → schema validation → explicit approval → generation confirmation
  → job status passed using **synthetic engines**. No real asset was generated.

PC access: the session could run commands on Windows and open the bridge in the
connected Chrome browser. Direct connectivity checks to ports 11434 and 47607
failed during this build. The previously reported successful Qwen/Shapecast
checks were historical context and were not reproduced here. No real Shapecast
credential was requested, read or stored by the developer session; browser
testing used a disposable test-only bridge passphrase.

Live Qwen inference, the installed Shapecast 0.3.31 OpenAPI contract, GPU/model
readiness inside Shapecast, real generation, and asset export remain unverified.
The application disables submission if its live contract cannot be validated.
No firewall, security policy, paid cloud routing or main-branch deployment was
changed. Temporary UI test listeners were stopped after verification.

During testing, a Windows socket reset on rejected unread POST bodies was
reproduced and fixed by reading bounded, correctly framed JSON before session
checks. Browser testing also led to a narrow exception for top-level navigation
to the public UI shell; cross-site API requests remain rejected. Regression
tests cover both behaviors.
