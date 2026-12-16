"""Error Bars HTTP API.

Run locally:
    uvicorn bars.api.app:app --reload --port 8000
Then:
    curl "localhost:8000/v1/reliability?venue=kalshi&id=KXFEDDECISION-27JAN-C25"

Endpoints
---------
GET /v1/health                    -> {"ok": true, "model": {...} | null}
GET /v1/reliability?venue=&id=    -> RELIABILITY object (see bars/live.py and
                                     frontend/public/data/examples.json)
GET /v1/evidence                  -> the latest Phase 0 results (aggregate statistics)
POST /v1/verify                   -> check a sentence about a market before publishing it
                                     (see bars/verify.py). Body:
                                     {"venue": "kalshi", "market_id": "...", "claim": "...",
                                      "stated_probability": 0.64, "stated_as_of": "ISO time"}

The app is built by ``create_app(fetchers, models)`` so tests can inject fake
fetchers and a small model. CORS is open (GET only) so the React badge can be
embedded on any site.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from typing import Literal

from pydantic import BaseModel, Field

from .. import paths
from ..live import Fetchers, Models, reliability
from ..verify import VerifyFetchers, verify

VENUES = ("kalshi", "polymarket", "gemini")
# Installed package copy if present, else the repo file (see bars/paths.py).
RESULTS = paths.report_path("phase0_results.json")


class VerifyRequest(BaseModel):
    """Body of POST /v1/verify. Only venue and market_id are required."""
    venue: str = Field(..., description="kalshi | polymarket")
    market_id: str = Field(..., min_length=1, max_length=200)
    claim: str | None = Field(None, max_length=2000, description="the sentence to check")
    stated_probability: float | None = Field(None, ge=0, le=1, description="overrides the % parsed from claim")
    stated_as_of: str | None = Field(None, description="when the number was observed (ISO 8601)")
    # How the sentence is read. "rules" = regular expressions (the default until
    # benchmark 2 decides, docs/BENCHMARK2_PROTOCOL.md §4). "model" = Claude via
    # bars/claim_reader.py; needs ANTHROPIC_API_KEY on the server, and falls back
    # to the rules (saying so in reading.source / reading.error) without one.
    reader: Literal["rules", "model"] = Field("rules", description="rules | model")


def create_app(fetchers: Fetchers | None = None, models: Models | None = None,
               verify_fetchers: VerifyFetchers | None = None) -> FastAPI:
    app = FastAPI(title="Error Bars", version="0.1.0",
                  description="Reliability grades and error bars for prediction-market prices.")
    # POST is allowed for /v1/verify; nothing here uses cookies or credentials.
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])
    state = {"fetch": fetchers, "models": models, "vfetch": verify_fetchers}

    def vfetch() -> VerifyFetchers:
        if state["vfetch"] is None:             # lazily, like fetch(): tests inject fakes
            from .verify_fetchers import real as real_verify
            state["vfetch"] = real_verify()
        return state["vfetch"]

    def fetch() -> Fetchers:
        if state["fetch"] is None:              # import lazily: tests never touch the network module
            from .fetchers import real
            state["fetch"] = real()
        return state["fetch"]

    def mdl() -> Models:
        if state["models"] is None:
            state["models"] = Models.load()
        return state["models"]

    @app.get("/v1/health")
    def health():
        return {"ok": True, "model": mdl().meta or None}

    @app.get("/v1/reliability")
    def get_reliability(venue: str = Query(..., description="kalshi | polymarket | gemini"),
                        id: str = Query(..., min_length=1, max_length=200)):
        if venue not in VENUES:
            raise HTTPException(400, f"venue must be one of {VENUES}")
        try:
            return reliability(venue, id, fetch(), mdl())
        except HTTPException:
            raise
        except Exception as e:  # upstream venue error: say so plainly rather than a bare 500
            raise HTTPException(502, f"could not reach {venue}: {type(e).__name__}") from e

    @app.post("/v1/verify")
    def post_verify(req: VerifyRequest):
        if req.venue not in ("kalshi", "polymarket"):
            raise HTTPException(400, "venue must be kalshi or polymarket (Gemini has no rules text yet)")
        try:
            reader = None
            if req.reader == "model":
                from bars.claim_reader import reader_for
                reader = reader_for(published=req.stated_as_of)
            return verify(req.venue, req.market_id, vfetch(), claim=req.claim,
                          stated_probability=req.stated_probability, stated_as_of=req.stated_as_of,
                          reader=reader)
        except Exception as e:  # upstream venue error
            raise HTTPException(502, f"could not reach {req.venue}: {type(e).__name__}") from e

    @app.get("/v1/evidence")
    def evidence():
        if not RESULTS.exists():
            raise HTTPException(404, "Phase 0 has not been run yet")
        return json.loads(RESULTS.read_text())

    return app


app = create_app()
