"""Structured logs, metrics and traces, written as JSON lines.

Files: <dir>/logs/<service>.jsonl and <dir>/metrics/<service>.jsonl
"""

import json
import logging
import os
import sys
import uuid
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics import Counter, Histogram, MeterProvider
from opentelemetry.sdk.metrics.export import (
    AggregationTemporality,
    HistogramDataPoint,
    MetricExporter,
    MetricExportResult,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="milliseconds")


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        line = {
            "log_id": uuid.uuid4().hex,
            "timestamp": _iso(record.created),
            "severity": record.levelname,
            "service": self.service,
            "message": record.getMessage(),
        }
        span = trace.get_current_span().get_span_context()
        if span.is_valid:
            line["trace_id"] = trace.format_trace_id(span.trace_id)
            line["span_id"] = trace.format_span_id(span.span_id)
        line.update(getattr(record, "fields", {}))
        if record.exc_info:
            line["exception"] = _shorten_paths(self.formatException(record.exc_info))
        return json.dumps(line, default=str)


def _shorten_paths(traceback: str) -> str:
    """Make file paths relative: full ones can contain a user name, and logs go to a model."""
    for folder in (sys.prefix, sys.base_prefix, os.getcwd()):
        traceback = traceback.replace(folder + os.sep, "")
    return traceback


def _file_handler(path: Path) -> RotatingFileHandler:
    path.parent.mkdir(parents=True, exist_ok=True)
    return RotatingFileHandler(path, maxBytes=20_000_000, backupCount=2, encoding="utf-8")


class JsonlMetricExporter(MetricExporter):
    def __init__(self, service: str, path: Path):
        super().__init__(
            preferred_temporality={
                Counter: AggregationTemporality.DELTA,
                Histogram: AggregationTemporality.DELTA,
            }
        )
        self.service = service
        # A private logger gives us rotation; it does not reach the root handlers.
        self.out = logging.Logger(f"metrics.{service}")
        self.out.addHandler(_file_handler(path))

    def export(self, metrics_data, timeout_millis=10_000, **kwargs):
        for resource in metrics_data.resource_metrics:
            for scope in resource.scope_metrics:
                for metric in scope.metrics:
                    for point in metric.data.data_points:
                        self.out.info(json.dumps(self._line(metric, point)))
        return MetricExportResult.SUCCESS

    def _line(self, metric, point) -> dict:
        line = {
            "timestamp": _iso(point.time_unix_nano / 1e9),
            "service": self.service,
            "metric": metric.name,
            "unit": metric.unit,
            "attributes": dict(point.attributes or {}),
        }
        if isinstance(point, HistogramDataPoint):
            line |= {
                "count": point.count,
                "sum": point.sum,
                "max": point.max,
                "bounds": list(point.explicit_bounds),
                "bucket_counts": list(point.bucket_counts),
            }
        else:
            line["value"] = point.value
        return line

    def force_flush(self, timeout_millis=10_000):
        return True

    def shutdown(self, timeout_millis=30_000, **kwargs):
        for handler in self.out.handlers:
            handler.close()


def setup(service: str, directory: str, interval_s: float) -> MeterProvider:
    root = Path(directory)
    formatter = JsonFormatter(service)
    handlers = [
        logging.StreamHandler(sys.stdout),
        _file_handler(root / "logs" / f"{service}.jsonl"),
    ]
    for handler in handlers:
        handler.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=handlers, force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    resource = Resource.create({"service.name": service})
    trace.set_tracer_provider(TracerProvider(resource=resource))
    exporter = JsonlMetricExporter(service, root / "metrics" / f"{service}.jsonl")
    reader = PeriodicExportingMetricReader(exporter, export_interval_millis=interval_s * 1000)
    provider = MeterProvider(resource=resource, metric_readers=[reader])
    metrics.set_meter_provider(provider)
    return provider
