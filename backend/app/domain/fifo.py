"""FIFO-движок: чистая функция без базы данных.

Вся история одного товара «проигрывается» заново от первой операции до последней.
Поэтому операция, добавленная задним числом, автоматически переоценивает более
поздние продажи — отдельной логики корректировок не нужно.

Суммы — целые копейки, даты — строки ISO (YYYY-MM-DD), они сравниваются как текст.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Lot:
    """Партия поступления — один слой FIFO."""

    id: int
    date: str
    quantity: int
    unit_cost: int


@dataclass(frozen=True)
class SaleOp:
    id: int
    date: str
    quantity: int


@dataclass(frozen=True)
class ReturnOp:
    id: int
    sale_id: int
    date: str
    quantity: int


@dataclass(frozen=True)
class Movement:
    """Движение себестоимости по партии.

    quantity > 0 — списание продажей, quantity < 0 — восстановление возвратом.
    Себестоимость продаж = сумма quantity * unit_cost.
    """

    lot_id: int
    sale_id: int
    return_id: int | None
    date: str
    quantity: int
    unit_cost: int


class InsufficientStock(Exception):
    """На дату продажи в партиях не хватает товара."""

    def __init__(self, sale_id: int, date: str, requested: int, available: int):
        self.sale_id = sale_id
        self.date = date
        self.requested = requested
        self.available = available
        super().__init__(
            f"Продажа {sale_id} от {date}: нужно {requested} шт., доступно {available} шт."
        )


class InvalidReturn(Exception):
    """Возврат не соответствует продаже: по дате, количеству или ссылке."""

    def __init__(self, return_id: int, reason: str):
        self.return_id = return_id
        self.reason = reason
        super().__init__(f"Возврат {return_id}: {reason}")


_SALE, _RETURN = 0, 1


def replay(lots: list[Lot], sales: list[SaleOp], returns: list[ReturnOp]) -> list[Movement]:
    """Проигрывает историю одного товара и возвращает движения себестоимости.

    Правила:
    - продажа берёт партии от старых к новым и только те, что поступили не позже её даты;
    - возврат восстанавливает партии в порядке, обратном списанию своей продажи;
    - внутри одного дня сначала идут продажи, затем возвраты.
    """
    ordered_lots = sorted(lots, key=lambda lot: (lot.date, lot.id))
    left = {lot.id: lot.quantity for lot in ordered_lots}
    sale_by_id = {sale.id: sale for sale in sales}
    # По каждой продаже — стек списаний [lot_id, quantity, unit_cost] за вычетом возвратов.
    consumed: dict[int, list[list[int]]] = {}
    movements: list[Movement] = []

    events = [(sale.date, _SALE, sale.id, sale) for sale in sales]
    events += [(ret.date, _RETURN, ret.id, ret) for ret in returns]
    events.sort(key=lambda event: event[:3])

    for _, kind, _, op in events:
        if kind == _SALE:
            _consume(op, ordered_lots, left, consumed, movements)
        else:
            _restore(op, sale_by_id, left, consumed, movements)
    return movements


def _consume(sale, ordered_lots, left, consumed, movements) -> None:
    eligible = [lot for lot in ordered_lots if lot.date <= sale.date and left[lot.id] > 0]
    available = sum(left[lot.id] for lot in eligible)
    if available < sale.quantity:
        raise InsufficientStock(sale.id, sale.date, sale.quantity, available)

    need = sale.quantity
    stack = consumed.setdefault(sale.id, [])
    for lot in eligible:
        if need == 0:
            break
        take = min(need, left[lot.id])
        left[lot.id] -= take
        need -= take
        stack.append([lot.id, take, lot.unit_cost])
        movements.append(Movement(lot.id, sale.id, None, sale.date, take, lot.unit_cost))


def _restore(ret, sale_by_id, left, consumed, movements) -> None:
    sale = sale_by_id.get(ret.sale_id)
    if sale is None:
        raise InvalidReturn(ret.id, "продажа не найдена")
    if ret.date < sale.date:
        raise InvalidReturn(ret.id, "дата возврата раньше даты продажи")

    stack = consumed.get(sale.id, [])
    not_returned = sum(entry[1] for entry in stack)
    if ret.quantity > not_returned:
        raise InvalidReturn(
            ret.id, f"возвращается {ret.quantity} шт., а не возвращено ещё {not_returned} шт."
        )

    need = ret.quantity
    while need > 0:
        entry = stack[-1]
        lot_id, quantity, unit_cost = entry
        give_back = min(need, quantity)
        entry[1] -= give_back
        if entry[1] == 0:
            stack.pop()
        left[lot_id] += give_back
        need -= give_back
        movements.append(Movement(lot_id, sale.id, ret.id, ret.date, -give_back, unit_cost))
