# Private 3D previews · v0.2.2 candidate

## One-time attachment, then phone/laptop viewing

1. On DAMIEN, open the existing completed Shapecast job. Inspect the actual model
   and export a static, self-contained, **uncompressed GLB 2.0** with embedded
   PNG/JPEG base-color textures. Keep the exported file private locally.
2. Unlock the upgraded My AI Cloud coordinator and select that exact project.
   The 3D model preview card is available once its asset task is completed,
   even if the writing task needs attention. Choose the exported file and
   explicitly click **Attach exported model**. Verify it is the correct job
   before attaching; attachment is immutable in this candidate.
3. On a laptop or phone, visit the same coordinator via an already configured
   private HTTPS Tailscale Serve address and unlock the session. Select the
   same project, refresh model status if necessary, then click **View saved
   model**. Drag to orbit, pinch or wheel to zoom, or use the on-screen
   controls. Keyboard arrow keys, +, - and 0 are also supported.
4. **Download GLB** saves the attached original bytes locally. Project text
   download remains separate. No model is pushed to the public FlashHook site.

This change does not configure Tailscale, enable Funnel, change firewall or
SSH, call provider export endpoints, or automate job selection. The operator
associates the file to the right job; the coordinator cannot verify that the
export really originated from Shapecast. No provider token or path is sent.

## Storage and security

- Models use an additive SQLite table in the existing coordinator database.
  Preserve it and its WAL/SHM when backing up while writers are stopped.
  Existing workflow and worker records are unchanged; worker/2 is unchanged.
- A real, completed asset job with a recorded job identity is required.
  The model is bound to the workflow and its job ID. Existing attachments
  cannot be overwritten by a later request. There is no delete UI yet.
- The same private origin, session and CSRF checks apply to every info,
  binary upload and binary read. No public file routes, arbitrary paths, URLs,
  provider proxy, CORS, telemetry, external scripts or CDN dependencies.
  All authenticated sessions on this single-owner coordinator share projects.
- One model per project, up to 32 MiB, two concurrent transfer requests.
  At the existing 100-project limit, models can occupy up to about 3.2 GiB
  plus database overhead. Check available disk space and backup capacity.
- Container checks reject malformed chunks, external URIs and required
  extensions. Browser checks reject unsupported geometry/accessor bounds,
  compression, skins and morph targets. A model can be attached but fail to
  render; download it for inspection in an appropriate 3D application.
- Viewer supports static triangle meshes, node transforms, base color and
  embedded PNG/JPEG base color textures, approximate lighting, orbit and zoom.
  It is not a full PBR renderer: advanced materials, animation, skinning,
  mesh compression and exact transparent sorting are not supported.
  Limits: 1M vertices, 3M indices, 128 primitives, 4096px texture dimensions,
  16M total texture pixels. Re-export or simplify if required.
  Requires WebGL 2 and browser image decoding; no compatibility is promised
  until verified on the actual laptop and Android phone.

## Validation (development environment)

- 53 Python tests passed, including 3 new preview tests (container rejection,
  immutable persistence/job binding, unauthorized/cross-origin access and
  second-session byte retrieval; synthetic fixture only).
- 3 Node GLB parser tests passed; JavaScript syntax checks passed.
- Chromium launcher is present but its executable is absent. Actual WebGL
  rendering, touch interaction and real Shapecast GLB compatibility remain
  unverified. No DAMIEN files, services, models or real jobs were modified.

Deploy only after the current lighthouse generation is complete and reconciled,
using the existing backup/state preservation procedure. No merge to main or
repeat generation is needed.
