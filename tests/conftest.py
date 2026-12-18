from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.pool import StaticPool


@pytest.fixture
def sqlite_engine() -> Iterator[Engine]:
    # StaticPool + check_same_thread=False: the in-memory DB must survive across
    # connections (app routes and tests each open their own Session).
    engine = create_engine(
        "sqlite:///:memory:",
        future=True,
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    yield engine
    engine.dispose()
