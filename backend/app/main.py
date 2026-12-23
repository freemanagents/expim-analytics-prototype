"""Точка входа: API и собранный интерфейс из одного процесса."""

from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from app import config
from app.api.routes import router
from app.db import connect, init_db
from app.services import seed
from app.services.operations import NotFoundError, OperationError


def create_app(db_path: Path | None = None, static_dir: Path | None = None) -> FastAPI:
    db_path = Path(db_path or config.DB_PATH)
    static_dir = Path(static_dir or config.STATIC_DIR)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Пустая (или созданная заново из-за новой версии схемы) база наполняется данными ТЗ.
        init_db(db_path)
        conn = connect(db_path)
        try:
            if conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
                seed.reset(conn)
        finally:
            conn.close()
        yield

    app = FastAPI(title="EXPIM · управленческая аналитика (прототип)", lifespan=lifespan)
    app.state.db_path = db_path

    @app.exception_handler(NotFoundError)
    async def not_found(_: Request, err: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(err)})

    @app.exception_handler(OperationError)
    async def operation_rejected(_: Request, err: OperationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(err)})

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, err: RequestValidationError) -> JSONResponse:
        # Ошибки проверки полей приводятся к тому же виду, что и отказы бизнес-логики:
        # одна строка в detail, которую интерфейс может показать как есть.
        parts = []
        for item in err.errors():
            field = ".".join(str(loc) for loc in item["loc"] if loc not in ("body", "query"))
            message = item["msg"].removeprefix("Value error, ")
            parts.append(f"{field}: {message}" if field else message)
        return JSONResponse(
            status_code=422, content={"detail": "Некорректные данные — " + "; ".join(parts)}
        )

    @app.middleware("http")
    async def block_cross_site_writes(request: Request, call_next):
        """Демо открыто без входа, но менять данные можно только с его же страницы:
        чужой сайт не сможет сбросить базу или добавить операции руками посетителя."""
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            fetch_site = request.headers.get("sec-fetch-site")
            origin = request.headers.get("origin")
            cross_site = fetch_site not in (None, "same-origin", "none") or (
                origin is not None and urlsplit(origin).netloc != request.headers.get("host")
            )
            if cross_site:
                return JSONResponse(
                    status_code=403, content={"detail": "Запрос с другого сайта отклонён"}
                )
        return await call_next(request)

    app.include_router(router)

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def frontend(path: str) -> FileResponse:
        """Статика интерфейса; любой другой путь вне /api — index.html (маршруты SPA)."""
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Метод API не найден")
        index = static_dir / "index.html"
        if not index.is_file():
            raise HTTPException(status_code=404, detail="Интерфейс не собран")
        try:
            candidate = (static_dir / path).resolve()
        except ValueError:
            # Нулевой байт в пути: такого файла быть не может.
            raise HTTPException(status_code=404, detail="Файл не найден") from None
        if path and candidate.is_file() and candidate.is_relative_to(static_dir.resolve()):
            # Имена файлов сборки содержат хеш содержимого — их можно кешировать надолго.
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else None
            return FileResponse(candidate, headers={"Cache-Control": cache} if cache else None)
        if path.startswith("assets/"):
            raise HTTPException(status_code=404, detail="Файл не найден")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
