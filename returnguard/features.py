"""Point-in-time features: each order sees only what the merchant knew at the moment it was placed.

Orders are replayed in time order. An outcome updates the customer, pincode and linked-account history only
from the day the merchant learns it (an RTO arrives back about a week later, a return later still). So no
feature can look into the future, and the sealed test outcomes never reach this module at all.
"""
from __future__ import annotations

import math
from collections import defaultdict, deque

from .records import Order, Outcome, money

BLIND = {"tier2", "tier3", "pin_rate", "pin_seen", "cod_tier3"}   # dropped in the region-blind variant

NUMERIC = ("log_value", "pin_rate", "pin_seen", "cust_rate", "cust_prev", "age", "cluster_rate")


class Links:
    """Union-find over customers linked by a shared device or address, with the history of each group."""

    def __init__(self):
        self.parent, self.size, self.known, self.lost = {}, {}, defaultdict(int), defaultdict(int)

    def find(self, x):
        self.parent.setdefault(x, x)
        self.size.setdefault(x, 1)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a == b:
            return
        if self.size[a] < self.size[b]:
            a, b = b, a
        self.parent[b] = a
        self.size[a] += self.size[b]
        self.known[a] += self.known.pop(b, 0)
        self.lost[a] += self.lost.pop(b, 0)


def build(orders: list[Order], outcomes: list[Outcome]) -> tuple[list[dict], list[dict]]:
    """Returns, for every order in time order: its feature values and the facts behind them (for reasons)."""
    orders = sorted(orders, key=lambda o: (o.day, o.hour, o.id))
    by_id = {o.id: o for o in orders}
    arriving = sorted((r for r in outcomes if r.order in by_id), key=lambda r: r.known_day)
    nxt = 0
    cust = defaultdict(lambda: {"orders": 0, "known": 0, "lost": 0})
    pin = defaultdict(lambda: [0, 0])
    seen_known, seen_lost = 0, 0
    dev_acc, addr_last, phone_days = defaultdict(set), defaultdict(dict), defaultdict(deque)
    owner_dev, owner_addr = {}, {}
    links = Links()
    feats, facts = [], []
    for o in orders:
        while nxt < len(arriving) and arriving[nxt].known_day < o.day:
            r = arriving[nxt]
            nxt += 1
            src = by_id[r.order]
            lost = r.outcome != "kept"
            c = cust[src.customer]
            c["known"] += 1
            c["lost"] += lost
            pin[src.pincode][0] += 1
            pin[src.pincode][1] += lost
            seen_known += 1
            seen_lost += lost
            root = links.find(src.customer)
            links.known[root] += 1
            links.lost[root] += lost

        # link this customer to anyone who used the same device or address before
        links.find(o.customer)
        if o.device in owner_dev:
            links.union(o.customer, owner_dev[o.device])
        else:
            owner_dev[o.device] = o.customer
        if o.address in owner_addr:
            links.union(o.customer, owner_addr[o.address])
        else:
            owner_addr[o.address] = o.customer
        dev_acc[o.device].add(o.customer)
        last = addr_last[o.address]
        last[o.customer] = o.day
        on_addr = sum(1 for d in last.values() if o.day - d <= 30)
        pd = phone_days[o.phone]
        while pd and o.day - pd[0] > 1:
            pd.popleft()
        pd.append(o.day)

        prior = (seen_lost + 6) / (seen_known + 20)
        c = cust[o.customer]
        pk, pl = pin[o.pincode]
        root = links.find(o.customer)
        size, ck, cl = links.size[root], links.known[root], links.lost[root]
        first = c["orders"] == 0
        cod = o.payment == "cod"
        f = {
            "cod": cod, "upi": o.payment == "upi", "card": o.payment == "card",
            "tier2": o.tier == "tier2", "tier3": o.tier == "tier3",
            "apparel": o.category == "apparel", "footwear": o.category == "footwear", "beauty": o.category == "beauty",
            "electronics": o.category == "electronics",
            "log_value": math.log(max(o.value, 100) / 100),
            "items3": o.items >= 3, "sizes": o.sizes > 1,
            "discount_high": o.discount >= 40, "welcome": o.coupon == "WELCOME",
            "late_night": o.hour < 6, "social": o.channel == "social", "web": o.channel == "web",
            "short_address": o.address_len < 35, "no_landmark": not o.landmark, "otp_no": not o.otp,
            "first_order": first, "new_account": o.account_day >= o.day - 1,
            "age": math.log1p(max(0, o.day - o.account_day)),
            "cust_prev": math.log1p(c["orders"]),
            "cust_rate": (c["lost"] + 2 * prior) / (c["known"] + 2),
            "pin_rate": (pl + 20 * prior) / (pk + 20), "pin_seen": math.log1p(pk),
            "linked": size >= 4, "cluster_rate": (cl + 3 * prior) / (ck + 3) if size > 1 else prior,
            "device_shared": len(dev_acc[o.device]) >= 2, "address_shared": on_addr >= 2,
            "phone_repeat": len(pd) >= 2,
            "cod_tier3": cod and o.tier == "tier3", "cod_first": cod and first, "cod_otp": cod and not o.otp,
            "apparel_sizes": o.category == "apparel" and o.sizes > 1,
        }
        feats.append({k: float(v) for k, v in f.items()})
        facts.append({"order": o, "first": first, "cust_known": c["known"], "cust_lost": c["lost"], "pin_known": pk,
                      "pin_lost": pl, "cluster": size, "cluster_known": ck, "cluster_lost": cl,
                      "devices": len(dev_acc[o.device]), "on_addr": on_addr, "phone_24h": len(pd), "prior": prior})
        c["orders"] += 1
    return feats, facts


def reason(name: str, x: dict) -> str:
    o: Order = x["order"]
    pct = lambda a, b: f"{a} of {b}"
    return {
        "cod": "Cash on delivery",
        "upi": "Paid by UPI", "card": "Paid by card",
        "tier2": "Tier-2 pincode", "tier3": "Tier-3 pincode",
        "apparel": "Apparel, the most returned category", "footwear": "Footwear, often returned for size",
        "beauty": "Beauty, rarely returned", "electronics": "Electronics accessory",
        "log_value": f"Order value {money(o.value, False)}",
        "items3": f"{o.items} items in one order",
        "sizes": f"{o.sizes} sizes of the same item in the cart",
        "discount_high": f"{o.discount}% discount",
        "welcome": "First-order coupon",
        "late_night": f"Placed at {o.hour:02d}:00",
        "social": "Came from a social media link", "web": "Ordered on the website",
        "short_address": f"Short address ({o.address_len} characters)",
        "no_landmark": "No landmark in the address",
        "otp_no": "Phone number not verified by OTP",
        "first_order": "First order from this customer",
        "new_account": "Account created today",
        "age": "New account" if o.day - o.account_day < 7 else f"Account {o.day - o.account_day} days old",
        "cust_prev": "No earlier orders" if not x["cust_known"] else f"{x['cust_known']} earlier orders with known outcome",
        "cust_rate": f"Customer sent back {pct(x['cust_lost'], x['cust_known'])} earlier orders" if x["cust_known"]
        else "No order history yet",
        "pin_rate": f"Pincode {o.pincode} sent back {pct(x['pin_lost'], x['pin_known'])} known orders" if x["pin_known"]
        else f"Pincode {o.pincode} has no history",
        "pin_seen": f"Pincode {o.pincode}: {x['pin_known']} orders of history",
        "linked": f"Linked to {x['cluster'] - 1} other accounts by a shared device or address",
        "cluster_rate": f"Linked accounts sent back {pct(x['cluster_lost'], x['cluster_known'])} orders",
        "device_shared": f"Device used by {x['devices']} accounts",
        "address_shared": f"Address used by {x['on_addr']} accounts in 30 days",
        "phone_repeat": f"{x['phone_24h']} orders from this phone in 24 hours",
        "cod_tier3": "COD to a tier-3 pincode", "cod_first": "COD on a first order",
        "cod_otp": "COD with an unverified phone", "apparel_sizes": "Several sizes of the same garment",
    }.get(name, name)
