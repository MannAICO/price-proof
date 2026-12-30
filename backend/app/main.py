"""The web API. Screenshots are read in memory and never saved."""
from __future__ import annotations

import hmac
import json
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal, Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import catalog, chat, config, examples, find, gemini, memory, pipeline, trust
from .models import Pay, Result, Shot, Timing


@asynccontextmanager
async def begin(_: FastAPI):
    catalog.start()
    yield


app = FastAPI(title="PriceProof", version="1.0.0", lifespan=begin)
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
        r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob: data: https://serpapi.com https://*.gstatic.com; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
    return r


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "reader": bool(config.GEMINI_API_KEY), "memory": memory.on(), "search": bool(config.SERPAPI_KEY)}


def ai_here(request: Request) -> bool:
    """Is the free AI plan allowed where this visitor is? The country comes from Cloudflare, which sits in front of Render."""
    return bool(config.GEMINI_API_KEY) and catalog.ai_for(request.headers.get("cf-ipcountry"))


@app.get("/api/config")
def get_config(request: Request) -> dict:
    ai = ai_here(request) and memory.on()
    return {"ai": ai, "chat": ai and bool(config.SERPAPI_KEY), "uploads": bool(config.GEMINI_API_KEY), "needs_code": bool(config.UPLOAD_CODE), "memory": memory.on(),
            "model": config.GEMINI_MODEL if config.GEMINI_API_KEY else None, "left": gemini.left(), "max_files": config.MAX_FILES,
            "examples": examples.names(), "search": bool(config.SERPAPI_KEY), "searches_left": find.left(),
            "countries": [{"code": k, "name": v[0]} for k, v in find.COUNTRIES.items()]}


@app.get("/api/examples/{name}", response_model=Result)
def get_example(name: str) -> Result:
    """An example's AI reading was prepared in advance. The proof check and the maths are done by the real code."""
    try:
        return examples.load(name)
    except KeyError:
        raise HTTPException(404, "No such example")


def has_code(code: str) -> bool:
    return not config.UPLOAD_CODE or same(code, config.UPLOAD_CODE)


def need_code(request: Request, code: str) -> None:
    if not has_code(code):
        limit(request, "code", 10)
        raise HTTPException(403, "That code isn't right. You can still try the examples.")


@app.post("/api/read", response_model=Result)
def read(request: Request, files: Annotated[list[UploadFile], File()], team: Annotated[bool, Form()] = False,
         code: Annotated[str, Form()] = "") -> Result:
    need_code(request, code)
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


@app.get("/api/products", response_model=catalog.Hits)
def products(request: Request, q: Annotated[str, Query(max_length=120)], country: str = "in", typing: bool = False) -> catalog.Hits:
    """Our own product search. It uses no shop search. While someone is typing, it uses no AI either."""
    limit(request, "typing" if typing else "products", 400 if typing else 60)
    return catalog.search(q, country, ai=ai_here(request), typing=typing)


@app.get("/api/find/example", response_model=find.Found)
def find_example() -> find.Found:
    return find.example()


@app.post("/api/find", response_model=find.Found)
def find_product(request: Request, name: Annotated[str, Form(max_length=120)] = "", country: Annotated[str, Form()] = "in",
                 code: Annotated[str, Form()] = "", photo: Annotated[Optional[UploadFile], File()] = None) -> find.Found:
    """A photo or a name in, matching products out. Typing a name is open to everyone, up to a small daily number.
    A photo needs the code, because Google's free plan can't be offered to every visitor."""
    if photo is not None and not name.strip():
        need_code(request, code)
    owner_here = has_code(code)
    if country not in find.COUNTRIES:
        raise HTTPException(422, "Please choose a country from the list")
    name = " ".join(name.split())
    if not name and photo is None:
        raise HTTPException(422, "Add a photo or type the product name")
    limit(request, "find", 15)
    try:
        if not config.SERPAPI_KEY:
            raise gemini.ReaderError("Searching shops isn't switched on here. Please try the example.", 503)
        if not name:
            img = pipeline.open_image(photo.file.read(config.MAX_BYTES + 1))        # type: ignore[union-attr]
            img.thumbnail((1600, 1600))
            return find.search(find.see(pipeline.png(img)), country, True)
        return find.search(name, country, owner=owner_here)
    except pipeline.BadImage as e:
        raise HTTPException(422, str(e))
    except gemini.ReaderError as e:
        raise HTTPException(e.status, str(e))


class StoresIn(BaseModel):
    token: str = Field(min_length=4, max_length=6000, pattern=r"^[\w=+/.%-]+$")
    title: str = Field("", max_length=200)
    query: str = Field("", max_length=120)
    country: str = "in"
    code: str = Field("", max_length=100)
    example: bool = False


@app.post("/api/find/stores", response_model=find.Stores)
def find_stores(request: Request, body: StoresIn) -> find.Stores:
    """Every shop that sells the chosen product, cheapest first."""
    if body.example:
        try:
            return find.example(body.token)
        except KeyError:
            raise HTTPException(404, "No such example")
    if body.country not in find.COUNTRIES:
        raise HTTPException(422, "Please choose a country from the list")
    limit(request, "find", 15)
    try:
        return find.stores(body.token, body.title, find.COUNTRIES[body.country][1], has_code(body.code), body.query)
    except gemini.ReaderError as e:
        raise HTTPException(e.status, str(e))


class SizeIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    size: str = Field(max_length=20)
    country: str = "in"
    code: str = Field("", max_length=100)


@app.post("/api/find/size", response_model=find.Option)
def find_size(request: Request, body: SizeIn) -> find.Option:
    """The same product in another pack size."""
    if body.country not in find.COUNTRIES or not any(body.size in v for v in find.USUAL.values()):
        raise HTTPException(422, "Please choose a size from the list")
    limit(request, "find", 15)
    try:
        return find.other_size(body.title, body.size, body.country, has_code(body.code))
    except gemini.ReaderError as e:
        raise HTTPException(e.status, str(e))


class LinkIn(BaseModel):
    token: str = Field(min_length=4, max_length=6000, pattern=r"^[\w=+/.%-]+$")
    shop: str = Field(max_length=60)
    title: str = Field(max_length=200)
    code: str = Field("", max_length=100)


@app.post("/api/find/link")
def find_link(request: Request, body: LinkIn) -> dict:
    limit(request, "link", 30)
    return {"link": find.shop_link(body.token, body.shop, body.title, has_code(body.code))}


class TrustIn(BaseModel):
    sites: list[Annotated[str, Field(max_length=100, pattern=trust.SITE.pattern)]] = Field(max_length=15)


@app.post("/api/find/trust")
def find_trust(request: Request, body: TrustIn) -> dict[str, Optional[str]]:
    """When each shop's web address was registered, from the public register. Costs no search."""
    limit(request, "trust", 40)
    return {k: v.isoformat() if v else None for k, v in trust.ages(body.sites).items()}


def can_chat(request: Request, country: str) -> None:
    if country not in find.COUNTRIES:
        raise HTTPException(422, "Please choose a country from the list")
    if not ai_here(request) or not config.SERPAPI_KEY:
        raise HTTPException(403, "The live chat isn't available where you are. The search box still works.")


class ChatIn(BaseModel):
    said: list[chat.Said] = Field(min_length=1, max_length=12)
    country: str = "in"


@app.post("/api/chat/open")
def chat_open(request: Request) -> dict:
    limit(request, "open", 20)
    if ai_here(request):
        chat.warm()
    return {"ok": True}


@app.post("/api/chat", response_model=chat.Heard)
def chat_listen(request: Request, body: ChatIn) -> chat.Heard:
    """Understand the message. The answer is a question, or what to look for in the shops."""
    can_chat(request, body.country)
    if body.said[-1].who != "you":
        raise HTTPException(422, "Write a message first")
    limit(request, "chat", 15)
    limit(request, "chat today", 40, 86400)
    try:
        return chat.listen(body.said, body.country)
    except gemini.ReaderError as e:
        raise HTTPException(e.status, str(e))


class AdviceIn(BaseModel):
    need: chat.Need
    country: str = "in"
    code: str = Field("", max_length=100)


@app.post("/api/chat/advice", response_model=chat.Advice)
def chat_advice(request: Request, body: AdviceIn) -> chat.Advice:
    """Ask the shops, then let the team choose one real product."""
    can_chat(request, body.country)
    limit(request, "advice", 8)
    limit(request, "advice today", 15, 86400)
    try:
        return chat.advise(body.need, body.country, has_code(body.code))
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


class ProductIn(BaseModel):
    name: str = Field(min_length=3, max_length=100)
    kind: str = Field(min_length=3, max_length=60)
    words: str = Field("", max_length=200)


@app.get("/api/own")
def own_products(request: Request, x_token: Annotated[str, Header()] = "") -> list[catalog.Product]:
    limit(request, "review", 60)
    owner(x_token)
    return catalog.own()


@app.post("/api/own", status_code=201)
def add_product(request: Request, body: ProductIn, x_token: Annotated[str, Header()] = "") -> dict:
    limit(request, "review", 60)
    owner(x_token)
    try:
        catalog.add(body.name, body.kind, body.words)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"ok": True}


@app.delete("/api/own/{pid}")
def remove_product(request: Request, pid: int, x_token: Annotated[str, Header()] = "") -> dict:
    limit(request, "review", 60)
    owner(x_token)
    if not catalog.remove(pid):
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
