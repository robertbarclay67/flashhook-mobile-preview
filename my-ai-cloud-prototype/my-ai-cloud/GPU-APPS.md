# VRAM by app · My AI Cloud v0.3.2.4 preview

Use Live activity on the phone and choose **VRAM by app** on the local Shapecast device. Refresh apps for a new Windows reading. A scan works without a job. Your browser sees app names, process IDs and estimated dedicated memory. This information stays on the private coordinator and browser. Windows can attribute the same allocation to more than one process. Use the GPU free-memory reading to judge actual headroom, never a sum of the rows. Laptop memory is separate.

## Close and reopen

1. Save your work, including changed presets and playlists. Finish slicing, sending, printing from the computer or playing media before selecting an application. The coordinator cannot independently check every application's internal work.
2. Enable Shapecast priority on the local Windows coordinator and queue a job for validation. A confirmed active Shapecast job also qualifies. Select the right app instances by process ID within 90 seconds of scanning. A replacement process requires a new review.
3. Check the device and project, confirm saved work and inactivity, then enter the workspace PIN and tap **Approve close and reopen**. Up to four selections per request. Generation always has its own approval.
4. A normal close request can leave a prompt on the desktop. Respond there. The coordinator never chooses a dialog answer, saves a document, or forces an exit. If the window stays open for a minute, check it locally.
5. Successfully closed apps are scheduled to reopen after all local Shapecast work releases the GPU, including after a failure or cancellation. A job waiting for reference selection or an unresolved dispatch keeps the hold. Review the app history in Live activity. Reopening starts a fresh app without filenames or prior arguments. Use Recent projects for your saved files. An interrupted operation or uncertain restart can require opening the app manually.

## Boundaries

Only the enrolled private Windows coordinator with its saved PIN can request a close. The laptop and public or demo pages cannot serve as desktop targets. Only Bambu Studio and idle VLC from standard Program Files locations are candidates. Unexpected windows, remembered Bambu save preferences, unverified owners, changed executables and identified unsaved changes block the request. System services, browsers, the GPU driver and AI runtimes remain view-only. Keep the Windows desktop user signed in. When the coordinator is in a separate SSH session it requests a temporary one-use Windows task under the same user's limited interactive token. No password is saved by this task.

The coordinator records app identity and action status locally in the project database. It rechecks active dispatches and worker capacity before reopening. Managed updates wait for unresolved close or restoration actions. A restart leaves interrupted actions for manual review. The current release does not link to any slicer or automatically start a print.

## First Windows check

Use an idle, saved copy of a nonessential project. First compare the read-only list to Windows. Check that a protected process cannot be selected. Queue a request, close one eligible idle app, compare free memory, then cancel **before dispatch**. Verify a single fresh window opens and inspect the action history. A generation is unnecessary for this check.
