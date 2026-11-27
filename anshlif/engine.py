"""Anshlif — вычислительное ядро: выделение и измерение рудных зёрен (отражённый свет).

Порт функции countCore из интерфейса (JavaScript) на numpy / OpenCV / scikit-image.
Результат имеет ту же структуру, поэтому определение минералов, склейка обломков и отчёт
в интерфейсе работают одинаково с любым ядром. Python-ядро быстрее (C/C++ внутри OpenCV
и numpy) и выполняется в отдельном процессе, поэтому окно программы не «зависает».

Шаги:
  1. яркость L* (линейная), сглаживание, порог Оцу + местный фон (тройной box-фильтр);
  2. тусклые цветные зёрна (халькопирит, борнит) — по цветности Lab;
  3. зелёная масштабная линейка BX51 исключается;
  4. закрытие трещин, удаление мелочи, заполнение пор;
  5. разделение касающихся зёрен: водораздел по карте расстояний с h-максимумами;
  6. уточнение границы (половина перепада яркости), статистика цвета по яркой половине зерна,
     местный фон в кольце 2–3 px, неоднородность яркости, доля пересвеченных пикселей.
"""
from __future__ import annotations

import math

import cv2
import numpy as np
from scipy import ndimage as ndi
from skimage.morphology import h_maxima
from skimage.segmentation import watershed

# Таблица чувствительности (та же, что в интерфейсе, C_SENS)
C_SENS = [
    dict(f=0.86, fl=38, cth=32, md=1.25, chroma=0),
    dict(f=0.83, fl=38, cth=27, md=1.1, chroma=0),
    dict(f=0.80, fl=38, cth=22, md=1.0, chroma=0),
    dict(f=0.74, fl=34, cth=17, md=0.8, chroma=0),
    dict(f=0.68, fl=30, cth=12, md=0.65, chroma=1),
    dict(f=0.62, fl=27, cth=8, md=0.5, chroma=1),
    dict(f=0.56, fl=24, cth=5, md=0.4, chroma=1),
    dict(f=0.50, fl=21, cth=4, md=0.32, chroma=1),
    dict(f=0.44, fl=18, cth=3, md=0.25, chroma=1),
]

_LIN = np.array([(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) for c in (np.arange(256) / 255.0)], dtype=np.float64)


def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (uint8, ...x3) -> CIE Lab (D65), та же формула, что rgb2lab в интерфейсе."""
    lin = _LIN[rgb]
    R, G, B = lin[..., 0], lin[..., 1], lin[..., 2]
    X = (R * 0.4124 + G * 0.3576 + B * 0.1805) / 0.95047
    Y = R * 0.2126 + G * 0.7152 + B * 0.0722
    Z = (R * 0.0193 + G * 0.1192 + B * 0.9505) / 1.08883

    def f(t):
        return np.where(t > 0.008856, np.cbrt(t), 7.787 * t + 16 / 116)

    fx, fy, fz = f(X), f(Y), f(Z)
    return np.stack([116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)], axis=-1)


def classify_lab(L: float, a: float, b: float) -> str:
    """Грубая группа по цвету Lab (cClassify интерфейса) — только предварительная метка."""
    Cc = math.hypot(a, b)
    if 22 <= L < 62 and a >= 8 and b >= 9 and 0.5 <= a / b <= 1.4:
        return "борнит"
    if L < 30:
        return "не руда"
    if b < -12 and a < 8 and L < 62:
        return "ковеллин"
    if b < -3 and L < 76:
        return "халькозин/дигенит (сине-серые)"
    if Cc >= 9:
        if L >= 66 and b <= 18.5:
            return "пирит"
        if b >= 14:
            return "борнит" if (a >= 12 and a > b * 0.55 and L < 75) else "халькопирит"
    if L >= 66 and 8 <= b <= 18.5 and a < 8:
        return "пирит"
    if L >= 80:
        return "галенит (бело-серый)"
    if L >= 66:
        return "гематит/магнетит (светло-серый)"
    if L >= 47:
        return "магнетит/сфалерит (серый)"
    return "лимонит/молибденит (тёмно-серый)"


def _otsu(vals: np.ndarray) -> int:
    hist = np.bincount(np.clip(np.rint(vals), 0, 255).astype(np.int64).ravel(), minlength=256).astype(np.float64)
    tot = hist.sum()
    i = np.arange(256)
    wB = np.cumsum(hist)
    sB = np.cumsum(i * hist)
    wF = tot - wB
    mB = np.divide(sB, wB, out=np.zeros(256), where=wB > 0)
    mF = np.divide(sB[-1] - sB, wF, out=np.zeros(256), where=wF > 0)
    v = np.where((wB > 0) & (wF > 0), wB * wF * (mB - mF) ** 2, -1)
    return int(np.argmax(v)) if v.max() > 0 else 0


def _box3(img: np.ndarray, r: int) -> np.ndarray:
    k = (2 * r + 1, 2 * r + 1)
    out = img
    for _ in range(3):
        out = cv2.blur(out, k, borderType=cv2.BORDER_REPLICATE)
    return out


def _gauss(img: np.ndarray, sigma: float) -> np.ndarray:
    r = max(1, math.ceil(sigma * 3))
    return cv2.GaussianBlur(img, (2 * r + 1, 2 * r + 1), sigmaX=sigma, sigmaY=sigma, borderType=cv2.BORDER_REPLICATE)


def count_core(rgb: np.ndarray, opt: dict, progress=None) -> dict:
    """rgb: uint8 H×W×3 (sRGB). opt: sens, umPerPx, minD, baseW, split.
    Возвращает {'grains': [...], 'comp': int32 H×W (-1 — фон), ...}."""
    post = progress or (lambda *_: None)
    h, w = rgb.shape[:2]
    n = w * h
    S = C_SENS[max(0, min(8, int(opt.get("sens", 4))))]
    sc = w / 1616
    um = opt.get("umPerPx") or None
    minD = opt.get("minD") or None
    minDpx = (minD / um if um else minD) if minD else max(2.5, max(8, w / 200) * S["md"])
    rgb = np.ascontiguousarray(rgb[..., :3], dtype=np.uint8)
    R8, G8, B8 = rgb[..., 0], rgb[..., 1], rgb[..., 2]

    post("Яркость и фон…", 8)
    Y = 0.2126 * _LIN[R8] + 0.7152 * _LIN[G8] + 0.0722 * _LIN[B8]
    L = (np.where(Y > 0.008856, 116 * np.cbrt(Y) - 16, 903.3 * Y) * 2.55).astype(np.float32)

    post("Порог яркости…", 22)
    Lb = _gauss(L, max(0.8, 1.0 * sc))
    thr = max(_otsu(Lb) * S["f"], S["fl"])
    br = max(4, round(18 * sc))
    bg = _box3(L, br)
    yCut = int(math.floor(h * 0.95))
    rows = np.arange(h)[:, None] < yCut
    d = Lb - bg
    mask = ((Lb > thr) | (d > S["cth"])) & rows

    post("Цветные зёрна…", 40)
    if S["chroma"]:
        cand = (~mask) & rows & (R8 >= 45) & (d > 3)
        if cand.any():
            lab = srgb_to_lab(rgb[cand])
            Lc, ac, bc = lab[:, 0], lab[:, 1], lab[:, 2]
            r8, g8, b8 = R8[cand].astype(np.float64), G8[cand].astype(np.float64), B8[cand].astype(np.float64)
            cch = np.hypot(ac, bc)
            warm = ((r8 + g8) / 2 - b8 >= 22) & (r8 >= 60) & (Lc >= 28) & (cch >= 13)
            with np.errstate(divide="ignore", invalid="ignore"):
                born = (ac >= 8) & (bc >= 9) & (Lc >= 22) & (ac / bc >= 0.5)
            add = np.zeros_like(mask)
            add[cand] = warm | born
            mask |= add
    green = (G8 >= 120) & (G8.astype(np.int16) - R8 >= 45) & (G8.astype(np.int16) - B8 >= 45)
    mask &= ~green  # зелёная линейка и подпись

    post("Склейка трещин…", 48)
    crR = max(1, round(2.2 * sc))
    ker = np.ones((2 * crR + 1, 2 * crR + 1), np.uint8)
    m8 = mask.astype(np.uint8)
    clo = cv2.erode(cv2.dilate(m8, ker), ker, borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
    mask |= clo & rows & (d > -2)

    post("Очистка маски…", 52)
    minA = math.pi * (minDpx / 2) ** 2
    nl, lab4, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=4)
    keep = stats[:, cv2.CC_STAT_AREA] >= minA
    keep[0] = False
    mask = keep[lab4]
    cross = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], np.uint8)
    er = cv2.erode(mask.astype(np.uint8), cross, borderType=cv2.BORDER_CONSTANT, borderValue=1)
    mask = cv2.dilate(er, cross).astype(bool)
    mask = ndi.binary_fill_holes(mask)

    post("Разделение касающихся зёрен…", 66)
    dist = ndi.distance_transform_edt(mask).astype(np.float32)
    ds = _gauss(dist, max(1.0, sc))
    hh = max(1.5, 0.35 * max(minDpx, w / 160)) * float(opt.get("split") or 1)
    q = np.rint(ds * 20).astype(np.int32)              # тот же шаг 1/20, что в интерфейсе
    q[~mask] = 0
    peaks = h_maxima(q, max(1, int(round(hh * 20)))).astype(bool) & mask
    markers, nm = ndi.label(peaks, structure=np.ones((3, 3)))
    cc, ncc = ndi.label(mask)                          # компонента без маркера получает маркер в своей вершине
    if ncc:
        has = np.zeros(ncc + 1, bool)
        has[cc[markers > 0]] = True
        miss = np.nonzero(~has[1:])[0] + 1
        if miss.size:
            pos = ndi.maximum_position(ds, cc, miss)
            for j, (yy, xx) in enumerate(pos):
                nm += 1
                markers[yy, xx] = nm
    wl = watershed(-ds, markers, mask=mask, connectivity=1) if nm else np.zeros((h, w), np.int32)

    post("Измерение зёрен…", 86)
    flat = wl.ravel()
    areas = np.bincount(flat, minlength=nm + 1)
    good = np.nonzero(areas >= minA)[0]
    good = good[good > 0]
    newid = np.full(nm + 1, -1, np.int64)
    newid[good] = np.arange(good.size)
    comp = newid[flat].astype(np.int32)
    G = good.size
    gp = comp >= 0
    idx = np.nonzero(gp)[0]
    gid = comp[idx]
    xs = (idx % w).astype(np.float64)
    ys = (idx // w).astype(np.float64)
    rgbf = rgb.reshape(-1, 3)
    labp = srgb_to_lab(rgbf[idx])
    Lp = labp[:, 0]

    def bc(wts=None, sel=None):
        if sel is None:
            return np.bincount(gid, weights=wts, minlength=G)
        return np.bincount(gid[sel], weights=None if wts is None else wts[sel], minlength=G)

    area = bc().astype(np.float64)
    area0 = area.copy()  # пикселей до уточнения границы (по ним считаются sY, sY2)
    mx = bc(Lp) / np.maximum(area, 1)
    sL, sa, sb = bc(Lp), bc(labp[:, 1]), bc(labp[:, 2])
    lr, lg, lb = _LIN[rgbf[idx, 0]], _LIN[rgbf[idx, 1]], _LIN[rgbf[idx, 2]]
    lY = 0.2126 * lr + 0.7152 * lg + 0.0722 * lb
    sY, sY2 = bc(lY), bc(lY * lY)
    sat = bc(sel=(rgbf[idx] >= 250).any(axis=1))
    hi = Lp >= mx[gid]
    cn = bc(sel=hi)
    cL, ca, cb = bc(Lp, hi), bc(labp[:, 1], hi), bc(labp[:, 2], hi)
    slr, slg, slb = bc(lr, hi), bc(lg, hi), bc(lb, hi)
    x0 = np.full(G, w, np.int64); np.minimum.at(x0, gid, xs.astype(np.int64))
    x1 = np.zeros(G, np.int64); np.maximum.at(x1, gid, xs.astype(np.int64))
    y0 = np.full(G, h, np.int64); np.minimum.at(y0, gid, ys.astype(np.int64))
    y1 = np.zeros(G, np.int64); np.maximum.at(y1, gid, ys.astype(np.int64))
    sx, sy = bc(xs), bc(ys)

    # Уточнение границы: край зерна — на половине перепада яркости (как в интерфейсе; фон L ≈ 0)
    bgL = 0.0 if (~gp).any() else 8.0
    Lt = np.where(cn >= 4, cL / np.maximum(cn, 1), sL / np.maximum(area, 1))
    cut = bgL + 0.5 * (Lt - bgL)
    trim = max(2.4, 2.6 * sc)
    distf = dist.ravel()
    rm = (distf[idx] <= trim) & (Lp < cut[gid]) & (area[gid] > 12)
    if rm.any():
        area -= np.bincount(gid[rm], minlength=G)
        sx -= np.bincount(gid[rm], weights=xs[rm], minlength=G)
        sy -= np.bincount(gid[rm], weights=ys[rm], minlength=G)
        comp[idx[rm]] = -1

    # Местный фон: кольцо 2–3 px снаружи (те же 8 смещений и тот же порядок)
    compi = comp.reshape(h, w)
    bgy, bgx = np.nonzero(compi < 0)
    bflat = bgy * w + bgx
    pr, pg, pb = _LIN[rgbf[bflat, 0]], _LIN[rgbf[bflat, 1]], _LIN[rgbf[bflat, 2]]
    rr = np.zeros(G); rgs = np.zeros(G); rbs = np.zeros(G); rn = np.zeros(G)
    last = np.full(bflat.size, -1, np.int64)
    for dx, dy in [(2, 0), (3, 0), (-2, 0), (-3, 0), (0, 2), (0, 3), (0, -2), (0, -3)]:
        xx, yy = bgx + dx, bgy + dy
        inb = (xx >= 0) & (yy >= 0) & (xx < w) & (yy < h)
        nid = np.full(bflat.size, -1, np.int64)
        nid[inb] = compi[yy[inb], xx[inb]]
        ok = (nid >= 0) & (nid != last)
        if ok.any():
            t = nid[ok]
            rr += np.bincount(t, weights=pr[ok], minlength=G)
            rgs += np.bincount(t, weights=pg[ok], minlength=G)
            rbs += np.bincount(t, weights=pb[ok], minlength=G)
            rn += np.bincount(t, minlength=G)
        last = np.where(ok, nid, last)
    samp = (bflat % 7) == 0
    bgLin = [float(pr[samp].mean()), float(pg[samp].mean()), float(pb[samp].mean())] if samp.any() else [0.004, 0.004, 0.004]

    upx = um * (opt.get("baseW", w) / w) if um else None
    grains = []
    for i in range(G):
        A = max(area[i], 1.0)
        if cn[i] >= 4:
            gL, ga, gb = cL[i] / cn[i], ca[i] / cn[i], cb[i] / cn[i]
        else:
            gL, ga, gb = sL[i] / A, sa[i] / A, sb[i] / A
        dpx = 2 * math.sqrt(A / math.pi)
        grains.append({
            "id": i, "area": int(area[i]), "sx": float(sx[i]), "sy": float(sy[i]),
            "x0": int(x0[i]), "y0": int(y0[i]), "x1": int(x1[i]), "y1": int(y1[i]),
            "L": float(gL), "a": float(ga), "b": float(gb), "mx": float(mx[i]), "Lt": float(Lt[i]), "cut": float(cut[i]),
            "cn": int(cn[i]), "cL": float(cL[i]), "ca": float(ca[i]), "cb": float(cb[i]),
            "lr": float(slr[i]), "lg": float(slg[i]), "lb": float(slb[i]),
            "sY": float(sY[i]), "sY2": float(sY2[i]), "nY": int(area0[i]),
            "sat": int(sat[i]), "rr": float(rr[i]), "rg": float(rgs[i]), "rb": float(rbs[i]), "rn": int(rn[i]),
            "cx": float(sx[i] / A), "cy": float(sy[i] / A), "dpx": dpx, "dum": dpx * upx if upx else None,
            "group": classify_lab(gL, ga, gb), "del": False,
        })
    return {"grains": grains, "comp": comp, "w": w, "h": h, "bgL": bgL, "bgLin": bgLin, "minDpx": minDpx,
            "upx": upx, "sel": -1, "sens": int(opt.get("sens", 4)), "thr": float(thr), "engine": "python"}
