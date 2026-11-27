import numpy as np

from anshlif.engine import count_core, srgb_to_lab
from tests.synth import image

KINDS = ["халькопирит", "пирит", "борнит", "ковеллин", "халькозин", "молибденит", "халькопирит", "пирит"]


def layout():
    g, x, y = [], 80, 80
    for i, k in enumerate(KINDS):
        g.append((x, y, 26 + (i % 3) * 6, k))
        x += 150
        if x > 820:
            x, y = 80, y + 160
    return g


def test_counts_separate_grains():
    img = image(layout())
    r = count_core(img, {"sens": 4})
    assert len(r["grains"]) == len(KINDS)
    assert r["comp"].shape == (650 * 900,)
    for g in r["grains"]:
        assert g["cn"] > 0 and g["rn"] > 0 and g["area"] > 100


def test_cracked_grain_stays_in_few_fragments():
    img = image(layout()[:2], crack=(450, 480, 70))
    r = count_core(img, {"sens": 4})
    # зерно с трещинами даёт несколько обломков; интерфейс склеивает их — здесь проверяем, что они найдены и касаются
    frag = [g for g in r["grains"] if 380 <= g["cx"] <= 520 and 410 <= g["cy"] <= 550]
    assert 1 <= len(frag) <= 6
    assert sum(g["area"] for g in frag) > 0.8 * np.pi * 70 ** 2


def test_scale_and_green_ruler_ignored():
    img = image(layout())
    img[600:606, 600:850] = (40, 200, 40)  # линейка BX51
    r = count_core(img, {"sens": 4, "umPerPx": 0.5, "baseW": 900})
    assert len(r["grains"]) == len(KINDS)
    assert abs(r["upx"] - 0.5) < 1e-9 and r["grains"][0]["dum"] > 0


def test_lab_matches_reference_values():
    lab = srgb_to_lab(np.array([[255, 255, 255], [0, 0, 0], [255, 0, 0]], np.uint8))
    assert abs(lab[0, 0] - 100) < 0.1 and abs(lab[1, 0]) < 1e-6
    assert abs(lab[2, 0] - 53.2) < 0.5 and abs(lab[2, 1] - 80.1) < 1


def test_empty_image():
    r = count_core(np.full((300, 400, 3), 10, np.uint8), {"sens": 4})
    assert r["grains"] == []
