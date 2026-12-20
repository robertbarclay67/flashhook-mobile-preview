# My AI Cloud v0.2.6 candidate

## DAMIEN upgrade and verification

Use the existing installation on DAMIEN. Read README.md, QUEUE.md and applicable AGENTS.md. Verify host, source commit, current launch arguments, state paths and completed lighthouse job. Leave main and other services alone. Stage this complete package separately with both sibling directories intact. Preserve custom configuration, identities and existing SSH settings. Use a separate Python 3.11+ virtual environment for the candidate. From my-ai-cloud run the following using that environment.

    python -m pip install -r manufacturing-requirements.txt
    python -m unittest discover -s tests -v
    node --check web/app.js
    node --test tests/model_preview.cjs tests/print_preview_ui.cjs

Check for skips. The manufacturing feature requires Manifold and NumPy. Keep the existing environment for rollback. The separate synthetic workflow smoke test needs its own disposable preview_demo server. Never use demo data as a lighthouse test.

Before cutover run this read-only test with the actual database path and completed lighthouse workflow ID. It reports successes and any refusal without persisting files or contacting providers.

    python check_manufacturing.py "<actual projects.sqlite3>" "<workflow ID>" --height 75 --size 120

Stop only the existing coordinator gracefully when idle and wait for writers to exit. Verify a timestamped backup of existing code, configuration, full coordinator state including database sidecars, GLB and relevant worker ledgers. Preserve any remote worker state. Do not proceed through an unresolved job. Launch only one coordinator with the staged Python interpreter, original configuration, original state directory, port 47844 and the verified exact private origin https://damien.tail69c1d8.ts.net. Keep Tailscale Serve, firewall and Funnel unchanged. Let the owner enter their passphrase privately. Verify HTTPS and existing project/GLB identity. Do not regenerate the model, print, overwrite files or expose secrets. Report exact test outcomes and backup location.

## Phone test

Open the existing project. Set X1C, 120 mm longest dimension and at least two colors. Enable Prepare for Manufacturing > Split one solid into two colors. Start at 75% height, ivory below and copper above. Preview and adjust the seam visually. These are manual trial values. No semantic roof detection or texture reproduction.

1. AMS mode exports a standard unsliced two-object 3MF. Open together as one multipart assembly and verify alignment and assign actual filaments in Bambu Studio.
2. No AMS shows separate proposed plates. The generic ZIP excludes joints. Open the assembly section, find the pair, add a 4 × 8 mm dowel with 0.40 mm diameter clearance and 0.30 mm end clearance, then build a revision. Preview it and download the test ZIP.
3. Resume that revision, change clearance to 0.50 mm, tap Add / resize and build again. Check both ZIPs and the unchanged source. Dry fit before gluing. Review slicing and supports. No automatic printing.

One horizontal cut requires one closed consistently oriented connected solid within existing importer limits. Each half must stay connected. A centered dowel needs 1.2 mm nominal stock around both sockets. Off-center, hollow, open, overly detailed or disconnected models can fail. Preserve refusals and use a repaired copy for future work. Existing stored revisions and uncut exports remain available. Only saved connector revisions persist the cut settings. No automatic repair, slicer profiles, or printer verification.
