import httpx


def order(stack, **changes):
    body = {"sku": "mouse", "quantity": 2, "currency": "EUR"} | changes
    return httpx.post(f"{stack.urls['orders']}/orders", json=body, timeout=15)


def available(stack, sku):
    return httpx.get(f"{stack.urls['inventory']}/stock/{sku}").json()["available"]


def test_order_is_confirmed_and_stock_drops(stack, telemetry):
    before = available(stack, "mouse")
    response = order(stack)
    assert response.status_code == 201
    saved = httpx.get(f"{stack.urls['orders']}/orders/{response.json()['id']}").json()
    assert saved["status"] == "confirmed"
    assert available(stack, "mouse") == before - 2


def test_out_of_stock_and_bad_input(stack, telemetry):
    assert order(stack, sku="limited-edition", quantity=2).status_code == 409
    assert order(stack, sku="nope").status_code == 409
    assert order(stack, quantity=0).status_code == 422
    assert order(stack, currency="XXX").status_code == 422


def test_failed_payment_releases_stock(stack, telemetry):
    from demo_app.faultctl import switch

    before = available(stack, "mouse")
    switch("payments-missing-rate", True, stack.urls)
    assert order(stack).status_code == 502
    assert available(stack, "mouse") == before


def test_one_trace_id_spans_all_services(stack, telemetry):
    assert order(stack).status_code == 201
    ids = {
        service: {x["trace_id"] for x in telemetry.logs(service, "request completed")}
        for service in stack.urls
    }
    assert len(ids["orders"]) == 1
    assert ids["orders"] == ids["inventory"] == ids["payments"]


def test_unknown_fault_is_rejected(stack, telemetry):
    response = httpx.put(f"{stack.urls['orders']}/_faults/nope", json={"enabled": True})
    assert response.status_code == 404
