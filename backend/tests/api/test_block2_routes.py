import io
import sqlite3
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from backend.tests.api.test_routes import EchoStt, create_set, verify_all, wait_job_end
from backend.tests.pipeline.fake_app import FakeApp
from backend.tests.pipeline.test_block2_one import no_sleep  # noqa: F401  (fake app helpers)
from backend.tests.pipeline.test_block1 import FakeTts
from tts_stt_tool.api.app import create_app
from tts_stt_tool.config import Settings

FIX = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    import tts_stt_tool.pipeline.block2 as b2

    monkeypatch.setattr(b2, "POLL_S", 0.001)
    fake = FakeApp()
    fake.pre = 0

    async def factory(serial):
        return fake

    tts = FakeTts()
    settings = Settings(data_dir=tmp_path)
    app = create_app(settings, tts=tts, stt=EchoStt(tts), manage_wyoming=False, device_factory=factory, player=fake)
    with TestClient(app) as c:
        yield c, app, fake, tmp_path


def fast_profile(c):
    p = next(x for x in c.get("/api/profiles").json() if x["name"] == "Vita Work (dev)")
    p.update(pre_delay_s=0, post_delay_s=0, listen_timeout_s=0.1, result_timeout_s=0.1)
    assert c.put(f"/api/profiles/{p['name']}", json=p).status_code == 200
    return p["name"]


def verified_set(c, tmp_path):
    set_id = create_set(c, tmp_path)
    verify_all(c, set_id)
    return set_id


def test_profiles_list_and_validation(ctx):
    c, *_ = ctx
    names = [p["name"] for p in c.get("/api/profiles").json()]
    assert "Vita Work (dev)" in names
    bad = c.get("/api/profiles").json()[0] | {"pre_delay_s": -1}
    assert c.put(f"/api/profiles/{bad['name']}", json=bad).status_code == 422


def test_app_run_end_to_end(ctx):
    c, app, fake, tmp_path = ctx
    name = fast_profile(c)
    set_id = verified_set(c, tmp_path)
    r = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "profile": name})
    assert r.status_code == 200, r.text
    run_id = r.json()["id"]
    wait_job_end(c)
    results = c.get(f"/api/app-runs/{run_id}/results").json()
    assert len(results) == 2
    assert [(x["status"], x["app_text"], x["error"]) for x in results] == [("Sai", fake.transcript, None)] * 2
    assert {x["status"] for x in results} == {"Sai"}
    runs = c.get(f"/api/audio-sets/{set_id}/app-runs").json()
    assert runs[0]["id"] == run_id and runs[0]["summary"] == {"Sai": 2}
    assert c.post(f"/api/app-runs/{run_id}/resume").status_code == 200
    wait_job_end(c)


def test_app_run_needs_generated_audio(ctx):
    c, _, _, tmp_path = ctx
    set_id = create_set(c, tmp_path)  # block 1 not run: no audio
    r = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "profile": "Vita Work (dev)"})
    assert r.status_code == 422


def test_app_run_needs_approved_audio(ctx):
    c, _, _, tmp_path = ctx
    name = fast_profile(c)
    set_id = create_set(c, tmp_path)
    assert c.post(f"/api/audio-sets/{set_id}/generate").status_code == 200
    wait_job_end(c)  # audio generated, not verified yet
    runs_before = len(c.get(f"/api/audio-sets/{set_id}/app-runs").json())
    r = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "profile": name})
    assert r.status_code == 422
    assert r.json()["detail"] == ("Chưa có câu nào qua Bước 1 ở Round 2 (Đạt hoặc human check Đúng)"
                                  " — verify, đổi round hoặc human check ở Bước 1 trước")
    assert len(c.get(f"/api/audio-sets/{set_id}/app-runs").json()) == runs_before


def test_unknown_profile_and_run(ctx):
    c, _, _, tmp_path = ctx
    set_id = verified_set(c, tmp_path)
    assert c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "S", "profile": "nope"}).status_code == 404
    assert c.get("/api/app-runs/999/results").status_code == 404


def test_node_at(ctx, monkeypatch):
    c, app, *_ = ctx

    async def dump(serial):
        return (FIX / "ui_home.xml").read_text(encoding="utf-8")

    monkeypatch.setattr(app.state.ctx.adb, "dump_ui", dump)
    r = c.get("/api/device/SER/node-at", params={"x": 360, "y": 1471})
    assert r.status_code == 200
    assert r.json()["label"] == "Nói để tạo việc"


def test_manual_input_and_pin_blocked_while_job_uses_the_phone(ctx):
    """Review2 #4: user taps / pin-mode dumps must not interfere with a running block 2 job."""
    import time

    c, app, fake, tmp_path = ctx
    fake.transcript = None  # nothing heard -> the job polls until result_timeout_s
    name = fast_profile(c)
    p = next(x for x in c.get("/api/profiles").json() if x["name"] == name) | {"result_timeout_s": 3}
    c.put(f"/api/profiles/{name}", json=p)
    set_id = verified_set(c, tmp_path)
    c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "profile": name})
    time.sleep(0.3)
    assert c.post("/api/device/SER/input", json={"action": "tap", "x": 1, "y": 1}).status_code == 409
    assert c.get("/api/device/SER/node-at", params={"x": 1, "y": 1}).status_code == 409
    assert c.get("/api/device").json()["busy"] == ["SER"]
    wait_job_end(c, timeout=30)
    assert c.get("/api/device").json()["busy"] == []


def test_block1_runs_beside_block2(ctx):
    """Generate/verify never wait for an app test; only "Sinh lại" on the tested set does."""
    import time

    c, app, fake, tmp_path = ctx
    fake.transcript = None  # nothing heard -> the job polls until result_timeout_s
    name = fast_profile(c)
    p = next(x for x in c.get("/api/profiles").json() if x["name"] == name) | {"result_timeout_s": 3}
    c.put(f"/api/profiles/{name}", json=p)
    set_a = verified_set(c, tmp_path)
    set_b = create_set(c, tmp_path)
    assert c.post(f"/api/audio-sets/{set_a}/app-runs", json={"serial": "SER", "profile": name}).status_code == 200
    time.sleep(0.2)

    r = c.post(f"/api/audio-sets/{set_a}/regenerate", json={"item_ids": None})
    assert r.status_code == 409 and "cùng bộ audio" in r.json()["detail"]
    assert c.post(f"/api/audio-sets/{set_a}/verify").status_code == 422  # free; nothing left to verify
    assert c.post(f"/api/audio-sets/{set_b}/app-runs", json={"serial": "SER", "profile": name}).status_code == 409

    assert c.post(f"/api/audio-sets/{set_b}/generate").status_code == 200
    lanes = {j["lane"]: j["set_id"] for j in c.get("/api/jobs").json()}
    assert lanes.get("block2") == set_a
    assert c.get("/api/health").json()["jobs"]
    for j in c.get("/api/jobs").json():
        c.post(f"/api/jobs/{j['id']}/cancel")
    wait_job_end(c, timeout=30)
    assert c.get("/api/jobs").json() == []


def test_app_run_on_selected_items_saves_shots(ctx):
    c, app, fake, tmp_path = ctx
    name = fast_profile(c)
    set_id = verified_set(c, tmp_path)
    items = c.get(f"/api/audio-sets/{set_id}/items").json()
    passed = [i["id"] for i in items if i["status"] == "Đạt"]
    r = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "profile": name, "item_ids": passed[:1]})
    assert r.status_code == 200, r.text
    run_id = r.json()["id"]
    wait_job_end(c)
    results = c.get(f"/api/app-runs/{run_id}/results").json()
    assert [x["item_id"] for x in results] == passed[:1]
    assert results[0]["status"] == "Sai"  # the fake app hears its own transcript
    shot = Path(results[0]["screenshot_path"])
    assert shot.is_file() and shot.parent == app.state.ctx.run_dir(run_id).resolve()


def test_app_run_selection_without_audio_is_422(ctx):
    c, _, _, tmp_path = ctx
    name = fast_profile(c)
    set_id = verified_set(c, tmp_path)
    skipped = [i["id"] for i in c.get(f"/api/audio-sets/{set_id}/items").json() if not i["audio_path"]]
    assert skipped
    runs_before = len(c.get(f"/api/audio-sets/{set_id}/app-runs").json())
    r = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "profile": name, "item_ids": skipped})
    assert r.status_code == 422 and r.json()["detail"] == "Không có câu nào đã qua Bước 1 trong các case đã chọn"
    assert len(c.get(f"/api/audio-sets/{set_id}/app-runs").json()) == runs_before


def finished_run(c, tmp_path):
    name = fast_profile(c)
    set_id = verified_set(c, tmp_path)
    run_id = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "profile": name}).json()["id"]
    wait_job_end(c)
    return set_id, run_id


def test_form_report_endpoint(ctx):
    c, _, _, tmp_path = ctx
    _, run_id = finished_run(c, tmp_path)
    r = c.post(f"/api/app-runs/{run_id}/form-report")
    assert r.status_code == 200, r.text
    assert "spreadsheetml" in r.headers["content-type"]
    assert "KetQua_" in r.headers["content-disposition"]
    assert f"Phien{run_id}_Android_SER.xlsx" in r.headers["content-disposition"]
    assert openpyxl.load_workbook(io.BytesIO(r.content)).sheetnames[0] == "Tổng hợp phiên"
    assert c.post("/api/app-runs/999/form-report").status_code == 404


def test_export_zip_endpoint(ctx):
    import io
    import zipfile

    c, app, _, tmp_path = ctx
    _, run_id = finished_run(c, tmp_path)
    r = c.post(f"/api/app-runs/{run_id}/export-zip", json={"audio": "selected"})
    assert r.status_code == 422 and r.json()["detail"] == "Chưa chọn case nào"
    r = c.post(f"/api/app-runs/{run_id}/export-zip", json={})
    assert r.status_code == 200, r.text
    url = r.json()["download_url"]
    assert url.startswith("/api/exports/")
    got = c.get(url)  # a plain GET: the browser streams it to disk instead of holding a blob
    assert got.status_code == 200 and got.headers["content-type"] == "application/zip"
    assert f"Phien{run_id}_" in got.headers["content-disposition"] and "_Android_SER" in got.headers["content-disposition"]
    names = zipfile.ZipFile(io.BytesIO(got.content)).namelist()
    assert any(n.endswith("manhinh.png") for n in names)  # the fake app's answers are wrong -> screenshots
    assert any(n.endswith("thong_tin_phien.txt") for n in names)
    assert list(app.state.ctx.reports.rglob("*.zip")) == []  # deleted after sending
    assert c.get(url).status_code == 404  # one download per export
    assert c.get("/api/exports/not-a-token").status_code == 404
    assert c.post("/api/app-runs/999/export-zip", json={}).status_code == 404


def test_failed_zip_build_leaves_no_file(ctx, monkeypatch):
    import tts_stt_tool.api.routes as routes

    c, app, _, tmp_path = ctx
    _, run_id = finished_run(c, tmp_path)

    def broken(store, run_id, settings, out, *a, **kw):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"PK-partial")
        raise OSError("disk full")

    monkeypatch.setattr(routes, "build_session_zip", broken)
    with pytest.raises(OSError):
        c.post(f"/api/app-runs/{run_id}/export-zip", json={})
    assert list(app.state.ctx.reports.rglob("*.zip")) == []


def test_delete_audio_set_removes_app_run_files(ctx):
    c, app, _, tmp_path = ctx
    name = fast_profile(c)
    set_id = verified_set(c, tmp_path)
    run_id = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "profile": name}).json()["id"]
    wait_job_end(c)
    run_dir = app.state.ctx.run_dir(run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "shot.png").write_bytes(b"png")

    assert c.delete(f"/api/audio-sets/{set_id}").status_code == 200
    assert not run_dir.exists()
    assert c.get(f"/api/app-runs/{run_id}/results").status_code == 404


def test_clear_all_data_removes_outputs_and_keeps_settings(ctx):
    c, app, _, tmp_path = ctx
    name = fast_profile(c)
    set_id = verified_set(c, tmp_path)
    run_id = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "profile": name}).json()["id"]
    wait_job_end(c)
    actx = app.state.ctx
    run_dir = actx.run_dir(run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "shot.png").write_bytes(b"png")
    assert c.post(f"/api/audio-sets/{set_id}/report?format=csv").status_code == 200
    assert c.put("/api/settings", json={**c.get("/api/settings").json(), "wer_threshold": 0.2}).status_code == 200
    assert any(actx.cache.root.iterdir()) and any(actx.reports.iterdir()) and any(actx.uploads.iterdir())

    r = c.delete("/api/data")

    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "sets": 1}
    assert c.get("/api/audio-sets").json() == []
    assert c.get(f"/api/app-runs/{run_id}/results").status_code == 404
    for d in (actx.cache.root, actx.reports, actx.uploads, actx.settings.data_dir / "app_runs"):
        assert not d.exists() or not any(d.iterdir()), d
    # kept: settings, app profiles
    assert (tmp_path / "settings.json").is_file()
    assert c.get("/api/settings").json()["wer_threshold"] == 0.2
    assert any(p["name"] == name for p in c.get("/api/profiles").json())
    # the tool keeps working: a new set can be generated into the emptied audio cache
    new_id = create_set(c, tmp_path)
    verify_all(c, new_id)


def test_profile_between_delay(ctx):
    c, *_ = ctx
    p = c.get("/api/profiles").json()[0]
    assert p["between_delay_s"] == 0
    assert c.put(f"/api/profiles/{p['name']}", json=p | {"between_delay_s": 3}).status_code == 200
    assert next(x for x in c.get("/api/profiles").json() if x["name"] == p["name"])["between_delay_s"] == 3
    assert c.put(f"/api/profiles/{p['name']}", json=p | {"between_delay_s": -1}).status_code == 422
    assert c.put(f"/api/profiles/{p['name']}", json=p | {"between_delay_s": 61}).status_code == 422
    old = {k: v for k, v in p.items() if k != "between_delay_s"}  # older clients omit the field
    assert c.put(f"/api/profiles/{p['name']}", json=old).status_code == 200


def test_rerun_keeps_the_rest_of_the_run_and_its_history(ctx):
    c, app, fake, tmp_path = ctx
    set_id, run_id = finished_run(c, tmp_path)
    first, second = c.get(f"/api/app-runs/{run_id}/results").json()
    old_shot = Path(first["screenshot_path"])

    r = c.post(f"/api/app-runs/{run_id}/rerun", json={"serial": "SER", "item_ids": [first["item_id"]]})
    assert r.status_code == 200, r.text
    wait_job_end(c)

    assert [x["id"] for x in c.get(f"/api/audio-sets/{set_id}/app-runs").json()].count(run_id) == 1
    rows = {x["item_id"]: x for x in c.get(f"/api/app-runs/{run_id}/results").json()}
    assert len(rows) == 2  # nothing lost
    assert rows[second["item_id"]]["history"] == [] and rows[second["item_id"]]["status"] == "Sai"
    again = rows[first["item_id"]]
    assert again["status"] == "Sai" and [h["status"] for h in again["history"]] == ["Sai"]
    assert again["history"][0]["screenshot_path"] == str(old_shot) and old_shot.is_file()
    assert Path(again["screenshot_path"]) != old_shot and Path(again["screenshot_path"]).is_file()


def test_rerun_refuses_another_phone_and_empty_picks(ctx):
    c, _, _, tmp_path = ctx
    set_id, run_id = finished_run(c, tmp_path)
    first = c.get(f"/api/app-runs/{run_id}/results").json()[0]
    r = c.post(f"/api/app-runs/{run_id}/rerun", json={"serial": "OTHER", "item_ids": [first["item_id"]]})
    assert r.status_code == 409
    assert c.get(f"/api/app-runs/{run_id}/results").json()[0]["history"] == []  # untouched
    skipped = [i["id"] for i in c.get(f"/api/audio-sets/{set_id}/items").json() if not i["audio_path"]]
    r = c.post(f"/api/app-runs/{run_id}/rerun", json={"serial": "SER", "item_ids": skipped})
    assert r.status_code == 422 and r.json()["detail"] == "Không có câu nào đã qua Bước 1 trong các case đã chọn"
    assert c.post(f"/api/app-runs/{run_id}/rerun", json={"serial": "SER", "item_ids": []}).status_code == 422
    assert c.post("/api/app-runs/9999/rerun", json={"serial": "SER", "item_ids": [1]}).status_code == 404


def test_run_threshold_regrades_results_and_becomes_the_default(ctx):
    c, app, fake, tmp_path = ctx
    set_id, run_id = finished_run(c, tmp_path)
    run = next(r for r in c.get(f"/api/audio-sets/{set_id}/app-runs").json() if r["id"] == run_id)
    assert run["wer_threshold"] == 0
    rows = c.get(f"/api/app-runs/{run_id}/results").json()
    assert all(x["status"] == "Sai" for x in rows)
    with sqlite3.connect(tmp_path / "tool.db") as db:  # one near miss, one far off
        db.execute("UPDATE app_results SET wer=0.2 WHERE id=?", (rows[0]["id"],))
        db.execute("UPDATE app_results SET wer=0.5 WHERE id=?", (rows[1]["id"],))

    r = c.put(f"/api/app-runs/{run_id}/threshold", json={"wer_threshold": 0.2})
    assert r.status_code == 200, r.text
    assert r.json()["wer_threshold"] == 0.2 and r.json()["summary"] == {"Đúng": 1, "Sai": 1}
    got = {x["id"]: x["status"] for x in c.get(f"/api/app-runs/{run_id}/results").json()}
    assert got == {rows[0]["id"]: "Đúng", rows[1]["id"]: "Sai"}
    assert c.put(f"/api/app-runs/{run_id}/threshold", json={"wer_threshold": 0.5}).json()["summary"] == {"Đúng": 2}

    # back down: the same rows are wrong again; the new value is what the next run starts with
    r = c.put(f"/api/app-runs/{run_id}/threshold", json={"wer_threshold": 0})
    assert r.json()["summary"] == {"Sai": 2}
    assert c.get("/api/settings").json()["app_wer_threshold"] == 0
    c.put(f"/api/app-runs/{run_id}/threshold", json={"wer_threshold": 0.3})
    assert c.get("/api/settings").json()["app_wer_threshold"] == 0.3
    r = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "profile": fast_profile(c)})
    wait_job_end(c)
    new = next(x for x in c.get(f"/api/audio-sets/{set_id}/app-runs").json() if x["id"] == r.json()["id"])
    assert new["wer_threshold"] == 0.3

    assert c.put(f"/api/app-runs/{run_id}/threshold", json={"wer_threshold": 1.5}).status_code == 422
    assert c.put("/api/app-runs/999/threshold", json={"wer_threshold": 0.1}).status_code == 404
    # saving the Block 1 settings form leaves the Block 2 default alone
    s = c.get("/api/settings").json()
    s.pop("app_wer_threshold")
    assert c.put("/api/settings", json=s).status_code == 200
    assert c.get("/api/settings").json()["app_wer_threshold"] == 0.3


class PairSpeaker:
    def __init__(self, fakes):
        self.fakes, self.calls = fakes, 0

    def play(self, path):
        self.calls += 1
        for f in self.fakes.values():
            f.play(path)


@pytest.fixture
def pair_ctx(tmp_path, monkeypatch):
    import tts_stt_tool.pipeline.block2 as b2

    monkeypatch.setattr(b2, "POLL_S", 0.001)
    fakes = {"SER": FakeApp(transcript="bật đèn"), "SER2": FakeApp(transcript="tắt đèn")}
    spk = PairSpeaker(fakes)

    async def factory(serial):
        return fakes[serial]

    tts = FakeTts()
    app = create_app(Settings(data_dir=tmp_path), tts=tts, stt=EchoStt(tts), manage_wyoming=False,
                     device_factory=factory, player=spk)
    with TestClient(app) as c:
        yield c, fakes, spk, tmp_path


def test_pair_run_end_to_end(pair_ctx):
    c, fakes, spk, tmp_path = pair_ctx
    name = fast_profile(c)
    set_id = verified_set(c, tmp_path)
    r = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "serial2": "SER2", "profile": name})
    assert r.status_code == 200, r.text
    a, b = r.json()["id"], r.json()["pair_id"]
    wait_job_end(c)
    assert [x["app_text"] for x in c.get(f"/api/app-runs/{a}/results").json()] == ["bật đèn"] * 2
    assert [x["app_text"] for x in c.get(f"/api/app-runs/{b}/results").json()] == ["tắt đèn"] * 2
    runs = {x["id"]: x for x in c.get(f"/api/audio-sets/{set_id}/app-runs").json()}
    assert runs[a]["pair_run_id"] == b and runs[b]["pair_run_id"] == a
    assert runs[b]["serial"] == "SER2"
    assert spk.calls == 2  # one playback per sentence for both phones


def test_pair_same_serial_rejected(pair_ctx):
    c, fakes, spk, tmp_path = pair_ctx
    name = fast_profile(c)
    set_id = verified_set(c, tmp_path)
    r = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "serial2": "SER", "profile": name})
    assert r.status_code == 422
    assert c.get(f"/api/audio-sets/{set_id}/app-runs").json() == []


def test_busy_lists_both_phones(pair_ctx):
    import time

    c, fakes, spk, tmp_path = pair_ctx
    for f in fakes.values():
        f.transcript = None
    name = fast_profile(c)
    p = next(x for x in c.get("/api/profiles").json() if x["name"] == name) | {"result_timeout_s": 3}
    c.put(f"/api/profiles/{name}", json=p)
    set_id = verified_set(c, tmp_path)
    c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "serial2": "SER2", "profile": name})
    time.sleep(0.3)
    assert c.get("/api/device").json()["busy"] == ["SER", "SER2"]
    assert c.post("/api/device/SER2/input", json={"action": "tap", "x": 1, "y": 1}).status_code == 409
    c.post(f"/api/jobs/{c.get('/api/jobs').json()[0]['id']}/cancel")
    wait_job_end(c, timeout=30)
    assert c.get("/api/device").json()["busy"] == []


def test_resume_pair_runs_both(pair_ctx):
    c, fakes, spk, tmp_path = pair_ctx
    name = fast_profile(c)
    set_id = verified_set(c, tmp_path)
    r = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "serial2": "SER2", "profile": name})
    a, b = r.json()["id"], r.json()["pair_id"]
    wait_job_end(c)
    store = c.app.state.ctx.store
    for run in (a, b):  # make the last sentence of both runs wait again
        last = store.app_results(run)[-1]
        store.rerun_app_results(run, [last["item_id"]])
    calls = spk.calls
    assert c.post(f"/api/app-runs/{a}/resume").status_code == 200
    wait_job_end(c)
    assert spk.calls == calls + 1
    for run in (a, b):
        assert "Chờ" not in {x["status"] for x in c.get(f"/api/app-runs/{run}/results").json()}


def test_resume_explains_when_every_waiting_row_lost_approval(ctx):
    c, _, _, tmp_path = ctx
    set_id, run_id = finished_run(c, tmp_path)
    store = c.app.state.ctx.store
    first = store.app_results(run_id)[0]
    store.rerun_app_results(run_id, [first["item_id"]])  # waits again...
    store.record_generated(first["item_id"], "new.wav", 2)  # ...but its audio was regenerated, not verified
    r = c.post(f"/api/app-runs/{run_id}/resume")
    assert r.status_code == 422
    assert r.json()["detail"] == ("Các câu còn chờ chưa qua Bước 1 hoặc đã có audio mới"
                                  " — duyệt ở Bước 1 rồi chọn các câu đó và chạy lại")


def test_resume_pair_when_partner_deleted(pair_ctx):
    c, fakes, spk, tmp_path = pair_ctx
    name = fast_profile(c)
    set_id = verified_set(c, tmp_path)
    r = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "serial2": "SER2", "profile": name})
    a, b = r.json()["id"], r.json()["pair_id"]
    wait_job_end(c)
    c.app.state.ctx.store.delete_app_run(b)
    assert c.post(f"/api/app-runs/{a}/resume").status_code == 200
    wait_job_end(c)


def fake_versions(monkeypatch, versions):
    """The app version each phone reports (tests inject phones, which report none by default)."""
    import tts_stt_tool.api.routes as routes

    async def model_version(_ctx, serial, _package):
        return f"model-{serial}", versions.get(serial)

    monkeypatch.setattr(routes, "_device_model_version", model_version)


def test_resume_and_rerun_refuse_an_upgraded_app(ctx, monkeypatch):
    c, _, _, tmp_path = ctx
    versions = {"SER": "1.0"}
    fake_versions(monkeypatch, versions)
    set_id, run_id = finished_run(c, tmp_path)
    first = c.get(f"/api/app-runs/{run_id}/results").json()[0]
    versions["SER"] = "2.0"  # the app was updated since this run

    r = c.post(f"/api/app-runs/{run_id}/resume")
    assert r.status_code == 409 and "1.0 → 2.0" in r.json()["detail"]
    r = c.post(f"/api/app-runs/{run_id}/rerun", json={"serial": "SER", "item_ids": [first["item_id"]]})
    assert r.status_code == 409 and "1.0 → 2.0" in r.json()["detail"]
    assert c.get(f"/api/app-runs/{run_id}/results").json()[0]["history"] == []  # untouched

    versions["SER"] = None  # version unreadable: no reason to refuse
    assert c.post(f"/api/app-runs/{run_id}/resume").status_code == 200
    wait_job_end(c)


def test_resume_pair_refuses_when_the_partner_app_changed(pair_ctx, monkeypatch):
    c, fakes, spk, tmp_path = pair_ctx
    versions = {"SER": "1.0", "SER2": "1.0"}
    fake_versions(monkeypatch, versions)
    name = fast_profile(c)
    set_id = verified_set(c, tmp_path)
    r = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "serial2": "SER2", "profile": name})
    a = r.json()["id"]
    wait_job_end(c)
    versions["SER2"] = "1.1"
    r = c.post(f"/api/app-runs/{a}/resume")
    assert r.status_code == 409 and "1.0 → 1.1" in r.json()["detail"]


def test_app_report_name_says_which_phone(ctx):
    c, _, _, tmp_path = ctx
    set_id, run_id = finished_run(c, tmp_path)
    r = c.post(f"/api/audio-sets/{set_id}/report", params={"app_run_id": run_id})
    assert r.status_code == 200, r.text
    assert f"_Phien{run_id}_Android_SER.xlsx" in r.headers["content-disposition"]
    assert c.get(f"/api/audio-sets/{set_id}/app-runs").json()[0]["platform"] == "android"


def test_app_result_human_check(ctx):
    c, app, fake, tmp_path = ctx
    set_id, run_id = finished_run(c, tmp_path)
    rows = c.get(f"/api/app-runs/{run_id}/results").json()
    sai, other = rows[0], rows[1]
    with sqlite3.connect(tmp_path / "tool.db") as db:
        db.execute("UPDATE app_results SET status='Lỗi thao tác' WHERE id=?", (other["id"],))

    r = c.patch(f"/api/app-results/{sai['id']}/human-check", json={"value": "Đúng"})
    assert r.status_code == 200, r.text
    assert r.json()["human_check"] == "Đúng" and r.json()["status"] == "Sai"
    got = {x["id"]: x.get("human_check") for x in c.get(f"/api/app-runs/{run_id}/results").json()}
    assert got[sai["id"]] == "Đúng"

    r = c.patch(f"/api/app-results/{other['id']}/human-check", json={"value": "Đúng"})
    assert r.status_code == 422
    assert c.patch(f"/api/app-results/{sai['id']}/human-check", json={"value": "đúng"}).status_code == 422
    assert c.patch("/api/app-results/9999/human-check", json={"value": "Đúng"}).status_code == 404
