# VEYRA work plan

Updated 2026-12-28. Product brief: `VEYRA_IDEA.md`. Visual design rules: `idea.md`, section 4.
Phase numbers match `VEYRA_IDEA.md`, section 14.

## Where things stand

| Phase | Status |
|---|---|
| 1. Backend foundation | Done |
| 2. Real inference validation | **Next.** Code and script ready; waiting for free memory |
| 3. Remote-access boundary | Rules built and tested; the connection itself waits for decision 1 |
| 4. Desktop app | Built and tested with the fake engine; not yet used with the real model |
| 5. Remote access and phone | Not started |
| 6. Phone polish | Not started |
| 7. Reliability | Partly done: crash recovery, idle unload, keep-awake |

Tests on 2026-12-28, all with the fake engine: 39 backend, 14 engine, and 17 steps in real Chrome.

Benchmarks ran 31 of 31 completed edits through the engine adapter, but none through the VEYRA
server. One further test, at 2160, was stopped by Claude Code when the Mac ran low on memory.

## Decisions needed from the owner

### 1. How the phone reaches the Mac (before any live connection)

The owner has said that images must not be sent to any other server. **Cloudflare Tunnel does not
meet that rule:** encryption ends at Cloudflare's edge, so photos, prompts and results pass through
it in readable form, even with nothing stored or cached.

| | Cloudflare Tunnel | Tailscale (WireGuard) |
|---|---|---|
| Can the provider read the photos? | Technically yes | No: encrypted between phone and Mac, including through relays |
| App needed on the phone | No | Yes |
| Needs a domain | Yes, for a stable address | No |
| Upload limit | 100 MB per request on the Free plan | No proxy limit |
| Works on unrelated networks | Yes | Yes |
| Router ports opened | None | None |

**Recommendation: Tailscale.** It is the simplest option that keeps the privacy rule, and needs no
custom networking. Cloudflare remains possible if the owner accepts the trade-off.
Temporary `trycloudflare.com` addresses are not suitable: they are not stable, and Cloudflare
offers no uptime guarantee for them.

Phases 2 and 4, and most of 3, do not depend on this choice.

### 2. Default profile

The brief calls Quality the default. The backend uses **Detail**, because the owner compared the
same edit at both sizes, preferred the face at 1536 and accepts the wait. Plan: keep Detail as the
default on the Mac, and show the expected time beside every profile.

## Phase 2: Real inference validation

Goal: prove the finished backend with the real model before building on it.

- [ ] Run one Fast edit through the VEYRA server: upload, queue, progress, saved version.
- [ ] Follow it with a second edit from that result, to check warm speed and version links.
- [ ] Cancel a real running edit and measure how long it takes to stop.
- [ ] Stop the server during a real edit; confirm recovery and that memory is released.
- [ ] Run one Detail edit and record time, memory and swap. It has only been run once.
- [ ] Confirm idle unload releases the models.
- [x] Save the model, ComfyUI version and workflow version with each job.
- [ ] Set the memory threshold from these results. 12 GiB is provisional.

Run with `host/scripts/validate_real.py`, which covers every check above except the threshold.

Needs: ComfyUI closed, charger connected, heavy apps closed, about 1 hour of generation.
The owner judges the images. They are never opened in Claude Code, because that uploads them.

**Done when:** every item passes with real output, and `BENCHMARK.md` is updated.

## Phase 3: Remote-access boundary

Goal: settle the rules for remote requests before any screen depends on local-only behaviour.
Remote access stays off by default.

- [x] Remote access setting, off by default, that takes effect at once. When off, requests that
      arrive through a proxy are refused.
- [ ] Transport adapter: start, stop, status and public address. It runs as its own process, so a
      failure cannot affect the server or a running edit.
- [x] Accept only the configured host name and origin.
- [x] Send `no-store` for images, so a revoked phone keeps no cached copies.
- [x] Pairing: count failed attempts only while a code is active, so strangers cannot block it.
- [x] Live connection: regular heartbeat, since proxies close idle WebSockets, and a full refresh
      on reconnect.
- [x] Uploads: check by hash after transfer; retry safely without creating duplicates.
- [ ] If Cloudflare is chosen: also verify its Access login on the Mac, and bypass its cache.
- [x] Tests for the finished items.
- [ ] Setup, shutdown and privacy guide, once the transport is chosen.

**Done when:** tests show that local use works with remote access off and with no internet, and an
unpaired or revoked device gets nothing in either mode. A live trial uses a test picture, never a
personal photo, and only after decision 1.

## Phase 4: Desktop app

Technology: React, TypeScript and Vite, built to static files served by the VEYRA server. No second
server, no online fonts or scripts. The same app adapts to the phone in Phase 5.

**4a. Core**
- [x] First-run pairing that opens the app already signed in on this Mac.
- [x] Sidebar: new conversation, search, date groups, thumbnails, rename, delete.
- [x] Conversation: instructions, results, real step progress with time left, clear errors, retry.
- [x] Composer: paste, drag and drop, profile choice, and the image being edited always visible.
- [x] Viewer: zoom, pan, full screen, before/after slider, download.
- [x] Version history: start an edit from any version.
- [x] Queue panel: reorder, cancel, waiting for memory, paused engine.
- [x] Settings: profiles, idle unload, storage used, paired devices. The remote-access switch is
      added with the connection in Phase 5.

**4b. Editing tools**
- [x] Mask editor: brush, eraser, size, invert, clear, zoom. Pixels outside the mask are copied back
      from the source, apart from a feathered edge.
- [x] Face protection built on the mask, as the reliable answer to face drift.
- [x] One reference image per edit.
- [ ] Measure the memory cost of a reference with the real model, then decide on allowing more.
- [ ] Judge masks, face protection and references on real edits. The model edits the whole picture
      and VEYRA then restores the rest, so a shifted result could show at the edge.

Design rules: neutral graphite surfaces, one restrained accent, compact type, one icon set, full
keyboard use, light motion. No gradients, emoji, sparkles, mascots or invented progress.

**Done when:** a real edit can be uploaded, run, compared, refined and downloaded using only the
app; closing the window does not stop it; masks line up at any zoom or photo rotation.

## Phase 5: Remote access and phone

- [ ] Connect the chosen transport and pair a phone by QR code.
- [ ] Phone layouts for conversations, composer, viewer and queue.
- [ ] Camera and photo library upload with progress and retry. Decide on HEIC support by testing.
- [ ] Clear states for Mac online, busy and unreachable, with the time it was last seen.
- [ ] Test from mobile data and from separate Wi-Fi: disconnects, large files, outages, revocation.

**Done when:** acceptance tests 1 to 21 in the brief pass on real, separate networks. If Tailscale
is chosen, reword tests 2, 5, 18 and 20, which name Cloudflare.

## Phase 6: Phone polish

- [ ] Installable app with its own icon.
- [ ] Completion notifications without image or prompt content. They pass through Apple's or
      Google's push service, so they are off until the owner turns them on. On iPhone they need the
      app on the Home Screen.
- [ ] Touch-friendly comparison and mask tools.

## Phase 7: Reliability and refinement

- [ ] Start at login, restart after a crash, one-click open.
- [ ] "Stay available while plugged in" setting. Test the closed-lid and screen-off cases: edits ran
      over twice as slowly when the Mac was only half awake.
- [ ] Backup and export, storage clean-up, full-disk behaviour.
- [ ] Security review before relying on remote access daily.
- [ ] Long-run test: 20 or more real edits through the app.
- [ ] Higher resolution. The owner wants about 2160. Two routes to test: edit at 1536 and enlarge
      locally, or give the model the photo at its original size with a larger output, as in the
      owner's own ComfyUI edits at 1512 x 2160. Any new model download needs approval.

## Risks

| Risk | Response |
|---|---|
| The first edit after loading leaves under 1 GB of memory free | Memory check before loading; one job at a time; warn about other apps |
| Detail used 10.9 GiB of swap in its one run | Repeat in Phase 2 before treating it as reliable |
| Faces change over many edits | Easy return to any version; face protection in 4b |
| The Mac sleeps while the owner is away | Stay-available setting; honest "unreachable" state on the phone |
| Remote access exposes private photos | Off by default, pairing, revocation, security review |

## Working rules

1. Keep the working backend. Change it in small steps, with tests.
2. Never overwrite an image. Never rerun an interrupted edit without being asked.
3. Never send the owner's photos or results to any service, including AI tools.
4. No model download or conversion without approval.
5. Report only what has been tested. A fake engine passing is not proof of real inference.
6. Finish and show each phase before starting the next.

## Next step

Phase 2: run `validate_real.py` when ComfyUI is closed and memory is free (about 40 minutes).
