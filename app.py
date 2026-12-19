"""Kateb single-user local server. Run one Uvicorn worker on loopback."""

import asyncio
import base64
import json
import logging
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import asynccontextmanager, closing, contextmanager
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

import inference
import language

DB = Path("data/kateb.sqlite")
STATIC = Path(__file__).parent / "static"
FINISHED = {"ready", "cancelled", "failed"}
logger = logging.getLogger("uvicorn.error")


@contextmanager
def database():
    with closing(sqlite3.connect(DB, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        yield db


def init():
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with database() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS meetings (
            id TEXT PRIMARY KEY, title TEXT, date REAL, language TEXT,
            terms TEXT, state TEXT, error TEXT DEFAULT '', lines TEXT DEFAULT '[]',
            report TEXT,speech TEXT,speakers INTEGER)""")
        # Upgrade the previous local database without contacting the old bot service.
        if "speech" not in {
            r["name"] for r in db.execute("PRAGMA table_info(meetings)")
        }:
            db.execute("ALTER TABLE meetings ADD COLUMN speech TEXT")
            db.execute("ALTER TABLE meetings ADD COLUMN speakers INTEGER")
            db.execute(
                "UPDATE meetings SET state='failed',error='legacy' WHERE state NOT IN ('failed','ready','cancelled','writing')"
            )
        pending = {
            r[0]
            for r in db.execute(
                "SELECT id FROM meetings WHERE state IN ('queued','transcribing')"
            )
        }
    for path in DB.parent.glob("*.kateb-audio"):
        if path.stem not in pending:
            path.unlink(missing_ok=True)


def save(uid, **fields):
    with database() as db:
        db.execute(
            "UPDATE meetings SET " + ",".join(k + "=?" for k in fields) + " WHERE id=?",
            [*fields.values(), uid],
        )


def row(uid):
    with database() as db:
        record = db.execute("SELECT * FROM meetings WHERE id=?", (uid,)).fetchone()
    if not record:
        raise HTTPException(404, "missing")
    return record


def public(record, detail=False):
    data = {k: record[k] for k in ("id", "title", "date", "state", "error", "language")}
    if detail:
        data["lines"] = json.loads(record["lines"])
        data["report"] = json.loads(record["report"] or "null")
    return data


def audio_path(uid):
    return DB.parent / f"{uid}.kateb-audio"


def run_stage(stage, **args):
    # Wait for process exit (including GPU context release) before loading another model.
    proc = subprocess.run(
        [sys.executable, str(STATIC.parent / "inference.py"), stage],
        input=json.dumps(args).encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=12 * 3600,
    )
    return json.loads(proc.stdout)


def tick():
    with database() as db:
        record = db.execute(
            "SELECT * FROM meetings WHERE state IN ('queued','transcribing','writing') ORDER BY date LIMIT 1"
        ).fetchone()
    if not record:
        return False
    uid = record["id"]
    terms = json.loads(record["terms"])
    path = audio_path(uid)
    error = "transcription"
    try:
        if record["state"] != "writing":
            save(uid, state="transcribing")
            outcome = run_stage(
                "speech",
                path=str(path),
                speech=record["speech"],
                terms=terms,
                speakers=bool(record["speakers"]),
            )
            if "error" in outcome:
                save(uid, state="failed", error=outcome["error"])
                return True
            lines = outcome["result"]
            save(uid, state="writing", lines=json.dumps(lines, ensure_ascii=False))
            path.unlink(missing_ok=True)
        else:
            lines = json.loads(record["lines"])
        error = "minutes"
        report = run_stage(
            "minutes", lines=lines, language=record["language"], terms=terms
        )["result"]
        save(
            uid, state="ready", report=json.dumps(report, ensure_ascii=False), error=""
        )
    except Exception as exc:  # noqa: BLE001 - isolate each job without logging meeting data
        logger.warning("Job %s: %s failed (%s)", uid, error, type(exc).__name__)
        save(uid, state="failed", error=error)
    finally:
        path.unlink(missing_ok=True)
    return True


async def worker():
    while True:
        try:
            if await asyncio.to_thread(tick):
                continue
        except (OSError, sqlite3.Error) as exc:
            logger.warning("Storage: %s", type(exc).__name__)
        await asyncio.sleep(1)


@asynccontextmanager
async def lifespan(app):
    init()
    task = asyncio.create_task(worker())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.url.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return Response(status_code=403)
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        limit = (
            MAX_UPLOAD + 65536 if request.url.path == "/api/meetings/audio" else 4000000
        )
        if not size.isdecimal() or len(size) > 12 or int(size) > limit:
            return JSONResponse({"detail": "size"}, 413)
    password = os.getenv("KATEB_PASSWORD")
    if password:
        expected = b"Basic " + base64.b64encode(("kateb:" + password).encode())
        if not secrets.compare_digest(
            request.headers.get("authorization", "").encode(), expected
        ):
            return Response(
                status_code=401, headers={"WWW-Authenticate": 'Basic realm="Kateb"'}
            )
    if request.method != "GET" and request.headers.get("X-Kateb") != "1":
        return Response(status_code=403)
    response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
        }
    )
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "invalid"}, 422)


MAX_UPLOAD = 1024**3


class Meeting(BaseModel, str_strip_whitespace=True, extra="forbid"):
    title: str = Field(min_length=1, max_length=150)
    language: Literal["ar", "en"] = "ar"
    speech: Literal["ar", "en", "mixed"] = "ar"
    speakers: bool = False
    terms: list[str] = Field(default_factory=list, max_length=40)
    consent: Literal[True]


class Transcript(Meeting):
    transcript: str = Field(min_length=1, max_length=500000)


@app.get("/api/meetings")
def meetings():
    with database() as db:
        items = db.execute(
            "SELECT id,title,date,language,state,error FROM meetings ORDER BY date DESC"
        )
        return {"models": inference.available(), "items": [public(r) for r in items]}


def validate(payload, audio=False):
    if sum(map(len, payload.terms)) > 400 or any(len(t) > 80 for t in payload.terms):
        raise HTTPException(422, "terms")
    models = inference.available()
    if not models["minutes"] or (
        audio
        and (not models["whisper"] or (payload.speakers and not models["speakers"]))
    ):
        raise HTTPException(503, "models")


def enqueue(uid, payload, lines):
    with database() as db:
        db.execute(
            """INSERT INTO meetings(id,title,date,language,terms,state,lines,speech,speakers)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                uid,
                payload.title,
                time.time(),
                payload.language,
                json.dumps(payload.terms),
                "writing" if lines else "queued",
                json.dumps(lines, ensure_ascii=False),
                payload.speech,
                payload.speakers,
            ),
        )
    return public(row(uid), True)


@app.post("/api/meetings")
def create(payload: Transcript):
    validate(payload)
    lines = language.parse_text(payload.transcript)
    if not lines:
        raise HTTPException(422, "empty")
    return enqueue(uuid4().hex, payload, lines)


@app.post("/api/meetings/audio")
def upload(audio: UploadFile, metadata: str = Form(max_length=12000)):
    try:
        payload = Meeting.model_validate_json(metadata)
    except ValidationError:
        raise HTTPException(422, "invalid") from None
    validate(payload, True)
    if not audio.size or audio.size > MAX_UPLOAD:
        raise HTTPException(413, "size")
    uid = uuid4().hex
    path = audio_path(uid)
    try:
        with path.open("xb") as output:
            shutil.copyfileobj(audio.file, output, 1024 * 1024)
        return enqueue(uid, payload, [])
    except (OSError, sqlite3.Error):
        path.unlink(missing_ok=True)
        raise HTTPException(507, "storage") from None


@app.get("/api/meetings/{uid}")
def detail(uid: str):
    return public(row(uid), True)


@app.post("/api/meetings/{uid}/retry")
def retry(uid: str):
    record = row(uid)
    if record["state"] != "failed" or not json.loads(record["lines"]):
        raise HTTPException(409, "invalid")
    if not inference.available()["minutes"]:
        raise HTTPException(503, "models")
    save(uid, state="writing", error="")
    return detail(uid)


@app.delete("/api/meetings/{uid}")
def delete(uid: str):
    if row(uid)["state"] not in FINISHED:
        raise HTTPException(409, "invalid")
    with database() as db:
        db.execute("DELETE FROM meetings WHERE id=?", (uid,))
    return {"ok": True}


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC))
