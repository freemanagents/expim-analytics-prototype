"""Ручные операции: поступление, продажа, возврат, удаление.

Каждая операция выполняется в одной транзакции записи вместе с пересчётом FIFO.
Если пересчёт показывает нехватку остатка, транзакция откатывается целиком.
"""

import sqlite3

from app.db import write_tx
from app.domain.fifo import InsufficientStock, InvalidReturn
from app.services.recalc import recalc_product

DEFAULT_WAREHOUSE_ID = 1


class OperationError(Exception):
    """Операция отклонена. Текст сообщения показывается пользователю."""


class NotFoundError(OperationError):
    """Операции с таким идентификатором нет."""


def format_date(iso_date: str) -> str:
    year, month, day = iso_date.split("-")
    return f"{day}.{month}.{year}"


def describe_shortage(err: InsufficientStock, new_sale_id: int | None = None) -> str:
    if err.sale_id == new_sale_id:
        return (
            f"Недостаточно остатка: на {format_date(err.date)} доступно {err.available} шт., "
            f"а продаётся {err.requested} шт."
        )
    return (
        f"Операция оставит без товара продажу от {format_date(err.date)}: "
        f"ей нужно {err.requested} шт., а останется {err.available} шт."
    )


def _require(conn: sqlite3.Connection, table: str, row_id: int, what: str) -> sqlite3.Row:
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"{what} не найдена")
    return row


def _resolve_product(
    conn: sqlite3.Connection, product_id: int | None, new_product_name: str | None
) -> int:
    if product_id is not None:
        if conn.execute("SELECT 1 FROM products WHERE id = ?", (product_id,)).fetchone() is None:
            raise OperationError("Товар не найден")
        return product_id

    name = " ".join((new_product_name or "").split())
    if not name:
        raise OperationError("Укажите товар")
    # SQLite не умеет сравнивать кириллицу без учёта регистра, поэтому сравниваем в Python.
    for row in conn.execute("SELECT id, name FROM products"):
        if row["name"].casefold() == name.casefold():
            return row["id"]

    cursor = conn.execute("INSERT INTO products (sku, name) VALUES (?, ?)", (f"NEW-{name}", name))
    conn.execute(
        "UPDATE products SET sku = ? WHERE id = ?",
        (f"SKU-{cursor.lastrowid:04d}", cursor.lastrowid),
    )
    return cursor.lastrowid


def add_purchase(
    conn: sqlite3.Connection,
    *,
    date: str,
    quantity: int,
    unit_cost: int,
    product_id: int | None = None,
    new_product_name: str | None = None,
    source: str = "manual",
    external_id: str | None = None,
) -> int:
    with write_tx(conn):
        product_id = _resolve_product(conn, product_id, new_product_name)
        cursor = conn.execute(
            """
            INSERT INTO purchase_lots
                (product_id, warehouse_id, purchased_at, quantity, unit_cost, source, external_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (product_id, DEFAULT_WAREHOUSE_ID, date, quantity, unit_cost, source, external_id),
        )
        # Поступление задним числом меняет себестоимость уже проведённых продаж.
        recalc_product(conn, product_id)
        return cursor.lastrowid


def add_sale(
    conn: sqlite3.Connection,
    *,
    date: str,
    product_id: int,
    marketplace_id: int,
    quantity: int,
    unit_price: int,
    expenses: dict[str, int] | None = None,
) -> int:
    with write_tx(conn):
        _resolve_product(conn, product_id, None)
        if (
            conn.execute("SELECT 1 FROM marketplaces WHERE id = ?", (marketplace_id,)).fetchone()
            is None
        ):
            raise OperationError("Площадка не найдена")

        expense_types = {
            row["code"]
            for row in conn.execute("SELECT code FROM finance_op_types WHERE kind = 'expense'")
        }
        expenses = {code: amount for code, amount in (expenses or {}).items() if amount}
        unknown = set(expenses) - expense_types
        if unknown:
            raise OperationError(f"Неизвестный вид расхода: {', '.join(sorted(unknown))}")

        cursor = conn.execute(
            """
            INSERT INTO sales (product_id, marketplace_id, sold_at, quantity, unit_price)
            VALUES (?, ?, ?, ?, ?)
            """,
            (product_id, marketplace_id, date, quantity, unit_price),
        )
        sale_id = cursor.lastrowid
        # По условию ТЗ расходы относятся к продаже, поэтому датируются её днём.
        conn.executemany(
            """
            INSERT INTO finance_operations
                (op_type, amount, occurred_at, marketplace_id, product_id, sale_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (code, amount, date, marketplace_id, product_id, sale_id)
                for code, amount in expenses.items()
            ],
        )
        try:
            recalc_product(conn, product_id)
        except InsufficientStock as err:
            raise OperationError(describe_shortage(err, sale_id)) from err
        return sale_id


def add_return(conn: sqlite3.Connection, *, sale_id: int, date: str, quantity: int) -> int:
    with write_tx(conn):
        sale = conn.execute(
            "SELECT * FROM sales WHERE id = ? AND status = 'active'", (sale_id,)
        ).fetchone()
        if sale is None:
            raise NotFoundError("Продажа не найдена")
        cursor = conn.execute(
            "INSERT INTO returns (sale_id, returned_at, quantity) VALUES (?, ?, ?)",
            (sale_id, date, quantity),
        )
        try:
            recalc_product(conn, sale["product_id"])
        except InvalidReturn as err:
            raise OperationError(f"Возврат невозможен: {err.reason}") from err
        return cursor.lastrowid


def delete_purchase(conn: sqlite3.Connection, lot_id: int) -> None:
    with write_tx(conn):
        lot = _require(conn, "purchase_lots", lot_id, "Партия")
        # Движения удаляются каскадом и тут же пересобираются. Если остальных партий
        # хватает на все продажи, себестоимость просто пересчитывается; если нет —
        # удаление отклоняется.
        conn.execute("DELETE FROM purchase_lots WHERE id = ?", (lot_id,))
        try:
            recalc_product(conn, lot["product_id"])
        except InsufficientStock as err:
            raise OperationError(
                "Партию нельзя удалить: без неё не хватит товара для продаж. "
                + describe_shortage(err)
            ) from err


def delete_sale(conn: sqlite3.Connection, sale_id: int) -> None:
    with write_tx(conn):
        sale = _require(conn, "sales", sale_id, "Продажа")
        # Возвраты, расходы и движения этой продажи удаляются каскадом.
        conn.execute("DELETE FROM sales WHERE id = ?", (sale_id,))
        recalc_product(conn, sale["product_id"])


def delete_return(conn: sqlite3.Connection, return_id: int) -> None:
    with write_tx(conn):
        ret = _require(conn, "returns", return_id, "Запись о возврате")
        sale = _require(conn, "sales", ret["sale_id"], "Продажа")
        conn.execute("DELETE FROM returns WHERE id = ?", (return_id,))
        try:
            recalc_product(conn, sale["product_id"])
        except InsufficientStock as err:
            raise OperationError(
                "Возврат нельзя удалить: возвращённый товар уже продан снова. "
                + describe_shortage(err)
            ) from err
