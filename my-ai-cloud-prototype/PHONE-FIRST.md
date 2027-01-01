# My AI Cloud v0.5.3 — phone-first workspace

This release reorganizes the coordinator interface, not the job protocol,
authorization, storage schema, provider adapters, or Tailscale configuration.
Existing projects, paired identities and local sharing grants are retained by
the managed updater. The user must approve the exact offered revision unless
automatic updates were already enabled.

- The existing private origin's root serves the phone interface directly.
  `/phone.html` is a compatible alias. Settings → AI Director is the entry
  to the advanced workspace; `/director.html` remains available directly
  and returns to phone Settings. The full director groups Projects,
  Resources and Settings without removing the old protected controls.
- Home summarizes the network and actionable projects. Projects have
  Overview, Tasks, Print files and History. Plan/queue/exact request
  approval, writing, actual Shapecast reference selection, explicit model
  source and three-file preparation, slicing review, and Studio open use
  the existing private APIs. No printing is automatic.
- Device pages separate Overview, Hardware, Tools, and Sharing; tools
  and projects paginate. The directory distinguishes detection from
  execution qualification, includes workflow/module filters, and shows
  Videosly.ai only as an unqualified prospect. No new applications or
  provider adapters are installed.
- Settings contains pairing and device management, AI Director and OTA.
  Check updates before installing; the install button is disabled while
  current, checking, unavailable or already queued. It requires the PIN,
  confirmation and exact offered revision when an update is available.

## Owner acceptance on the private network

1. On v0.5.2, open Updates & remote maintenance, check and approve v0.5.3
   when idle. Wait for the managed preflight, backup, and restart. Open
   the existing private coordinator URL; unlock. Home should be the
   initial view, not the previous long AI Director page.
2. Devices should list DAMIEN, LAPTOP, RASPI and BC-250. Verify live
   connection and actual versions, CPU/RAM/VRAM, hardware and software
   reports. A missing or stale sensor is not evidence of a working GPU.
3. On BC-250 Hardware, compare reported active CUs against kernel and
   Vulkan observations, and compare Qwen metrics with Ollama. Verify
   the tool inventory filters, detect-only labels and rescan.
4. Open a saved project. Check overview, writing result, actual reference
   selection if pending, and print-file versions. Test a small new split
   project with Qwen on BC-250 and Shapecast on DAMIEN, using the exact
   approval before generation. Use a compatible slicer device and review
   individual plates; Studio open does not print.
5. Settings → AI Director → Full advanced controls, and return to phone
   Settings. Verify Projects, Resources and Settings in the advanced view.
   Check for updates again; already-current must disable Install when idle.
6. Managed Windows agents can update through their established updater.
   Already enrolled v0.5.2 Linux agents can continue reporting; v0.5.3
   Linux source/packaging version is available for a separately reviewed
   upgrade. Deferred Linux OTA, integrated SSH provisioning, automatic USB
   detection, new adapters and backup-coordinator failover are not added here.
   Do not re-pair a working agent just to test the phone layout.

## Release evidence

Local regression testing uses synthetic engine, device, slicing, enrollment
and update responses, not the owner's actual hardware. The managed Windows
updater runs its own preflight before switching. Preserve the existing
backup and rollback options; if maintenance fails, inspect the error
instead of repeatedly requesting installation.
