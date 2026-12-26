"""The web API. Screenshots are read in memory and never saved."""
from __future__ import annotations

import hmac
import json
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Annotated, Literal, Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, examples, gemini, memory, pipeline
from .models import Pay, Result, Shot, Timing

app = FastAPI(title="PriceProof", version="1.0.0")
STATIC = Path(__file__).parent / "static"
SCORE = Path(__file__).parent / "score.json"
_hits: dict[tuple, deque] = defaultdict(deque)


def limit(request: Request, what: str, most: int, seconds: int = 600) -> None:
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    q, now = _hits[(what, ip)], time.monotonic()
    while q and now - q[0] > seconds:
        q.popleft()
    if len(q) >= most:
        raise HTTPException(429, "That's a lot of tries. Please wait a few minutes.")
    q.append(now)
    if len(_hits) > 5000:
        for k in [k for k, v in _hits.items() if not v or now - v[-1] > seconds]:
            del _hits[k]


def same(a: str, b: str) -> bool:
    return bool(b) and hmac.compare_digest(a.encode(), b.encode())


@app.middleware("http")
async def headers(request: Request, call_next):
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["X-Frame-Options"] = "DENY"
    if not request.url.path.startswith(("/docs", "/openapi")):
        r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
    return r


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "reader": bool(config.GEMINI_API_KEY), "memory": memory.on()}


@app.get("/api/config")
def get_config() -> dict:
    return {"uploads": bool(config.GEMINI_API_KEY), "needs_code": bool(config.UPLOAD_CODE), "memory": memory.on(),
            "model": config.GEMINI_MODEL if config.GEMINI_API_KEY else None, "left": gemini.left(), "max_files": config.MAX_FILES,
            "examples": examples.names()}


@app.get("/api/examples/{name}", response_model=Result)
def get_example(name: str) -> Result:
    """An example's AI reading was prepared in advance. The proof check and the maths are done by the real code."""
    try:
        return examples.load(name)
    except KeyError:
        raise HTTPException(404, "No such example")


@app.post("/api/read", response_model=Result)
def read(request: Request, files: Annotated[list[UploadFile], File()], team: Annotated[bool, Form()] = False,
         code: Annotated[str, Form()] = "") -> Result:
    if config.UPLOAD_CODE and not same(code, config.UPLOAD_CODE):
        limit(request, "code", 10)
        raise HTTPException(403, "That code isn't right. You can still try the examples.")
    if not 1 <= len(files) <= config.MAX_FILES:
        raise HTTPException(422, f"Please add 1 to {config.MAX_FILES} screenshots")
    limit(request, "read", 12)
    data = [f.file.read(config.MAX_BYTES + 1) for f in files]
    try:
        return pipeline.run(data, team)
    except pipeline.BadImage as e:
        raise HTTPException(422, str(e))
    except gemini.ReaderError as e:
        raise HTTPException(e.status, str(e))


class PriceIn(BaseModel):
    shots: list[Shot] = Field(min_length=1, max_length=3)
    accepted: bool = False
    reader: str = Field("", max_length=40)
    learned: int = 0


@app.post("/api/price", response_model=Result)
def price(body: PriceIn) -> Result:
    """Do the maths again after someone corrects a number. Nothing is saved."""
    return pipeline.result(body.shots, body.accepted, body.reader, body.learned)


class CorrectionIn(BaseModel):
    text: str = Field(min_length=4, max_length=400)
    timing: Optional[Timing] = None
    pay: Optional[Pay] = None
    kind: Optional[Literal["discount", "coupon", "exchange"]] = None


@app.post("/api/corrections", status_code=201)
def correct(request: Request, body: CorrectionIn) -> dict:
    if not memory.on():
        raise HTTPException(503, "Learning isn't switched on here")
    limit(request, "correct", 20)
    answer = body.model_dump(exclude={"text"}, exclude_none=True)
    if not answer:
        raise HTTPException(422, "Say what the offer really means")
    try:
        memory.add(body.text, answer)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except gemini.ReaderError as e:
        raise HTTPException(e.status, str(e))
    return {"saved": True}


def owner(token: str) -> None:
    if not memory.on() or not config.ADMIN_TOKEN:
        raise HTTPException(503, "The review page isn't switched on here")
    if not same(token, config.ADMIN_TOKEN):
        raise HTTPException(401, "Wrong owner password")


@app.get("/api/review")
def review(request: Request, x_token: Annotated[str, Header()] = "") -> list[dict]:
    limit(request, "review", 60)
    owner(x_token)
    return memory.waiting()


class Decision(BaseModel):
    approve: bool


@app.post("/api/review/{cid}")
def decide(request: Request, cid: int, body: Decision, x_token: Annotated[str, Header()] = "") -> dict:
    limit(request, "review", 60)
    owner(x_token)
    if not memory.decide(cid, body.approve):
        raise HTTPException(404, "Not found")
    return {"ok": True}


@app.get("/api/score")
def score() -> dict:
    return json.loads(SCORE.read_text()) if SCORE.exists() else {}


app.mount("/examples", StaticFiles(directory=examples.FOLDER), name="examples")
if STATIC.exists():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def site(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        f = (STATIC / path).resolve()
        return FileResponse(f if path and f.is_file() and f.is_relative_to(STATIC.resolve()) else STATIC / "index.html")
