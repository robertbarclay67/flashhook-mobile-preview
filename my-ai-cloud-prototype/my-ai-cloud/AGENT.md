# My AI Cloud Agent · Personal Distributed AI

## Upgrade a paired Windows laptop to v0.3.5

1. On the phone, open **Settings & connections → Updates & remote maintenance**. Tap **Refresh status**. If needed, check for updates and choose **Install when idle**. Re-enter the workspace PIN for each action. Sign back in after the coordinator restarts.
2. Leave the existing laptop worker running with **Auto-update from GitHub after the coordinator updates** enabled. If closed, run **Start-Managed-Worker.cmd** from the current managed package and choose **Resume sharing**. An offline agent cannot receive an OTA until it reconnects. Keep the current pairing.
3. In **My AI Cloud Agent · 0.3.5** select **Start at Windows sign-in** and **Resume sharing automatically** once. Choose **Resume sharing** if paused. The two options are independent. Enabling startup alone opens the agent at sign-in without granting permission to share. A user who opted in can uncheck each option later.
4. For slicing, also enable **Allow Bambu Studio slicing** on this laptop. A compatible queued plate may be picked up immediately. Only enable **Allow phone to open approved slices in Studio** if you also want that separate permission. The agent does not send print commands.
5. In **AI Directory** check each device. The coordinator card shows whether a compatible Windows boot task was found. The laptop card shows its agent version, last reported settings, availability and Studio readiness. Windows Startup Apps can override a registered sign-in entry.
6. If an existing AMS plate says **Queued**, open the AMS tab to check the target and waiting reason. Keep the same plate. After the agent picks it up, wait for **Review layers**. No new model or print set is needed.

The original console-based launcher can still own the first OTA session. Leave that console open during work. At the next Windows sign-in the new background launch takes over. To switch sooner, wait for idle, select **Exit agent**, then run the updated **Start-Managed-Worker.cmd**. The new launcher also brings an existing agent window forward.

## Device behavior

- The managed coordinator is the agent for its own host. It keeps the existing Windows task, private origin, application identity, data and updater. Do not pair a second agent on that host. A missing or disabled task needs local attention. The OTA does not register another boot service or collect a Windows password.
- On an interactive laptop, the agent runs in the paired Windows user's session. Sign in to Windows after reboot. Closing the agent window leaves it in the notification area. Click the lime cloud icon, possibly under the hidden icons arrow, to return. If Explorer is unavailable the window minimizes to the taskbar.
- **Pause sharing** pauses future pickups until a manual resume, even across sign-ins. **Exit agent** finishes current work and stops this session. Clear the startup checkbox to stop future sign-in launches. To roll back, wait for idle, turn off sign-in startup, exit the agent and use **Restore-Previous-Worker.cmd**. Review update preferences on both devices.
- Auto-resume is tied to the local pairing. Replacing the pairing requires new consent. Sharing, permission to slice, permission to open approved files and OTA updates are separate choices. The agent retries temporary network failures. If access is refused, check the pairing and the signed-in Windows account.
- The sign-in option registers **My AI Cloud Agent** under the current user's Windows Startup Apps. Its small local Python bootstrap in the existing FlashHookQwen folder reads the managed package pointer on every login. No inbound listener, router configuration or new VPN is required. Keep the existing private connection running.
- This release supports the existing Windows coordinator and paired Windows laptop. It uses the current Qwen and Bambu Studio adapters. No Linux agent, automatic enrollment or embedded VPN is included.
