"""TTS engine interface."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass
class VoiceInfo:
    id: str
    label: str
    region: str | None = None  # "Bắc" | "Trung" | "Nam" when the engine knows it (Vbee); VieNeu puts it in the label
    demo: str | None = None  # a ready-made sample URL (Vbee), played instead of synthesizing a preview
    credit_factor: float | None = None  # Vbee: credits charged per character
    group: str | None = None  # Vbee: whose voice it is ("Vbee" | "Của tôi" | "Cộng đồng")


class TtsEngine(Protocol):
    version: str

    def voices(self) -> list[VoiceInfo]: ...

    def synthesize(self, text: str, voice: str, attempt: int) -> tuple[np.ndarray, int]:
        """Return (mono float32 audio, sample rate). ``attempt > 0`` must vary the output.

        An engine with ``native_speed = True`` also takes ``speed=`` and applies it itself; the cache then
        skips its own time-stretch.
        """
        ...
