"""The whole loop: features → model → thresholds tuned on validation → actions for the orders still in flight.

Labelled orders (those whose outcome the merchant knows) are split by time: the earlier two thirds fit the model,
the later third tunes the thresholds. Orders without a known outcome are the queue the merchant must act on
now. For a synthetic merchant that queue is exactly the sealed test fortnight.
"""
from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field

from . import rings
from .features import build, reason
from .model import Model
from .policy import CONFIRM, SHIP, decide, gain, strong, tune
from .records import Order, Outcome

RULES = {
    "all_cod": "Every COD order",
    "cod_high": "COD orders over ₹1,500",
    "cod_first": "First-time COD orders",
    "bad_pincodes": "COD to the worst 15% of pincodes",
    "repeat_returner": "Customers who sent an order back before",
}


@dataclass
class Result:
    rows: list[dict]
    model: Model
    t_confirm: float
    t_strong: float
    val: dict
    rings: list[dict]
    rules: dict = field(default_factory=dict)
    seconds: float = 0.0
    cutoff: int = 0

    @property
    def queue(self) -> list[dict]:
        return [r for r in self.rows if r["window"] == "queue"]


def run(orders: list[Order], outcomes: list[Outcome], blind: bool = False) -> Result:
    t0 = time.perf_counter()
    if not orders:
        raise ValueError("no orders")
    known = {r.order: r for r in outcomes}
    feats, facts = build(orders, outcomes)
    labelled = sorted(x["order"].day for x in facts if x["order"].id in known)
    if len(labelled) < 300:
        raise ValueError(f"only {len(labelled)} orders have a known outcome; at least 300 are needed to learn from")
    cutoff = labelled[len(labelled) * 2 // 3]
    fit_f, fit_y = [], []
    for f, x in zip(feats, facts):
        o = x["order"]
        if o.id in known and o.day < cutoff:
            fit_f.append(f)
            fit_y.append(int(known[o.id].outcome != "kept"))
    if len(set(fit_y)) < 2:
        raise ValueError("the training orders need both kept and sent-back outcomes")
    model = Model(blind=blind).fit(fit_f, fit_y)

    rows = []
    for f, x in zip(feats, facts):
        o = x["order"]
        w = "queue" if o.id not in known else "fit" if o.day < cutoff else "val"
        r = {"id": o.id, "day": o.day, "window": w, "p": model.prob(f), "payment": o.payment, "value": o.value,
             "tier": o.tier, "category": o.category, "customer": o.customer, "pincode": o.pincode,
             "first": x["first"], "cust_lost": x["cust_lost"], "order": o}
        if w != "queue":
            k = known[o.id]
            r.update(outcome=k.outcome, loss=k.loss)
        r["ring"] = ring_hit(x)
        if w == "queue":
            top = [(n, c) for n, c in model.contributions(f) if c > 0][:3]
            r["reasons"] = [{"text": reason(n, x), "weight": round(c, 2), "feature": n} for n, c in top]
            if r["ring"]:
                r["reasons"].insert(0, {"text": f"Linked group: {x['devices']} accounts on this device, "
                                                f"{x['cluster']} accounts linked in all", "weight": None, "feature": "ring"})
                r["reasons"] = r["reasons"][:3]
        rows.append(r)

    val_rows = [r for r in rows if r["window"] == "val"]
    t_confirm, t_strong, val_net = tune([r for r in val_rows if not r["ring"]])
    for r in rows:
        a = strong(r["payment"]) if r["ring"] else decide(r["p"], r["payment"], t_confirm, t_strong)
        r["action"] = a.name
    val_net += sum(gain(strong(r["payment"]), r["outcome"], r["loss"], r["value"]) for r in val_rows if r["ring"])
    val = summary(val_rows)
    val["net"] = val_net

    # simple rules a merchant might use instead, judged later on the same orders
    pins = defaultdict(lambda: [0, 0])
    for r in rows:
        if r["window"] != "queue":
            pins[r["pincode"]][0] += 1
            pins[r["pincode"]][1] += r["outcome"] != "kept"
    rated = sorted(((l / n, p) for p, (n, l) in pins.items() if n >= 10), reverse=True)
    worst = {p for _, p in rated[:max(1, len(rated) * 15 // 100)]}
    rules = {k: set() for k in RULES}
    for r in rows:
        if r["window"] != "queue":
            continue
        cod = r["payment"] == "cod"
        if cod:
            rules["all_cod"].add(r["id"])
            if r["value"] > 150000:
                rules["cod_high"].add(r["id"])
            if r["first"]:
                rules["cod_first"].add(r["id"])
            if r["pincode"] in worst:
                rules["bad_pincodes"].add(r["id"])
        if r["cust_lost"]:
            rules["repeat_returner"].add(r["id"])
    return Result(rows, model, t_confirm, t_strong, val, rings.find(orders, outcomes), rules,
                  time.perf_counter() - t0, cutoff)


def ring_hit(x: dict) -> bool:
    """Point-in-time ring check: many accounts on one device or address, and no clean history to say otherwise."""
    tied = x["devices"] >= 3 or (x["cluster"] >= 4 and x["on_addr"] >= 3)
    clean = x["cluster_known"] >= 3 and x["cluster_lost"] / x["cluster_known"] < .5
    return tied and not clean


def summary(rows: list[dict], t_confirm: float | None = None, t_strong: float | None = None) -> dict:
    """Counts on labelled rows at the rows' own actions."""
    tp = fp = fn = tn = 0
    for r in rows:
        lost, flag = r["outcome"] != "kept", r.get("action", "ship") != "ship"
        tp += lost and flag
        fp += flag and not lost
        fn += lost and not flag
        tn += not lost and not flag
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": tp / (tp + fp) if tp + fp else 0.0, "recall": tp / (tp + fn) if tp + fn else 0.0}


__all__ = ["run", "Result", "RULES", "summary", "gain", "strong", "CONFIRM", "SHIP"]
