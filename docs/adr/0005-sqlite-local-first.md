# 0005 — SQLite local-first single file

Status: accepted (2026-12-17, ticket .scratch/mvp/issues/05-lock-stack-and-category.md)

## Context

The tool serves one user on one machine: price history, offers, evidence rows and watchlist state for a handful of sources. The handoff's model is relational with heavy write-then-aggregate patterns. A server database would add ops burden with zero benefit at this scale.

## Decision

- **SQLite** as the sole database, single file in the repo's data directory (gitignored), accessed through **SQLAlchemy 2.0** (typed ORM) with **Alembic** migrations.
- The service is a long-running local process (APScheduler in-process, SQLite jobstore); no separate DB server, no container.
- Analytics escape hatch: **DuckDB** can be attached over the SQLite file later for price-history/spread queries without moving or duplicating data.

## Consequences

- Zero-ops, local-first, trivially backupable (file copy); WAL mode for concurrent reader/writer from the same process tree.
- Single-writer limitation is acceptable at personal scale; if multi-process writers ever appear, revisit (would need a new ADR).
- Migrations are mandatory from the first schema change — no ad-hoc DDL on the live file.