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


class History:
    """Everything the merchant knows at one moment: customer, pincode and linked-account history.

    `add(outcome)` applies an outcome the day the merchant learns it. `score(order)` turns an order into its
    features using only that history. With `commit=True` the order then joins the history (that is how orders
    are replayed); with `commit=False` nothing changes, which is how a live checkout is scored in constant time.
    """

    def __init__(self):
        self.cust = defaultdict(lambda: {"orders": 0, "known": 0, "lost": 0})
        self.pin = defaultdict(lambda: [0, 0])
        self.seen_known = self.seen_lost = 0
        self.dev_acc, self.addr_last, self.phone_days = defaultdict(set), defaultdict(dict), defaultdict(deque)
        self.owner_dev, self.owner_addr = {}, {}
        self.links = Links()
        self.by_id: dict[str, Order] = {}

    def add(self, r: Outcome) -> None:
        src = self.by_id.get(r.order)
        if src is None:
            return
        lost = r.outcome != "kept"
        c = self.cust[src.customer]
        c["known"] += 1
        c["lost"] += lost
        self.pin[src.pincode][0] += 1
        self.pin[src.pincode][1] += lost
        self.seen_known += 1
        self.seen_lost += lost
        root = self.links.find(src.customer)
        self.links.known[root] += 1
        self.links.lost[root] += lost

    def score(self, o: Order, commit: bool = True) -> tuple[dict, dict]:
        L = self.links
        if commit:
            self.by_id[o.id] = o
            L.find(o.customer)
            for owner, key in ((self.owner_dev, o.device), (self.owner_addr, o.address)):
                if key in owner:
                    L.union(o.customer, owner[key])
                else:
                    owner[key] = o.customer
            self.dev_acc[o.device].add(o.customer)
            self.addr_last[o.address][o.customer] = o.day
            pd = self.phone_days[o.phone]
            while pd and o.day - pd[0] > 1:
                pd.popleft()
            pd.append(o.day)
            root = L.find(o.customer)
            size, ck, cl = L.size[root], L.known[root], L.lost[root]
            devices = len(self.dev_acc[o.device])
            last = self.addr_last[o.address]
            phone_n = len(pd)
        else:  # the same numbers, worked out without touching any state
            roots = {L.find(x) for x in (o.customer, self.owner_dev.get(o.device), self.owner_addr.get(o.address))
                     if x is not None and x in L.parent}
            size = sum(L.size[r] for r in roots) + (o.customer not in L.parent)
            ck, cl = sum(L.known[r] for r in roots), sum(L.lost[r] for r in roots)
            devices = len(self.dev_acc.get(o.device, set()) | {o.customer})
            last = dict(self.addr_last.get(o.address, {})) | {o.customer: o.day}
            phone_n = sum(1 for d in self.phone_days.get(o.phone, ()) if o.day - d <= 1) + 1
        on_addr = sum(1 for d in last.values() if o.day - d <= 30)
        prior = (self.seen_lost + 6) / (self.seen_known + 20)
        c = self.cust[o.customer] if commit or o.customer in self.cust else {"orders": 0, "known": 0, "lost": 0}
        pk, pl = self.pin[o.pincode] if o.pincode in self.pin else (0, 0)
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
            "device_shared": devices >= 2, "address_shared": on_addr >= 2,
            "phone_repeat": phone_n >= 2,
            "cod_tier3": cod and o.tier == "tier3", "cod_first": cod and first, "cod_otp": cod and not o.otp,
            "apparel_sizes": o.category == "apparel" and o.sizes > 1,
        }
        x = {"order": o, "first": first, "cust_known": c["known"], "cust_lost": c["lost"], "pin_known": pk,
             "pin_lost": pl, "cluster": size, "cluster_known": ck, "cluster_lost": cl,
             "devices": devices, "on_addr": on_addr, "phone_24h": phone_n, "prior": prior}
        if commit:
            c["orders"] += 1
        return {k: float(v) for k, v in f.items()}, x


def build(orders: list[Order], outcomes: list[Outcome], history: History | None = None) -> tuple[list[dict], list[dict]]:
    """Returns, for every order in time order: its feature values and the facts behind them (for reasons).

    Pass a History to keep it afterwards: it then holds everything known, ready to score the next order.
    """
    orders = sorted(orders, key=lambda o: (o.day, o.hour, o.id))
    ids = {o.id for o in orders}
    arriving = sorted((r for r in outcomes if r.order in ids), key=lambda r: r.known_day)
    h = history if history is not None else History()
    nxt = 0
    feats, facts = [], []
    for o in orders:
        while nxt < len(arriving) and arriving[nxt].known_day < o.day:
            h.add(arriving[nxt])
            nxt += 1
        f, x = h.score(o)
        feats.append(f)
        facts.append(x)
    for r in arriving[nxt:]:   # outcomes learned after the last order still count for the next one
        h.add(r)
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
