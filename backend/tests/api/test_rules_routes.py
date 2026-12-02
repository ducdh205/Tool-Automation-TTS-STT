import sqlite3

from fastapi.testclient import TestClient

from backend.tests.api.test_routes import (  # noqa: F401  (client fixture)
    EchoStt, client, create_set, export_set_zip, import_set_zip, verify_all, wait_job_end,
)
from backend.tests.pipeline.test_block1 import FakeTts
from tts_stt_tool.api.app import create_app
from tts_stt_tool.config import Settings

LONG = "Đồng bộ nhiệt độ tất cả các vùng"


def items(client, set_id):
    return client.get(f"/api/audio-sets/{set_id}/items").json()


def long_row(client, set_id):
    return next(i for i in items(client, set_id) if i["text_tts"] == LONG)


def heard(tmp_path, item_id, ref_text, status="Audio không đạt", r2_status="Audio không đạt"):
    """Pretend the STT heard ``ref_text`` for this row (scores written by hand)."""
    with sqlite3.connect(tmp_path / "tool.db") as db:
        db.execute("UPDATE items SET ref_text=?, status=?, r2_status=? WHERE id=?",
                   (ref_text, status, r2_status, item_id))


def test_get_rules_seeded(client):
    r = client.get("/api/rules")
    assert r.status_code == 200
    assert r.json()["equivalents"]["nha"] == "nhé"
    assert r.json()["ignore"] == []


def test_put_rules_rescores_round2(client, tmp_path):
    set_id = create_set(client, tmp_path)
    verify_all(client, set_id)
    row = long_row(client, set_id)
    heard(tmp_path, row["id"], LONG + " ạ")
    r = client.put("/api/rules", json={"equivalents": {"nha": "nhé"}, "ignore": ["Ạ"]})
    assert r.status_code == 200, r.text
    assert r.json() == {"rules": {"equivalents": {"nha": "nhé"}, "ignore": ["ạ"]}, "changed": 1}
    after = long_row(client, set_id)
    assert after["r2_status"] == "Đạt" and after["status"] == "Audio không đạt"
    assert client.get("/api/rules").json()["ignore"] == ["ạ"]


def test_put_rules_422_lists_errors(client):
    r = client.put("/api/rules", json={"equivalents": {"a": "a"}, "ignore": []})
    assert r.status_code == 422
    assert r.json()["detail"]["errors"]
    assert client.get("/api/rules").json()["equivalents"]["nha"] == "nhé"  # nothing saved


def test_put_rules_and_threshold_409_while_block1_job(tmp_path):
    class SlowStt:
        async def transcribe(self, audio, sr):
            import asyncio
            await asyncio.sleep(0.5)
            return "x"

    app = create_app(Settings(data_dir=tmp_path), tts=FakeTts(), stt=SlowStt(), manage_wyoming=False)
    with TestClient(app) as c:
        set_id = create_set(c, tmp_path)
        assert c.post(f"/api/audio-sets/{set_id}/generate").status_code == 200
        wait_job_end(c)
        assert c.post(f"/api/audio-sets/{set_id}/verify").status_code == 200
        assert c.put("/api/rules", json={"equivalents": {}, "ignore": []}).status_code == 409
        s = c.get("/api/settings").json()
        assert c.put("/api/settings", json={**s, "wer_threshold": 0.3}).status_code == 409
        assert c.get("/api/settings").json()["wer_threshold"] == s["wer_threshold"]
        assert c.put("/api/settings", json=s).status_code == 200  # same threshold: other settings still save
        job = c.get("/api/jobs").json()[0]
        c.post(f"/api/jobs/{job['id']}/cancel")
        wait_job_end(c)


def test_step2_round_switch_and_gate_message(client, tmp_path):
    set_id = create_set(client, tmp_path)
    verify_all(client, set_id)
    with sqlite3.connect(tmp_path / "tool.db") as db:
        db.execute("UPDATE items SET status='Audio không đạt' WHERE status='Đạt'")
    r = client.put(f"/api/audio-sets/{set_id}/step2-round", json={"round": 1})
    assert r.status_code == 200 and r.json()["step2_round"] == 1
    assert next(s for s in client.get("/api/audio-sets").json() if s["id"] == set_id)["step2_round"] == 1
    r = client.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "x", "profile": "Vita Work (dev)"})
    assert r.status_code == 422 and "Round 1" in r.json()["detail"]
    assert client.put(f"/api/audio-sets/{set_id}/step2-round", json={"round": 3}).status_code == 422
    assert client.put("/api/audio-sets/9999/step2-round", json={"round": 2}).status_code == 404


def test_threshold_change_rescores_both_rounds(client, tmp_path):
    set_id = create_set(client, tmp_path)
    verify_all(client, set_id)
    row = long_row(client, set_id)
    heard(tmp_path, row["id"], LONG.replace("vùng", "dùng"))
    s = client.get("/api/settings").json()
    assert client.put("/api/settings", json={**s, "wer_threshold": 0.5}).status_code == 200
    after = long_row(client, set_id)
    assert after["status"] == "Đạt" and after["r2_status"] == "Đạt"


def test_import_zip_rescores(client, tmp_path):
    set_id = create_set(client, tmp_path)
    verify_all(client, set_id)
    row = long_row(client, set_id)
    heard(tmp_path, row["id"], LONG + " ạ", status="Đạt", r2_status=None)  # scored before Round 2 existed
    data = export_set_zip(client, set_id)
    assert client.put("/api/rules", json={"equivalents": {}, "ignore": ["ạ"]}).status_code == 200
    new_id = import_set_zip(client, data).json()["id"]
    after = long_row(client, new_id)
    assert after["status"] == "Audio không đạt" and after["r2_status"] == "Đạt"


def test_broken_rules_file_reported_and_fixable(client, tmp_path):
    (tmp_path / "rules.json").write_text("{ broken", encoding="utf-8")
    r = client.get("/api/rules").json()
    assert r["equivalents"]["nha"] == "nhé"  # defaults in use
    assert "rules.json lỗi" in r["error"]
    set_id = create_set(client, tmp_path)
    verify_all(client, set_id)  # verify still runs
    assert {i["status"] for i in items(client, set_id)} <= {"Đạt", "Không áp dụng"}
    s = client.get("/api/settings").json()
    assert client.put("/api/settings", json={**s, "wer_threshold": 0.2}).status_code == 200
    assert client.put("/api/rules", json={"equivalents": {}, "ignore": ["ạ"]}).status_code == 200
    assert "error" not in client.get("/api/rules").json()


def test_failed_rescore_keeps_the_old_rules_file(client, tmp_path, monkeypatch):
    import tts_stt_tool.api.routes as routes

    def boom(*a, **k):
        raise RuntimeError("db locked")

    monkeypatch.setattr(routes, "rescore", boom)
    r = client.put("/api/rules", json={"equivalents": {}, "ignore": ["ạ"]})
    assert r.status_code == 500 and "chưa đổi" in r.json()["detail"]
    assert client.get("/api/rules").json()["equivalents"]["nha"] == "nhé"


def test_sets_carry_round2_counts(client, tmp_path):
    set_id = create_set(client, tmp_path)
    verify_all(client, set_id)
    s = next(x for x in client.get("/api/audio-sets").json() if x["id"] == set_id)
    assert s["summary_r2"].get("Đạt", 0) == sum(1 for i in items(client, set_id) if i["r2_status"] == "Đạt")
