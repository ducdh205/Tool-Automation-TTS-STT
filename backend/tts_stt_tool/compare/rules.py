"""Round 2 rules: equivalent words and ignored words, kept in ``<data_dir>/rules.json``.

Round 1 and Block 2 score without them; only Round 2 passes them to ``normalize``.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tts_stt_tool.compare.normalize import normalize

_LOG = logging.getLogger(__name__)
RULES_FILE = "rules.json"
DEFAULT_RULES_PATH = Path(__file__).with_name("rules.json")
GUIDE = ("equivalents: từ trái được đổi thành từ phải trước khi so sánh. ignore: từ/cụm từ bị bỏ khỏi cả câu gốc"
         " và câu STT. Không phân biệt hoa thường, chỉ khớp nguyên từ. Chỉ áp ở Round 2.")


@dataclass(frozen=True)
class Rules:
    equivalents: dict[str, str] = field(default_factory=dict)
    ignore: tuple[str, ...] = ()

    @staticmethod
    def empty() -> Rules:
        return Rules({}, ())


class RulesError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def canonical(word: str) -> str:
    """A rule word as ``normalize`` leaves the text it is matched against: lower case, one tone convention,
    numbers read out, punctuation dropped ("Wi-Fi" → "wi fi", "24h" → "hai mươi tư giờ")."""
    return normalize(word)


def _word(raw: Any, where: str, errors: list[str]) -> str | None:
    if not isinstance(raw, str):
        errors.append(f"{where}: phải là chữ, không phải {json.dumps(raw, ensure_ascii=False)}")
        return None
    if not raw.strip():
        errors.append(f"{where}: không được để trống")
        return None
    w = canonical(raw)
    if not w:
        errors.append(f"{where} \"{raw.strip()}\": phải có chữ hoặc số")
        return None
    return w


def parse_rules(data: Any) -> Rules:
    """Validate and canonicalize rules from JSON data; keys starting with ``_`` are ignored."""
    if not isinstance(data, dict):
        raise RulesError(["File rules phải là một object JSON có \"equivalents\" và/hoặc \"ignore\""])
    errors: list[str] = []
    eq_raw = data.get("equivalents", {})
    ig_raw = data.get("ignore", [])
    equivalents: dict[str, str] = {}
    if not isinstance(eq_raw, dict):
        errors.append("\"equivalents\" phải là object dạng {\"từ\": \"thay bằng\"}")
        eq_raw = {}
    for k, v in eq_raw.items():
        key = _word(k, "Từ tương đương", errors)
        val = _word(v, f"Thay bằng của \"{k}\"", errors)
        if key is None or val is None:
            continue
        if key == val:
            errors.append(f"\"{k}\": từ và thay bằng giống nhau")
        elif key in equivalents:
            errors.append(f"\"{k}\": trùng với một từ tương đương khác")
        else:
            equivalents[key] = val
    ignore: list[str] = []
    if not isinstance(ig_raw, list):
        errors.append("\"ignore\" phải là danh sách [\"từ\", ...]")
        ig_raw = []
    for raw in ig_raw:
        w = _word(raw, "Từ bỏ qua", errors)
        if w is None:
            continue
        if w in ignore:
            errors.append(f"\"{raw}\": trùng trong danh sách bỏ qua")
        elif w in equivalents:
            errors.append(f"\"{raw}\": vừa là từ tương đương vừa là từ bỏ qua")
        else:
            ignore.append(w)
    if errors:
        raise RulesError(errors)
    return Rules(equivalents, tuple(ignore))


def rules_to_json(rules: Rules) -> dict[str, Any]:
    return {"equivalents": dict(sorted(rules.equivalents.items())), "ignore": sorted(rules.ignore)}


def save_rules(data_dir: Path, rules: Rules) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / RULES_FILE
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"_huong_dan": GUIDE, **rules_to_json(rules)}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    tmp.replace(path)


def _defaults() -> Rules:
    return parse_rules(json.loads(DEFAULT_RULES_PATH.read_text(encoding="utf-8")))


def _read(data_dir: Path) -> Rules:
    """The user's file as is (raises on a broken one); created from the bundled defaults the first time."""
    path = data_dir / RULES_FILE
    if not path.is_file():
        save_rules(data_dir, _defaults())
    return parse_rules(json.loads(path.read_text(encoding="utf-8-sig")))


def rules_problem(data_dir: Path) -> str | None:
    """Why the user's rules.json cannot be used (hand-edited into broken JSON or invalid rules), else None."""
    try:
        _read(data_dir)
    except (ValueError, OSError) as e:  # JSONDecodeError and RulesError are ValueErrors
        return f"File rules.json lỗi ({e}) — đang dùng rules mặc định; lưu rules trong popup để ghi đè file"
    return None


def load_rules(data_dir: Path) -> Rules:
    """The user's rules; a broken file falls back to the bundled defaults so verify, reports and startup still run."""
    try:
        return _read(data_dir)
    except (ValueError, OSError) as e:
        _LOG.warning("rules.json unusable, using the defaults: %s", e)
        return _defaults()
