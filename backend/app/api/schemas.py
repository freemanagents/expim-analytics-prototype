"""Входные данные API. Деньги — целые копейки, даты — ISO (ГГГГ-ММ-ДД)."""

import datetime as dt

from pydantic import BaseModel, Field, model_validator

MIN_DATE = dt.date(2000, 1, 1)
MAX_DATE = dt.date(2100, 12, 31)
MAX_QUANTITY = 1_000_000
MAX_MONEY = 100_000_000_00  # 100 млн ₽ в копейках — цена единицы или сумма расхода
# Предел суммы одной операции. Вместе с пределом числа операций гарантирует, что итоги
# не переполнят 64-битное целое в SQLite и останутся точными числами в браузере (< 2^53).
MAX_TOTAL = 1_000_000_000_00  # 1 млрд ₽ в копейках
TOTAL_TOO_BIG = "сумма операции больше 1 млрд ₽"

Quantity = Field(ge=1, le=MAX_QUANTITY)
Money = Field(ge=0, le=MAX_MONEY)
OperationDate = Field(ge=MIN_DATE, le=MAX_DATE)


class PurchaseIn(BaseModel):
    date: dt.date = OperationDate
    quantity: int = Quantity
    unit_cost: int = Money
    product_id: int | None = None
    new_product_name: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def _one_product_source(self) -> "PurchaseIn":
        has_new = bool((self.new_product_name or "").strip())
        if (self.product_id is None) == (not has_new):
            raise ValueError("укажите существующий товар или название нового — что-то одно")
        if self.quantity * self.unit_cost > MAX_TOTAL:
            raise ValueError(TOTAL_TOO_BIG)
        return self


class SaleIn(BaseModel):
    date: dt.date = OperationDate
    product_id: int
    marketplace_id: int
    quantity: int = Quantity
    unit_price: int = Money
    # Вид расхода → сумма за всю продажу.
    expenses: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _expenses_in_range(self) -> "SaleIn":
        if any(not 0 <= amount <= MAX_MONEY for amount in self.expenses.values()):
            raise ValueError("сумма расхода вне допустимых границ")
        if self.quantity * self.unit_price > MAX_TOTAL:
            raise ValueError(TOTAL_TOO_BIG)
        return self


class ReturnIn(BaseModel):
    sale_id: int
    date: dt.date = OperationDate
    quantity: int = Quantity
