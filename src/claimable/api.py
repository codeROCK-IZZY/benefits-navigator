"""HTTP API and web app. Descriptions and household details are processed in memory and never stored or logged."""

from __future__ import annotations

import json
import os
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from claimable.agent import Navigator, explain
from claimable.engine import evaluate
from claimable.household import Household
from claimable.llm import chat_model

HERE = Path(__file__).resolve().parent
EXAMPLES = json.loads((HERE / "data" / "examples.json").read_text(encoding="utf-8"))


class CheckReq(BaseModel):
    text: str = Field(min_length=10, max_length=3000)


class RateLimit:
    def __init__(self, per_minute: int) -> None:
        self.per_minute, self.hits = per_minute, defaultdict(deque)  # type: ignore[var-annotated]

    def check(self, key: str) -> None:
        q, t = self.hits[key], time.monotonic()
        while q and t - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_minute:
            raise HTTPException(429, "Too many checks. Wait a minute and try again.")
        q.append(t)


def create_app(model: Any = "auto", static_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="Claimable", version="1.0", docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    cm = chat_model() if model == "auto" else ((model, "test") if model is not None else None)
    nav = Navigator(cm[0] if cm else None)
    limit = RateLimit(int(os.environ.get("CLAIMABLE_RATE", "30")))

    @app.middleware("http")
    async def headers(request: Request, call_next: Any) -> Response:
        if request.method == "POST" and request.headers.get("x-claimable") != "1":
            return JSONResponse({"detail": "Missing X-Claimable header."}, status_code=403)
        resp: Response = await call_next(request)
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["X-Frame-Options"] = "DENY"
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    def client(request: Request) -> str:
        return request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "?")

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "reader_model": cm[1] if cm else None}

    @app.get("/api/examples")
    def examples() -> list[dict[str, str]]:
        return EXAMPLES

    @app.post("/api/check")
    def check(body: CheckReq, request: Request) -> dict[str, Any]:
        """Plain-language description in; either follow-up questions or results out."""
        limit.check(client(request))
        try:
            return nav.run(body.text)
        except ValidationError as e:
            raise HTTPException(422, "Some details didn't add up. Check the numbers and try again.") from e

    @app.post("/api/evaluate")
    def evaluate_household(body: Household, request: Request) -> dict[str, Any]:
        """Structured household in (the same shape the engine uses); results out."""
        limit.check(client(request))
        return {"status": "done", "household": body.model_dump(), **explain(body, evaluate(body))}

    static = static_dir or HERE / "web"
    if static.exists():
        app.mount("/", StaticFiles(directory=static, html=True), name="web")
    return app
