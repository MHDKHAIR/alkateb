"""Kateb single-user local server. Run one Uvicorn worker on loopback."""

import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager, closing, contextmanager
from pathlib import Path
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime, BaseModel, Field

import language
import teams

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
            terms TEXT, bot TEXT, fingerprint TEXT UNIQUE, state TEXT,
            error TEXT DEFAULT '', lines TEXT DEFAULT '[]', report TEXT,
            next_check REAL DEFAULT 0)""")


def save(uid, **fields):
    if fields.get("state") in FINISHED:
        fields["fingerprint"] = None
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


def advance(record):
    uid = record["id"]
    writing = record["state"] == "writing"
    try:
        if writing:
            report = language.summarize(
                json.loads(record["lines"]),
                record["language"],
                json.loads(record["terms"]),
            )
            save(
                uid,
                report=json.dumps(report, ensure_ascii=False),
                state="ready",
                error="",
            )
            return
        state, lines, error = teams.status(record["bot"])
        # A concurrent cancellation takes precedence over a stale poll.
        if row(uid)["state"] == "cancelled":
            return
        save(
            uid,
            state=state,
            error=error,
            lines=json.dumps(lines, ensure_ascii=False),
            next_check=time.time() + 20,
        )
    except Exception as exc:  # noqa: BLE001 - contain failures at the individual job boundary
        # HTTP exception strings can contain signed URLs. Never log their values.
        logger.warning("Job %s: %s", uid, type(exc).__name__)
        if writing:
            save(uid, state="failed", error="minutes")
        elif isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
            save(uid, state="failed", error="expired")
        else:
            save(uid, error="poll", next_check=time.time() + 60)


def tick(writing):
    with database() as db:
        condition = (
            "state='writing'"
            if writing
            else """
            state NOT IN ('writing','ready','failed','cancelled','creating')
            AND next_check<=? AND bot IS NOT NULL"""
        )
        records = db.execute(
            "SELECT * FROM meetings WHERE " + condition,
            () if writing else (time.time(),),
        ).fetchall()
    for record in records:
        advance(record)


async def worker(writing):
    while True:
        try:
            await asyncio.to_thread(tick, writing)
        except Exception as exc:  # noqa: BLE001 - keep the independent worker running
            logger.warning("Worker: %s", type(exc).__name__)
        await asyncio.sleep(3)


@asynccontextmanager
async def lifespan(app):
    init()
    with database() as db:
        db.execute(
            "UPDATE meetings SET state='failed',error='uncertain',fingerprint=NULL WHERE state='creating'"
        )
    tasks = [asyncio.create_task(worker(mode)) for mode in (True, False)]
    yield
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.url.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return Response(status_code=403)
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


class Meeting(BaseModel, str_strip_whitespace=True):
    title: str = Field(min_length=1, max_length=150)
    language: Literal["ar", "en"] = "ar"
    speech: Literal["ar", "en", "mixed"] = "mixed"
    terms: list[str] = Field(default_factory=list, max_length=80)
    consent: Literal[True]
    link: str = Field(default="", max_length=4096)
    when: AwareDatetime | None = None
    transcript: str = Field(default="", max_length=500000)


@app.get("/api/meetings")
def meetings():
    with database() as db:
        items = db.execute(
            "SELECT id,title,date,language,state,error FROM meetings ORDER BY date DESC"
        )
        return {
            "recall": bool(os.getenv("RECALL_API_KEY")),
            "ai": bool(os.getenv("OPENAI_API_KEY")),
            "items": [public(r) for r in items],
        }


@app.post("/api/meetings")
def create(payload: Meeting):
    if bool(payload.link) == bool(payload.transcript) or any(
        len(t) > 80 for t in payload.terms
    ):
        raise HTTPException(422, "invalid")
    if not os.getenv("OPENAI_API_KEY") or (
        payload.link and not os.getenv("RECALL_API_KEY")
    ):
        raise HTTPException(503, "keys")
    uid = uuid4().hex
    now = time.time()
    date = now
    fingerprint = None
    lines = []
    if payload.link:
        try:
            valid = teams.valid_link(payload.link)
        except ValueError:
            valid = False
        if not valid:
            raise HTTPException(422, "link")
        if payload.when:
            date = payload.when.timestamp()
            if date <= now:
                raise HTTPException(422, "past")
        slot = int(date / 60) if payload.when else "now"
        fingerprint = hashlib.sha256(f"{payload.link}|{slot}".encode()).hexdigest()
    else:
        lines = language.parse_text(payload.transcript)
        if not lines or payload.when:
            raise HTTPException(422, "empty")
    try:
        with database() as db:
            db.execute(
                """INSERT INTO meetings(id,title,date,language,terms,fingerprint,state,lines)
                       VALUES(?,?,?,?,?,?,?,?)""",
                (
                    uid,
                    payload.title,
                    date,
                    payload.language,
                    json.dumps(payload.terms),
                    fingerprint,
                    "creating" if payload.link else "writing",
                    json.dumps(lines, ensure_ascii=False),
                ),
            )
    except sqlite3.IntegrityError:
        raise HTTPException(409, "duplicate")
    if payload.link:
        try:
            bot = teams.recall(
                "POST",
                "",
                json=teams.config(
                    payload.link, payload.speech, payload.terms, payload.when
                ),
            )
            save(
                uid,
                bot=bot["id"],
                state="scheduled" if payload.when else "joining_call",
                next_check=date,
            )
        except (httpx.HTTPError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
            rejected = (
                isinstance(exc, httpx.HTTPStatusError)
                and 400 <= exc.response.status_code < 500
            )
            save(uid, state="failed", error="rejected" if rejected else "uncertain")
    return public(row(uid), True)


@app.get("/api/meetings/{uid}")
def detail(uid: str):
    return public(row(uid), True)


@app.post("/api/meetings/{uid}/stop")
def stop(uid: str):
    record = row(uid)
    if not record["bot"] or record["state"] in FINISHED | {"writing", "processing"}:
        raise HTTPException(409, "invalid")
    try:
        path = record["bot"] + "/"
        if record["state"] == "scheduled" and record["date"] > time.time():
            teams.recall("DELETE", path)
            save(uid, state="cancelled")
        else:
            teams.recall("POST", path + "leave_call/")
            save(uid, state="processing", next_check=time.time())
    except (httpx.HTTPError, ValueError, KeyError):
        raise HTTPException(502, "stop")
    return detail(uid)


@app.post("/api/meetings/{uid}/retry")
def retry(uid: str):
    record = row(uid)
    if record["state"] != "failed" or not json.loads(record["lines"]):
        raise HTTPException(409, "invalid")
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
