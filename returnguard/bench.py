"""Many merchants the model was never tuned on: does the headline hold, and how much does it wobble?

Seeds 5001+ are merchants with normal behaviour; drift seeds add a courier outage in tier-3 pincodes, more
abuse rings (several appearing only in the test fortnight) and a busier test window. Development used seeds
1 to 30, so none of these were looked at while the features or costs were being chosen.
"""
from __future__ import annotations

import os
import statistics as st
import time
from concurrent.futures import ProcessPoolExecutor

from .generate import generate
from .pipeline import run
from .score import evaluate

KEYS = ("precision", "recall", "flag_rate", "fpr", "net", "fp_cost", "prevented")


def one(args) -> dict:
    seed, drift, per_day = args
    orders, outcomes, key = generate(seed, per_day, drift)
    res = run(orders, outcomes)
    s = evaluate(res, key, curve_points=20)
    blind = evaluate(run(orders, outcomes, blind=True), key, curve_points=20)
    rules = {k: v for k, v in s["rules"].items() if k != "model"}
    best = max(rules.values(), key=lambda v: v["net"])
    tier = s["groups"]["tier"]
    return {
        "seed": seed, "drift": drift, "orders": s["orders"], "auc": s["auc"], "ap": s["ap"], "base_rate": s["base_rate"],
        "loss_total": s["loss_total"], **{k: s["policy"][k] for k in KEYS},
        "best_rule": best["label"], "rule": {k: best[k] for k in KEYS},
        "rules": {k: {x: v[x] for x in ("precision", "recall", "net", "flag_rate")} for k, v in rules.items()},
        "blind": {k: blind["policy"][k] for k in KEYS} | {"fpr_tier3": blind["groups"]["tier"].get("tier3", {}).get("fpr", 0),
                                                         "fpr_metro": blind["groups"]["tier"].get("metro", {}).get("fpr", 0)},
        "fpr_tier3": tier.get("tier3", {}).get("fpr", 0), "fpr_metro": tier.get("metro", {}).get("fpr", 0),
        "rings": {k: s["rings"][k] for k in ("planted", "caught", "test_only", "test_only_caught", "flagged_groups", "true_groups")},
        "ci": s["ci"],
    }


def summarise(runs: list[dict]) -> dict:
    def band(xs):
        xs = list(xs)
        return {"mean": st.fmean(xs), "min": min(xs), "max": max(xs), "sd": st.pstdev(xs)}
    out = {"merchants": len(runs), "orders": sum(r["orders"] for r in runs)}
    for k in ("auc", "ap", "base_rate", *KEYS, "fpr_tier3", "fpr_metro"):
        out[k] = band(r[k] for r in runs)
    out["rule"] = {k: band(r["rule"][k] for r in runs) for k in KEYS}
    out["blind"] = {k: band(r["blind"][k] for r in runs) for k in (*KEYS, "fpr_tier3", "fpr_metro")}
    out["beats_best_rule"] = sum(r["net"] > r["rule"]["net"] for r in runs)
    out["rules"] = {k: {x: band(r["rules"][k][x] for r in runs) for x in ("precision", "recall", "net", "flag_rate")}
                    for k in runs[0]["rules"]}
    ring = {k: sum(r["rings"][k] for r in runs) for k in runs[0]["rings"]}
    ring["precision"] = ring["true_groups"] / ring["flagged_groups"] if ring["flagged_groups"] else 0
    ring["recall"] = ring["caught"] / ring["planted"] if ring["planted"] else 0
    out["rings"] = ring
    out["net_per_1000"] = band(r["net"] / r["orders"] * 1000 for r in runs)
    return out


def bench(n: int = 20, per_day: int = 160, workers: int | None = None) -> dict:
    t0 = time.perf_counter()
    jobs = [(5000 + i, False, per_day) for i in range(1, n + 1)] + [(6000 + i, True, per_day) for i in range(1, n + 1)]
    with ProcessPoolExecutor(workers or max(1, min(4, (os.cpu_count() or 2) - 1))) as ex:
        runs = list(ex.map(one, jobs))
    return {"normal": summarise([r for r in runs if not r["drift"]]), "drift": summarise([r for r in runs if r["drift"]]),
            "runs": runs, "seconds": time.perf_counter() - t0, "per_day": per_day}
