import sqlite3

import pytest

from tts_stt_tool.compare.score import compare
from tts_stt_tool.models import InputItem
from tts_stt_tool.store.db import AppStatus, ItemStatus, Store


def _item(tc, text):
    return InputItem(sheet="S", tc_id=tc, turn="1", feature="f", priority="P1", region="BAC-HN",
                     speaker="👤 Người dùng", text_raw=text, expected="", source_row=5)


@pytest.fixture
def env(tmp_path):
    store = Store(tmp_path / "t.db")
    set_id = store.create_audio_set("s", "f.xlsx", ["S"], "v",
                                    [_item("1", "bật đèn"), _item("2", "tắt đèn"), _item("3", "mở cốp")])
    rows = store.get_items(set_id)
    sts = [ItemStatus.PASSED, ItemStatus.AUDIO_FAILED, ItemStatus.NEEDS_REVIEW]
    for r, st in zip(rows, sts, strict=True):
        store.record_generated(r["id"], f"{r['id']}.wav", 1)
        store.record_verify(r["id"], r["text_tts"], compare(r["text_tts"], r["text_tts"]), st)
    return store, set_id


def test_item_human_check_only_on_failed_rows(env):
    store, set_id = env
    ok, failed, review = store.get_items(set_id)
    assert ok["human_check"] is None
    assert store.set_item_human_check(ok["id"], "Đúng") is False
    assert store.get_item(ok["id"])["human_check"] is None
    assert store.set_item_human_check(failed["id"], "Đúng") is True
    assert store.get_item(failed["id"])["human_check"] == "Đúng"
    assert store.set_item_human_check(review["id"], "Sai") is True
    assert store.get_item(review["id"])["human_check"] == "Sai"
    assert store.set_item_human_check(review["id"], None) is True
    assert store.get_item(review["id"])["human_check"] is None
    assert store.set_item_human_check(9999, "Đúng") is False


def test_item_human_check_cleared_on_text_edit_verify_regenerate(env):
    store, set_id = env
    _, failed, _ = store.get_items(set_id)
    fid = failed["id"]

    def checked():
        assert store.set_item_human_check(fid, "Đúng")

    checked()
    store.record_verify(fid, "x", compare("mở cốp", "x"), ItemStatus.AUDIO_FAILED)
    assert store.get_item(fid)["human_check"] is None
    checked()
    store.record_error(fid, "boom")
    assert store.get_item(fid)["human_check"] is None
    store.record_verify(fid, "x", compare("mở cốp", "x"), ItemStatus.AUDIO_FAILED)
    checked()
    store.record_generated(fid, "new.wav", 2)
    assert store.get_item(fid)["human_check"] is None
    store.record_verify(fid, "x", compare("mở cốp", "x"), ItemStatus.AUDIO_FAILED)
    checked()
    store.set_item_text(fid, "mở cốp xe")
    assert store.get_item(fid)["human_check"] is None


def _run_with_sai(store, set_id):
    for it in store.get_items(set_id)[1:]:  # approve the failed rows so all three reach Block 2
        store.set_item_human_check(it["id"], "Đúng")
    run_id = store.create_app_run(set_id, "SER1", "m", "p", None, wer_threshold=0.0)
    a, b, c = store.app_results(run_id)
    store.record_app_result(a["id"], AppStatus.FAILED, "bật đen", compare("bật đèn", "bật đen"), None, "")
    store.record_app_result(b["id"], AppStatus.OP_ERROR, None, None, "lỗi", "")
    store.record_app_result(c["id"], AppStatus.PASSED, "mở cốp", compare("mở cốp", "mở cốp"), None, "")
    return run_id, a, b, c


def test_app_human_check_only_on_sai(env):
    store, set_id = env
    run_id, a, b, c = _run_with_sai(store, set_id)
    assert store.set_app_human_check(b["id"], "Đúng") is False
    assert store.set_app_human_check(c["id"], "Đúng") is False
    assert store.set_app_human_check(a["id"], "Đúng") is True
    assert store.get_app_result(a["id"])["human_check"] == "Đúng"
    assert store.get_app_result(b["id"])["human_check"] is None


def test_app_human_check_cleared_when_result_recorded_again(env):
    store, set_id = env
    run_id, a, _, _ = _run_with_sai(store, set_id)
    store.set_app_human_check(a["id"], "Đúng")
    store.record_app_result(a["id"], AppStatus.FAILED, "bật", compare("bật đèn", "bật"), None, "")
    assert store.get_app_result(a["id"])["human_check"] is None


def test_rerun_moves_human_check_to_history(env):
    store, set_id = env
    run_id, a, _, _ = _run_with_sai(store, set_id)
    store.set_app_human_check(a["id"], "Sai")
    store.rerun_app_results(run_id, [a["item_id"]])
    r = store.get_app_result(a["id"])
    assert r["human_check"] is None
    assert r["history"][0]["human_check"] == "Sai"


def test_threshold_regrade_to_dung_clears_human_check(env):
    store, set_id = env
    run_id, a, _, _ = _run_with_sai(store, set_id)
    store.set_app_human_check(a["id"], "Đúng")
    store.set_app_threshold(run_id, 0.0)  # still "Sai": kept
    assert store.get_app_result(a["id"])["human_check"] == "Đúng"
    store.set_app_threshold(run_id, 1.0)  # now "Đúng": the human check no longer applies
    r = store.get_app_result(a["id"])
    assert r["status"] == AppStatus.PASSED.value
    assert r["human_check"] is None


def test_old_db_gets_human_check_column(tmp_path):
    path = tmp_path / "old.db"
    Store(path)
    with sqlite3.connect(path) as c:
        for table in ("items", "app_results", "app_attempts"):
            c.execute(f"ALTER TABLE {table} DROP COLUMN human_check")
    Store(path)
    with sqlite3.connect(path) as c:
        for table in ("items", "app_results", "app_attempts"):
            cols = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
            assert "human_check" in cols, table
