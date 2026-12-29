import io
import json
import sys
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from studio_inference.comfy import ComfyConfig, ComfyEngine

from veyra import auth
from veyra.app import create_app
from veyra.config import Config
from veyra.db import open_database

FAKE = Path(__file__).resolve().parents[2] / "inference/tests/fake_comfy"
WORKFLOW = {
    "nodes": {
        "1": {"class_type": "LoadImage", "inputs": {"image": ""}},
        "2": {"class_type": "Text", "inputs": {"text": ""}},
        "3": {"class_type": "Sampler", "inputs": {
            "model": "real.safetensors", "seed": 0, "steps": 0, "resolution": 0}},
        "4": {"class_type": "SaveImage", "inputs": {}},
    },
    "bindings": {"image": ["1", "image"], "prompt": ["2", "text"], "seed": ["3", "seed"],
                 "steps": ["3", "steps"], "resolution": ["3", "resolution"]},
    "output": "4",
    "references": ["2", "image_"],
}


def picture(fmt="PNG", size=(120, 90), color="red", **save):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, fmt, **save)
    return buffer.getvalue()


class Host:
    """A running host with the fake engine process and one paired client."""

    def __init__(self, data_dir: Path, available=100.0):
        data_dir.mkdir(exist_ok=True)
        workflow = data_dir / "workflow.json"
        if not workflow.exists():
            workflow.write_text(json.dumps(WORKFLOW))
        self.available = available
        self.config = Config(
            _env_file=None, comfy_dir=FAKE, comfy_python=sys.executable, workflow=workflow,
            data_dir=data_dir, keep_awake=False, max_upload_bytes=200_000, max_pixels=1_000_000,
            min_free_disk_bytes=0)
        self.engine = ComfyEngine(ComfyConfig(
            FAKE, Path(sys.executable), workflow, data_dir / "engine", start_timeout=20))
        self.db_engine, self.sessions = open_database(data_dir / "veyra.db")
        self.app = create_app(self.config, self.sessions, self.engine, {
            "available_gib": lambda: self.available, "memory_retry": 0.05})

    def __enter__(self):
        self.client = TestClient(self.app, base_url="http://localhost")
        self.client.__enter__()
        self.pair(self.client)
        return self

    def __exit__(self, *_):
        self.client.__exit__(None, None, None)
        self.db_engine.dispose()

    def pair(self, client, name="Mac"):
        with self.sessions() as db:
            code = auth.create_code(db)
        response = client.post("/api/pair", json={"code": code, "name": name})
        assert response.status_code == 200, response.text
        return response.json()

    def stranger(self):
        return TestClient(self.app, base_url="http://localhost")

    def conversation(self):
        cid = self.client.post("/api/conversations").json()["id"]
        response = self.client.post(
            f"/api/conversations/{cid}/images?filename=me.png", content=picture())
        assert response.status_code == 201, response.text
        return cid, response.json()["id"]

    def submit(self, cid, source, prompt="ok", **extra):
        # The fake engine picks its behaviour from the exact prompt, so guidance is off.
        body = {"client_key": uuid.uuid4().hex, "source_image_id": source, "prompt": prompt,
                "preservation": "off", **extra}
        response = self.client.post(f"/api/conversations/{cid}/jobs", json=body)
        assert response.status_code in (200, 201), response.text
        return response.json()

    def job(self, job_id):
        return next(j for j in self.client.get("/api/jobs").json() if j["id"] == job_id)

    def wait(self, job_id, *statuses, timeout=15):
        deadline = time.monotonic() + timeout
        while (job := self.job(job_id))["status"] not in statuses:
            assert time.monotonic() < deadline, job
            time.sleep(0.03)
        return job

    def wait_host(self, state, timeout=15):
        deadline = time.monotonic() + timeout
        while (host := self.client.get("/api/host").json())["state"] != state:
            assert time.monotonic() < deadline, host
            time.sleep(0.03)
        return host


@pytest.fixture
def host(tmp_path):
    with Host(tmp_path / "data") as h:
        yield h
