# Mobile coordinators and workspace devices (v0.5.7 candidate)

From an Android phone/tablet (or another compatible browser), open the existing
private HTTPS My AI Cloud URL, unlock normally, open Devices and select
**Add this phone, tablet or device**. Enter a unique device name, choose the
type and platform, then confirm with the existing workspace PIN. Devices
already registered in v0.5.6 retain their existing identities and labels.

Phone and tablet registrations are shown as mobile coordinators. They have the
same Overview, Hardware, Tools, and Sharing navigation as the installed
agents. They can submit projects, choose available workers, review artifacts,
approve work and observe results via the primary coordinator. This is genuine
remote project control, not an independent replica or an execution worker.

Hardware sharing is off by default. Enable it from the registered browser's
Hardware or Sharing tab and confirm with the workspace PIN. The coordinator
stores this preference, and temporarily reports only rounded browser memory
hints, logical thread hints, CSS screen dimensions, touch points and presence
of a small set of browser APIs (WebAssembly, WebGPU, file access and share sheet).
These are advisory browser values, not measured RAM, physical core count,
battery, GPU load or proof of compute compatibility. The owner can revoke
hardware reporting from any authorized device. Reports expire after 45 seconds,
are not stored in the persistent inventory, and may be included in the
owner-requested private inventory export.

Registration does not create a new authentication method. A random
browser-specific key is stored locally and its SHA-256 digest is stored on
the coordinator. No IMEI, MAC address, installed app list, contact information,
or persistent hardware fingerprint is requested. Presence expires after
45 seconds without an authenticated foreground report. A closed/locked
browser remains registered and will show Not active. Register each intended
browser profile once; cleared site storage or separate browser profiles are
separate identities. Removing registration does not revoke the workspace PIN,
Tailscale membership, or an already unlocked session; use the existing
lock/access controls as needed.

Devices offers List, Compact, Large icons and Small icons layouts, remembered
locally by browser. Larger screens use the available width. Browser-only
workspace devices are separate from the agent directory and never appear as
Qwen, Shapecast or slicing execution targets. Windows and Linux hosts retain
compatibility with the same workspace through a supported browser.

## Native Android integration: next milestone, not implemented here

The eventual APK should enroll against the existing device registration with
explicit owner confirmation, using a separate revocable agent credential
rather than the browser identity or workspace PIN as a bearer token. The
native agent should report supported hardware and allowlisted installed app
and AI-runtime metadata, distinguish installed vs verified vs shared, and
run only approved, bounded adapters via supported app APIs. Native reporting,
background operation and each shared execution tool require separate permission.
Unknown or unsupported tools remain unqualified. App visibility and background
execution limits must be respected; no arbitrary remote shell, generic app
launch, or broad package inventory permission is introduced in this candidate.
Native execution requires device-specific preflight and actual sample tests.
Do not route work merely because a browser exposes WebGPU or an app is installed.

Independent coordinator failover is a distinct milestone: replicate project and
job state, elect a single active authority, enforce fencing/idempotency and
preserve approval and job leases; test recovery and split-brain scenarios before
promoting a backup. Mobile clients currently rely on the primary coordinator for
routing and durable results. Native APK builds and Android hardware testing
remain outstanding.
