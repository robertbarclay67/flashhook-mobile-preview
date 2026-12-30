# Hardware and tools

In a managed private workspace, unlock the phone dashboard and open the device directory in Settings. Expand **Hardware & tools** on a device card. The coordinator checks its local adapters on demand. A paired Windows agent must first opt in with **Share hardware and supported tool inventory**. Permission applies only to that pairing. Turn off the checkbox to remove the report on the next poll. Replacing or forgetting the pairing clears consent.

A card can show the OS family, architecture, logical CPU count, total RAM, GPU vendor, total and free VRAM, and a fixed list of tools. Free VRAM reflects a sample. The scheduler still checks resources before dispatch. Missing values mean unknown.

- **Detected only** means a supported install location or local service was present. OrcaSlicer and DaVinci Resolve have no execution adapter in this release.
- **Compatible** means a model or Bambu system profile check passed. It gives no slicing or printing permission.
- **Shared** means an existing approved adapter is enabled. A busy device or mismatched release can still be unavailable.
- **Available** means the adapter reported ready and no known busy condition blocked it at that check. A particular printer still requires its own compatible profile.

Discovery checks fixed locations, local Ollama model tags, Bambu profiles and configured local health adapters. It does not scan the network, install or start tools, upload paths or credentials, or send work. Custom software locations can be missed. Ambiguous GPU memory is omitted. Inventory probes run in the background about once a minute while active. Stale agent reports disappear after 15 seconds. The optional poll field is ignored by older coordinators.

## Simulation

Run `python -B -m unittest discover -s tests -p test_discovery.py` from the app folder. The four fixtures represent an RTX coordinator, a laptop, a Pi and an AMD board. Their values are synthetic. No fixture grants access to a real device. The browser scenario in `tests/agent_ui.cjs` intercepts all app requests and checks the mobile card across a refresh.
