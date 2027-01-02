# My AI Cloud platform onboarding packages

Build from a pinned, reviewed Git commit with Python 3.11+ and Git:

    python my-ai-cloud-prototype/agent-packaging/package_agents.py --revision HEAD --out dist

The builder emits Raspberry Pi ARM64 Linux, x86-64 Linux (including Fedora
BC-250), and x86-64 Windows ZIPs, plus a machine-readable package index and
SHA256SUMS. Every package contains the same version of the AI Agent and
runtime source, an architecture-specific guided helper, and documentation.
It reads only committed, allowlisted source files; local configuration,
pairing state, model blobs, SQLite databases, secrets and unrelated projects
are not packaged. ZIPs are reproducible for the same commit and interpreter.

These are source-based onboarding kits, not signed installers, OS images,
model downloads, or a replacement for the existing OTA path. The independent
checksum is for integrity; trust the reviewed Git revision and provenance.
Windows requires Python/Tk/Git; Linux requires Python and a configured OS,
network and SSH or a console. No installer disables host verification, changes drivers or installs unrelated third-party applications. Guided onboarding first checks the local Tailscale client. With explicit consent, fresh Linux installs can run the official Linux Tailscale installer and sign in via its official URL or QR code; Windows opens the official download page. It never resets existing network settings. Verify the intended tailnet/coordinator. Fresh installs refuse existing state; use
the reviewed compatible update path for enrolled machines.

The helper supports --check (bounded read-only JSON including tailscaleState for local diagnostics), --install (copy checked source only), and --guide
(explicit local/user-interactive install and pairing). Windows opens the
existing agent GUI after installing. Linux guided setup and the Windows SSH wizard use the same reviewed fresh setup program. They check 64-bit Linux and Python, retrieve the exact managed release over private HTTPS using the existing four-digit PIN, enable a user service, and optionally enable lingering with the owner’s consent. The SSH wizard is launched locally from the Windows Agent or downloaded from Devices → Pair a device. It accepts a private IP and regular SSH username; OpenSSH prompts securely for the password/host key. No arbitrary commands or new SSH server are exposed.

## Existing device recognition (future onboarding UI)
Use a locally observed NIC MAC address as a hint alongside OS/hostname and
a previously registered device identity, not as proof. Hosts may have
multiple, changed, randomized or spoofed MACs and a remote IP may not expose
its MAC. Keep an owner-controlled historical record with name and hardware
hints; prefer identity proof or verified SSH host key. Offer “Previously
seen device — reuse name and compatible settings?” only after owner review.
Never restore revoked tokens or silently carry forward Qwen/model/slicing
permissions. Issue a fresh credential after explicit approval. Forget/block
removes trust; adjust history retention with privacy controls. No normal
worker polling authorizes re-enrollment.

## Release
The packaging workflow creates a review artifact only. A maintainer verifies
the source commit, checksums and actual platform smoke tests before
publishing these archives as GitHub release assets. OTA remains a separate
owner-approved action. Backup coordinator authority, failover, optional OAuth-assisted Tailscale provisioning and native mobile installation remain separate tracked work.


Optional advanced compatibility: a 30-minute PIN-authorized setup file can be downloaded from the coordinator
and copied to USB for Linux. Use `./install-agent.sh --install --setup-file
/path/MyAICloud-Setup.json` in the matching fresh kit. This redeems a one-use
ticket from a file without exposing it in shell arguments, then leaves the
agent paired and paused. The file is not an OS installer; automatic USB
mounting, boot provisioning and integrated Windows SSH wizard remain future
work. Existing agents use an explicit reviewed upgrade, not fresh install.
