"""Тяжёлые вычисления — в отдельном процессе.

Окно и сервер никогда не ждут вычислений: зерна считаются в рабочем процессе. Если он
завис (дольше лимита) или упал, он перезапускается, а интерфейс переключается на
запасное ядро в браузере. Первый запуск рабочего процесса делается заранее (прогрев),
чтобы первый подсчёт не ждал загрузки OpenCV/scikit-image.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import struct
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

MAGIC = b"ANS1"


def _decode(data: bytes, w: int | None, h: int | None, maxw: int = 0, maxpx: float = 0):
    import cv2
    import numpy as np
    arr = np.frombuffer(data, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError("Изображение не прочитано (поддерживаются JPG, PNG, TIFF, BMP).")
    if img.dtype != np.uint8:  # 16-битные TIFF камер микроскопа
        img = cv2.convertScaleAbs(img, alpha=255.0 / max(1, int(img.max())))
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
    elif img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2RGB)
    else:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    if not (w and h) and (maxw or maxpx):  # полное разрешение, но не больше лимита (как в интерфейсе)
        H0, W0 = img.shape[:2]
        s = min(1.0, (maxw or W0) / W0, ((maxpx or W0 * H0) / (W0 * H0)) ** 0.5)
        if s < 0.999:
            w, h = round(W0 * s), round(H0 * s)
    if w and h and (img.shape[1] != w or img.shape[0] != h):
        img = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
    return img


def _count_job(data: bytes, w, h, opt: dict, maxw: int = 4000, maxpx: float = 9e6) -> bytes:
    from .engine import count_core
    img = _decode(data, w, h, maxw, maxpx)
    r = count_core(img, opt)
    comp = r.pop("comp")
    head = json.dumps(r, ensure_ascii=False).encode("utf-8")
    head += b" " * ((4 - (len(MAGIC) + 4 + len(head)) % 4) % 4)  # выравнивание для Int32Array
    return MAGIC + struct.pack("<I", len(head)) + head + comp.astype("<i4").tobytes()


def _png_job(data: bytes, max_side: int) -> bytes:
    import cv2
    img = _decode(data, None, None)
    s = min(1.0, max_side / max(img.shape[:2]))
    if s < 1:
        img = cv2.resize(img, (round(img.shape[1] * s), round(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_PNG_COMPRESSION, 1])
    if not ok:
        raise ValueError("Не удалось перекодировать изображение.")
    return buf.tobytes()


def _sleep_job(sec: float) -> str:  # для проверки перезапуска зависшего процесса (тесты)
    import time
    time.sleep(sec)
    return "slept"


def _warm() -> str:
    from . import engine  # noqa: F401 — загрузка numpy/OpenCV/scikit-image
    return "ok"


class Jobs:
    def __init__(self, timeout: float = 300):
        self.timeout = timeout
        self.lock = threading.Lock()
        self.pool = None
        self._new()

    def _new(self):
        if self.pool is not None:
            try:
                self.pool.shutdown(wait=False, cancel_futures=True)
                for p in list(getattr(self.pool, "_processes", {}).values()):
                    p.kill()
            except Exception:
                pass
        self.pool = ProcessPoolExecutor(max_workers=1, mp_context=mp.get_context("spawn"))
        self.pool.submit(_warm)

    def _run(self, fn, *args):
        with self.lock:
            pool = self.pool
        fut = pool.submit(fn, *args)
        try:
            return fut.result(timeout=self.timeout)
        except BrokenProcessPool:
            with self.lock:
                self._new()
            raise RuntimeError("Вычислительный процесс аварийно завершился и перезапущен.")
        except TimeoutError:
            with self.lock:
                self._new()
            raise RuntimeError(f"Подсчёт дольше {int(self.timeout)} с — процесс перезапущен. Уменьшите чувствительность или изображение.")

    def count(self, data: bytes, w, h, opt: dict, maxw: int = 4000, maxpx: float = 9e6) -> bytes:
        return self._run(_count_job, data, w, h, opt, maxw, maxpx)

    def to_png(self, data: bytes, max_side: int = 4000) -> bytes:
        return self._run(_png_job, data, max_side)

    def close(self):
        try:
            self.pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
