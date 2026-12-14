"""Regression tests for the independent review (deviation D6).

Each test pins down one finding so it cannot silently come back.
"""
import gzip
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bars import phase0
from bars.metrics.liquidity import dollar_volume, trade_usd

DAY = 86400.0


def test_no_side_volume_is_cash_paid():
    """Finding 6: a taker buying NO at YES-price 0.10 pays 0.90 per contract."""
    t = pd.DataFrame({"ts": [1, 2], "price": [0.10, 0.10], "size": [100, 100], "side": [1, -1]})
    assert list(trade_usd(t)) == pytest.approx([10.0, 90.0])
    assert dollar_volume(t) == pytest.approx(100.0)
    # relabelling YES<->NO no longer changes the volume
    flipped = t.assign(price=1 - t.price, side=-t.side)
    assert dollar_volume(flipped) == pytest.approx(dollar_volume(t))


def test_split_keeps_ties_on_one_side():
    """Finding 9: 30 markets closing at the same instant must not straddle train/test."""
    close = np.r_[np.arange(70) * DAY, np.full(30, 69 * DAY + 5)]
    df = pd.DataFrame({"venue": "polymarket", "close": close})
    tr, te = phase0.split(df)
    assert tr.close.max() < te.close.min()
    assert (te.close == 69 * DAY + 5).sum() == 30


def test_within_venue_gap_ignores_a_venue_offset():
    """Finding 3: venue X is worse overall and holds most D markets; no grade effect inside either venue."""
    rng = np.random.default_rng(0)
    rows = []
    for venue, offset, share_d in (("kalshi", 0.0, 0.2), ("polymarket", 0.05, 0.8)):
        for _ in range(4000):
            g = "D" if rng.random() < share_d else "A"
            rows.append({"venue": venue, "grade_v0": g, "eb": offset + rng.normal(0, 0.01)})
    d = pd.DataFrame(rows)
    W = d.venue.value_counts(normalize=True).to_dict()
    assert phase0.gap(d) > 0.02                         # pooled: fake effect
    assert abs(phase0.gap(d, weights=W)) < 0.002         # within venue: none


def _write(dirpath: Path, name: str, df: pd.DataFrame):
    dirpath.mkdir(parents=True, exist_ok=True)
    with gzip.open(dirpath / name, "wt") as fh:
        df.to_csv(fh, index=False)


def test_snapshot_uses_scheduled_close_and_drops_markets_already_over(tmp_path):
    """Finding 1: an early close must not move the snapshot, and a market that
    was already over at the snapshot is not a forecast."""
    vd = tmp_path / "polymarket"
    sched_end = 100 * DAY
    trades = pd.DataFrame({"ts": np.linspace(80 * DAY, 99.5 * DAY, 200), "price": 0.4, "size": 10.0,
                           "side": 1, "wallet": "w", "usd": 4.0})
    meta = pd.DataFrame([
        {"venue": "polymarket", "category": "politics", "series": "x", "ticker": "ON_TIME", "event": "e1",
         "title": "", "open_time": 0, "close_time": sched_end, "result": "no", "volume": 1, "neg_risk": False},
        {"venue": "polymarket", "category": "politics", "series": "x", "ticker": "EARLY", "event": "e2",
         "title": "", "open_time": 0, "close_time": 90 * DAY, "result": "yes", "volume": 1, "neg_risk": False},
    ])
    vd.mkdir(parents=True)
    meta.to_csv(vd / "markets.csv", index=False)
    pd.DataFrame([{"ticker": "ON_TIME", "end_date": sched_end, "closed_time": sched_end, "found": True},
                  {"ticker": "EARLY", "end_date": sched_end, "closed_time": 90 * DAY, "found": True}]
                 ).to_csv(vd / "schedule.csv", index=False)
    _write(vd / "trades", "ON_TIME.csv.gz", trades)
    _write(vd / "trades", "EARLY.csv.gz", trades[trades.ts < 90 * DAY])
    df = phase0.build_dataset(tmp_path, log=lambda *a: None)
    assert list(df.ticker) == ["ON_TIME"]                       # EARLY was over at the snapshot
    assert df.s.iloc[0] == sched_end - DAY                      # anchored to the schedule
    assert df.cluster.iloc[0].startswith("day:")


def test_kalshi_schedule_rules(tmp_path):
    vd = tmp_path / "kalshi"
    vd.mkdir()
    pd.DataFrame([
        {"ticker": "FIXED", "close_time": "2026-05-01T14:00:00Z", "expected_expiration_time": "2026-05-01T15:00:00Z",
         "latest_expiration_time": None, "can_close_early": False, "found": True},
        {"ticker": "BYDATE", "close_time": "2026-05-01T14:00:00Z", "expected_expiration_time": "2027-01-01T05:00:00Z",
         "latest_expiration_time": None, "can_close_early": True, "found": True},
    ]).to_csv(vd / "schedule.csv", index=False)
    sc = phase0._schedule(vd, "kalshi")
    assert sc["FIXED"][0] == sc["FIXED"][1]                     # fixed close: schedule = close
    assert sc["BYDATE"][0] > sc["BYDATE"][1]                    # closed early: schedule is later


def test_symmetric_kalshi_event_keeps_actual_close(tmp_path):
    """An event whose markets all stop together (e.g. an election call) is anchored
    to that moment, even if Kalshi's expected expiration is weeks later."""
    vd = tmp_path / "kalshi"
    vd.mkdir()
    close = "2026-11-04T06:00:00Z"
    meta = pd.DataFrame([{"venue": "kalshi", "category": "politics", "kalshi_category": "Elections",
                          "series": "S", "ticker": t, "event": "EV", "title": "", "open_time": "2026-10-01T00:00:00Z",
                          "close_time": close, "result": r, "volume": 100} for t, r in (("EV-A", "yes"), ("EV-B", "no"))])
    meta.to_csv(vd / "markets.csv", index=False)
    pd.DataFrame([{"ticker": t, "close_time": close, "expected_expiration_time": "2026-12-01T00:00:00Z",
                   "latest_expiration_time": None, "can_close_early": True, "found": True} for t in ("EV-A", "EV-B")]
                 ).to_csv(vd / "schedule.csv", index=False)
    c = pd.Timestamp(close).timestamp()
    tr = pd.DataFrame({"ts": np.linspace(c - 6 * DAY, c - 60, 100), "price": 0.5, "size": 10.0, "side": 1})
    for t in ("EV-A", "EV-B"):
        _write(vd / "trades", f"{t}.csv.gz", tr)
    df = phase0.build_dataset(tmp_path, log=lambda *a: None)
    assert len(df) == 2 and (df.s == c - DAY).all()
