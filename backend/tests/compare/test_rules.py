import json

import pytest

from tts_stt_tool.compare.normalize import normalize
from tts_stt_tool.compare.rules import Rules, RulesError, load_rules, parse_rules, rules_to_json, save_rules
from tts_stt_tool.compare.score import compare


def test_normalize_without_rules_keeps_equivalent_words():
    assert normalize("Mở nhạc nha") == "mở nhạc nha"


def test_equivalents_apply_only_with_rules():
    r = Rules({"nha": "nhé", "sđt": "số điện thoại"}, ())
    assert normalize("Mở nhạc NHA", r) == "mở nhạc nhé"
    assert normalize("gọi sđt", r) == "gọi số điện thoại"


def test_ignore_whole_words_both_sides_after_equivalents():
    r = Rules({"nha": "nhé"}, ("nhé", "ạ", "làm ơn"))
    assert normalize("làm ơn mở nhạc nha ạ", r) == "mở nhạc"


def test_ignore_does_not_touch_parts_of_words():
    assert normalize("cá ca với", Rules({}, ("a", "ơi"))) == "cá ca với"


def test_parse_rules_normalizes_keys():
    r = parse_rules({"equivalents": {"Hòa": "HOÀ BÌNH", "NHA": "nhé"}, "ignore": [" Ạ "], "_huong_dan": "x"})
    assert r.equivalents == {"hoà": "hoà bình", "nha": "nhé"}
    assert r.ignore == ("ạ",)


def test_old_tone_key_matches_new_tone_text():
    r = parse_rules({"equivalents": {"hòa": "hoà bình"}})
    assert normalize("điều hoà", r) == "điều hoà bình"


@pytest.mark.parametrize("data", [
    {"equivalents": {"": "x"}},
    {"equivalents": {"a": "a"}},
    {"equivalents": {"a": ""}},
    {"equivalents": {"ạ!": "x"}},
    {"ignore": ["  "]},
    {"equivalents": {"nha": "nhé"}, "ignore": ["nha"]},
    {"equivalents": {"Nha": "nhé", "nha": "nhá"}},
    {"ignore": "ạ"},
    {"ignore": ["ạ", "Ạ"]},
    {"equivalents": {"a": 1}},
    [],
])
def test_parse_rules_rejects(data):
    with pytest.raises(RulesError) as e:
        parse_rules(data)
    assert e.value.errors


def test_parse_rules_accepts_missing_parts():
    assert parse_rules({}) == Rules.empty()
    assert parse_rules({"ignore": ["ạ"]}) == Rules({}, ("ạ",))


def test_load_seeds_from_bundled_default(tmp_path):
    r = load_rules(tmp_path)
    assert r.equivalents["nha"] == "nhé"
    assert (tmp_path / "rules.json").is_file()


def test_save_then_load_roundtrip(tmp_path):
    save_rules(tmp_path, Rules({"sđt": "số điện thoại"}, ("ạ",)))
    assert load_rules(tmp_path) == Rules({"sđt": "số điện thoại"}, ("ạ",))
    data = json.loads((tmp_path / "rules.json").read_text(encoding="utf-8"))
    assert "_huong_dan" in data


def test_rules_to_json_sorted():
    assert rules_to_json(Rules({"b": "x", "a": "y"}, ("z", "c"))) == {
        "equivalents": {"a": "y", "b": "x"}, "ignore": ["c", "z"]}


def test_compare_rules_param():
    assert not compare("mở nhạc nhé", "mở nhạc nha").correct
    assert compare("mở nhạc nhé", "mở nhạc nha", rules=Rules({"nha": "nhé"}, ())).correct
