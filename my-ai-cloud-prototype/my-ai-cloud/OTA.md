# My AI Cloud 0.3.0 preview

For v0.3.5, see [My AI Cloud Agent](AGENT.md) for sign-in, reconnect, pause and upgrade instructions.

## One-time setup

Wait for all work to finish, including manual reference review and uncertain dispatches. Keep the existing launchers available. Preserve private Tailscale Serve on DAMIEN port 47844. Leave Cortex Workshop and the separate bridge alone.

Use a separate clean checkout of the pinned review commit on each computer, including the sibling local-bridge folder. Use only a trusted Windows owner account. Protect the checkout, management folder and backups from other users. Keep the checkout as the stable launcher. The updater requires Git access to the configured repository from both accounts.

1. On DAMIEN run preview_upgrade.py from my-ai-cloud with the existing CloudRuntime027 virtual environment. It checks the saved PIN, Shapecast contract, tests, projects, pairing, GLBs, queue and worker ledgers. At READY TO SWITCH, stop only the idle old preview gracefully. The script rechecks idle state under locks, backs up the configured package, config, management files and state, then creates a separate CloudRuntime027/ota-management home. Keep the prior preview checkout intact. A foreground SSH launch depends on the session. For independent startup, use Register-ManagedStartup.ps1 from the stable checkout with the new management home, after checking for competing tasks and stopping the foreground launcher when idle. No task registration, OS reboot, SSH changes or network publication occurs automatically.
2. For subsequent starts run managed.py --home with the absolute ota-management directory using the same Python environment. Do not repeat setup. In Settings & connections open Updates & remote maintenance. Enable automatic updates once with your PIN if wanted. Check your Git credentials, Node and manufacturing dependencies before enabling. All coordinator tests must pass without skips on future upgrades.
3. On the laptop pause the previous worker when idle and close it. Run Start-Managed-Worker.cmd from the new checkout. Check the saved pairing and select Resume sharing. Enable automatic updates on this worker separately. Do not run two copies. Choose Exit agent while idle and use Restore-Previous-Worker.cmd for manual rollback after a successful worker update.
4. Reopen the private phone URL after the switch. Sign back in and verify project history, saved model, laptop revision and provider readiness.

## Publishing and recovery

Only promote reviewed forward commits to releases/my-ai-cloud-managed. Protect that branch and restrict write access. Publishing code there authorizes execution on opted-in machines. A SHA and ancestry check do not authenticate a publisher. No updates from main or review branches. Keep future releases compatible with the previous database and worker protocol. Test any migrations separately before publication.

The coordinator checks at startup and every 15 minutes while running. Notices appear inside the unlocked app. Automatic installation defaults off. The pending revision is saved locally. A queued switch waits for idle before the coordinator closes, tests a separate checkout and verifies a backup. The service is unavailable while tests and backup run. A moved target or failed test keeps the prior code and pauses automatic installation. A launch failure before the ready marker restores the previous pointer. Later failures need manual rollback. Rollback preserves current data and pauses upgrades. The previous pointer is available after the first successful managed switch.

The worker learns the coordinator revision on authenticated idle polls. It independently checks that exact release against GitHub, tests the outbound worker suite and import, and restarts sharing after an update. It can follow a rollback only to its own retained previous revision. A failed worker update pauses its automatic updates. Check both revisions after recovery. Keep updates backward compatible during mixed-version operation.

Phones use the web app. This channel does not replace Windows, Ollama, models, Shapecast, Tailscale, third-party tools, firmware or the stable launcher itself.
