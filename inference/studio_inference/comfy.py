"""Headless ComfyUI adapter. Owns one private ComfyUI process bound to localhost."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import psutil
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from . import memory
from .engine import (
    EngineError, EngineState, GenerationCancelled, GenerationRequest, GenerationResult,
    ImageInferenceEngine, Progress, ProgressCallback, ResidencyMode,
)
from .workflow import Workflow

FALLBACK_RE = re.compile(r"operator '([^']+)' is not currently (?:supported|implemented)")


@dataclass(frozen=True)
class ComfyConfig:
    comfy_dir: Path
    python: Path
    workflow: Path
    work_dir: Path
    mode: ResidencyMode = ResidencyMode.PERSISTENT
    # ComfyUI 0.50 forces VRAMState.SHARED on MPS, so --lowvram and --highvram do nothing.
    # These flags do take effect; their benefit is a benchmark question.
    mode_args: dict[ResidencyMode, list[str]] = field(default_factory=lambda: {
        ResidencyMode.PERSISTENT: [],
        ResidencyMode.ADAPTIVE: ["--cache-none"],
        ResidencyMode.LOW_MEMORY: ["--cache-none", "--disable-smart-memory"],
    })
    cpu_fallback: bool = False
    extra_args: list[str] = field(default_factory=list)
    start_timeout: float = 180


class ComfyEngine(ImageInferenceEngine):
    def __init__(self, config: ComfyConfig):
        self.config = config
        self.workflow = Workflow.from_file(config.workflow)
        self.log_path = config.work_dir / "comfyui.log"
        self._proc: subprocess.Popen | None = None
        self._state = EngineState.STOPPED
        self._lock = threading.Lock()  # one load, unload or generation at a time
        self._http: httpx.Client | None = None
        self._version: str | None = None
        self._port = 0
        self._aborted = False
        self._pid_file = config.work_dir / "comfyui.pid"

    # lifecycle ---------------------------------------------------------------

    def load(self) -> None:
        """Start the backend and validate the workflow. Weights load on the first job."""
        with self._lock:
            if self._aborted:
                raise EngineError("The engine is shutting down")
            if self._alive():
                return
            self._stop()
            self._state = EngineState.STARTING
            try:
                self._start()
            except BaseException:
                self._stop()
                self._state = EngineState.FAILED
                raise
            self._state = EngineState.READY

    def unload(self) -> None:
        """End the backend process: the only release of memory that can be guaranteed."""
        with self._lock:
            self._stop()
            self._aborted = False
            self._state = EngineState.STOPPED

    def abort(self) -> None:
        self._aborted = True
        proc = self._proc
        if proc and proc.poll() is None:
            proc.kill()

    def _reap_orphan(self) -> None:
        """Stop a process left by a host that was killed; it would still hold the models."""
        try:
            proc = psutil.Process(int(self._pid_file.read_text()))
            # The path check protects an unrelated process that reused the PID.
            if str(self.config.work_dir / "output") in proc.cmdline():
                proc.kill()
                proc.wait(10)
        except (FileNotFoundError, ValueError, psutil.NoSuchProcess):
            pass
        self._pid_file.unlink(missing_ok=True)

    def _start(self) -> None:
        cfg = self.config
        for name in ("input", "output", "temp", "user"):
            (cfg.work_dir / name).mkdir(parents=True, exist_ok=True)
        self._reap_orphan()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self._port = s.getsockname()[1]
        cmd = [
            str(cfg.python), "main.py", "--listen", "127.0.0.1", "--port", str(self._port),
            "--disable-auto-launch", "--offline",
            "--input-directory", str(cfg.work_dir / "input"),
            "--output-directory", str(cfg.work_dir / "output"),
            "--temp-directory", str(cfg.work_dir / "temp"),
            "--user-directory", str(cfg.work_dir / "user"),
            *cfg.mode_args[cfg.mode], *cfg.extra_args,
        ]
        env = {
            **os.environ,
            "PYTORCH_ENABLE_MPS_FALLBACK": "1" if cfg.cpu_fallback else "0",
            "PYTHONUNBUFFERED": "1",  # the log is read while the process is running
        }
        with self.log_path.open("ab") as log:
            self._proc = subprocess.Popen(
                cmd, cwd=cfg.comfy_dir, env=env, stdout=log, stderr=subprocess.STDOUT)
        self._pid_file.write_text(str(self._proc.pid))
        self._http = httpx.Client(
            base_url=f"http://127.0.0.1:{self._port}", timeout=30, trust_env=False)

        deadline = time.monotonic() + cfg.start_timeout
        while True:
            if not self._alive():
                raise EngineError(f"ComfyUI exited during startup:\n{self.log_tail()}")
            try:
                stats = self._http.get("/system_stats")
                if stats.is_success:
                    self._version = stats.json().get("system", {}).get("comfyui_version")
                    break
            except httpx.TransportError:
                pass
            if time.monotonic() > deadline:
                raise EngineError("ComfyUI did not become ready in time")
            time.sleep(0.25)

        info = self._http.get("/object_info", timeout=120)
        info.raise_for_status()
        problems = self.workflow.problems(info.json())
        if problems:
            raise EngineError("Workflow does not match this install: " + "; ".join(problems))

    def _stop(self) -> None:
        if self._http:
            self._http.close()
            self._http = None
        if self._proc:
            if self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(15)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait()
            self._proc = None
            self._pid_file.unlink(missing_ok=True)

    def _alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    # generation --------------------------------------------------------------

    def generate(
        self,
        request: GenerationRequest,
        on_progress: ProgressCallback | None = None,
        cancel: threading.Event | None = None,
    ) -> GenerationResult:
        if not self._lock.acquire(blocking=False):
            raise EngineError("The engine is busy; jobs must run one at a time")
        staged: list[Path] = []

        def stage(image: Path) -> str:
            copy = self.config.work_dir / "input" / f"{uuid.uuid4().hex}{image.suffix}"
            staged.append(copy)
            shutil.copyfile(image, copy)
            return copy.name

        try:
            if not self._alive():
                self._state = EngineState.FAILED
                raise EngineError("The inference process is not running")
            self._state = EngineState.BUSY
            values: dict[str, object] = {
                **request.settings, "prompt": request.prompt, "seed": request.seed}
            if request.image:
                values["image"] = stage(request.image)
            return self._run(
                self.workflow.render(values, [stage(r) for r in request.references]),
                on_progress or (lambda _: None),
                cancel or threading.Event())
        except (httpx.HTTPError, ConnectionClosed, OSError) as exc:
            raise EngineError(f"Lost contact with the inference process: {exc}") from exc
        finally:
            for copy in staged:
                copy.unlink(missing_ok=True)
            self._state = EngineState.READY if self._alive() else EngineState.FAILED
            self._lock.release()

    def _run(self, nodes: dict, report: ProgressCallback, cancel: threading.Event) -> GenerationResult:
        client = uuid.uuid4().hex
        stages: dict[str, float] = defaultdict(float)
        started = time.monotonic()
        current: tuple[str, float] | None = None
        interrupt_sent = False

        def finish_stage() -> None:
            if current:
                stages[current[0]] += time.monotonic() - current[1]

        url = f"ws://127.0.0.1:{self._port}/ws?clientId={client}"
        with connect(url, max_size=None, proxy=None) as ws:
            prompt_id = self._submit(nodes, client)
            while True:
                if cancel.is_set() and not interrupt_sent:
                    self._http.post("/queue", json={"delete": [prompt_id]}).raise_for_status()
                    self._http.post("/interrupt", json={"prompt_id": prompt_id}).raise_for_status()
                    interrupt_sent = True
                try:
                    raw = ws.recv(timeout=0.5)
                except TimeoutError:
                    if not self._alive():
                        raise EngineError(f"The inference process crashed:\n{self.log_tail()}")
                    # History also covers an event that was missed.
                    if self._history(prompt_id):
                        break
                    if interrupt_sent and not self._pending(prompt_id):
                        raise GenerationCancelled("Generation cancelled")
                    continue
                except ConnectionClosed as exc:
                    raise EngineError(
                        f"The inference process disconnected:\n{self.log_tail()}") from exc
                if isinstance(raw, bytes):
                    continue  # preview frames
                event = json.loads(raw)
                data = event.get("data", {})
                if data.get("prompt_id") != prompt_id:
                    continue
                match event["type"]:
                    case "executing" if data.get("node"):
                        finish_stage()
                        kind = nodes.get(data["node"], {}).get("class_type", "unknown")
                        current = (kind, time.monotonic())
                        report(Progress(kind))
                    case "progress":
                        report(Progress(
                            current[0] if current else "unknown", data["value"], data["max"]))
                    case "execution_error":
                        raise EngineError(
                            f"{data.get('node_type')}: {data.get('exception_type')}: "
                            f"{data.get('exception_message')}")
                    case "execution_interrupted":
                        raise GenerationCancelled("Generation cancelled")
                    case "execution_success":
                        break
        finish_stage()
        return GenerationResult(
            self._output(prompt_id), round(time.monotonic() - started, 2),
            {k: round(v, 2) for k, v in stages.items()})

    def _submit(self, nodes: dict, client: str) -> str:
        response = self._http.post("/prompt", json={"prompt": nodes, "client_id": client})
        if response.status_code == 400:
            raise EngineError(f"Workflow rejected: {response.text}")
        response.raise_for_status()
        return response.json()["prompt_id"]

    def _history(self, prompt_id: str) -> dict | None:
        response = self._http.get(f"/history/{prompt_id}")
        response.raise_for_status()
        return response.json().get(prompt_id)

    def _pending(self, prompt_id: str) -> bool:
        response = self._http.get("/queue")
        response.raise_for_status()
        queue = response.json()
        return any(item[1] == prompt_id for item in queue["queue_running"] + queue["queue_pending"])

    def _output(self, prompt_id: str) -> Path:
        deadline = time.monotonic() + 10  # history is written just after the success event
        while not (entry := self._history(prompt_id)):
            if time.monotonic() > deadline:
                raise EngineError("The generation finished without a history entry")
            time.sleep(0.1)
        status = entry.get("status", {})
        if status.get("status_str") == "error":
            for kind, data in status.get("messages", []):
                if kind == "execution_interrupted":
                    raise GenerationCancelled("Generation cancelled")
                if kind == "execution_error":
                    raise EngineError(str(data.get("exception_message")))
            raise EngineError("The generation failed")
        images = entry.get("outputs", {}).get(self.workflow.output, {}).get("images", [])
        if not images:
            raise EngineError("The generation finished without an image")
        path = self.config.work_dir / "output" / images[0]["subfolder"] / images[0]["filename"]
        if not path.is_file():
            raise EngineError(f"Output image is missing: {path}")
        return path

    # status ------------------------------------------------------------------

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._alive() else None

    def get_status(self) -> EngineState:
        if self._state in (EngineState.READY, EngineState.BUSY) and not self._alive():
            return EngineState.FAILED
        return self._state

    def describe(self) -> dict[str, object]:
        graph = json.dumps(self.workflow.nodes, sort_keys=True).encode()
        models = {v for node in self.workflow.nodes.values() for v in node["inputs"].values()
                  if isinstance(v, str) and v.endswith((".safetensors", ".gguf"))}
        return {"backend": "comfyui", "version": self._version, "models": sorted(models),
                "workflow": hashlib.sha256(graph).hexdigest()[:12]}

    def get_memory_stats(self) -> dict[str, object]:
        return memory.snapshot(self.pid).as_dict()

    def log_tail(self, lines: int = 25) -> str:
        if not self.log_path.exists():
            return ""
        return "\n".join(self.log_path.read_text(errors="replace").splitlines()[-lines:])

    def unsupported_operators(self) -> list[str]:
        if not self.log_path.exists():
            return []
        return sorted(set(FALLBACK_RE.findall(self.log_path.read_text(errors="replace"))))
