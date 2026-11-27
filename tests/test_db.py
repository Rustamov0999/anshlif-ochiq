import json
import sqlite3

from anshlif.db import Store


def test_docs_roundtrip(tmp_path):
    s = Store(tmp_path / "a.db", backups=tmp_path / "backups")
    s.put("refs", "r1", {"m": "пирит", "b": 0.8})
    s.put("refs", "r1", {"m": "галенит", "b": 0.8})
    assert s.get("refs", "r1")["m"] == "галенит"
    assert [d["id"] for d in s.list("refs")] == ["r1"]
    s.delete("refs", "r1")
    assert s.list("refs") == []
    assert list((tmp_path / "backups").glob("anshlif-*.db"))


def test_library_seed_edit_reset(tmp_path):
    s = Store(tmp_path / "a.db")
    lib = s.library()
    assert len(lib["minerals"]) >= 14 and lib["minerals"][0]["k"] == "пирит"
    s.update_mineral("магнетит", {"density": 5.18, "B": 0.4, "evil": 1})
    m = next(x for x in s.library()["minerals"] if x["k"] == "магнетит")
    assert m["density"] == 5.18 and m["user_modified"] and "evil" not in m
    s.close()
    s2 = Store(tmp_path / "a.db")  # перезапуск: правка пользователя сохраняется
    assert next(x for x in s2.library()["minerals"] if x["k"] == "магнетит")["density"] == 5.18
    s2.reset_library()
    assert next(x for x in s2.library()["minerals"] if x["k"] == "магнетит")["density"] == 5.2


def test_bad_value_rejected(tmp_path):
    s = Store(tmp_path / "a.db")
    try:
        s.update_mineral("пирит", {"density": -3})
        raise AssertionError("должна быть ошибка")
    except ValueError:
        pass


def test_corrupted_file_recovers(tmp_path):
    p = tmp_path / "a.db"
    s = Store(p, backups=tmp_path / "backups")
    s.put("samples", "x", {"name": "Z-14"})
    s.close()
    p.write_bytes(b"this is not a database" * 100)
    s2 = Store(p, backups=tmp_path / "backups")
    assert s2.library()["minerals"]  # база снова работает
    assert list(tmp_path.glob("a.broken-*.db"))
