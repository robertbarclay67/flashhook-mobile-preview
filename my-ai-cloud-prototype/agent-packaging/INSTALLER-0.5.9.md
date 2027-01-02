# My AI Cloud v0.5.9 fresh-install preview

This is a **separate preview branch**, not a managed OTA release. Do not uninstall
or re-pair existing devices. The Windows setup ZIP installs the trusted vendor
prerequisites with your approval, retrieves the exact GitHub source revision,
and starts a guided setup. It does not include private keys or your PIN.

## New Windows laptop

Extract the entire ZIP to a local folder and double-click Start-MyAICloud.cmd.
Use a normal Windows account; approve the vendor installation prompts as needed.
Requires Windows 10/11 with WinGet/App Installer and internet access. Python
3.12, Git and Tailscale are acquired as missing prerequisites. Select Join
existing workspace. If you have a one-time USB setup file or a plain-text, single-use Tailscale auth key file, select it; otherwise
the integrated Tailscale sign-in uses your account's official browser flow.
The wizard discovers eligible private HTTPS coordinators; choose yours.
The existing agent window will request the workspace PIN once. Hardware and
tool inventory are shared on pairing. Enable the agent's sign-in startup and
automatic resume if desired. Leave OTA following off during this preview.
Do not send your PIN or OAuth credentials to anyone.

## Desktop shortcut and repair / relaunch

New Windows agents receive a **My AI Cloud Agent** desktop shortcut and Start
menu shortcut. The launcher reads the current managed pointer and starts the
agent without a visible CMD window. Close the setup window after the agent
opens. Use the agent's normal Exit command to stop it, or close its interface
to minimize/hide it. Start at Windows sign-in and automatic resume remain
your own sharing choices.

For an already installed Windows agent, double-click this updated installer
and choose **4. Repair / relaunch existing Windows agent**. This rebuilds the
launcher and links, then requests the current agent to open. It does not
change the current code revision, pairing, credentials, update preference, or
Tailscale. It does not reinstall missing agent source or reset a broken
pairing. If the agent was launched from an old CMD window, finish its work
and select Exit agent first, then open the new desktop shortcut. Repair
does not force-stop the old process. The old installer ZIP remains usable.


## Fast test: existing Tailscale single-use auth key file

Create a non-reusable auth key in the Tailscale admin Keys page (not ephemeral
for a persistent device). Copy only the key to a local plain-text file or
trusted USB drive. On the new device choose Join existing workspace, select
the auth key file, approve the authorization and select DAMIEN from the
detected coordinators. Enter the normal workspace PIN. The file is never
uploaded to GitHub or placed on the command line. Tailscale verifies expiry
and one-time use; if its device approval policy is enabled, approve the device
as usual. This path does not require OAuth or a new tag. Only use a key from
your own network. After successful onboarding, remove the file and revoke any
unused copy/key. If already connected, the wizard does not consume the key.

## Optional no-second-login setup

Run the same installer on an already trusted Windows machine, select Prepare
one-time USB setup file. The first time only, an administrator must authorize a
dedicated Tailscale OAuth client in the admin console: scope auth_keys, one
dedicated device tag (e.g. tag:my-ai-cloud-agent). The tailnet policy must permit
that tagged device to reach the intended coordinator on HTTPS (TCP 443).
If device approval is required, explicitly approve pre-authorization for this
device. Do not grant blanket network access. The installer will not change the
ACL, expose a public Funnel, or create the OAuth client automatically. The
credential may be remembered via Windows DPAPI. The API mints a non-reusable,
non-ephemeral key with a one-hour expiry. Save the generated setup file
to a trusted USB drive. Move it physically to the new device, select it in
the wizard, then remove it when setup succeeds. The file contains a sensitive
one-use VPN credential, not the workspace PIN. Never upload it to GitHub.

A first device outside the private network cannot reach a private coordinator
to request a VPN key using just a four-digit PIN. This preview uses the USB
channel rather than introducing an Internet-accessible enrollment service.
Tailscale may still require OS administrator consent or device approval.

## First Windows coordinator

Choose Set up the first coordinator only on a clean PC, not DAMIEN or an
existing worker. Sign in to your Tailscale account once; approve the
private HTTPS Serve route. If prompted, enable HTTPS certificates in Tailscale.
Choose and confirm the four-digit workspace PIN. The wizard creates new local
state and starts the managed coordinator. It does not install AI tools or
configure unattended coordinator login; keep its console open for initial
testing. Existing Serve rules are not overwritten. Tailscale Funnel is not used.
A v0.5.9 preview cannot follow a lower stable release; leave automatic
maintenance disabled until the preview is validated and promoted.

## Linux / Raspberry Pi

Extract the Linux ZIP and run Start-MyAICloud.sh as the regular user (not root).
Requires supported 64-bit Linux, Python 3.11+, Git, curl, sudo and systemd.
The prerequisite Git/curl packages must be available through your OS package
manager. If Tailscale is missing, setup offers to install the official vendor
client. Choose the USB file or official sign-in, select the workspace, and
enter the PIN. The Linux agent installs the **current coordinator release**
(v0.5.8 if joining the current stable coordinator), with managed service, OTA
and optional lingering. It reports inventory; qualify Qwen separately.
This preview does not overwrite an existing Linux agent.
Android APK/VPN integration and USB setup from the phone UI are future work.

## Validation boundaries

This source preview is intended for owner-supervised testing, not a signed
production installer. Live Windows WinGet, Tailscale OAuth/ACLs and private
HTTPS Serve require validation on the actual devices.
