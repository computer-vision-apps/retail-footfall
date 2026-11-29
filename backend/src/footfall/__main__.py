"""Run the app: python -m footfall  (binds to loopback only; see Settings)."""

import uvicorn

from footfall import logging_setup
from footfall.api.app import create_app
from footfall.settings import Settings


def main() -> None:
    settings = Settings.from_env()
    logging_setup.configure()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning", server_header=False)


if __name__ == "__main__":
    main()
