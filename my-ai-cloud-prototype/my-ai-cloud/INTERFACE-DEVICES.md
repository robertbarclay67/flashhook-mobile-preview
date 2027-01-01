# Visual interface devices (v0.5.6 candidate)

From an Android phone/tablet (or another compatible browser), open the existing
private HTTPS My AI Cloud URL, unlock normally, open Devices and select
**Add this phone, tablet or display**. Enter a unique device name, choose the
type and platform, then confirm with the existing workspace PIN.

The same workspace, projects, approvals and controls are available to that
browser. Registration does not create a new authentication method. A random
browser-specific key is stored locally and its SHA-256 digest is stored on
the coordinator. No IMEI, MAC address, app inventory, contact information, or
hardware fingerprint is requested. Presence expires after 45 seconds without
an authenticated foreground report. A closed/locked browser remains registered
and will show Not active. Register each intended browser profile once;
cleared site storage or separate browser profiles are separate identities.
Removing registration does not revoke the workspace PIN, Tailscale membership,
or an already unlocked session; use the existing lock/access controls as needed.

Devices offers List, Compact, Large icons and Small icons layouts, remembered
locally by browser. Larger screens can use the available width. Browser-only
interfaces are kept separate from the agent directory and never appear as
Qwen, Shapecast or slicing targets. Windows and Linux hosts retain compatibility
with the visual workspace through a supported browser; no physical display
or graphical desktop is inferred from telemetry.

A native Android agent/APK is a separate milestone. It will need user-approved
allowlisted Android app discovery, local capability tests and separately
approved adapters. Android package visibility and background execution limits
must be respected. No general purpose remote command, arbitrary app launch,
or broad package inventory permission is introduced in this candidate.
