import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.tests.api.test_routes import EchoStt, create_set, wait_job_end
from backend.tests.helpers import make_jwt
from backend.tests.pipeline.test_block1 import FakeTts
from backend.tests.tts.test_vbee_engine import wav_bytes
from tts_stt_tool.api.app import create_app
from tts_stt_tool.config import Settings
from tts_stt_tool.stt.vbee_stt import VbeeStt
from tts_stt_tool.tts.vbee_engine import VbeeTts

TOKEN = make_jwt(exp=1900000000)


class FakeVbee:
    """Vbee over httpx.MockTransport: voices, async TTS and sync STT, with a switch for bad credentials."""

    def __init__(self):
        self.good_token = TOKEN
        self.requests: list[httpx.Request] = []
        self.webhook_ok = True

    def __call__(self, r: httpx.Request) -> httpx.Response:
        self.requests.append(r)
        path = f"{r.url.host}{r.url.path}"
        if path.startswith("cdn."):
            return httpx.Response(200, content=wav_bytes())
        if r.headers.get("authorization") != f"Bearer {self.good_token}":
            return httpx.Response(401, json={"error": {"code": "UNAUTHORIZED", "message": "Unauthorized"}})
        if path == "vbee.vn/api/public/v1/voices":
            return httpx.Response(200, json={"status": 1, "result": {"pagination": {"has_next_page": False}, "voices": [
                {"code": "hn_female_ngochuyen_full_48k-fhg", "name": "HN - Ngọc Huyền", "demo": "https://cdn.vbee/d1.mp3",
                 "credit_factor": 1},
                {"code": "hue_female_huonggiang_full_48k-fhg", "name": "Huế - Hương Giang", "credit_factor": 2}]}})
        if path == "api.vbee.vn/v1/tts":
            if not self.webhook_ok and b'"async"' in r.content:
                return httpx.Response(400, json={"error": {"code": "BAD_REQUEST", "message": "webhookUrl is invalid"}})
            if b'"sync"' in r.content:
                return httpx.Response(200, content=wav_bytes(), headers={"content-type": "audio/wav"})
            return httpx.Response(200, json={"requestId": "R", "status": "PROCESSING"})
        if path == "api.vbee.vn/v1/tts/requests/R":
            return httpx.Response(200, json={"requestId": "R", "status": "COMPLETED", "audioLink": "https://cdn.vbee/a.wav"})
        if path == "api.vbee.vn/v1/stt":
            return httpx.Response(200, json={"transcriptId": "T", "status": "COMPLETED", "transcript": "bật điều hòa"})
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": path}})


@pytest.fixture
def vbee():
    return FakeVbee()


@pytest.fixture
def client(tmp_path, vbee):
    tts = FakeTts()
    app = create_app(Settings(data_dir=tmp_path), tts=tts, stt=EchoStt(tts), manage_wyoming=False,
                     vbee_transport=httpx.MockTransport(vbee))
    with TestClient(app) as c:
        yield c


def ctx(client):
    return client.app.state.ctx


def connect(client, token=TOKEN):
    """Save the credentials (and a Bắc voice, which generating with Vbee needs)."""
    r = client.post("/api/vbee/test", json={"app_id": "app", "token": token})
    if r.json().get("ok"):
        ctx(client).settings.vbee_voice = "hn_female_ngochuyen_full_48k-fhg"
    return r


def test_vbee_test_saves_only_on_success(client):
    bad = connect(client, token="wrong.token.x")
    assert bad.status_code == 200 and bad.json()["ok"] is False
    assert bad.json()["message"].startswith("Token/App-Id Vbee không hợp lệ hoặc đã hết hạn")
    assert ctx(client).settings.vbee_token == "" and ctx(client).settings.vbee_app_id == ""
    good = connect(client).json()
    assert good == {"ok": True, "message": "Đã kết nối Vbee", "token_exp": 1900000000}
    assert ctx(client).settings.vbee_token == TOKEN and ctx(client).settings.vbee_app_id == "app"
    assert client.get("/api/health").json()["vbee"]["ok"] is True


def test_vbee_test_reuses_saved_token_when_blank(client):
    connect(client)
    r = client.post("/api/vbee/test", json={"app_id": "app"}).json()
    assert r["ok"] is True


def test_vbee_test_needs_credentials(client):
    r = client.post("/api/vbee/test", json={}).json()
    assert r["ok"] is False and r["message"] == "Nhập App-Id và Token Vbee"


def test_switch_providers_swaps_engines_and_clears_voices(client):
    connect(client)
    client.get("/api/voices")
    r = client.put("/api/providers", json={"tts": "vbee", "stt": "vbee"})
    assert r.status_code == 200 and r.json()["tts_provider"] == "vbee" and "vbee_token" not in r.json()
    assert isinstance(ctx(client).tts, VbeeTts) and isinstance(ctx(client).stt, VbeeStt)
    voices = client.get("/api/voices").json()
    assert [(v["id"], v["region"], v["credit_factor"]) for v in voices] == [
        ("hn_female_ngochuyen_full_48k-fhg", "Bắc", 1), ("hue_female_huonggiang_full_48k-fhg", "Trung", 2)]
    assert voices[0]["demo"] == "https://cdn.vbee/d1.mp3"
    old = ctx(client).tts
    client.put("/api/providers", json={"tts": "vieneu", "stt": "wyoming"})
    assert isinstance(ctx(client).tts, FakeTts) and isinstance(ctx(client).stt, EchoStt)
    client.put("/api/providers", json={"tts": "vbee", "stt": "wyoming"})
    assert ctx(client).tts is old  # engines are kept, not rebuilt


def test_provider_choice_survives_restart(tmp_path, vbee):
    s = Settings(data_dir=tmp_path, tts_provider="vbee", stt_provider="vbee", vbee_app_id="app", vbee_token=TOKEN)
    app = create_app(s, manage_wyoming=False, vbee_transport=httpx.MockTransport(vbee))
    with TestClient(app) as c:
        assert isinstance(c.app.state.ctx.tts, VbeeTts) and isinstance(c.app.state.ctx.stt, VbeeStt)
        h = c.get("/api/health").json()
        assert h["tts_provider"] == "vbee" and h["stt_provider"] == "vbee"


def test_providers_validated(client):
    assert client.put("/api/providers", json={"tts": "google", "stt": "vbee"}).status_code == 422


def test_switch_blocked_while_job_runs(client, tmp_path):
    set_id = create_set(client, tmp_path)
    gate = threading.Event()
    tts = ctx(client).tts
    original = tts.synthesize
    tts.synthesize = lambda *a, **k: (gate.wait(5), original(*a, **k))[1]
    assert client.post(f"/api/audio-sets/{set_id}/generate").status_code == 200
    r = client.put("/api/providers", json={"tts": "vbee", "stt": "wyoming"})
    gate.set()
    wait_job_end(client)
    assert r.status_code == 409 and r.json()["detail"] == "Đang có tác vụ chạy, đợi xong rồi đổi"


def test_voices_409_when_vbee_not_connected(client):
    client.put("/api/providers", json={"tts": "vbee", "stt": "wyoming"})
    r = client.get("/api/voices")
    assert r.status_code == 409 and r.json()["detail"] == "Chưa kết nối Vbee"


def test_generate_and_verify_need_vbee_connected(client, tmp_path):
    set_id = create_set(client, tmp_path)
    client.put("/api/providers", json={"tts": "vbee", "stt": "vbee"})
    assert client.post(f"/api/audio-sets/{set_id}/generate").json()["detail"] == "Chưa kết nối Vbee"


def test_vbee_generate_and_verify_end_to_end(client, tmp_path):
    set_id = create_set(client, tmp_path)
    connect(client)
    client.put("/api/providers", json={"tts": "vbee", "stt": "vbee"})
    assert client.post(f"/api/audio-sets/{set_id}/generate").status_code == 200
    wait_job_end(client)
    items = client.get(f"/api/audio-sets/{set_id}/items").json()
    assert all(i["audio_path"] for i in items if i["status"] != "Không áp dụng")
    assert client.post(f"/api/audio-sets/{set_id}/verify").status_code == 200
    wait_job_end(client)
    items = client.get(f"/api/audio-sets/{set_id}/items").json()
    assert any(i["ref_text"] == "bật điều hòa" for i in items)


def test_health_reports_providers_and_sync_fallback(client, vbee):
    connect(client)
    client.put("/api/providers", json={"tts": "vbee", "stt": "wyoming"})
    h = client.get("/api/health").json()
    assert h["tts_provider"] == "vbee" and h["stt_provider"] == "wyoming"
    assert h["vbee"] == {"ok": True, "message": "Đã kết nối Vbee", "token_exp": 1900000000, "has_central": True}
    vbee.webhook_ok = False
    ctx(client).tts.synthesize("xin chào", "hn_female_ngochuyen_full_48k-fhg", 0)
    assert client.get("/api/health").json()["vbee"]["has_central"] is False
    assert [v["id"] for v in client.get("/api/voices").json()] == ["hn_female_ngochuyen_full_48k-fhg"]


def test_tts_device_and_cuda_install_409_when_vbee(client):
    client.put("/api/providers", json={"tts": "vbee", "stt": "wyoming"})
    msg = "Vbee sinh audio trên máy chủ Vbee, không dùng CPU/GPU của máy này"
    r = client.put("/api/tts/device", json={"device": "cpu"})
    assert r.status_code == 409 and r.json()["detail"] == msg
    r = client.post("/api/tts/install-cuda")
    assert r.status_code == 409 and r.json()["detail"] == msg


def test_token_never_sent_to_audio_host(client, vbee, tmp_path):
    set_id = create_set(client, tmp_path)
    connect(client)
    client.put("/api/providers", json={"tts": "vbee", "stt": "wyoming"})
    client.post(f"/api/audio-sets/{set_id}/generate")
    wait_job_end(client)
    cdn = [r for r in vbee.requests if r.url.host.startswith("cdn.")]
    assert cdn and all("authorization" not in r.headers for r in cdn)



def test_lock_set_on_first_generate_and_409_on_other_provider(client, tmp_path):
    set_id = create_set(client, tmp_path)
    items = client.get(f"/api/audio-sets/{set_id}/items").json()
    some = [i["id"] for i in items if i["status"] == "Chờ"][:2]
    assert client.post(f"/api/audio-sets/{set_id}/generate", json={"item_ids": some}).status_code == 200
    wait_job_end(client)
    connect(client)
    client.put("/api/providers", json={"tts": "vbee", "stt": "wyoming"})
    msg = "Bộ này sinh bằng VieNeu — chuyển TTS về VieNeu để sinh tiếp, hoặc tạo bộ mới"
    for action in ("generate", "regenerate"):
        r = client.post(f"/api/audio-sets/{set_id}/{action}")
        assert r.status_code == 409 and r.json()["detail"] == msg
    s = next(s for s in client.get("/api/audio-sets").json() if s["id"] == set_id)
    assert s["tts_provider"] == "vieneu"


def test_vbee_set_locks_to_vbee_and_unlocks_after_reset(client, tmp_path):
    set_id = create_set(client, tmp_path)
    connect(client)
    client.put("/api/providers", json={"tts": "vbee", "stt": "wyoming"})
    client.post(f"/api/audio-sets/{set_id}/generate")
    wait_job_end(client)
    s = next(s for s in client.get("/api/audio-sets").json() if s["id"] == set_id)
    assert s["tts_provider"] == "vbee"
    assert s["voice_names"] is None or isinstance(s["voice_names"], dict)
    client.put("/api/providers", json={"tts": "vieneu", "stt": "wyoming"})
    r = client.post(f"/api/audio-sets/{set_id}/regenerate")
    assert r.status_code == 409 and "Bộ này sinh bằng Vbee" in r.json()["detail"]
    assert client.delete("/api/progress").status_code == 200
    assert client.post(f"/api/audio-sets/{set_id}/generate").status_code == 200
    wait_job_end(client)
    s = next(s for s in client.get("/api/audio-sets").json() if s["id"] == set_id)
    assert s["tts_provider"] == "vieneu"



def test_generate_without_vbee_voices_uses_the_defaults(client, tmp_path):
    """"Mặc định": no Vbee voice picked, the job picks one per region from Vbee's list."""
    set_id = create_set(client, tmp_path)
    connect(client)
    client.put("/api/providers", json={"tts": "vbee", "stt": "wyoming"})
    ctx(client).settings.vbee_voice = None
    assert client.post(f"/api/audio-sets/{set_id}/generate").status_code == 200
    wait_job_end(client)
    s = next(s for s in client.get("/api/audio-sets").json() if s["id"] == set_id)
    assert (s["voice"], s["voice_trung"]) == ("hn_female_ngochuyen_full_48k-fhg", "hue_female_huonggiang_full_48k-fhg")


def test_vbee_region_voice_can_be_cleared(client):
    """Review I3: null clears a Vbee region voice; an omitted field keeps it."""
    ctx(client).settings.vbee_voice_trung = "hue_b"
    s = client.get("/api/settings").json()
    assert client.put("/api/settings", json={**s, "vbee_voice_trung": None}).status_code == 200
    assert ctx(client).settings.vbee_voice_trung is None
