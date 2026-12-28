import logging
import re
import sys
import time
import uuid

import structlog
from fastapi import Request
from prometheus_client import Counter, Histogram

CORRELATION_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
HTTP_REQUESTS = Counter("sirius_http_requests_total", "HTTP requests", ["method", "path", "status"])
HTTP_DURATION = Histogram("sirius_http_request_duration_seconds", "HTTP request duration", ["method", "path"])


def configure_logging() -> None:
    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
    ]
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(structlog.stdlib.ProcessorFormatter(
        processor=structlog.processors.JSONRenderer(ensure_ascii=False),
        foreign_pre_chain=shared_processors,
    ))
    logging.basicConfig(handlers=[handler], level=logging.INFO, force=True)
    for name in ("app.http", "app.modules.orders.router"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    structlog.configure(
        processors=[
            *shared_processors,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )


async def correlation_id_middleware(request: Request, call_next):
    incoming = request.headers.get("X-Correlation-ID", "")
    correlation_id = incoming if CORRELATION_ID_PATTERN.fullmatch(incoming) else str(uuid.uuid4())
    request.state.correlation_id = correlation_id
    structlog.contextvars.bind_contextvars(correlation_id=correlation_id)
    started = time.perf_counter()
    try:
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = correlation_id
        route = request.scope.get("route")
        metric_path = getattr(route, "path", request.url.path)
        HTTP_REQUESTS.labels(request.method, metric_path, str(response.status_code)).inc()
        HTTP_DURATION.labels(request.method, metric_path).observe(
            time.perf_counter() - started
        )
        structlog.get_logger("app.http").info(
            "http_request",
            method=request.method,
            path=metric_path,
            status_code=response.status_code,
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )
        return response
    finally:
        structlog.contextvars.clear_contextvars()
