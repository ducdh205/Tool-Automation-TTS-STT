"""Block 1: synthesize audio, then verify it with the reference STT (two separate jobs).

A failed verification does not regenerate on its own: the user decides with "Sinh lại"
(``run_generate(..., regenerate=True)``), which speaks the row again with the next attempt's seed.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import soundfile as sf

from tts_stt_tool.compare.rules import load_rules
from tts_stt_tool.compare.score import compare
from tts_stt_tool.config import Settings, active_voices
from tts_stt_tool.jobs.runner import Emit, ProgressEvent
from tts_stt_tool.pipeline.rounds import score_round2, verdict
from tts_stt_tool.store.db import ItemStatus, Store
from tts_stt_tool.stt.wyoming_client import SttEngine, SttError
from tts_stt_tool.tts.base import TtsEngine
from tts_stt_tool.tts.cache import AudioCache
from tts_stt_tool.tts.regions import voice_for
from tts_stt_tool.vbee.client import VbeeAuthError, VbeeError

_LOG = logging.getLogger(__name__)
MAX_CONSECUTIVE_ERRORS = 3
MISSING_AUDIO = "Không tìm thấy file audio — bấm Sinh lại"
VBEE_BAD_CREDENTIALS = "Token/App-Id Vbee không hợp lệ hoặc đã hết hạn"
# Errors about one sentence (too long for sync, synthesis failed, link unusable): never a reason to stop the job.
VBEE_ROW_ERRORS = {"TEXT_TOO_LONG", "TTS_FAILED", "DOWNLOAD"}
VBEE_NO_DEFAULT = "Không lấy được giọng mặc định của Vbee — hãy chọn giọng miền Bắc"


def _voice_names(tts: TtsEngine, voices: dict[str, str | None]) -> dict[str, str] | None:
    """Display names of the set's voices when the engine's ids are codes (Vbee), for reports."""
    label_for = getattr(tts, "label_for", None)
    if label_for is None:
        return None
    names = {v: label_for(v) for v in voices.values() if v}
    return {k: n for k, n in names.items() if n} or None


def _still_queued(queue_query: Callable[[list[int]], list[dict[str, Any]]], item_id: int) -> dict[str, Any] | None:
    """Re-read a queued row: it may have been edited, disabled or processed since the queue was built."""
    rows = queue_query([item_id])
    return rows[0] if rows else None


async def run_generate(
    store: Store,
    audio_set_id: int,
    tts: TtsEngine,
    cache: AudioCache,
    settings: Settings,
    emit: Emit,
    cancel: asyncio.Event,
    *,
    item_ids: list[int] | None = None,
    regenerate: bool = False,
) -> None:
    # Always speak with the voices currently saved in Settings (not the ones captured at import),
    # and record them on the set so its header matches the audio being produced.
    voices = active_voices(settings)
    defaults = getattr(tts, "default_voices", None)
    if defaults is not None and not all(voices.values()):  # Vbee "Mặc định": the engine picks per region
        try:
            picked = await asyncio.to_thread(defaults)  # lists Vbee voices over the network
        except Exception as e:
            _LOG.warning("vbee default voices: %s", e)
            picked = {}
        voices = {k: v or picked.get(k) for k, v in voices.items()}
        if not voices.get("voice"):
            emit(ProgressEvent("", "error", 0, 0, message=VBEE_NO_DEFAULT))
            return
    if store.get_audio_set(audio_set_id) is not None:
        names = await asyncio.to_thread(_voice_names, tts, voices)  # may list Vbee voices over the network
        store.set_voices(audio_set_id, **voices, voice_names=names)
        if store.provider_of(audio_set_id) is None:  # the API refuses a set holding another provider's audio
            store.set_tts_provider(audio_set_id, settings.tts_provider)
    query = store.items_for_regenerate if regenerate else store.items_for_generate
    todo = query(audio_set_id, item_ids)
    total = len(todo)
    streak: tuple[tuple[str, str] | None, int] = (None, 0)  # same Vbee error on consecutive rows
    for done, queued in enumerate(todo):
        if cancel.is_set():
            emit(ProgressEvent("", "cancelled", done, total))
            return
        item = _still_queued(lambda ids: query(audio_set_id, ids), queued["id"])
        if item is None:
            emit(ProgressEvent("", "progress", done + 1, total))
            continue
        text = item["text_tts"]
        attempt = item["attempts"] if regenerate else 0
        # Vbee in sync mode has no central voice: central rows use the Bắc voice (the mode may drop mid-job).
        row_voices = voices if getattr(tts, "has_central", True) else {**voices, "voice_trung": None}
        voice = voice_for(item.get("region"), row_voices)
        try:
            path = await cache.get_or_synthesize(tts, text, voice, attempt, speed=settings.voice_speed)
            if not store.record_generated(item["id"], str(path), attempt + 1, text_tts=text):
                _LOG.info("block1 item %s edited while synthesizing; audio dropped", item["id"])
            streak = (None, 0)
        except VbeeError as e:  # cloud TTS: a bad token or a repeated refusal (no credits) stops the job
            _LOG.warning("block1 item %s Vbee failed: %s", item["id"], e)
            store.record_error(item["id"], str(e), text_tts=text)
            if e.code in VBEE_ROW_ERRORS:
                streak = (None, 0)
                emit(ProgressEvent("", "item", done + 1, total, item=store.get_item(item["id"])))
                continue
            key = (e.code, e.message)
            streak = (key, streak[1] + 1 if streak[0] == key else 1)
            stop = None
            if isinstance(e, VbeeAuthError):
                stop = f"Dừng: {VBEE_BAD_CREDENTIALS}"
            elif streak[1] >= MAX_CONSECUTIVE_ERRORS:
                stop = f"Dừng sau {MAX_CONSECUTIVE_ERRORS} lỗi Vbee liên tiếp: {e}"
            if stop:
                emit(ProgressEvent("", "item", done + 1, total, item=store.get_item(item["id"])))
                emit(ProgressEvent("", "error", done + 1, total, message=stop))
                return
        except Exception as e:  # per-item problem (TTS failure, bad text): mark and continue
            _LOG.warning("block1 item %s synthesis failed: %s", item["id"], e)
            store.record_error(item["id"], str(e) or type(e).__name__, text_tts=text)
        emit(ProgressEvent("", "item", done + 1, total, item=store.get_item(item["id"])))
    emit(ProgressEvent("", "done", total, total))


async def run_verify(
    store: Store,
    audio_set_id: int,
    stt: SttEngine,
    settings: Settings,
    emit: Emit,
    cancel: asyncio.Event,
    *,
    item_ids: list[int] | None = None,
) -> None:
    todo = store.items_for_verify(audio_set_id, item_ids)
    total = len(todo)
    rules = load_rules(settings.data_dir)  # Round 2 only; Round 1 scores the STT text as heard
    consecutive_stt_errors = 0
    for done, queued in enumerate(todo):
        if cancel.is_set():
            emit(ProgressEvent("", "cancelled", done, total))
            return
        item = _still_queued(lambda ids: store.items_for_verify(audio_set_id, ids), queued["id"])
        if item is None:
            emit(ProgressEvent("", "progress", done + 1, total))
            continue
        text = item["text_tts"]
        try:
            if not Path(item["audio_path"]).is_file():
                store.record_error(item["id"], MISSING_AUDIO, text_tts=text)
            else:
                audio, sr = await asyncio.to_thread(sf.read, item["audio_path"], dtype="float32")
                hyp = await stt.transcribe(audio, sr)
                result = compare(text, hyp, settings.wer_threshold)
                r2, r2_status = score_round2(text, hyp, settings.wer_threshold, rules)
                if not store.record_verify(item["id"], hyp, result, verdict(result), text_tts=text,
                                           r2=r2, r2_status=r2_status):
                    _LOG.info("block1 item %s edited during verify; result dropped", item["id"])
            consecutive_stt_errors = 0
        except SttError as e:  # infrastructure: wyoming down/hung -> stop after a few in a row
            _LOG.warning("block1 item %s STT failed: %s", item["id"], e)
            store.record_error(item["id"], str(e), text_tts=text)
            consecutive_stt_errors += 1
            if e.auth or consecutive_stt_errors >= MAX_CONSECUTIVE_ERRORS:
                emit(ProgressEvent("", "item", done + 1, total, item=store.get_item(item["id"])))
                message = (f"Dừng: {e}" if e.auth
                           else f"Dừng sau {MAX_CONSECUTIVE_ERRORS} lỗi STT liên tiếp: {e}")
                emit(ProgressEvent("", "error", done + 1, total, message=message))
                return
        except Exception as e:  # unreadable audio file etc.: mark and continue
            _LOG.warning("block1 item %s verify failed: %s", item["id"], e)
            store.record_error(item["id"], str(e) or type(e).__name__, text_tts=text)
        emit(ProgressEvent("", "item", done + 1, total, item=store.get_item(item["id"])))
    emit(ProgressEvent("", "done", total, total))
