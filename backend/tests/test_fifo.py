"""Тесты FIFO-движка на данных из ТЗ. Суммы — в копейках."""

import pytest

from app.domain.fifo import (
    InsufficientStock,
    InvalidReturn,
    Lot,
    ReturnOp,
    SaleOp,
    replay,
)

RUB = 100

# Поступления из ТЗ: товар А — партии 1 и 2, товар Б — партия 3.
LOTS_A = [
    Lot(id=1, date="2026-12-01", quantity=1, unit_cost=800 * RUB),
    Lot(id=2, date="2026-12-03", quantity=3, unit_cost=1000 * RUB),
]
LOTS_B = [Lot(id=3, date="2026-12-04", quantity=5, unit_cost=600 * RUB)]

# Продажи из ТЗ.
SALES_A = [
    SaleOp(id=1, date="2026-12-05", quantity=2),  # Ozon
    SaleOp(id=2, date="2026-12-06", quantity=1),  # WB
]
SALES_B = [SaleOp(id=3, date="2026-12-07", quantity=2)]  # Ozon


def cost_of_sale(movements, sale_id):
    return sum(m.quantity * m.unit_cost for m in movements if m.sale_id == sale_id)


def remaining(lots, movements):
    left = {lot.id: lot.quantity for lot in lots}
    for m in movements:
        left[m.lot_id] -= m.quantity
    return left


def test_sale_takes_oldest_lots_first():
    movements = replay(LOTS_A, SALES_A, [])

    assert cost_of_sale(movements, 1) == (800 + 1000) * RUB
    assert cost_of_sale(movements, 2) == 1000 * RUB


def test_single_lot_product_cost():
    movements = replay(LOTS_B, SALES_B, [])

    assert cost_of_sale(movements, 3) == 1200 * RUB


def test_remaining_stock_after_tz_sales():
    assert remaining(LOTS_A, replay(LOTS_A, SALES_A, [])) == {1: 0, 2: 1}
    assert remaining(LOTS_B, replay(LOTS_B, SALES_B, [])) == {3: 3}


def test_backdated_purchase_reprices_later_sales():
    early_lot = Lot(id=4, date="2026-11-30", quantity=1, unit_cost=500 * RUB)

    movements = replay([*LOTS_A, early_lot], SALES_A, [])

    assert cost_of_sale(movements, 1) == (500 + 800) * RUB
    assert cost_of_sale(movements, 2) == 1000 * RUB
    assert remaining([*LOTS_A, early_lot], movements) == {4: 0, 1: 0, 2: 2}


def test_sale_above_stock_is_rejected():
    oversell = SaleOp(id=9, date="2026-12-08", quantity=4)

    with pytest.raises(InsufficientStock) as err:
        replay(LOTS_B, [*SALES_B, oversell], [])

    assert err.value.sale_id == 9
    assert err.value.requested == 4
    assert err.value.available == 3


def test_sale_cannot_use_lot_purchased_later():
    too_early = SaleOp(id=9, date="2026-12-02", quantity=2)

    with pytest.raises(InsufficientStock) as err:
        replay(LOTS_A, [too_early], [])

    assert err.value.available == 1


def test_backdated_sale_shifts_later_sales_to_newer_lots():
    backdated = SaleOp(id=9, date="2026-12-02", quantity=1)

    movements = replay(LOTS_A, [*SALES_A, backdated], [])

    assert cost_of_sale(movements, 9) == 800 * RUB
    assert cost_of_sale(movements, 1) == 2000 * RUB
    assert cost_of_sale(movements, 2) == 1000 * RUB
    assert remaining(LOTS_A, movements) == {1: 0, 2: 0}


def test_backdated_sale_that_starves_later_sale_is_rejected():
    backdated = SaleOp(id=9, date="2026-12-04", quantity=2)

    with pytest.raises(InsufficientStock) as err:
        replay(LOTS_A, [*SALES_A, backdated], [])

    assert err.value.sale_id == 2


def test_return_restores_most_recently_consumed_lot():
    ret = ReturnOp(id=1, sale_id=1, date="2026-12-08", quantity=1)

    movements = replay(LOTS_A, SALES_A, [ret])

    restored = [m for m in movements if m.return_id == 1]
    assert [(m.lot_id, m.quantity, m.unit_cost) for m in restored] == [(2, -1, 1000 * RUB)]
    assert cost_of_sale(movements, 1) == 800 * RUB
    assert remaining(LOTS_A, movements) == {1: 0, 2: 2}


def test_full_return_restores_both_lots():
    ret = ReturnOp(id=1, sale_id=1, date="2026-12-08", quantity=2)

    movements = replay(LOTS_A, SALES_A, [ret])

    assert cost_of_sale(movements, 1) == 0
    assert remaining(LOTS_A, movements) == {1: 1, 2: 2}


def test_returned_units_are_sold_again_at_original_cost():
    ret = ReturnOp(id=1, sale_id=1, date="2026-12-08", quantity=2)
    later = SaleOp(id=9, date="2026-12-09", quantity=1)

    movements = replay(LOTS_A, [*SALES_A, later], [ret])

    assert cost_of_sale(movements, 9) == 800 * RUB


def test_return_dated_after_a_later_sale_does_not_feed_it():
    ret = ReturnOp(id=1, sale_id=1, date="2026-12-10", quantity=2)
    later = SaleOp(id=9, date="2026-12-09", quantity=1)

    movements = replay(LOTS_A, [*SALES_A, later], [ret])

    assert cost_of_sale(movements, 9) == 1000 * RUB


def test_return_above_sold_quantity_is_rejected():
    ret = ReturnOp(id=1, sale_id=2, date="2026-12-08", quantity=2)

    with pytest.raises(InvalidReturn):
        replay(LOTS_A, SALES_A, [ret])


def test_second_return_cannot_exceed_what_is_left():
    first = ReturnOp(id=1, sale_id=1, date="2026-12-08", quantity=1)
    second = ReturnOp(id=2, sale_id=1, date="2026-12-09", quantity=2)

    with pytest.raises(InvalidReturn):
        replay(LOTS_A, SALES_A, [first, second])


def test_return_before_its_sale_is_rejected():
    ret = ReturnOp(id=1, sale_id=1, date="2026-12-04", quantity=1)

    with pytest.raises(InvalidReturn):
        replay(LOTS_A, SALES_A, [ret])


def test_return_of_unknown_sale_is_rejected():
    ret = ReturnOp(id=1, sale_id=404, date="2026-12-08", quantity=1)

    with pytest.raises(InvalidReturn):
        replay(LOTS_A, SALES_A, [ret])


def test_movements_carry_operation_dates():
    ret = ReturnOp(id=1, sale_id=1, date="2026-12-08", quantity=1)

    movements = replay(LOTS_A, SALES_A, [ret])

    assert {m.date for m in movements if m.sale_id == 1 and m.return_id is None} == {"2026-12-05"}
    assert {m.date for m in movements if m.return_id == 1} == {"2026-12-08"}
