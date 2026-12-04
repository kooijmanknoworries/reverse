"""Local web UI: a small, dependency-free HTTP server.

Serves the single-page dashboard (``static/index.html``) and a JSON
``/api`` used by it. Everything binds to ``127.0.0.1`` (or the configured
``ui_host``) so the interface is reachable only on the local machine —
no exposure to the network, no admin rights required.

The server holds a reference to a ``Core`` (see newzcrawl/app.py) that
owns the config, connection factory, queue, search and repair watcher.
Each request handler translates between JSON and the Core.
"""

from __future__ import annotations

import datetime as _dt
import email as _email
import json
import os
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from newzcrawl.extract import ARCHIVE_EXTS as _ARCHIVE_EXTS
from newzcrawl.nntp_client import NNTPError

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

_MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


class Core:
    """Shared application state exposed to the HTTP handlers.

    This is intentionally a plain container the HTTP server can call; the
    actual construction of the config / queue / search / watcher is done
    in newzcrawl/app.py and injected here. Keeping the server decoupled
    from construction makes it easy to test with a stub Core.
    """

    def __init__(self):
        self.config = None                 # newzcrawl.config.Config
        self.client_factory = None         # callable -> connected NNTPClient
        self.queue = None                  # newzcrawl.queue.DownloadQueue
        self.downloads_dir = None
        self.app_dir = None                # portable app root (for tools/)
        self.data_dir = None               # user data root (settings/downloads)
        self.search = None                 # newzcrawl.search.LocalHeaderSearch
        self.repair = None                 # newzcrawl.repair.Par2
        self.watcher = None                # newzcrawl.repair.RepairWatcher | None
        self.extractor = None              # newzcrawl.extract.Extractor
        self.extract_watcher = None        # newzcrawl.extract.ExtractWatcher | None
        self.connected = False
        self.last_error = ""
        self._lock = threading.Lock()
        # Download queue (in memory; the Downloads tab reads it live).
        self.queue_entries: list[dict] = []
        self._qlock = threading.Lock()
        self._qpaused = False
        self._qstopped = False
        self._qthread: threading.Thread | None = None
        self._qseq = 0

    # -- helpers used by the API handlers ------------------------------
    def connection_factory(self):
        return self.client_factory()

    def _resolve_tool(self, key: str) -> str:
        """Resolve a tool path (relative to app_dir or absolute)."""
        val = self.config.get(key)
        if os.path.isabs(val):
            return val
        return os.path.join(self.app_dir or ".", val)

    def build_watcher(self):
        """Create (once) the repair watcher over downloads/ (not started)."""
        if self.watcher is None:
            from newzcrawl.repair import RepairWatcher
            self.watcher = RepairWatcher(
                par2=self.repair, watch_dir=self.downloads_dir,
                interval=int(self.config.get("download_repair_scan_interval")),
            )
        return self.watcher

    def start_watcher(self) -> None:
        self.build_watcher().start()

    def stop_watcher(self) -> None:
        if self.watcher is not None:
            self.watcher.stop()

    # -- extraction / unpacking ---------------------------------------
    def _build_extractor(self):
        from newzcrawl.extract import Extractor
        path = self._resolve_tool("unpack_path")
        return Extractor(
            unpack_exe=path,
            password_list_path=self.config.get("password_list_path"),
            password_file_path=self.config.get("password_file_path"),
            app_dir=self.app_dir or ".",
        )

    def _build_repair_gate(self):
        """The PAR 2 repair gate applied before extraction (None = off).

        On by default when the bundled ParPar is available (the
        NewsLeecher-style download → repair → extract pipeline); disabled
        by the ``extract_wait_for_repair`` setting or when no ParPar
        binary is present (extraction then proceeds without repair).
        """
        if not self.config.get("extract_wait_for_repair", True):
            return None
        if self.repair is None or not self.repair.available:
            return None
        from newzcrawl.extract import make_repair_gate
        return make_repair_gate(self.repair)

    def build_extract_watcher(self) -> None:
        """Create (once) the extractor + ExtractWatcher over downloads/."""
        if self.extract_watcher is None:
            from newzcrawl.extract import ExtractWatcher
            self.extractor = self._build_extractor()
            self.extract_watcher = ExtractWatcher(
                self.extractor, self.downloads_dir,
                interval=int(self.config.get("extract_scan_interval")),
                repair_gate=self._build_repair_gate(),
            )
        return self.extract_watcher

    def start_extract_watcher(self) -> None:
        self.build_extract_watcher()
        self.extract_watcher.start()

    def stop_extract_watcher(self) -> None:
        if self.extract_watcher is not None:
            self.extract_watcher.stop()

    def refresh_passwords(self) -> None:
        """Rebuild the extractor (and the repair gate) when the
        password/tool settings change."""
        if self.extract_watcher is not None:
            self.extractor = self._build_extractor()
            self.extract_watcher.extractor = self.extractor
            self.extract_watcher.repair_gate = self._build_repair_gate()


class Handler(BaseHTTPRequestHandler):
    server_version = "NewzCrawl/0.2"

    # -- plumbing ------------------------------------------------------
    @property
    def core(self) -> Core:
        return self.server.core  # type: ignore[attr-defined]

    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def _send_json(self, obj, code=200):
        body = json.dumps(obj, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _safe_path(self, path: str) -> str | None:
        # resolve inside STATIC_DIR, refuse traversal
        base = os.path.realpath(STATIC_DIR)
        target = os.path.realpath(os.path.join(STATIC_DIR, path))
        if not target.startswith(base + os.sep) and target != base:
            return None
        return target

    # -- routing -------------------------------------------------------
    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        if path == "/" or path == "/index.html":
            return self._serve_static("index.html")
        if path.startswith("/static/"):
            return self._serve_static(path[len("/static/"):])
        if path.startswith("/api/"):
            return self._api(path, parse_qs(url.query), b"")
        self.send_error(404)

    def do_POST(self):
        url = urlparse(self.path)
        path = url.path
        body = self._read_body()
        if path.startswith("/api/"):
            return self._api(path, parse_qs(url.query), body)
        self.send_error(405)

    def _serve_static(self, rel: str):
        target = self._safe_path(rel)
        if target is None or not os.path.isfile(target):
            return self.send_error(404)
        ext = os.path.splitext(target)[1].lower()
        ctype = _MIME.get(ext, "application/octet-stream")
        with open(target, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # -- API -----------------------------------------------------------
    def _api(self, path: str, query: dict, body: bytes):
        try:
            handler = _ROUTER.get(path)
            if handler is None:
                return self._send_json({"error": "unknown endpoint"}, 404)
            result = handler(self.core, query, body)
            return self._send_json(result)
        except _ApiError as e:
            return self._send_json({"error": str(e)}, e.code)
        except Exception as e:  # never 500 the browser
            traceback.print_exc()
            return self._send_json(
                {"error": f"internal error: {e!r}"}, 500)


class _ApiError(Exception):
    def __init__(self, msg: str, code: int = 400):
        super().__init__(msg)
        self.code = code


def _j(body: bytes) -> dict | list | None:
    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


# ---------------------------------------------------------------------------
# API handlers (module-level so the router table is simple)
# ---------------------------------------------------------------------------

def api_status(core: Core, query, body):
    c = core.config
    d = core.downloads_dir
    n_files = 0
    total_size = 0
    if d and os.path.isdir(d):
        for root, _dirs, files in os.walk(d):
            for f in files:
                n_files += 1
                try:
                    total_size += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
    return {
        "app": "NewzCrawl",
        "version": _version(),
        "connected": core.connected,
        "last_error": core.last_error,
        "host": c.get("host"), "port": c.get("port"),
        "ui_port": c.get("ui_port"),
        "downloads_dir": core.downloads_dir,
        "data_dir": getattr(core, "data_dir", None),
        "portable": bool(getattr(core, "data_dir", None)
                         and os.path.normcase(core.data_dir)
                         == os.path.normcase(core.app_dir or "")),
        "downloads_files": n_files,
        "downloads_size": total_size,
        "auto_repair": c.get("download_auto_repair"),
        "repair_running": bool(core.watcher and core.watcher._thread),
        "par2_available": bool(core.repair and core.repair.available),
        "extract_monitor": c.get("extract_auto_monitor"),
        "extract_running": bool(core.extract_watcher
                                and core.extract_watcher._thread),
        "unpack_available": bool(core.extractor and core.extractor.available),
        "search": "local-header",
    }


def api_settings_get(core: Core, query, body):
    return {"schema": core.config.schema()}


def api_settings_set(core: Core, query, body):
    payload = _j(body) or {}
    values = payload.get("values", payload)
    applied, rejected = {}, []
    for k, v in values.items():
        if core.config.set(k, v):
            applied[k] = core.config.get(k)
        else:
            rejected.append(k)
    if "password" in values and values["password"] == "":
        pass  # allow clearing
    # persist if the user asked (or always, for convenience)
    if "save" not in payload or payload["save"]:
        core.config.save()
    # apply side-effects
    if core.config.get("download_auto_repair") and core.watcher is None:
        core.start_watcher()
    elif not core.config.get("download_auto_repair") and core.watcher:
        core.stop_watcher()
    if core.config.get("extract_auto_monitor"):
        core.start_extract_watcher()
    else:
        core.stop_extract_watcher()
    if any(k in applied for k in ("password_list_path", "password_file_path",
                                  "unpack_path", "par2_path",
                                  "extract_wait_for_repair")):
        core.refresh_passwords()
    return {"applied": applied, "rejected": rejected}


def api_connect(core: Core, query, body):
    c = core.config
    from newzcrawl.nntp_client import NNTPClient, NNTPError
    try:
        client = NNTPClient(c.get("host"), int(c.get("port")), timeout=20,
                            use_ssl=c.get("use_ssl"))
        client.connect()
        user, pw = c.get("username"), c.get("password")
        if user and pw:
            client.authenticate(user, pw)
        caps = client.capabilities()
        client.close()
        core.connected = True
        core.last_error = ""
        return {"ok": True, "capabilities": caps}
    except NNTPError as e:
        core.connected = False
        core.last_error = f"NNTP {e.code}: {e.message}"
        return {"ok": False, "error": core.last_error}
    except OSError as e:
        # OSError includes TLS handshake failures; NNTPClient.connect()
        # already turns SSL/port mismatches into an actionable sentence.
        core.connected = False
        core.last_error = str(e)
        return {"ok": False, "error": core.last_error}


def api_groups(core: Core, query, body):
    pat = (query.get("filter") or [""])[0].strip()
    if pat and not any(c in pat for c in "*?"):
        pat += "*"  # treat a bare prefix as a wildcard search
    try:
        client = core.connection_factory()
    except (OSError, NNTPError) as e:
        core.connected = False
        core.last_error = str(e)
        raise _ApiError(f"server not reachable: {e}", 502)
    try:
        if pat:
            groups = client.list_groups(pat)
        else:
            groups = client.list_active()
        return {"groups": groups[:500], "total": len(groups)}
    finally:
        try:
            client.close()
        except Exception:
            pass


def api_headers(core: Core, query, body):
    group = (query.get("group") or [""])[0]
    if not group:
        raise _ApiError("group required")
    window = int((query.get("window") or ["100"])[0])
    client = core.connection_factory()
    try:
        last = client.group(group)  # sets current group; returns article count
        lo = max(1, last - window + 1)
        rows = client.xover_dict(str(lo), str(last))
        out = []
        for num, f in rows.items():
            out.append({
                "num": int(num),
                "subject": f.get("Subject", ""),
                "from": f.get("From", ""),
                "date": f.get("Date", ""),
                "mid": f.get("Message-ID", ""),
                "bytes": int(f.get("Bytes", 0) or 0),
            })
        return {"group": group, "last": last, "articles": out}
    finally:
        try:
            client.close()
        except Exception:
            pass


def _ensure_queue_thread(core: Core) -> None:
    if core._qthread is None or not core._qthread.is_alive():
        core._qstopped = False
        t = threading.Thread(target=_queue_worker, args=(core,),
                             name="dl-queue", daemon=True)
        core._qthread = t
        t.start()


def _queue_worker(core: Core) -> None:
    while True:
        if core._qstopped:
            return
        if core._qpaused:  # queue paused: wait without starting new items
            time.sleep(0.5)
            continue
        with core._qlock:
            # find the next queued item (oldest first)
            idx = next((i for i, e in enumerate(core.queue_entries)
                        if e["status"] == "queued"), None)
        if idx is None:
            time.sleep(0.3)
            continue
        e = core.queue_entries[idx]
        with core._qlock:
            if e["status"] != "queued":  # deleted while waiting
                continue
            e["status"] = "downloading"
            e["started"] = int(time.time())
        try:
            core.queue = core.queue or _new_queue(core)
            res = core.queue.download(e["nzb"])
            ok = bool(res) and all(r.ok for r in res)
            done = int(time.time())
            with core._qlock:
                e["status"] = "complete" if ok else "error"
                e["finished"] = done
                for r in res:
                    e.setdefault("items", []).append(
                        {"name": r.item.name, "ok": r.ok,
                         "complete": r.complete, "size": r.size,
                         "good": r.good, "corrupt": r.corrupt,
                         "missing": r.missing,
                         "holes": [list(h) for h in r.holes],
                         "error": r.error,
                         "path": r.output_path})
            if ok and core.config.get("extract_on_complete"):
                core.build_extract_watcher()
                w = core.extract_watcher
                for r in res:
                    if r.complete and r.output_path \
                            and os.path.splitext(r.output_path)[1].lower() \
                            in _ARCHIVE_EXTS:
                        w.try_now(r.output_path)
        except Exception as ex:
            with core._qlock:
                e["status"] = "error"
                e["note"] = str(ex)
                e["finished"] = int(time.time())


def _queue_view(core: Core, entry: dict) -> dict:
    out = {k: v for k, v in entry.items() if k != "nzb"}
    return out


def api_download(core: Core, query, body):
    """Enqueue a download. Body is raw NZB XML (or JSON with 'nzb').

    The download runs in the background queue (see the Downloads tab);
    this call returns once the NZB is parsed and queued."""
    payload = _j(body)
    if payload and isinstance(payload, dict) and payload.get("nzb"):
        raw = payload["nzb"].encode("utf-8")
    else:
        raw = body
    if not raw or not raw.lstrip().startswith(b"<"):
        raise _ApiError("NZB XML required in body")
    from newzcrawl import nzb
    try:
        nzb_obj = nzb.parse_nzb(raw)
    except Exception as e:
        raise _ApiError(f"invalid NZB: {e}")
    if not nzb_obj.items:
        raise _ApiError("NZB contains no files")
    size = sum(it.size for it in nzb_obj.items)
    parts = sum(len(it.segments) for it in nzb_obj.items)
    groups = sorted({g for it in nzb_obj.items for g in it.groups})
    with core._qlock:
        core._qseq += 1
        entry = {
            "id": core._qseq,
            "name": nzb_obj.name or "Unnamed NZB",
            "status": "queued",
            "enqueued": int(time.time()),
            "size": size,
            "parts": parts,
            "groups": ", ".join(groups)[:200],
            "poster": (nzb_obj.meta.get("poster")
                       or nzb_obj.meta.get("author") or "")[:120],
            "items": [],
            "nzb": nzb_obj,
            "note": "",
            "paused": core._qpaused,
        }
        # insert in FIFO order (new items after existing queued ones)
        pos = 0
        for i, e in enumerate(core.queue_entries):
            if e["status"] == "queued":
                pos = i + 1
        core.queue_entries.insert(pos, entry)
        entry_id = entry["id"]
        paused = core._qpaused
    _ensure_queue_thread(core)
    return {"ok": True, "id": entry_id, "name": entry["name"],
            "items": len(nzb_obj.items), "size": size,
            "paused": paused}


def api_queue(core: Core, query, body):
    with core._qlock:
        entries = [
            _queue_view(core, e) | {
                "progress": _entry_progress(core, e),
                "finished": e.get("finished"),
            } for e in core.queue_entries
        ]
    return {"paused": core._qpaused, "entries": entries}


def _entry_progress(core: Core, e: dict) -> float:
    if e["status"] in ("complete",):
        return 1.0
    if e["status"] in ("downloading", "queued"):
        return 0.0  # indeterminate; the UI shows a spinner
    return 0.0


def _queue_item(core: Core, ident) -> dict:
    try:
        ident = int(ident)
    except (TypeError, ValueError):
        raise _ApiError("unknown item")
    with core._qlock:
        for e in core.queue_entries:
            if e["id"] == ident:
                return e
    raise _ApiError("unknown item")


def api_queue_pause(core: Core, query, body):
    core._qpaused = True
    return {"paused": True}


def api_queue_resume(core: Core, query, body):
    core._qpaused = False
    _ensure_queue_thread(core)
    return {"paused": False}


def api_queue_delete(core: Core, query, body):
    payload = _j(body) or {}
    entry = _queue_item(core, payload.get("id",
                                          (query.get("id") or [""])[0]))
    with core._qlock:
        if entry["status"] in ("queued", "downloading"):
            entry["status"] = "deleted"
        core.queue_entries = [e for e in core.queue_entries
                              if e["id"] != entry["id"]]
    return {"ok": True}


def api_queue_clear(core: Core, query, body):
    with core._qlock:
        core.queue_entries = [e for e in core.queue_entries
                              if e["status"] in ("downloading",)]
    return {"ok": True}


def api_queue_move(core: Core, query, body):
    payload = _j(body) or {}
    e = _queue_item(core, payload.get("id"))
    to = payload.get("to", "")
    if e["status"] not in ("queued",):
        raise _ApiError("can only move queued items")
    with core._qlock:
        idx = next(i for i, x in enumerate(core.queue_entries) if x is e)
        rest = [x for x in core.queue_entries if x is not e]
        if to == "top":
            rest.insert(0, e)
        elif to == "bottom":
            rest.append(e)
        elif to == "up":
            rest.insert(max(0, idx - 1), e)
        elif to == "down":
            rest.insert(min(len(rest), idx + 1), e)
        else:
            raise _ApiError("unknown move")
        core.queue_entries = rest
    return {"ok": True}


# -- files explorer (the Explorer tab) ---------------------------------

def _files_dir(core: Core, rel: str):
    base = os.path.realpath(core.data_dir or
                            os.path.dirname(core.downloads_dir or "."))
    target = os.path.realpath(os.path.join(base, rel or "."))
    if target != base and not target.startswith(base + os.sep):
        raise _ApiError("path outside data directory")
    if not os.path.isdir(target):
        raise _ApiError("not a directory")
    return base, target


def api_files(core: Core, query, body):
    rel = (query.get("path") or [""])[0]
    base, target = _files_dir(core, rel)
    out = []
    for name in sorted(os.listdir(target), key=str.lower):
        p = os.path.join(target, name)
        is_dir = os.path.isdir(p)
        try:
            size = os.path.getsize(p) if not is_dir else 0
            mtime = int(os.path.getmtime(p))
        except OSError:
            size, mtime = 0, 0
        out.append({"name": name, "dir": is_dir, "size": size,
                    "mtime": mtime})
    rel = os.path.relpath(target, base)
    is_root = rel in (".", "")
    parent = os.path.dirname(target)
    return {"path": "" if is_root else rel, "is_root": is_root,
            "parent": "" if is_root else os.path.relpath(parent, base),
            "entries": out}


def api_files_delete(core: Core, query, body):
    payload = _j(body) or {}
    name = payload.get("name", "")
    if not name or name in (".", "..") or os.sep in name:
        raise _ApiError("bad name")
    base, target = _files_dir(core, (query.get("path") or [""])[0])
    p = os.path.realpath(os.path.join(target, os.path.basename(name)))
    if not p.startswith(base + os.sep):
        raise _ApiError("path outside data directory")
    if not os.path.exists(p):
        raise _ApiError("not found")
    if os.path.isdir(p):
        import shutil
        shutil.rmtree(p)
    else:
        os.remove(p)
    return {"ok": True}


def api_search(core: Core, query, body):
    payload = _j(body) or {}
    q = payload.get("query", (query.get("q") or [""])[0])
    groups = payload.get("groups") or (query.get("groups") or [""])
    groups = [g for g in groups if g] or None
    limit = int(payload.get("limit", 100))
    try:
        hits = core.search.search(q, groups=groups, limit=limit)
    except (OSError, NNTPError) as e:
        core.connected = False
        core.last_error = str(e)
        raise _ApiError(f"server not reachable: {e}", 502)
    return {"query": q, "hits": [
        {"group": h.group, "num": h.article_number, "mid": h.message_id,
         "subject": h.subject, "from": h.from_, "date": h.date,
         "size": h.size, "score": h.score} for h in hits
    ]}


def api_repair_scan(core: Core, query, body):
    if not core.repair or not core.repair.available:
        return {"ok": False, "error": "parpar not found", "actions": []}
    # One-shot, per-set repair over the downloads folder (the manual
    # "Verify & Repair" button). Works whether or not the auto-repair
    # monitor is running.
    actions = core.build_watcher().scan_once()
    return {"ok": True, "actions": _results(actions)}


def api_repair_status(core: Core, query, body):
    w = core.watcher
    return {
        "running": bool(w and w._thread),
        "interval": core.config.get("download_repair_scan_interval"),
        "results": _results(getattr(w, "results", [])[-50:]),
    }


def api_repair_toggle(core: Core, query, body):
    payload = _j(body) or {}
    enable = payload.get("enabled", core.config.get("download_auto_repair"))
    core.config.set("download_auto_repair", bool(enable))
    core.config.save()
    if enable:
        core.start_watcher()
    else:
        core.stop_watcher()
    return {"running": bool(core.watcher and core.watcher._thread)}


# -- extraction / unpacking -------------------------------------------
def _extract_results(actions):
    return [{"archive": os.path.basename(a.archive), "ok": a.ok,
             "action": a.action, "output": a.output_dir, "note": a.note}
            for a in actions]


def api_extract_scan(core: Core, query, body):
    core.build_extract_watcher()
    w = core.extract_watcher
    actions = w.scan_once()
    return {"ok": True, "actions": _extract_results(actions)}


def api_extract_status(core: Core, query, body):
    core.build_extract_watcher()
    w = core.extract_watcher
    # list archives currently in the downloads folder
    d = core.downloads_dir
    files = []
    if d and os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            p = os.path.join(d, name)
            if os.path.isfile(p) and os.path.splitext(name)[1].lower() \
                    in _ARCHIVE_EXTS:
                files.append({"name": name, "size": os.path.getsize(p)})
    return {
        "running": bool(w and w._thread),
        "interval": core.config.get("extract_scan_interval"),
        "auto_monitor": core.config.get("extract_auto_monitor"),
        "unpack_available": bool(core.extractor and core.extractor.available),
        "password_list": core.config.get("password_list_path"),
        "password_count": len(core.extractor.read_passwords()),
        "archives": files,
        "results": _extract_results(getattr(w, "results", [])[-50:]),
    }


def api_extract_toggle(core: Core, query, body):
    payload = _j(body) or {}
    enable = payload.get("enabled", core.config.get("extract_auto_monitor"))
    core.config.set("extract_auto_monitor", bool(enable))
    core.config.save()
    if enable:
        core.start_extract_watcher()
    else:
        core.stop_extract_watcher()
    return {"running": bool(core.extract_watcher and
                            core.extract_watcher._thread)}


def api_extract_file(core: Core, query, body):
    payload = _j(body) or {}
    name = payload.get("file", "")
    if not name:
        raise _ApiError("file name required")
    path = os.path.join(core.downloads_dir, os.path.basename(name))
    core.build_extract_watcher()
    res = core.extract_watcher.try_now(path)
    return {"ok": res.ok, "archive": os.path.basename(path),
            "action": res.action, "output": res.output_dir, "note": res.note}


def _results(actions):
    return [{"par2": os.path.basename(a.par2), "action": a.action,
             "code": a.code, "note": a.note} for a in actions]


def _new_queue(core):
    from newzcrawl.queue import DownloadQueue
    return DownloadQueue(
        core.connection_factory, core.downloads_dir,
        max_workers=core.config.get("threads_article_decoder"),
        max_retries=2,
        verify_crc=core.config.get("download_crc_checking_yenc"),
        skip_existing=core.config.get("download_skip_existing_files"),
    )


def _version():
    try:
        from newzcrawl import __version__
        return __version__
    except Exception:
        return "0.0.0"


_ROUTER = {
    "/api/status": api_status,
    "/api/settings": api_settings_get,
    "/api/settings/set": api_settings_set,
    "/api/connect": api_connect,
    "/api/groups": api_groups,
    "/api/headers": api_headers,
    "/api/download": api_download,
    "/api/queue": api_queue,
    "/api/queue/pause": api_queue_pause,
    "/api/queue/resume": api_queue_resume,
    "/api/queue/delete": api_queue_delete,
    "/api/queue/clear": api_queue_clear,
    "/api/queue/move": api_queue_move,
    "/api/files": api_files,
    "/api/files/delete": api_files_delete,
    "/api/search": api_search,
    "/api/repair/scan": api_repair_scan,
    "/api/repair/status": api_repair_status,
    "/api/repair/toggle": api_repair_toggle,
    "/api/extract/scan": api_extract_scan,
    "/api/extract/status": api_extract_status,
    "/api/extract/toggle": api_extract_toggle,
    "/api/extract/file": api_extract_file,
}


def serve(core: Core, host: str, port: int) -> ThreadingHTTPServer:
    """Create the server bound to (host, port) and attach ``core``.
    Call ``server.serve_forever()`` to run it."""
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.core = core  # type: ignore[attr-defined]
    return srv
