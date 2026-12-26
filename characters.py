"""Local character registry for face/identity consistency."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
REF_DIR = ROOT / "references"
CHAR_PATH = DATA_DIR / "characters.json"
VIRTUAL_SOURCES = {"gallery"}


def is_virtual_character(char: dict[str, Any] | None) -> bool:
    if not char:
        return False
    return str(char.get("source") or "") in VIRTUAL_SOURCES


def annotate_character(char: dict[str, Any]) -> dict[str, Any]:
    item = dict(char)
    item["lockable"] = is_virtual_character(char)
    item["lock_block_reason"] = (
        None
        if item["lockable"]
        else "실사 업로드 인물은 고정할 수 없습니다. 스튜디오에서 생성한 얼굴만 유지합니다."
    )
    return item


def _ensure() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    REF_DIR.mkdir(parents=True, exist_ok=True)
    if not CHAR_PATH.exists():
        CHAR_PATH.write_text("[]", encoding="utf-8")


def _load() -> list[dict[str, Any]]:
    _ensure()
    try:
        data = json.loads(CHAR_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _save(items: list[dict[str, Any]]) -> None:
    _ensure()
    CHAR_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9가-힣_-]+", "-", name).strip("-")
    return (s[:40] or "char").lower()


def list_characters() -> list[dict[str, Any]]:
    items = _load()
    cleaned: list[dict[str, Any]] = []
    for c in items:
        ref = ROOT / c.get("ref_path", "")
        if ref.exists():
            cleaned.append(annotate_character(c))
    if len(cleaned) != len(items):
        _save([{k: v for k, v in c.items() if k not in {"lockable", "lock_block_reason"}} for c in cleaned])
    return cleaned


def get_character(character_id: str) -> dict[str, Any] | None:
    for c in list_characters():
        if c.get("id") == character_id:
            return c
    return None


def get_character_ref_path(character_id: str) -> Path | None:
    c = get_character(character_id)
    if not c:
        return None
    path = ROOT / c["ref_path"]
    return path if path.exists() else None


def create_character_from_bytes(
    *,
    name: str,
    raw: bytes,
    ext: str = ".png",
    notes: str = "",
    source: str = "upload",
    source_image_id: str | None = None,
) -> dict[str, Any]:
    _ensure()
    cid = uuid4().hex[:10]
    safe = _slug(name)
    if not ext.startswith("."):
        ext = f".{ext}"
    if ext.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
        ext = ".png"
    filename = f"{safe}_{cid}{ext.lower()}"
    path = REF_DIR / filename
    path.write_bytes(raw)

    entry = {
        "id": cid,
        "name": name.strip() or f"Character {cid}",
        "ref_path": f"references/{filename}",
        "url": f"/references/{filename}",
        "notes": notes.strip(),
        "source": source,
        "source_image_id": source_image_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    items = _load()
    items.insert(0, entry)
    _save(items[:100])
    return entry


def create_character_from_file(
    *,
    name: str,
    src: Path,
    notes: str = "",
    source: str = "gallery",
    source_image_id: str | None = None,
) -> dict[str, Any]:
    if not src.exists():
        raise FileNotFoundError(f"참조 이미지 없음: {src}")
    raw = src.read_bytes()
    ext = src.suffix or ".png"
    return create_character_from_bytes(
        name=name,
        raw=raw,
        ext=ext,
        notes=notes,
        source=source,
        source_image_id=source_image_id,
    )


def delete_character(character_id: str) -> bool:
    items = _load()
    keep = []
    deleted = False
    for c in items:
        if c.get("id") == character_id:
            deleted = True
            ref = ROOT / c.get("ref_path", "")
            if ref.exists():
                try:
                    ref.unlink()
                except OSError:
                    pass
        else:
            keep.append(c)
    if deleted:
        _save(keep)
    return deleted


def set_active_default(character_id: str | None) -> None:
    """Store preferred active character id in characters meta file sidecar."""
    meta_path = DATA_DIR / "active_character.json"
    if character_id is None:
        if meta_path.exists():
            meta_path.unlink()
        return
    char = get_character(character_id)
    if not char:
        raise ValueError("캐릭터를 찾을 수 없습니다.")
    if not is_virtual_character(char):
        raise ValueError("실사 업로드 인물은 고정할 수 없습니다. 갤러리에서 생성한 얼굴만 유지합니다.")
    meta_path.write_text(json.dumps({"character_id": character_id}, indent=2), encoding="utf-8")


def get_active_default() -> str | None:
    meta_path = DATA_DIR / "active_character.json"
    if not meta_path.exists():
        return None
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        cid = data.get("character_id")
        char = get_character(cid) if cid else None
        return cid if is_virtual_character(char) else None
    except (json.JSONDecodeError, OSError):
        return None
