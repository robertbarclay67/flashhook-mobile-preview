# My AI Cloud on Linux

These instructions are for a future device trial. The simulations use synthetic model and network responses. No physical Pi, BC-250, GPU driver or sign-in service has been qualified.

## Choose a role

- **Raspberry Pi running 64-bit ARM Linux** shares CPU and RAM percentages. All ARM64 systems stay in telemetry mode, including the 2 GB Pi. The agent never sends them drawing, slicing or inference work.
- **64-bit x86 Linux, including a candidate BC-250** starts in telemetry mode. A local owner may approve planning and writing with a resident Ollama `qwen3:4b` model. The simulation policy requires at least 6144 MiB total RAM and 1536 MiB available, a matching model digest and a local model report with the entire model in GPU memory. These limits are provisional. Shared-memory devices may report insufficient capacity. No inference performance or compatibility is assumed from the device name.
- **Both roles** use the existing outbound pairing protocol. No incoming port, Bambu Studio, printer, Shapecast, shell execution or remote third-party software installation is offered. For managed version following on existing units, see [Linux OTA](LINUX-OTA.md).

## Pair from the device

Use a regular user account with Python 3.11 or later and a working private connection to your coordinator. Copy the complete reviewed package to `~/.local/share/my-ai-cloud/`, retaining the sibling `my-ai-cloud` and `local-bridge` directories. Keep this tree writable only by its owner. Replace the sample private URL and name below. Generate a one-time code in the coordinator's device directory and enter it only at the hidden prompt.

```bash
cd ~/.local/share/my-ai-cloud/my-ai-cloud
python3 -I -B linux_agent.py pair --origin https://host.example.ts.net --name Pi4 --share-telemetry
python3 -I -B linux_agent.py resume
python3 -I -B linux_agent.py check
```

Pairing consents to the selected label, Linux agent version, startup registration, sharing mode, capacity reason, battery status and CPU/RAM use. The local profile and task receipt ledger live in `~/.local/state/my-ai-cloud/linux-agent/`. The bearer credential is protected by owner-only file permissions and stored in plaintext. Protect the account and disk. Existing pairings cannot be overwritten. Revoke a lost device from the coordinator.

To include discovered tool and hardware metadata, run `python3 -I -B linux_agent.py share-inventory`. Use `hide-inventory` to stop including it. The default is off.

## Run independently

For a foreground session run `python3 -I -B linux_agent.py run`. Alternatively, register the supplied user service with the following commands in the same package folder after pairing.

```bash
install -d -m 700 ~/.config/systemd/user
install -m 600 my-ai-cloud-agent.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now my-ai-cloud-agent.service
systemctl --user status my-ai-cloud-agent.service
```

A user service starts with the user manager, ordinarily at sign-in. Boot without sign-in depends on host policy for user lingering. This package makes no changes to that policy. Registration on the phone refers to the standard unit symlink. Check the service state and fresh telemetry to confirm it is running. For removal run `systemctl --user disable --now my-ai-cloud-agent.service` and revoke pairing on the coordinator.

## Approve and withdraw Qwen

On a qualified x86 host, independently preload the exact model locally and inspect the backend. Run `python3 -I -B linux_agent.py check`, then `python3 -I -B linux_agent.py allow-qwen` only if you agree to receive planning and writing prompts. This pins the currently resident model digest. Approval enables capability reporting. The coordinator still controls assignments. Model eviction, digest changes or low memory prevent new inference. A completed inference requests five minutes of model residency. Reload a trusted model locally after eviction. Reapprove after any model change.

Use `deny-qwen` to return to telemetry. Use `pause` to stop polling after the current task finishes. Use `resume` to reconnect. The agent backs off for up to 60 seconds during outages, stops on credential rejection and records task IDs before inference to prevent replay after an ambiguous connection loss. Review unfinished tasks manually before submitting a new request.
