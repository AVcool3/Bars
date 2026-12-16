"""Contract tests for the reliability API, fully offline.

The grade model is trained on the synthetic panel (thin markets noisier), the
fetchers return synthetic trade tapes, and we check:
* the JSON shape matches what the React <OddsBars> component reads
* a deep market grades better than a thin one
* the 24 h move range is wider for the thin one
* consensus/disagreement come out of the sources (equal weights, range)
* bad input gives 400, upstream failure gives 502, never a crash
* nothing in the response is NaN (JSON would break in the browser)
"""

import json
import math

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from bars import phase0
from bars.api.app import create_app
from bars.live import Fetchers, Models
from bars.sim.synthetic import T0, market, phase0_dataset


@pytest.fixture(scope="module")
def models():
    """Train the real Phase 0 pipeline on synthetic data, then reload it from JSON
    exactly as the API does in production (Models.load)."""
    _, m = phase0.evaluate(phase0_dataset(1500, seed=5), n_boot=50, n_perm=20, log=lambda *a: None)
    import tempfile, pathlib
    path = pathlib.Path(tempfile.mkdtemp()) / "grade_v0.json"
    path.write_text(json.dumps(m, default=float))
    return Models.load(path)


NOW = T0 + 7 * 86400
TAPES = {"DEEP": market(0.6, 150.0, np.random.default_rng(1)),
         "THIN": market(0.6, 0.7, np.random.default_rng(2))}


def fake_fetchers(fail=False):
    def trades(venue, mid, since):
        if fail:
            raise ConnectionError("venue down")
        return TAPES[mid]

    return Fetchers(
        trades=trades,
        market=lambda venue, mid: {"title": f"Test {mid}", "close_time": "2026-12-20T00:00:00Z",
                                   "category": "politics"},
        sources=lambda venue, mid, m: [
            {"name": "Other venue", "kind": "venue", "price": 0.55, "interval": [0.5, 0.6], "grade": "B"},
            {"name": "Options", "kind": "options-implied", "price": 0.58, "interval": None, "grade": None}])


@pytest.fixture(scope="module")
def client(models):
    return TestClient(create_app(fake_fetchers(), models))


def get(client, mid, venue="polymarket"):
    r = client.get("/v1/reliability", params={"venue": venue, "id": mid})
    assert r.status_code == 200, r.text
    return r.json()


def no_nans(x):
    if isinstance(x, float):
        return math.isfinite(x)
    if isinstance(x, dict):
        return all(no_nans(v) for v in x.values())
    if isinstance(x, list):
        return all(no_nans(v) for v in x)
    return True


def test_contract_shape(client, monkeypatch):
    import bars.live as live
    monkeypatch.setattr(live.time, "time", lambda: NOW)
    body = get(client, "DEEP")
    for k in ("market", "price", "grade", "grade_meaning", "score", "historical_frequency",
              "move_interval_24h", "features", "sources", "consensus", "disagreement", "as_of", "warnings"):
        assert k in body
    for gone in ("interval_90", "band_observed", "band_n"):
        assert gone not in body
    assert body["grade"] in "ABCD"
    assert body["market"]["venue"] == "polymarket"
    assert set(body["disagreement"]) == {"value", "level", "measure"}
    assert set(body["consensus"]) == {"price", "method", "n_sources"}
    assert set(body["historical_frequency"]) == {"observed", "interval", "n", "pooled", "note"}
    assert abs(sum(s["weight"] for s in body["sources"]) - 1) < 0.01
    assert no_nans(body)
    # same keys the React example fixture uses for each source
    ex = json.load(open("frontend/public/data/examples.json"))["markets"][0]["sources"][0]
    assert set(ex) <= set(body["sources"][0])


def test_deep_beats_thin(client, monkeypatch):
    import bars.live as live
    monkeypatch.setattr(live.time, "time", lambda: NOW)
    monkeypatch.setattr(live, "MOVE_ENABLED", True)      # range is off in production until retrained
    deep, thin = get(client, "DEEP"), get(client, "THIN")
    assert "ABCD".index(deep["grade"]) < "ABCD".index(thin["grade"])
    assert deep["score"] > thin["score"]
    w = lambda b: b["move_interval_24h"][1] - b["move_interval_24h"][0]
    assert w(thin) > w(deep)


def test_consensus_sits_between_sources(client, monkeypatch):
    import bars.live as live
    monkeypatch.setattr(live.time, "time", lambda: NOW)
    b = get(client, "DEEP")
    ps = [s["price"] for s in b["sources"]]
    assert min(ps) <= b["consensus"]["price"] <= max(ps)
    assert b["consensus"]["n_sources"] == 3
    assert b["disagreement"]["value"] == pytest.approx(max(ps) - min(ps))
    assert b["disagreement"]["level"] in ("low", "medium", "high")


def test_bad_input_and_upstream_failure(models):
    c = TestClient(create_app(fake_fetchers(), models))
    assert c.get("/v1/reliability", params={"venue": "nyse", "id": "X"}).status_code == 400
    assert c.get("/v1/reliability", params={"venue": "kalshi"}).status_code == 422
    down = TestClient(create_app(fake_fetchers(fail=True), models))
    assert down.get("/v1/reliability", params={"venue": "kalshi", "id": "X"}).status_code == 502


def test_no_model_degrades_gracefully():
    c = TestClient(create_app(fake_fetchers(), Models()))
    b = c.get("/v1/reliability", params={"venue": "polymarket", "id": "DEEP"}).json()
    assert b["grade"] is None and any("not trained" in w for w in b["warnings"])
    assert c.get("/v1/health").json()["ok"] is True
