import pytest

from tts_stt_tool.compare.rules import load_rules
from tts_stt_tool.compare.score import WordOp, compare


def test_identical_is_correct():
    r = compare("Bật điều hòa", "bật điều hoà.")
    assert r.correct
    assert r.wer == 0
    assert r.cer == 0
    assert r.ref_norm == r.hyp_norm


def test_one_substitution():
    r = compare("mua sữa", "mua sửa")
    assert r.wer == 0.5
    assert not r.correct
    assert WordOp("sub", "sữa", "sửa") in r.ops
    assert WordOp("equal", "mua", "mua") in r.ops


def test_deletion_op():
    r = compare("bật đèn trần", "bật trần")
    assert r.ops == [WordOp("equal", "bật", "bật"), WordOp("del", "đèn", None), WordOp("equal", "trần", "trần")]


def test_insertion_op():
    r = compare("bật đèn", "bật đèn nhé")
    assert r.ops[-1] == WordOp("ins", None, "nhé")
    assert r.wer == pytest.approx(1 / 3)  # MER: 1 error / (1 error + 2 hits)


def test_long_wrong_transcript_stays_within_100_percent():
    # WER would be 5/2 = 250% here; MER caps at 100%
    r = compare("bật ionizer", "nhắn tin cả kiếm tiền")
    assert r.wer == 1.0
    assert not r.correct


def test_threshold():
    assert compare("a b c d", "a b c x", wer_threshold=0.25).correct
    assert not compare("a b c d", "a b x x", wer_threshold=0.25).correct


def test_empty_hyp():
    r = compare("bật đèn", "")
    assert r.wer == 1.0
    assert r.cer == 1.0
    assert not r.correct
    assert [op.op for op in r.ops] == ["del", "del"]


def test_empty_ref_raises():
    with pytest.raises(ValueError):
        compare("  ...", "x")


def test_numbers_compare_equal():
    assert compare("Mở cửa kính 30%", "mở cửa kính ba mươi phần trăm").correct


@pytest.mark.parametrize("hyp", ["bật điều hòa nha", "bật điều hòa nhá", "bật điều hòa nhe", "bật điều hòa nhen"])
def test_nhe_particles_are_one_word_with_default_rules(hyp, tmp_path):
    assert compare("Bật điều hòa nhé!", hyp, rules=load_rules(tmp_path)).correct
    assert not compare("Bật điều hòa nhé!", hyp).correct  # Round 1 / Block 2: no rules


def test_nha_inside_words_still_matches():
    assert compare("tìm nha khoa", "tìm nha khoa").correct
    assert not compare("tìm nha khoa gần đây", "tìm nhà khoa gần đây").correct


@pytest.mark.parametrize(
    ("ref", "hyp", "review"),
    [
        ("Tắt sync", "tắt xinh", True),  # 2 words, STT heard something
        ("Bật ion nhé", "bật ai ôn nhé", True),  # 3 words
        ("Bật đèn", "", False),  # heard nothing: reject
        ("Bật đèn", "bật đèn", False),  # passed
        ("Mở cửa sổ bên trái", "mở cửa sổ bên phải", False),  # long enough to judge
    ],
)
def test_needs_review_only_for_short_misses(ref, hyp, review):
    assert compare(ref, hyp).needs_review is review
