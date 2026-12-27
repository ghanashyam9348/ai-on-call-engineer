import logging
import random
import time

from pydantic import BaseModel, Field

from demo_app.service import Database, Fault, create_app
from demo_app.settings import Settings

log = logging.getLogger("app")

SCHEMA = """
CREATE TABLE IF NOT EXISTS charges (
    order_id uuid PRIMARY KEY,
    amount_cents integer NOT NULL,
    currency text NOT NULL
);
"""
RATES = {"USD": 1.0, "EUR": 0.92, "GBP": 0.79}
NORMAL_NETWORK_S = (0.02, 0.06)
SLOW_NETWORK_S = (3.5, 4.5)


class Charge(BaseModel):
    order_id: str
    amount_usd_cents: int = Field(gt=0)
    currency: str


def build(settings: Settings):
    db = Database(settings)
    config = {"rates": RATES, "network_s": NORMAL_NETWORK_S}

    def load_rates(version: str, rates: dict[str, float]):
        config["rates"] = rates
        log.info(
            "exchange rates loaded",
            extra={"fields": {"rates_version": version, "currencies": sorted(rates)}},
        )

    without_eur = {code: rate for code, rate in RATES.items() if code != "EUR"}
    app = create_app(
        "payments",
        settings,
        db,
        SCHEMA,
        {
            "payments-missing-rate": Fault(
                lambda: load_rates("2.5.0", without_eur), lambda: load_rates("2.4.0", RATES)
            ),
            "payments-slow-gateway": Fault(
                lambda: config.update(network_s=SLOW_NETWORK_S),
                lambda: config.update(network_s=NORMAL_NETWORK_S),
            ),
        },
    )

    def authorize_card():
        """Stands in for the external card network."""
        start = time.perf_counter()
        time.sleep(random.uniform(*config["network_s"]))  # noqa: S311
        elapsed_ms = round((time.perf_counter() - start) * 1000)
        if elapsed_ms > 1000:
            log.warning(
                "card network responded slowly",
                extra={"fields": {"dependency": "card-network", "duration_ms": elapsed_ms}},
            )

    @app.post("/charge")
    def charge(body: Charge):
        rate = config["rates"][body.currency]
        amount = round(body.amount_usd_cents * rate)
        authorize_card()
        with db.connection() as conn:
            conn.execute(
                "INSERT INTO charges VALUES (%s, %s, %s) ON CONFLICT (order_id) DO NOTHING",
                (body.order_id, amount, body.currency),
            )
        return {"amount_cents": amount, "currency": body.currency}

    return app
