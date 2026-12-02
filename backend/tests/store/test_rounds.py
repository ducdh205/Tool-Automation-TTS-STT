import pytest

from tts_stt_tool.compare.rules import Rules
from tts_stt_tool.compare.score import compare
from tts_stt_tool.models import InputItem
from tts_stt_tool.store.db import AppStatus, ItemStatus, ScoreUpdate, Store

NHA = Rules({"nha": "nhé"}, ())


def _item(tc, text):
    return InputItem(sheet="S", tc_id=tc, turn="1", feature="f", priority="P1", region="BAC-HN",
                     speaker="👤 Người dùng", text_raw=text, expected="", source_row=5)


@pytest.fixture
def env(tmp_path):
    """A: Round 1 fails, Round 2 passes. B: Round 1 passes, Round 2 fails (hand-written verdicts)."""
    store = Store(tmp_path / "t.db")
    set_id = store.create_audio_set("s", "f.xlsx", ["S"], "v", [_item("A", "mở nhạc nhé"), _item("B", "bật đèn")])
    a, b = store.get_items(set_id)
    for r in (a, b):
        store.record_generated(r["id"], f"{r['id']}.wav", 1)
    store.record_verify(a["id"], "mở nhạc nha", compare("mở nhạc nhé", "mở nhạc nha"), ItemStatus.AUDIO_FAILED,
                        r2=compare("mở nhạc nhé", "mở nhạc nha", rules=NHA), r2_status=ItemStatus.PASSED)
    store.record_verify(b["id"], "bật đèn", compare("bật đèn", "bật đèn"), ItemStatus.PASSED,
                        r2=compare("bật đèn", "tắt đèn"), r2_status=ItemStatus.AUDIO_FAILED)
    return store, set_id, a["id"], b["id"]


def approved_ids(store, set_id):
    run = store.create_app_run(set_id, "x", None, "p", None)
    ids = {r["item_id"] for r in store.app_results(run)}
    store.delete_app_run(run)
    assert store.count_approved(set_id) == len(ids)
    return ids


def test_record_verify_stores_round2(env):
    store, _, a, _ = env
    it = store.get_item(a)
    assert it["status"] == "Audio không đạt"
    assert it["r2_status"] == "Đạt"
    assert it["r2_wer"] == 0.0
    assert isinstance(it["r2_ops"], list) and it["r2_ops"]
    assert "r2_ops_json" not in it


def _r2_cleared(store, item_id):
    it = store.get_item(item_id)
    return it["r2_status"] is None and it["r2_wer"] is None and it["r2_cer"] is None and it["r2_ops"] == []


def test_clearing_paths_clear_round2(env):
    store, _, a, b = env
    store.record_generated(a, "new.wav", 2)
    assert _r2_cleared(store, a)
    store.record_error(b, "boom")
    assert _r2_cleared(store, b)


def test_edit_text_and_reset_clear_round2(env):
    store, _, a, b = env
    store.set_item_text(a, "mở nhạc đi")
    assert _r2_cleared(store, a)
    store.reset_progress()
    assert _r2_cleared(store, b)


def test_new_set_defaults_to_round2(env):
    store, set_id, _, _ = env
    assert store.get_audio_set(set_id)["step2_round"] == 2


def test_approval_follows_set_round(env):
    store, set_id, a, b = env
    assert approved_ids(store, set_id) == {a}
    assert store.set_step2_round(set_id, 1) is True
    assert approved_ids(store, set_id) == {b}
    assert store.set_step2_round(9999, 1) is False


def test_human_check_approves_in_either_round(env):
    store, set_id, a, b = env
    assert store.set_item_human_check(b, "Đúng") is True  # round 2: B failed
    assert approved_ids(store, set_id) == {a, b}


def test_pending_for_block2_rechecks_round(env):
    store, set_id, a, _ = env
    run = store.create_app_run(set_id, "x", None, "p", None)
    assert [r["item_id"] for r in store.pending_for_block2(run)] == [a]
    store.set_step2_round(set_id, 1)
    assert store.pending_for_block2(run) == []
    store.set_step2_round(set_id, 2)
    assert [r["item_id"] for r in store.pending_for_block2(run)] == [a]


def test_app_result_verify_follows_round(env):
    store, set_id, a, _ = env
    run = store.create_app_run(set_id, "x", None, "p", None)
    assert store.app_results(run)[0]["verify"] == "Đạt"
    store.set_step2_round(set_id, 1)
    assert store.app_results(run)[0]["verify"] != "Đạt"


def test_rerun_uses_round(env):
    store, set_id, a, b = env
    run = store.create_app_run(set_id, "x", None, "p", None)
    rid = store.app_results(run)[0]["id"]
    store.record_app_result(rid, AppStatus.FAILED, "x", None, None, "")
    assert store.rerun_app_results(run, [a, b]) == 1  # only A (approved in round 2)
    store.set_step2_round(set_id, 1)
    assert store.rerun_app_results(run, [a, b]) == 1  # only B now: A keeps its row, B is added


def test_human_check_follows_round(env):
    store, set_id, a, b = env
    assert store.set_item_human_check(a, "Đúng") is False  # round 2 passed A
    assert store.set_item_human_check(b, "Đúng") is True
    store.set_step2_round(set_id, 1)
    assert store.set_item_human_check(a, "Sai") is True  # round 1 failed A
    assert store.set_item_human_check(b, None) is True  # B already has a value: can still be cleared
    assert store.set_item_human_check(b, "Đúng") is False  # ... but round 1 passed it


def test_update_scores_keeps_human_check_and_skips_changed_rows(env):
    store, set_id, a, b = env
    store.set_item_human_check(b, "Đúng")
    rows = [
        ScoreUpdate(a, "mở nhạc nha", None, compare("mở nhạc nhé", "mở nhạc nha"), ItemStatus.AUDIO_FAILED),
        ScoreUpdate(b, "bật đèn", (compare("bật đèn", "bật đèn"), ItemStatus.PASSED),
                    compare("bật đèn", "bật đèn"), ItemStatus.PASSED),
    ]
    assert store.update_scores(rows) == 2
    assert store.get_item(a)["r2_status"] == "Audio không đạt"
    assert store.get_item(a)["status"] == "Audio không đạt"
    assert store.get_item(b)["r2_status"] == "Đạt"
    assert store.get_item(b)["human_check"] == "Đúng"
    # stale ref_text or a row that became an error: nothing written
    store.record_error(a, "boom")
    stale = [ScoreUpdate(a, "mở nhạc nha", None, None, ItemStatus.PASSED),
             ScoreUpdate(b, "khác", None, None, ItemStatus.NEEDS_REVIEW)]
    assert store.update_scores(stale) == 0
    assert store.get_item(a)["r2_status"] is None
    assert store.get_item(b)["r2_status"] == "Đạt"


def test_update_scores_round1_rewrites_status(env):
    store, _, a, _ = env
    r1 = compare("mở nhạc nhé", "mở nhạc nha", 0.5)
    store.update_scores([ScoreUpdate(a, "mở nhạc nha", (r1, ItemStatus.PASSED), None, ItemStatus.NEEDS_REVIEW)])
    it = store.get_item(a)
    assert it["status"] == "Đạt" and it["wer"] == r1.wer
    assert it["r2_status"] == "Cần nghe lại" and it["r2_wer"] is None


def test_verified_items_only_verdicts(env):
    store, set_id, a, b = env
    assert {r["id"] for r in store.verified_items(set_id)} == {a, b}
    store.record_error(a, "boom")
    assert {r["id"] for r in store.verified_items()} == {b}


def test_export_import_carries_step2_round(env):
    store, set_id, _, _ = env
    store.set_step2_round(set_id, 1)
    data = store.export_audio_set(set_id)
    assert data["audio_set"]["step2_round"] == 1
    new = store.import_audio_set(data["audio_set"], data["items"])
    assert store.get_audio_set(new)["step2_round"] == 1
    del data["audio_set"]["step2_round"]
    assert store.get_audio_set(store.import_audio_set(data["audio_set"], data["items"]))["step2_round"] == 2


def test_rounds_migrated_flag(tmp_path):
    store = Store(tmp_path / "t.db")
    assert store.rounds_migrated() is False
    store.mark_rounds_migrated()
    assert Store(tmp_path / "t.db").rounds_migrated() is True


def test_regenerate_all_failed_follows_round_and_skips_approved(env):
    store, set_id, a, b = env  # A: R1 fail / R2 pass, B: R1 pass / R2 fail
    ids = lambda: {r["id"] for r in store.items_for_regenerate(set_id, None)}  # noqa: E731
    assert ids() == {b}
    store.set_step2_round(set_id, 1)
    assert ids() == {a}
    store.set_item_human_check(a, "Đúng")  # a person approved A's audio: keep it
    assert ids() == set()
