"""TTL response cache for adapters (issue #10).

``CachedAdapter`` wraps any adapter and caches parsed ``search``/``offers_for``
results in SQLite (private engine — same WAL + busy_timeout pragmas as the app
DB). A fresh entry short-circuits network and rendering entirely; when a source
call then fails, an entry expired within the stale-grace window is served
instead of degrading the run. Any cache fault is logged and passed through —
the cache can never take a query down.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import delete, update
from sqlalchemy.orm import Session, sessionmaker

from ..config import Settings
from ..db import make_engine, make_session_factory, session_scope
from ..models import Base, CacheEntry
from .base import Adapter, Hit, ParsedOffer

log = logging.getLogger(__name__)

_SESSIONS: dict[Path, sessionmaker[Session]] = {}
_INIT_LOCK = threading.Lock()


def _sessions(settings: Settings) -> sessionmaker[Session] | None:
    """Per-data_dir session factory; ``None`` when the cache is disabled/unusable."""
    if not settings.cache_enabled:
        return None
    key = settings.db_path
    cached = _SESSIONS.get(key)
    if cached is not None:
        return cached
    with _INIT_LOCK:
        cached = _SESSIONS.get(key)
        if cached is None:
            try:
                engine = make_engine(settings)
                # NOTE: not ``sqlalchemy.cast`` (that is the SQL CAST() builder).
                Base.metadata.create_all(engine)  # idempotent; owns cache_entries
                cached = make_session_factory(engine)
                _SESSIONS[key] = cached
            except Exception as exc:
                log.warning("cache store unavailable (%s); passthrough", exc)
                return None
    return cached


def _reset_sessions() -> None:
    """Drop cached factories (tests with fresh temp dirs)."""
    _SESSIONS.clear()


def _key(source: str, method: str, args: str) -> str:
    return hashlib.sha256(f"{source}|{method}|{args}".encode()).hexdigest()


def _dump(rows: list[Any]) -> str:
    return json.dumps([dataclasses.asdict(row) for row in rows])


def _load(cls: type[Hit] | type[ParsedOffer], payload: str) -> list[Any] | None:
    """Deserialise a payload; ``None`` when corrupt or drifted from the schema."""
    try:
        items = json.loads(payload)
    except ValueError:
        return None
    try:
        return [cls(**item) for item in items]
    except (TypeError, KeyError):
        return None


@dataclass(frozen=True)
class _Lookup:
    rows: list[Any] | None  # None = miss
    fresh: bool


def _read(
    factory: sessionmaker[Session],
    key: str,
    now: float,
    grace_floor: float,
    cls: type[Hit] | type[ParsedOffer],
) -> _Lookup:
    with factory() as session:
        row = session.get(CacheEntry, key)
        if row is None:
            return _Lookup(None, False)
        rows = _load(cls, row.payload)
        if rows is None:
            return _Lookup(None, False)
        fresh = row.expires_at >= now
        if not fresh and row.expires_at < grace_floor:
            return _Lookup(None, False)  # beyond the stale grace → miss
        return _Lookup(rows, fresh)


def _write(
    factory: sessionmaker[Session],
    key: str,
    source: str,
    method: str,
    rows: list[Any],
    now: float,
    ttl_s: int,
    grace_s: int,
) -> None:
    try:
        with session_scope(factory) as session:
            session.merge(
                CacheEntry(
                    key=key,
                    source=source,
                    method=method,
                    payload=_dump(rows),
                    created_at=now,
                    expires_at=now + ttl_s,
                )
            )
            # Opportunistic eviction: drop anything past the stale grace.
            session.execute(delete(CacheEntry).where(CacheEntry.expires_at < now - grace_s))
    except Exception as exc:
        log.warning("cache write failed (%s %s): %s", source, method, exc)


class CachedAdapter:
    """TTL-caching proxy over any Adapter (issue #10). Satisfies the Adapter protocol."""

    def __init__(self, inner: Adapter, settings: Settings) -> None:
        self.name = inner.name
        self._inner = inner
        self._settings = settings

    def search(self, query: str) -> list[Hit]:
        return self._run(
            method="search",
            args=(query,),
            ttl_s=self._settings.search_cache_ttl_s,
            cls=Hit,
            call=lambda: self._inner.search(query),
        )

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        return self._run(
            method="offers_for",
            args=(f"{hit.source}|{hit.url}",),
            ttl_s=self._settings.offers_cache_ttl_s,
            cls=ParsedOffer,
            call=lambda: self._inner.offers_for(hit),
        )

    def _run(
        self,
        *,
        method: str,
        args: tuple[str, ...],
        ttl_s: int,
        cls: type[Hit] | type[ParsedOffer],
        call: Callable[[], list[Any]],
    ) -> list[Any]:
        factory = _sessions(self._settings)
        key = _key(self.name, method, json.dumps(list(args)))
        now = time.time()
        grace_floor = now - self._settings.cache_stale_grace_s
        stale: list[Any] | None = None
        if factory is not None:
            lookup = _read(factory, key, now, grace_floor, cls)
            if lookup.rows is not None and lookup.fresh:
                log.debug("cache hit %s %s", self.name, method)
                return lookup.rows
            stale = lookup.rows  # expired-but-within-grace (or corrupt → None)
        try:
            rows = call()
        except Exception:
            if stale is not None:
                log.warning("%s %s failed; serving cached result", self.name, method)
                return stale
            raise
        if factory is not None:
            _write(
                factory,
                key,
                self.name,
                method,
                rows,
                now,
                ttl_s,
                self._settings.cache_stale_grace_s,
            )
        return rows


def expire_all(settings: Settings, before: float | None = None) -> None:
    """Force cache entries to be stale (test hook)."""
    factory = _sessions(settings)
    if factory is None:
        return
    cutoff = before if before is not None else time.time() - 1
    with session_scope(factory) as session:
        session.execute(update(CacheEntry).values(expires_at=cutoff))
