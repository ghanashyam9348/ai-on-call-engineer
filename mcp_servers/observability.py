"""Read-only MCP server for logs and metrics: python -m mcp_servers.observability"""

import json
import math
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from mcp_servers.common import (
    READ_ONLY,
    UNTRUSTED,
    End,
    Service,
    Start,
    check_window,
    clip,
    iso,
    with_retries,
)
from mcp_servers.telemetry_source import LocalTelemetry, TelemetrySource

SEVERITIES = ("INFO", "WARNING", "ERROR", "CRITICAL")
LONGEST = timedelta(hours=24)
MAX_POINTS = 60
MAX_GROUPS = 10
STANDARD_FIELDS = {
    "log_id",
    "timestamp",
    "severity",
    "service",
    "message",
    "trace_id",
    "span_id",
    "exception",
}


class LogEntry(BaseModel):
    log_id: str = Field(description="Cite this as evidence.")
    timestamp: str
    service: str
    severity: str
    message: str
    trace_id: str | None
    fields: str = Field(description="Other fields, as JSON.")
    exception: str | None = Field(description="End of the traceback, where the error is.")


class LogGroup(BaseModel):
    service: str
    severity: str
    message: str
    count: int
    first_at: str
    last_at: str
    example_log_id: str


class LogSearch(BaseModel):
    total_matches: int
    groups: list[LogGroup] = Field(description="Matches grouped by message, most frequent first.")
    groups_omitted: int
    entries: list[LogEntry]
    not_checked: list[str] = Field(description="Services whose logs could not be read.")


Metric = Literal[
    "request_count",
    "error_rate",
    "latency_p95_seconds",
    "db_connections_used",
    "db_connections_max",
    "db_requests_waiting",
    "memory_mb",
]
# Gauges: name -> (raw metric, required attributes)
GAUGES = {
    "db_connections_used": ("db.client.connection.count", {"state": "used"}),
    "db_connections_max": ("db.client.connection.max", {}),
    "db_requests_waiting": ("db.client.connection.pending_requests", {}),
    "memory_mb": ("process.memory.usage", {}),
}


class MetricPoint(BaseModel):
    start: str
    value: float | None = Field(description="null when there was no data in this step.")


class MetricSeries(BaseModel):
    evidence_id: str = Field(description="Cite this as evidence.")
    service: str
    metric: str
    step_seconds: int
    highest: float | None
    points: list[MetricPoint]


def build_server(source: TelemetrySource) -> MCPServer:
    server = MCPServer(
        "observability",
        instructions=(
            "Read logs and metrics of the shop services. orders calls inventory, then payments, "
            f"so an error in orders often starts in another service. {UNTRUSTED}"
        ),
    )

    @server.tool(annotations=READ_ONLY)
    def search_logs(
        start: Start,
        end: End,
        service: Annotated[Service | None, Field(description="Omit to search all.")] = None,
        text: Annotated[
            str,
            Field(max_length=200, description="Case-insensitive text in message or fields."),
        ] = "",
        min_severity: Literal["INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO",
        trace_id: Annotated[
            str | None, Field(description="Only logs of one request, across services.")
        ] = None,
        order: Literal["oldest", "newest"] = "oldest",
        limit: Annotated[int, Field(ge=1, le=50, description="Most entries to return.")] = 10,
    ) -> LogSearch:
        """Search service logs in a time window.

        Returns every distinct message with its count and first and last time, plus some full
        entries. Start with min_severity WARNING to see what is failing and when it began, then
        look at INFO around that time. The window can be up to 24 hours.
        """
        check_window(start, end, LONGEST)
        wanted = SEVERITIES[SEVERITIES.index(min_severity) :]
        matches, not_checked = [], []
        names = [service] if service else Service.__args__
        for name in names:
            try:
                logs = with_retries(lambda name=name: source.logs(name, start, end))
            except OSError:
                not_checked.append(name)
                continue
            for item in logs:
                if (
                    item["severity"] in wanted
                    and (trace_id is None or item.get("trace_id") == trace_id)
                    and text.lower() in _searchable(item)
                ):
                    matches.append(item)
        if len(not_checked) == len(names):
            raise ToolError(f"Logs are unavailable for {', '.join(names)}; this was not checked.")
        matches.sort(key=lambda x: datetime.fromisoformat(x["timestamp"]))
        groups = _group(matches)
        chosen = matches[:limit] if order == "oldest" else matches[::-1][:limit]
        return LogSearch(
            total_matches=len(matches),
            groups=groups[:MAX_GROUPS],
            groups_omitted=max(0, len(groups) - MAX_GROUPS),
            entries=[_entry(x) for x in chosen],
            not_checked=not_checked,
        )

    @server.tool(annotations=READ_ONLY)
    def query_metrics(
        service: Service,
        metric: Metric,
        start: Start,
        end: End,
        step_seconds: Annotated[int, Field(ge=5, le=3600)] = 60,
    ) -> MetricSeries:
        """Get one metric of one service as a time series.

        request_count, error_rate (share of responses with status 500 or above, 0 to 1) and
        latency_p95_seconds describe requests the service received. db_connections_* and
        db_requests_waiting describe its database connection pool. memory_mb is process memory.
        Compare the time before the alert with the time after. At most 60 points per call.
        """
        check_window(start, end, LONGEST)
        step = timedelta(seconds=step_seconds)
        count = math.ceil((end - start) / step)
        if count > MAX_POINTS:
            smallest = math.ceil((end - start).total_seconds() / MAX_POINTS)
            raise ToolError(f"Too many points; use step_seconds of at least {smallest}.")

        raw, attributes = GAUGES.get(metric, ("http.server.request.duration", {}))
        steps: list[list[dict]] = [[] for _ in range(count)]
        try:
            raw_points = with_retries(lambda: source.metric_points(service, raw, start, end))
        except OSError as error:
            message = f"Metrics are unavailable for {service}; this was not checked."
            raise ToolError(message) from error
        for point in raw_points:
            if attributes.items() <= point["attributes"].items():
                when = datetime.fromisoformat(point["timestamp"])
                steps[int((when - start) / step)].append(point)
        values = [_value(metric, points) for points in steps]
        return MetricSeries(
            evidence_id=f"metric:{service}:{metric}:{iso(start)}/{iso(end)}/{step_seconds}s",
            service=service,
            metric=metric,
            step_seconds=step_seconds,
            highest=max((v for v in values if v is not None), default=None),
            points=[
                MetricPoint(start=iso(start + i * step), value=v) for i, v in enumerate(values)
            ],
        )

    return server


def _extra_fields(item: dict) -> str:
    return json.dumps({k: v for k, v in item.items() if k not in STANDARD_FIELDS})


def _searchable(item: dict) -> str:
    return f"{item['message']} {_extra_fields(item)} {item.get('exception', '')}".lower()


def _entry(item: dict) -> LogEntry:
    exception = item.get("exception")
    return LogEntry(
        log_id=item["log_id"],
        timestamp=item["timestamp"],
        service=item["service"],
        severity=item["severity"],
        message=clip(item["message"], 500),
        trace_id=item.get("trace_id"),
        fields=clip(_extra_fields(item), 500),
        exception=exception and exception[-800:],
    )


def _group(matches: list[dict]) -> list[LogGroup]:
    groups: dict[tuple, LogGroup] = {}
    for item in matches:
        key = (item["service"], item["severity"], item["message"])
        if key in groups:
            groups[key].count += 1
            groups[key].last_at = item["timestamp"]
        else:
            groups[key] = LogGroup(
                service=item["service"],
                severity=item["severity"],
                message=clip(item["message"], 200),
                count=1,
                first_at=item["timestamp"],
                last_at=item["timestamp"],
                example_log_id=item["log_id"],
            )
    return sorted(groups.values(), key=lambda g: -g.count)


def _value(metric: str, points: list[dict]) -> float | None:
    if metric in GAUGES:
        return round(max(p["value"] for p in points), 1) if points else None
    total = sum(p["count"] for p in points)
    if metric == "request_count":
        return total
    if total == 0:
        return None
    if metric == "error_rate":
        errors = sum(
            p["count"] for p in points if p["attributes"]["http.response.status_code"] >= 500
        )
        return round(errors / total, 3)
    return round(_p95(points, total), 3)


def _p95(points: list[dict], total: int) -> float:
    """Estimate from histogram buckets, assuming values are spread evenly inside each one."""
    bounds = points[0]["bounds"]
    counts = [sum(column) for column in zip(*(p["bucket_counts"] for p in points), strict=True)]
    highest = max(p["max"] for p in points)
    rank, seen = 0.95 * total, 0
    for i, count in enumerate(counts):
        if count and seen + count >= rank:
            low = bounds[i - 1] if i else 0
            high = min(bounds[i], highest) if i < len(bounds) else highest
            return low + (high - low) * (rank - seen) / count
        seen += count
    return highest


def main():
    directory = Path(os.environ.get("TELEMETRY_DIR", "var/telemetry"))
    build_server(LocalTelemetry(directory)).run()


if __name__ == "__main__":
    main()
