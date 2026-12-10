# Flash-Hook sneak peek and studio preview

[Open Flash-Hook](https://flash-hook.com/) · [Try the studio preview](https://flash-hook.com/studio.html)

## Public sneak peek

`index.html` is the public introduction to Flash-Hook. The original working interface is preserved at `studio.html`, with a Home link. Registration and login link to `account.html`, backed by Supabase Authentication. Plans display Basic **$9/month**, Advanced **$19/month**, and Pro **$39/month**, with **Checkout coming soon** on disabled buttons. Regular annual prices are $75.60, $159.60, and $327.60 (30% below 12 monthly payments). Code **TAYLOR** gives 40% total savings versus 12 monthly payments for the first annual term: $64.80, $136.80, and $280.80. It replaces the regular annual discount; discounts do not stack. Cards show the regular annual renewal amounts. Prices exclude applicable tax. Feature limits and billing terms remain to be finalized before checkout opens; account credentials are sent directly to Supabase, and no payment information, checkout, or recurring charges are enabled. Billing and subscription management remain future implementation work. Optional private Idea Pool sync is now available.

The landing page was checked at desktop and phone sizes, including preview navigation and horizontal overflow. Moving the studio to another path on the same origin keeps its existing storage keys; data from the previous github.io origin does not automatically migrate.

This standalone public interface contains no private Flash-Hook source, repository history, songs, recordings, assets, credentials, or internal documents. GitHub Pages serves the static interface. The account page loads a pinned Supabase client from jsDelivr and connects directly to Supabase; the studio has no analytics. User-enabled Idea Pool sync uploads local items to private account storage.

## Accounts

Registration, email confirmation, login, logout, confirmation resend, and password recovery use Supabase Authentication. The account screen uses the same HTTPS origin with an exact `https://flash-hook.com/account.html` callback. Passwords have a 12-character minimum; signup requires email confirmation. Custom SMTP uses Resend with verified `flash-hook.com` and sender `accounts@flash-hook.com`.

`auth-config.js` contains only the public project URL and publishable key. SMTP and service credentials must never be committed or exposed in client code. A provider-verified user identifies the account screen; it does not grant paid features. The account session persists in this browser. Ideas, recordings, and imports remain local until the user enables Idea Pool sync on that device.

Nine local tests passed for registration, login/logout, generic error messages, resend, recovery, callback cleanup, and rejected unverified sessions. Deployment checks confirm the public form loads and connects. The owner confirmed successful signup, delivered confirmation email, blocked pre-confirmation login, and successful login after confirmation. Real password recovery remains to be checked.

Rollback: revert the authentication release commit to restore the prior coming-soon homepage. No studio storage keys or data tables are changed. Roll back if account forms cannot connect or callbacks fail; keep confirmation enabled and checkout disabled while resolving delivery issues.

## October 19, 2026 update

The existing four studios remain: **Music** (electric lime), **Comedy** (purple), **Creator** (sky blue), and **Venture** (gold). Creator covers social media, influencer content, and YouTube tutorials. Venture covers business ideas, pitches, and new ventures. Each studio now shows a short description so those mappings are clear. Custom studios receive a generic description.

Switching studios updates the brand accent, header border, studio label, selected studio button, capture controls, notice border, Settings gear, and focus outlines. The shared Idea Pool stays neutral, including its selected editor and save control. Saved ideas remain shared across studios.

All studio buttons wrap visibly on small screens. There is no redundant Studio dropdown. The upper-right Settings gear supports touch, keyboard activation, a visible focus indicator, a hover/focus tooltip, and the accessible name “Settings.” Its scrollable panel fits the viewport.

Settings offers seven named light accents and stores a separate selection per studio in this browser. Restore default colors resets only colors. Up to 20 custom studios can be added, with names up to 32 characters and no duplicates. They receive independent color settings; the palette repeats for later additions. Colors can be shared between studios.

## Existing capture and editor behavior

Quick Capture is an experimental, permission-gated microphone recorder already present in the live preview before this update. It offers a three-second countdown, cancellation, stop/save, browser playback, and recording downloads. Recordings stay in the device's IndexedDB and are not uploaded. Download important recordings immediately: browser storage may be cleared. Microphone/browser support varies; denial or unavailable storage produces a status message. This release preserves that recorder without claiming physical-phone microphone validation.

Audio import remains disabled and displays an explanatory notice. The capture-idea shortcut focuses the shared idea editor. Ideas save locally; Lyrics and Key Data Points retain drafts while switching studios/editors within a visit, but those two drafts do not persist through reload.

## Storage and privacy

Ideas retain the original `flashhook-public-preview-ideas-v1` key. Colors use `flashhook-public-preview-colors-v1`; custom studios use `flashhook-public-preview-categories-v1`; recordings use IndexedDB `flashhook-preview-recordings-v1`.

Settings and saved data stay on the current browser/device and origin. Clearing site data removes them. New visits open Music with its saved accent. Stored categories/colors are validated and user text renders as text, not HTML. Unreadable idea storage is not overwritten; unavailable storage produces a session-only warning.

## Verification and release

JavaScript syntax checked. Browser validation uses the public HTTPS page at 320 and 390 pixel mobile viewports: studio themes, neutral Idea Pool, Settings, independent colors retained through reload, restoring defaults, shared idea saving/reload, editor switching, and in-visit draft retention. All seven accents use light colors against dark surfaces; labels and focus indicators remain visible. Browser viewport checks do not replace a physical-device or screen-reader test.

This update preserves the newer gear UI, Creator/Venture studios, and local recorder found on the live branch. No private repository was copied or published. That earlier release changed only this README and the standalone public HTML; later releases add the account, capture and sync files described below.

Deploy the repository root from `main` through the existing GitHub Pages build; no dependencies are required. Confirm the Pages Actions run succeeds and the public page shows the Creator/Venture descriptions. If loading, switching, or idea saving regresses, revert the interface commit and let Pages redeploy. Separate storage keys preserve saved ideas during an interface rollback.

To disable hosting, use repository **Settings → Pages → Branch → None → Save**; that does not delete the public repository.

## Music sequencer and shared Settings

AI provider information now lives on `settings.html`, reachable from the workshop gear. Provider connections remain disabled and marked coming soon. Internal partner/research notes are not displayed as customer controls.

Music includes a four-track, 16-step sequencer with synthesized kick, snare, hi-hat and clap, tempo (40–240 BPM), volume, presets, moving playhead and local pattern persistence. Save beat to Idea Pool writes a text pattern without losing an existing idea draft. Playback stops on studio switches, hidden tabs, and page exit. The sequencer appears only in Music.

Validated locally: step editing and reload persistence, moving playhead, stop-on-studio-switch, save to Idea Pool, Settings navigation, and 390px layout without page overflow (the step grid scrolls horizontally). No microphone recording or real-device audio test was performed. Existing recording, idea storage, themes and storyboarding remain in place. Roll back this release if those flows regress.

## Capture, file imports, project assignments and private sync

`capture.html` opens directly to Quick Capture before any workshop choice. `capture.html?start=1` requests microphone permission and starts a visible 3–2–1 countdown; browser/device restrictions may require a tap. Recording remains in the full app. Capture saves to the existing local recording database and displays recordings in the Idea Pool. Leaving the tab stops recording and requests a save. Five-minute recordings and a size stop protect capture sessions; users should stop and save before closing the page. Real microphone and physical-phone shortcut validation remain outstanding.

`settings.html` provides two downloadable PC `.url` shortcuts (Capture and App), plus the direct phone capture address. The manifest and 192/512 PNG icons describe the web-app install and capture shortcut. Actual Android installation and hardware-button mappings require device testing; no separate downloadable APK is required for normal web access. Offline web-app launch is not implemented.

Imports accept MP3/WAV/M4A/OGG, MP4/WebM/MOV, JPEG/PNG/GIF/WebP/HEIC/HEIF, PDF/Word/text/Markdown/RTF, XLSX and PPTX, up to 25 MB per file. Supported audio/video/images preview in the browser; unsupported codecs can still be downloaded. Documents are attachments, not AI-parsed or editable. Executable/HTML/SVG imports are excluded. Original files are not modified. Each recording or import ends with an Assign to project dropdown; project names and local assignments persist on the device. Assigned project labels sync with their assets; empty project names alone are local until an asset is assigned.

Private sync uses `public.flashhook_ideas` and private storage bucket `flashhook-ideas`. SQL setup is saved locally in `workshop-preview/sync-schema.sql` and was applied with owner approval. RLS permits authenticated users to read/create only their own entries. Only the project-name column can be updated; anonymous reads, arbitrary body updates and cross-account reads are blocked. File paths are scoped to the account UID. Signed asset links expire in one hour. No client service-role or SMTP secrets are present. The public Data API was already enabled.

Users explicitly choose Sync this device to upload that device's ideas, recordings and imported files to Supabase. Login alone does not import local content. Local items are never removed by sync. New saves sync while enabled; visible pages refresh shared items every 30 seconds. Sync & refresh retries uploads. Pause sync stops this device's participation and clears the displayed account items, while account copies remain stored. Account switching clears in-flight display state and prevents stale responses from exposing the previous account's items. Network errors leave local copies intact. This release is append-only for item contents, with project reassignment; editing/deleting account assets is not implemented. Shared view shows the newest 500 items.

Verification: owner read and cross-account denial tested with a temporary database transaction rolled back afterward; RLS enabled; anonymous reads denied; private bucket verified; file limit 25 MB; body update denied and project update allowed. Eight local behavior tests cover canceled microphone permission, countdown timing, stop-on-hidden, sync opt-in, verified ownership, safe upload failure, and account-switch races. Actual browser tests passed document/photo import, local Capture-to-app idea sharing, project dropdowns at row end and assignment persistence after reload. A physical phone-to-PC round trip and real microphone recording require the user's device check.

Rollback: revert the capture/sync frontend release if local capture, imports or assignments regress. Keep private storage and local databases intact; do not drop user data. Disabling sync from the UI is reversible and does not delete account copies. Checkout stays disabled.



## December 8, 2026: capture-first product evolution

The existing Flash-Hook identity, hero, capture tools, accounts, pricing and storage keys are retained. The homepage adds an orange 3D Studio entry, three complementary AI options, and the founding-values marketing message. 3D Studio offers shared idea capture and concept planning only. Generation, STL/3MF workflows, rigging and animation remain under development.

My AI Cloud describes customer-owned hardware and compatible local engines, alongside free and paid cloud options. Hybrid routing, private-only mode, project/asset privacy controls and provider rights profiles are proposals, not enforced settings. Existing optional account sync remains separate from local processing. Independent user-reported engine API success is not evidence of an end-to-end bridge test.

Settings routing selectors remain browser-local preference previews and explicitly do not connect engines, send generation requests or enforce privacy. Consumer subscriptions may not include API access. Local AI does not guarantee copyright or zero total cost.

Release verification: JavaScript syntax checks, internal-link/ID checks, and desktop/mobile browser review of the homepage, 3D capture mode and settings. No paid or local AI generation is enabled by this content update. No private assets, credentials or private network addresses are included. Roll back the single website update commit if regressions appear.
## Workshop and AI setup refinement

Workshops now show different paths and browser-local direction/draft worksheets. Capture precedes planning, then composition, writing, validation or design. Music and Creator retain video finishing; Comedy focuses on rehearsal; Venture uses validation notes and pitch practice; 3D shows design and review briefs without camera/video tools. Video storyboarding is optional where relevant. Workshop drafts use `flashhook-workshop-drafts-v1`, save only on explicit request and do not sync. Download brief exports a plain-text creator-authored worksheet. These tools do not generate or validate a 3D model or prove a business assumption.

Settings adds the three AI pillars with radio choices, plus Hybrid. Project Privacy & AI Processing follows the reference layout with Private, Hybrid / ask before sharing, Free Cloud First and Unrestricted Provider Selection. All settings are explicitly draft-only and unenforced. Local project names can be selected for separate drafts. Preferences use `flashhook-ai-setup-drafts-v1` and do not connect to the AI bridge, change account sync or collect credentials.


## 3D Studio workshop plan: Buildings & Spaces

3D Studio now offers General 3D brief plus Buildings & Spaces, Props & Objects, Characters & Animation, and Prepare to Print. These are available browser-local planning worksheets; model import, generation, print checks, rigging, animation, and STL/3MF production remain under development on the public website. Capture remains the first step, followed by Plan, Design, Review and Organize.

Buildings & Spaces records source measurements and units, scale, overall dimensions, floor plan / walls / openings / roof, components and removable floors, and the source CAD revision. Keep dimension-sensitive CAD geometry as the source of truth. Plan7Architect Pro is an external tool candidate with vendor-documented STL/OBJ/3DS export. Compatibility testing is pending; no API, embedding rights, 3MF exchange, direct integration or successful Flash-Hook model import is asserted. An STL export is not a printability guarantee.

Proposed external-tool workflow: Capture a sketch or idea → Plan dimensions → Design in CAD → Export → Import into Flash-Hook when supported → Check and prepare in a modeling/slicing tool. Printing checks include scale, thin walls, disconnected parts, mesh integrity and assembly fit.

Existing general drafts retain the studio3d key within flashhook-workshop-drafts-v1. New profiles use studio3d-buildings, studio3d-props, studio3d-characters and studio3d-print, preserving separate fields and checklists. Save remains explicit; switching retains in-memory drafts, and downloaded briefs include the selected profile's limits. Direct entry: studio.html?studio=3d&workshop=buildings.
