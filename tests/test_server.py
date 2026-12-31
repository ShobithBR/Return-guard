import base64
import json
import threading
import urllib.request
from urllib.error import HTTPError

import pytest

from returnguard.server import make_server, sample_set, zipped


@pytest.fixture(scope="module")
def url():
    srv = make_server(0, bench_file=None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def get(url, path, host=None):
    req = urllib.request.Request(url + path, headers={"Host": host} if host else {})
    with urllib.request.urlopen(req) as r:
        return r.status, r.headers.get("Content-Type"), r.read()


def post(url, path, body):
    req = urllib.request.Request(url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except HTTPError as e:
        return e.code, json.loads(e.read())


def test_page_and_assets_are_served(url):
    for path, kind in (("/", "text/html"), ("/style.css", "text/css"), ("/static/app.js", "text/javascript")):
        code, ctype, _ = get(url, path)
        assert code == 200 and ctype.startswith(kind)


def test_other_hosts_are_refused(url):
    with pytest.raises(HTTPError) as e:
        get(url, "/", host="evil.example")
    assert e.value.code == 403


def test_no_path_escapes_the_web_folder(url):
    with pytest.raises(HTTPError) as e:
        get(url, "/../server.py")
    assert e.value.code == 404


def test_synthetic_run_scores_and_replays(url):
    code, d = post(url, "/api/run", {"seed": 42, "per_day": 60})
    assert code == 200
    assert d["test"]["orders"] == len(d["replay"]) == d["queue_size"]
    assert 0 < d["test"]["policy"]["precision"] < 1
    code, one = post(url, "/api/score", {"payment": "cod", "value": 2500, "sizes": 2, "items": 2, "otp": False})
    assert code == 200 and 0 <= one["p"] <= 1 and one["action"] in ("ship", "confirm", "prepay", "review")


def test_upload_with_and_without_key(url):
    files = sample_set("small-shop")
    code, d = post(url, "/api/upload", {"zip": base64.b64encode(zipped(files, "x")).decode()})
    assert code == 200 and d["test"]["orders"] > 0
    code, d = post(url, "/api/upload", {"orders": files["orders"], "outcomes": files["outcomes"]})
    assert code == 200 and "test" not in d and d["queue_size"] > 0


def test_bad_uploads_explain_themselves(url):
    code, d = post(url, "/api/upload", {"orders": "id\n1\n"})
    assert code == 400 and "outcomes.csv" in d["error"]
    files = sample_set("small-shop")
    other = json.loads(sample_set("large-brand")["answer_key"])
    code, d = post(url, "/api/upload", {**files, "answer_key": json.dumps(other)})
    assert code == 400 and "different files" in d["error"]
    code, d = post(url, "/api/run", {"per_day": 5})
    assert code == 400


def test_a_store_export_uploads_and_scores(url):
    files = sample_set("store-export-format")
    code, d = post(url, "/api/upload", files)
    assert code == 200 and d["test"]["orders"] > 0 and d["monitor"]["psi_label"]
