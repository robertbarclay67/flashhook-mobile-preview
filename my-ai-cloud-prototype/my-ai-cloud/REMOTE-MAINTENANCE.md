# Remote maintenance · 0.3.3 review

The unlocked dashboard uses authenticated snapshots. It shows the coordinator revision, update policy, queued actions, GPU reservations, project review counts, worker revisions and fresh memory readings. Expand Live activity for CPU, GPU, RAM and task times. Manage updates opens the existing PIN-confirmed controls. Download diagnostics creates a local JSON summary with device roles, revision prefixes, event codes, counters and readings. It excludes prompts, labels, credentials, raw logs and job IDs.

The managed launcher and server write up to 60 events under the managed home. Use the matching launcher for complete install, backup and rollback history. An older stable launcher cannot supply all phases. While the server is offline the page retains its last snapshot. Reconnect and unlock after a switch. History starts with this version. A queued request can wait on worker leases even when GPU reservations show zero. After a failed upgrade, check the actual active revision before retrying. Keep the previous release and backup until verified.

This review branch is separate from the managed release channel. No GitHub credentials or private status reporter run in the web app. The private handoff is independently usable during coordinator downtime.
