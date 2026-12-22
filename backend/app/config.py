"""Настройки запуска. Значения по умолчанию подходят для локальной разработки."""

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent

# Файл базы SQLite. В контейнере указывает на подключённый том.
DB_PATH = Path(os.environ.get("EXPIM_DB_PATH", BACKEND_DIR / "data" / "app.db"))

# Собранный интерфейс. Если папки нет (разработка: фронт отдаёт Vite), работает только API.
STATIC_DIR = Path(os.environ.get("EXPIM_STATIC_DIR", BACKEND_DIR.parent / "frontend" / "dist"))

# Демо открыто без входа, поэтому объём данных ограничен: операции вместе с товарами
# и число запусков синхронизации (каждый запуск оставляет строку в журнале).
MAX_OPERATIONS = 5000
MAX_SYNC_RUNS = 200
