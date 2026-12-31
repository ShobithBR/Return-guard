"""Shapes a run (and, when there is a key, its held-out score) into the JSON the examiner page draws."""
from __future__ import annotations

from datetime import timedelta

from .pipeline import Result, monitor
from .policy import ACTIONS, MARGIN
from .records import START

LABEL = {
    "cod": "Cash on delivery", "upi": "UPI", "card": "Card", "tier2": "Tier-2 pincode", "tier3": "Tier-3 pincode",
    "apparel": "Apparel", "footwear": "Footwear", "beauty": "Beauty", "electronics": "Electronics",
    "log_value": "Order value", "items3": "3 or more items", "sizes": "Several sizes of one item",
    "discount_high": "Discount of 40% or more", "welcome": "First-order coupon", "late_night": "Placed between midnight and 6 am",
    "social": "Came from social media", "web": "Ordered on the website", "short_address": "Short address",
    "no_landmark": "No landmark", "otp_no": "Phone not verified", "first_order": "First order", "new_account": "New account",
    "age": "Account age", "cust_prev": "Earlier orders", "cust_rate": "Customer's past send-back rate",
    "pin_rate": "Pincode's past send-back rate", "pin_seen": "Pincode history size", "linked": "Linked to 3+ accounts",
    "cluster_rate": "Linked accounts' send-back rate", "device_shared": "Device shared with another account",
    "address_shared": "Address shared in 30 days", "phone_repeat": "Repeat orders from the phone in 24 h",
    "cod_tier3": "COD to tier-3", "cod_first": "COD on a first order", "cod_otp": "COD, phone not verified",
    "apparel_sizes": "Several sizes of one garment",
}
OUTCOME = {"kept": 0, "rto": 1, "return": 2}


def date_of(day: int) -> str:
    return str(START + timedelta(days=day))


def payload(res: Result, s: dict | None = None, source: dict | None = None) -> dict:
    q = res.queue
    truth = s["truth"] if s else {}
    flagged = sorted((r for r in q if r["action"] != "ship"), key=lambda r: -r["p"])
    fit = [r for r in res.rows if r["window"] == "fit"]
    val = [r for r in res.rows if r["window"] == "val"]
    wait = [r for r in res.rows if r["window"] in ("settling", "in_flight")]
    out = {
        "source": source or {},
        "windows": {
            "fit": {"orders": len(fit), "from": date_of(min(r["day"] for r in fit)), "to": date_of(max(r["day"] for r in fit))},
            "val": {"orders": len(val), "from": date_of(min(r["day"] for r in val)), "to": date_of(max(r["day"] for r in val))} if val else None,
            "wait": {"orders": len(wait), "from": date_of(min(r["day"] for r in wait)),
                     "to": date_of(max(r["day"] for r in wait))} if wait else None,
            "queue": {"orders": len(q), "from": date_of(min(r["day"] for r in q)), "to": date_of(max(r["day"] for r in q))} if q else None,
        },
        "seconds": round(res.seconds, 2),
        "as_of": date_of(res.as_of), "mature_by": res.mature_by, "monitor": monitor(res),
        "thresholds": {"confirm": min(res.t_confirm, 1.0), "strong": min(res.t_strong, 1.0)},
        "val": res.val,
        "actions": {k: {"label": a.label, "cost": a.cost, "stops_rto": a.stops_rto, "stops_return": a.stops_return,
                        "drop": a.drop} for k, a in ACTIONS.items()},
        "margin": MARGIN,
        "weights": [{"feature": n, "label": LABEL.get(n, n), "weight": round(w, 3)} for n, w in res.model.weights()[:16]],
        "blind": res.model.blind,
        "queue_size": len(q),
        "flagged": [{
            "id": r["id"], "date": date_of(r["day"]), "p": round(r["p"], 4), "action": r["action"], "ring": r["ring"],
            "value": r["value"], "payment": r["payment"], "category": r["category"], "tier": r["tier"],
            "pincode": r["pincode"], "customer": r["customer"], "reasons": r["reasons"],
            "hour": r["order"].hour, "channel": r["order"].channel, "items": r["order"].items, "sizes": r["order"].sizes,
            "discount": r["order"].discount, "otp": r["order"].otp, "address_len": r["order"].address_len,
            "landmark": r["order"].landmark, "truth": truth.get(r["id"]),
        } for r in flagged[:900]],
        "counts": {a: sum(r["action"] == a for r in q) for a in ACTIONS},
        "rings": [{k: g[k] for k in ("id", "size", "devices", "addresses", "top_device", "created_span", "known", "lost",
                                     "rate", "value", "flagged", "why")}
                  | {"orders": len(g["orders"]), "first": date_of(g["first_day"]),
                     "true": (s["rings"]["is_ring"].get(g["id"]) if s else None)} for g in res.rings[:60]],
        "rings_total": {"groups": len(res.rings), "flagged": sum(g["flagged"] for g in res.rings)},
    }
    if s:
        out["test"] = {k: s[k] for k in ("orders", "lost", "loss_total", "auc", "ap", "base_rate", "brier", "policy", "ci",
                                         "strong", "curve", "by_kind", "calibration", "groups", "rules", "rings", "ring_orders")}
        out["test"]["rings"] = {k: v for k, v in s["rings"].items() if k != "is_ring"}
        # every test order, compact, so the page can replay any threshold live: [p, cod, outcome, loss, value, ring]
        out["replay"] = [[r["p"], int(r["payment"] == "cod"), OUTCOME[truth[r["id"]]], s_loss(s, r), r["value"],
                          int(r["ring"])] for r in q if r["id"] in truth]
    return out


def s_loss(s: dict, r: dict) -> int:
    return s["losses"].get(r["id"], 0)
