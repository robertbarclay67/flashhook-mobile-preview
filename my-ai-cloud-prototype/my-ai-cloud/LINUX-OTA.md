# Linux OTA (v0.5.4)

One-time local bootstrap, then follow the managed DAMIEN revision automatically
when idle. No GitHub credentials on Linux, no inbound SSH requirement, no
shell commands from coordinator. The authenticated private worker endpoint
serves an allowlisted archive built **from the active coordinator's committed
Git tree**, not its live state. Existing paired Linux devices authorize this
trust relationship by locally enabling follow. The owner must trust the
coordinator and its reviewed managed branch (same trust boundary as pairing).
Linux verifies the exact advertised commit, archive and per-file SHA-256,
bounded paths/sizes and focused Linux agent tests. Unlike Windows Git-based OTA,
it does not independently fetch GitHub or verify ancestry; the managed host
has already done that. No external provider, package manager, driver, Tailscale,
Qwen model, GPU configuration, systemd boot policy or pairing change.

## Existing paired units (RASPI and BC-250)
1. First install v0.5.4 on DAMIEN via managed OTA.
2. On each existing Linux user account, extract the separately distributed
   `MyAICloud-Linux-OTA-Bootstrap-v0.5.4.zip` and run
   `python3 -I -B bootstrap_linux_ota.py --check`, then
   `python3 -I -B bootstrap_linux_ota.py --apply`.
3. Confirm the selected device has no active or queued task, type IDLE locally.
   The bootstrap verifies the archive, runs a fixture preflight, and adds only
   the dedicated user-service ExecStart drop-in; the original source and unit
   are retained. Do not use sudo or re-pair. Confirm phone shows online
   v0.5.4 and Following OTA. Test a reboot and a split Qwen job on BC-250.
4. When a later new release is installed on DAMIEN and the network is idle,
   following Linux devices receive the new exact version. A disconnected
   following device obtains the currently installed version on return. No
   separate downloadable upgrade should be needed.
5. A failed download/stage retains prior code and pauses following to avoid
   repeated disruption. Use `python3 ~/.local/share/my-ai-cloud-ota/linux_ota.py
   enable-ota` after diagnosing and verifying the host, or pause locally
   with `pause-ota`. The stable launcher can also run `check`, `resume`,
   `allow-qwen`, etc. Do not use the old source for new control options.
   If bootstrap fails, original service is restored; inspect retained
   directories. To restore the pre-bootstrap user service, keep the kit and
   run `python3 -I -B bootstrap_linux_ota.py --rollback` when idle.
6. An older coordinator without Linux archives cannot deliver an update.
   The agent pauses following on unsupported offers and continues using its
   existing source. A new candidate that cannot report an authenticated
   first poll (or local paused state) within 120 seconds falls back to its
   previous managed source. Initial bootstrap separately restores the old
   service if it does not become ready.

This only enables version following, not automatic tool qualification,
software installation, new execution permissions, or a backup coordinator.
