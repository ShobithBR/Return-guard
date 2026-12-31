"""returnguard command line.

  python -m returnguard demo                     generate a merchant, score it, benchmark 40 merchants, write report data
  python -m returnguard generate --seed 7 --out data
  python -m returnguard run data/input --out out      score any folder with orders.csv and outcomes.csv
  python -m returnguard score data/input data/answer_key.json
  python -m returnguard bench --merchants 20
  python -m returnguard serve                    the examiner web app on http://127.0.0.1:8000
  python -m returnguard samples                  write sample sets to upload in the web app
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from . import records
from .generate import generate
from .pipeline import decisions_text, monitor, run
from .policy import ACTIONS


def write_queue(res, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "decisions.csv"
    path.write_text(decisions_text(res), encoding="utf-8")
    return path


def say_health(res) -> None:
    m = monitor(res)
    print(f"  model health: score drift PSI {m['psi']:.2f} ({m['psi_label']}), flag rate {m['queue_flag']:.1%} now vs "
          f"{m['val_flag']:.1%} in validation, COD share {m['queue_cod']:.1%} vs {m['val_cod']:.1%}")
    for w in m["warnings"]:
        print("  warning: " + w)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="returnguard", description="Return and RTO risk scorer for Indian D2C merchants")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--seed", type=int, default=20261215)
    g.add_argument("--per-day", type=int, default=160)
    g.add_argument("--drift", action="store_true")
    g.add_argument("--out", type=Path, default=Path("data"))
    r = sub.add_parser("run")
    r.add_argument("folder", type=Path)
    r.add_argument("--out", type=Path, default=Path("out"))
    r.add_argument("--blind", action="store_true", help="drop region features (tier and pincode)")
    r.add_argument("--new", type=Path, help="a CSV of new orders to decide on, in the orders.csv format")
    r.add_argument("--as-of", help="go-live date (YYYY-MM-DD); by default the day after the last known outcome")
    s = sub.add_parser("score")
    s.add_argument("folder", type=Path)
    s.add_argument("key", type=Path)
    b = sub.add_parser("bench")
    b.add_argument("--merchants", type=int, default=20)
    b.add_argument("--out", type=Path, default=Path("out/benchmark.json"))
    d = sub.add_parser("demo")
    d.add_argument("--merchants", type=int, default=20)
    w = sub.add_parser("serve")
    w.add_argument("--port", type=int, default=8000)
    w.add_argument("--no-browser", action="store_true")
    sm = sub.add_parser("samples")
    sm.add_argument("--out", type=Path, default=Path("samples"))
    a = ap.parse_args()

    if a.cmd == "serve":
        from .server import serve
        serve(a.port, not a.no_browser)
        return 0
    if a.cmd == "samples":
        from .server import SAMPLES, write_samples
        for folder in write_samples(a.out):
            print(f"{folder}  and  {folder}.zip  ({SAMPLES[folder.name][3]})")
        return 0
    if a.cmd == "generate":
        orders, outcomes, key = generate(a.seed, a.per_day, a.drift)
        records.save(orders, outcomes, a.out / "input")
        (a.out / "answer_key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
        print(f"{len(orders)} orders, {len(outcomes)} known outcomes in {a.out / 'input'}; sealed key in {a.out / 'answer_key.json'}")
        return 0
    if a.cmd == "run":
        orders, outcomes = records.load(a.folder)
        if a.new:
            fresh = records.read_orders(a.new.read_text(encoding="utf-8-sig"))
            clash = {o.id for o in fresh} & {o.id for o in orders}
            if clash:
                print(f"error: {len(clash)} new orders reuse ids from the history, for example {sorted(clash)[0]}")
                return 2
            orders += fresh
        try:
            res = run(orders, outcomes, blind=a.blind, as_of=records.day_of(a.as_of) if a.as_of else None)
        except ValueError as e:
            print(f"error: {e}")
            return 2
        if a.new:
            ids = {o.id for o in fresh}
            res.rows = [r for r in res.rows if r["window"] != "queue" or r["id"] in ids]
        path = write_queue(res, a.out)
        q = res.queue
        flagged = sum(r["action"] != "ship" for r in q)
        print(f"{len(q)} orders in the queue, {flagged} flagged; thresholds {res.t_confirm:.2f} / {res.t_strong:.2f}; {path}")
        say_health(res)
        return 0
    if a.cmd == "score":
        from .score import evaluate
        orders, outcomes = records.load(a.folder)
        s = evaluate(run(orders, outcomes), json.loads(a.key.read_text(encoding="utf-8")))
        p = s["policy"]
        print(f"held-out test: {s['orders']} orders, AUC {s['auc']:.3f}, precision {p['precision']:.1%} "
              f"(95% CI {s['ci']['precision'][0]:.1%}-{s['ci']['precision'][1]:.1%}), recall {p['recall']:.1%}, "
              f"flagged {p['flag_rate']:.1%}, net saved {records.money(p['net'])}, false-positive cost {records.money(p['fp_cost'])}")
        return 0
    if a.cmd == "bench":
        from .bench import bench
        out = bench(a.merchants)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(out, indent=1), encoding="utf-8")
        for k in ("normal", "drift"):
            n = out[k]
            print(f"{k:6}: precision {n['precision']['mean']:.1%} recall {n['recall']['mean']:.1%} AUC {n['auc']['mean']:.3f} "
                  f"beats best rule on {n['beats_best_rule']}/{n['merchants']}")
        print(f"{out['seconds']:.0f} s, written to {a.out}")
        return 0
    if a.cmd == "demo":
        from .bench import bench
        from .score import evaluate
        seed = 20261215
        orders, outcomes, key = generate(seed)
        records.save(orders, outcomes, Path("data/input"))
        Path("data/answer_key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
        res = run(orders, outcomes)
        write_queue(res, Path("out"))
        s = evaluate(res, key)
        p = s["policy"]
        print(f"merchant {seed}: {len(orders)} orders; held-out test {s['orders']} orders, {s['lost']} sent back")
        print(f"  precision {p['precision']:.1%}  recall {p['recall']:.1%}  flagged {p['flag_rate']:.1%}  AUC {s['auc']:.3f}")
        print(f"  net saved {records.money(p['net'])}  false-positive cost {records.money(p['fp_cost'])}")
        out = bench(a.merchants)
        Path("out/benchmark.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
        for k in ("normal", "drift"):
            n = out[k]
            print(f"  {k:6} x{n['merchants']}: precision {n['precision']['mean']:.1%} recall {n['recall']['mean']:.1%} "
                  f"beats best rule on {n['beats_best_rule']}/{n['merchants']}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
