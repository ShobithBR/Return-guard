"""Grades the held-out test fortnight against the sealed key. Only this module (and the CLI) reads the key.

Everything a reviewer needs to distrust the headline: precision and recall with bootstrap intervals, the whole
precision-recall curve, the rupee cost of false positives, calibration, results by region and payment method,
the same orders judged by simple rules, and the abuse rings found against the rings that were planted.
"""
from __future__ import annotations

import random
from collections import defaultdict

from .pipeline import RULES, Result
from .policy import ACTIONS, MARGIN, SHIP, gain, strong


def auc(ps: list[float], ys: list[int]) -> float:
    pairs = sorted(zip(ps, ys))
    pos = sum(ys)
    neg = len(ys) - pos
    if not pos or not neg:
        return 0.5
    rank_sum, i = 0.0, 0
    while i < len(pairs):           # average ranks over ties
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        r = (i + 1 + j) / 2
        rank_sum += r * sum(y for _, y in pairs[i:j])
        i = j
    return (rank_sum - pos * (pos + 1) / 2) / (pos * neg)


def average_precision(ps: list[float], ys: list[int]) -> float:
    pairs = sorted(zip(ps, ys), key=lambda t: -t[0])
    pos, tp, ap = sum(ys), 0, 0.0
    for k, (_, y) in enumerate(pairs, 1):
        if y:
            tp += 1
            ap += tp / k
    return ap / pos if pos else 0.0


def money_of(rows: list[dict], act) -> dict:
    """Confusion counts and rupees for any rule that maps a row to an action."""
    n = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "prevented": 0, "tp_cost": 0, "fp_action": 0, "fp_margin": 0, "missed": 0}
    for r in rows:
        a = act(r)
        lost = r["outcome"] != "kept"
        if a is SHIP:
            n["fn" if lost else "tn"] += 1
            if lost:
                n["missed"] += r["loss"]
            continue
        if lost:
            n["tp"] += 1
            stop = a.stops_rto if r["outcome"] == "rto" else a.stops_return
            n["prevented"] += int(stop * r["loss"])
            n["missed"] += r["loss"] - int(stop * r["loss"])
            n["tp_cost"] += a.cost
        else:
            n["fp"] += 1
            n["fp_action"] += a.cost
            n["fp_margin"] += int(a.drop * MARGIN * r["value"])
    n["fp_cost"] = n["fp_action"] + n["fp_margin"]
    n["net"] = n["prevented"] - n["tp_cost"] - n["fp_cost"]
    flagged = n["tp"] + n["fp"]
    n["precision"] = n["tp"] / flagged if flagged else 0.0
    n["recall"] = n["tp"] / (n["tp"] + n["fn"]) if n["tp"] + n["fn"] else 0.0
    n["flag_rate"] = flagged / len(rows) if rows else 0.0
    n["fpr"] = n["fp"] / (n["fp"] + n["tn"]) if n["fp"] + n["tn"] else 0.0
    n["orders"] = len(rows)
    return n


def bootstrap(rows: list[dict], act, reps: int = 300, seed: int = 1) -> dict:
    rng = random.Random(seed)
    flags = [(act(r) is not SHIP, r["outcome"] != "kept") for r in rows]
    ps, rs = [], []
    for _ in range(reps):
        tp = fp = fn = 0
        for _ in range(len(flags)):
            f, l = flags[rng.randrange(len(flags))]
            tp += f and l
            fp += f and not l
            fn += l and not f
        ps.append(tp / (tp + fp) if tp + fp else 0)
        rs.append(tp / (tp + fn) if tp + fn else 0)
    ps.sort()
    rs.sort()
    lo, hi = int(reps * .025), int(reps * .975) - 1
    return {"precision": [ps[lo], ps[hi]], "recall": [rs[lo], rs[hi]]}


def evaluate(res: Result, key: dict, curve_points: int = 120) -> dict:
    test = key["test"]
    rows = []
    for r in res.queue:
        if r["id"] in test:
            rows.append({**r, "outcome": test[r["id"]]["outcome"], "loss": test[r["id"]]["loss"]})
    if not rows:
        raise ValueError("the answer key has none of these orders")
    ps, ys = [r["p"] for r in rows], [int(r["outcome"] != "kept") for r in rows]
    policy = lambda r: ACTIONS[r["action"]]
    out = {"orders": len(rows), "lost": sum(ys), "loss_total": sum(r["loss"] for r in rows),
           "auc": auc(ps, ys), "ap": average_precision(ps, ys), "base_rate": sum(ys) / len(ys),
           "brier": sum((p - y) ** 2 for p, y in zip(ps, ys)) / len(ys)}
    out["policy"] = money_of(rows, policy)
    out["ci"] = bootstrap(rows, policy)
    out["strong"] = money_of(rows, lambda r: policy(r) if ACTIONS[r["action"]].name in ("prepay", "review") else SHIP)

    # the precision-recall curve, sampled at evenly spaced flag counts
    srt = sorted(zip(ps, ys), key=lambda t: -t[0])
    curve, tp = [], 0
    step = max(1, len(srt) // curve_points)
    for k, (p, y) in enumerate(srt, 1):
        tp += y
        if k % step == 0 or k == len(srt):
            curve.append({"t": p, "precision": tp / k, "recall": tp / max(1, sum(ys)), "flag_rate": k / len(srt)})
    out["curve"] = curve

    by_kind = {}
    for kind in ("rto", "return"):
        sub = [r for r in rows if r["outcome"] == kind]
        kept = [r for r in rows if r["outcome"] == "kept"]
        by_kind[kind] = {"n": len(sub), "caught": sum(r["action"] != "ship" for r in sub),
                         "auc": auc([r["p"] for r in sub + kept], [1] * len(sub) + [0] * len(kept))}
    ring_rows = [r for r in rows if r["ring"]]
    out["ring_orders"] = {"flagged": len(ring_rows), "lost": sum(r["outcome"] != "kept" for r in ring_rows)}
    out["by_kind"] = by_kind

    bins = [[0, 0.0, 0] for _ in range(10)]
    for p, y in zip(ps, ys):
        b = bins[min(9, int(p * 10))]
        b[0] += 1
        b[1] += p
        b[2] += y
    out["calibration"] = [{"bin": i, "n": n, "predicted": s / n if n else None, "actual": k / n if n else None}
                          for i, (n, s, k) in enumerate(bins)]

    groups = {}
    for name, keyf in (("tier", lambda r: r["tier"]), ("payment", lambda r: r["payment"])):
        g = defaultdict(list)
        for r in rows:
            g[keyf(r)].append(r)
        groups[name] = {k: {**pick(money_of(v, policy)), "loss_rate": sum(x["outcome"] != "kept" for x in v) / len(v)}
                        for k, v in sorted(g.items())}
    out["groups"] = groups

    rules = {}
    for k, ids in res.rules.items():
        rules[k] = {"label": RULES[k], **pick(money_of(rows, lambda r, ids=ids: strong(r["payment"]) if r["id"] in ids else SHIP))}
    rules["model"] = {"label": "returnguard", **pick(out["policy"])}
    out["rules"] = rules

    ring_members = {c: rg["id"] for rg in key["rings"] for c in rg["members"]}
    flagged = [g for g in res.rings if g["flagged"]]
    in_flag = {c for g in flagged for c in g["members"]}
    caught = []
    for rg in key["rings"]:
        hit = sum(c in in_flag for c in rg["members"])
        caught.append({"id": rg["id"], "size": len(rg["members"]), "found": hit, "caught": hit * 2 >= len(rg["members"]),
                       "test_only": rg["test_only"]})
    true_groups = [g for g in flagged if sum(c in ring_members for c in g["members"]) * 2 >= g["size"]]
    out["rings"] = {"planted": len(key["rings"]), "caught": sum(c["caught"] for c in caught),
                    "test_only": sum(c["test_only"] for c in caught),
                    "test_only_caught": sum(c["caught"] and c["test_only"] for c in caught),
                    "flagged_groups": len(flagged), "true_groups": len(true_groups),
                    "precision": len(true_groups) / len(flagged) if flagged else 0.0,
                    "recall": sum(c["caught"] for c in caught) / len(caught) if caught else 0.0,
                    "detail": caught, "is_ring": {g["id"]: g in true_groups for g in res.rings}}
    out["truth"] = {r["id"]: r["outcome"] for r in rows}
    out["losses"] = {r["id"]: r["loss"] for r in rows}
    return out


def pick(n: dict) -> dict:
    return {k: n[k] for k in ("tp", "fp", "fn", "tn", "precision", "recall", "flag_rate", "fpr", "net", "fp_cost",
                              "prevented", "orders")}
