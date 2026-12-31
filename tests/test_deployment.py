"""Problems a real merchant would hit on go-live, each pinned by a test."""
import csv
import io
import time

import pytest

from returnguard import records
from returnguard.generate import as_real_export, generate
from returnguard.pipeline import decisions_text, monitor, run, safe_cell, score_live


@pytest.fixture(scope="module")
def merchant():
    orders, outcomes, key = generate(41, per_day=90)
    return orders, outcomes, key, run(orders, outcomes)


def test_the_export_holds_only_what_was_known_on_go_live(merchant):
    orders, outcomes, key, res = merchant
    assert max(r.known_day for r in outcomes) < res.as_of == key["meta"]["live_day"]
    with pytest.raises(ValueError, match="not known yet"):
        run(orders, outcomes, as_of=res.as_of - 5)


def test_unsettled_orders_are_not_learned_from(merchant):
    _, _, _, res = merchant
    used = [r for r in res.rows if r["window"] in ("fit", "val")]
    assert used and all(r["day"] + res.mature_by < res.as_of for r in used)
    settling = [r for r in res.rows if r["window"] == "settling"]
    assert settling, "recent orders with an early outcome exist and must be held back"
    # why it matters: among recent labelled orders the early RTOs are over-represented
    rate = lambda rows: sum(r["outcome"] != "kept" for r in rows) / len(rows)
    assert rate(settling) > rate(used)


def test_a_live_checkout_is_scored_fast_and_changes_nothing(merchant):
    orders, _, _, res = merchant
    o = max(orders, key=lambda o: o.day)
    before = res.history.cust[o.customer]["orders"]
    t0 = time.perf_counter()
    for _ in range(200):
        r = score_live(res, o)
    per_order = (time.perf_counter() - t0) / 200
    assert per_order < 0.01, f"{per_order * 1000:.1f} ms per order"
    assert res.history.cust[o.customer]["orders"] == before
    assert 0 <= r["p"] <= 1 and r["action"] in ("ship", "confirm", "prepay", "review")


def test_a_store_export_reads_back_to_the_same_orders():
    orders, outcomes, _ = generate(43, per_day=40)
    oc, uc = as_real_export(orders, outcomes)
    back = records.read_orders(oc)
    for a, b in zip(orders, back):
        assert (a.id, a.day, a.hour, a.customer, a.device, a.tier, a.payment, a.category, a.value, a.account_day) == \
               (b.id, b.day, b.hour, b.customer, b.device, b.tier, b.payment, b.category, b.value, b.account_day)
    outs = records.read_outcomes(uc, back)
    assert [(r.order, r.outcome, r.known_day) for r in outs] == [(r.order, r.outcome, r.known_day) for r in outcomes]
    assert all(r.loss > 0 for r in outs if r.outcome != "kept")      # estimated, since the export has none
    run(back, outs)


def test_no_raw_phone_or_address_is_kept():
    orders, outcomes, _ = generate(44, per_day=40)
    oc, _ = as_real_export(orders[:50], outcomes[:50])
    raw = list(csv.DictReader(io.StringIO(oc)))
    back = records.read_orders(oc)
    for r, o in zip(raw, back):
        assert r["mobile"][-10:] not in o.phone and len(o.phone) == 10
        assert "flat" not in o.address.lower() and len(o.address) == 10
        assert o.address_len == len(r["shipping_address"])
        assert o.landmark == ("near" in r["shipping_address"].lower())


def test_store_spellings_and_bad_values_are_explained():
    text = "order_id,created_at,customer_id,pincode,tier,payment_method,category,amount\n" \
           "A1,2026-10-02 22:15,C1,560001,Tier 1,Cash on Delivery,Apparel,\"1,499.00\"\n"
    o = records.read_orders(text)[0]
    assert (o.payment, o.tier, o.value, o.hour, o.day) == ("cod", "metro", 149900, 22, 1)
    with pytest.raises(ValueError, match=r"line 2 .*unknown payment 'cheque'"):
        records.read_orders(text.replace("Cash on Delivery", "Cheque"))
    with pytest.raises(ValueError, match="missing tier"):
        records.read_orders(text.replace("tier,", "zone,"))
    outs = records.read_outcomes("order_id,outcome,known_on\nA1,Returned to origin,2026-10-09\n", [o])
    assert outs[0].outcome == "rto" and outs[0].known_day == 8 and outs[0].loss > 0


def test_decisions_csv_cannot_run_formulas_in_excel(merchant):
    _, _, _, res = merchant
    assert safe_cell("=HYPERLINK(1)") == "'=HYPERLINK(1)" and safe_cell("OD1") == "OD1"
    res.queue[0]["id"] = "=cmd|' /C calc'!A0"
    rows = list(csv.reader(io.StringIO(decisions_text(res))))
    assert all(not c.startswith(("=", "+", "@")) for row in rows for c in row)


def test_the_health_check_notices_shifted_traffic(merchant):
    _, _, _, res = merchant
    assert monitor(res)["psi"] < 0.1
    for r in res.queue:          # pretend tonight's traffic is suddenly much riskier
        r["p"] = min(1.0, r["p"] * 1.8 + .2)
        r["action"] = "prepay" if r["p"] > .5 else r["action"]
    m = monitor(res)
    assert m["psi"] >= 0.25 and any("retrain" in w for w in m["warnings"])
