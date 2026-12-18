"""Daily per-source call budgets (idealo Trial: 500/day; ADR 0003/0006)."""

from __future__ import annotations

import threading
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import SourceCallLog

# run_query fans adapters out one-per-thread while they share one request Session;
# SQLAlchemy sessions are not thread-safe, so counter access is serialised here.
_LOCK = threading.Lock()


class BudgetExceeded(RuntimeError):
    """Raised when a source's daily call limit is reached; scheduler backs off."""


class CallBudget:
    """try_acquire() atomically increments today's counter; False once the limit is hit."""

    def __init__(self, session: Session, source: str, limit: int | None) -> None:
        self.session = session
        self.source = source
        self.limit = limit

    def try_acquire(self, today: date | None = None) -> bool:
        with _LOCK:
            day = today or date.today()
            row = self.session.scalar(
                select(SourceCallLog).where(
                    SourceCallLog.source == self.source, SourceCallLog.day == day
                )
            )
            if row is None:
                if self.limit is not None and self.limit < 1:
                    return False
                row = SourceCallLog(source=self.source, day=day, count=1)
                self.session.add(row)
                return True
            if self.limit is not None and row.count >= self.limit:
                return False
            row.count += 1
            return True

    def used(self, today: date | None = None) -> int:
        with _LOCK:
            day = today or date.today()
            row = self.session.scalar(
                select(SourceCallLog).where(
                    SourceCallLog.source == self.source, SourceCallLog.day == day
                )
            )
            return row.count if row else 0
