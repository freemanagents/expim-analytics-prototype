"""Пересчёт себестоимости товара: история из базы → FIFO-движок → таблица движений."""

import sqlite3

from app.domain.fifo import Lot, ReturnOp, SaleOp, replay


def recalc_product(conn: sqlite3.Connection, product_id: int) -> None:
    """Полностью пересобирает cost_movements одного товара.

    Вызывается внутри транзакции записи после любого изменения операций товара.
    Ошибки движка (InsufficientStock, InvalidReturn) пробрасываются наружу — вызывающий
    код откатывает транзакцию.
    """
    lots = [
        Lot(row["id"], row["purchased_at"], row["quantity"], row["unit_cost"])
        for row in conn.execute(
            "SELECT id, purchased_at, quantity, unit_cost FROM purchase_lots WHERE product_id = ?",
            (product_id,),
        )
    ]
    sales = [
        SaleOp(row["id"], row["sold_at"], row["quantity"])
        for row in conn.execute(
            "SELECT id, sold_at, quantity FROM sales WHERE product_id = ? AND status = 'active'",
            (product_id,),
        )
    ]
    returns = [
        ReturnOp(row["id"], row["sale_id"], row["returned_at"], row["quantity"])
        for row in conn.execute(
            """
            SELECT r.id, r.sale_id, r.returned_at, r.quantity
            FROM returns r
            JOIN sales s ON s.id = r.sale_id
            WHERE s.product_id = ? AND s.status = 'active' AND r.status = 'active'
            """,
            (product_id,),
        )
    ]

    movements = replay(lots, sales, returns)

    conn.execute(
        "DELETE FROM cost_movements WHERE sale_id IN (SELECT id FROM sales WHERE product_id = ?)",
        (product_id,),
    )
    conn.executemany(
        """
        INSERT INTO cost_movements (lot_id, sale_id, return_id, moved_at, quantity, unit_cost)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [(m.lot_id, m.sale_id, m.return_id, m.date, m.quantity, m.unit_cost) for m in movements],
    )
