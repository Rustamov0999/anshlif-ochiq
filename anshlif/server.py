"""Локальный сервер Anshlif (только 127.0.0.1, секретный токен).

Страница интерфейса и все данные идут через него; большие изображения передаются потоком,
без моста pywebview (иначе окно «зависает»).

API (заголовок X-Anshlif-Token или ?t=):
  GET  /api/ping                      — сердцебиение страницы
  POST /api/bye                       — страница закрывается
  GET  /api/info                      — версия, папка данных, размер базы
  GET  /api/db/<coll>                 — все документы коллекции
  PUT  /api/db/<coll>/<id>            — записать документ (JSON)
  DELETE /api/db/<coll>/<id>          — удалить
  GET  /api/library                   — библиотека минералов
  PUT  /api/library/<key>             — изменить запись библиотеки
  POST /api/library-reset             — вернуть библиотеку к исходной
  POST /api/count?w=&h=&opt=          — подсчёт зёрен (тело — файл изображения) -> ANS1 + JSON + comp int32
  POST /api/decode                    — TIFF/BMP/16-бит -> PNG для просмотра
  POST /api/save?name=                — сохранить файл (окно «Сохранить как»)
  POST /api/open-data                 — открыть папку данных
  POST /api/smoke                     — результат самопроверки (CI)
  POST /api/log                       — сообщение страницы в журнал
"""
from __future__ import annotations

import http.server
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

NAME_RE = re.compile(r"^[A-Za-z0-9_\-]{1,120}$")
CTYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".png": "image/png", ".ico": "image/x-icon", ".svg": "image/svg+xml", ".json": "application/json"}


class App:
    """Общее состояние: база, вычисления, жизненный цикл."""

    def __init__(self, store, jobs, web_dir: Path, data_dir: Path, log=print, version="2.0"):
        self.store, self.jobs, self.web_dir, self.data_dir, self.log, self.version = store, jobs, Path(web_dir), Path(data_dir), log, version
        self.token = secrets.token_hex(16)
        self.last_ping = None
        self.bye_at = None
        self.quit = False
        self.smoke = None
        self.save_lock = threading.Lock()

    def touch(self):
        self.last_ping = time.time()
        self.bye_at = None

    # ---- сохранение файлов ----
    def save_file(self, name: str, data: bytes) -> dict:
        name = re.sub(r'[\\/:*?"<>|]+', "_", Path(name).name)[:180] or "fayl"
        out_dir = Path(os.environ.get("USERPROFILE") or Path.home()) / "Documents" / "Anshlif"
        if os.environ.get("ANSHLIF_SMOKE") or os.environ.get("ANSHLIF_NO_DIALOG"):
            path = None
        else:
            path = self._dialog(name, out_dir)
            if path is False:
                return {"ok": False, "declined": True}
        if not path:
            out_dir.mkdir(parents=True, exist_ok=True)
            p = out_dir / name
            i = 1
            while p.exists():
                p = out_dir / f"{Path(name).stem} ({i}){Path(name).suffix}"
                i += 1
            path = str(p)
        Path(path).write_bytes(data)
        self.log(f"сохранено: {path}")
        return {"ok": True, "path": path}

    def _dialog(self, name: str, out_dir: Path):
        """Окно «Сохранить как»: Windows — tkinter, macOS — системное (osascript; tkinter на Mac работает только
        в главном потоке). None — окна нет (сохранить в Документы), False — отменено."""
        if sys.platform == "darwin":
            out_dir.mkdir(parents=True, exist_ok=True)
            nm = name.replace('"', "'")
            scr = (f'set f to choose file name with prompt "Сохранить файл Anshlif" default name "{nm}" '
                   f'default location (POSIX file "{out_dir}")\nreturn POSIX path of f')
            try:
                r = subprocess.run(["osascript", "-e", scr], capture_output=True, text=True, timeout=600)
            except Exception as e:
                self.log(f"окно сохранения недоступно: {e}")
                return None
            if r.returncode != 0:
                return False if "-128" in (r.stderr or "") else None  # -128 — «Отменить»
            return r.stdout.strip() or False
        with self.save_lock:
            try:
                import tkinter as tk
                from tkinter import filedialog
                out_dir.mkdir(parents=True, exist_ok=True)
                ext = Path(name).suffix
                root = tk.Tk()
                root.withdraw()
                root.attributes("-topmost", True)
                try:
                    res = filedialog.asksaveasfilename(parent=root, initialdir=str(out_dir), initialfile=name, defaultextension=ext,
                                                       filetypes=[(f"{ext.upper().lstrip('.')} файл", f"*{ext}"), ("Все файлы", "*.*")])
                finally:
                    root.destroy()
                return res or False
            except Exception as e:
                self.log(f"окно сохранения недоступно: {e}")
                return None


def make_handler(app: App):
    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "Anshlif"

        def log_message(self, *a):
            pass

        def _send(self, code, body=b"", ctype="application/octet-stream", extra=None):
            if isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

        def _err(self, code, msg):
            self._json({"ok": False, "error": msg}, code)

        def _body(self, limit=600 << 20) -> bytes:
            n = int(self.headers.get("Content-Length") or 0)
            if n > limit:
                raise ValueError("слишком большой файл")
            return self.rfile.read(n) if n else b""

        def _auth(self, q) -> bool:
            tok = self.headers.get("X-Anshlif-Token") or q.get("t", [""])[0]
            origin = self.headers.get("Origin")
            if origin and not origin.startswith("http://127.0.0.1:"):
                return False
            return secrets.compare_digest(tok, app.token)

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            path = unquote(u.path)
            if path.startswith("/api/"):
                if not self._auth(q):
                    return self._err(403, "forbidden")
                return self._api("GET", path[5:], q)
            if path in ("", "/"):
                path = "/index.html"
            f = (app.web_dir / path.lstrip("/")).resolve()
            if app.web_dir.resolve() not in f.parents or not f.is_file():
                return self._send(404, "not found", "text/plain")
            self._send(200, f.read_bytes(), CTYPES.get(f.suffix.lower(), "application/octet-stream"))

        def do_POST(self):
            self._dispatch("POST")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_DELETE(self):
            self._dispatch("DELETE")

        def _dispatch(self, method):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if not u.path.startswith("/api/") or not self._auth(q):
                try:
                    self._body()
                finally:
                    return self._err(403, "forbidden")
            self._api(method, unquote(u.path)[5:], q)

        def _api(self, method, name, q):
            try:
                parts = name.strip("/").split("/")
                head = parts[0]
                if head == "ping":
                    app.touch()
                    return self._json({"ok": True, "app": "Anshlif", "version": app.version})
                if head == "bye":
                    app.bye_at = time.time()
                    return self._send(204)
                if head == "info":
                    db = app.store.path
                    return self._json({"ok": True, "version": app.version, "data": str(app.data_dir), "db": str(db),
                                       "db_mb": round(db.stat().st_size / 1e6, 2) if db.exists() else 0, "counts": app.store.counts(),
                                       "python": sys.version.split()[0]})
                if head == "db":
                    if len(parts) not in (2, 3) or not all(NAME_RE.match(p) for p in parts[1:]):
                        return self._err(400, "bad path")
                    coll = parts[1]
                    if len(parts) == 2 and method == "GET":
                        return self._json(app.store.list(coll))
                    if len(parts) == 3 and method == "PUT":
                        body = self._body(64 << 20)
                        json.loads(body)
                        app.store.put(coll, parts[2], body.decode("utf-8"))
                        return self._send(204)
                    if len(parts) == 3 and method == "DELETE":
                        app.store.delete(coll, parts[2])
                        return self._send(204)
                    return self._err(405, "method")
                if head == "library":
                    if method == "GET" and len(parts) == 1:
                        return self._json(app.store.library())
                    if method == "PUT" and len(parts) == 2:
                        return self._json({"ok": True, "mineral": app.store.update_mineral(parts[1], json.loads(self._body(1 << 20)))})
                    return self._err(405, "method")
                if head == "library-reset" and method == "POST":
                    app.store.reset_library()
                    return self._json({"ok": True})
                if head == "count" and method == "POST":
                    data = self._body()
                    w = int(q.get("w", ["0"])[0]) or None
                    h = int(q.get("h", ["0"])[0]) or None
                    opt = json.loads(q.get("opt", ["{}"])[0])
                    t0 = time.time()
                    out = app.jobs.count(data, w, h, opt, int(q.get("maxw", ["4000"])[0]), float(q.get("maxpx", ["9e6"])[0]))
                    app.log(f"подсчёт: {w}×{h}, {time.time() - t0:.1f} с")
                    return self._send(200, out)
                if head == "decode" and method == "POST":
                    return self._send(200, app.jobs.to_png(self._body()), "image/png")
                if head == "save" and method == "POST":
                    return self._json(app.save_file(q.get("name", ["fayl"])[0], self._body()))
                if head == "open-data" and method == "POST":
                    if sys.platform == "win32":
                        subprocess.Popen(["explorer", str(app.data_dir)])
                    elif sys.platform == "darwin":
                        subprocess.Popen(["open", str(app.data_dir)])
                    return self._send(204)
                if head == "smoke" and method == "POST":
                    app.smoke = self._body(1 << 16).decode("utf-8", "replace")
                    app.log(f"самопроверка страницы: {app.smoke}")
                    return self._send(204)
                if head == "log" and method == "POST":
                    app.log("страница: " + self._body(1 << 16).decode("utf-8", "replace")[:800])
                    return self._send(204)
                return self._err(404, "unknown api")
            except Exception as e:  # ошибка показывается интерфейсом
                app.log(f"api {name}: {e!r}")
                return self._err(500, str(e))

    return H


class Server:
    def __init__(self, app: App, ports=(47811, 47812, 47813, 47814, 47815, 0)):
        last = None
        for p in ports:
            try:
                self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", p), make_handler(app))
                break
            except OSError as e:
                last = e
        else:
            raise last
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_port
        self.url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
