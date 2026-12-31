"""Orders as the merchant sees them when the order is placed, and outcomes as they arrive later.

Money is integer paise everywhere. An order row holds only what is known at checkout; whether it came back
(RTO or return) lives in a separate outcomes file, which is what keeps the test set honest.
"""
from __future__ import annotations

import csv
import hashlib
import os
import re
from dataclasses import dataclass, fields
from datetime import date, datetime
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
    orders = read_orders((folder / "orders.csv").read_text(encoding="utf-8-sig"))
    return orders, read_outcomes((folder / "outcomes.csv").read_text(encoding="utf-8-sig"), orders)


# ---- reading a real merchant's export
#
# The synthetic files use day numbers and hashed ids. A real export has dates, raw phone numbers and addresses,
# shop-specific spellings ("COD", "Tier 3", "Delivered") and often no loss per order. The readers accept both.

ALIASES = {
    "id": ("id", "order_id", "order", "order_no", "order_number"),
    "date": ("date", "order_date", "created_at", "placed_at", "datetime"),
    "customer": ("customer", "customer_id", "user_id", "buyer_id"),
    "phone": ("phone", "mobile", "phone_number", "contact"),
    "device": ("device", "device_id", "fingerprint"),
    "address": ("address", "shipping_address", "address_line"),
    "pincode": ("pincode", "pin", "pin_code", "zip", "postal_code"),
    "payment": ("payment", "payment_method", "payment_mode", "mode"),
    "category": ("category", "product_category"),
    "value": ("value", "amount", "order_value", "total", "gmv"),
    "account_created": ("account_created", "signup_date", "customer_since"),
    "known_on": ("known_on", "outcome_date", "updated_at", "resolved_on"),
}
PAYMENT_WORDS = {"cod": "cod", "cash on delivery": "cod", "cash": "cod", "upi": "upi", "card": "card",
                 "credit card": "card", "debit card": "card", "netbanking": "card", "wallet": "wallet", "paytm": "wallet"}
TIER_WORDS = {"metro": "metro", "tier1": "metro", "tier 1": "metro", "t1": "metro", "tier2": "tier2", "tier 2": "tier2",
              "t2": "tier2", "tier3": "tier3", "tier 3": "tier3", "t3": "tier3"}
OUTCOME_WORDS = {"kept": "kept", "delivered": "kept", "rto": "rto", "returned to origin": "rto", "undelivered": "rto",
                 "refused": "rto", "return": "return", "returned": "return", "customer return": "return"}
LANDMARK = ("near", "opp", "opposite", "behind", "beside", "next to", "landmark", "above", "below")
SALT = os.environ.get("RETURNGUARD_SALT", "returnguard")


def pseudonym(value: str, kind: str) -> str:
    """A raw phone number or address becomes an opaque id, so no personal data is stored or shown."""
    return hashlib.sha256(f"{SALT}|{kind}|{value}".encode()).hexdigest()[:10]


def _norm_address(a: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", a.lower()).split())


def _looks_raw_phone(v: str) -> bool:
    return bool(re.fullmatch(r"\+?[\d\s-]{10,15}", v)) and sum(ch.isdigit() for ch in v) >= 10


def _day(v: str) -> tuple[int, int | None]:
    """A day number, or a date or date-time, as (day since START, hour or None)."""
    v = v.strip()
    if re.fullmatch(r"-?\d+", v):
        return int(v), None
    try:
        t = datetime.fromisoformat(v.replace("Z", "+00:00").replace("/", "-"))
    except ValueError:
        try:
            t = datetime.strptime(v[:10], "%d-%m-%Y")
        except ValueError:
            raise ValueError(f"'{v}' is not a date (use YYYY-MM-DD, DD-MM-YYYY or a day number)")
    return (t.date() - START).days, t.hour if (" " in v or "T" in v) else None


def _rows(text: str) -> tuple[list[dict], dict]:
    rows = list(csv.DictReader(text.splitlines()))
    if not rows:
        raise ValueError("the file has a header but no rows")
    cols = {c.strip().lower(): c for c in rows[0] if c}
    pick = {}
    for want in {f.name for f in fields(Order)} | set(ALIASES) | {"outcome", "loss", "known_day"}:
        for name in ALIASES.get(want, (want,)):
            if name in cols:
                pick[want] = cols[name]
                break
    return rows, pick


def day_of(v: str) -> int:
    return _day(v)[0]


def read_orders(text: str) -> list[Order]:
    rows, pick = _rows(text)
    get = lambda r, k, d=None: (r.get(pick[k]) or "").strip() if k in pick else d
    missing = [k for k in ("id", "customer", "pincode", "tier", "payment", "category", "value") if k not in pick]
    if "day" not in pick and "date" not in pick:
        missing.append("day or date")
    if missing:
        raise ValueError("orders.csv is missing " + ", ".join(missing))
    out = []
    for i, r in enumerate(rows, 2):
        oid = get(r, "id")
        try:
            day, hour = _day(get(r, "day") or get(r, "date") or "")
            hour = int(get(r, "hour") or (hour if hour is not None else 12))
            cust = get(r, "customer")
            phone = get(r, "phone") or cust
            address = get(r, "address") or cust
            raw_addr = any(ch.isalpha() for ch in address) and " " in address.strip()
            o = Order(
                id=oid, day=day, hour=hour, customer=cust,
                phone=pseudonym(re.sub(r"\D", "", phone)[-10:], "phone") if _looks_raw_phone(phone) else phone,
                device=get(r, "device") or "unknown-" + cust,
                address=pseudonym(_norm_address(address), "address") if raw_addr else address,
                pincode=get(r, "pincode"),
                tier=TIER_WORDS.get(get(r, "tier").lower().replace("-", ""), get(r, "tier").lower()),
                payment=PAYMENT_WORDS.get(get(r, "payment").lower(), get(r, "payment").lower()),
                category=get(r, "category").lower(),
                value=paise(get(r, "value").replace(",", "").replace("₹", "")),
                items=int(get(r, "items") or 1), sizes=int(get(r, "sizes") or 1),
                discount=int(float(get(r, "discount") or 0)), coupon=get(r, "coupon", ""),
                channel=(get(r, "channel") or "web").lower(),
                address_len=int(get(r, "address_len") or (len(address) if raw_addr else 60)),
                landmark=int(get(r, "landmark") or (any(w in address.lower() for w in LANDMARK) if raw_addr else 1)),
                otp=int(get(r, "otp") or 1),
                account_day=_day(get(r, "account_day") or get(r, "account_created") or str(day))[0],
            )
        except (ValueError, TypeError) as e:
            raise ValueError(f"orders.csv line {i} (order {oid or '?'}): {e}")
        for name, ok in (("payment", PAYMENTS), ("category", CATEGORIES), ("tier", TIERS), ("channel", CHANNELS)):
            if getattr(o, name) not in ok:
                raise ValueError(f"orders.csv line {i} (order {oid}): unknown {name} '{getattr(o, name)}'; "
                                 f"use one of {', '.join(ok)}")
        if o.sizes > o.items:
            o.sizes = o.items
        out.append(o)
    return out


def read_outcomes(text: str, orders: list[Order] | None = None) -> list[Outcome]:
    """Outcomes as the merchant learned them. `loss` may be left out: it is then estimated from the order."""
    rows, pick = _rows(text)
    if "id" not in pick and "order" not in pick or "outcome" not in pick:
        raise ValueError("outcomes.csv needs columns order and outcome, plus known_day or known_on")
    by_id = {o.id: o for o in orders or []}
    out = []
    for i, r in enumerate(rows, 2):
        oid = (r.get(pick.get("order") or pick["id"]) or "").strip()
        word = (r.get(pick["outcome"]) or "").strip().lower()
        if word not in OUTCOME_WORDS:
            raise ValueError(f"outcomes.csv line {i} (order {oid}): outcome must be kept, rto or return, not '{word}'")
        outcome = OUTCOME_WORDS[word]
        when = (r.get(pick["known_day"]) if "known_day" in pick else r.get(pick["known_on"]) if "known_on" in pick else "")
        if not (when or "").strip():
            raise ValueError(f"outcomes.csv line {i} (order {oid}): needs the day the outcome was learned")
        loss = (r.get(pick["loss"]) or "").strip() if "loss" in pick else ""
        lost = paise(loss.replace(",", "")) if loss else estimate_loss(by_id.get(oid), outcome)
        out.append(Outcome(oid, outcome, _day(when)[0], lost))
    return out


FWD = {"metro": 5500, "tier2": 7000, "tier3": 8500}   # forward shipping in paise


def estimate_loss(o: Order | None, outcome: str) -> int:
    """Typical cost of a send-back when the merchant has no figure: two-way shipping, handling, fees."""
    if outcome == "kept":
        return 0
    fwd = FWD.get(o.tier if o else "tier2", 7000)
    if outcome == "rto":
        return fwd + int(fwd * 1.25) + 1500 + (2500 if o is None or o.payment == "cod" else 0)
    return fwd + int(fwd * 1.3) + 1500 + 4000 + (int(o.value * .045) if o else 0)   # plus the expected write-off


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
