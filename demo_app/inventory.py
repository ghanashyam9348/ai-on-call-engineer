import logging
import os

import psycopg
from fastapi import HTTPException
from pydantic import BaseModel, Field

from demo_app.service import Database, Fault, create_app
from demo_app.settings import Settings

log = logging.getLogger("app")

SCHEMA = """
CREATE TABLE IF NOT EXISTS stock (
    sku text PRIMARY KEY,
    available integer NOT NULL CHECK (available >= 0),
    unit_price_cents integer NOT NULL
);
CREATE TABLE IF NOT EXISTS reservations (
    order_id uuid PRIMARY KEY,
    sku text NOT NULL REFERENCES stock,
    quantity integer NOT NULL
);
INSERT INTO stock VALUES
    ('keyboard', 1000000, 4900), ('mouse', 1000000, 1900), ('monitor', 1000000, 18900),
    ('limited-edition', 1, 99900)
ON CONFLICT DO NOTHING;
"""


class Reservation(BaseModel):
    order_id: str
    sku: str
    quantity: int = Field(gt=0, le=100)


class Release(BaseModel):
    order_id: str


def build(settings: Settings):
    db = Database(settings)
    recount: list[psycopg.Connection] = []
    label_cache: dict[str, bytes] = {}
    caching = {"enabled": False}

    def start_recount():
        conn = psycopg.connect(settings.database_url, application_name="stock-recount")
        conn.execute("SELECT sku FROM stock FOR UPDATE")
        recount.append(conn)
        log.info("stock recount started", extra={"fields": {"job": "stock-recount"}})

    def stop_recount():
        recount.pop().close()
        log.info("stock recount finished", extra={"fields": {"job": "stock-recount"}})

    def stop_caching():
        caching["enabled"] = False
        label_cache.clear()

    app = create_app(
        "inventory",
        settings,
        db,
        SCHEMA,
        {
            "inventory-lock-contention": Fault(start_recount, stop_recount),
            "inventory-memory-leak": Fault(lambda: caching.update(enabled=True), stop_caching),
        },
    )

    @app.get("/stock/{sku}")
    def get_stock(sku: str):
        with db.connection() as conn:
            row = conn.execute("SELECT * FROM stock WHERE sku = %s", (sku,)).fetchone()
        if row is None:
            raise HTTPException(404, "unknown sku")
        return row

    @app.post("/reserve")
    def reserve(body: Reservation):
        with db.connection() as conn:
            row = conn.execute(
                "UPDATE stock SET available = available - %s"
                " WHERE sku = %s AND available >= %s RETURNING unit_price_cents",
                (body.quantity, body.sku, body.quantity),
            ).fetchone()
            if row is None:
                log.info(
                    "reservation refused: unknown sku or not enough stock",
                    extra={"fields": {"sku": body.sku, "quantity": body.quantity}},
                )
                raise HTTPException(409, "unknown sku or not enough stock")
            conn.execute(
                "INSERT INTO reservations VALUES (%s, %s, %s)",
                (body.order_id, body.sku, body.quantity),
            )
        if caching["enabled"]:
            label_cache[body.order_id] = os.urandom(4_000_000)
        return row

    @app.post("/release")
    def release(body: Release):
        with db.connection() as conn:
            row = conn.execute(
                "DELETE FROM reservations WHERE order_id = %s RETURNING sku, quantity",
                (body.order_id,),
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE stock SET available = available + %s WHERE sku = %s",
                    (row["quantity"], row["sku"]),
                )
        return {"released": row is not None}

    return app
