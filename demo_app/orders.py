import logging
import uuid
from typing import Literal

import httpx
from fastapi import HTTPException
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from pydantic import BaseModel, Field

from demo_app.service import Database, Fault, create_app
from demo_app.settings import Settings

log = logging.getLogger("app")

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id uuid PRIMARY KEY,
    sku text NOT NULL,
    quantity integer NOT NULL,
    currency text NOT NULL,
    status text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
"""


class NewOrder(BaseModel):
    sku: str
    quantity: int = Field(gt=0, le=100)
    currency: Literal["USD", "EUR", "GBP"] = "USD"


def build(settings: Settings):
    db = Database(settings)
    HTTPXClientInstrumentor().instrument()
    client = httpx.Client(timeout=settings.upstream_timeout_s)
    urls = {"inventory": settings.inventory_url, "payments": settings.payments_url}

    def set_payments_url(url: str):
        urls["payments"] = url
        log.info("configuration reloaded", extra={"fields": {"payments_url": url}})

    wrong_url = str(httpx.URL(settings.payments_url).copy_with(port=8099))
    app = create_app(
        "orders",
        settings,
        db,
        SCHEMA,
        {
            "orders-connection-leak": Fault(db.stop_returning, db.return_all),
            "orders-wrong-payments-url": Fault(
                lambda: set_payments_url(wrong_url),
                lambda: set_payments_url(settings.payments_url),
            ),
        },
    )

    def call(service: str, path: str, body: dict) -> httpx.Response:
        url = urls[service] + path
        fields = {"dependency": service, "url": url}
        try:
            response = client.post(url, json=body)
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            log.error("cannot connect to %s: %s", service, error, extra={"fields": fields})
            raise HTTPException(502, f"{service} unreachable") from error
        except httpx.TimeoutException as error:
            log.error("%s timed out", service, extra={"fields": fields})
            raise HTTPException(504, f"{service} timed out") from error
        except httpx.TransportError as error:
            log.error("call to %s failed: %s", service, error, extra={"fields": fields})
            raise HTTPException(502, f"{service} failed") from error
        if response.status_code >= 500:
            fields["upstream_status"] = response.status_code
            log.error("%s returned an error", service, extra={"fields": fields})
            raise HTTPException(502, f"{service} failed")
        return response

    def set_status(order_id: str, status: str):
        with db.connection() as conn:
            conn.execute("UPDATE orders SET status = %s WHERE id = %s", (status, order_id))

    @app.post("/orders", status_code=201)
    def create_order(body: NewOrder):
        order_id = str(uuid.uuid4())
        with db.connection() as conn:
            conn.execute(
                "INSERT INTO orders (id, sku, quantity, currency, status)"
                " VALUES (%s, %s, %s, %s, 'pending')",
                (order_id, body.sku, body.quantity, body.currency),
            )
        try:
            reserved = call(
                "inventory",
                "/reserve",
                {"order_id": order_id, "sku": body.sku, "quantity": body.quantity},
            )
        except HTTPException:
            set_status(order_id, "failed")
            raise
        if reserved.status_code != 200:
            set_status(order_id, "rejected")
            raise HTTPException(409, "unknown sku or not enough stock")

        amount = reserved.json()["unit_price_cents"] * body.quantity
        try:
            call(
                "payments",
                "/charge",
                {"order_id": order_id, "amount_usd_cents": amount, "currency": body.currency},
            ).raise_for_status()
        except HTTPException as error:
            if error.status_code == 504:
                # The charge may have gone through, so keep the stock reserved.
                set_status(order_id, "payment_unknown")
            else:
                set_status(order_id, "failed")
                call("inventory", "/release", {"order_id": order_id})
            raise
        set_status(order_id, "confirmed")
        return {"id": order_id, "status": "confirmed"}

    @app.get("/orders/{order_id}")
    def get_order(order_id: uuid.UUID):
        with db.connection() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = %s", (order_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "unknown order")
        return row

    return app
