import asyncio
import io

import numpy as np
import pytest
import soundfile as sf

from tts_stt_tool.stt.vbee_stt import VbeeStt
from tts_stt_tool.stt.wyoming_client import SttError
from tts_stt_tool.vbee.client import VbeeAuthError, VbeeError


class FakeClient:
    def __init__(self, answer="bật đèn", error=None):
        self.answer, self.error = answer, error
        self.calls: list[tuple[bytes, float, float]] = []

    def stt(self, wav, *, duration_s, timeout_s):
        self.calls.append((wav, duration_s, timeout_s))
        if self.error:
            raise self.error
        return self.answer


def tone(seconds, sr):
    return (np.sin(np.linspace(0, 100, int(seconds * sr))) * 0.3).astype("float32")


def test_sends_wav_with_duration():
    fake = FakeClient()
    assert asyncio.run(VbeeStt(lambda: fake, timeout_s=12).transcribe(tone(3, 16000), 16000)) == "bật đèn"
    wav, duration, timeout = fake.calls[0]
    assert wav[:4] == b"RIFF" and duration == pytest.approx(3.0) and timeout == 12
    data, sr = sf.read(io.BytesIO(wav))
    assert sr == 16000 and len(data) == 48000


def test_resamples_to_16k():
    fake = FakeClient()
    asyncio.run(VbeeStt(lambda: fake).transcribe(tone(2, 24000), 24000))
    wav, duration, _ = fake.calls[0]
    assert sf.info(io.BytesIO(wav)).samplerate == 16000 and duration == pytest.approx(2.0, abs=0.01)


def test_errors_become_stt_error():
    stt = VbeeStt(lambda: FakeClient(error=VbeeError("STT_FAILED", 200, "Vbee STT lỗi: hỏng")))
    with pytest.raises(SttError, match="hỏng") as e:
        asyncio.run(stt.transcribe(tone(1, 16000), 16000))
    assert e.value.auth is False


def test_auth_error_is_flagged():
    stt = VbeeStt(lambda: FakeClient(error=VbeeAuthError("UNAUTHORIZED", 401, "Unauthorized")))
    with pytest.raises(SttError) as e:
        asyncio.run(stt.transcribe(tone(1, 16000), 16000))
    assert e.value.auth is True
