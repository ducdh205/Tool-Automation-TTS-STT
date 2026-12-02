import json

import pytest

from tts_stt_tool.compare.normalize import normalize
from tts_stt_tool.compare.rules import (
    Rules, RulesError, load_rules, parse_rules, rules_problem, rules_to_json, save_rules,
)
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
    {"equivalents": {"!!": "x"}},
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


# -- final review fixes ----------------------------------------------------------


def test_rules_match_units_stuck_to_numbers_and_hyphenated_words():
    r = parse_rules({"equivalents": {"km": "ki lô mét", "wi-fi": "oai phai"}})
    assert normalize("đi 50km", r) == normalize("đi năm mươi ki lô mét")
    assert normalize("Bật Wi-Fi", r) == "bật oai phai"
    assert normalize("bật wi  fi", r) == "bật oai phai"


def test_multi_word_ignore_across_double_spaces():
    assert normalize("làm  ơn mở nhạc", parse_rules({"ignore": ["làm ơn"]})) == "mở nhạc"


def test_punctuation_in_a_key_is_ignored_like_in_text():
    assert parse_rules({"ignore": ["ạ!"]}).ignore == ("ạ",)


def test_equivalent_order_does_not_depend_on_input_order():
    a = normalize("a", Rules({"b": "c", "a": "b"}, ()))
    b = normalize("a", Rules({"a": "b", "b": "c"}, ()))
    assert a == b


def test_broken_user_file_falls_back_to_defaults(tmp_path):
    (tmp_path / "rules.json").write_text("{ not json", encoding="utf-8")
    r = load_rules(tmp_path)
    assert r.equivalents["nha"] == "nhé"
    assert rules_problem(tmp_path)
    (tmp_path / "rules.json").write_text('{"equivalents": {"a": "a"}}', encoding="utf-8")
    assert load_rules(tmp_path).equivalents["nha"] == "nhé"
    assert "giống nhau" in rules_problem(tmp_path)
    save_rules(tmp_path, Rules({}, ("ạ",)))
    assert rules_problem(tmp_path) is None


def test_ignored_phrase_is_not_masked_by_an_equivalent():
    r = parse_rules({"equivalents": {"nha": "nhé"}, "ignore": ["làm ơn nha"]})
    assert normalize("làm ơn nha mở nhạc", r) == "mở nhạc"
