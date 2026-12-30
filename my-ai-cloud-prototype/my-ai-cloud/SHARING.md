# Device sharing rules

Open Settings & connections and choose Device sharing rules. Select a device and save with the workspace PIN on a private, managed coordinator. Apply changes to each device separately. Limits apply when assigning new work. Status checks, active jobs and result collection continue.

* Start is inclusive. End is exclusive. Equal times allow the entire day. Overnight periods use the coordinator's local clock.
* A positive charge minimum requires mains power or a battery reading at or above the minimum. CPU and RAM limits below 100 require fresh telemetry. Missing readings hold the request. Raspberry Pi systems without a power reading should use zero for the charge minimum.
* A free VRAM minimum applies to Shapecast and can only add a restriction to the engine's existing checks. Measurements cannot be combined across cards. Existing memory checks and any prior out-of-memory history still apply.
* The split suggestion ranks eligible devices by preference, then measured CPU and RAM pressure plus GPU pressure for shape work. The owner can pin a different pair. A dropped worker never triggers a move to another machine. A job that was never claimed may wait for the original agent. An uncertain claim is never replayed automatically.
* These are admission rules, not CPU throttles, OS process controls or a way to suspend apps. An owner who has approved more than one device for a slice still gets the first eligible claimant within that list.
