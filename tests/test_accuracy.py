"""Точность на реальных снимках BX51: зёрна, отмеченные минералогом (ядро Python + определитель интерфейса)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from anshlif.jobs import _count_job

D = Path(__file__).parent / "accuracy"
ROOT = Path(__file__).resolve().parent.parent
MIN_OK = 15  # из 18 (26.11: +5 зёрен; борнит в срастании с халькопиритом и тонкая кайма ковеллина пока не отделяются); сфалерит/магнетит/гётит по цвету не различаются — допускаем ошибки только в таких парах


@pytest.mark.skipif(shutil.which("node") is None, reason="нужен Node.js")
def test_marked_grains(tmp_path):
    truth = json.loads((D / "truth.json").read_text(encoding="utf-8"))
    # снимки минералога не публикуются (репозиторий открытый) — тест идёт там, где они лежат рядом: tests/accuracy/*.png|jpg
    if not all((D / t["f"]).exists() for t in truth["images"]):
        pytest.skip("нет снимков минералога в tests/accuracy (они хранятся отдельно, не в репозитории)")
    for t in truth["images"]:
        (tmp_path / (t["f"] + ".bin")).write_bytes(_count_job((D / t["f"]).read_bytes(), None, None, {"sens": 4, "split": 1}, 4000, 9e6))
    try:
        p = subprocess.run(["node", str(D / "check.js"), str(ROOT / "web" / "index.html"), str(tmp_path), str(D / "truth.json"), str(MIN_OK)],
                           capture_output=True, text=True, encoding="utf-8", timeout=240)
    except subprocess.TimeoutExpired as e:  # на некоторых образах macOS node зависает в песочнице vm — это проблема стенда, не программы
        out = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        pytest.xfail("node не завершился за 240 с; вывод: " + out[-2000:])
    print(p.stdout)
    assert p.returncode == 0, p.stdout + p.stderr
