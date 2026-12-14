"""scripts/run_attacks.py writes the JSON the frontend reads (tiny grid)."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("run_attacks", ROOT / "scripts" / "run_attacks.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_run_attacks_writes_valid_json(tmp_path):
    out = tmp_path / "attacks.json"
    _load().main(["--depths", "3", "--budgets", "250", "--seeds", "1", "--n-train", "40",
                  "--learn-depths", "3", "--learn-iters", "1", "--learn-pop", "4", "--learn-eps", "1",
                  "--learn-eval", "2", "--workers", "2", "--quiet", "--out", str(out)])
    d = json.loads(out.read_text())
    assert set(d) == {"status", "generated_at", "attacks", "learned", "notes"}
    assert d["status"] == "final"
    assert set(d["learned"]) == {"method", "summary"}
    assert any("never run against live markets" in n for n in d["notes"])
    names = {r["attack"] for r in d["attacks"]}
    assert {"pump", "split_pump", "wash_ring", "thin_hours", "stale_print"} <= names
    for r in d["attacks"]:
        assert set(r) == {"attack", "depth_usd", "budget_usd", "price_move", "cost_usd",
                          "grade_before", "grade_after", "detected"}
        assert r["grade_before"] in "ABCD" and r["grade_after"] in "ABCD"
        assert isinstance(r["detected"], bool)
