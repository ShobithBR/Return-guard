"""Orders as the merchant sees them when the order is placed, and outcomes as they arrive later.

Money is integer paise everywhere. An order row holds only what is known at checkout; whether it came back
(RTO or return) lives in a separate outcomes file, which is what keeps the test set honest.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, fields
from datetime import date
from pathlib import Path

START = date(2026, 10, 1)
DAYS = 90
TRAIN_DAYS, VAL_DAYS = 50, 25          # Oct 1 - Nov 19 fit, Nov 20 - Dec 14 tune, Dec 15 - Dec 29 sealed test
OUTCOMES = ("kept", "rto", "return")
PAYMENTS = ("cod", "upi", "card", "wallet")
CATEGORIES = ("apparel", "footwear", "beauty", "electronics", "home")
CHANNELS = ("app", "web", "social")
TIERS = ("metro", "tier2", "tier3")


@dataclass
class Order:
    id: str
    day: int                # days since START
    hour: int
    customer: str
    phone: str              # hashed, as a merchant would store it
    device: str
    address: str            # hashed normalised address
    pincode: str
    tier: str
    payment: str
    category: str
    value: int              # paise
    items: int
    sizes: int              # how many sizes of the same item are in the cart
    discount: int           # percent
    coupon: str
    channel: str
    address_len: int
    landmark: int
    otp: int                # phone verified by OTP
    account_day: int        # day the account was created (may be negative: older account)

    @property
    def when(self) -> date:
        from datetime import timedelta
        return START + timedelta(days=self.day)


@dataclass
class Outcome:
    order: str
    outcome: str            # kept, rto or return
    known_day: int          # day the merchant learns it
    loss: int               # paise lost if it came back, 0 if kept


def window(day: int) -> str:
    return "train" if day < TRAIN_DAYS else "val" if day < TRAIN_DAYS + VAL_DAYS else "test"


INT = {f.name for f in fields(Order) if f.type in ("int", int)}


def save(orders: list[Order], outcomes: list[Outcome], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "orders.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        cols = [x.name for x in fields(Order)]
        w.writerow(cols)
        for o in orders:
            w.writerow([plain(getattr(o, c)) if c == "value" else getattr(o, c) for c in cols])
    with open(folder / "outcomes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["order", "outcome", "known_day", "loss"])
        for r in outcomes:
            w.writerow([r.order, r.outcome, r.known_day, plain(r.loss)])


def load(folder: Path) -> tuple[list[Order], list[Outcome]]:
    return read_orders((folder / "orders.csv").read_text(encoding="utf-8-sig")), \
        read_outcomes((folder / "outcomes.csv").read_text(encoding="utf-8-sig"))


def read_orders(text: str) -> list[Order]:
    rows = list(csv.DictReader(text.splitlines()))
    out = []
    for r in rows:
        kw = {}
        for f in fields(Order):
            v = r[f.name].strip()
            kw[f.name] = paise(v) if f.name == "value" else int(v) if f.name in INT else v
        out.append(Order(**kw))
    for o in out:
        if o.payment not in PAYMENTS or o.category not in CATEGORIES or o.tier not in TIERS or o.channel not in CHANNELS:
            raise ValueError(f"order {o.id}: unknown payment, category, tier or channel")
    return out


def read_outcomes(text: str) -> list[Outcome]:
    out = []
    for r in csv.DictReader(text.splitlines()):
        if r["outcome"] not in OUTCOMES:
            raise ValueError(f"order {r['order']}: outcome must be one of {', '.join(OUTCOMES)}")
        out.append(Outcome(r["order"], r["outcome"], int(r["known_day"]), paise(r["loss"])))
    return out


def paise(s: str) -> int:
    neg = s.startswith("-")
    whole, _, frac = s.lstrip("-").partition(".")
    p = int(whole or 0) * 100 + int((frac + "00")[:2])
    return -p if neg else p


def plain(p: int) -> str:
    return f"{'-' if p < 0 else ''}{abs(p) // 100}.{abs(p) % 100:02d}"


def money(p: int, decimals: bool = True) -> str:
    """Indian grouping: ₹12,34,567.89"""
    neg, p = p < 0, abs(int(p))
    r, ps = divmod(p, 100)
    s = str(r)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + groups) + "," + tail
    return ("-" if neg else "") + "₹" + s + (f".{ps:02d}" if decimals else "")
