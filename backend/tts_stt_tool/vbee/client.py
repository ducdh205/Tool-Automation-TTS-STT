"""Vbee API (api-docs.vbee.vn): voices, text-to-speech and speech-to-text.

Synchronous (httpx); engines call it from a worker thread. Credentials travel only in the request headers
to Vbee's own hosts, never in a message, a log line or the audio download.
"""

from __future__ import annotations

import base64
import json
import math
import time
from dataclasses import dataclass
from typing import Any, Callable

import httpx

API = "https://api.vbee.vn"
VOICES_URL = "https://vbee.vn/api/public/v1/voices"
# Batch TTS insists on a webhook; this tool runs on a desktop that cannot receive one, so it polls instead.
FAKE_WEBHOOK = "https://example.com/vbee-webhook"
SAMPLE_RATE = 22050
SYNC_MAX_CHARS = 300
STT_SYNC_MAX_S = 9.5  # Vbee rejects sync STT at 10 s or more
TTS_POLL_S = 1.0
TTS_MAX_POLLS = 120
STT_POLL_S = 2.0
LINK_REFRESHES = 2  # audioLink lives 3 minutes; ask for a new one if the download is refused
BACKOFF_S = (2.0, 4.0, 8.0)  # 429: too many concurrent requests
# The voices API lists one ownership at a time: Vbee's own voices, the account's own, the community's.
VOICE_OWNERSHIPS = ("VBEE", "PERSONAL", "COMMUNITY")


class VbeeError(Exception):
    def __init__(self, code: str, status: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.message = message


class VbeeAuthError(VbeeError):
    """Token or App-Id rejected (401 / UNAUTHORIZED)."""


class VbeeWebhookRejected(VbeeError):
    """Vbee refused the request because of its webhook URL (the async mode cannot be used)."""


@dataclass
class VbeeVoice:
    code: str
    name: str
    gender: str | None
    demo: str | None
    credit_factor: float
    owner: str = "VBEE"  # one of VOICE_OWNERSHIPS


def jwt_exp(token: str) -> int | None:
    """The ``exp`` claim (unix seconds) of a JWT, read without checking the signature; None if absent."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        exp = json.loads(base64.urlsafe_b64decode(payload)).get("exp")
    except (IndexError, ValueError, AttributeError):
        return None
    return int(exp) if isinstance(exp, (int, float)) else None


def _error_of(r: httpx.Response) -> VbeeError:
    code, message = "HTTP_ERROR", ""
    try:
        body = r.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            code = str(err.get("code") or code)
            message = str(err.get("message") or "")
        elif isinstance(body.get("message"), str):
            message = body["message"]
    message = message or f"Vbee trả lỗi HTTP {r.status_code}"
    if r.status_code == 401 or code == "UNAUTHORIZED":
        return VbeeAuthError(code, r.status_code, message)
    if r.status_code == 400 and "webhook" in message.lower():
        return VbeeWebhookRejected(code, r.status_code, message)
    return VbeeError(code, r.status_code, message)


# error_code values of the public API that mean the App-Id or the token is wrong
_AUTH_CODES = {"401", "403", "2001"}


def _raise_body_error(body: dict[str, Any]) -> None:
    """The public API (vbee.vn/api/public) answers errors with HTTP 200 and {"status": 0, "error_code": ...}."""
    code = body.get("error_code")
    if code is None or body.get("status") not in (0, "0", None):
        return
    message = str(body.get("error_message") or f"Vbee báo lỗi {code}")
    if str(code) in _AUTH_CODES:
        raise VbeeAuthError(str(code), 401, message)
    raise VbeeError(str(code), 200, message)


class VbeeClient:
    def __init__(self, app_id: str, token: str, *, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep, timeout_s: float = 60.0) -> None:
        self._headers = {"Authorization": f"Bearer {token}", "App-Id": app_id}
        self._http = httpx.Client(transport=transport, timeout=timeout_s, follow_redirects=True)
        self._sleep = sleep

    # -- plumbing --------------------------------------------------------------
    def _send(self, method: str, url: str, *, auth: bool = True, **kw: Any) -> httpx.Response:
        """One call with Vbee's retry rules: 429 backs off 3 times, a network error is retried once."""
        headers = self._headers if auth else {}
        busy = net = 0
        while True:
            try:
                r = self._http.request(method, url, headers=headers, **kw)
            except httpx.TransportError as e:
                net += 1
                if net > 1:
                    raise VbeeError("NETWORK", 0, f"Không kết nối được Vbee: {type(e).__name__}") from None
                continue
            if r.status_code == 429 and busy < len(BACKOFF_S):
                self._sleep(BACKOFF_S[busy])
                busy += 1
                continue
            return r

    def _json(self, method: str, url: str, **kw: Any) -> dict[str, Any]:
        r = self._send(method, url, **kw)
        if r.status_code >= 400:
            raise _error_of(r)
        try:
            body = r.json()
        except ValueError:
            raise VbeeError("BAD_RESPONSE", r.status_code, "Vbee trả dữ liệu không đọc được") from None
        if not isinstance(body, dict):
            raise VbeeError("BAD_RESPONSE", r.status_code, "Vbee trả dữ liệu không đọc được")
        _raise_body_error(body)
        return body

    # -- voices ------------------------------------------------------------------
    def _voice_page(self, limit: int, cursor: str | None,
                    owner: str = "VBEE") -> tuple[list[VbeeVoice], str | None]:
        # The docs spell the filters both ways; Vbee ignores the one it does not know.
        params: dict[str, Any] = {"voiceOwnership": owner, "voice_ownership": owner,
                                  "languageCode": "vi-VN", "language_code": "vi-VN", "limit": limit}
        if cursor:
            params["cursor"] = cursor
        body = self._json("GET", VOICES_URL, params=params)
        result = body.get("result") or {}
        voices = [VbeeVoice(code=str(v["code"]), name=str(v.get("name") or v["code"]).strip(), gender=v.get("gender"),
                            demo=v.get("demo"), credit_factor=float(v.get("credit_factor") or 1), owner=owner)
                  for v in result.get("voices") or [] if isinstance(v, dict) and v.get("code")]
        pagination = result.get("pagination") or {}
        nxt = pagination.get("next_cursor") if pagination.get("has_next_page") else None
        return voices, nxt

    def voices(self) -> list[VbeeVoice]:
        """Every Vietnamese voice the account can speak: Vbee's, then its own, then the community's."""
        out: list[VbeeVoice] = []
        seen: set[str] = set()
        for owner in VOICE_OWNERSHIPS:
            cursor: str | None = None
            for _ in range(100):  # safety bound on pages
                page, cursor = self._voice_page(100, cursor, owner)
                out += [v for v in page if v.code not in seen]
                seen.update(v.code for v in page)
                if not cursor:
                    break
        return out

    def ping(self) -> None:
        """Cheapest authenticated call: raises VbeeAuthError / VbeeError when the credentials do not work."""
        self._voice_page(1, None)

    # -- text to speech ----------------------------------------------------------
    @staticmethod
    def _tts_body(text: str, voice_code: str, mode: str, speed: float, client_pause: dict | None) -> dict:
        body: dict[str, Any] = {"text": text, "voiceCode": voice_code, "mode": mode}
        if mode == "async":
            body["webhookUrl"] = FAKE_WEBHOOK
        body |= {"outputFormat": "wav", "sampleRate": SAMPLE_RATE, "speed": speed}
        if client_pause:
            body["clientPause"] = client_pause
        return body

    def _tts_link(self, request_id: str) -> str:
        for _ in range(TTS_MAX_POLLS):
            body = self._json("GET", f"{API}/v1/tts/requests/{request_id}")
            status = str(body.get("status") or "").upper()
            if body.get("audioLink") and status in ("COMPLETED", "SUCCESS", ""):
                return str(body["audioLink"])
            if status in ("FAILED", "FAILURE", "ERROR"):
                raise VbeeError("TTS_FAILED", 200, "Vbee không sinh được audio cho câu này")
            self._sleep(TTS_POLL_S)
        raise VbeeError("TIMEOUT", 0, f"Vbee chưa sinh xong sau {int(TTS_MAX_POLLS * TTS_POLL_S)} giây")

    def tts(self, text: str, voice_code: str, *, speed: float, client_pause: dict | None = None) -> bytes:
        """Batch (async) synthesis: submit with the placeholder webhook, poll, download the WAV."""
        body = self._json("POST", f"{API}/v1/tts", json=self._tts_body(text, voice_code, "async", speed, client_pause))
        request_id = body.get("requestId")
        if not request_id:
            raise VbeeError("BAD_RESPONSE", 200, "Vbee không trả requestId")
        for _ in range(LINK_REFRESHES + 1):
            link = self._tts_link(str(request_id))
            r = self._send("GET", link, auth=False)  # a CDN link: never send the credentials there
            if r.status_code < 400:
                return r.content
            if r.status_code not in (403, 404, 410):
                raise VbeeError("DOWNLOAD", r.status_code, f"Không tải được audio từ Vbee (HTTP {r.status_code})")
        raise VbeeError("DOWNLOAD", 403, "Link audio Vbee hết hạn, tải lại không được")

    def tts_sync(self, text: str, voice_code: str, *, speed: float, client_pause: dict | None = None) -> bytes:
        """Realtime synthesis: the audio comes back in the response (300 characters, few voices)."""
        if len(text) > SYNC_MAX_CHARS:
            raise VbeeError("TEXT_TOO_LONG", 400,
                            f"Câu dài quá {SYNC_MAX_CHARS} ký tự — Vbee chế độ sync không sinh được")
        r = self._send("POST", f"{API}/v1/tts", json=self._tts_body(text, voice_code, "sync", speed, client_pause))
        if r.status_code >= 400 or r.headers.get("content-type", "").startswith("application/json"):
            raise _error_of(r) if r.status_code >= 400 else VbeeError("BAD_RESPONSE", r.status_code,
                                                                    "Vbee không trả audio")
        return r.content

    # -- speech to text ------------------------------------------------------------
    def _stt_submit(self, wav: bytes, mode: str, webhook: bool) -> dict[str, Any]:
        data = {"mode": mode}
        if webhook:
            data["webhookUrl"] = FAKE_WEBHOOK
        return self._json("POST", f"{API}/v1/stt", data=data,
                          files={"audioContent": ("audio.wav", wav, "audio/wav")})

    @staticmethod
    def _transcript(body: dict[str, Any]) -> str | None:
        status = str(body.get("status") or "").upper()
        if status == "FAILED":
            raise VbeeError("STT_FAILED", 200, f"Vbee STT lỗi: {body.get('errorMessage') or 'không rõ lý do'}")
        if status == "COMPLETED" or (not status and "transcript" in body):
            return str(body.get("transcript") or "")
        return None

    def stt(self, wav: bytes, *, duration_s: float, timeout_s: float) -> str:
        mode = "sync" if duration_s < STT_SYNC_MAX_S else "async"
        try:
            body = self._stt_submit(wav, mode, webhook=False)
        except VbeeWebhookRejected:
            body = self._stt_submit(wav, mode, webhook=True)
        text = self._transcript(body)
        if text is not None:
            return text
        transcript_id = body.get("transcriptId")
        if not transcript_id:
            raise VbeeError("BAD_RESPONSE", 200, "Vbee STT không trả transcriptId")
        for _ in range(max(1, math.ceil(timeout_s / STT_POLL_S))):
            self._sleep(STT_POLL_S)
            text = self._transcript(self._json("GET", f"{API}/v1/stt/transcripts/{transcript_id}"))
            if text is not None:
                return text
        raise VbeeError("TIMEOUT", 0, f"Vbee STT chưa xong sau {timeout_s:g} giây")
