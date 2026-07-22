"""Grok CLI OIDC auth reader (~/.grok/auth.json)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AUTH_PATH = Path.home() / ".grok" / "auth.json"
TOKEN_URL = "https://auth.x.ai/oauth/token"


class AuthError(RuntimeError):
    """Raised when Grok CLI credentials are missing or unusable."""


@dataclass
class GrokSession:
    access_token: str
    email: str | None
    expires_at: str | None
    auth_mode: str | None
    path: Path


def _parse_expires_at(value: str | None) -> float | None:
    if not value:
        return None
    try:
        # e.g. 2026-07-21T18:37:25.561201Z
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.timestamp()
    except ValueError:
        return None


def _load_raw() -> dict[str, Any]:
    if not AUTH_PATH.exists():
        raise AuthError(
            "Grok CLI 로그인이 필요합니다. 터미널에서 `grok login` 실행 후 다시 시도하세요."
        )
    try:
        data = json.loads(AUTH_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise AuthError(f"auth.json 파싱 실패: {exc}") from exc
    if not isinstance(data, dict) or not data:
        raise AuthError("auth.json 이 비어 있습니다. `grok login` 을 실행하세요.")
    return data


def _pick_entry(data: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    # Prefer newest by create_time / expires_at
    items = list(data.items())

    def sort_key(item: tuple[str, Any]) -> str:
        entry = item[1] if isinstance(item[1], dict) else {}
        return str(entry.get("create_time") or entry.get("expires_at") or "")

    items.sort(key=sort_key, reverse=True)
    key, entry = items[0]
    if not isinstance(entry, dict) or not entry.get("key"):
        raise AuthError("유효한 access token 을 찾지 못했습니다. `grok login` 을 실행하세요.")
    return key, entry


def _try_refresh(entry_key: str, entry: dict[str, Any]) -> dict[str, Any] | None:
    refresh = entry.get("refresh_token")
    client_id = entry.get("oidc_client_id")
    if not refresh or not client_id:
        return None

    body = urllib.parse.urlencode(
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh,
            "client_id": client_id,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError):
        return None

    access = payload.get("access_token")
    if not access:
        return None

    entry = dict(entry)
    entry["key"] = access
    if payload.get("refresh_token"):
        entry["refresh_token"] = payload["refresh_token"]
    expires_in = payload.get("expires_in")
    if expires_in:
        exp = datetime.fromtimestamp(time.time() + int(expires_in), tz=timezone.utc)
        entry["expires_at"] = exp.isoformat().replace("+00:00", "Z")

    # Persist updated tokens back to auth.json
    try:
        data = _load_raw()
        data[entry_key] = entry
        AUTH_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass
    return entry


def get_session(force_refresh: bool = False) -> GrokSession:
    data = _load_raw()
    entry_key, entry = _pick_entry(data)

    expires_ts = _parse_expires_at(entry.get("expires_at"))
    almost_expired = expires_ts is not None and expires_ts <= time.time() + 120
    if force_refresh or almost_expired:
        refreshed = _try_refresh(entry_key, entry)
        if refreshed:
            entry = refreshed
        elif almost_expired:
            # Still try current token; if it fails API will error.
            pass

    return GrokSession(
        access_token=str(entry["key"]),
        email=entry.get("email"),
        expires_at=entry.get("expires_at"),
        auth_mode=entry.get("auth_mode"),
        path=AUTH_PATH,
    )


def auth_status() -> dict[str, Any]:
    try:
        session = get_session()
        expires_ts = _parse_expires_at(session.expires_at)
        remaining = None
        if expires_ts is not None:
            remaining = max(0, int(expires_ts - time.time()))
        return {
            "ok": True,
            "email": session.email,
            "auth_mode": session.auth_mode,
            "expires_at": session.expires_at,
            "seconds_remaining": remaining,
            "auth_path": str(session.path),
        }
    except AuthError as exc:
        return {"ok": False, "error": str(exc), "auth_path": str(AUTH_PATH)}
