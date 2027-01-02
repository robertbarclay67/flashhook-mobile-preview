# Private device onboarding

Connect to the owner's private Tailscale network first. On the new agent,
use the coordinator's exact private HTTPS address and the same four-digit
workspace PIN selected on the initial coordinator setup. No generated
invitation, second code, or separate owner approval is required for fresh
enrollment. This is only enabled on a live managed private PIN-mode
coordinator. Each successful enrollment generates an independent random
256-bit device credential, stored by the agent with its existing protected
profile; the workspace PIN is not stored in that profile. The coordinator
stores only the device credential digest. The PIN retry budget is shared
with workspace unlock: five incorrect attempts block further guesses for
15 minutes, including across browser sessions, until the oldest expires.
The counter is in memory and resets at coordinator restart. Keep Tailscale
Serve private: do not expose the coordinator using Funnel or public forwarding.
The owner trusts members of their tailnet who know the workspace PIN.

The current agent automatically shares inventory after enrollment. Existing
local permissions and qualification still control Qwen and Studio execution,
and specific jobs retain their approvals. Pairing does not prove verified
hardware identity; choose the friendly display name after the reported
hostname appears. Existing credentials and sharing settings are unchanged.
Revoking a device rejects its old credential. A person with the workspace
PIN and tailnet access can intentionally enroll again from a fresh install.
Historical recovery with an existing revoked credential still requires the
existing owner approval. Legacy six/12-character invitations and USB files
remain optional compatibility mechanisms under advanced setup only.

## Connectivity-first onboarding (v0.5.8 candidate)

New agent setup starts with the guided local Tailscale status check. A connected
client proceeds without changes. If missing, the Windows helper offers the official download page; the Linux helper can download and run the official Linux installer after consent. An installed client needing sign-in or reconnection can run
the fixed Tailscale sign-in command only after the local user agrees. There is no My AI Cloud password capture, unattended privilege elevation, reset, tag/routing/SSH/Serve/Funnel change, or silent third-party package installation. On Android, the official client
still handles its sign-in and VPN permission. Once connected, proceed with the
same workspace PIN. A one-use USB ticket is optional for headless setup.

On an already private coordinator, Devices → Pair a device first shows the
network step, followed by agent/browser enrollment. The explicit, separate
PIN-protected Find Tailscale devices request reads the local daemon's status.
It shows only bounded peer hostnames, platform categories, Tailscale IPs and
reported online status. No raw daemon data, keys, account email, public address,
network routes or peer identity data are returned, stored or included in the
normal snapshot/export. The result is not proof of app enrollment, address
reachability or authorization; no peer receives an agent credential merely
by appearing. Do not use a hostname as verified device identity.

## Headless setup wizard (v0.5.8)

On Windows, use the installed Agent’s Add Linux device control, or open the
private workspace → Devices → Pair a device → Headless Linux and download the
wizard. Extract the ZIP and double-click Start-Headless-Setup.cmd. Choose the
fresh Linux device’s private LAN/Tailscale IPv4 address and non-root SSH user.
Native Windows OpenSSH verifies the host key and prompts for credentials.
The wizard is a fixed setup flow, not an SSH shell exposed to the phone. It
checks the remote OS and architecture, installs the vendor Tailscale Linux
client with approval if absent, guides official sign-in, verifies tailnet
suffix, then prompts privately for the existing workspace PIN. The PIN
authorizes the current bounded Linux source bundle and fresh pairing; it is
never in arguments or a file. The exact managed release is hash checked and
its Linux tests run in a temporary directory before installing the user
service. Optional lingering enables startup after logout/reboot. Pairing
automatically enables inventory and OTA; execution grants still follow local
qualification. Existing installs and pairings are refused, not reset. The
native SSH password and any sudo/Tailscale prompts are provided to the OS,
not collected by the web coordinator.

## Optional future API-assisted provisioning

For a personal tailnet, prefer the supported user-authorized OAuth app
device provisioning flow with one-time auth-key scope
`auth_keys:create:once`, explicit user consent and no refresh token. It is
restricted to the tailnet where the app is configured. An alternative for
dedicated headless tagged workers is a separately approved, narrowly
tag-scoped OAuth client issuing a single-use, non-ephemeral enrollment key
with the shortest practical permitted expiry. Neither makes a device a
My AI Cloud agent. Preserve administrator device approval by default.
Never store the Tailscale login password, embed OAuth secrets in agent
packages, pass reusable keys to the phone/browser, or expose them in logs.
A new device cannot contact a tailnet-only OAuth callback before it joins;
a deliberate bootstrap/return-channel design and administrator approval
are prerequisites, not an implicit public listener. Android still requires
the OS VPN authorization. Use the official supported Tailscale client.

References: https://tailscale.com/docs/features/oauth-apps/device-provisioning ,
https://tailscale.com/docs/features/oauth-clients ,
https://tailscale.com/docs/reference/tailscale-cli/up ,
https://tailscale.com/docs/install/android .
