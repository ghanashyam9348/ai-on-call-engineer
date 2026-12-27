"""What every service shares: database pool, request telemetry, health and fault switches."""

import logging
import threading
import time
from collections.abc import Callable
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass

import psutil
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from opentelemetry import metrics
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.metrics import Observation
from psycopg.errors import LockNotAvailable
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import BaseModel

from demo_app.settings import Settings

log = logging.getLogger("app")
LATENCY_BOUNDS = [0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 10]


class Database:
    def __init__(self, settings: Settings):
        self.pool = ConnectionPool(
            settings.database_url,
            min_size=1,
            max_size=settings.db_pool_size,
            timeout=settings.db_pool_timeout_s,
            kwargs={
                "row_factory": dict_row,
                "options": f"-c lock_timeout={settings.db_lock_timeout_ms}",
            },
            open=False,
        )
        self.return_connections = True
        self._unreturned = []

    @contextmanager
    def connection(self):
        conn = self.pool.getconn()
        try:
            with conn.transaction():
                yield conn
        finally:
            if self.return_connections:
                self.pool.putconn(conn)
            else:
                self._unreturned.append(conn)

    def stop_returning(self):
        self.return_connections = False

    def return_all(self):
        self.return_connections = True
        while self._unreturned:
            self.pool.putconn(self._unreturned.pop())


@dataclass
class Fault:
    on: Callable[[], None]
    off: Callable[[], None]
    enabled: bool = False


class Switch(BaseModel):
    enabled: bool


def memory_mb() -> float:
    return psutil.Process().memory_info().rss / 1_000_000


def create_app(
    service: str,
    settings: Settings,
    db: Database,
    schema: str,
    faults: dict[str, Fault],
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.pool.open(wait=True, timeout=30)
        with db.connection() as conn:
            conn.execute(schema)
        log.info("service started")
        yield
        for fault in faults.values():
            if fault.enabled:
                fault.off()
        db.pool.close()

    app = FastAPI(title=service, lifespan=lifespan)
    _add_metrics(db)
    _add_request_telemetry(app, settings)
    if settings.faults_enabled:
        _add_fault_switches(app, faults)

    @app.get("/health")
    def health():
        if memory_mb() > settings.memory_limit_mb:
            return JSONResponse({"status": "over memory limit"}, 503)
        return {"status": "ok"}

    FastAPIInstrumentor.instrument_app(app, excluded_urls="health,_faults")
    return app


def _add_metrics(db: Database):
    meter = metrics.get_meter("demo_app")

    def pool_connections(_options):
        stats = db.pool.get_stats()
        size, idle = stats.get("pool_size", 0), stats.get("pool_available", 0)
        yield Observation(size - idle, {"state": "used"})
        yield Observation(idle, {"state": "idle"})

    meter.create_observable_gauge("db.client.connection.count", [pool_connections])
    meter.create_observable_gauge(
        "db.client.connection.max", [lambda _: [Observation(db.pool.max_size)]]
    )
    meter.create_observable_gauge(
        "db.client.connection.pending_requests",
        [lambda _: [Observation(db.pool.get_stats().get("requests_waiting", 0))]],
    )
    meter.create_observable_gauge(
        "process.memory.usage", [lambda _: [Observation(memory_mb())]], unit="MB"
    )


def _add_request_telemetry(app: FastAPI, settings: Settings):
    duration = metrics.get_meter("demo_app").create_histogram(
        "http.server.request.duration",
        unit="s",
        explicit_bucket_boundaries_advisory=LATENCY_BOUNDS,
    )

    @app.middleware("http")
    async def record(request: Request, call_next):
        if request.url.path == "/health" or request.url.path.startswith("/_faults"):
            return await call_next(request)
        start = time.perf_counter()
        response = await _handle(request, call_next, settings.memory_limit_mb)
        elapsed = time.perf_counter() - start
        route = getattr(request.scope.get("route"), "path", "unmatched")
        duration.record(
            elapsed,
            {
                "http.request.method": request.method,
                "http.route": route,
                "http.response.status_code": response.status_code,
            },
        )
        log.log(
            logging.WARNING if response.status_code >= 500 else logging.INFO,
            "request completed",
            extra={
                "fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": round(elapsed * 1000, 1),
                }
            },
        )
        return response


async def _handle(request: Request, call_next, memory_limit_mb: int):
    used = memory_mb()
    if used > memory_limit_mb:
        log.error(
            "memory usage above limit, rejecting request",
            extra={"fields": {"memory_mb": round(used), "memory_limit_mb": memory_limit_mb}},
        )
        return JSONResponse({"detail": "service overloaded"}, 503)
    try:
        return await call_next(request)
    except PoolTimeout:
        log.exception("could not get a database connection from the pool")
        return JSONResponse({"detail": "database unavailable"}, 503)
    except LockNotAvailable:
        log.exception("database lock wait timed out")
        return JSONResponse({"detail": "database busy"}, 503)
    except Exception:
        log.exception("unhandled error")
        return JSONResponse({"detail": "internal error"}, 500)


def _add_fault_switches(app: FastAPI, faults: dict[str, Fault]):
    lock = threading.Lock()

    @app.get("/_faults")
    def list_faults():
        return {name: fault.enabled for name, fault in faults.items()}

    @app.put("/_faults/{name}")
    def switch_fault(name: str, body: Switch):
        if name not in faults:
            raise HTTPException(404, f"unknown fault; this service has {sorted(faults)}")
        fault = faults[name]
        with lock:
            if fault.enabled != body.enabled:
                (fault.on if body.enabled else fault.off)()
                fault.enabled = body.enabled
        return {name: fault.enabled}
