"""한이룸의 모델 스튜디오 — local image studio using Grok CLI auth + Grok Imagine."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from auth import AuthError, auth_status
from characters import (
    create_character_from_file,
    delete_character,
    get_active_default,
    get_character,
    get_character_ref_path,
    is_virtual_character,
    list_characters,
    set_active_default,
)
from imagine import (
    DEFAULT_MODEL,
    ImagineError,
    ModerationError,
    generate_or_edit,
    get_gallery_item,
    list_gallery,
)
from prompt_engine import (
    apply_style_controls,
    build_custom_prompt,
    build_random_prompt,
    exposure_meta,
    get_preset,
    intensity_meta,
    list_builder_options,
    load_presets,
    load_principles,
    prepare_preset_prompt,
    with_identity_lock,
)

ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "output"
REF_DIR = ROOT / "references"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
REF_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="한이룸의 모델 스튜디오", version="1.3.0")
CONSENT_PATH = ROOT / "data" / "adult_consent.json"
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
app.mount("/output", StaticFiles(directory=OUTPUT_DIR), name="output")
app.mount("/references", StaticFiles(directory=REF_DIR), name="references")
templates = Jinja2Templates(directory=str(ROOT / "templates"))


class GeneratePresetBody(BaseModel):
    preview_only: bool = False
    preset_id: int
    aspect_ratio: str | None = None
    model: str = DEFAULT_MODEL
    n: int = Field(default=1, ge=1, le=4)
    character_id: str | None = None
    intensity: int = Field(default=7, ge=1, le=10)
    exposure: int = Field(default=3, ge=1, le=10)
    async_job: bool = False


class GenerateCustomBody(BaseModel):
    subject_id: str | None = None
    expression_id: str | None = None
    pose_id: str | None = None
    framing_id: str | None = None
    hair_id: str | None = None
    location_id: str | None = None
    wardrobe_id: str | None = None
    lighting_id: str | None = None
    mood_id: str | None = None
    camera_id: str | None = None
    film_id: str | None = None
    framing: str | None = None
    extra: str = ""
    aspect_ratio: str = "3:4"
    model: str = DEFAULT_MODEL
    n: int = Field(default=1, ge=1, le=4)
    preview_only: bool = False
    character_id: str | None = None
    intensity: int = Field(default=7, ge=1, le=10)
    exposure: int = Field(default=3, ge=1, le=10)
    async_job: bool = False


class GeneratePromptBody(BaseModel):
    prompt: str
    aspect_ratio: str = "3:4"
    model: str = DEFAULT_MODEL
    n: int = Field(default=1, ge=1, le=4)
    title: str | None = None
    character_id: str | None = None
    intensity: int = Field(default=7, ge=1, le=10)
    exposure: int = Field(default=3, ge=1, le=10)
    async_job: bool = False


class GenerateRandomBody(BaseModel):
    aspect_ratio: str = "3:4"
    model: str = DEFAULT_MODEL
    n: int = Field(default=1, ge=1, le=4)
    preview_only: bool = False
    character_id: str | None = None
    intensity: int = Field(default=7, ge=1, le=10)
    exposure: int = Field(default=3, ge=1, le=10)
    async_job: bool = False


class CharacterFromGalleryBody(BaseModel):
    image_id: str
    name: str = "My Character"
    notes: str = ""
    set_active: bool = True


class CharacterActiveBody(BaseModel):
    character_id: str | None = None


class CharacterCreateBody(BaseModel):
    name: str = "My Character"
    notes: str = ""
    # base64 data URI or empty — prefer multipart upload endpoint
    image_b64: str | None = None
    set_active: bool = True


class AdultConsentBody(BaseModel):
    confirmed: bool = False


def adult_consent_ok() -> bool:
    if not CONSENT_PATH.exists():
        return False
    try:
        data = json.loads(CONSENT_PATH.read_text(encoding="utf-8"))
        return bool(data.get("confirmed"))
    except (json.JSONDecodeError, OSError):
        return False


def require_adult_consent() -> None:
    if not adult_consent_ok():
        raise HTTPException(403, "성인 확인이 필요합니다. 만 18세 이상만 생성할 수 있습니다.")


JOBS: dict[str, dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()
LATEST_JOB_ID: str | None = None


def _job_public(job: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": job["id"],
        "status": job["status"],
        "created_at": job.get("created_at"),
        "kind": job.get("kind"),
        "result": job.get("result"),
        "error": job.get("error"),
        "error_code": job.get("error_code"),
    }


def enqueue_generation(kind: str, work: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    global LATEST_JOB_ID
    job_id = uuid4().hex[:12]
    job = {
        "id": job_id,
        "status": "running",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "kind": kind,
        "result": None,
        "error": None,
    }
    with JOBS_LOCK:
        JOBS[job_id] = job
        LATEST_JOB_ID = job_id

    def runner() -> None:
        try:
            result = work()
            with JOBS_LOCK:
                job["status"] = "done"
                job["result"] = result
        except HTTPException as exc:
            detail = exc.detail
            with JOBS_LOCK:
                job["status"] = "error"
                job["error"] = detail.get("message") if isinstance(detail, dict) else str(detail)
                job["error_code"] = detail.get("code") if isinstance(detail, dict) else None
        except Exception as exc:
            with JOBS_LOCK:
                job["status"] = "error"
                job["error"] = str(exc)

    threading.Thread(target=runner, daemon=True, name=f"gen-{job_id}").start()
    return {"ok": True, "job_id": job_id, "status": "running"}


def _resolve_character(character_id: str | None) -> tuple[str | None, Path | None, str | None]:
    if not character_id:
        return None, None, None
    char = get_character(character_id)
    if not char:
        raise HTTPException(404, "캐릭터를 찾을 수 없습니다.")
    if not is_virtual_character(char):
        raise HTTPException(403, "실사 업로드 인물은 고정할 수 없습니다. 갤러리에서 생성한 얼굴만 유지합니다.")
    ref = get_character_ref_path(character_id)
    if not ref:
        raise HTTPException(400, "캐릭터 참조 이미지가 없습니다.")
    return character_id, ref, char.get("name")


def _run_gen(
    *,
    prompt: str,
    aspect_ratio: str,
    model: str,
    n: int,
    source: str,
    source_id: str | None,
    title: str | None,
    character_id: str | None,
):
    cid, ref, _name = _resolve_character(character_id)
    try:
        return generate_or_edit(
            prompt=prompt,
            aspect_ratio=aspect_ratio,
            model=model,
            n=1 if ref else n,
            source=source,
            source_id=source_id,
            title=title,
            character_id=cid,
            reference_path=ref,
        )
    except AuthError as exc:
        raise HTTPException(401, str(exc)) from exc
    except ModerationError as exc:
        raise HTTPException(422, {"code": "moderated", "message": str(exc)}) from exc
    except ImagineError as exc:
        raise HTTPException(exc.status or 502, str(exc)) from exc


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "auth": auth_status(),
            "preset_count": len(load_presets()),
            "active_character_id": get_active_default(),
            "adult_ok": adult_consent_ok(),
        },
    )


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "auth": auth_status(),
        "characters": len(list_characters()),
        "active_character_id": get_active_default(),
        "adult_ok": adult_consent_ok(),
    }


@app.get("/api/adult")
def api_adult() -> dict[str, Any]:
    return {"ok": True, "confirmed": adult_consent_ok()}


@app.post("/api/adult")
def api_adult_confirm(body: AdultConsentBody) -> dict[str, Any]:
    if not body.confirmed:
        CONSENT_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONSENT_PATH.write_text(json.dumps({"confirmed": False}, indent=2), encoding="utf-8")
        return {"ok": True, "confirmed": False}
    CONSENT_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONSENT_PATH.write_text(json.dumps({"confirmed": True}, indent=2), encoding="utf-8")
    return {"ok": True, "confirmed": True}


@app.get("/api/auth")
def api_auth() -> dict[str, Any]:
    return auth_status()


@app.get("/api/principles")
def api_principles() -> dict[str, Any]:
    return load_principles()


@app.get("/api/builder-options")
def api_builder_options() -> dict[str, Any]:
    return list_builder_options()


@app.get("/api/intensity")
def api_intensity() -> dict[str, Any]:
    return {
        "sexy": intensity_meta(),
        "exposure": exposure_meta(),
    }


@app.get("/api/presets")
def api_presets(category: str | None = None) -> dict[str, Any]:
    items = load_presets()
    if category and category != "all":
        items = [p for p in items if category in p.get("categories", [])]
    slim = [
        {
            "id": p["id"],
            "title": p["title"],
            "original_title": p.get("original_title"),
            "categories": p.get("categories", []),
            "aspect_ratio": p.get("aspect_ratio", "3:4"),
            "prompt_preview": p["prompt"][:180] + ("…" if len(p["prompt"]) > 180 else ""),
        }
        for p in items
    ]
    cats: set[str] = set()
    for p in load_presets():
        cats.update(p.get("categories", []))
    return {"presets": slim, "categories": sorted(cats)}


@app.get("/api/presets/{preset_id}")
def api_preset_detail(preset_id: int) -> dict[str, Any]:
    preset = get_preset(preset_id)
    if not preset:
        raise HTTPException(404, "프리셋을 찾을 수 없습니다.")
    return preset


@app.get("/api/characters")
def api_characters() -> dict[str, Any]:
    return {
        "items": list_characters(),
        "active_character_id": get_active_default(),
    }


@app.post("/api/characters/from-gallery")
def api_character_from_gallery(body: CharacterFromGalleryBody) -> dict[str, Any]:
    item = get_gallery_item(body.image_id)
    if not item:
        raise HTTPException(404, "갤러리 이미지를 찾을 수 없습니다.")
    src = OUTPUT_DIR / item["filename"]
    if not src.exists():
        raise HTTPException(404, "이미지 파일이 없습니다.")
    char = create_character_from_file(
        name=body.name or item.get("title") or "Character",
        src=src,
        notes=body.notes,
        source="gallery",
        source_image_id=body.image_id,
    )
    if body.set_active:
        set_active_default(char["id"])
    return {"ok": True, "character": char, "active_character_id": get_active_default()}


@app.post("/api/characters/upload")
async def api_character_upload(
    file: UploadFile = File(...),
    name: str = Form("My Character"),
    notes: str = Form(""),
    set_active: bool = Form(True),
) -> dict[str, Any]:
    del file, name, notes, set_active
    raise HTTPException(
        403,
        "실사 사진 업로드는 사용할 수 없습니다. 스튜디오에서 생성한 얼굴만 인물로 고정합니다.",
    )


@app.post("/api/characters/active")
def api_character_active(body: CharacterActiveBody) -> dict[str, Any]:
    try:
        set_active_default(body.character_id)
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(403 if "실사" in msg else 404, msg) from exc
    return {"ok": True, "active_character_id": get_active_default()}


@app.delete("/api/characters/{character_id}")
def api_character_delete(character_id: str) -> dict[str, Any]:
    ok = delete_character(character_id)
    if not ok:
        raise HTTPException(404, "캐릭터를 찾을 수 없습니다.")
    if get_active_default() == character_id:
        set_active_default(None)
    return {"ok": True, "active_character_id": get_active_default()}


@app.post("/api/generate/preset")
def api_generate_preset(body: GeneratePresetBody) -> dict[str, Any]:
    require_adult_consent()
    preset = get_preset(body.preset_id)
    if not preset:
        raise HTTPException(404, "프리셋을 찾을 수 없습니다.")
    cid = body.character_id or get_active_default()
    _cid, _ref, cname = _resolve_character(cid) if cid else (None, None, None)
    prompt, intensity, exposure = prepare_preset_prompt(
        preset,
        identity_mode=bool(cid),
        character_name=cname,
        intensity=body.intensity,
        exposure=body.exposure,
    )
    if body.preview_only:
        return {
            "ok": True,
            "prompt": prompt,
            "images": [],
            "character_id": cid,
            "mode": "edit" if cid else "generate",
            "intensity": intensity,
            "exposure": exposure,
            "preview_only": True,
        }
    aspect = body.aspect_ratio or preset.get("aspect_ratio") or "3:4"

    def work() -> dict[str, Any]:
        images = _run_gen(
            prompt=prompt,
            aspect_ratio=aspect,
            model=body.model,
            n=body.n,
            source="preset",
            source_id=str(preset["id"]),
            title=f"preset-{preset['id']}",
            character_id=cid,
        )
        return {
            "ok": True,
            "prompt": prompt,
            "images": images,
            "character_id": cid,
            "mode": "edit" if cid else "generate",
            "intensity": intensity,
            "exposure": exposure,
        }

    if body.async_job:
        return enqueue_generation("preset", work)
    return work()


@app.post("/api/generate/custom")
def api_generate_custom(body: GenerateCustomBody) -> dict[str, Any]:
    if not body.preview_only:
        require_adult_consent()
    cid = body.character_id or get_active_default()
    _cid, _ref, cname = _resolve_character(cid) if cid else (None, None, None)
    try:
        built = build_custom_prompt(
            subject_id=body.subject_id,
            expression_id=body.expression_id,
            pose_id=body.pose_id,
            framing_id=body.framing_id,
            hair_id=body.hair_id,
            location_id=body.location_id,
            wardrobe_id=body.wardrobe_id,
            lighting_id=body.lighting_id,
            mood_id=body.mood_id,
            camera_id=body.camera_id,
            film_id=body.film_id,
            framing=body.framing,
            extra=body.extra,
            identity_mode=bool(cid),
            character_name=cname,
            intensity=body.intensity,
            exposure=body.exposure,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    if body.preview_only:
        return {
            "ok": True,
            "prompt": built["prompt"],
            "slots": built["slots"],
            "images": [],
            "character_id": cid,
            "mode": "edit" if cid else "generate",
            "intensity": built.get("intensity"),
            "exposure": built.get("exposure"),
        }

    def work() -> dict[str, Any]:
        images = _run_gen(
            prompt=built["prompt"],
            aspect_ratio=body.aspect_ratio,
            model=body.model,
            n=body.n,
            source="custom",
            source_id=None,
            title="custom",
            character_id=cid,
        )
        return {
            "ok": True,
            "prompt": built["prompt"],
            "slots": built["slots"],
            "images": images,
            "character_id": cid,
            "mode": "edit" if cid else "generate",
            "intensity": built.get("intensity"),
            "exposure": built.get("exposure"),
        }

    if body.async_job:
        return enqueue_generation("custom", work)
    return work()


@app.post("/api/generate/random")
def api_generate_random(body: GenerateRandomBody) -> dict[str, Any]:
    if not body.preview_only:
        require_adult_consent()
    cid = body.character_id or get_active_default()
    _cid, _ref, cname = _resolve_character(cid) if cid else (None, None, None)
    built = build_random_prompt(
        identity_mode=bool(cid),
        character_name=cname,
        intensity=body.intensity,
        exposure=body.exposure,
    )
    if body.preview_only:
        return {
            "ok": True,
            "prompt": built["prompt"],
            "slots": built["slots"],
            "images": [],
            "character_id": cid,
            "mode": "edit" if cid else "generate",
            "intensity": built.get("intensity"),
            "exposure": built.get("exposure"),
        }
    def work() -> dict[str, Any]:
        images = _run_gen(
            prompt=built["prompt"],
            aspect_ratio=body.aspect_ratio,
            model=body.model,
            n=body.n,
            source="random",
            source_id=None,
            title="random",
            character_id=cid,
        )
        return {
            "ok": True,
            "prompt": built["prompt"],
            "slots": built["slots"],
            "images": images,
            "character_id": cid,
            "mode": "edit" if cid else "generate",
            "intensity": built.get("intensity"),
            "exposure": built.get("exposure"),
        }

    if body.async_job:
        return enqueue_generation("random", work)
    return work()


@app.post("/api/generate/prompt")
def api_generate_prompt(body: GeneratePromptBody) -> dict[str, Any]:
    require_adult_consent()
    cid = body.character_id or get_active_default()
    _cid, _ref, cname = _resolve_character(cid) if cid else (None, None, None)
    prompt = body.prompt
    if cid:
        prompt = with_identity_lock(
            prompt,
            character_name=cname,
            exposure_level=body.exposure,
        )
    prompt, intensity, exposure = apply_style_controls(
        prompt,
        intensity=body.intensity,
        exposure=body.exposure,
    )
    def work() -> dict[str, Any]:
        images = _run_gen(
            prompt=prompt,
            aspect_ratio=body.aspect_ratio,
            model=body.model,
            n=body.n,
            source="raw",
            source_id=None,
            title=body.title or "raw",
            character_id=cid,
        )
        return {
            "ok": True,
            "prompt": prompt,
            "images": images,
            "character_id": cid,
            "mode": "edit" if cid else "generate",
            "intensity": intensity,
            "exposure": exposure,
        }

    if body.async_job:
        return enqueue_generation("raw", work)
    return work()


@app.get("/api/jobs/latest")
def api_job_latest() -> dict[str, Any]:
    with JOBS_LOCK:
        job = JOBS.get(LATEST_JOB_ID) if LATEST_JOB_ID else None
        if not job:
            return {"ok": True, "job": None}
        return {"ok": True, "job": _job_public(job)}


@app.get("/api/jobs/{job_id}")
def api_job_status(job_id: str) -> dict[str, Any]:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise HTTPException(404, "생성 작업을 찾을 수 없습니다.")
        return _job_public(job)


@app.get("/api/gallery")
def api_gallery(limit: int = 60) -> dict[str, Any]:
    return {"items": list_gallery(limit=limit)}


@app.get("/favicon.ico", response_model=None)
def favicon():
    path = ROOT / "static" / "favicon.svg"
    if path.exists():
        return FileResponse(path, media_type="image/svg+xml")
    return HTMLResponse(status_code=204, content="")


def main() -> None:
    import uvicorn

    uvicorn.run("app:app", host="127.0.0.1", port=8766, reload=False)


if __name__ == "__main__":
    main()
