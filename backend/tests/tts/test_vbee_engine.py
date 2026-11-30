import io

import numpy as np
import pytest
import soundfile as sf

from tts_stt_tool.tts.vbee_engine import SYNC_VOICES, VbeeTts
from tts_stt_tool.vbee.client import VbeeError, VbeeVoice, VbeeWebhookRejected


def wav_bytes(sr=22050, n=2205, channels=1):
    buf = io.BytesIO()
    data = np.zeros((n, channels), dtype="float32") + 0.1
    sf.write(buf, data, sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


class FakeClient:
    def __init__(self, voices=None, async_error=None, sync_error=None):
        self._voices = voices or []
        self.async_error = async_error
        self.sync_error = sync_error
        self.calls: list[tuple] = []

    def voices(self):
        return list(self._voices)

    def tts(self, text, voice_code, *, speed, client_pause=None):
        self.calls.append(("async", voice_code, speed, client_pause))
        if self.async_error:
            raise self.async_error
        return wav_bytes()

    def tts_sync(self, text, voice_code, *, speed, client_pause=None):
        self.calls.append(("sync", voice_code, speed, client_pause))
        if self.sync_error:
            raise self.sync_error
        return wav_bytes(channels=2)


def v(code, name="N", credit=1.0):
    return VbeeVoice(code=code, name=name, gender="female", demo=f"https://cdn/{code}.mp3", credit_factor=credit)


def engine(fake):
    return VbeeTts(lambda: fake)


def test_voices_carry_region_from_code_prefix():
    eng = engine(FakeClient([v("hn_a", "HN - A"), v("hue_b"), v("sg_c", credit=2), v("en_d")]))
    got = eng.voices()
    assert [(x.id, x.region) for x in got] == [("hn_a", "Bắc"), ("hue_b", "Trung"), ("sg_c", "Nam"), ("en_d", None)]
    assert got[0].label == "HN - A" and got[0].demo == "https://cdn/hn_a.mp3" and got[2].credit_factor == 2
    assert eng.label_for("hn_a") == "HN - A" and eng.label_for("zz") is None
    assert eng.version == "vbee-v1" and eng.native_speed is True and eng.has_central is True


def test_synthesize_returns_float_mono_and_sr():
    audio, sr = engine(FakeClient()).synthesize("x", "hn_a", 0, speed=1.0)
    assert audio.dtype == np.float32 and audio.ndim == 1 and sr == 22050


def test_attempts_vary_speed_and_pause():
    fake = FakeClient()
    eng = engine(fake)
    eng.synthesize("x", "hn_a", 0, speed=1.0)
    eng.synthesize("x", "hn_a", 1, speed=1.0)
    eng.synthesize("x", "hn_a", 2, speed=1.3)
    assert [c[2:] for c in fake.calls] == [(1.0, None), (1.05, {"sentenceBreak": 0.55, "mediumBreak": 0.3}),
                                          (1.25, {"sentenceBreak": 0.65, "mediumBreak": 0.35})]


def test_pause_is_capped():
    fake = FakeClient()
    engine(fake).synthesize("x", "hn_a", 9, speed=1.3)
    _, _, speed, pause = fake.calls[0]
    assert speed == 1.3 and pause == {"sentenceBreak": 1.0, "mediumBreak": 0.7}


def test_webhook_rejection_falls_back_to_sync_and_stays_there():
    fake = FakeClient([v(SYNC_VOICES[0]), v("hue_b"), v("hn_other")],
                      async_error=VbeeWebhookRejected("BAD_REQUEST", 400, "webhookUrl must be defined"))
    eng = engine(fake)
    audio, sr = eng.synthesize("x", SYNC_VOICES[0], 0, speed=1.0)
    assert audio.ndim == 1 and sr == 22050  # stereo folded to mono
    eng.synthesize("y", SYNC_VOICES[0], 0, speed=1.0)
    assert [c[0] for c in fake.calls] == ["async", "sync", "sync"]
    assert eng.mode == "sync" and eng.has_central is False
    assert [x.id for x in eng.voices()] == [SYNC_VOICES[0]]


def test_unknown_voice_surfaces_vbee_error():
    eng = engine(FakeClient(async_error=VbeeError("BAD_REQUEST", 400, "voiceCode không tồn tại")))
    with pytest.raises(VbeeError, match="voiceCode không tồn tại"):
        eng.synthesize("x", "gone", 0, speed=1.0)


def test_label_for_loads_the_voice_list_once_when_needed():
    fake = FakeClient([v("hn_a", "HN - A")])
    calls = []
    original = fake.voices
    fake.voices = lambda: (calls.append(1), original())[1]
    eng = engine(fake)
    assert eng.label_for("hn_a") == "HN - A" and eng.label_for("zz") is None
    assert calls == [1]


def test_default_voices_pick_one_per_region_preferring_known_voices():
    eng = engine(FakeClient([v("hn_x"), v("hn_female_ngochuyen_full_48k-fhg"), v("hue_y"), v("hue_z"),
                             v("sg_w"), v("en_q")]))
    assert eng.default_voices() == {"voice": "hn_female_ngochuyen_full_48k-fhg", "voice_trung": "hue_y",
                                    "voice_nam": "sg_w"}


def test_default_voices_in_sync_mode_have_no_central_voice():
    eng = engine(FakeClient([v("hn_x"), v("hue_y"), *[v(c) for c in SYNC_VOICES]]))
    eng.mode = "sync"
    assert eng.default_voices() == {"voice": SYNC_VOICES[0], "voice_trung": None, "voice_nam": SYNC_VOICES[2]}
