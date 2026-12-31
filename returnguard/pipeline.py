"""The whole loop: features → model → thresholds tuned on validation → actions for the orders still in flight.

Labelled orders (those whose outcome the merchant knows) are split by time: the earlier two thirds fit the model,
the later third tunes the thresholds. Orders without a known outcome are the queue the merchant must act on
now. For a synthetic merchant that queue is exactly the sealed test fortnight.
"""
from __future__ import annotations

import csv
import io
import math
import time
from collections import defaultdict
from dataclasses import dataclass, field

from . import rings
from .features import History, build, reason
from .model import Model
from .policy import ACTIONS, CONFIRM, SHIP, decide, gain, strong, tune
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
    as_of: int = 0
    mature_by: int = 0
    history: History | None = None

    @property
    def queue(self) -> list[dict]:
        return [r for r in self.rows if r["window"] == "queue"]


def run(orders: list[Order], outcomes: list[Outcome], blind: bool = False, as_of: int | None = None) -> Result:
    """Train, tune and decide as the merchant would on day `as_of`.

    `as_of` is the go-live day: the export date, by default the day after the last outcome was learned. Orders
    placed from then on, with no outcome, are the queue. Older orders with no outcome are still in flight. Of the
    labelled orders, only mature ones (old enough that any outcome would be known by now) are learned from,
    because among recent orders the RTOs come back first and would make the recent past look worse than it was.
    """
    t0 = time.perf_counter()
    if not orders:
        raise ValueError("no orders")
    known = {r.order: r for r in outcomes}
    if as_of is None:
        as_of = max((r.known_day for r in outcomes), default=max(o.day for o in orders)) + 1
    late = [r for r in outcomes if r.known_day >= as_of]
    if late:
        raise ValueError(f"{len(late)} outcomes are dated on or after the go-live day; they were not known yet")
    day_of = {o.id: o.day for o in orders}
    delays = sorted(r.known_day - day_of[r.order] for r in outcomes if r.order in day_of)
    mature_by = min(45, delays[int(len(delays) * .99)] if delays else 30)   # how long outcomes take to settle
    history = History()
    feats, facts = build(orders, outcomes, history)
    labelled = sorted(x["order"].day for x in facts if x["order"].id in known and x["order"].day + mature_by < as_of)
    if len(labelled) < 300:
        raise ValueError(f"only {len(labelled)} orders have a settled outcome (older than {mature_by} days with a known "
                         f"result); at least 300 are needed to learn from")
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
        if o.id in known:
            w = "fit" if o.day < cutoff else "val" if o.day + mature_by < as_of else "settling"
        else:
            w = "queue" if o.day >= as_of else "in_flight"
        r = {"id": o.id, "day": o.day, "window": w, "p": model.prob(f), "payment": o.payment, "value": o.value,
             "tier": o.tier, "category": o.category, "customer": o.customer, "pincode": o.pincode,
             "first": x["first"], "cust_lost": x["cust_lost"], "order": o}
        if o.id in known:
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
        if "outcome" in r:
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
                  time.perf_counter() - t0, cutoff, as_of, mature_by, history)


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


def score_live(res: Result, o: Order) -> dict:
    """Scores one new order at checkout against everything known, in constant time. Nothing is changed."""
    f, x = res.history.score(o, commit=False)
    p = res.model.prob(f)
    ring = ring_hit(x)
    a = strong(o.payment) if ring else decide(p, o.payment, res.t_confirm, res.t_strong)
    contrib = res.model.contributions(f)
    why = [{"text": reason(n, x), "weight": round(c, 2)} for n, c in contrib if c > 0][:4]
    calm = [{"text": reason(n, x), "weight": round(c, 2)} for n, c in contrib[::-1] if c < 0][:2]
    if ring:
        why.insert(0, {"text": f"Linked group: {x['devices']} accounts on this device", "weight": None})
    return {"id": o.id, "p": p, "action": a.name, "label": a.label, "ring": ring, "why": why[:4], "calm": calm}


def safe_cell(v) -> str:
    """Spreadsheet-safe text: a cell starting with = + - @ would run as a formula when the CSV is opened in Excel."""
    v = str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def decisions_text(res: Result) -> str:
    from .api import date_of
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["order", "date", "risk", "action", "what_to_do", "reason_1", "reason_2", "reason_3"])
    for r in sorted(res.queue, key=lambda r: -r["p"]):
        why = [x["text"] for x in r["reasons"]] + ["", "", ""]
        w.writerow([safe_cell(c) for c in (r["id"], date_of(r["day"]), f"{r['p']:.4f}", r["action"],
                                           ACTIONS[r["action"]].label, *why[:3])])
    return buf.getvalue()


def monitor(res: Result) -> dict:
    """Is today's traffic still like the traffic the thresholds were tuned on? Checked without any outcomes."""
    val = [r for r in res.rows if r["window"] == "val"]
    q = res.queue
    if not val or not q:
        return {"psi": 0.0, "psi_label": "no queue", "val_flag": 0, "queue_flag": 0, "val_cod": 0, "queue_cod": 0,
                "warnings": []}
    cuts = sorted(r["p"] for r in val)
    edges = [cuts[len(cuts) * i // 10] for i in range(1, 10)]
    def shares(rows):
        n = [0] * 10
        for r in rows:
            n[sum(r["p"] >= e for e in edges)] += 1
        return [max(c / len(rows), 1e-4) for c in n]
    a, b = shares(val), shares(q)
    psi = sum((y - x) * math.log(y / x) for x, y in zip(a, b))
    flag = lambda rows: sum(r["action"] != "ship" for r in rows) / len(rows)
    cod = lambda rows: sum(r["payment"] == "cod" for r in rows) / len(rows)
    out = {"psi": psi, "psi_label": "stable" if psi < .1 else "shifting" if psi < .25 else "shifted",
           "val_flag": flag(val), "queue_flag": flag(q), "val_cod": cod(val), "queue_cod": cod(q), "warnings": []}
    if psi >= .25:
        out["warnings"].append("risk scores have moved a lot since validation: retrain on fresh outcomes before trusting "
                               "the thresholds")
    elif psi >= .1:
        out["warnings"].append("risk scores are drifting from validation: watch the next week's outcomes")
    if out["queue_flag"] > 1.5 * out["val_flag"] + .02:
        out["warnings"].append(f"{out['queue_flag']:.0%} of new orders are flagged against {out['val_flag']:.0%} in "
                               "validation: check for a courier outage, a sale, or a new abuse ring before asking more "
                               "customers to prepay")
    days = max(r["day"] for r in q) - res.as_of + 1
    if days > 21:
        out["warnings"].append(f"the model is {days} days old: retrain at least every two weeks as outcomes settle")
    return out
