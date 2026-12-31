"""Abuse-ring sentinel: groups of accounts that share devices or addresses and send orders back together.

It reads only order rows and the outcomes the merchant already knows, never the answer key. A group is flagged
when it is big, tightly tied (several accounts on one device, or accounts created within days of each other)
and either already returning most orders or too new to have a history. Families and offices sharing one
device or address make groups of two or three, which is why the size bar starts at four.
"""
from __future__ import annotations

from collections import defaultdict

from .features import Links
from .records import Order, Outcome

MIN_SIZE = 4


def find(orders: list[Order], outcomes: list[Outcome]) -> list[dict]:
    links, owner = Links(), {}
    for o in sorted(orders, key=lambda o: (o.day, o.hour, o.id)):
        links.find(o.customer)
        for k in ("d" + o.device, "a" + o.address):
            if k in owner:
                links.union(o.customer, owner[k])
            else:
                owner[k] = o.customer
    groups = defaultdict(list)
    for c in {o.customer for o in orders}:
        groups[links.find(c)].append(c)
    known = {r.order: r for r in outcomes}
    by_c = defaultdict(list)
    for o in orders:
        by_c[o.customer].append(o)
    out = []
    for members in groups.values():
        if len(members) < MIN_SIZE:
            continue
        os_ = [o for c in members for o in by_c[c]]
        devices = defaultdict(set)
        addrs = defaultdict(set)
        for o in os_:
            devices[o.device].add(o.customer)
            addrs[o.address].add(o.customer)
        k = [known[o.id] for o in os_ if o.id in known]
        lost = sum(r.outcome != "kept" for r in k)
        made = sorted(o.account_day for o in (by_c[c][0] for c in members))
        span = made[-1] - made[0]
        top_device = max(len(v) for v in devices.values())
        rate = lost / len(k) if k else None
        tight = top_device >= 3 or span <= 10
        flagged = tight and (rate is None or len(k) < 3 or rate >= .5)
        out.append({
            "id": "G" + min(members), "members": sorted(members), "orders": [o.id for o in sorted(os_, key=lambda o: o.day)],
            "size": len(members), "devices": len(devices), "addresses": len(addrs), "top_device": top_device,
            "created_span": span, "known": len(k), "lost": lost, "rate": rate,
            "value": sum(o.value for o in os_), "first_day": min(o.day for o in os_), "flagged": flagged,
            "why": (f"{top_device} accounts on one device" if top_device >= 3 else f"accounts created within {span} days")
            + (f"; {lost} of {len(k)} known orders sent back" if k else "; no outcomes known yet"),
        })
    return sorted(out, key=lambda g: (not g["flagged"], -g["size"]))
