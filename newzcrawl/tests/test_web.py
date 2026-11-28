"""End-to-end tests for the web API against the mock NNTP server."""

import json
import os
import stat
import sys
import tempfile
import textwrap
import threading
import time
import urllib.error
import urllib.request

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from mock_nntp_server import MockNNTPServer  # noqa: E402
from newzcrawl.config import Config  # noqa: E402
from newzcrawl.nntp_client import NNTPClient  # noqa: E402
from newzcrawl.repair import Par2  # noqa: E402
from newzcrawl.search import LocalHeaderSearch  # noqa: E402
from newzcrawl.web import server as web  # noqa: E402


@pytest.fixture
def server():
    srv = MockNNTPServer(require_auth=True, username="alice",
                         password="s3cret")
    srv.movie = srv.add_file("demo.bin", os.urandom(200 * 1024),
                             group="bin.demo", part_size=64 * 1024)
    srv.add_text("<t1@x>", "news.demo", "The Matrix Discussion", "body")
    srv.add_text("<t2@x>", "news.demo", "Matrix Reloaded Talk", "body")
    srv.add_text("<t3@x>", "news.demo", "Unrelated News", "body")
    srv.start()
    yield srv
    srv.stop()


@pytest.fixture
def app(tmp_path, server):
    cfg = Config(str(tmp_path / "settings.json"))
    cfg.set("host", "127.0.0.1")
    cfg.set("port", server.port)
    cfg.set("username", "alice")
    cfg.set("password", "s3cret")
    cfg.set("use_ssl", False)
    cfg.save()
    core = web.Core()
    core.config = cfg
    core.app_dir = str(tmp_path)
    core.downloads_dir = str(tmp_path / "downloads")
    os.makedirs(core.downloads_dir, exist_ok=True)

    def factory():
        c = NNTPClient("127.0.0.1", server.port, timeout=15)
        c.connect()
        c.authenticate("alice", "s3cret")
        return c

    core.client_factory = factory
    core.search = LocalHeaderSearch(factory, window=500)
    core.repair = Par2(str(tmp_path / "absent/par2cmdline"))

    srv = web.serve(core, "127.0.0.1", 0)  # ephemeral port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    time.sleep(0.2)
    yield base, core, cfg
    srv.shutdown()
    srv.server_close()


def _get(base, path, ok=True):
    req = urllib.request.Request(base + path)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if ok:
            raise
        return json.loads(e.read())


def _post(base, path, payload, ct="application/json"):
    data = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
    req = urllib.request.Request(base + path, data=data,
                                 headers={"Content-Type": ct}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def test_serves_index(app):
    base, _, _ = app
    with urllib.request.urlopen(base + "/", timeout=15) as r:
        html = r.read().decode()
    assert "<title>NewzCrawl</title>" in html
    assert "btnNzbDownload" in html
    assert "btnDlImport" in html


def test_api_status(app):
    base, _, _ = app
    s = _get(base, "/api/status")
    assert s["app"] == "NewzCrawl"
    assert s["search"] == "local-header"
    assert s["host"] == "127.0.0.1"
    assert s["port"] == 0 or isinstance(s["port"], int)


def test_api_connect(app):
    base, _, _ = app
    r = _post(base, "/api/connect", "{}")
    assert r["ok"] is True
    assert "reading" in r["capabilities"]


def test_api_groups_filter(app):
    base, _, _ = app
    r = _get(base, "/api/groups?filter=bin")
    names = [g[0] for g in r["groups"]]
    assert "bin.demo" in names
    r2 = _get(base, "/api/groups")
    assert any("news.demo" == g[0] for g in r2["groups"])


def test_api_headers(app):
    base, _, _ = app
    r = _get(base, "/api/headers?group=news.demo&window=50")
    assert r["last"] >= 3
    subjects = [a["subject"] for a in r["articles"]]
    assert "The Matrix Discussion" in subjects
    for a in r["articles"]:
        assert a["num"] > 0
        assert a["bytes"] >= 0


def test_api_search(app):
    base, _, _ = app
    r = _post(base, "/api/search", {"query": "matrix groups:news.demo"})
    subs = [h["subject"] for h in r["hits"]]
    assert "The Matrix Discussion" in subs
    assert "Matrix Reloaded Talk" in subs
    assert "Unrelated News" not in subs


def test_api_download_reassembles(app, server):
    base, _, _ = app
    # build an NZB from the mock multipart file
    from newzcrawl import nzb
    item = nzb.NZBItem(name="demo.bin", groups=["bin.demo"])
    total = len(server.movie.data)
    for i, mid in enumerate(server.movie.parts, 1):
        item.add_segment(nzb.NZBSegment(mid,
                                        bytes=min(64 * 1024, total - (i - 1) * 64 * 1024),
                                        index=i))
    xml = nzb.create_nzb("demo.nzb", [item])
    r = _post(base, "/api/download", xml.decode(), ct="application/xml")
    assert r["ok"] and r["id"] == 1
    # download runs in the background queue; poll until it completes
    entry = None
    for _ in range(100):
        q = _get(base, "/api/queue")
        assert len(q["entries"]) == 1
        entry = q["entries"][0]
        if entry["status"] in ("complete", "error"):
            break
        time.sleep(0.1)
    assert entry["status"] == "complete", entry
    it = entry["items"][0]
    assert it["ok"] and it["complete"]
    with open(it["path"], "rb") as f:
        assert f.read() == server.movie.data


def test_api_queue_pause_and_delete(app, server):
    from newzcrawl import nzb
    base, core, _ = app

    def make_nzb(name):
        item = nzb.NZBItem(name=name, groups=["news.demo"])
        for i in range(2):
            item.add_segment(nzb.NZBSegment(f"<q{i}@x>"))
        return nzb.create_nzb(name + ".nzb", [item])

    r = _post(base, "/api/queue/pause", "{}")
    assert r["paused"] is True
    r = _post(base, "/api/download", make_nzb("one.bin").decode(),
              ct="application/xml")
    assert r["ok"] and r["paused"] is True
    # paused queue: the entry must stay queued
    for _ in range(20):
        q = _get(base, "/api/queue")
        if q["entries"][0]["status"] == "queued":
            break
        time.sleep(0.1)
    assert q["entries"][0]["status"] == "queued"

    # deleting a queued item removes it from the queue
    r = _post(base, "/api/queue/delete", {"id": r["id"]})
    assert r["ok"]
    q = _get(base, "/api/queue")
    assert q["entries"] == []

    # resume starts the queue again (use the mock's multipart yEnc file)
    item = nzb.NZBItem(name="two.bin", groups=["bin.demo"])
    total = len(server.movie.data)
    for i, mid in enumerate(server.movie.parts, 1):
        item.add_segment(nzb.NZBSegment(mid,
                                        bytes=min(64 * 1024,
                                                  total - (i - 1) * 64 * 1024),
                                        index=i))
    r = _post(base, "/api/download",
              nzb.create_nzb("two.nzb", [item]).decode(),
              ct="application/xml")
    assert r["ok"]
    r = _post(base, "/api/queue/resume", "{}")
    assert r["paused"] is False
    entry = None
    for _ in range(100):
        q = _get(base, "/api/queue")
        entry = q["entries"][0]
        if entry["status"] in ("complete", "error"):
            break
        time.sleep(0.1)
    assert entry["status"] == "complete", entry
    # clear removes completed entries
    _post(base, "/api/queue/clear", "{}")
    assert _get(base, "/api/queue")["entries"] == []


def test_api_files(app):
    base, core, _ = app
    os.makedirs(os.path.join(core.downloads_dir, "sub"), exist_ok=True)
    with open(os.path.join(core.downloads_dir, "sub", "a.txt"), "w") as f:
        f.write("hello")
    r = _get(base, "/api/files")
    assert r["is_root"]
    names = [e["name"] for e in r["entries"]]
    assert "downloads" in names
    r = _get(base, "/api/files?path=downloads%2Fsub")
    assert not r["is_root"]
    assert r["parent"] == "downloads"
    assert [e["name"] for e in r["entries"]] == ["a.txt"]
    # traversal outside the data dir is refused
    r = _get(base, "/api/files?path=..%2F..", ok=False)
    assert "error" in r
    # delete removes a file
    r = _post(base, "/api/files/delete?path=downloads%2Fsub",
              {"name": "a.txt"})
    assert r["ok"]
    assert _get(base, "/api/files?path=downloads%2Fsub")["entries"] == []


def test_api_download_rejects_bad_body(app):
    base, _, _ = app
    r = _post(base, "/api/download", "this is not xml", ct="application/xml")
    assert "error" in r


def test_api_settings(app):
    base, _, cfg = app
    r = _get(base, "/api/settings")
    keys = {s["key"] for s in r["schema"]}
    assert "download_auto_repair" in keys
    r = _post(base, "/api/settings/set", {"values": {"port": 1234}})
    assert r["applied"] == {"port": 1234}
    assert cfg.get("port") == 1234
    r = _post(base, "/api/settings/set", {"values": {"bogus": 1}})
    assert r["rejected"] == ["bogus"]


def test_api_repair_missing_binary(app):
    base, _, _ = app
    r = _post(base, "/api/repair/scan", "{}")
    assert r["ok"] is False
    assert "par2cmdline" in r["error"]


def test_static_traversal_blocked(app):
    base, _, _ = app
    try:
        urllib.request.urlopen(base + "/static/../server.py", timeout=10)
        raised = False
    except (urllib.error.HTTPError, urllib.error.URLError):
        raised = True
    assert raised


# ---------------------------------------------------------------------------
# extraction endpoints (driven with a fake unpack script)
# ---------------------------------------------------------------------------

def _fake_unpack(dir_path):
    p = os.path.join(dir_path, "fake_unpack.sh")
    with open(p, "w") as f:
        f.write(textwrap.dedent("""\
        #!/bin/sh
        ARCH="$1"
        base=$(basename "$ARCH"); dir=$(dirname "$ARCH")
        out="$dir/unpack_$base"; mkdir -p "$out"; echo x > "$out/marker"
        [ -n "$2" ] && cat "$2" > "$dir/.pw_given"
        exit 0
        """))
    os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
    return p


def test_extract_status_and_scan(app):
    base, core, cfg = app
    core.build_extract_watcher()
    _point_extractor(core, _fake_unpack(os.path.dirname(cfg.path)))
    # drop a "downloaded" archive into the downloads dir
    with open(os.path.join(core.downloads_dir, "movie.zip"), "wb") as f:
        f.write(b"zipdata")
    st = _get(base, "/api/extract/status")
    assert st["unpack_available"] is True
    assert any(a["name"] == "movie.zip" for a in st["archives"])
    # single archives need size stability across two scans
    _post(base, "/api/extract/scan", "{}")
    r = _post(base, "/api/extract/scan", "{}")
    assert r["ok"]
    assert any(a["ok"] and a["archive"] == "movie.zip" for a in r["actions"])
    assert os.path.isdir(os.path.join(core.downloads_dir,
                                      "unpack_movie.zip"))


def _point_extractor(core, fake):
    """Replace the extractor the watcher uses with one backed by ``fake``."""
    from newzcrawl.extract import Extractor
    ex = Extractor(fake, app_dir=core.app_dir)
    core.extractor = ex
    core.extract_watcher.extractor = ex
    return ex


def test_extract_toggle(app):
    base, core, cfg = app
    r = _post(base, "/api/extract/toggle", {"enabled": True})
    assert r["running"] is True
    assert core.extract_watcher is not None
    r = _post(base, "/api/extract/toggle", {"enabled": False})
    assert r["running"] is False
    core.stop_extract_watcher()


def test_extract_file_manual(app):
    base, core, cfg = app
    core.build_extract_watcher()
    _point_extractor(core, _fake_unpack(os.path.dirname(cfg.path)))
    with open(os.path.join(core.downloads_dir, "secret.rar"), "wb") as f:
        f.write(b"rar")
    r = _post(base, "/api/extract/file", {"file": "secret.rar"})
    assert r["ok"] is True
    assert r["archive"] == "secret.rar"
    assert os.path.isdir(os.path.join(core.downloads_dir,
                                      "unpack_secret.rar"))


def test_status_includes_extract_flags(app):
    base, core, _ = app
    s = _get(base, "/api/status")
    assert "extract_monitor" in s
    assert "unpack_available" in s


def test_api_unknown_endpoint(app):
    base, _, _ = app
    r = _get(base, "/api/nope", ok=False)
    assert "error" in r


def test_static_traversal_blocked(app):
    base, _, _ = app
    try:
        urllib.request.urlopen(base + "/static/../server.py", timeout=10)
        raised = False
    except (urllib.error.HTTPError, urllib.error.URLError):
        raised = True
    assert raised


def test_connect_ssl_port_mismatch_reports_advice(app):
    """SSL on a plaintext port must produce an actionable port hint,
    not the raw [SSL: WRONG_VERSION_NUMBER] text."""
    base, _, cfg = app
    cfg.set("use_ssl", True)  # mock server is plaintext -> handshake fails
    r = _post(base, "/api/connect", "{}")
    assert r["ok"] is False
    assert "WRONG_VERSION_NUMBER" not in r["error"]
    assert "did not answer with TLS" in r["error"]
    assert "563" in r["error"]


def test_groups_reports_unreachable_server(app):
    base, core, cfg = app

    def bad_factory():
        c = NNTPClient("127.0.0.1", cfg.get("port"), timeout=15,
                       use_ssl=True)  # mock is plaintext -> fails
        c.connect()
        return c

    core.client_factory = bad_factory
    r = _get(base, "/api/groups", ok=False)
    assert "server not reachable" in r["error"]
    assert "did not answer with TLS" in r["error"]
