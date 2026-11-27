"""Anshlif — анализ рудных шлифов (аншлифов). Запуск программы для Windows.

Окно — Microsoft Edge в режиме приложения (собственный профиль): опыт GeoBlok показал, что
встроенное окно WebView2 на части компьютеров зависает, а Edge есть на любой Windows 10/11.
Нет Edge — открывается браузер по умолчанию.

Данные: %APPDATA%\\Anshlif (anshlif.db, backups\\, Документы\\Anshlif — сохранённые отчёты).
Журнал: %LOCALAPPDATA%\\Anshlif\\log.txt
"""
from __future__ import annotations

import datetime
import json
import multiprocessing
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

APP_NAME = "Anshlif"
MAC = sys.platform == "darwin"
WIN = sys.platform == "win32"
try:
    from ._version import VERSION  # записывается при сборке (GitHub Actions)
except ImportError:
    VERSION = os.environ.get("ANSHLIF_VERSION", "2.0-dev")
def _exe_dir() -> Path:
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent


def _writable(d: Path) -> bool:
    try:
        d.mkdir(parents=True, exist_ok=True)
        t = d / ".yozish-tekshiruvi"
        t.write_text("ok", encoding="utf-8")
        t.unlink()
        return True
    except OSError:
        return False


# Ko'chma (portable) rejim: Anshlif.exe yonida "data" papkasi bo'lsa — baza, kutubxona, metkalar, zaxira va jurnal
# shu papkada. Papkani (masalan, fleshkaga) ko'chirsangiz, xotira ham birga ko'chadi. O'rnatuvchi bu papkani qo'ymaydi.
PORTABLE_DIR = _exe_dir() / "data"
PORTABLE = not os.environ.get("ANSHLIF_DATA") and PORTABLE_DIR.is_dir() and _writable(PORTABLE_DIR)
if PORTABLE:
    DATA = PORTABLE_DIR
    LOCAL = PORTABLE_DIR / "log"
elif MAC:  # macOS: ~/Library/Application Support/Anshlif (данные) и ~/Library/Logs/Anshlif (журнал, профиль окна)
    LOCAL = Path(os.environ.get("ANSHLIF_LOCAL") or (Path.home() / "Library" / "Logs" / APP_NAME))
    DATA = Path(os.environ.get("ANSHLIF_DATA") or (Path.home() / "Library" / "Application Support" / APP_NAME))
else:
    LOCAL = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".local" / "share")) / APP_NAME
    DATA = Path(os.environ.get("ANSHLIF_DATA") or (Path(os.environ.get("APPDATA") or (Path.home() / ".config")) / APP_NAME))
# Brauzer profili va "dastur ochiq" belgisi — har doim kompyuterning o'zida (ular xotira emas, kesh).
SYS_LOCAL = (Path.home() / "Library" / "Caches" / APP_NAME) if MAC else (Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".local" / "share")) / APP_NAME)
INSTANCE = SYS_LOCAL / "instance.json"
SAFE_ARGS = ["--disable-gpu", "--disable-gpu-compositing"]


def log(msg: str):
    try:
        LOCAL.mkdir(parents=True, exist_ok=True)
        p = LOCAL / "log.txt"
        if p.exists() and p.stat().st_size > 2_000_000:
            p.replace(LOCAL / "log.old.txt")
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}\n")
    except OSError:
        pass


def message_box(text: str):
    try:
        if MAC:
            t = text.replace("\\", "\\\\").replace('"', '\\"')
            subprocess.run(["osascript", "-e", f'display dialog "{t}" with title "{APP_NAME}" buttons {{"OK"}} with icon caution'], timeout=600)
        else:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10)
    except Exception:
        print(text)


def resource(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / name


def find_browser() -> str | None:
    cands = []
    if MAC:
        for app, exe in (("Google Chrome", "Google Chrome"), ("Microsoft Edge", "Microsoft Edge"), ("Chromium", "Chromium"), ("Brave Browser", "Brave Browser")):
            for base in (Path("/Applications"), Path.home() / "Applications"):
                cands.append(base / f"{app}.app" / "Contents" / "MacOS" / exe)
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        b = os.environ.get(env)
        if b:
            cands.append(Path(b) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        b = os.environ.get(env)
        if b:
            cands.append(Path(b) / "Google" / "Chrome" / "Application" / "chrome.exe")
    for c in cands:
        if c.exists():
            return str(c)
    return shutil.which("msedge") or shutil.which("chrome") or shutil.which("chromium")


def open_window(url: str, safe: bool = False):
    exe = find_browser()
    if exe:
        args = [exe, f"--app={url}", f"--user-data-dir={SYS_LOCAL / 'oyna'}", "--no-first-run", "--no-default-browser-check",
                "--window-size=1500,940", "--disable-features=Translate"] + (SAFE_ARGS if safe else [])
        log(f"окно: {exe}")
        return subprocess.Popen(args)
    import webbrowser
    log("Edge/Chrome не найден — браузер по умолчанию (на Mac — обычно Safari)")
    webbrowser.open(url)
    return None


def other_instance() -> str | None:
    """Программа уже открыта: вернуть адрес её страницы (с токеном)."""
    try:
        inf = json.loads(INSTANCE.read_text(encoding="utf-8"))
        import urllib.request
        req = urllib.request.Request(f"{inf['url']}/api/ping", headers={"X-Anshlif-Token": inf["token"]})
        with urllib.request.urlopen(req, timeout=1.5) as r:
            if json.loads(r.read()).get("app") == APP_NAME:
                return f"{inf['url']}/?t={inf['token']}"
    except Exception:
        return None
    return None


def self_test(app) -> str:
    """Проверка без окна: ядро в отдельном процессе, база, библиотека (для CI и диагностики)."""
    import numpy as np
    import cv2
    img = np.full((480, 640, 3), 14, np.uint8)
    cv2.circle(img, (160, 160), 50, (60, 170, 215), -1)    # BGR: халькопирит
    cv2.circle(img, (420, 200), 45, (210, 230, 240), -1)   # пирит
    cv2.circle(img, (300, 360), 40, (60, 170, 215), -1)
    ok, buf = cv2.imencode(".png", img)
    out = app.jobs.count(buf.tobytes(), None, None, {"sens": 4})
    n = int.from_bytes(out[4:8], "little")
    r = json.loads(out[8:8 + n])
    if len(r["grains"]) != 3:
        return f"engine: {len(r['grains'])} зёрен вместо 3"
    app.store.put("selftest", "x", {"ok": True})
    if app.store.get("selftest", "x") != {"ok": True}:
        return "db"
    app.store.delete("selftest", "x")
    if len(app.store.library()["minerals"]) < 14:
        return "library"
    return "True"


def close_splash():
    """Ochilish ekrani (PyInstaller --splash, Windows): oyna ochilganda yopiladi."""
    try:
        import pyi_splash  # type: ignore
        pyi_splash.close()
    except Exception:
        pass


def run():
    from .db import Store
    from .jobs import Jobs
    from .server import App, Server

    smoke = os.environ.get("ANSHLIF_SMOKE")
    if not smoke:
        url = other_instance()
        if url:
            close_splash()
            log("уже запущено — открываю ещё одно окно")
            open_window(url)
            return
    DATA.mkdir(parents=True, exist_ok=True)
    log(f"старт {APP_NAME} {VERSION}; Python {sys.version.split()[0]}; данные: {DATA}" + (" (портативный режим)" if PORTABLE else ""))
    store = Store(DATA / "anshlif.db", backups=DATA / "backups")
    jobs = Jobs(timeout=float(os.environ.get("ANSHLIF_TIMEOUT", "300")))
    app = App(store, jobs, resource("web"), DATA, log=log, version=VERSION)
    server = Server(app)
    try:
        SYS_LOCAL.mkdir(parents=True, exist_ok=True)
        INSTANCE.write_text(json.dumps({"url": server.url, "token": app.token, "pid": os.getpid()}), encoding="utf-8")
    except OSError:
        pass
    url = f"{server.url}/?t={app.token}"
    log(f"сервер: {server.url}")

    if smoke:
        close_splash()
        res = self_test(app)
        log(f"самопроверка ядра: {res}")
        if res == "True" and find_browser() and not os.environ.get("ANSHLIF_SMOKE_NOWINDOW"):
            proc = open_window(url + "&smoke=1")
            t0 = time.time()
            while app.smoke is None and time.time() - t0 < 150:
                time.sleep(0.5)
            res = app.smoke or "страница не ответила за 150 с"
            if proc:
                if WIN:
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
                else:
                    proc.terminate()
        Path(smoke).write_text(res, encoding="utf-8")
        jobs.close()
        server.close()
        return

    proc = open_window(url, safe=(LOCAL / "xavfsiz-rejim.txt").exists())
    t_splash = time.time()
    t0 = time.time()
    try:
        while True:
            time.sleep(1)
            now = time.time()
            if app.last_ping is not None or now - t_splash > 25:
                close_splash()  # sahifa ochildi (yoki 25 s o'tdi)
            if app.last_ping is None:
                if now - t0 > 120:
                    log("страница не ответила за 120 с")
                    message_box("Окно программы не открылось (Microsoft Edge не ответил).\n\n"
                                f"Адрес для ручного открытия:\n{url}\n\nЖурнал: {LOCAL / 'log.txt'}")
                    break
                continue
            if app.bye_at and now - app.bye_at > 6 and app.last_ping < app.bye_at:
                break                                  # окно закрыто (не перезагрузка)
            if proc is not None and proc.poll() is not None and now - app.last_ping > 10:
                break                                  # процесс окна завершился
            if now - app.last_ping > 15 * 60:
                break                                  # страница молчит 15 минут
    finally:
        log("завершение")
        try:
            INSTANCE.unlink()
        except OSError:
            pass
        jobs.close()
        server.close()


def main():
    multiprocessing.freeze_support()
    try:
        run()
    except Exception as e:
        import traceback
        close_splash()
        log(traceback.format_exc())
        message_box(f"Программа не запустилась:\n{e}\n\nПодробности: {LOCAL / 'log.txt'}")


if __name__ == "__main__":
    main()
