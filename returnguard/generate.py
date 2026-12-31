"""A synthetic Indian D2C merchant: 90 days of orders, the outcomes the merchant learns later, and a sealed key.

Each customer has a hidden type (honest, bracketer, serial returner, COD refuser, or a member of an abuse ring).
Outcomes come from a noisy hidden process, so no feature set can be perfect. The model never sees the type,
the ring membership or the probabilities: only order rows and the outcomes that would really have arrived.

Test-window outcomes go only into the answer key, which only score.py reads.
"""
from __future__ import annotations

import bisect
import hashlib
import math
import random

from .records import DAYS, Order, Outcome, START, TRAIN_DAYS, VAL_DAYS, window

TYPES = {"honest": .79, "bracketer": .07, "serial": .05, "refuser": .09}
CAT_VALUE = {"apparel": 1250, "footwear": 1900, "beauty": 650, "electronics": 1600, "home": 1150}  # rupees, median
CAT_MIX = {
    "honest": {"apparel": .36, "footwear": .14, "beauty": .2, "electronics": .14, "home": .16},
    "bracketer": {"apparel": .7, "footwear": .25, "beauty": .02, "electronics": .01, "home": .02},
    "serial": {"apparel": .45, "footwear": .2, "beauty": .05, "electronics": .2, "home": .1},
    "refuser": {"apparel": .35, "footwear": .15, "beauty": .2, "electronics": .15, "home": .15},
    "ring": {"apparel": .45, "footwear": .1, "beauty": 0, "electronics": .45, "home": 0},
}
FWD = {"metro": 5500, "tier2": 7000, "tier3": 8500}    # forward shipping, paise
DIWALI = range(36, 41)                                   # Nov 6 - Nov 10 2026


def h(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:10]


def pick(rng: random.Random, weights: dict) -> str:
    return rng.choices(list(weights), list(weights.values()))[0]


def sig(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def generate(seed: int, per_day: int = 160, drift: bool = False) -> tuple[list[Order], list[Outcome], dict]:
    rng = random.Random(seed)
    pins = []
    for i in range(420):
        tier = rng.choices(("metro", "tier2", "tier3"), (.34, .36, .30))[0]
        pins.append((f"{rng.randint(11, 85)}{rng.randint(0, 9999):04d}", tier, rng.gauss(0, .55)))
    # a courier outage hurts some tier-3 pincodes during the test fortnight in drift mode
    outage = {p for p, t, _ in pins if t == "tier3" and rng.random() < .35} if drift else set()

    customers, rings, ring_of = [], [], {}
    n_rings = 14 if drift else 9
    for r in range(n_rings):
        start = rng.randint(5, DAYS - 20)
        if r >= n_rings - (4 if drift else 2):  # rings that only appear in the sealed test window
            start = rng.randint(TRAIN_DAYS + VAL_DAYS, DAYS - 6)
        devices = [h(seed, "rdev", r, k) for k in range(rng.randint(1, 2))]
        addrs = [h(seed, "raddr", r, k) for k in range(rng.randint(1, 3))]
        pin = rng.choice(pins)
        members = []
        for k in range(rng.randint(4, 9)):
            cid = f"C{len(customers) + 1:05d}"
            customers.append({"id": cid, "type": "ring", "pin": pin, "phone": h(seed, "ph", cid),
                              "device": rng.choice(devices), "address": rng.choice(addrs), "since": start - rng.randint(0, 3),
                              "otp": .95, "rate": 1.4, "start": start + rng.randint(0, 6)})
            ring_of[cid] = r
            members.append(cid)
        rings.append({"id": f"R{r + 1}", "members": members, "start": start, "test_only": start >= TRAIN_DAYS + VAL_DAYS})

    orders, outcomes, key = [], [], {"test": {}, "rings": rings, "type": {}}
    pool, cum = [], []
    ring_customers = [c for c in customers if c["type"] == "ring"]
    oid = 100000
    for day in range(DAYS):
        n = int(per_day * (1.9 if day in DIWALI else 1) * rng.uniform(.85, 1.15) * (1 + day / 300))
        if drift and window(day) == "test":
            n = int(n * 1.25)
        todays = []
        for c in ring_customers:
            if c["start"] <= day and rng.random() < .16:
                todays.append(c)
        for _ in range(n):
            new = rng.random() < (.62 if day in DIWALI else .5) or not pool
            if new:
                t = pick(rng, TYPES)
                cid = f"C{len(customers) + 1:05d}"
                pin = rng.choice(pins)
                c = {"id": cid, "type": t, "pin": pin, "phone": h(seed, "ph", cid), "device": h(seed, "dev", cid),
                     "address": h(seed, "addr", cid), "since": day - (0 if rng.random() < .6 else rng.randint(1, 900)),
                     "otp": {"honest": .88, "bracketer": .9, "serial": .85, "refuser": .5}[t]}
                if rng.random() < .03:  # families and offices share a device or an address honestly
                    other = rng.choice(pool) if pool else c
                    c["device" if rng.random() < .5 else "address"] = other["device" if rng.random() < .5 else "address"]
                customers.append(c)
                pool.append(c)
                cum.append((cum[-1] if cum else 0) + {"honest": 1, "bracketer": 1.6, "serial": 1.8, "refuser": .7}[t])
            else:
                c = pool[bisect.bisect(cum, rng.random() * cum[-1])]
            todays.append(c)

        for c in todays:
            oid += 1
            t, (pin, tier, pin_eff) = c["type"], c["pin"]
            cod_p = {"honest": .48, "bracketer": .42, "serial": .4, "refuser": .93, "ring": .15}[t] + (.14 if tier == "tier3" else 0)
            payment = "cod" if rng.random() < cod_p else rng.choices(("upi", "card", "wallet"), (.66, .25, .09))[0]
            cat = pick(rng, CAT_MIX[t])
            value = int(CAT_VALUE[cat] * math.exp(rng.gauss(0, .55)) * (1.7 if t == "ring" else 1)) * 100
            sizes = rng.choice((2, 2, 3)) if (t == "bracketer" and rng.random() < .6) or (t != "bracketer" and rng.random() < .03) else 1
            items = max(sizes, rng.choices((1, 2, 3, 4), (.62, .24, .1, .04))[0])
            disc = rng.choice((0, 0, 10, 15, 20, 30, 40, 50, 60)) if rng.random() < .7 else 0
            if day in DIWALI:
                disc = max(disc, rng.choice((30, 40, 50)))
            hour = rng.choice(range(0, 6)) if rng.random() < {"honest": .07, "bracketer": .1, "serial": .12, "refuser": .26, "ring": .22}[t] \
                else rng.choice(range(7, 24))
            channel = rng.choices(("app", "web", "social"),
                                  {"refuser": (.2, .3, .5), "ring": (.6, .3, .1)}.get(t, (.46, .36, .18)))[0]
            short = {"refuser": .45, "ring": .3}.get(t, .1)
            alen = max(12, int(rng.gauss(26 if rng.random() < short else 62, 9)))
            landmark = int(rng.random() < {"refuser": .3, "ring": .55}.get(t, .62))
            otp = int(rng.random() < c["otp"])
            o = Order(f"OD{oid}", day, hour, c["id"], c["phone"], c["device"], c["address"], pin, tier, payment, cat, value,
                      items, sizes, disc, "WELCOME" if (c["since"] >= day - 1 and rng.random() < .55) else ("FEST" if disc >= 30 else ""),
                      channel, alen, landmark, otp, c["since"])
            first = c.setdefault("orders", 0) == 0
            c["orders"] += 1

            # ---- the hidden outcome process (never visible to the model)
            if payment == "cod":
                x = (-3.25 + {"metro": 0, "tier2": .45, "tier3": .95}[tier] + pin_eff + .85 * first + .75 * (hour < 6)
                     + .55 * (channel == "social") + .7 * (1 - otp) + .5 * (alen < 35) + .35 * (1 - landmark)
                     + .4 * math.log(value / 100000) + .45 * (disc >= 40) + {"refuser": 2.3, "ring": .6}.get(t, 0)
                     + rng.gauss(0, .65))
                if pin in outage and window(day) == "test":
                    x += 1.1
                p_rto = sig(x)
            else:
                p_rto = .015 + .02 * (tier == "tier3")
            if t == "ring":
                p_ret = .8
            else:
                p_ret = sig(-3.15 + {"apparel": 1.1, "footwear": .65, "beauty": -1.1, "electronics": .15, "home": -.2}[cat]
                            + 1.7 * (sizes > 1) + .4 * (disc >= 40) + {"serial": 2.3, "bracketer": 1.1}.get(t, 0)
                            + .3 * (items >= 3) + .25 * (payment == "cod") + rng.gauss(0, .65))
            u = rng.random()
            fwd = FWD[tier]
            if u < p_rto:
                outcome, known = "rto", day + rng.randint(5, 11)
                loss = fwd + int(fwd * 1.25) + 1500 + (2500 if payment == "cod" else 0)
            elif rng.random() < p_ret:
                outcome, known = "return", day + rng.randint(7, 18)
                loss = fwd + int(fwd * 1.3) + 1500 + 4000 + (int(value * .3) if rng.random() < (.55 if t == "ring" else .15) else 0)
            else:
                outcome, known, loss = "kept", day + rng.randint(9, 16), 0
            orders.append(o)
            key["type"][c["id"]] = t
            r = Outcome(o.id, outcome, known, loss)
            if window(day) == "test":
                key["test"][o.id] = {"outcome": outcome, "loss": loss, "known_day": known}
            else:
                outcomes.append(r)
    key["meta"] = {"seed": seed, "per_day": per_day, "drift": drift, "start": str(START), "orders": len(orders),
                   "train_days": TRAIN_DAYS, "val_days": VAL_DAYS}
    return orders, outcomes, key
