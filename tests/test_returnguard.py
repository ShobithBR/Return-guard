import copy
import re
from pathlib import Path

import pytest

from returnguard import records
from returnguard.features import build
from returnguard.generate import generate
from returnguard.pipeline import run
from returnguard.policy import CONFIRM, MARGIN, PREPAY, REVIEW, SHIP, gain, strong, tune
from returnguard.rings import find
from returnguard.score import auc, average_precision, evaluate

PKG = Path(__file__).resolve().parent.parent / "returnguard"


@pytest.fixture(scope="module")
def merchant():
    orders, outcomes, key = generate(31, per_day=90)
    res = run(orders, outcomes)
    return orders, outcomes, key, res


def test_the_scorer_never_reads_the_key_or_the_generator():
    for name in ("features.py", "model.py", "pipeline.py", "policy.py", "rings.py", "records.py"):
        src = (PKG / name).read_text(encoding="utf-8")
        assert not re.search(r"\bgenerate\b|answer_key|\bkey\[", src), name


def test_test_window_outcomes_are_not_handed_to_the_model(merchant):
    orders, outcomes, key, _ = merchant
    given = {r.order for r in outcomes}
    test_ids = {o.id for o in orders if records.window(o.day) == "test"}
    assert test_ids and not (given & test_ids)
    assert set(key["test"]) == test_ids


def test_features_only_use_outcomes_known_before_the_order(merchant):
    orders, outcomes, _, _ = merchant
    day = 40
    later = [copy.copy(r) for r in outcomes]
    for r in later:  # rewrite every outcome the merchant learns on or after day 40
        if r.known_day >= day:
            r.outcome = "kept" if r.outcome != "kept" else "return"
    a, fa = build(orders, outcomes)
    b, fb = build(orders, later)
    for x, y, f in zip(a, b, fa):
        if f["order"].day <= day:
            assert x == y, f["order"].id


def test_the_queue_does_not_influence_the_model_or_thresholds(merchant):
    orders, outcomes, _, res = merchant
    known = {r.order for r in outcomes}
    trimmed = run([o for o in orders if o.id in known], outcomes)
    assert trimmed.t_confirm == pytest.approx(res.t_confirm)
    assert trimmed.t_strong == pytest.approx(res.t_strong)
    assert trimmed.model.w == pytest.approx(res.model.w)


def test_runs_are_deterministic(merchant):
    orders, outcomes, _, res = merchant
    again = run(orders, outcomes)
    assert [r["p"] for r in again.rows] == [r["p"] for r in res.rows]


def test_false_positives_are_charged_their_lost_margin():
    value = 200000
    assert gain(SHIP, "kept", 0, value) == 0
    assert gain(PREPAY, "kept", 0, value) == -PREPAY.cost - int(PREPAY.drop * MARGIN * value)
    assert gain(CONFIRM, "rto", 20000, value) == int(.30 * 20000) - CONFIRM.cost
    assert strong("cod") is PREPAY and strong("upi") is REVIEW


def test_tuning_flags_nothing_when_nothing_pays():
    rows = [{"p": .9, "payment": "cod", "outcome": "kept", "loss": 0, "value": 100000} for _ in range(50)]
    t_confirm, t_strong, net = tune(rows)
    assert net == 0 and t_confirm > 1


def test_metrics_on_known_cases():
    assert auc([.1, .2, .8, .9], [0, 0, 1, 1]) == 1.0
    assert auc([.9, .8, .2, .1], [0, 0, 1, 1]) == 0.0
    assert auc([.5, .5], [0, 1]) == 0.5
    assert average_precision([.9, .8, .1], [1, 0, 1]) == pytest.approx((1 + 2 / 3) / 2)


def test_held_out_results_are_honest_and_beat_simple_rules(merchant):
    _, _, key, res = merchant
    s = evaluate(res, key)
    p = s["policy"]
    lo, hi = s["ci"]["precision"]
    assert lo <= p["precision"] <= hi
    assert p["fp_cost"] > 0 and p["fp"] > 0          # false alarms are counted, not hidden
    assert .6 < s["auc"] < .95                       # learnable, but nowhere near perfect
    best_rule = max(v["net"] for k, v in s["rules"].items() if k != "model")
    assert p["net"] > best_rule
    assert p["tp"] + p["fp"] + p["fn"] + p["tn"] == s["orders"]


def test_ring_sentinel_finds_planted_rings_and_spares_families():
    orders, outcomes, key = generate(32, per_day=90)
    groups = find(orders, outcomes)
    flagged = {c for g in groups if g["flagged"] for c in g["members"]}
    ring_members = {c for r in key["rings"] for c in r["members"]}
    caught = sum(sum(c in flagged for c in r["members"]) * 2 >= len(r["members"]) for r in key["rings"])
    assert caught >= len(key["rings"]) * .7
    honest_flagged = flagged - ring_members
    assert len(honest_flagged) <= len(flagged) * .1


def test_region_blind_variant_drops_region_features(merchant):
    orders, outcomes, _, _ = merchant
    blind = run(orders, outcomes, blind=True)
    assert not {"tier2", "tier3", "pin_rate", "pin_seen", "cod_tier3"} & set(blind.model.names)


def test_money_uses_indian_grouping():
    assert records.money(123456789) == "₹12,34,567.89"
    assert records.money(-5000) == "-₹50.00"
    assert records.paise("1234.5") == 123450


def test_bad_files_explain_themselves(tmp_path):
    orders, outcomes, _ = generate(33, per_day=30)
    records.save(orders[:50], outcomes[:50], tmp_path)
    text = (tmp_path / "orders.csv").read_text(encoding="utf-8").replace(",cod,", ",cheque,", 1)
    with pytest.raises(ValueError, match="unknown payment"):
        records.read_orders(text)
    with pytest.raises(ValueError, match="at least 300"):
        run(*records.load(tmp_path))
