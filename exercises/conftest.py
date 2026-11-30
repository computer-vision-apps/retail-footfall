"""Exercises are opt-in: run them with `pytest -m exercise exercises` once you have filled in the stubs."""

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "exercise: a learning exercise; fails until you write the solution")
