"""Gemini, called over plain HTTPS: it reads product photos, answers for the chat team and makes embeddings."""
from __future__ import annotations

import base64
import json
import threading
import time
from datetime import date

import httpx
from pydantic import BaseModel

from . import config


class ReaderError(Exception):
    """A problem the visitor should be told about in plain words."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


_lock, _used = threading.Lock(), {"day": date.today(), "n": 0}


def spend(n: int = 1) -> None:
    """Count model calls so a public demo can't use up the whole free plan."""
    with _lock:
        if _used["day"] != date.today():
            _used.update(day=date.today(), n=0)
        if _used["n"] + n > config.DAILY_LIMIT:
            raise ReaderError("Today's free limit is used up. The search box still works, or come back tomorrow.", 429)
        _used["n"] += n


def schema(model: type[BaseModel]) -> dict:
    """Pydantic's JSON Schema with the $refs written out, and only the keywords the API lists."""
    full = model.model_json_schema()
    defs = full.get("$defs", {})
    keep = {"type", "description", "properties", "required", "items", "enum", "anyOf", "minItems", "maxItems"}

    def walk(node):
        if "$ref" in node:
            return walk({**defs[node["$ref"].split("/")[-1]], **{k: v for k, v in node.items() if k != "$ref"}})
        out = {}
        for k, v in node.items():
            if k not in keep:
                continue
            if k == "properties":
                v = {n: walk(p) for n, p in v.items()}
            elif k == "items":
                v = walk(v)
            elif k == "anyOf":
                v = [walk(x) for x in v]
            out[k] = v
        if "properties" in out:
            out["required"] = list(out["properties"])        # every field answered, null when unknown
        return out

    return walk(full)


WAITS = [1, 3]                                  # Google's servers are sometimes busy for a moment: wait and try again


def _post(path: str, body: dict, timeout: float = 90) -> dict:
    if not config.GEMINI_API_KEY:
        raise ReaderError("The AI isn't switched on here. The search box still works.", 503)
    for wait in [*WAITS, None]:
        try:
            r = httpx.post(f"{config.GEMINI_BASE_URL}/models/{path}", json=body, timeout=timeout,
                           headers={"x-goog-api-key": config.GEMINI_API_KEY})
        except httpx.HTTPError as e:
            raise ReaderError("The AI didn't answer. Please try again.") from e
        if r.status_code not in (500, 502, 503, 504) or wait is None:
            break
        print(f"Gemini busy ({r.status_code}), trying again", flush=True)
        time.sleep(wait)
    if r.status_code == 429:
        raise ReaderError("The free AI limit is used up for now. Please try again later.", 429)
    if r.status_code >= 400:
        try:
            detail = r.json()["error"]["message"]
        except Exception:
            detail = r.text
        print(f"Gemini error {r.status_code}: {detail[:300]}", flush=True)      # for the owner's log, never the visitor
        err = ReaderError("The AI is busy right now. Please try again in a moment.")
        err.detail, err.code = detail, r.status_code                            # type: ignore[attr-defined]
        raise err
    return r.json()


def ask(prompt: str, images: list[bytes] = (), answer: type[BaseModel] | None = None, system: str = "") -> str:
    parts: list[dict] = []
    for i, img in enumerate(images):
        parts += [{"text": f"Picture {i}:"}, {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(img).decode()}}]
    body: dict = {"contents": [{"role": "user", "parts": [*parts, {"text": prompt}]}], "generationConfig": {"temperature": 0}}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    spend()
    path = f"{config.GEMINI_MODEL}:generateContent"
    if answer is None:
        data = _post(path, body)
    else:
        s = schema(answer)
        body["generationConfig"]["responseFormat"] = {"text": {"mimeType": "APPLICATION_JSON", "schema": s}}
        try:
            data = _post(path, body)
        except ReaderError as e:                             # older models use the earlier field names
            if getattr(e, "code", 0) != 400 or "responseFormat" not in getattr(e, "detail", "").replace("response_format", "responseFormat"):
                raise
            del body["generationConfig"]["responseFormat"]
            body["generationConfig"].update(responseMimeType="application/json", responseJsonSchema=s)
            data = _post(path, body)
    try:
        text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"] if not p.get("thought"))
    except (KeyError, IndexError, TypeError) as e:
        raise ReaderError("The AI gave no answer. Please try again.") from e
    if not text.strip():
        raise ReaderError("The AI gave no answer. Please try again.")
    return text


def embed(texts: list[str], task: str, count: bool = True, timeout: float = 30) -> list[list[float]]:
    if count:                                   # the product search has a daily number of its own
        spend()
    m = config.GEMINI_EMBED_MODEL
    body = {"requests": [{"model": f"models/{m}", "content": {"parts": [{"text": t}]}, "taskType": task,
                          "outputDimensionality": 768} for t in texts]}
    return [e["values"] for e in _post(f"{m}:batchEmbedContents", body, timeout)["embeddings"]]
