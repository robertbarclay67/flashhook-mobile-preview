# Private device invitations

Use a private, managed workspace and open the device invitations panel under Settings. Enter the name shown on the agent. Select only the permissions the device needs. Confirm the name and permissions, enter the workspace PIN and give the one-time code directly to the person setting up the agent. Pair using the private coordinator address. A second eligible agent must have its own code. Phone and workstation access still depend on the existing private network and trusted HTTPS.

* The code is valid for five minutes, has six attempts and is bound to one device name. Device names are self-reported. Keep the code private. This is not hardware identity verification.
* All agents share basic activity, including supported load and power readings. Enable each of Qwen, Studio and hardware/software inventory separately. Studio still requires device-side permission and a compatible release. Each slice and any subsequent Studio handoff need their own approvals.
* Revocation prevents future claims. It cannot remove data already received or cancel an external job already in progress. Enroll again to change permissions.
* Existing pairings remain compatible. Their existing permissions persist until revoked. Use scoped invitations for new members. Restricted agents are stored separately so an older coordinator does not silently treat them as legacy pairings. A rollback can require re-enrollment or reapplying a revocation if an old database backup is restored.
* Link status summarizes the coordinator's Tailscale daemon. Check each device heartbeat separately. The integration leaves existing routes and firewall settings alone. No new VPN, peer scans or public listeners are included.
