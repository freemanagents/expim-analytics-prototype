"""Подключение к SQLite и транзакции записи."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 1
SCHEMA_PATH = Path(__file__).parent / "schema.sql"
SQL_DIR = Path(__file__).parent / "sql"


def connect(path: str | Path) -> sqlite3.Connection:
    """Открывает соединение. Транзакциями управляет write_tx, а не модуль sqlite3."""
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def write_tx(conn: sqlite3.Connection) -> Iterator[None]:
    """Транзакция записи.

    Внешний вызов берёт блокировку записи сразу (BEGIN IMMEDIATE): проверка остатка и
    сама запись идут под одной блокировкой, две одновременные продажи не пройдут
    проверку обе. Вложенный вызов превращается в SAVEPOINT — так синхронизация
    откатывает одну неудачную запись, не теряя остальные.
    """
    if conn.in_transaction:
        conn.execute("SAVEPOINT nested")
        try:
            yield
        except BaseException:
            conn.execute("ROLLBACK TO nested")
            conn.execute("RELEASE nested")
            raise
        conn.execute("RELEASE nested")
        return

    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def _stored_version(path: Path) -> int | None:
    """Версия схемы в файле базы; None — файла нет или в нём нет нашей схемы.

    Ошибки чтения (файл занят, повреждён, сбой диска) не перехватываются: по ним нельзя
    судить о версии, а значит, нельзя и удалять файл. Приложение не запустится, данные
    останутся на месте.
    """
    if not path.exists():
        return None
    conn = sqlite3.connect(path)
    try:
        has_meta = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_meta'"
        ).fetchone()
        if has_meta is None:
            return None
        row = conn.execute("SELECT version FROM schema_meta").fetchone()
        return row[0] if row else None
    finally:
        conn.close()


def init_db(path: str | Path) -> bool:
    """Создаёт базу по schema.sql. Возвращает True, если база создана заново.

    Демо-данные одноразовые, поэтому миграций нет: при несовпадении версии схемы
    файл базы пересоздаётся. В рабочей системе здесь были бы версионированные миграции.
    """
    path = Path(path)
    if _stored_version(path) == SCHEMA_VERSION:
        return False

    for suffix in ("", "-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(path)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO schema_meta (version) VALUES (?)", (SCHEMA_VERSION,))
        conn.commit()
    finally:
        conn.close()
    return True


def load_sql(name: str) -> str:
    return (SQL_DIR / name).read_text(encoding="utf-8")
