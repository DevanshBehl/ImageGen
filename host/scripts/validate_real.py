"""Phase 2: prove the finished backend with the real model. Takes about 40 minutes.

  uv run python scripts/validate_real.py --image PHOTO --out ../inference/runs/NAME

Uses its own data folder inside OUT, so it never touches your VEYRA conversations. Results stay on
this Mac. --fake runs the same checks on the fake engine in a few seconds.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import psutil
from studio_inference import memory

HOST = Path(__file__).resolve().parents[1]
PORT = 8495
BIN = HOST / ".venv/bin/veyra"


class Run:
    def __init__(self, out: Path, fake: bool):
        self.out, self.fake = out, fake
        self.env = {**os.environ, "VEYRA_DATA_DIR": str(out / "data"), "VEYRA_PORT": str(PORT)}
        if fake:
            sys.path.insert(0, str(HOST / "tests"))
            from conftest import FAKE, WORKFLOW
            (out / "workflow.json").write_text(json.dumps(WORKFLOW))
            self.env |= {"VEYRA_COMFY_DIR": str(FAKE), "VEYRA_COMFY_PYTHON": sys.executable,
                         "VEYRA_WORKFLOW": str(out / "workflow.json"), "FAKE_STEP_SECONDS": "0.05"}
        self.http = httpx.Client(base_url=f"http://127.0.0.1:{PORT}/api", timeout=60)
        self.report: dict = {"fake": fake, "baseline": memory.snapshot().as_dict(), "checks": []}
        self.server: subprocess.Popen | None = None

    def start(self) -> None:
        log = (self.out / "host.log").open("ab")
        self.server = subprocess.Popen([BIN, "serve"], env=self.env, stdout=log, stderr=log)
        for _ in range(100):
            try:
                self.http.get("/me")
                return
            except httpx.TransportError:
                time.sleep(0.2)
        raise SystemExit("The host did not start; see host.log")

    def call(self, method: str, path: str, **kwargs):
        response = self.http.request(method, path, **kwargs)
        response.raise_for_status()
        return response.json() if response.content else None

    def submit(self, cid: str, source: str, prompt: str, profile: str) -> str:
        return self.call("POST", f"/conversations/{cid}/jobs", json={
            "client_key": uuid.uuid4().hex, "source_image_id": source, "prompt": prompt,
            "profile": profile, "preservation": "standard"})["id"]

    def job(self, job_id: str) -> dict:
        return next(j for j in self.call("GET", "/jobs") if j["id"] == job_id)

    def until(self, job_id: str, test, minutes: float) -> dict:
        deadline = time.monotonic() + minutes * 60
        while not test(job := self.job(job_id)):
            if job["status"] in ("failed", "cancelled", "interrupted"):
                raise AssertionError(f"job ended as {job['status']}: {job['error']}")
            if time.monotonic() > deadline:
                raise AssertionError(f"timed out: {job['status']} {self.call('GET', '/host')}")
            time.sleep(0.1 if self.fake else 1)
        return job

    def engine_pid(self) -> int | None:
        try:
            pid = int((self.out / "data/engine/comfyui.pid").read_text())
        except (FileNotFoundError, ValueError):
            return None
        return pid if psutil.pid_exists(pid) else None

    def edit(self, cid: str, source: str, prompt: str, profile: str, minutes: float) -> dict:
        """Run one edit to the end, sampling memory."""
        job_id = self.submit(cid, source, prompt, profile)
        self.until(job_id, lambda j: j["status"] != "queued", minutes)
        with memory.PeakSampler(self.engine_pid(), interval=1) as sampler:
            job = self.until(job_id, lambda j: j["status"] == "completed", minutes)
        detail = self.call("GET", f"/conversations/{cid}")
        image = next(i for i in detail["images"] if i["job_id"] == job_id)
        assert image["parent_id"] == source and detail["active_image_id"] == image["id"]
        return {"seconds": round((job["finished_at"] - job["started_at"]) / 1000, 1),
                "size": [image["width"], image["height"]], "image": image["id"],
                "runtime": job["runtime"], **sampler.summary()}

    def check(self, name: str, run) -> object:
        print(f"{time.strftime('%H:%M')} {name}", flush=True)
        entry: dict = {"name": name, "ok": False}
        self.report["checks"].append(entry)
        try:
            entry["result"] = run()
            entry["ok"] = True
            return entry["result"]
        except Exception as exc:
            entry["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            (self.out / "validation.json").write_text(json.dumps(self.report, indent=2))
            print(f"      {'ok' if entry['ok'] else entry['error']}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--fake", action="store_true")
    args = parser.parse_args()
    image = args.image.read_bytes()
    if not args.fake:
        base = memory.snapshot()
        if base.pressure != "normal" or base.available_gib < 12:
            sys.exit(f"Not enough free memory: {base.available_gib} GB available, "
                     f"{base.pressure} pressure. Quit ComfyUI and other heavy apps first.")
    out = args.out.resolve()
    out.mkdir(parents=True, mode=0o700)
    run = Run(out, args.fake)
    run.start()
    try:
        shown = subprocess.check_output([BIN, "pair"], env=run.env, text=True)
        run.call("POST", "/pair", json={
            "code": re.search(r"\w{4}-\w{4}", shown).group(), "name": "Validation"})
        run.call("PATCH", "/settings", json={"idle_unload_minutes": 1} | (
            {"min_available_gib": 0} if args.fake else {}))
        cid = run.call("POST", "/conversations")["id"]
        source = run.call("POST", f"/conversations/{cid}/images", content=image)["id"]

        first = run.check("Fast edit, loading the models", lambda: run.edit(
            cid, source, "Make the lighting warmer and softer.", "fast", 15))
        run.check("Second edit from that result", lambda: run.edit(
            cid, first["image"], "Reduce the brightness slightly.", "fast", 15))

        def cancel() -> dict:
            job_id = run.submit(cid, source, "slow", "fast")
            run.until(job_id, lambda j: (j["step"] or 0) >= 2, 10)
            asked = time.monotonic()
            run.call("POST", f"/jobs/{job_id}/cancel")
            while run.job(job_id)["status"] == "running":
                assert time.monotonic() - asked < 180, "did not stop within 3 minutes"
                time.sleep(0.2)
            assert run.job(job_id)["status"] == "cancelled"
            return {"seconds_to_stop": round(time.monotonic() - asked, 1)}

        run.check("Cancel a running edit", cancel)

        def crash() -> dict:
            running = run.submit(cid, source, "slow", "fast")
            queued = run.submit(cid, source, "Make the lighting warmer and softer.", "detail")
            run.until(running, lambda j: (j["step"] or 0) >= 2, 10)
            old = run.engine_pid()
            run.server.kill()
            run.server.wait()
            run.start()
            assert run.job(running)["status"] == "interrupted"
            run.until(queued, lambda j: j["status"] != "queued", 10)
            assert not psutil.pid_exists(old), "the old engine is still running"
            with memory.PeakSampler(run.engine_pid(), interval=1) as sampler:
                job = run.until(queued, lambda j: j["status"] == "completed", 60)
            return {"detail_seconds": round((job["finished_at"] - job["started_at"]) / 1000, 1),
                    **sampler.summary()}

        run.check("Kill the host mid-edit; the queued Detail edit then completes", crash)

        def unload() -> dict:
            started = time.monotonic()
            while run.engine_pid():
                assert time.monotonic() - started < 120, "models were not unloaded"
                time.sleep(1)
            return memory.snapshot().as_dict()

        run.check("Models unload when idle", unload)
        print(f"All passed. Results: {out / 'validation.json'}")
    finally:
        run.server.terminate()
        run.server.wait(40)


if __name__ == "__main__":
    main()
