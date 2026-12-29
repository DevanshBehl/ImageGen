# Phase 1 decision report

Date: 2026-12-28. Machine: M4 Pro, 24 GB. ComfyUI 0.50.0, PyTorch 2.16.0, Python 3.12.16.
Raw data: `runs/*/results.json` (private, ignored by Git).

## Verdict

The existing INT8 ConvRot models are viable. 30 of 30 real edits completed through the engine
adapter, with no crash and no unsupported MPS operator logged (CPU fallback off).
The cost is time, about 4 to 8 minutes per edit, and very tight memory during the first edit.
Clothing and face quality still need the owner's approval.

## Recommended configuration

| Setting | Value | Reason |
|---|---|---|
| Residency | Persistent (default ComfyUI flags) | Lower peaks after the first edit |
| Text encoder | CPU | GPU was slower and used 27.4 GiB with 10.7 GiB swap |
| Resolution | 1024 (about 1 megapixel) | 768 is a valid lighter option |
| Fast profile | 12 steps | About 4 min 10 s |
| Quality profile | 25 steps | About 7 min 50 s |
| Concurrency | 1 job | Even one job can reach critical memory pressure |
| Idle | Unload after a configurable period | Persistent mode holds about 10 GiB between jobs |

## Configurations compared

Times are medians after the first job. Peaks cover all jobs in the run.

| Configuration | Jobs | Time | Peak process | Peak system swap | Worst pressure |
|---|---|---|---|---|---|
| Persistent, 25 steps | 3/3 | 455 s | 20.5 GiB | 3.7 GiB | critical, first job only |
| Adaptive, 25 steps | 3/3 | 452 s | 22.5 GiB | 4.7 GiB | critical, every job |
| Low memory, 25 steps | 3/3 | 465 s | 20.8 GiB | 3.8 GiB | critical, 2 of 3 |
| Persistent, 12 steps | 2/2 | 250 s | 20.3 GiB | 2.6 GiB | critical, first job only |
| Persistent, 768 | 2/2 | 252 s | 16.5 GiB | 1.7 GiB | elevated |
| Text encoder on GPU | 2/2 | 482 s | 27.4 GiB | 10.7 GiB | critical, every job |

Two-job rows have a single warm measurement, so treat them as estimates.

## Stability: 10 chained edits, persistent, 25 steps

| Measure | Result |
|---|---|
| Completed | 10/10 |
| Time per edit | 464 to 480 s, no slowdown trend |
| Resident memory after a job | 10.4 GiB after job 2, 9.8 GiB after job 10: no growth |
| Peak process | 21.5 GiB on job 1, 14.7 to 16.8 GiB after |
| Lowest available memory | 0.93 GiB on job 1, 1.6 to 2.6 GiB after |
| Peak system swap | 5.8 GiB on job 1, 2.5 to 4.5 GiB after |
| Heat | No thermal warning recorded by macOS |

Sampling takes about 91% of the time (about 17 s per step). Backend startup takes about 3.4 s;
weight loading is part of the first job, which was at most about 7 s slower than later jobs.

## Excluded timings

The four quality edits (`06-quality`) took 773 to 1140 s. For most of that run the Mac was in
DarkWake (screen off), at about 41 s per step. Speed returned to about 17 s per step when it
fully woke. The images are valid; the timings are not used above.

## Requirements for the app

1. Keep the Mac fully awake, not only out of sleep, while a job runs.
2. Never load or run two jobs at once.
3. Check memory before a cold start. Tests began with 12.6 GiB or more available; behaviour below
   that is unknown, so warn there.
4. Do not treat elevated pressure during a job as a failure: it is normal here. Critical pressure
   on the first job is also expected and recovered every time.
5. Show steps and time remaining from measured speed.
6. Edits should be able to start from any version, because chained edits accumulate changes.

## Not yet proven

- Clothing and face quality on real photos (owner's review pending).
- Running with the lid closed, or with the screen off and system sleep disabled.
- 12 steps combined with 768 resolution (estimate: a little over 2 minutes).
- Masks, multiple reference images, and other aspect ratios.
- Real cancellation and crash recovery: tested only against the fake backend.
- Turbo model: listed at 8 steps, estimated about 3 minutes at 1024. Needs a separate download,
  probably about 7 GB. Not downloaded.
