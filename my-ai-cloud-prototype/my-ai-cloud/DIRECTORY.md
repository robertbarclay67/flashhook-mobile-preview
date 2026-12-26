# AI Directory • split-device review build

Use this build for a supervised compatibility test. The Tool Scout simulation is independent. This build has no LAN scanner, inbound worker listener, cloud fallback or automatic deployment. Never open router ports for it.

## Before activation

Read ../README.md, ../QUEUE.md, ../MANAGED.md and local instructions. Use the full my-ai-cloud-prototype folder on both machines, including local-bridge. Stage the same review commit separately. Do not overwrite a managed installation or use its update button for this branch. Managed setup still supports local workers only.

On the Linux Pi or BC-250, check Python 3.11+ and run ollama list locally. Verify qwen3:4b, Ollama on loopback and enough memory. Use an existing trusted SSH profile on DAMIEN, pinned host key, noninteractive public key and a dedicated user-owned package directory. Confirm the destination on the device before trusting its host key. Pick one physical host per ID and alias. Multiple aliases can mask one physical host. Do not enroll DAMIEN as a remote worker.

For an example profile named qwen-pi, run these from DAMIEN only after confirming the profile and host identity.

    ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes qwen-pi hostname
    ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes qwen-pi ollama list

Use private LAN or Tailscale addresses in the existing profiles. No remote access to Ollama or Shapecast ports is needed. The phone only connects to the coordinator. Keep Tailscale Serve private, Funnel off and the existing origin and port unchanged.

## Stage a separate configuration

Make a copy of the trusted config. Keep all existing IDs and the director. Append one object like this to nodes, adapting the profile and absolute paths to the verified installation. The root is the folder containing my-ai-cloud and local-bridge. Linux paths use simple segments without spaces. Use the original root for an existing worker so its worker-state and ledgers remain intact. Stop if a custom ledger location does not match.

    {"id":"qwen-pi","label":"Pi · Qwen","transport":"ssh","sshAlias":"qwen-pi","python":"/usr/bin/python3","root":"/home/owner/my-ai-cloud-prototype","capabilities":["qwen"]}

For a second Linux machine repeat with a distinct ID, label, profile and its real paths. Check configuration from the staged my-ai-cloud directory with the stable Python environment.

    python -c "from nodes import load_config; import sys; print([n['id'] for n in load_config(sys.argv[1])])" "<staged-config>"

Do not run two coordinators. Verify no pending work, reservations, unresolved submissions or open reviews. Stop the coordinator gracefully and verify a timestamped backup of the code, config, full state, GLB, sidecars and worker ledgers before cutover. Keep the old launcher available. If the managed task cannot be safely paused or paths are uncertain, stop here. For supervised testing use the existing environment with the exact preserved state. Manual mode requires a private interactive session credential and does not change the saved managed PIN.

    python server.py --config "<staged-config>" --state-dir "<existing-state>" --private-origin https://damien.tail69c1d8.ts.net --port 47844

## Acceptance test

1. On the phone open the private site. Verify existing projects. Settings → AI Directory → Discover approved apps checks configured providers and coordinator reservations. A worker health call can create its initial ledger and transient lease. No inference or generation is requested by discovery.
2. Create a new project. Find available pair selects the first ready distinct pair in config order. Confirm DAMIEN and the intended Linux host. Keep Split devices checked. For an isolated test use a new brief such as “Create a simple red harbor buoy and write two short lines about the harbor.” Leave the lighthouse untouched.
3. Create the plan. This sends the brief to the selected Qwen worker. Review the actual Shapecast payload, constraints and destination. Only the owner should approve the exact request. If either worker fails, investigate before retrying. Never repeat an ambiguous generation submission.
4. Record workflow and job IDs, host names, start/finish times, approval and result. Overlap in the UI is the intersection of coordinator task intervals, including network and polling delays. Verify actual inference overlap separately using local provider logs. No GPU utilization or memory telemetry is inferred. Inspect any completed asset separately.
5. Preserve the config, state and worker ledgers together. Keep all enrolled IDs available for reconciliation. Do not revert to a config missing remote workers while jobs remain active or uncertain.

Normal mode retains its configured planner and original behavior. Health and idle checks are snapshots, not performance benchmarks. The directory does not detect other applications consuming GPU memory.
