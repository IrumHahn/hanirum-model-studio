"""xAI Grok Imagine image generation/editing via Grok CLI auth."""

from __future__ import annotations

import base64
import json
import mimetypes
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from auth import get_session

API_BASE = "https://api.x.ai/v1"
DEFAULT_MODEL = "grok-imagine-image-2.0"
ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "output"
META_PATH = OUTPUT_DIR / "gallery.json"

VALID_ASPECT = {
    "1:1",
    "16:9",
    "9:16",
    "4:3",
    "3:4",
    "3:2",
    "2:3",
    "2:1",
    "1:2",
    "9:19.5",
    "19.5:9",
    "9:20",
    "20:9",
    "auto",
}

ASPECT_ALIASES = {
    "4:5": "3:4",
    "5:4": "4:3",
}


class ImagineError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, body: Any = None):
        super().__init__(message)
        self.status = status
        self.body = body


def _ensure_output() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if not META_PATH.exists():
        META_PATH.write_text("[]", encoding="utf-8")


def _load_gallery() -> list[dict[str, Any]]:
    _ensure_output()
    try:
        return json.loads(META_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def _save_gallery(items: list[dict[str, Any]]) -> None:
    _ensure_output()
    META_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


class ModerationError(ImagineError):
    def __init__(self):
        super().__init__(
            "Grok이 콘텐츠 정책에 따라 이미지를 차단했습니다. "
            "프리셋이나 추가 지시를 검토해 주세요. 차단된 요청은 다시 보내지 않습니다.",
            status=422,
        )


def _is_moderated(body: Any) -> bool:
    if isinstance(body, dict):
        if body.get("respect_moderation") is False or body.get("moderated") is True:
            return True
        return any(_is_moderated(body.get(k)) for k in ("error", "code", "message", "type", "detail", "finish_reason"))
    if isinstance(body, str):
        detail = body.lower().replace("_", " ").replace("-", " ")
        return any(term in detail for term in (
            "moderated", "moderation", "content policy", "content filter", "rejected by content",
            "safety filter", "policy violation", "safety violation", "nsfw",
        ))
    return False


def _api_request(method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    session = get_session()
    for attempt in range(2):
        req = urllib.request.Request(
            f"{API_BASE}{path}",
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {session.access_token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                result = json.loads(resp.read() or b"{}")
            return result
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = raw
            if _is_moderated(parsed):
                raise ModerationError() from exc
            if exc.code == 401:
                if attempt == 0:
                    renewed = get_session(force_refresh=True)
                    if renewed.access_token != session.access_token:
                        session = renewed
                        continue
                msg = "Grok 인증이 만료되었습니다. 터미널에서 grok login으로 다시 로그인해 주세요."
            elif exc.code == 403:
                msg = "Grok에서 요청을 거부했습니다(403). 계정의 이미지 모델 사용 권한을 확인해 주세요."
            else:
                detail = parsed
                if isinstance(parsed, dict):
                    detail = parsed.get("error") or parsed.get("message") or parsed
                msg = f"이미지 API 오류 ({exc.code}) · {str(detail)[:400]}"
            raise ImagineError(msg, status=exc.code, body=parsed) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ImagineError(f"네트워크 오류: {exc}") from exc


def _request_images(path: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Retry only when an API explicitly rejects an optional formatting field."""
    while True:
        try:
            response = _api_request("POST", path, payload)
            break
        except ImagineError as exc:
            detail = str(exc.body).lower()
            optional = ("aspect_ratio", "response_format") if path == "/images/edits" else ("response_format",)
            rejected = next((k for k in optional if k in payload and k in detail), None)
            if exc.status != 400 or not rejected:
                raise
            payload = {k: v for k, v in payload.items() if k != rejected}

    data = response.get("data") or []
    allowed = [item for item in data if not _is_moderated(item)]
    if _is_moderated(response) or (data and not allowed):
        raise ModerationError()
    return allowed


def _download_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def _slug(text: str, limit: int = 40) -> str:
    text = re.sub(r"[^a-zA-Z0-9가-힣_-]+", "-", text).strip("-")
    return (text[:limit] or "image").lower()


def normalize_aspect(aspect_ratio: str) -> str:
    ratio = (aspect_ratio or "3:4").strip()
    ratio = ASPECT_ALIASES.get(ratio, ratio)
    if ratio not in VALID_ASPECT:
        raise ImagineError(
            f"지원하지 않는 aspect_ratio: {aspect_ratio}. "
            f"허용: {', '.join(sorted(VALID_ASPECT))}"
        )
    return ratio


def _file_to_data_uri(path: Path) -> str:
    raw = path.read_bytes()
    mime, _ = mimetypes.guess_type(str(path))
    if not mime:
        mime = "image/png"
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def _persist_response_images(
    data: list[dict[str, Any]],
    *,
    prompt: str,
    model: str,
    aspect_ratio: str,
    source: str,
    source_id: str | None,
    title: str | None,
    character_id: str | None = None,
    mode: str = "generate",
) -> list[dict[str, Any]]:
    if not data:
        raise ImagineError("응답에 이미지가 없습니다.")

    now = datetime.now(timezone.utc).isoformat()
    gallery = _load_gallery()
    saved: list[dict[str, Any]] = []

    for item in data:
        image_id = uuid4().hex[:12]
        filename = (
            f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
            f"{_slug(title or source)}_{image_id}.png"
        )
        path = OUTPUT_DIR / filename

        if item.get("b64_json"):
            raw = base64.b64decode(item["b64_json"])
            mime = item.get("mime_type") or ""
            if "jpeg" in mime or "jpg" in mime:
                path = path.with_suffix(".jpg")
                filename = path.name
            path.write_bytes(raw)
        elif item.get("url"):
            raw = _download_bytes(item["url"])
            if raw[:3] == b"\xff\xd8\xff":
                path = path.with_suffix(".jpg")
                filename = path.name
            path.write_bytes(raw)
        else:
            raise ImagineError("이미지 페이로드에 b64_json/url 이 없습니다.", body=item)

        meta = {
            "id": image_id,
            "filename": filename,
            "path": str(path),
            "url": f"/output/{filename}",
            "created_at": now,
            "model": model,
            "aspect_ratio": aspect_ratio,
            "source": source,
            "source_id": source_id,
            "title": title or source,
            "prompt": prompt,
            "revised_prompt": item.get("revised_prompt"),
            "character_id": character_id,
            "mode": mode,
        }
        gallery.insert(0, meta)
        saved.append(meta)

    _save_gallery(gallery[:500])
    return saved


def generate_image(
    *,
    prompt: str,
    aspect_ratio: str = "3:4",
    model: str = DEFAULT_MODEL,
    n: int = 1,
    source: str = "custom",
    source_id: str | None = None,
    title: str | None = None,
    character_id: str | None = None,
) -> list[dict[str, Any]]:
    if not prompt.strip():
        raise ImagineError("프롬프트가 비어 있습니다.")
    aspect_ratio = normalize_aspect(aspect_ratio)
    n = max(1, min(int(n), 4))

    payload: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "n": n,
        "aspect_ratio": aspect_ratio,
        "response_format": "b64_json",
    }

    return _persist_response_images(
        _request_images("/images/generations", payload),
        prompt=prompt,
        model=model,
        aspect_ratio=aspect_ratio,
        source=source,
        source_id=source_id,
        title=title,
        character_id=character_id,
        mode="generate",
    )


def edit_image(
    *,
    prompt: str,
    reference_path: Path,
    model: str = DEFAULT_MODEL,
    aspect_ratio: str | None = "3:4",
    source: str = "edit",
    source_id: str | None = None,
    title: str | None = None,
    character_id: str | None = None,
) -> list[dict[str, Any]]:
    """Edit / restyle from a reference image (identity lock for characters)."""
    if not prompt.strip():
        raise ImagineError("프롬프트가 비어 있습니다.")
    if not reference_path.exists():
        raise ImagineError(f"참조 이미지가 없습니다: {reference_path}")

    # Single-image edit keeps source aspect; still send if multi-friendly
    ratio = normalize_aspect(aspect_ratio or "3:4") if aspect_ratio else "auto"
    data_uri = _file_to_data_uri(reference_path)

    payload: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "image": {"url": data_uri, "type": "image_url"},
        "response_format": "b64_json",
        "n": 1,
    }
    # aspect_ratio for multi-image; safe to include for single too in some versions
    if ratio and ratio != "auto":
        payload["aspect_ratio"] = ratio

    return _persist_response_images(
        _request_images("/images/edits", payload),
        prompt=prompt,
        model=model,
        aspect_ratio=ratio,
        source=source,
        source_id=source_id,
        title=title,
        character_id=character_id,
        mode="edit",
    )


def generate_or_edit(
    *,
    prompt: str,
    aspect_ratio: str = "3:4",
    model: str = DEFAULT_MODEL,
    n: int = 1,
    source: str = "custom",
    source_id: str | None = None,
    title: str | None = None,
    character_id: str | None = None,
    reference_path: Path | None = None,
) -> list[dict[str, Any]]:
    """If reference/character is provided, use edits for identity lock."""
    if reference_path is not None:
        return edit_image(
            prompt=prompt,
            reference_path=reference_path,
            model=model,
            aspect_ratio=aspect_ratio,
            source=source,
            source_id=source_id,
            title=title,
            character_id=character_id,
        )
    return generate_image(
        prompt=prompt,
        aspect_ratio=aspect_ratio,
        model=model,
        n=n,
        source=source,
        source_id=source_id,
        title=title,
        character_id=character_id,
    )


def list_gallery(limit: int = 60) -> list[dict[str, Any]]:
    items = _load_gallery()
    cleaned = []
    for item in items:
        p = OUTPUT_DIR / item.get("filename", "")
        if p.exists():
            cleaned.append(item)
    if len(cleaned) != len(items):
        _save_gallery(cleaned)
    return cleaned[:limit]


def get_gallery_item(image_id: str) -> dict[str, Any] | None:
    for item in list_gallery(limit=500):
        if item.get("id") == image_id:
            return item
    return None
