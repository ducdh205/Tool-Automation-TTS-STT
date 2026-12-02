"""MER / CER scoring with word-level alignment.

The word score is MER (match error rate): (S + D + I) / (S + D + I + hits), always 0..1 —
unlike WER, extra words in a long wrong transcript can't push it past 100%. It is still
stored in the ``wer`` field/column so existing data and APIs keep working.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

import jiwer

from tts_stt_tool.compare.normalize import normalize
from tts_stt_tool.compare.rules import Rules

# A sentence this short gives STT no context ("Tắt sync", "Bật ion"): a miss there is often the STT
# guessing wrong on clear audio, so Block 1 asks a person to listen instead of rejecting the audio.
SHORT_MAX_WORDS = 3

OpKind = Literal["equal", "sub", "del", "ins"]
_JIWER_KIND = {"equal": "equal", "substitute": "sub", "delete": "del", "insert": "ins"}


@dataclass
class WordOp:
    op: OpKind
    ref: str | None
    hyp: str | None


@dataclass
class CompareResult:
    wer: float  # holds MER (see module docstring)
    cer: float
    correct: bool
    ref_norm: str
    hyp_norm: str
    ops: list[WordOp] = field(default_factory=list)

    def ops_as_dicts(self) -> list[dict]:
        return [asdict(o) for o in self.ops]

    @property
    def needs_review(self) -> bool:
        """Missed, but on a short sentence where STT heard something: worth a listen, not a reject."""
        return not self.correct and bool(self.hyp_norm) and len(self.ref_norm.split()) <= SHORT_MAX_WORDS


def _align(ref_words: list[str], hyp_words: list[str]) -> list[WordOp]:
    out = jiwer.process_words(" ".join(ref_words), " ".join(hyp_words))
    ops: list[WordOp] = []
    for chunk in out.alignments[0]:
        kind = _JIWER_KIND[chunk.type]
        r = ref_words[chunk.ref_start_idx : chunk.ref_end_idx]
        h = hyp_words[chunk.hyp_start_idx : chunk.hyp_end_idx]
        if kind == "del":
            ops += [WordOp("del", w, None) for w in r]
        elif kind == "ins":
            ops += [WordOp("ins", None, w) for w in h]
        else:
            ops += [WordOp(kind, a, b) for a, b in zip(r, h, strict=True)]
    return ops


def compare(ref: str, hyp: str, wer_threshold: float = 0.0, rules: Rules | None = None) -> CompareResult:
    """Score ``hyp`` against ``ref``. ``correct`` is ``mer <= wer_threshold``; ``rules`` only for Round 2."""
    ref_norm = normalize(ref, rules)
    hyp_norm = normalize(hyp, rules)
    if not ref_norm:
        raise ValueError("reference text is empty after normalization")
    ref_words = ref_norm.split()
    if not hyp_norm:
        ops = [WordOp("del", w, None) for w in ref_words]
        return CompareResult(1.0, 1.0, False, ref_norm, hyp_norm, ops)
    mer = float(jiwer.mer(ref_norm, hyp_norm))
    cer = float(jiwer.cer(ref_norm, hyp_norm))
    ops = _align(ref_words, hyp_norm.split())
    return CompareResult(mer, cer, mer <= wer_threshold, ref_norm, hyp_norm, ops)
