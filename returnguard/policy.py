"""Turns a risk score into an action, priced in rupees, including what a false alarm costs.

Nothing is ever cancelled outright. The strongest step for a COD order is asking for prepayment (a UPI link or a
small token advance); for a prepaid order it is a manual check before dispatch. A lighter step is a WhatsApp or
IVR confirmation. Each step costs money and loses some genuine customers, and those costs are charged against
every false positive.

The two thresholds are chosen on the validation window only. The test window never influences them.
"""
from __future__ import annotations

from dataclasses import dataclass

MARGIN = 0.35   # contribution margin lost when a genuine customer walks away


@dataclass(frozen=True)
class Action:
    name: str
    label: str
    cost: int            # paise per order the step is applied to
    stops_rto: float     # share of RTO losses it prevents
    stops_return: float  # share of return losses it prevents
    drop: float          # share of genuine customers who abandon the order because of it


SHIP = Action("ship", "Ship as usual", 0, 0, 0, 0)
CONFIRM = Action("confirm", "WhatsApp or IVR confirmation", 600, .30, .05, .03)
PREPAY = Action("prepay", "Ask for UPI prepayment or a token advance", 300, .80, .10, .15)
REVIEW = Action("review", "Manual check before dispatch", 4000, .30, .35, .03)
ACTIONS = {a.name: a for a in (SHIP, CONFIRM, PREPAY, REVIEW)}


def strong(payment: str) -> Action:
    return PREPAY if payment == "cod" else REVIEW


def decide(p: float, payment: str, t_confirm: float, t_strong: float) -> Action:
    if p >= t_strong:
        return strong(payment)
    if p >= t_confirm:
        return CONFIRM
    return SHIP


def gain(a: Action, outcome: str, loss: int, value: int) -> int:
    """Net rupees (paise) the action earns on this order, against shipping it as usual."""
    if a is SHIP:
        return 0
    if outcome == "kept":
        return -a.cost - int(a.drop * MARGIN * value)
    stop = a.stops_rto if outcome == "rto" else a.stops_return
    return int(stop * loss) - a.cost


def tune(rows: list[dict]) -> tuple[float, float, int]:
    """Best (t_confirm, t_strong) on labelled validation rows {p, payment, outcome, loss, value}, by net savings.

    Candidate thresholds are score percentiles; prefix sums make the full two-threshold search cheap.
    """
    rows = sorted(rows, key=lambda r: -r["p"])
    n = len(rows)
    gs = [0]
    gc = [0]
    for r in rows:
        gs.append(gs[-1] + gain(strong(r["payment"]), r["outcome"], r["loss"], r["value"]))
        gc.append(gc[-1] + gain(CONFIRM, r["outcome"], r["loss"], r["value"]))
    cuts = sorted({round(n * q / 200) for q in range(0, 201)})
    best = (0, 0, 0)          # net, i (strong count), j (flag count)
    for i in cuts:
        for j in cuts:
            if j < i:
                continue
            net = gs[i] + gc[j] - gc[i]
            if net > best[0]:
                best = (net, i, j)
    net, i, j = best
    th = lambda k: 1.01 if k == 0 else rows[k - 1]["p"]
    t_strong, t_confirm = th(i), th(j)
    return t_confirm, max(t_strong, t_confirm), net
