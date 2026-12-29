"""Benchmark residency modes with chained edits and write a decision report.

  uv run python -m studio_inference.bench --comfy DIR --python PY --workflow WF.json \
      --image photo.jpg --out runs/NAME

Each mode gets a fresh process. CPU fallback is off by default so that an operator
missing on MPS fails visibly; add --cpu-fallback to measure the fallback path.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

from . import memory
from .comfy import ComfyConfig, ComfyEngine
from .engine import EngineError, GenerationRequest, ResidencyMode

PROMPTS = (
    "Replace the background with a modern hotel lobby. Keep the person exactly unchanged.",
    "Make the lighting warmer and softer. Keep everything else unchanged.",
    "Replace the background with a plain light grey studio wall. Keep the person exactly unchanged.",
    "Reduce the brightness slightly. Keep everything else unchanged.",
)


def run_mode(config: ComfyConfig, image: Path, count: int, settings: dict,
             prompts: list[str] | None = None) -> dict:
    prompts = prompts or list(PROMPTS)
    result: dict = {"mode": config.mode, "cpu_fallback": config.cpu_fallback, "jobs": []}
    engine = ComfyEngine(config)
    try:
        t0 = time.monotonic()
        engine.load()
        result["startup_seconds"] = round(time.monotonic() - t0, 2)
        source = image
        for i in range(count):
            print(f"[{config.mode}] job {i + 1}/{count}", file=sys.stderr, flush=True)
            # A new seed each time, or ComfyUI would answer from its cache.
            request = GenerationRequest(prompts[i % len(prompts)], source, 1000 + i, settings)
            job: dict = {"index": i + 1, "prompt": request.prompt}
            with memory.PeakSampler(engine.pid) as sampler:
                try:
                    out = engine.generate(request)
                    job |= {"ok": True, "seconds": out.seconds, "stages": out.stage_seconds,
                            "output": str(out.image)}
                    source = out.image
                except EngineError as exc:
                    job |= {"ok": False, "error": str(exc)}
            job |= sampler.summary()
            result["jobs"].append(job)
            if not job["ok"]:
                break
    except EngineError as exc:
        result["error"] = str(exc)
    finally:
        result["unsupported_operators"] = engine.unsupported_operators()
        engine.unload()
    return result


def summarize(run: dict, requested: int) -> dict:
    ok = [j for j in run["jobs"] if j["ok"]]
    warm = [j["seconds"] for j in ok[1:]]
    return {
        "completed": f"{len(ok)}/{requested}",
        "stable": len(ok) == requested,
        "first_seconds": ok[0]["seconds"] if ok else None,
        "warm_median_seconds": statistics.median(warm) if warm else None,
        "peak_process_gib": max((j["peak_process_gib"] for j in run["jobs"]), default=None),
        # Skips the first job, which includes loading the weights.
        "growth_gib": round(ok[-1]["end_process_gib"] - ok[1]["end_process_gib"], 2)
        if len(ok) > 2 else None,
        "peak_swap_gib": max((j["peak_swap_gib"] for j in run["jobs"]), default=None),
    }


def render(data: dict) -> str:
    def cell(v: object) -> str:
        return "n/a" if v is None else str(v)

    base = data["baseline"]
    lines = [
        "# Inference benchmark", "",
        f"Baseline before start: {base['available_gib']} GiB available, "
        f"{base['swap_used_gib']} GiB swap in use, {base['pressure']} pressure.", "",
        f"Settings: {json.dumps(data.get('settings', {}))}. "
        f"Extra ComfyUI flags: {' '.join(data.get('comfy_args', [])) or 'none'}.", "",
        "| Mode | CPU fallback | Completed | First job (s) | Warm median (s) | Peak process (GiB)"
        " | Growth (GiB) | Peak system swap (GiB) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for run in data["runs"]:
        s = run["summary"]
        lines.append("| " + " | ".join(cell(v) for v in (
            run["mode"], "on" if run["cpu_fallback"] else "off", s["completed"],
            s["first_seconds"], s["warm_median_seconds"], s["peak_process_gib"],
            s["growth_gib"], s["peak_swap_gib"])) + " |")
    lines += ["", "The first job includes loading model weights.", ""]
    for run in data["runs"]:
        errors = [e for e in [run.get("error"), *(j.get("error") for j in run["jobs"])] if e]
        lines += [f"## {run['mode']}", "",
                  "Unsupported MPS operators seen: "
                  + (", ".join(run["unsupported_operators"]) or "none logged"), ""]
        for e in errors:
            lines += ["```", e, "```", ""]
    stable = [r for r in data["runs"]
              if r["summary"]["stable"] and r["summary"]["warm_median_seconds"] is not None]
    if stable:
        best = min(stable, key=lambda r: r["summary"]["warm_median_seconds"])
        lines.append(f"Fastest mode that completed every job: **{best['mode']}**. "
                     "Check memory growth, swap and image quality before adopting it.")
    elif any(r["summary"]["stable"] for r in data["runs"]):
        lines.append("Every job completed in at least one mode, but there is no warm timing. "
                     "Run at least two jobs per mode before deciding.")
    else:
        lines.append("No mode completed every job. "
                     "Do not proceed on this configuration.")
    return "\n".join(lines) + "\n"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--comfy", type=Path, required=True)
    p.add_argument("--python", type=Path, required=True, help="the interpreter ComfyUI uses")
    p.add_argument("--workflow", type=Path, required=True)
    p.add_argument("--image", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--count", type=int, default=10)
    p.add_argument("--modes", nargs="+", type=ResidencyMode, default=list(ResidencyMode))
    p.add_argument("--settings", type=json.loads, default={}, help='JSON, e.g. {"steps": 25}')
    p.add_argument("--cpu-fallback", action="store_true")
    p.add_argument("--prompt", action="append", help="repeatable; replaces the built-in prompts")
    p.add_argument("--comfy-arg", action="append", default=[],
                   help="extra ComfyUI flag, e.g. --comfy-arg=--gpu-only (text encoder on GPU)")
    p.add_argument("--max-swap-gib", type=float, default=4)
    p.add_argument("--force", action="store_true", help="run even if the machine is not idle")
    a = p.parse_args()

    base = memory.snapshot()
    if not a.force and (base.pressure != "normal" or base.swap_used_gib > a.max_swap_gib):
        sys.exit(f"Not a clean baseline: {base.pressure} pressure, {base.swap_used_gib} GiB swap. "
                 "Close apps or restart, or pass --force.")
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    data: dict = {"baseline": base.as_dict(), "settings": a.settings,
                  "comfy_args": a.comfy_arg, "runs": []}
    for mode in a.modes:
        run = run_mode(ComfyConfig(
            comfy_dir=a.comfy.resolve(), python=a.python.absolute(),
            workflow=a.workflow.resolve(), work_dir=out / mode, mode=mode,
            cpu_fallback=a.cpu_fallback, extra_args=a.comfy_arg),
            a.image.resolve(), a.count, a.settings, a.prompt)
        run["summary"] = summarize(run, a.count)
        data["runs"].append(run)
        # Written after every mode, so a crash keeps earlier results.
        (out / "results.json").write_text(json.dumps(data, indent=2))
        (out / "report.md").write_text(render(data))
    print(out / "report.md")


if __name__ == "__main__":
    main()
