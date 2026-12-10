"""Журнал HTTP-запросов (access log): одна JSON-строка на запрос.

Пишутся requestId, метод, путь без query-строки, статус, время обработки и userId.
Заголовок Authorization, тело запроса, пароли и токены в журнал не попадают.
"""

import json
import logging
from time import perf_counter

from fastapi import FastAPI, Request

from flower_shop.request_context import request_id_var

logger = logging.getLogger("flower_shop.access")


def register_access_log(app: FastAPI) -> None:
    @app.middleware("http")
    async def access_log(request: Request, call_next):
        started = perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            actor = getattr(request.state, "actor", None)  # заполняет зависимость current_actor (ЛР9)
            user_id = getattr(actor, "user_id", None)
            logger.info(
                json.dumps(
                    {
                        "requestId": request_id_var.get(),
                        "method": request.method,
                        "path": request.url.path,
                        "status": status,
                        "latency_ms": round((perf_counter() - started) * 1000, 2),
                        "userId": str(user_id) if user_id else None,
                    },
                    ensure_ascii=False,
                )
            )
