"""Vbee API (api-docs.vbee.vn): voices, text-to-speech and speech-to-text."""

from __future__ import annotations

import base64
import json


def jwt_exp(token: str) -> int | None:
    """The ``exp`` claim (unix seconds) of a JWT, read without checking the signature; None if absent."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        exp = json.loads(base64.urlsafe_b64decode(payload)).get("exp")
    except (IndexError, ValueError, AttributeError):
        return None
    return int(exp) if isinstance(exp, (int, float)) else None
