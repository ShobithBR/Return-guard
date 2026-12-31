"""Examiner web app. The browser asks; generating, training, tuning and scoring all run here in Python.

Listens only on 127.0.0.1. Standard library only.
"""
from __future__ import annotations

import base64
import io
import json
import tempfile
import threading
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import records
from .api import date_of, payload
from .features import build, reason
from .generate import generate
from .pipeline import ring_hit, run
from .policy import ACTIONS, decide, strong
from .records import Order
from .score import evaluate

WEB = (Path(__file__).parent / "web").resolve()
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".svg": "image/svg+xml"}
MAX_BODY = 12 * 1024 * 1024
MAX_MEMBER = 64 * 1024 * 1024
FILES = ("orders", "outcomes")
SAMPLES = {  # name: (seed, orders per day, drift, what it shows)
    "small-shop": (101, 60, False, "60 orders a day, steady behaviour: a quick first upload"),
    "festive-quarter": (20261215, 160, False, "the demo merchant: 160 orders a day with a Diwali spike"),
    "outage-and-rings": (20261215, 160, True, "the same merchant with a courier outage and new abuse rings in the test fortnight"),
    "large-brand": (777, 300, False, "300 orders a day: a large upload"),
}


class BadInput(ValueError):
    pass


def sample_set(name: str) -> dict:
    seed, per_day, drift, _ = SAMPLES[name]
    orders, outcomes, key = generate(seed, per_day, drift)
    with tempfile.TemporaryDirectory() as tmp:
        records.save(orders, outcomes, Path(tmp))
        out = {f: (Path(tmp) / f"{f}.csv").read_text(encoding="utf-8") for f in FILES}
    out["answer_key"] = json.dumps(key)
    return out


def zipped(files: dict, folder: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, text in files.items():
            z.writestr(f"{folder}/{k}.json" if k == "answer_key" else f"{folder}/{k}.csv", text)
    return buf.getvalue()


def unzipped(b64: str) -> dict:
    try:
        z = zipfile.ZipFile(io.BytesIO(base64.b64decode(b64, validate=True)))
    except (ValueError, zipfile.BadZipFile):
        raise BadInput("That file is not a readable zip.")
    names = {f"{f}.csv": f for f in FILES} | {"answer_key.json": "answer_key"}
    out = {}
    with z:
        for info in z.infolist():
            k = names.get(info.filename.replace("\\", "/").rsplit("/", 1)[-1].lower())
            if not k or info.is_dir():
                continue
            if info.file_size > MAX_MEMBER:
                raise BadInput(f"{info.filename} is larger than 64 MB unpacked.")
            out[k] = z.read(info).decode("utf-8-sig")
    return out


def write_samples(out: Path) -> list[Path]:
    made = []
    for name in SAMPLES:
        files = sample_set(name)
        (out / name).mkdir(parents=True, exist_ok=True)
        for k, text in files.items():
            (out / name / (f"{k}.json" if k == "answer_key" else f"{k}.csv")).write_text(text, encoding="utf-8")
        (out / f"{name}.zip").write_bytes(zipped(files, name))
        made.append(out / name)
    return made


class State:
    def __init__(self, bench_file: Path | None = None):
        self.lock = threading.Lock()
        self.data = None        # (orders, outcomes, key or None, result)
        self.bench = {"running": False, "result": None, "error": None, "merchants": None}
        if bench_file and bench_file.is_file():
            self.bench |= {"result": json.loads(bench_file.read_text(encoding="utf-8")), "merchants": "saved"}

    def _finish(self, orders, outcomes, key, source) -> dict:
        try:
            res = run(orders, outcomes)
        except ValueError as e:
            raise BadInput(str(e))
        s = evaluate(res, key) if key else None
        with self.lock:
            self.data = (orders, outcomes, key, res)
        return payload(res, s, source)

    def synthetic(self, body: dict) -> dict:
        try:
            seed, per_day = int(body.get("seed", 20261215)), int(body.get("per_day", 160))
        except (TypeError, ValueError):
            raise BadInput("Seed and orders per day must be whole numbers.")
        if not 40 <= per_day <= 400:
            raise BadInput("Orders per day must be between 40 and 400.")
        drift = bool(body.get("drift"))
        orders, outcomes, key = generate(seed, per_day, drift)
        return self._finish(orders, outcomes, key, {"kind": "synthetic", "seed": seed, "per_day": per_day, "drift": drift})

    def upload(self, body: dict) -> dict:
        if isinstance(body.get("zip"), str):
            body = unzipped(body["zip"])
        missing = [f for f in FILES if not isinstance(body.get(f), str) or not body[f].strip()]
        if missing:
            raise BadInput("Missing " + " and ".join(f"{m}.csv" for m in missing) + ".")
        try:
            orders, outcomes = records.read_orders(body["orders"]), records.read_outcomes(body["outcomes"])
        except (KeyError, ValueError, TypeError, IndexError) as e:
            raise BadInput(f"Could not read the files ({type(e).__name__}: {e}). Download a sample set to see the format.")
        if len({o.id for o in orders}) != len(orders):
            raise BadInput("orders.csv has the same order id twice.")
        key = None
        if isinstance(body.get("answer_key"), str) and body["answer_key"].strip():
            try:
                key = json.loads(body["answer_key"])
                ids = set(key["test"])
                key["rings"]
            except (ValueError, KeyError, TypeError):
                raise BadInput("answer_key.json is not an answer key from returnguard.")
            known = {r.order for r in outcomes}
            queue = {o.id for o in orders} - known
            if not ids or ids != queue:
                raise BadInput("answer_key.json belongs to different files. Upload the key from the same sample set, or leave it out.")
        return self._finish(orders, outcomes, key, {"kind": "upload", "scored": key is not None, "orders": len(orders)})

    def blind(self, body: dict) -> dict:
        with self.lock:
            data = self.data
        if not data or not data[2]:
            raise BadInput("Run a synthetic merchant, or upload a sample with its answer key, first.")
        orders, outcomes, key, res = data
        s = evaluate(run(orders, outcomes, blind=True), key)
        full = evaluate(res, key)
        pick = lambda x: {"precision": x["policy"]["precision"], "recall": x["policy"]["recall"], "net": x["policy"]["net"],
                          "flag_rate": x["policy"]["flag_rate"], "auc": x["auc"],
                          "tiers": {t: {"fpr": g["fpr"], "flag_rate": g["flag_rate"], "precision": g["precision"]}
                                    for t, g in x["groups"]["tier"].items()}}
        return {"full": pick(full), "blind": pick(s)}

    def score_one(self, body: dict) -> dict:
        with self.lock:
            data = self.data
        if not data:
            raise BadInput("Run a merchant first.")
        orders, outcomes, _, res = data
        try:
            value = int(float(body.get("value", 1500)) * 100)
            payment, category, tier = body.get("payment", "cod"), body.get("category", "apparel"), body.get("tier", "metro")
            if payment not in records.PAYMENTS or category not in records.CATEGORIES or tier not in records.TIERS:
                raise ValueError
            channel = body.get("channel", "app")
            if channel not in records.CHANNELS:
                raise ValueError
            hour, items, sizes, disc = (int(body.get(k, d)) for k, d in (("hour", 14), ("items", 1), ("sizes", 1), ("discount", 0)))
            alen, landmark, otp = int(body.get("address_len", 60)), int(bool(body.get("landmark", True))), int(bool(body.get("otp", True)))
        except (TypeError, ValueError):
            raise BadInput("Check the order fields: payment, category, tier and channel must be from the lists, numbers must be numbers.")
        if not (0 < value <= 50_000_000 and 0 <= hour <= 23 and 1 <= items <= 20 and 1 <= sizes <= items and 0 <= disc <= 90):
            raise BadInput("Value up to ₹5,00,000, hour 0 to 23, items 1 to 20, sizes no more than items, discount 0 to 90%.")
        day = max(o.day for o in orders)
        history = body.get("customer", "new")
        known = {r.order: r for r in outcomes}
        lost_by, seen = {}, {}
        for o in orders:
            if o.id in known:
                seen[o.customer] = seen.get(o.customer, 0) + 1
                lost_by[o.customer] = lost_by.get(o.customer, 0) + (known[o.id].outcome != "kept")
        cust, device, address, since = "NEW-CUSTOMER", "new-device", "new-address", day
        same_tier = [o for o in orders if o.tier == tier]
        pin = (same_tier or orders)[len(same_tier or orders) // 2].pincode
        if history in ("clean", "returner"):
            want = (lambda c: seen[c] >= 2 and lost_by[c] == 0) if history == "clean" else (lambda c: lost_by.get(c, 0) >= 2)
            pick = next((o for o in orders if o.customer in seen and want(o.customer)), None)
            if pick:
                cust, device, address, since, pin = pick.customer, pick.device, pick.address, pick.account_day, pick.pincode
        if body.get("shared_device"):
            g = next((g for g in res.rings if g["flagged"]), None)
            if g:
                first = next(o for o in orders if o.id == g["orders"][0])
                device = first.device
        o = Order("YOUR-ORDER", day, hour, cust, "your-phone", device, address, pin, tier, payment,
                  category, value, items, sizes, disc, "WELCOME" if cust == "NEW-CUSTOMER" else "", channel, alen, landmark,
                  otp, since)
        feats, facts = build(orders + [o], outcomes)
        i = next(k for k, x in enumerate(facts) if x["order"].id == "YOUR-ORDER")
        f, x = feats[i], facts[i]
        p = res.model.prob(f)
        ring = ring_hit(x)
        a = strong(payment) if ring else decide(p, payment, res.t_confirm, res.t_strong)
        why = [{"text": reason(n, x), "weight": round(c, 2)} for n, c in res.model.contributions(f) if c > 0][:4]
        calm = [{"text": reason(n, x), "weight": round(c, 2)} for n, c in res.model.contributions(f)[::-1] if c < 0][:2]
        if ring:
            why.insert(0, {"text": f"Linked group: {x['devices']} accounts on this device", "weight": None})
        return {"p": p, "action": a.name, "label": a.label, "ring": ring, "why": why[:4], "calm": calm,
                "thresholds": {"confirm": res.t_confirm, "strong": res.t_strong}, "pincode": pin,
                "date": date_of(day)}

    def decisions_csv(self) -> str:
        with self.lock:
            data = self.data
        if not data:
            raise BadInput("Run a merchant first.")
        res = data[3]
        lines = ["order,date,risk,action,what_to_do,reason_1,reason_2,reason_3"]
        for r in sorted(res.queue, key=lambda r: -r["p"]):
            why = [x["text"].replace(",", ";") for x in r["reasons"]] + ["", "", ""]
            lines.append(",".join([r["id"], date_of(r["day"]), f"{r['p']:.4f}", r["action"], ACTIONS[r["action"]].label, *why[:3]]))
        return "\n".join(lines) + "\n"

    def start_bench(self, body: dict) -> dict:
        with self.lock:
            if self.bench["running"]:
                return dict(self.bench)
            self.bench |= {"running": True, "error": None}

        def work():
            from .bench import bench
            try:
                result, error = bench(8, per_day=120), None
            except Exception as e:  # reported to the page, never raised into the server
                result, error = None, str(e)
            with self.lock:
                self.bench |= {"running": False, "error": error, "merchants": 16}
                if result:
                    self.bench["result"] = result

        threading.Thread(target=work, daemon=True).start()
        return dict(self.bench)


class App(BaseHTTPRequestHandler):
    server_version = "returnguard"

    def log_message(self, *args):
        pass

    def send(self, code: int, body, ctype: str = "application/json; charset=utf-8", extra: dict | None = None):
        data = body if isinstance(body, bytes) else body.encode() if isinstance(body, str) else \
            json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def local(self) -> bool:
        return (self.headers.get("Host") or "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

    def static(self, name: str):
        path = (WEB / (name or "index.html")).resolve()
        if path.parent != WEB or not path.is_file():
            return self.send(404, {"error": "Not found."})
        self.send(200, path.read_bytes(), TYPES.get(path.suffix, "application/octet-stream"))

    def do_GET(self):
        if not self.local():
            return self.send(403, {"error": "Open the app at http://127.0.0.1."})
        path = self.path.split("?")[0]
        state: State = self.server.state
        try:
            if path == "/api/samples":
                return self.send(200, [{"name": k, "per_day": v[1], "drift": v[2], "about": v[3]} for k, v in SAMPLES.items()])
            if path.startswith("/api/samples/") and path.endswith(".zip"):
                name = path[len("/api/samples/"):-4]
                if name not in SAMPLES:
                    return self.send(404, {"error": "No such sample."})
                return self.send(200, zipped(sample_set(name), name), "application/zip",
                                 {"Content-Disposition": f'attachment; filename="{name}.zip"'})
            if path == "/api/benchmark":
                with state.lock:
                    return self.send(200, dict(state.bench))
            if path == "/api/decisions.csv":
                return self.send(200, state.decisions_csv(), "text/csv; charset=utf-8",
                                 {"Content-Disposition": 'attachment; filename="decisions.csv"'})
            if not path.startswith("/api/"):
                return self.static(path.removeprefix("/static/").lstrip("/"))
        except BadInput as e:
            return self.send(400, {"error": str(e)})
        self.send(404, {"error": "Not found."})

    def do_POST(self):
        if not self.local():
            return self.send(403, {"error": "Open the app at http://127.0.0.1."})
        size = int(self.headers.get("Content-Length") or 0)
        if size > MAX_BODY:
            return self.send(413, {"error": "The upload is larger than 12 MB. Zip the files first."})
        try:
            body = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self.send(400, {"error": "The request was not valid JSON."})
        state: State = self.server.state
        routes = {"/api/run": state.synthetic, "/api/upload": state.upload, "/api/benchmark": state.start_bench,
                  "/api/blind": state.blind, "/api/score": state.score_one}
        handler = routes.get(self.path.split("?")[0])
        if not handler:
            return self.send(404, {"error": "Not found."})
        try:
            self.send(202 if handler is state.start_bench else 200, handler(body))
        except BadInput as e:
            self.send(400, {"error": str(e)})
        except Exception as e:
            self.send(500, {"error": f"The run failed: {type(e).__name__}: {e}"})


def make_server(port: int = 8000, bench_file: Path | None = Path("out/benchmark.json")) -> ThreadingHTTPServer:
    for attempt in range(20 if port else 1):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port + attempt if port else 0), App)
            break
        except OSError:
            if attempt == 19:
                raise
    if bench_file and not bench_file.is_file():
        bench_file = Path(__file__).resolve().parent.parent / "out" / "benchmark.json"
    srv.state = State(bench_file)
    return srv


def serve(port: int = 8000, open_browser: bool = True) -> None:
    srv = make_server(port)
    url = f"http://127.0.0.1:{srv.server_port}/"
    print(f"returnguard is running at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        srv.server_close()
