import json
import os
import struct
import sys
import threading
import time
from pathlib import Path

import pytest
from PIL import Image

from studio_inference import bench, memory
from studio_inference.audit import inspect_safetensors
from studio_inference.comfy import ComfyConfig, ComfyEngine
from studio_inference.engine import (
    EngineError, EngineState, GenerationCancelled, GenerationRequest)
from studio_inference.workflow import Workflow

FAKE = Path(__file__).parent / "fake_comfy"


def write_workflow(path, model="real.safetensors"):
    path.write_text(json.dumps({
        "nodes": {
            "1": {"class_type": "LoadImage", "inputs": {"image": ""}},
            "2": {"class_type": "Text", "inputs": {"text": ""}},
            "3": {"class_type": "Sampler", "inputs": {"model": model, "seed": 0}},
            "4": {"class_type": "SaveImage", "inputs": {}},
        },
        "bindings": {"image": ["1", "image"], "prompt": ["2", "text"], "seed": ["3", "seed"]},
        "output": "4",
    }))
    return path


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "photo.png"
    Image.new("RGB", (8, 8), "red").save(path)
    return path


@pytest.fixture
def config(tmp_path):
    return ComfyConfig(FAKE, Path(sys.executable), write_workflow(tmp_path / "wf.json"),
                       tmp_path / "work", start_timeout=20)


@pytest.fixture
def engine(config):
    e = ComfyEngine(config)
    e.load()
    yield e
    e.unload()


def test_chained_edits_report_progress_and_clean_up(engine, photo):
    seen = []
    first = engine.generate(GenerationRequest("ok", photo), seen.append)
    second = engine.generate(GenerationRequest("ok", first.image))
    assert first.image.is_file() and second.image.is_file() and first.image != second.image
    assert any(p.stage == "Sampler" and p.step == 3 for p in seen)
    assert "Sampler" in first.stage_seconds
    assert not list((engine.config.work_dir / "input").iterdir())


def test_missed_success_event_is_recovered(engine, photo):
    assert engine.generate(GenerationRequest("lost event", photo)).image.is_file()


def test_failed_job_does_not_block_the_next(engine, photo):
    with pytest.raises(EngineError, match="aten::fake_op"):
        engine.generate(GenerationRequest("error", photo))
    assert engine.get_status() is EngineState.READY
    assert engine.generate(GenerationRequest("ok", photo)).image.is_file()


def test_cancel_is_confirmed_by_backend(engine, photo):
    cancel = threading.Event()
    with pytest.raises(GenerationCancelled):
        engine.generate(GenerationRequest("slow", photo), lambda p: p.step and cancel.set(), cancel)
    assert engine.get_status() is EngineState.READY


def test_crash_is_reported_and_recoverable(engine, photo):
    with pytest.raises(EngineError):
        engine.generate(GenerationRequest("crash", photo))
    engine._proc.wait(5)
    assert engine.get_status() is EngineState.FAILED
    engine.load()
    assert engine.generate(GenerationRequest("ok", photo)).image.is_file()


def test_concurrent_generation_is_refused(engine, photo):
    errors = []

    def overlap(_):
        if not errors:
            try:
                engine.generate(GenerationRequest("ok", photo))
            except EngineError as exc:
                errors.append(str(exc))

    engine.generate(GenerationRequest("ok", photo), overlap)
    assert "one at a time" in errors[0]


def test_unavailable_model_fails_load(config):
    write_workflow(config.workflow, "absent.safetensors")
    e = ComfyEngine(config)
    with pytest.raises(EngineError, match="absent.safetensors"):
        e.load()
    assert e.get_status() is EngineState.FAILED and e.pid is None


def test_unknown_setting_is_refused(engine, photo):
    with pytest.raises(EngineError, match="steps"):
        engine.generate(GenerationRequest("ok", photo, settings={"steps": 4}))


def test_benchmark_report(config, photo, monkeypatch):
    run = bench.run_mode(config, photo, 3, {})
    run["summary"] = bench.summarize(run, 3)
    assert run["summary"]["stable"] and run["summary"]["peak_process_gib"] > 0
    base = memory.snapshot().as_dict()
    assert "3/3" in bench.render({"baseline": base, "runs": [run]})

    monkeypatch.setattr(bench, "PROMPTS", ("error",))
    run = bench.run_mode(config, photo, 3, {})
    run["summary"] = bench.summarize(run, 3)
    text = bench.render({"baseline": base, "runs": [run]})
    assert run["unsupported_operators"] == ["aten::fake_op"]
    assert "Do not proceed" in text


def test_footprint_tracks_allocation():
    before = memory.process_footprint(os.getpid())
    block = bytearray(os.urandom(64 * 1024**2))
    assert memory.process_footprint(os.getpid()) - before > 48 * 1024**2
    del block


def test_safetensors_header_and_truncation(tmp_path):
    header = json.dumps({"a": {"dtype": "I8", "shape": [2, 4], "data_offsets": [0, 8]}}).encode()
    path = tmp_path / "m.safetensors"
    path.write_bytes(struct.pack("<Q", len(header)) + header + bytes(8))
    assert inspect_safetensors(path)["complete"] is True
    assert inspect_safetensors(path)["params_by_dtype"] == {"I8": 8}
    path.write_bytes(path.read_bytes()[:-1])
    assert inspect_safetensors(path)["complete"] is False


def test_abort_ends_a_running_job_quickly(engine, photo):
    started = time.monotonic()
    with pytest.raises(EngineError):
        engine.generate(GenerationRequest("slow", photo), lambda p: p.step and engine.abort())
    assert time.monotonic() - started < 5
    with pytest.raises(EngineError, match="shutting down"):
        engine.load()
    engine.unload()
    engine.load()
    assert engine.generate(GenerationRequest("ok", photo)).image.is_file()


def test_process_left_by_a_killed_host_is_stopped(config):
    first = ComfyEngine(config)
    first.load()
    orphan = first._proc
    second = ComfyEngine(config)
    second.load()
    try:
        assert orphan.poll() is not None
        assert second.get_status() is EngineState.READY
    finally:
        second.unload()
        first._http.close()


def test_references_are_added_to_the_real_workflow():
    path = Path(__file__).parents[1] / "workflows/qwen_image_2_1_edit.json"
    workflow = Workflow.from_file(path)
    nodes = workflow.render({"image": "a.png", "prompt": "x", "seed": 1}, ["b.png"])
    assert nodes["encode"]["inputs"]["images.image_2"] == ["reference_2", 0]
    assert nodes["reference_2"]["inputs"]["image"] == "b.png"
    assert "reference_2" not in workflow.nodes
