import json

import httpx
import pytest

from backend.tests.helpers import make_jwt
from tts_stt_tool.vbee.client import (
    FAKE_WEBHOOK, VbeeAuthError, VbeeClient, VbeeError, VbeeWebhookRejected, jwt_exp,
)

TOKEN = "tok.secret.value"


class Api:
    """Scripted Vbee: ``routes`` maps "METHOD path" to a list of responses served in order."""

    def __init__(self, routes):
        self.routes = {k: list(v) for k, v in routes.items()}
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = f"{request.method} {request.url.host}{request.url.path}"
        queue = self.routes.get(key)
        if not queue:
            return httpx.Response(599, json={"error": {"code": "TEST", "message": f"no route {key}"}})
        r = queue.pop(0) if len(queue) > 1 else queue[0]
        return r() if callable(r) else r

    def sent(self, key):
        return [r for r in self.requests if f"{r.method} {r.url.host}{r.url.path}" == key]


def client(api, **kw):
    return VbeeClient("app", TOKEN, transport=httpx.MockTransport(api), sleep=lambda s: None, **kw)


def voice(code, name):
    return {"code": code, "name": name, "gender": "female", "demo": f"https://cdn/{code}.mp3", "credit_factor": 1}


def page(voices, cursor=None):
    return httpx.Response(200, json={"status": 1, "result": {
        "pagination": {"has_next_page": cursor is not None, "next_cursor": cursor}, "voices": voices}})


VOICES = "GET vbee.vn/api/public/v1/voices"
TTS = "POST api.vbee.vn/v1/tts"
STT = "POST api.vbee.vn/v1/stt"


def test_sends_auth_headers_and_pages_voices():
    api = Api({VOICES: [page([voice("hn_female_ngochuyen_full_48k-fhg", "HN - Ngọc Huyền")], "CUR2"),
                        page([voice("hue_female_huonggiang_full_48k-fhg", "Huế - Hương Giang")])]})
    voices = client(api).voices()
    assert [v.code for v in voices] == ["hn_female_ngochuyen_full_48k-fhg", "hue_female_huonggiang_full_48k-fhg"]
    assert voices[0].name == "HN - Ngọc Huyền" and voices[0].demo.endswith(".mp3") and voices[0].credit_factor == 1
    first, second = api.requests[:2]
    assert first.headers["authorization"] == f"Bearer {TOKEN}" and first.headers["app-id"] == "app"
    q = first.url.params
    assert q["voiceOwnership"] == q["voice_ownership"] == "VBEE"
    assert q["languageCode"] == q["language_code"] == "vi-VN"
    assert second.url.params["cursor"] == "CUR2"


def test_voices_list_vbee_personal_and_community_voices_once_each():
    api = Api({VOICES: [page([voice("hn_female_ngochuyen_full_48k-fhg", "HN - Ngọc Huyền")]),
                        page([voice("n_hungyen_male_x_vc", "Giọng hưng yên ")]),
                        page([voice("n_hanoi_female_y_vc", "Thảo Linh")], "C2"),
                        page([voice("s_hochiminh_male_z_vc", "Thanh Từ"), voice("n_hungyen_male_x_vc", "dup")])]})
    voices = client(api).voices()
    assert [(v.code, v.owner) for v in voices] == [
        ("hn_female_ngochuyen_full_48k-fhg", "VBEE"), ("n_hungyen_male_x_vc", "PERSONAL"),
        ("n_hanoi_female_y_vc", "COMMUNITY"), ("s_hochiminh_male_z_vc", "COMMUNITY")]
    assert voices[1].name == "Giọng hưng yên"
    assert [r.url.params["voiceOwnership"] for r in api.requests] == ["VBEE", "PERSONAL", "COMMUNITY", "COMMUNITY"]
    assert api.requests[3].url.params["cursor"] == "C2"


def test_401_raises_auth_error_without_token_in_message():
    api = Api({VOICES: [httpx.Response(401, json={"error": {"code": "UNAUTHORIZED", "message": "Unauthorized"}})]})
    with pytest.raises(VbeeAuthError) as e:
        client(api).ping()
    assert TOKEN not in str(e.value) and e.value.status == 401
    assert api.requests[0].url.params["limit"] == "1"


@pytest.mark.parametrize("body, message", [
    ({"error_code": 2001, "error_message": "App is not found", "status": 0}, "App is not found"),
    ({"status": 0, "error_code": 401, "error_message": "Unauthorized"}, "Unauthorized"),
])
def test_http_200_with_error_body_is_an_auth_error(body, message):
    # The public voices API answers bad credentials with HTTP 200 and {"status": 0, "error_code": ...}
    api = Api({VOICES: [httpx.Response(200, json=body)]})
    with pytest.raises(VbeeAuthError) as e:
        client(api).ping()
    assert message in str(e.value) and TOKEN not in str(e.value)


def test_http_200_with_other_error_code_is_a_vbee_error():
    api = Api({VOICES: [httpx.Response(200, json={"status": 0, "error_code": 5000, "error_message": "Hệ thống bận"})]})
    with pytest.raises(VbeeError) as e:
        client(api).ping()
    assert not isinstance(e.value, VbeeAuthError) and str(e.value) == "Hệ thống bận"


def test_400_raises_vbee_error_with_vbee_message():
    api = Api({TTS: [httpx.Response(400, json={"error": {"code": "BAD_REQUEST", "message": "Không đủ ký tự"}})]})
    with pytest.raises(VbeeError) as e:
        client(api).tts("xin chào", "hn_x", speed=1.0)
    assert str(e.value) == "Không đủ ký tự" and e.value.code == "BAD_REQUEST" and e.value.status == 400


def test_webhook_rejection_is_its_own_error():
    msg = "webhookUrl must be defined at path webhookUrl"
    api = Api({TTS: [httpx.Response(400, json={"error": {"code": "BAD_REQUEST", "message": msg}})]})
    with pytest.raises(VbeeWebhookRejected):
        client(api).tts("xin chào", "hn_x", speed=1.0)


def _tts_routes(*downloads):
    return {
        TTS: [httpx.Response(200, json={"requestId": "R1", "status": "PROCESSING"})],
        "GET api.vbee.vn/v1/tts/requests/R1": [
            httpx.Response(200, json={"requestId": "R1", "status": "PROCESSING"}),
            httpx.Response(200, json={"requestId": "R1", "status": "COMPLETED", "audioLink": "https://cdn.vbee/a1.wav"}),
            httpx.Response(200, json={"requestId": "R1", "status": "COMPLETED", "audioLink": "https://cdn.vbee/a1.wav"}),
        ],
        "GET cdn.vbee/a1.wav": list(downloads),
    }


def test_tts_async_polls_then_downloads():
    api = Api(_tts_routes(httpx.Response(200, content=b"RIFFdata")))
    assert client(api).tts("xin chào", "hue_x", speed=1.1, client_pause={"sentenceBreak": 0.55}) == b"RIFFdata"
    body = json.loads(api.sent(TTS)[0].content)
    assert body == {"text": "xin chào", "voiceCode": "hue_x", "mode": "async", "webhookUrl": FAKE_WEBHOOK,
                    "outputFormat": "wav", "sampleRate": 22050, "speed": 1.1, "clientPause": {"sentenceBreak": 0.55}}
    assert len(api.sent("GET api.vbee.vn/v1/tts/requests/R1")) == 2


def test_audio_download_never_carries_credentials():
    api = Api(_tts_routes(httpx.Response(200, content=b"RIFFdata")))
    client(api).tts("xin chào", "hue_x", speed=1.0)
    dl = api.sent("GET cdn.vbee/a1.wav")[0]
    assert "authorization" not in dl.headers and "app-id" not in dl.headers


def test_tts_expired_link_is_refreshed():
    api = Api(_tts_routes(httpx.Response(403), httpx.Response(200, content=b"RIFFnew")))
    assert client(api).tts("xin chào", "hue_x", speed=1.0) == b"RIFFnew"
    assert len(api.sent("GET api.vbee.vn/v1/tts/requests/R1")) == 3


def test_tts_failed_status_raises():
    api = Api({TTS: [httpx.Response(200, json={"requestId": "R1", "status": "PROCESSING"})],
               "GET api.vbee.vn/v1/tts/requests/R1": [httpx.Response(200, json={"requestId": "R1", "status": "FAILED"})]})
    with pytest.raises(VbeeError):
        client(api).tts("xin chào", "hue_x", speed=1.0)


def test_tts_sync_returns_audio_bytes():
    api = Api({TTS: [httpx.Response(200, content=b"RIFFsync", headers={"content-type": "audio/wav"})]})
    assert client(api).tts_sync("xin chào", "hn_x", speed=1.0) == b"RIFFsync"
    body = json.loads(api.requests[0].content)
    assert body["mode"] == "sync" and "webhookUrl" not in body and body["outputFormat"] == "wav"


def test_tts_sync_rejects_long_text_without_network():
    api = Api({})
    with pytest.raises(VbeeError) as e:
        client(api).tts_sync("a" * 301, "hn_x", speed=1.0)
    assert e.value.code == "TEXT_TOO_LONG" and api.requests == []


def test_429_retries_then_succeeds():
    busy = httpx.Response(429, json={"error": {"code": "TTS_CCR_MAX_LIMIT_REACHED", "message": "busy"}})
    api = Api({VOICES: [busy, busy, page([voice("hn_a", "A")])]})
    assert [v.code for v in client(api).voices()] == ["hn_a"]
    assert len(api.requests) == 3 + 2  # then one page each of PERSONAL and COMMUNITY


def test_429_gives_up_after_three_retries():
    busy = httpx.Response(429, json={"error": {"code": "TTS_CCR_MAX_LIMIT_REACHED", "message": "busy"}})
    api = Api({VOICES: [busy]})
    with pytest.raises(VbeeError) as e:
        client(api).ping()
    assert e.value.status == 429 and len(api.requests) == 4


def test_network_error_retries_once_then_raises():
    calls = []

    def boom(request):
        calls.append(request)
        raise httpx.ConnectError("down", request=request)

    c = VbeeClient("app", TOKEN, transport=httpx.MockTransport(boom), sleep=lambda s: None)
    with pytest.raises(VbeeError) as e:
        c.ping()
    assert e.value.code == "NETWORK" and len(calls) == 2 and TOKEN not in str(e.value)


def _form(request):
    return request.content.decode("latin-1")


def test_stt_short_audio_uses_sync():
    api = Api({STT: [httpx.Response(200, json={"transcriptId": "T", "status": "COMPLETED", "transcript": "bật điều hòa"})]})
    assert client(api).stt(b"RIFFwav", duration_s=3.0, timeout_s=30) == "bật điều hòa"
    form = _form(api.requests[0])
    assert 'name="mode"\r\n\r\nsync' in form and 'name="audioContent"' in form and "RIFFwav" in form


def test_stt_long_audio_uses_async_and_polls():
    api = Api({STT: [httpx.Response(200, json={"transcriptId": "T1", "status": "PENDING"})],
               "GET api.vbee.vn/v1/stt/transcripts/T1": [
                   httpx.Response(200, json={"transcriptId": "T1", "status": "PROCESSING"}),
                   httpx.Response(200, json={"transcriptId": "T1", "status": "COMPLETED", "transcript": "dài"})]})
    assert client(api).stt(b"RIFFwav", duration_s=12.0, timeout_s=30) == "dài"
    assert 'name="mode"\r\n\r\nasync' in _form(api.requests[0])


def test_stt_async_resends_with_webhook_when_required():
    rejected = httpx.Response(400, json={"error": {"code": "BAD_REQUEST", "message": "webhookUrl must be defined"}})
    api = Api({STT: [rejected, httpx.Response(200, json={"transcriptId": "T", "status": "COMPLETED", "transcript": "ok"})]})
    assert client(api).stt(b"RIFFwav", duration_s=12.0, timeout_s=30) == "ok"
    assert FAKE_WEBHOOK in _form(api.requests[1])


def test_stt_failed_raises_with_error_message():
    api = Api({STT: [httpx.Response(200, json={"transcriptId": "T1", "status": "PENDING"})],
               "GET api.vbee.vn/v1/stt/transcripts/T1": [
                   httpx.Response(200, json={"transcriptId": "T1", "status": "FAILED", "errorMessage": "audio hỏng"})]})
    with pytest.raises(VbeeError) as e:
        client(api).stt(b"RIFFwav", duration_s=12.0, timeout_s=30)
    assert "audio hỏng" in str(e.value)


def test_stt_async_times_out():
    api = Api({STT: [httpx.Response(200, json={"transcriptId": "T1", "status": "PENDING"})],
               "GET api.vbee.vn/v1/stt/transcripts/T1": [httpx.Response(200, json={"status": "PROCESSING"})]})
    with pytest.raises(VbeeError) as e:
        client(api).stt(b"RIFFwav", duration_s=12.0, timeout_s=6)
    assert e.value.code == "TIMEOUT"


def test_jwt_exp():
    assert jwt_exp(make_jwt(exp=123)) == 123
    assert jwt_exp(make_jwt()) is None
    assert jwt_exp("garbage") is None
