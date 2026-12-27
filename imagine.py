"""One Grok Imagine request per shot, using the local Grok CLI session."""
import base64
import binascii
import json
import urllib.error
import urllib.request
from io import BytesIO

from PIL import Image, UnidentifiedImageError

from auth import get_session
from prompt_engine import Styling

API_BASE = "https://api.x.ai/v1"
MODEL = "grok-imagine-image-2.0"


class ImagineError(RuntimeError):
    pass


class ModerationError(ImagineError):
    def __init__(self):
        super().__init__("Grok이 이번 화보를 콘텐츠 정책에 따라 차단했습니다. 생성 사용량은 기록될 수 있습니다.")


def _is_moderated(body):
    if isinstance(body, dict):
        if body.get("respect_moderation") is False or body.get("moderated") is True:
            return True
        return any(_is_moderated(body.get(k)) for k in
                   ("error", "code", "message", "type", "detail", "finish_reason"))
    if isinstance(body, str):
        detail = body.lower().replace("_", " ").replace("-", " ")
        return any(term in detail for term in (
            "moderated", "moderation", "content policy", "content filter", "rejected by content",
            "safety filter", "policy violation", "safety violation", "nsfw",
        ))
    return False


def _request(path, payload):
    token = get_session().access_token
    data = json.dumps(payload).encode()
    for attempt in range(2):
        req = urllib.request.Request(API_BASE + path, data=data, headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        })
        try:
            with urllib.request.urlopen(req, timeout=180) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode(errors="replace")
            try:
                body = json.loads(raw)
            except ValueError:
                body = raw
            if _is_moderated(body):
                raise ModerationError() from exc
            if exc.code == 401 and attempt == 0:
                new_token = get_session(force_refresh=True).access_token
                if new_token != token:
                    token = new_token
                    continue
            message = {
                401: "Grok 로그인이 만료됐습니다. Mac 터미널에서 grok login을 실행해 주세요.",
                402: "Grok 계정의 사용 가능 잔액을 확인해 주세요.",
                403: "이 계정의 Grok Imagine 사용 권한을 확인해 주세요.",
                429: "Grok 이용 한도에 도달했습니다. 계정에서 남은 사용량을 확인해 주세요.",
            }.get(exc.code, f"Grok이 이미지 요청을 처리하지 못했습니다. (HTTP {exc.code})")
            raise ImagineError(message) from exc
        except (TimeoutError, OSError, ValueError) as exc:
            raise ImagineError("Grok 응답을 확인할 수 없습니다. 요청 처리 여부가 불확실합니다.") from exc


def generate(style: Styling, prompt: str, reference=None):
    payload = {
        "model": MODEL, "prompt": prompt, "n": 1, "response_format": "b64_json",
        "aspect_ratio": style.ratio, "resolution": style.resolution,
    }
    if reference:
        mime, content = reference
        encoded = base64.b64encode(content).decode("ascii")
        payload["image"] = {"url": f"data:{mime};base64,{encoded}", "type": "image_url"}
    path = "/images/edits" if reference else "/images/generations"
    response = _request(path, payload)
    if _is_moderated(response):
        raise ModerationError()
    items = response.get("data")
    if not items or not isinstance(items, list) or not isinstance(items[0], dict):
        raise ImagineError("Grok 응답에 이미지가 없습니다.")
    item = items[0]
    if _is_moderated(item):
        raise ModerationError()
    try:
        original = base64.b64decode(item.get("b64_json") or "", validate=True)
        with Image.open(BytesIO(original), formats=("JPEG", "PNG", "WEBP")) as photo:
            mime = Image.MIME[photo.format]
            photo.thumbnail((520, 680))
            thumbnail = BytesIO()
            photo.convert("RGB").save(thumbnail, "WEBP", quality=85)
        return mime, original, thumbnail.getvalue()
    except (ValueError, TypeError, binascii.Error, OSError, UnidentifiedImageError) as exc:
        raise ImagineError("Grok에서 받은 이미지 파일을 읽을 수 없습니다.") from exc
