"""Vbee cloud TTS behind the TtsEngine interface."""

from __future__ import annotations

import io
import logging
import threading
from typing import Callable

import numpy as np
import soundfile as sf

from tts_stt_tool.tts.base import VoiceInfo
from tts_stt_tool.tts.speed import MAX_SPEED, MIN_SPEED
from tts_stt_tool.vbee.client import VbeeClient, VbeeWebhookRejected

_LOG = logging.getLogger(__name__)
# Vbee's own codes start hn_/hue_/sg_; personal and community voices n_/c_/s_ (n_hanoi_..., c_danang_...).
_REGIONS = {"hn": "Bắc", "hue": "Trung", "sg": "Nam", "n": "Bắc", "c": "Trung", "s": "Nam"}
GROUPS = {"VBEE": "Vbee", "PERSONAL": "Của tôi", "COMMUNITY": "Cộng đồng"}
# The only voices Vbee's realtime (sync) TTS speaks, per its docs; none of them is central.
SYNC_VOICES = (
    "hn_female_ngochuyen_full_48k-fhg",
    "hn_female_maiphuong_vdts_48k-fhg",
    "sg_female_tuongvy_call_44k-fhg",
    "sg_female_lantrinh_vdts_48k-fhg",
    "sg_female_thaotrinh_full_48k-fhg",
)
# Natural pauses (seconds). Vbee's docs give 0.45 s for a full stop, yet its audio has ~3 s after every
# "." / "?" when clientPause is left out; the app under test stops listening after ~3 s of silence.
BASE_PAUSE = {"sentenceBreak": 0.4, "majorBreak": 0.3, "mediumBreak": 0.2, "paragraphBreak": 0.4}
MAX_PAUSE_S = 0.7
# Realtime (sync) mode ignores clientPause, so long silences are also shortened after download.
MAX_GAP_S = 0.7  # inside the speech
LEAD_S = 0.1  # before the first word
TAIL_S = 0.4  # after the last word
_FRAME_S = 0.01
_QUIET_DB = -40.0  # relative to the loudest frame


def region_of(code: str) -> str | None:
    return _REGIONS.get(code.split("_", 1)[0])


def variation(attempt: int, speed: float) -> tuple[float, dict]:
    """Vbee speaks a sentence the same way every time: a regeneration nudges the speed and the pauses."""
    if attempt <= 0:
        return speed, dict(BASE_PAUSE)
    nudged = speed + (0.05 if attempt % 2 else -0.05)
    nudged = round(min(MAX_SPEED, max(MIN_SPEED, nudged)), 2)
    pause = dict(BASE_PAUSE)
    pause["sentenceBreak"] = round(min(MAX_PAUSE_S, 0.4 + 0.05 * attempt), 2)
    pause["mediumBreak"] = round(min(MAX_PAUSE_S, 0.2 + 0.03 * attempt), 2)
    return nudged, pause


def shrink_pauses(audio: np.ndarray, sr: int, *, max_gap_s: float = MAX_GAP_S,
                  lead_s: float = LEAD_S, tail_s: float = TAIL_S) -> np.ndarray:
    """Cut every silence longer than ``max_gap_s`` down to it; trim the edges to ``lead_s`` / ``tail_s``."""
    hop = max(1, int(sr * _FRAME_S))
    n = len(audio) // hop
    if n == 0:
        return audio
    rms = np.sqrt(np.mean(audio[:n * hop].reshape(n, hop) ** 2, axis=1))
    peak = float(rms.max())
    if peak <= 0:
        return audio
    loud = np.flatnonzero(rms >= peak * 10 ** (_QUIET_DB / 20))
    first, last = int(loud[0]), int(loud[-1]) + 1  # frames: speech runs from first to last
    keep = int(round(max_gap_s / _FRAME_S))
    pieces = [audio[max(0, first * hop - int(lead_s * sr)):first * hop]]
    start = first
    for a, b in zip(loud[:-1], loud[1:]):
        if b - a - 1 > keep:  # a long silent run between two loud frames: keep its two ends
            pieces.append(audio[start * hop:(a + 1 + keep // 2) * hop])
            start = int(b) - (keep - keep // 2)
    end = last * hop if last < n else len(audio)
    pieces.append(audio[start * hop:end])
    pieces.append(audio[end:end + int(tail_s * sr)])
    return np.concatenate(pieces).astype(audio.dtype, copy=False)


class VbeeTts:
    version = "vbee-v1"
    native_speed = True

    def __init__(self, client_factory: Callable[[], VbeeClient]) -> None:
        self._client = client_factory
        # "async" speaks every voice; Vbee may refuse the placeholder webhook, then this falls back to "sync"
        self.mode = "async"
        self._labels: dict[str, str] = {}
        self._lock = threading.Lock()

    @property
    def has_central(self) -> bool:
        return self.mode == "async"

    def voices(self) -> list[VoiceInfo]:
        out = []
        for v in self._client().voices():
            self._labels[v.code] = v.name
            if self.mode == "sync" and v.code not in SYNC_VOICES:
                continue
            out.append(VoiceInfo(id=v.code, label=v.name, region=region_of(v.code), demo=v.demo,
                                 credit_factor=v.credit_factor, group=GROUPS.get(v.owner, v.owner)))
        return out

    def default_voices(self) -> dict[str, str | None]:
        """A voice per region for "Mặc định": a well-known voice if listed, else the region's first one."""
        listed = self.voices()
        out: dict[str, str | None] = {}
        for field, region in (("voice", "Bắc"), ("voice_trung", "Trung"), ("voice_nam", "Nam")):
            codes = [x.id for x in listed if x.region == region]
            known = [c for c in SYNC_VOICES if c in codes]
            out[field] = (known or codes or [None])[0]
        return out

    def label_for(self, voice_id: str) -> str | None:
        """Display name of a voice code (for reports); lists the voices once if not done yet."""
        if not self._labels:
            try:
                self.voices()
            except Exception as e:  # a report still works with the bare code
                _LOG.warning("vbee voices for labels: %s", e)
                self._labels = {"": ""}  # do not retry on every call
        return self._labels.get(voice_id)

    def synthesize(self, text: str, voice: str, attempt: int, speed: float = 1.0) -> tuple[np.ndarray, int]:
        speed, pause = variation(attempt, speed)
        client = self._client()
        data = None
        if self.mode == "async":
            try:
                data = client.tts(text, voice, speed=speed, client_pause=pause)
            except VbeeWebhookRejected:
                with self._lock:
                    self.mode = "sync"
        if data is None:
            data = client.tts_sync(text, voice, speed=speed, client_pause=pause)
        audio, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
        return shrink_pauses(audio.mean(axis=1).astype("float32"), int(sr)), int(sr)
