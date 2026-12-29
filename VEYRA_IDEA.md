# VEYRA --- Product Idea & Remote Companion Architecture

**Document type:** Product vision and implementation brief\
**Project:** VEYRA\
**Primary host:** Apple Silicon MacBook Pro M4 Pro (24 GB unified
memory)\
**Primary inference model:** Qwen Image 2.1\
**Core principle:** Local-first image generation on the Mac, remotely
controllable from a phone or browser over the internet.

------------------------------------------------------------------------

## 1. Current implementation status (2026-12-28)

The backend foundation is implemented and passing its current test suite. The current state must be preserved; do not rebuild working components unnecessarily.

- Backend is working with a fake/mock inference engine.
- 32 backend tests and 13 engine tests pass.
- Real Qwen Image 2.1 integration has not yet been exercised through the application; the first real application edit is still pending.
- A forced server termination during an edit was tested. On restart, the running edit was marked interrupted, the queued edit completed, and no inference memory remained allocated.
- Conversations, immutable image versions, durable sequential queue, reorder/cancel/retry/variation handling, duplicate-request protection, memory-pressure waiting, 10-minute idle model unload, and keep-awake-during-edit behaviour are implemented.
- Browser/device pairing currently uses a one-time code. Current reachability is local-Mac-only; secure remote access and the desktop UI are not yet implemented.
- Current generation profiles are estimates based on the existing benchmark: Fast ~1024 / 12 steps / ~4 min; Quality ~1024 / 25 steps / ~8 min; Detail ~1536 / 25 steps / ~22 min. Detail has only been run once and is memory-intensive. True 2160 output is not supported by current memory tests. These are not guarantees.

**Immediate next work:** preserve the backend, document and implement the remote-access boundary before the desktop UI becomes dependent on a local-only API assumption. Then build the desktop UI. Do not claim the real inference integration is validated until a real edit succeeds end-to-end.

## 2. Product vision

VEYRA is a private, conversational AI image-editing studio. It runs
image generation locally on the user's Mac using the existing Qwen Image
2.1 setup. The Mac performs all inference and stores the source images,
generated images, conversations, prompts, and versions.

The user should be able to control that Mac from a phone even when the
phone and Mac are on completely different networks. For example:

-   The Mac is at home, connected to home Wi-Fi.
-   The user is away from home, using mobile data or university Wi-Fi.
-   The user opens VEYRA on their phone, uploads an image, writes an
    editing prompt, and submits a job.
-   The Mac receives the job over a secure remote connection and
    generates the image locally.
-   The user can monitor the queue, see progress, review the result, and
    continue the conversation from the phone.

**The phone is a remote controller and client, not an inference
device.** Image generation must never silently move to a cloud service
or to the phone.

VEYRA should feel like a polished conversational product, not like
ComfyUI or a traditional technical dashboard.

## 3. Non-negotiable product requirements

1.  **One initial model:** Focus on the currently working Qwen Image 2.1
    inference setup. Do not expand into a general multi-model platform
    during the initial build.
2.  **Local inference:** All model execution happens on the Mac using
    the validated local runtime and model files.
3.  **Local-first storage:** Original images, generated images, prompts,
    conversations, masks, and job metadata are stored on the Mac.
4.  **Remote operation:** A paired phone can submit jobs and manage the
    queue from a different network, including mobile data.
5.  **No same-network requirement:** The Mac and phone must not need to
    be on the same Wi-Fi, router, or LAN.
6.  **Persistent job processing:** Closing the desktop UI must not
    terminate the backend or inference worker.
7.  **Durable queue:** Pending and completed jobs must survive
    application restarts and recover safely after a crash or reboot.
8.  **Conversation continuity:** A conversation started on the Mac must
    be available on the phone, and vice versa.
9.  **Version preservation:** Never overwrite the original or previous
    generated versions when creating a new edit.
10. **Secure by default:** Do not expose an unauthenticated inference
    API or open arbitrary router ports.

## 4. Product surfaces

### 3.1 Mac desktop/web application

The Mac is the host and primary generation machine. The desktop UI
provides:

-   Chat-style conversations and a prompt composer.
-   Image upload, drag-and-drop, and reference-image attachment.
-   Generated image previews and full-resolution viewing.
-   Before/after comparison.
-   Version history and the ability to select an earlier image as the
    next edit's source.
-   Queue visibility and job controls.
-   Masking/inpainting tools, including brush, eraser, invert, and
    clear.
-   Settings for generation profiles, storage, remote access, and worker
    behaviour.

The desktop UI may be closed while the host service continues
processing.

### 3.2 Mobile companion

The mobile experience should be responsive and installable as a PWA
initially. A native wrapper can be considered later if push-notification
or operating-system integration requires it.

The phone must be able to:

-   Pair securely with the user's Mac.
-   View and continue existing conversations.
-   Upload a photograph from the camera roll or camera.
-   Attach one or more reference images.
-   Write a prompt and submit an image-editing job.
-   Choose an available generation profile.
-   See queued, running, completed, cancelled, and failed jobs.
-   See progress updates and useful status information.
-   Reorder or cancel pending jobs where supported.
-   View, compare, save, and download completed images.
-   Select a generated version as the source for a follow-up edit.
-   Receive a completion notification when supported by the
    browser/platform.
-   Reconnect and synchronize state after being offline.

**Mobile is not an image-generation runtime.** It sends requests to the
Mac and displays results produced by the Mac.

### 3.3 Browser access

The initial mobile companion can be a responsive web application. The
same secure remote API should support desktop and mobile clients. Do not
create a separate mobile-only job system.

## 5. Remote connectivity: personal use, different networks required

The Mac and phone will routinely be on unrelated networks. This is a core requirement, not a future enhancement. VEYRA is a personal system for the owner's devices, not a public networking product. Do not build a global mesh network, multi-tenant SaaS control plane, or general-purpose VPN product.

### Initial approach: Cloudflare Tunnel, with explicit privacy trade-offs

Use **Cloudflare Tunnel (`cloudflared`) as the first remote-access implementation to evaluate**, because it can provide an outbound tunnel from the Mac without a public IP, router port forwarding, or a rented VPS. Cloudflare offers a Free plan, but do not treat every feature, usage pattern, bandwidth level, or domain setup as guaranteed free forever; verify current account requirements and terms before deployment.

- Run `cloudflared` as a separate host service on the Mac.
- It establishes an outbound connection from the Mac to Cloudflare; the Mac does not need an inbound public port.
- Route only the VEYRA application/API hostname through the tunnel. Never expose arbitrary local services, model files, database files, or filesystem paths.
- Protect the hostname with Cloudflare Access where appropriate **and** retain VEYRA's own device pairing and per-request authorization. Cloudflare Access is an additional perimeter, not a replacement for application authentication.
- Use HTTPS/WSS from the phone and authenticated WebSockets for live events.
- Keep the Mac as the sole authoritative host for conversations, job queue, image storage, and inference.
- Provide a remote-access on/off switch and a clear indicator when the tunnel is active.

**Privacy caveat:** Cloudflare Tunnel is an application proxy/tunnel, not a direct end-to-end private device mesh like WireGuard. Requests and image bytes transit Cloudflare's edge infrastructure. TLS protects transport, but do not describe this as “Cloudflare cannot see any data” or as end-to-end encrypted between phone and Mac. Do not enable caching for private image/API routes. Review Cloudflare's current terms, upload/request limits, and privacy settings. Test large image upload/download behaviour before relying on it. If the privacy model is unacceptable, do not enable this transport; use a direct WireGuard-based design or another trusted private-network option instead.

### Future option: VEYRA Link with WireGuard and optional relay

Keep networking behind a transport adapter so Cloudflare Tunnel can be replaced without changing the application APIs. A later personal-use VEYRA Link may use WireGuard for device-to-device encryption, attempt direct connectivity, and use a small self-managed relay/VPS only when direct connections fail. This is optional future work, not a prerequisite for the desktop UI. Do not invent a custom cryptographic protocol. Do not build a global relay network.

### No-cloud mode

Local-only operation must continue to work if Cloudflare, the internet, or remote access is unavailable. The tunnel is only a path to the Mac; it must not become a dependency for local desktop use. No cloud inference, cloud database, or cloud image storage is permitted.

### Do not implement these unsafe shortcuts

- Do not expose FastAPI directly to the public internet or open router ports by default.
- Do not rely on an obscure public URL with no authentication.
- Do not treat a Cloudflare Access login or a successful tunnel connection as sufficient authorization for every image/job/API request.
- Do not cache private image responses at the edge.
- Do not log prompts, image contents, tokens, or sensitive request bodies at the tunnel/proxy layer.
- Do not disable the macOS firewall or certificate validation.
- Do not assume remote access works when the Mac is asleep, shut down, or disconnected from the internet.

## 6. High-level architecture

``` text
                   PHONE — anywhere on the internet
                Mobile browser / installable PWA
              Uploads · Prompts · Queue · Results
                              |
                              | HTTPS / WebSocket
                              | via Cloudflare edge and tunnel
                              |
             Cloudflare Tunnel (initial option)
              outbound connection from Mac
                              |
                    MAC — VEYRA HOST
        +-------------------------------------------+
        |          VEYRA Desktop / Web UI            |
        |  Conversations · Image viewer · Mask UI   |
        +---------------------+---------------------+
                              |
                       Local host API
                         FastAPI
                              |
        +---------------------+---------------------+
        |                     |                     |
  Conversation &         Durable job          File/image
  version service        queue manager         storage
        |                     |                     |
        +---------------------+---------------------+
                              |
                   Persistent inference worker
                              |
                    Qwen Image 2.1 engine
                              |
                       Apple Silicon MPS
                              |
                    Local model files on disk
```

### Architectural boundaries

-   **Frontend:** Presentation and user interaction only. It must not
    own the job queue or become the source of truth.
-   **Host API:** Authenticates clients, validates requests, exposes
    conversation/image/job operations, and emits real-time events.
-   **Database:** Stores durable metadata and job state.
-   **File store:** Stores original and generated image assets on the
    Mac.
-   **Queue manager:** Controls job lifecycle, ordering, cancellation,
    retries, and recovery.
-   **Inference worker:** Owns the model lifecycle and executes one
    generation at a time initially.
-   **Remote transport:** Initially Cloudflare Tunnel as an optional application-access path; isolate it behind a transport adapter. A later WireGuard-based VEYRA Link is possible. It must be replaceable independently of inference.

## 7. Job lifecycle and queue behaviour

The queue is a core product feature because image generation takes
several minutes.

Suggested job states:

``` text
UPLOADED
   |
VALIDATING
   |
QUEUED
   |
RUNNING
   |----------------------|
   |          |           |
COMPLETED   FAILED     CANCELLED
```

Requirements:

-   Persist each job before acknowledging successful submission to the
    client.
-   Assign stable job IDs.
-   Initially execute one inference job at a time to protect the Mac's
    memory.
-   Preserve FIFO order by default.
-   Allow users to cancel queued jobs.
-   Support cancellation of a running job only if the inference runtime
    can safely interrupt it; otherwise show that cancellation is pending
    or unavailable.
-   Report meaningful stages such as upload, validation, queued, model
    preparation, generation, saving, and completed.
-   Do not fabricate percentage progress if the inference engine does
    not expose reliable progress.
-   Persist timestamps, prompt, source image ID, reference image IDs,
    profile, settings, status, and error details.
-   Recover queued jobs after restart. Mark interrupted running jobs as
    interrupted/failed or safely requeue them according to an explicit
    recovery policy. Never silently duplicate a generation.
-   The phone may disconnect without affecting a submitted job.
-   Queue state on all clients must come from the Mac's authoritative
    database.

## 8. Conversations, images, and version history

A conversation is shared across desktop and mobile clients.

Each editing operation should preserve:

-   Conversation ID.
-   User prompt and any follow-up instructions.
-   Source image ID.
-   Reference image IDs.
-   Output image ID(s).
-   Parent/previous version relationship.
-   Model/runtime version and generation settings.
-   Job ID and timestamps.
-   Mask or edit-region metadata, if used.

Never overwrite an image. Store each generated result as a new immutable
version. Users should be able to select any previous version as the
source for a new edit.

A follow-up prompt should explicitly identify which image version it is
editing. Do not assume the newest image is always the intended source if
the user has selected another version.

## 9. Remote upload and image delivery

Large image uploads and downloads need deliberate handling.

-   Support upload progress and clear error states.
-   Validate file type, dimensions, and file size on the Mac.
-   Use generated opaque IDs rather than trusting user-supplied
    filenames as storage paths.
-   Store originals and outputs on the Mac.
-   Provide thumbnails/previews for mobile lists and full-resolution
    retrieval when requested.
-   Resume or retry interrupted uploads where practical.
-   Avoid loading full-resolution images into memory unnecessarily.
-   Do not transmit images to third-party image-generation services.
-   Ensure image endpoints require authentication and authorization.

## 10. Real-time synchronization and notifications

Use WebSockets or another appropriate authenticated event channel for
live status updates. Provide a polling/reconnect fallback.

Events should cover:

-   Job accepted.
-   Job queued.
-   Job started.
-   Progress/stage changed.
-   Job completed.
-   Job failed.
-   Job cancelled.
-   New image version created.
-   Conversation updated.
-   Host online/offline status changed.

When the phone reconnects, it must fetch the authoritative current state
rather than relying only on events it may have missed.

Notifications: - Start with in-app status and browser notifications
where available. - Add native push support only when the chosen mobile
packaging approach supports it reliably. - A notification should not
contain private image content by default.

## 11. Host availability, sleep, and restart behaviour

Remote generation requires the Mac to be powered on, awake, running the
VEYRA host service, and connected to the internet.

Expected behaviour:

  -----------------------------------------------------------------------
  Mac state                           Remote behaviour
  ----------------------------------- -----------------------------------
  Awake, internet connected           Full remote operation

  Desktop UI closed, host service     Jobs continue
  running                             

  Phone offline                       Mac continues; phone syncs on
                                      reconnect

  Mac asleep                          Host is unavailable; no generation

  Mac shut down                       Host is unavailable

  Mac restarted                       Host service starts and recovers
                                      durable state

  Internet disconnected               Remote access unavailable; local UI
                                      may still work
  -----------------------------------------------------------------------

Implement a configurable host policy: - Start the backend/worker on
login or system startup where practical. - Keep the Mac awake during
active jobs. - Do not prevent sleep indefinitely when idle unless the
user explicitly enables that setting. - Show a clear host status:
online, busy, idle, sleeping/unreachable, or error. - On wake/restart,
restore the service and reconcile interrupted jobs.

Do not promise that jobs will continue while the Mac is asleep or
powered off.

## 12. Security and privacy

Security is a product requirement, not a later enhancement.

-   Treat the tunnel as an untrusted transport boundary; enforce VEYRA authentication and authorization independently.
-   Use Cloudflare Access as an optional additional access gate, not as the only authentication mechanism.
-   Keep local-only mode available if remote tunnel access is disabled.
-   Require authenticated device pairing.
-   Provide a way to revoke a paired device.
-   Use HTTPS/WSS where applicable; do not disable certificate
    validation.
-   Authenticate every API and WebSocket request.
-   Authorize access to conversations, jobs, and image assets.
-   Use secure random tokens and store secrets outside source control.
-   Apply upload limits, request validation, and rate limits.
-   Avoid logging prompts, image contents, authentication tokens, or
    private file paths unnecessarily.
-   Bind services only to the interfaces required for the selected
    connectivity mode.
-   Keep the macOS firewall enabled.
-   Do not expose model files or arbitrary filesystem paths through the
    API.
-   Provide a clear remote-access on/off control and visible connection
    status.

## 13. Inference configuration

Preserve the currently validated local Qwen Image 2.1 setup. Do not
casually replace model files, change precision, or migrate runtimes
while building the application.

Initial profiles:

  ------------------------------------------------------------------------
  Profile                                      Steps Purpose
  --------------------- ---------------------------- ---------------------
  Fast                                            12 Faster iteration;
                                                     user has visually
                                                     checked test results
                                                     and considers them
                                                     acceptable

  Quality                                         25 Higher-quality
                                                     default for important
                                                     edits
  ------------------------------------------------------------------------

Initial operating decisions based on the current tests:

-   Use the existing validated MPS-compatible inference path.
-   Keep the text encoder on CPU, as the test showed moving it to GPU
    increased memory use and runtime.
-   Keep a persistent worker/model residency strategy as the default
    because repeated edits were faster after initial loading.
-   Monitor memory pressure and provide a configurable idle-unload
    policy.
-   Do not run concurrent generations initially.
-   Record runtime, memory, swap, resolution, steps, and failures for
    each benchmark.
-   Keep the existing test set as a regression suite.

The current benchmark indicates that generation takes minutes, not
seconds. The product should make waiting comfortable with a durable
queue and reliable progress reporting rather than promising instant
results.

## 14. Suggested implementation phases

### Phase 1 --- Backend foundation (implemented; preserve)

The current backend foundation is already built and its 32 backend tests and 13 engine tests pass. It uses a fake engine at present. Do not rewrite functioning backend services. Review the existing implementation and tests before making changes.

### Phase 2 --- Real inference validation (still required)

- Integrate the existing Qwen Image 2.1 runtime through the inference adapter.
- Preserve the existing model files, precision, MPS path, CPU text encoder, and memory strategy.
- Run the first real end-to-end edit through the application and validate output persistence, queue state, memory recovery, and error handling.
- Do not claim production inference readiness until this succeeds.

### Phase 3 --- Remote-access foundation before UI coupling

- Add a transport abstraction and configuration for local-only versus remote-enabled mode.
- Evaluate Cloudflare Tunnel (`cloudflared`) as the initial no-VPS remote-access option.
- Keep tunnel lifecycle separate from FastAPI and inference worker lifecycle.
- Define authenticated API/WebSocket origin handling, trusted proxy headers, device pairing, revocation, upload limits, and no-cache image responses.
- Document setup, shutdown, troubleshooting, and privacy implications.
- Test from genuinely separate networks and test large uploads/downloads.
- Keep local desktop access functional when the tunnel is off or unavailable.

### Phase 4 --- Desktop experience

-   Chat-style conversation UI.
-   Uploads, prompt composer, reference images.
-   Image viewer, version history, and before/after comparison.
-   Queue panel and job details.
-   Mask editor foundation.
-   Host and inference status.

### Phase 5 --- Remote access and mobile companion

- Complete Cloudflare Tunnel configuration and secure remote API access.
- Secure device pairing and revocation across remote sessions.
- Authenticated WebSocket updates and reconnect/snapshot synchronization.
- Mobile upload and image delivery.
- Test Mac on home Wi-Fi and phone on mobile data or a separate Wi-Fi network.
- Test reconnects, interrupted uploads, large files, and tunnel outages.
- Keep remote access optional and local-only operation fully supported.

### Phase 6 --- Mobile companion polish

-   Responsive PWA.
-   Camera roll/camera upload.
-   Prompt and reference submission.
-   Queue controls and live status.
-   Conversation and version synchronization.
-   Browser notifications where supported.
-   Add native wrapper only if justified.

### Phase 7 --- Reliability and refinement

-   Host startup and recovery.
-   Sleep/wake behaviour.
-   Upload and download resilience.
-   Security review.
-   Performance and memory monitoring.
-   Backup/export and storage management.
-   Evaluate a personal WireGuard-based direct connection and optional self-managed relay only if Cloudflare Tunnel's privacy, limits, or performance prove unsuitable. Do not build a global networking service.

## 15. Acceptance tests

Do not consider remote functionality complete until these tests pass:

1.  Local desktop operation works with remote access disabled and with no internet connection.
2.  With remote access enabled, the Mac establishes an outbound Cloudflare Tunnel without opening inbound router ports.
3.  Phone and Mac are on different networks; an authorized phone can securely reach the VEYRA application through the configured tunnel.
4.  Unpaired devices and unauthorized requests cannot access any API, WebSocket, conversation, job, or image.
5.  Private image/API responses are not cached at the proxy/edge.
6.  Large image upload and download are tested against actual file sizes; failures are recoverable and clearly reported.
7.  Phone uploads an image and submits a prompt; the Mac receives and persists the job.
8.  Phone can disconnect immediately after submission; the Mac still completes the job.
9.  Phone reconnects and sees authoritative job status and generated output.
10. A conversation created on desktop appears on mobile.
11. A conversation created/continued on mobile appears on desktop.
12. A mobile-submitted job appears in the desktop queue, and vice versa.
13. Multiple jobs are processed sequentially without concurrent memory spikes.
14. Closing the desktop UI does not stop the host service or active generation.
15. Restarting the backend recovers queued jobs and handles interrupted jobs safely.
16. Revoking a paired device immediately prevents further access, including existing WebSocket sessions.
17. No inference request sends images or prompts to a cloud image-generation provider.
18. Cloudflare Tunnel outage does not break local desktop operation.
19. The application does not claim the Mac is remotely available while it is asleep or powered off.
20. No image, prompt, database, or model file is intentionally persisted in cloud storage by VEYRA. Document that request traffic transits Cloudflare when this tunnel mode is enabled.
21. If the Mac sleeps or loses internet, the phone clearly reports that the host is unavailable rather than pretending a job is running.

## 16. Explicit non-goals for the first release

-   Running Qwen inference on the phone.
-   Cloud image generation.
-   Cloud image storage.
-   Public multi-user SaaS.
-   Supporting many different models.
-   Replacing every advanced ComfyUI node.
-   Simultaneous generation jobs.
-   Guaranteeing generation while the Mac is asleep or powered off.
-   Requiring public port forwarding.

## 17. Instructions for the coding agent

Treat this document as the product and architecture brief.

Before implementation:

1.  Inspect the existing repository, inference code, model paths, and
    benchmark outputs.
2.  Preserve working code and model files. Do not redownload or convert
    models without explaining why and obtaining approval.
3.  Confirm the current inference adapter can reproduce the validated
    results.
4.  Propose the database schema, API contracts, queue state machine, and
    remote connectivity design.
5.  Identify security and macOS lifecycle risks before exposing remote
    access.
6.  Implement in small, testable phases with automated tests.
7.  Do not build a fake mobile mockup that cannot submit real jobs to
    the Mac.
8.  Do not claim remote access works until it has been tested with the
    Mac and phone on different networks.
9.  Do not expose the API publicly as a shortcut.
10. Keep the inference engine independent from the UI and transport
    layer.

**Product success criterion:** A user can leave their Mac running at
home, go anywhere with an internet connection, open VEYRA on their
phone, upload an image, submit an editing prompt, monitor the Mac's
queue, and receive the completed locally generated image---without the
phone and Mac ever needing to share the same network.
