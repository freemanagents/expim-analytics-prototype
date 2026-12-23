"""Создание базы: когда файл пересоздаётся, а когда его трогать нельзя."""

import sqlite3

import pytest

from app.db import SCHEMA_VERSION, connect, init_db


def test_new_database_is_created_once(tmp_path):
    path = tmp_path / "app.db"

    assert init_db(path) is True
    assert init_db(path) is False


def test_database_of_another_schema_version_is_recreated(tmp_path):
    path = tmp_path / "app.db"
    init_db(path)
    conn = connect(path)
    conn.execute("INSERT INTO products (sku, name) VALUES ('X', 'Старый товар')")
    conn.execute("UPDATE schema_meta SET version = ?", (SCHEMA_VERSION + 1,))
    conn.close()

    assert init_db(path) is True
    conn = connect(path)
    assert conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0
    conn.close()


def test_unreadable_database_file_is_left_untouched(tmp_path):
    # Ошибка чтения — не повод стирать данные: файл может быть занят или повреждён,
    # и решать, что с ним делать, должен человек.
    path = tmp_path / "app.db"
    garbage = b"this is not an sqlite file" * 64
    path.write_bytes(garbage)

    with pytest.raises(sqlite3.DatabaseError):
        init_db(path)

    assert path.read_bytes() == garbage
