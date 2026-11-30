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
_REGIONS = {"hn": "Bắc", "hue": "Trung", "sg": "Nam"}
# The only voices Vbee's realtime (sync) TTS speaks, per its docs; none of them is central.
SYNC_VOICES = (
    "hn_female_ngochuyen_full_48k-fhg",
    "hn_female_maiphuong_vdts_48k-fhg",
    "sg_female_tuongvy_call_44k-fhg",
    "sg_female_lantrinh_vdts_48k-fhg",
    "sg_female_thaotrinh_full_48k-fhg",
)
MAX_PAUSE_S = 1.0


def region_of(code: str) -> str | None:
    return _REGIONS.get(code.split("_", 1)[0])


def variation(attempt: int, speed: float) -> tuple[float, dict | None]:
    """Vbee speaks a sentence the same way every time: a regeneration nudges the speed and the pauses."""
    if attempt <= 0:
        return speed, None
    nudged = speed + (0.05 if attempt % 2 else -0.05)
    nudged = round(min(MAX_SPEED, max(MIN_SPEED, nudged)), 2)
    pause = {"sentenceBreak": round(min(MAX_PAUSE_S, 0.45 + 0.1 * attempt), 2),
             "mediumBreak": round(min(MAX_PAUSE_S, 0.25 + 0.05 * attempt), 2)}
    return nudged, pause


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
                                 credit_factor=v.credit_factor))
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
        return audio.mean(axis=1).astype("float32"), int(sr)
