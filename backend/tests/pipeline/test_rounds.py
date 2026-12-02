import pytest

from backend.tests.pipeline.test_block1 import FakeTts, ScriptedStt, by_text, generate, make_set, verify
from backend.tests.pipeline.test_block2_run import go, scripted
from tts_stt_tool.compare.rules import Rules, save_rules
from tts_stt_tool.compare.score import compare
from tts_stt_tool.config import Settings
from tts_stt_tool.pipeline.rounds import migrate_rounds, rescore, score_round2, verdict
from tts_stt_tool.store.db import AppStatus, ItemStatus, Store
from tts_stt_tool.tts.cache import AudioCache

NHA = Rules({"nha": "nhé"}, ())


@pytest.fixture
def env(tmp_path):
    store = Store(tmp_path / "t.db")
    settings = Settings(data_dir=tmp_path)
    save_rules(tmp_path, NHA)
    return store, settings, AudioCache(tmp_path / "audio")


async def _verified(env, texts, heard):
    store, settings, cache = env
    set_id = make_set(store, texts)
    tts = FakeTts()
    await generate(store, set_id, tts, cache, settings)
    await verify(store, set_id, ScriptedStt({t: [h] for t, h in zip(texts, heard, strict=True)}, tts), settings)
    return set_id


def test_verdict_matches_block1_rules():
    assert verdict(compare("mở nhạc nhé", "mở nhạc nhé")) == ItemStatus.PASSED
    assert verdict(compare("tắt sync", "tắt xinh")) == ItemStatus.NEEDS_REVIEW
    assert verdict(compare("mở cửa sổ bên trái", "mở cửa sổ bên phải")) == ItemStatus.AUDIO_FAILED


def test_score_round2_all_ignored_needs_review():
    assert score_round2("ạ", "ạ", 0.0, Rules({}, ("ạ",))) == (None, ItemStatus.NEEDS_REVIEW)


def test_score_round2_uses_rules():
    res, st = score_round2("mở nhạc nhé", "mở nhạc nha", 0.0, NHA)
    assert st == ItemStatus.PASSED and res.wer == 0.0


async def test_verify_records_both_rounds(env):
    set_id = await _verified(env, ["mở cửa sổ trời nhé"], ["mở cửa sổ trời nha"])
    it = by_text(env[0], set_id)["mở cửa sổ trời nhé"]
    assert it["status"] == ItemStatus.AUDIO_FAILED.value
    assert it["r2_status"] == ItemStatus.PASSED.value


async def test_rescore_round2_only_changes_r2(env):
    store, settings, _ = env
    set_id = await _verified(env, ["mở cửa sổ trời ạ"], ["mở cửa sổ trời"])
    assert by_text(store, set_id)["mở cửa sổ trời ạ"]["r2_status"] == ItemStatus.AUDIO_FAILED.value
    assert rescore(store, Rules({}, ("ạ",)), settings.wer_threshold, round1=False) == 1
    it = by_text(store, set_id)["mở cửa sổ trời ạ"]
    assert it["r2_status"] == ItemStatus.PASSED.value
    assert it["status"] == ItemStatus.AUDIO_FAILED.value


async def test_rescore_round1_uses_threshold(env):
    store, _, _ = env
    set_id = await _verified(env, ["mở cửa sổ bên trái xe"], ["mở cửa sổ bên phải xe"])
    assert by_text(store, set_id)["mở cửa sổ bên trái xe"]["status"] == ItemStatus.AUDIO_FAILED.value
    rescore(store, NHA, 0.5, round1=True, audio_set_id=set_id)
    it = by_text(store, set_id)["mở cửa sổ bên trái xe"]
    assert it["status"] == ItemStatus.PASSED.value and it["r2_status"] == ItemStatus.PASSED.value


async def test_rescore_skips_error_rows(env):
    store, settings, _ = env
    set_id = await _verified(env, ["mở cửa sổ trời nhé"], ["mở cửa sổ trời nhé"])
    item = by_text(store, set_id)["mở cửa sổ trời nhé"]
    store.record_error(item["id"], "Không tìm thấy file audio")
    rescore(store, NHA, settings.wer_threshold, round1=True)
    it = store.get_item(item["id"])
    assert it["status"] == ItemStatus.ERROR.value and it["r2_status"] is None


async def test_migrate_rounds_runs_once(env):
    store, settings, _ = env
    set_id = await _verified(env, ["mở cửa sổ trời nhé"], ["mở cửa sổ trời nha"])
    item = by_text(store, set_id)["mở cửa sổ trời nhé"]
    # an old database: Round 1 was scored with the rules, Round 2 did not exist
    with store._conn() as c:
        c.execute("UPDATE items SET status='Đạt', r2_status=NULL WHERE id=?", (item["id"],))
        c.execute("PRAGMA user_version = 0")
    migrate_rounds(store, settings.data_dir, settings.wer_threshold)
    it = store.get_item(item["id"])
    assert it["status"] == ItemStatus.AUDIO_FAILED.value and it["r2_status"] == ItemStatus.PASSED.value
    assert store.rounds_migrated()
    with store._conn() as c:
        c.execute("UPDATE items SET status='Đạt' WHERE id=?", (item["id"],))
    migrate_rounds(store, settings.data_dir, settings.wer_threshold)
    assert store.get_item(item["id"])["status"] == ItemStatus.PASSED.value  # not run again


async def test_block2_scores_without_rules(tmp_path):
    from backend.tests.pipeline.test_block2_run import _item

    store = Store(tmp_path / "t.db")
    save_rules(tmp_path, NHA)
    set_id = store.create_audio_set("s", "f.xlsx", ["S"], "v", [_item("1", "bật đèn nhé")])
    r = store.get_items(set_id)[0]
    wav = tmp_path / f"{r['id']}.wav"
    wav.write_bytes(b"RIFF")
    store.record_generated(r["id"], str(wav), 1)
    store.record_verify(r["id"], r["text_tts"], compare(r["text_tts"], r["text_tts"]), ItemStatus.PASSED)
    run_id = store.create_app_run(set_id, "SER", "m", "p", None)
    await go(store, run_id, Settings(data_dir=tmp_path), scripted({wav.name: "bật đèn nha"}))
    assert store.app_results(run_id)[0]["status"] == AppStatus.FAILED.value
