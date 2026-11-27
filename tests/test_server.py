import json
import struct
import urllib.error
import urllib.request

import cv2
import pytest

from anshlif.db import Store
from anshlif.jobs import Jobs, _sleep_job
from anshlif.server import App, Server
from tests.synth import image
from tests.test_engine import layout, KINDS


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    d = tmp_path_factory.mktemp("data")
    store = Store(d / "anshlif.db")
    jobs = Jobs(timeout=60)
    web = d / "web"
    web.mkdir()
    (web / "index.html").write_text("<!DOCTYPE html><title>t</title>", encoding="utf-8")
    app = App(store, jobs, web, d, log=lambda m: None)
    s = Server(app, ports=(0,))
    yield s, app
    jobs.close()
    s.close()


def call(s, app, path, method="GET", body=None, token=True):
    req = urllib.request.Request(s.url + path, data=body, method=method, headers={"X-Anshlif-Token": app.token} if token else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, r.read()


def test_page_and_token(srv):
    s, app = srv
    assert call(s, app, "/", token=False)[0] == 200
    with pytest.raises(urllib.error.HTTPError) as e:
        call(s, app, "/api/db/refs", token=False)
    assert e.value.code == 403
    with pytest.raises(urllib.error.HTTPError):
        call(s, app, "/../../etc/passwd", token=False)


def test_db_api(srv):
    s, app = srv
    call(s, app, "/api/db/refs/r_1", "PUT", json.dumps({"m": "пирит"}).encode())
    st, b = call(s, app, "/api/db/refs")
    assert json.loads(b) == [{"id": "r_1", "data": {"m": "пирит"}}]
    call(s, app, "/api/db/refs/r_1", "DELETE")
    assert json.loads(call(s, app, "/api/db/refs")[1]) == []


def test_count_api(srv):
    s, app = srv
    ok, png = cv2.imencode(".png", cv2.cvtColor(image(layout()), cv2.COLOR_RGB2BGR))
    st, out = call(s, app, "/api/count?opt=" + urllib.parse.quote(json.dumps({"sens": 4})), "POST", png.tobytes())
    assert out[:4] == b"ANS1"
    n = struct.unpack("<I", out[4:8])[0]
    r = json.loads(out[8:8 + n])
    assert (8 + n) % 4 == 0 and len(out) == 8 + n + 4 * r["w"] * r["h"]
    assert len(r["grains"]) == len(KINDS) and r["engine"] == "python"


def test_tiff_decode(srv, tmp_path):
    s, app = srv
    ok, tif = cv2.imencode(".tiff", (image(layout())[..., ::-1].astype("uint16") * 257))  # 16-бит TIFF
    st, png = call(s, app, "/api/decode", "POST", tif.tobytes())
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_library_api(srv):
    s, app = srv
    lib = json.loads(call(s, app, "/api/library")[1])
    assert any(m["k"] == "халькопирит" for m in lib["minerals"])


def test_hung_job_is_restarted():
    j = Jobs(timeout=2)
    with pytest.raises(RuntimeError):
        j._run(_sleep_job, 30)
    j.timeout = 120  # новый процесс сначала загружает OpenCV (на медленных машинах — несколько секунд)
    assert j._run(_sleep_job, 0) == "slept"  # новый процесс работает
    j.close()
