"""Grok CLI OIDC auth reader (~/.grok/auth.json)."""

from __future__ import annotations

import json
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

AUTH_PATH = Path.home() / ".grok" / "auth.json"
_refresh_lock = threading.Lock()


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


def _refresh_via_cli(previous_token: str) -> dict[str, Any]:
    """Let Grok renew its own session and handle refresh-token rotation."""
    with _refresh_lock:
        _, current = _pick_entry(_load_raw())
        if current["key"] != previous_token:
            return current
        try:
            subprocess.run(
                ["grok", "models"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
        # The CLI may exit successfully with an expired session. Check the file.
        _, current = _pick_entry(_load_raw())
        return current


def get_session(force_refresh: bool = False) -> GrokSession:
    _, entry = _pick_entry(_load_raw())
    expires_ts = _parse_expires_at(entry.get("expires_at"))
    if force_refresh or (expires_ts is not None and expires_ts <= time.time() + 120):
        entry = _refresh_via_cli(entry["key"])
        expires_ts = _parse_expires_at(entry.get("expires_at"))
        if expires_ts is not None and expires_ts <= time.time():
            raise AuthError("Grok 로그인이 만료되었습니다. 터미널에서 grok login으로 다시 로그인해 주세요.")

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
