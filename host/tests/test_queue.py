import io
import json
import uuid

from conftest import WORKFLOW, Host, picture
from PIL import Image
from sqlalchemy import update

from veyra.db import Job


def test_edits_chain_and_keep_every_version(host):
    cid, original = host.conversation()
    first = host.wait(host.submit(cid, original, profile="fast")["id"], "completed")
    assert first["settings"] == {"steps": 12, "resolution": 1024}
    detail = host.client.get(f"/api/conversations/{cid}").json()
    v1 = detail["active_image_id"]
    host.wait(host.submit(cid, v1)["id"], "completed")
    host.wait(host.submit(cid, original)["id"], "completed")  # branch from the original
    images = host.client.get(f"/api/conversations/{cid}").json()["images"]
    assert [i["parent_id"] for i in images] == [None, original, v1, original]
    assert all(host.client.get(f"/api/images/{i['id']}/file").status_code == 200 for i in images)
    assert not list((host.config.data_dir / "engine/output").iterdir())


def test_choosing_another_version_while_waiting_is_respected(host):
    cid, original = host.conversation()
    host.wait(host.submit(cid, original)["id"], "completed")
    v1 = host.client.get(f"/api/conversations/{cid}").json()["active_image_id"]
    job = host.submit(cid, v1, "slow")
    host.wait(job["id"], "running")
    host.client.patch(f"/api/conversations/{cid}", json={"active_image_id": original})
    host.wait(job["id"], "completed")
    assert host.client.get(f"/api/conversations/{cid}").json()["active_image_id"] == original


def test_resent_submission_does_not_generate_twice(host):
    cid, source = host.conversation()
    key = uuid.uuid4().hex
    ids = {host.submit(cid, source, client_key=key)["id"] for _ in range(3)}
    assert len(ids) == 1 and len(host.client.get("/api/jobs").json()) == 1


def test_one_at_a_time_reorder_and_cancel(host):
    cid, source = host.conversation()
    running = host.submit(cid, source, "slow")["id"]
    host.wait(running, "running")
    a, b, c = (host.submit(cid, source)["id"] for _ in range(3))
    assert host.client.put("/api/queue/order", json={"job_ids": [c, a]}).status_code == 409
    assert host.client.put("/api/queue/order", json={"job_ids": [c, a, b]}).status_code == 204
    active = host.client.get("/api/jobs?active=true").json()
    assert [j["id"] for j in active] == [running, c, a, b]
    assert host.client.post(f"/api/jobs/{a}/cancel").json()["status"] == "cancelled"
    stopping = host.client.post(f"/api/jobs/{running}/cancel").json()
    assert stopping["cancel_requested"] and stopping["status"] in ("running", "cancelled")
    assert host.wait(running, "cancelled", "completed")["status"] == "cancelled"
    done = [host.wait(j, "completed") for j in (c, b)]
    assert done[0]["finished_at"] <= done[1]["started_at"]
    assert host.client.post(f"/api/jobs/{a}/cancel").status_code == 409


def test_failed_and_crashed_jobs_do_not_block_the_queue(host):
    cid, source = host.conversation()
    failed, crashed, good = (host.submit(cid, source, p)["id"] for p in ("error", "crash", "ok"))
    host.wait(good, "completed")
    assert "aten::fake_op" in host.job(failed)["error"]
    assert host.job(crashed)["status"] == "failed" and host.job(crashed)["error"]


def test_retry_keeps_the_seed_and_variation_changes_it(host):
    cid, source = host.conversation()
    job = host.wait(host.submit(cid, source)["id"], "completed")

    def again(new_seed):
        return host.client.post(f"/api/jobs/{job['id']}/retry", json={
            "client_key": uuid.uuid4().hex, "new_seed": new_seed}).json()

    assert again(False)["seed"] == job["seed"]
    assert again(True)["seed"] != job["seed"]


def test_shutdown_interrupts_the_running_job_and_keeps_the_queue(tmp_path):
    with Host(tmp_path / "data") as host:
        cid, source = host.conversation()
        running, queued = host.submit(cid, source, "slow")["id"], host.submit(cid, source)["id"]
        host.wait(running, "running")
    with Host(tmp_path / "data") as host:
        assert host.job(running)["status"] == "interrupted"
        host.wait(queued, "completed")
        assert host.job(running)["status"] == "interrupted"  # never rerun by itself


def test_job_left_running_by_a_hard_crash_is_marked_interrupted(tmp_path):
    with Host(tmp_path / "data") as host:
        cid, source = host.conversation()
        job = host.wait(host.submit(cid, source)["id"], "completed")
        with host.sessions.begin() as db:
            db.execute(update(Job).values(status="running"))
    with Host(tmp_path / "data") as host:
        assert host.job(job["id"])["status"] == "interrupted"


def test_low_memory_holds_the_queue(host):
    host.available = 3
    cid, source = host.conversation()
    job = host.submit(cid, source)["id"]
    assert host.wait_host("waiting_for_memory")["problem"]
    assert host.job(job)["status"] == "queued"
    host.available = 20
    host.wait(job, "completed")


def test_engine_that_cannot_start_pauses_instead_of_failing_every_job(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    broken = json.loads(json.dumps(WORKFLOW))
    broken["nodes"]["3"]["inputs"]["model"] = "absent.safetensors"
    (data / "workflow.json").write_text(json.dumps(broken))
    with Host(data) as host:
        cid, source = host.conversation()
        jobs = [host.submit(cid, source)["id"] for _ in range(2)]
        assert "absent.safetensors" in host.wait_host("paused")["problem"]
        assert {host.job(j)["status"] for j in jobs} == {"queued"}
        assert host.client.post("/api/queue/resume").status_code == 204
        host.wait_host("paused")


def test_idle_engine_is_unloaded(host):
    cid, source = host.conversation()
    host.wait(host.submit(cid, source)["id"], "completed")
    host.wait_host("idle")
    assert host.client.get("/api/host").json()["engine"] == "ready"
    host.app.state.worker._last_used -= 3600
    host.app.state.worker.wake()
    for _ in range(200):
        if host.client.get("/api/host").json()["engine"] == "stopped":
            break
    assert host.engine.get_status() == "stopped"


def test_saved_result_has_no_embedded_prompt(host, tmp_path):
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add_text("prompt", "secret words")
    output = tmp_path / "out.png"
    Image.new("RGB", (80, 80)).save(output, pnginfo=info)
    store = host.app.state.worker.store
    store.add_output("ab" * 16, output)
    assert b"secret" not in store.path("ab" * 16, "png").read_bytes()


def test_masked_edit_changes_only_the_painted_area(host):
    cid, source = host.conversation()  # solid red; the fake engine turns it blue
    painted = Image.new("L", (120, 90))
    painted.paste(255, (60, 0, 120, 90))
    buffer = io.BytesIO()
    painted.save(buffer, "PNG")
    url = f"/api/conversations/{cid}/masks?source_image_id={source}"
    mask = host.client.post(url, content=buffer.getvalue()).json()["id"]
    job = host.wait(host.submit(cid, source, mask_id=mask)["id"], "completed")
    detail = host.client.get(f"/api/conversations/{cid}").json()
    data = host.client.get(f"/api/images/{detail['active_image_id']}/file").content
    result = Image.open(io.BytesIO(data)).convert("RGB")
    assert result.crop((0, 0, 60, 90)).getcolors() == [(60 * 90, (255, 0, 0))]
    assert result.getpixel((110, 45)) == (0, 0, 255)
    # A mask cannot be used for another image, and an empty one is refused.
    body = {"client_key": "m" * 16, "source_image_id": detail["active_image_id"],
            "prompt": "ok", "mask_id": mask}
    assert host.client.post(f"/api/conversations/{cid}/jobs", json=body).status_code == 422
    assert host.client.post(url, content=picture(size=(120, 90), color="black")).status_code == 422
    assert host.client.post(url, content=picture(size=(90, 120))).status_code == 422
    assert job["mask_id"] == mask
    assert host.client.delete(f"/api/conversations/{cid}").status_code == 204
    assert not [f for f in host.app.state.worker.store.root.rglob("*") if f.is_file()]


def test_reference_image_is_used_but_not_edited(host):
    cid, source = host.conversation()
    reference = host.client.post(f"/api/conversations/{cid}/images?kind=reference",
                                 content=picture(size=(80, 80))).json()["id"]
    assert host.client.get(f"/api/conversations/{cid}").json()["active_image_id"] == source
    job = host.wait(host.submit(cid, source, reference_ids=[reference])["id"], "completed")
    assert job["reference_ids"] == [reference]
    slow = host.submit(cid, source, "slow", reference_ids=[reference])["id"]
    assert host.client.delete(f"/api/images/{reference}").status_code == 409
    host.client.post(f"/api/jobs/{slow}/cancel")
    host.wait(slow, "cancelled")
    assert not list((host.config.data_dir / "engine/input").iterdir())
