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

The app is built by ``create_app(fetchers, models)`` so tests can inject fake
fetchers and a small model. CORS is open (GET only) so the React badge can be
embedded on any site.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from ..live import Fetchers, Models, reliability

VENUES = ("kalshi", "polymarket", "gemini")
RESULTS = Path(__file__).resolve().parents[2] / "reports" / "phase0_results.json"


def create_app(fetchers: Fetchers | None = None, models: Models | None = None) -> FastAPI:
    app = FastAPI(title="Error Bars", version="0.1.0",
                  description="Reliability grades and error bars for prediction-market prices.")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])
    state = {"fetch": fetchers, "models": models}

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

    @app.get("/v1/evidence")
    def evidence():
        if not RESULTS.exists():
            raise HTTPException(404, "Phase 0 has not been run yet")
        return json.loads(RESULTS.read_text())

    return app


app = create_app()
