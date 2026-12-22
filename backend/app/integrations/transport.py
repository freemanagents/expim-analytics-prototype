"""Имитация API площадок: ответы методов лежат в файлах mock_data/<сценарий>/<площадка>/.

Сценарий «base» — данные из ТЗ. Остальные сценарии переопределяют отдельные ответы
(например, «correction» — отчёт Wildberries с исправленной задним числом комиссией);
чего в сценарии нет, берётся из «base».
"""

import json
from pathlib import Path
from typing import Any

MOCK_DIR = Path(__file__).parent / "mock_data"
BASE_SCENARIO = "base"

# Метод API площадки → файл с его ответом.
ENDPOINT_FILES: dict[str, dict[str, str]] = {
    "ozon": {
        "/v3/posting/fbo/list": "posting_fbo_list.json",
        "/v1/returns/list": "returns_list.json",
        "/v1/finance/accrual/postings": "finance_accrual_postings.json",
    },
    "wb": {
        "/api/v1/supplier/sales": "supplier_sales.json",
        "/api/finance/v1/sales-reports/detailed": "sales_reports_detailed.json",
    },
}


def available_scenarios(mock_dir: Path = MOCK_DIR) -> list[str]:
    names = sorted(p.name for p in mock_dir.iterdir() if p.is_dir())
    return [BASE_SCENARIO] + [name for name in names if name != BASE_SCENARIO]


def load_scenario(source: str, scenario: str, mock_dir: Path = MOCK_DIR) -> dict[str, Any]:
    """Ответы всех методов площадки для сценария."""
    if scenario not in available_scenarios(mock_dir):
        raise ValueError(f"Неизвестный сценарий: {scenario}")
    responses = {}
    for endpoint, filename in ENDPOINT_FILES[source].items():
        path = mock_dir / scenario / source / filename
        if not path.exists():
            path = mock_dir / BASE_SCENARIO / source / filename
        try:
            responses[endpoint] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as err:
            raise ValueError(f"Не удалось прочитать {path.name}: {err}") from err
    return responses


class StaticTransport:
    """Отдаёт заранее подготовленные ответы.

    Первый запрос метода получает ответ целиком, повторный — None: так площадка
    сообщает, что страницы закончились (пустой массив у WB, код 204 у отчёта).
    """

    def __init__(self, responses: dict[str, Any]):
        self._responses = responses
        self._served: set[str] = set()

    def request(self, path: str, params: dict[str, Any] | None = None) -> Any:
        if path in self._served:
            return None
        self._served.add(path)
        return self._responses[path]
