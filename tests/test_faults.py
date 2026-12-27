"""Stage 1 check: each fault breaks the app, leaves its signal, and clears when switched off."""

import time

import pytest

from demo_app.faultctl import FAULTS, switch
from demo_app.load import run, success_rate


def connection_leak(t, results):
    used = [
        m["value"]
        for m in t.metrics("orders", "db.client.connection.count")
        if m["attributes"]["state"] == "used"
    ]
    assert max(used) == 10
    assert t.logs("orders", "could not get a database connection")


def wrong_payments_url(t, results):
    assert t.logs("orders", "cannot connect to payments")
    assert not t.logs("payments", "request completed")


def missing_rate(t, results):
    assert {r.currency for r in results if r.status != 201} == {"EUR"}
    assert "KeyError: 'EUR'" in t.logs("payments", "unhandled error")[0]["exception"]


def slow_gateway(t, results):
    assert t.logs("payments", "card network responded slowly")
    assert t.logs("orders", "payments timed out")
    assert max(m["max"] for m in t.metrics("payments", "http.server.request.duration")) > 3


def lock_contention(t, results):
    assert t.logs("inventory", "database lock wait timed out")


def memory_leak(t, results):
    memory = [m["value"] for m in t.metrics("inventory", "process.memory.usage")]
    assert memory[-1] > 300 > memory[0]
    assert t.logs("inventory", "memory usage above limit")


SIGNALS = {
    "orders-connection-leak": connection_leak,
    "orders-wrong-payments-url": wrong_payments_url,
    "payments-missing-rate": missing_rate,
    "payments-slow-gateway": slow_gateway,
    "inventory-lock-contention": lock_contention,
    "inventory-memory-leak": memory_leak,
}


def test_every_fault_has_a_check():
    assert SIGNALS.keys() == FAULTS.keys()


@pytest.mark.parametrize("name", FAULTS)
def test_fault(stack, telemetry, name):
    orders = stack.urls["orders"]
    assert success_rate(run(orders, rps=10, seconds=1)) == 1

    telemetry.mark = telemetry.mark.now(telemetry.mark.tzinfo)
    switch(name, True, stack.urls)
    results = run(orders, rps=10, seconds=10)
    time.sleep(5)  # let slow requests finish and metrics flush
    assert success_rate(results) < 0.75
    SIGNALS[name](telemetry, results)

    everything = "".join(
        str(x) for s in stack.urls for kind in ("logs", "metrics") for x in telemetry._read(kind, s)
    )
    assert name not in everything
    assert "_faults" not in everything

    switch(name, False, stack.urls)
    assert success_rate(run(orders, rps=10, seconds=1)) == 1
