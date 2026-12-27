"""Velvet Studio, a private single-user Grok fashion studio."""
import logging
import os
import sqlite3
import time
from contextlib import contextmanager, asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict

from auth import AuthError, auth_status
from imagine import ImagineError, ModerationError, generate
from prompt_engine import Styling, catalogue, compose, SCENES

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("VELVET_DATA", ROOT / "output"))
PORT = int(os.environ.get("VELVET_PORT", "8768"))
SITE = os.environ.get("VELVET_SITE", f"http://127.0.0.1:{PORT}").rstrip("/")
LOCAL = {"localhost", "127.0.0.1"}
HOSTS = LOCAL | {urlsplit(SITE).hostname}
OWNER = os.environ.get("VELVET_OWNER")
LOG = logging.getLogger("uvicorn.error")
COLUMNS = "id, state, created, settings, liked, message, mime"


@contextmanager
def database():
    db = sqlite3.connect(DATA / "velvet.db", timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_):
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    with database() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS shots(
            id TEXT PRIMARY KEY, created INTEGER NOT NULL, state TEXT NOT NULL,
            settings TEXT NOT NULL, liked INTEGER DEFAULT 0, message TEXT,
            mime TEXT, photo BLOB, thumb BLOB)""")
        db.execute("CREATE INDEX IF NOT EXISTS shots_by_date ON shots(state, created DESC)")
        db.execute("UPDATE shots SET state='failed', message=? WHERE state='working'",
                   ("서버가 재시작되어 이전 촬영이 중단됐습니다.",))
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
templates = Jinja2Templates(directory=ROOT / "templates")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.middleware("http")
async def private_studio(request: Request, call_next):
    if request.url.hostname not in HOSTS:
        return Response(status_code=403)
    if OWNER and request.url.hostname not in LOCAL and request.headers.get("tailscale-user-login") != OWNER:
        return Response(status_code=403)
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        valid_origins = {SITE, f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
        if request.headers.get("x-velvet") != "1" or (origin and origin not in valid_origins):
            return JSONResponse({"detail": "스튜디오에서 다시 요청해 주세요."}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
    )
    if not request.url.path.startswith(("/static/", "/looks/")):
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.get("/")
def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"site": SITE})


@app.get("/favicon.ico")
def favicon():
    return FileResponse(ROOT / "static" / "favicon.ico")


@app.get("/looks/{scene}.jpg")
def sample(scene: str):
    path = DATA / "looks" / f"{scene}.jpg"
    if scene not in SCENES or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/studio")
def studio():
    controls = catalogue()
    for scene in controls["scenes"]:
        if (DATA / "looks" / f"{scene['id']}.jpg").is_file():
            scene["sample"] = f"/looks/{scene['id']}.jpg"
    with database() as db:
        active = db.execute("SELECT id FROM shots WHERE state='working'").fetchone()
    try:
        connected = auth_status()["ok"]
    except OSError:
        connected = False
    return {**controls, "connected": connected, "active": active["id"] if active else None}


@app.post("/api/preview")
def preview(style: Styling):
    return {"prompt": compose(style)}


def card(row):
    if not row:
        raise HTTPException(404, "화보를 찾을 수 없습니다.")
    return {**dict(row), "liked": bool(row["liked"]), "settings": Styling.model_validate_json(row["settings"])}


def shoot(shot_id, style, reference):
    try:
        mime, photo, thumb = generate(style, compose(style), reference)
        with database() as db:
            db.execute("UPDATE shots SET state='done', mime=?, photo=?, thumb=? WHERE id=?",
                       (mime, photo, thumb, shot_id))
        return
    except ModerationError as exc:
        state, message = "moderated", str(exc)
    except (ImagineError, AuthError) as exc:
        state, message = "failed", str(exc)
    except Exception as exc:
        LOG.error("Image processing failed: %s", type(exc).__name__)
        state, message = "failed", "이미지를 처리하지 못했습니다. Mac에서 저장 공간과 연결을 확인해 주세요."
    with database() as db:
        db.execute("UPDATE shots SET state=?, message=? WHERE id=?", (state, message, shot_id))


class ShootRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    settings: Styling
    adult: Literal[True]


@app.post("/api/shots")
def create(body: ShootRequest, tasks: BackgroundTasks):
    key, style = str(body.id), body.settings
    reference = None
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT id, settings FROM shots WHERE id=?", (key,)).fetchone()
        if previous:
            if Styling.model_validate_json(previous["settings"]) != style:
                raise HTTPException(409, "이미 사용한 촬영 번호입니다.")
            return {"id": key}
        if db.execute("SELECT 1 FROM shots WHERE state='working'").fetchone():
            raise HTTPException(409, "이미 한 장을 생성 중입니다. 잠시 후 결과를 확인해 주세요.")
        if style.reference:
            reference = db.execute("SELECT mime, photo FROM shots WHERE state='done' AND id=?",
                                   (str(style.reference),)).fetchone()
            if not reference:
                raise HTTPException(404, "고정한 모델의 원본을 보관함에서 찾을 수 없습니다.")
        db.execute("INSERT INTO shots(id,created,state,settings) VALUES(?,?,'working',?)",
                   (key, time.time_ns() // 1_000_000, style.model_dump_json()))
    tasks.add_task(shoot, key, style, reference)
    return {"id": key}


@app.get("/api/shots")
def library():
    with database() as db:
        rows = db.execute(f"SELECT {COLUMNS} FROM shots WHERE state='done' ORDER BY created DESC")
        return [card(row) for row in rows]


@app.get("/api/shots/{shot_id}")
def status(shot_id: UUID):
    with database() as db:
        return card(db.execute(f"SELECT {COLUMNS} FROM shots WHERE id=?", (str(shot_id),)).fetchone())


@app.get("/api/shots/{shot_id}/photo")
def photo(shot_id: UUID, thumb: bool = False, download: bool = False):
    field = "thumb" if thumb else "photo"
    with database() as db:
        row = db.execute(f"SELECT mime, {field} FROM shots WHERE id=? AND state='done'", (str(shot_id),)).fetchone()
    if not row:
        raise HTTPException(404, "이미지가 없습니다.")
    mime = "image/webp" if thumb else row["mime"]
    headers = {}
    if download:
        extension = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[mime]
        headers["Content-Disposition"] = f'attachment; filename="Velvet-{shot_id.hex[:12]}.{extension}"'
    return Response(row[field], media_type=mime, headers=headers)


class Favorite(BaseModel):
    liked: bool


@app.patch("/api/shots/{shot_id}")
def favorite(shot_id: UUID, body: Favorite):
    with database() as db:
        result = db.execute("UPDATE shots SET liked=? WHERE id=? AND state='done'", (body.liked, str(shot_id)))
        if not result.rowcount:
            raise HTTPException(404, "화보를 찾을 수 없습니다.")
    return body


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False)
