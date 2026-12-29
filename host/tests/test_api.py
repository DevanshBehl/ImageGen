import hashlib
import io
import re

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from conftest import picture
from PIL import Image
from sqlalchemy import update
from starlette.websockets import WebSocketDisconnect

from veyra.db import Base, PairingCode
from veyra.profiles import build_prompt

EVENTS = "ws://localhost/api/events"


def refused_socket(client, **kwargs):
    with pytest.raises(WebSocketDisconnect) as refused, \
            client.websocket_connect(EVENTS, **kwargs):
        pass
    return refused.value.code == 4401  # our own refusal, not another failure


def test_every_route_needs_a_paired_device(host):
    stranger = host.stranger()
    checked = 0
    for path, methods in host.app.openapi()["paths"].items():
        for method in methods:
            if path != "/api/pair":
                url = re.sub(r"{\w+}", "x", path)
                assert stranger.request(method, url, json={}).status_code == 401, (method, path)
                checked += 1
    assert checked >= 20
    assert refused_socket(stranger)


def test_revoked_device_loses_access_and_its_live_connection(host):
    phone = host.stranger()
    device = host.pair(phone, "Phone")
    cid, image = host.conversation()
    assert phone.get(f"/api/images/{image}/file").status_code == 200
    with phone.websocket_connect(EVENTS) as ws:
        assert ws.receive_json()["type"] == "ready"
        assert host.client.delete(f"/api/devices/{device['id']}").status_code == 204
        with pytest.raises(WebSocketDisconnect):
            while True:
                ws.receive_json()
    assert phone.get(f"/api/images/{image}/file").status_code == 401
    assert [d["name"] for d in host.client.get("/api/devices").json()] == ["Mac"]


def test_pairing_code_works_once_expires_and_is_rate_limited(host):
    phone = host.stranger()
    code = host.client.post("/api/devices/code").json()["code"]
    written = f"{code[:4]}-{code[4:]}".lower()
    assert phone.post("/api/pair", json={"code": written, "name": "A"}).status_code == 200
    assert phone.post("/api/pair", json={"code": code, "name": "B"}).status_code == 400
    late = host.client.post("/api/devices/code").json()["code"]
    with host.sessions.begin() as db:
        db.execute(update(PairingCode).values(expires_at=0))
    assert phone.post("/api/pair", json={"code": late, "name": "C"}).status_code == 400
    strangers = [phone.post("/api/pair", json={"code": "WRONGXYZ", "name": "D"}).status_code
                 for _ in range(15)]
    assert set(strangers) == {400}  # no code is waiting, so these cannot lock the owner out
    host.client.post("/api/devices/code")
    results = [phone.post("/api/pair", json={"code": "WRONGXYZ", "name": "D"}).status_code
               for _ in range(12)]
    assert results[-1] == 429


def test_cross_site_and_unknown_hosts_are_refused(host):
    evil = {"Origin": "https://evil.example"}
    assert host.client.post("/api/conversations", headers=evil).status_code == 403
    assert host.client.post(
        "/api/conversations", headers={"Origin": "http://localhost"}).status_code == 201
    assert host.client.get("/api/me", headers={"Host": "evil.example"}).status_code == 403
    assert refused_socket(host.client, headers=evil)


def test_session_cookie_is_protected(host):
    code = host.client.post("/api/devices/code").json()["code"]
    cookie = host.stranger().post(
        "/api/pair", json={"code": code, "name": "A"}).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


@pytest.mark.parametrize(("content", "status"), [
    (b"not an image", 422), (b"", 422), (picture()[:-40], 422), (picture("GIF"), 422),
    (picture(size=(2000, 1000)), 422), (picture(size=(20, 500)), 422), (bytes(300_000), 413)])
def test_bad_uploads_are_refused_and_leave_nothing(host, content, status):
    cid = host.client.post("/api/conversations").json()["id"]
    response = host.client.post(f"/api/conversations/{cid}/images", content=content)
    assert response.status_code == status and response.json()["detail"]
    assert not list(host.app.state.worker.store.incoming.iterdir())
    assert host.client.get(f"/api/conversations/{cid}").json()["images"] == []


def test_upload_keeps_exact_bytes_and_reports_upright_size(host):
    exif = Image.Exif()
    exif[0x0112] = 6  # stored sideways, as phones do
    data = picture("JPEG", (200, 100), exif=exif)
    cid = host.client.post("/api/conversations").json()["id"]
    name = "..%2F..%2Fescape.jpg"
    image = host.client.post(f"/api/conversations/{cid}/images?filename={name}",
                             content=data).json()
    assert (image["width"], image["height"], image["format"]) == (100, 200, "jpg")
    served = host.client.get(f"/api/images/{image['id']}/file?download=true")
    assert served.content == data and "escape" not in served.headers["content-disposition"]
    thumb = Image.open(io.BytesIO(host.client.get(f"/api/images/{image['id']}/thumb").content))
    assert thumb.height > thumb.width


def test_deleting_an_image_keeps_other_versions(host):
    cid, original = host.conversation()
    host.wait(host.submit(cid, original)["id"], "completed")
    v1 = host.client.get(f"/api/conversations/{cid}").json()["active_image_id"]
    assert host.client.delete(f"/api/images/{v1}").status_code == 204
    assert host.client.get(f"/api/images/{v1}/file").status_code == 410
    assert host.client.get(f"/api/conversations/{cid}").json()["active_image_id"] == original
    assert host.client.get(f"/api/images/{original}/file").status_code == 200
    body = {"client_key": "k" * 16, "source_image_id": v1, "prompt": "ok"}
    assert host.client.post(f"/api/conversations/{cid}/jobs", json=body).status_code == 422


def test_deleting_a_conversation_removes_its_files(host):
    cid, original = host.conversation()
    other_cid, other = host.conversation()
    job = host.submit(cid, original, "slow")["id"]
    assert host.client.delete(f"/api/conversations/{cid}").status_code == 409
    host.client.post(f"/api/jobs/{job}/cancel")
    host.wait(job, "cancelled")
    host.wait(host.submit(cid, original)["id"], "completed")
    assert host.client.delete(f"/api/conversations/{cid}").status_code == 204
    left = [p.name for p in host.app.state.worker.store.root.rglob("*") if p.is_file()]
    assert len(left) == 2 and all(other in name for name in left)


def test_image_from_another_conversation_cannot_be_a_source(host):
    cid, _ = host.conversation()
    _, foreign = host.conversation()
    body = {"client_key": "k" * 16, "source_image_id": foreign, "prompt": "ok"}
    assert host.client.post(f"/api/conversations/{cid}/jobs", json=body).status_code == 422


def test_search_title_and_settings(host):
    cid, source = host.conversation()
    host.submit(cid, source, "Change the shirt to 100% linen")
    assert host.client.get("/api/conversations?q=LINEN").json()[0]["id"] == cid
    assert host.client.get("/api/conversations?q=100%25").json()[0]["title"].startswith("Change")
    assert host.client.get("/api/conversations?q=9%25").json() == []
    assert host.client.get("/api/settings").json()["default_profile"] == "detail"
    changed = host.client.patch("/api/settings", json={"default_profile": "fast"})
    assert changed.json()["default_profile"] == "fast"
    assert host.client.patch("/api/settings", json={"idle_unload_minutes": 0}).status_code == 422
    assert host.client.patch("/api/settings", json={"nope": 1}).status_code == 422


def test_live_updates_report_real_progress(host):
    cid, source = host.conversation()
    with host.client.websocket_connect(EVENTS) as ws:
        assert ws.receive_json()["type"] == "ready"
        job = host.submit(cid, source)["id"]
        seen = []
        while not seen or seen[-1].get("status") != "completed":
            event = ws.receive_json()
            if event.get("id") == job:
                seen.append(event)
    assert any(e.get("step") == 3 and e.get("total_steps") == 3 for e in seen)


def test_preservation_guidance_only_covers_what_was_not_asked():
    assert build_prompt(" Make it blue. ", "off") == "Make it blue."
    assert "does not mention" in build_prompt("Make it blue.", "standard")
    assert "identity" in build_prompt("Make it blue.", "strong")


def test_migrations_match_the_models(host):
    with host.db_engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []


REMOTE = "mac.example.ts.net"


def test_remote_requests_are_refused_until_access_is_turned_on(host):
    via_proxy = {"X-Forwarded-For": "100.64.0.2"}
    named = {"Host": REMOTE, "X-Forwarded-For": "100.64.0.2"}
    client = host.client
    assert client.get("/api/me", headers=via_proxy).status_code == 403
    assert client.get("/api/me", headers=named).status_code == 403
    assert client.patch("/api/settings", json={"remote_access": True}).status_code == 422
    assert client.patch("/api/settings", json={"remote_host": "https://x"}).status_code == 422
    on = {"remote_access": True, "remote_host": REMOTE}
    assert client.patch("/api/settings", json=on).status_code == 200
    assert client.get("/api/me", headers=named).status_code == 200
    assert client.get("/api/me", headers=via_proxy).status_code == 403  # wrong host name
    assert host.stranger().get("/api/me", headers=named).status_code == 401  # still needs pairing
    with client.websocket_connect(EVENTS, headers=named) as ws:
        assert ws.receive_json()["type"] == "ready"
        client.patch("/api/settings", json={"remote_access": False})
        with pytest.raises(WebSocketDisconnect):
            while True:
                ws.receive_json()
    assert client.get("/api/me", headers=named).status_code == 403
    assert client.get("/api/me").status_code == 200


def test_images_are_never_cached(host):
    _, image = host.conversation()
    for kind in ("file", "thumb"):
        response = host.client.get(f"/api/images/{image}/{kind}")
        assert response.headers["cache-control"] == "no-store"


def test_upload_retry_and_damage(host):
    cid = host.client.post("/api/conversations").json()["id"]
    data, url = picture(), f"/api/conversations/{cid}/images?key={'u' * 16}"
    good = hashlib.sha256(data).hexdigest()
    assert host.client.post(f"{url}&sha256={'0' * 64}", content=data).status_code == 400
    ids = {host.client.post(f"{url}&sha256={good}", content=data).json()["id"] for _ in range(2)}
    assert len(ids) == 1
    assert len(host.client.get(f"/api/conversations/{cid}").json()["images"]) == 1


def test_quiet_connection_gets_a_heartbeat(host, monkeypatch):
    monkeypatch.setattr("veyra.app.HEARTBEAT", 0.05)
    with host.client.websocket_connect(EVENTS) as ws:
        assert [ws.receive_json()["type"] for _ in range(3)] == ["ready", "ping", "ping"]


def test_job_records_what_produced_it(host):
    cid, source = host.conversation()
    job = host.wait(host.submit(cid, source)["id"], "completed")
    assert job["runtime"]["models"] == ["real.safetensors"] and job["runtime"]["workflow"]
