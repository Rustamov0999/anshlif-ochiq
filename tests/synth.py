"""Синтетические аншлифы для тестов: зёрна известных минералов на тёмном фоне."""
import numpy as np

CCP = np.array([0.55, 0.40, 0.07])
BG = 0.004
REL = {  # яркость, R/G, B/G относительно халькопирита (как в библиотеке)
    "пирит": (2.2, 0.82, 1.37), "халькопирит": (1, 1, 1), "борнит": (0.33, 1.06, 1.30), "ковеллин": (0.22, 0.49, 2.2),
    "халькозин": (0.62, 0.59, 1.87), "молибденит": (0.58, 0.74, 1.52),
}


def to_srgb(v):
    v = np.clip(v, 0, 1)
    return np.round(255 * np.where(v <= 0.0031308, 12.92 * v, 1.055 * v ** (1 / 2.4) - 0.055)).astype(np.uint8)


def color(k):
    B, RG, BGr = REL[k]
    Yc = 0.2126 * CCP[0] + 0.7152 * CCP[1] + 0.0722 * CCP[2]
    rg, bb = RG * CCP[0] / CCP[1], BGr * CCP[2] / CCP[1]
    G = B * Yc / (0.2126 * rg + 0.7152 + 0.0722 * bb)
    return np.array([rg * G + BG, G + BG, bb * G + BG])


def image(grains, w=900, h=650, crack=None, seed=3):
    """grains: [(cx, cy, r, mineral)]; crack: (cx, cy, r) — зерно халькопирита, рассечённое трещинами 2–3 px."""
    rng = np.random.default_rng(seed)
    lin = np.full((h, w, 3), BG)
    yy, xx = np.mgrid[0:h, 0:w]
    for cx, cy, r, k in grains:
        m = (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r
        lin[m] = color(k) * (1 + (rng.random((m.sum(), 1)) - 0.5) * 0.08)
    if crack:
        cx, cy, r = crack
        m = (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r
        cut = (np.abs((xx - cx) - (yy - cy) * 0.3) < 1.5) | (np.abs((yy - cy) + (xx - cx) * 0.2 - 5) < 1.2)
        lin[m & ~cut] = color("халькопирит")
    return to_srgb(lin)
