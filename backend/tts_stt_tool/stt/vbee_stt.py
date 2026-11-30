"""Vbee cloud STT behind the SttEngine interface (Block 1 audio check)."""

from __future__ import annotations

import asyncio
import io
import wave
from typing import Callable

import numpy as np

from tts_stt_tool.stt.wyoming_client import CHANNELS, RATE, WIDTH, SttError, to_pcm16
from tts_stt_tool.vbee.client import VbeeAuthError, VbeeClient, VbeeError


def to_wav(audio: np.ndarray, sr: int) -> tuple[bytes, float]:
    """16 kHz mono PCM16 WAV (a rate Vbee accepts) and its duration in seconds."""
    pcm = to_pcm16(audio, sr)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(CHANNELS)
        w.setsampwidth(WIDTH)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return buf.getvalue(), len(pcm) / (WIDTH * RATE)


class VbeeStt:
    def __init__(self, client_factory: Callable[[], VbeeClient], timeout_s: float = 30.0) -> None:
        self._client = client_factory
        self.timeout_s = timeout_s

    async def transcribe(self, audio: np.ndarray, sr: int) -> str:
        wav, duration = to_wav(audio, sr)
        try:
            return await asyncio.to_thread(self._client().stt, wav, duration_s=duration, timeout_s=self.timeout_s)
        except VbeeAuthError as e:
            raise SttError(f"Token/App-Id Vbee không hợp lệ hoặc đã hết hạn ({e})", auth=True) from e
        except VbeeError as e:
            raise SttError(str(e)) from e
