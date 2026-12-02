"""Block 1 rounds: Round 1 scores the STT text as heard, Round 2 scores the same text with the user's rules.

Both come from the stored STT text, so they can be scored again at any time without the STT server:
when the rules are saved, when the threshold changes, once after the upgrade, and after a zip import.
"""

from __future__ import annotations

import logging
from pathlib import Path

from tts_stt_tool.compare.rules import Rules, load_rules
from tts_stt_tool.compare.score import CompareResult, compare
from tts_stt_tool.store.db import ItemStatus, ScoreUpdate, Store

_LOG = logging.getLogger(__name__)


def verdict(result: CompareResult) -> ItemStatus:
    if result.correct:
        return ItemStatus.PASSED
    if result.needs_review:
        return ItemStatus.NEEDS_REVIEW
    return ItemStatus.AUDIO_FAILED


def score_round2(text: str, hyp: str, threshold: float, rules: Rules) -> tuple[CompareResult | None, ItemStatus]:
    """Round 2 of one row; a sentence the rules leave empty cannot be scored, so a person listens."""
    try:
        result = compare(text, hyp, threshold, rules)
    except ValueError:  # every word of the sentence was an ignored word
        return None, ItemStatus.NEEDS_REVIEW
    return result, verdict(result)


def rescore(store: Store, rules: Rules, threshold: float, *, round1: bool, audio_set_id: int | None = None) -> int:
    """Score the verified rows again (Round 1 too when ``round1``); returns how many changed their Round 2 status."""
    updates = []
    for row in store.verified_items(audio_set_id):
        r1 = None
        if round1:
            try:
                res = compare(row["text_tts"], row["ref_text"], threshold)
            except ValueError:  # a text with nothing to read cannot have been verified; leave it alone
                continue
            r1 = (res, verdict(res))
        r2, r2_status = score_round2(row["text_tts"], row["ref_text"], threshold, rules)
        updates.append(ScoreUpdate(row["id"], row["ref_text"], r1, r2, r2_status))
    return store.update_scores(updates)


def migrate_rounds(store: Store, data_dir: Path, threshold: float) -> None:
    """Once per database: Round 1 scored again without rules (it used them before Round 2 existed), Round 2 filled."""
    if store.rounds_migrated():
        return
    changed = rescore(store, load_rules(data_dir), threshold, round1=True)
    store.mark_rounds_migrated()
    _LOG.info("rounds: scored again after upgrade (%d rows changed Round 2)", changed)
