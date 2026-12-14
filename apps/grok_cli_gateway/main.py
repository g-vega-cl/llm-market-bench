"""Entry point for the Grok CLI gateway."""

from __future__ import annotations

import logging

import uvicorn

from apps.grok_cli_gateway.app import create_app
from apps.grok_cli_gateway.settings import Settings


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    settings = Settings.from_env()
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_level="info",
        access_log=True,
    )


if __name__ == "__main__":
    main()
