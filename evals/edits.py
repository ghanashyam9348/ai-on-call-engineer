"""Changes made to recorded logs, to imitate less helpful ones than our demo app writes."""

import uuid
from datetime import datetime, timedelta

NOISE = {
    # service: (every so many seconds, severity, message, fields)
    "payments": (
        4,
        "ERROR",
        "fraud score refresh failed, using saved scores",
        {"dependency": "fraud-scores", "attempt": 3},
    ),
    "inventory": (
        3,
        "WARNING",
        "label printer queue is long",
        {"printer": "dock-2", "queued": 41},
    ),
    "orders": (
        5,
        "ERROR",
        "could not send analytics event",
        {"dependency": "analytics", "dropped": 1},
    ),
}


def add_noise(service: str, logs: list[dict]) -> list[dict]:
    """Errors that were there before the incident and do no harm."""
    every, severity, message, fields = NOISE[service]
    moment = datetime.fromisoformat(logs[0]["timestamp"])
    end = datetime.fromisoformat(logs[-1]["timestamp"])
    noise = []
    while moment < end:
        noise.append(
            {
                "log_id": uuid.uuid4().hex,
                "timestamp": moment.isoformat(timespec="milliseconds"),
                "severity": severity,
                "service": service,
                "message": message,
                **fields,
            }
        )
        moment += timedelta(seconds=every)
    return sorted(logs + noise, key=lambda x: datetime.fromisoformat(x["timestamp"]))


def make_vague(service: str, logs: list[dict]) -> list[dict]:
    """The inventory team caught the database error and logged nothing about it."""
    if service != "inventory":
        return logs
    return [
        {k: v for k, v in log.items() if k != "exception"} | {"message": "could not reserve stock"}
        if "exception" in log
        else log
        for log in logs
    ]
