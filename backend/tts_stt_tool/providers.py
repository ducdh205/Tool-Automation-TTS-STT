"""Which TTS / STT engine is in use, and switching between them while the tool runs."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from tts_stt_tool.vbee.client import VbeeAuthError, VbeeClient, VbeeError, jwt_exp

if TYPE_CHECKING:
    from tts_stt_tool.api.app import AppContext

TTS_PROVIDERS = ("vieneu", "vbee")
STT_PROVIDERS = ("wyoming", "vbee")
NAMES = {"vieneu": "VieNeu", "vbee": "Vbee", "wyoming": "Wyoming"}
NOT_CONNECTED = "Chưa kết nối Vbee"
CONNECTED = "Đã kết nối Vbee"
BAD_CREDENTIALS = "Token/App-Id Vbee không hợp lệ hoặc đã hết hạn"
NEED_CREDENTIALS = "Nhập App-Id và Token Vbee"
_LOG = logging.getLogger(__name__)


def vbee_ready(ctx: AppContext) -> bool:
    return bool(ctx.settings.vbee_app_id and ctx.settings.vbee_token)


def vbee_client(ctx: AppContext, app_id: str | None = None, token: str | None = None) -> VbeeClient:
    """A client with the given credentials, else the saved ones (read now, so a new token applies at once)."""
    return VbeeClient(app_id if app_id is not None else ctx.settings.vbee_app_id,
                      token if token is not None else ctx.settings.vbee_token, transport=ctx.vbee_transport)


def _build(ctx: AppContext, kind: str, provider: str) -> Any:
    s = ctx.settings
    if kind == "tts":
        if provider == "vbee":
            from tts_stt_tool.tts.vbee_engine import VbeeTts

            return VbeeTts(lambda: vbee_client(ctx))
        from tts_stt_tool.tts.vieneu_engine import VieneuEngine

        return VieneuEngine(device=s.tts_device)  # the model loads on first use
    if provider == "vbee":
        from tts_stt_tool.stt.vbee_stt import VbeeStt

        return VbeeStt(lambda: vbee_client(ctx), timeout_s=s.stt_timeout_s)
    from tts_stt_tool.stt.wyoming_client import WyomingStt

    return WyomingStt(s.wyoming_host, s.wyoming_port, s.stt_timeout_s)


def engine(ctx: AppContext, kind: str, provider: str) -> Any:
    """The engine for ``provider``, built once and kept (switching back never reloads a model)."""
    key = (kind, provider)
    if key not in ctx.engines:
        ctx.engines[key] = _build(ctx, kind, provider)
    return ctx.engines[key]


def use_providers(ctx: AppContext, tts: str, stt: str) -> None:
    ctx.settings.tts_provider = tts
    ctx.settings.stt_provider = stt
    ctx.tts = engine(ctx, "tts", tts)
    ctx.stt = engine(ctx, "stt", stt)
    ctx.voices = None


async def check_vbee(ctx: AppContext, app_id: str, token: str) -> tuple[bool, str]:
    """Try the credentials with the cheapest authenticated call; (ok, message for the page)."""
    try:
        await asyncio.to_thread(vbee_client(ctx, app_id, token).ping)
    except VbeeAuthError as e:
        return False, f"{BAD_CREDENTIALS} ({e})"
    except VbeeError as e:
        return False, str(e)
    return True, CONNECTED


async def refresh_vbee_status(ctx: AppContext) -> None:
    """At startup: check the saved credentials once so the page shows whether Vbee is reachable."""
    ok, message = await check_vbee(ctx, ctx.settings.vbee_app_id, ctx.settings.vbee_token)
    ctx.vbee_status = {"ok": ok, "message": message}
    if not ok:
        _LOG.warning("vbee: %s", message)


def vbee_health(ctx: AppContext) -> dict[str, Any]:
    tts = ctx.engines.get(("tts", "vbee"))
    return {**ctx.vbee_status, "token_exp": jwt_exp(ctx.settings.vbee_token) if ctx.settings.vbee_token else None,
            "has_central": getattr(tts, "has_central", True)}
