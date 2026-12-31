# My AI Cloud pairing

For v0.3.5, see [My AI Cloud Agent](AGENT.md) for sign-in, reconnect, pause and upgrade instructions.

For an existing managed v0.3.3 installation, keep the current pairing. See [Bambu Studio handoff](SLICING.md) to enable slicing separately. The legacy manual instructions below are for the earlier v0.2.9 preview.

## Coordinator on the existing Windows owner account

Stage the pinned review commit in a separate checkout. Keep my-ai-cloud and local-bridge siblings. Leave the standalone bridge and managed release channel unchanged. From my-ai-cloud run python -m unittest discover -s tests -v and node --check web/app.js if Node is available. Check the existing launch settings and Tailscale Serve and Funnel status. Require private HTTPS only, with the existing exact device origin and loopback port. Do not change networking.

Wait for idle workers and a clear queue. Shut down only the existing coordinator gracefully and prevent its supervisor from concurrently relaunching it. If this cannot be established, stop before switching. Verify a timestamped backup of existing code, configuration, management home, project state including SQLite sidecars, worker ledgers and GLBs. Preserve all identities, reservations and provider jobs. Protect backups under owner access. Do not expose secrets.

Run a supervised preview from the staged my-ai-cloud directory with the current Python environment and exact prior values.

    python server.py --config "<existing config>" --state-dir "<existing state>" --private-origin "<existing https origin>" --port 47844

Enter a session PIN twice privately in the interactive window. This preview does not change the saved PIN or promote a managed release. Keep the window open. Verify the project list, lighthouse and Settings before pairing. For rollback, wait for idle, stop the preview gracefully and return to the original launcher with the same state. Do not restore a stale database over newer jobs.

## Laptop

Extract the entire archive. Use Python 3.11+ with Tk, Tailscale and Ollama running with qwen3:4b. Double-click Start-Qwen-Worker.cmd. Verify the private address against the phone. No administrator rights, SSH server, remote shell or inbound Ollama access are needed.

On the phone unlock the private site. Open Settings & connections → Pair a Qwen laptop → Get pairing code. Enter the temporary code on the laptop and choose Pair and share Qwen. It expires after five minutes or six failed attempts. Only share with a trusted coordinator. The laptop sends its name, Qwen readiness, CPU, GPU and memory percentages and results. The coordinator can send planning and writing prompts. Pairing is saved with Windows user protection under %LOCALAPPDATA%\FlashHookQwen. Resume sharing manually after reopening. Pause allows current work to finish. Revoke in Settings before forgetting locally.

## Phone test

Wait for Ready. Select the laptop for writing, DAMIEN for Shapecast and Split devices. Create a new project with “Design a small copper weather vane and write a short harbor scene.” Verify the plan and exact 3D request before approving once. Check both task locations, job ID and timestamps. Overlap requires writing to start before generation finishes and generation to start before writing finishes. If Shapecast requests selection, complete it there. Never repeat an uncertain submission. Leave the lighthouse alone. Pause the laptop when idle and check it goes offline after 15 seconds. Resume and verify readiness without a new code.

## v0.5.2 simplified pairing

The managed private phone and classic invitations now use **Pair a device**:
enter the workspace PIN, enter the one-time code on the intended agent, and
choose a friendly My AI Cloud name after the reported hostname appears. The
code expires after five minutes and six failed attempts. No hostname or
three permission checkboxes are required to issue the code. Older bound
invitations and already-enrolled credentials retain their original grants.

A new v0.5.2 agent automatically shares its bounded hardware and supported-app
inventory when redeeming this invitation. On older agents, enable inventory
sharing on the device or upgrade and re-enroll if appropriate. Existing
inventory opt-outs remain unchanged. Discovery is not authorization to
execute an arbitrary program: Qwen readiness and local Linux model approval,
Studio's separate local slicing controls, existing sharing rules and manual
printing restrictions still apply.

On headless Linux use `linux_agent.py pair --origin <private HTTPS origin>
--share-telemetry` and enter the code privately. The hostname is inferred;
the previous optional `--name` and `--share-inventory` flags remain supported.
Use the installed launcher and resume command as before.

Device → Hardware & tools → Rescan tools requests a bounded local inventory
refresh on the next idle poll. No remote shell, installation, or arbitrary
filesystem scan is performed. Background inventory checks continue every
60 seconds when enabled. A requested scan can be delayed by jobs, an older
agent or disabled inventory sharing; reopen the hardware panel after the
next report. The initial discovery also runs asynchronously.


## Short PIN, reconnect and USB onboarding

Choose Create pairing PIN (six random digits, five minutes, six attempts)
for a v0.5.2 agent. Existing v0.5.0/0.5.1 agents need Older agent: 12-character
code until they are upgraded. The workspace PIN authorizes issuing and
reconnection; it is never the worker credential. The long worker token is
managed behind the scenes.

After a v0.5.2 agent has successfully registered its separate local reconnect
identity, Disconnect removes its job credential. An agent that is still
running and opted in can present a pending reconnect request. Approve this
previous device with the workspace PIN and optionally reuse the old name.
Its previous token stays rejected; existing scoped grants are reauthorized,
but Linux Qwen digest approval is cleared and Studio local approval needs
review. Forget permanently removes the reconnect identity. A reimaged
machine or older agent without a registered identity requires a new invitation.
MAC addresses are optional installer preflight hints, not authentication;
MAC-only history matching is not yet implemented.

Create USB setup file from either phone or classic workspace. Save the JSON
to an owner-controlled USB drive; the 256-bit setup ticket expires in 30
minutes, is single-use, and replaces any previous open invitation. It is
not a permanent token or the workspace PIN. On an already installed Linux
OS and reviewed package, pass the selected, mounted file to the agent:

    python3 -I -B linux_agent.py pair --setup-file /path/MyAICloud-Setup.json --share-telemetry

Or fresh installation: install-agent.sh --install --setup-file /path/MyAICloud-Setup.json.
The package does not mount devices, automatically run from removable media,
or install the OS. Register and resume the agent separately; the future
integrated SSH/setup-media wizard can do these steps after approval.
Delete the setup file after use. If lost, cancel the invitation immediately.
