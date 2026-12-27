"""Run one service: python -m demo_app orders|payments|inventory"""

import sys
from importlib import import_module

import uvicorn

from demo_app import telemetry
from demo_app.settings import Settings

SERVICES = ("orders", "inventory", "payments")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in SERVICES:
        sys.exit(f"usage: python -m demo_app {{{'|'.join(SERVICES)}}}")
    service = sys.argv[1]
    settings = Settings()
    provider = telemetry.setup(service, settings.telemetry_dir, settings.metric_interval_s)
    app = import_module(f"demo_app.{service}").build(settings)
    uvicorn.run(app, host=settings.host, port=settings.port, log_config=None, access_log=False)
    provider.shutdown()


if __name__ == "__main__":
    main()
