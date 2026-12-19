# Guided interface review · 2026-12-19

This independent review branch is based on v0.2.1 commit `b2a6f750e6339be8658fc9f870121860a12d6960`. It changes only the coordinator frontend, its synthetic UI smoke test and this document. Keep the existing running DAMIEN installation on its currently tested revision until the real workflow has finished.

## Changes

- Compact workspace with a persistent project list, New project composer, and separate active-project detail. Background polling does not replace an open new-project composer.
- Collapsible Settings & connections for read-only enrolled-worker diagnostics. Per-project worker assignment stays in the composer. No enrollment or connection changes are exposed.
- Five stages driven by real coordinator workflow state: Plan, Queue, Approve, Generate & write, Results. Recovery, reference selection, and uncertain submissions have explicit next-action messages.
- Advanced schema and JSON settings are tucked away but remain available. The exact request and session-bound approval are visible; editing settings still invalidates approval. No change to the server, protocol, endpoints, provider adapter, state, or approval semantics.
- Separate writing and asset lanes, job reference, queue status, timestamps, and result inspection guidance. Responsive CSS uses one column on narrow screens.

## Actual verification

Linux scratch test environment, Python 3.12.16: all 50 Python tests passed (8.06 s). Node syntax check passed. HTML parser found 55 unique IDs and no missing static JS targets or explicit label associations. The expanded Node DOM harness passed twice; final run 26.35 s. It exercised read-only worker checks, planning, queueing, invalidated approval after editing, new exact review, explicit approval, simultaneous task lanes, completed result, creation view surviving polling and returning to a saved project. Engines were synthetic, with disposable test state only. Initial harness fetch was blocked by the environment's proxy handling of loopback; the test passed with Node environment proxy use disabled for the loopback-only fixture. Chromium was unavailable (missing executable), so rendered desktop/mobile layout and keyboard/accessibility review remain pending. No actual provider calls, DAMIEN deployment, asset inspection, or visual browser verification performed.

Do not merge into main or replace the current test build without owner review. Review on a separate synthetic instance first; no second coordinator may share a live database.
