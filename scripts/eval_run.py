"""Relevance eval harness (issue #9).

Runs the curated golden set (eval/golden.json) against the live adapter
stack and scores precision: did every query surface a result that IS the
product, with zero known-bad leaks? Exits non-zero when the precision gate
fails, so it can be used as a deterministic loop gate while tuning.

Advisory mode (``--expand N``) asks the local LLM for extra queries per
category and scores them the same way, but they never affect the exit code —
generated queries can be unanswerable by design and would poison the gate.

Usage (from the repo root, with the project venv):
    .venv/Scripts/python scripts/eval_run.py [--no-rerank] [--expand N]
        [--category X] [--golden eval/golden.json] [--out .scratch/eval.json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from price_compare.config import Settings  # noqa: E402
from price_compare.query import parse_intent, run_query  # noqa: E402

PASS_THRESHOLD = 0.95


_TM_MAP = str.maketrans({"™": " ", "®": " ", "©": " ", "’": "'", "‘": "'"})


def _hay(result: Any) -> str:
    # ™/® between words ("FC™ 27") must not break substring matching.
    text = (
        result.product_name.translate(_TM_MAP)
        + " "
        + (result.retailer or "")
        + " "
        + (result.platform or "")
    )
    return re.sub(r"\s+", " ", text.lower())


def _make_reranker(settings: Settings):
    def rerank(query: str, names: list[str]) -> list[int] | None:
        from price_compare.llm_edge import rerank_relevant

        try:
            return rerank_relevant(query, names, model_name=settings.llm_model)
        except Exception as exc:  # observability: silent gate-only runs mislead tuning
            print(f"[warn] reranker unavailable ({exc!r}); gate-only for this call", file=sys.stderr)
            return None

    return rerank


def _score(case: dict[str, Any], outcome: Any) -> dict[str, Any]:
    results = list(outcome.results)
    hay = [_hay(r) for r in results]
    includes = [t.lower() for t in case.get("must_include", [])]
    excludes = [t.lower() for t in case.get("must_exclude", [])]

    hit = all(any(tok in h for h in hay) for tok in includes) if includes else True
    # Bundle semantics: an exclude token only leaks when the offending result
    # also lacks every must_include token ("PS5 + DualSense bundle" is a console,
    # a bare "DualSense controller" is an accessory). No includes = no exemption.
    leaks = sorted(
        {
            tok
            for tok in excludes
            if any(
                tok in h and not (includes and all(inc in h for inc in includes))
                for h in hay
            )
        }
    )
    cap = case.get("price_cap_minor")
    cap_ok = cap is None or all(r.price_minor is not None and r.price_minor <= cap for r in results)
    count_ok = case.get("min_results", 0) <= len(results) <= case.get("max_results", 25)
    reasons = []
    if not hit:
        reasons.append("no result covers all must_include tokens")
    if leaks:
        reasons.append(f"leaked: {', '.join(leaks)}")
    if not cap_ok:
        reasons.append("result above stated price cap")
    if not count_ok:
        reasons.append(f"result count {len(results)} out of bounds")
    return {
        "id": case["id"],
        "category": case.get("category", "?"),
        "query": case["query"],
        "passed": not reasons,
        "reasons": reasons,
        "n_results": len(results),
        "leaks": leaks,
        "errors": dict(outcome.errors),
        "top_results": [
            {
                "name": r.product_name,
                "source": r.source,
                "retailer": r.retailer,
                "price_minor": r.price_minor,
                "platform": r.platform,
            }
            for r in results[:8]
        ],
    }


def _expand_queries(settings: Settings, categories: list[str], n: int) -> list[dict]:
    """Advisory: local-LLM query generation. Never gates."""
    from pydantic import BaseModel
    from pydantic_ai import Agent
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider
    from pydantic_ai.settings import ModelSettings

    from price_compare.llm_edge import DEFAULT_BASE_URL, resolve_model

    class Batch(BaseModel):
        queries: list[str]

    model_name = resolve_model(settings.llm_model, base_url=DEFAULT_BASE_URL)
    if model_name is None:
        return []
    provider = OpenAIProvider(base_url=DEFAULT_BASE_URL, api_key="not-needed")
    agent = Agent[None, Batch](
        OpenAIChatModel(model_name, provider=provider, settings=ModelSettings(temperature=0.0)),
        output_type=Batch,
        instructions=(
            "You generate search queries for a UK price-comparison site. For the given "
            "category, write diverse queries real shoppers would type: specific product "
            "families and model names, price-aware phrasing, occasional misspellings. "
            "No commentary."
        ),
    )
    out: list[dict] = []
    seen: set[str] = set()
    for category in categories:
        try:
            result = agent.run_sync(f"Category: {category}. Generate {n} queries.")
        except Exception:
            continue
        for query in result.output.queries:
            key = query.strip().lower()
            if key and key not in seen:
                seen.add(key)
                out.append({"query": query.strip(), "category": category, "advisory": True})
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-rerank", action="store_true", help="skip the LLM reranker")
    parser.add_argument(
        "--expand",
        type=int,
        default=0,
        metavar="N",
        help="also score N LLM-generated advisory queries per category",
    )
    parser.add_argument("--category", default=None, help="only run cases of one category")
    parser.add_argument("--golden", default=str(REPO_ROOT / "eval" / "golden.json"))
    parser.add_argument("--out", default=str(REPO_ROOT / ".scratch" / "eval-report.json"))
    args = parser.parse_args()

    golden = json.loads(Path(args.golden).read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = [
        c for c in golden["cases"] if args.category is None or c.get("category") == args.category
    ]
    if not cases:
        print("no cases match", file=sys.stderr)
        return 2

    settings = Settings()
    from price_compare.app import default_adapters
    from price_compare.db import make_engine, make_session_factory

    engine = make_engine(settings)
    factory = make_session_factory(engine)
    with factory() as session:
        adapters = default_adapters(settings, session)
        reranker = None if args.no_rerank else _make_reranker(settings)

        rows = []
        t_start = time.monotonic()
        for case in cases:
            t0 = time.monotonic()
            outcome = run_query(adapters, parse_intent(case["query"]), reranker=reranker)
            row = _score(case, outcome)
            row["seconds"] = round(time.monotonic() - t0, 1)
            rows.append(row)
            mark = "PASS" if row["passed"] else "FAIL"
            print(
                f"[{mark}] {row['id']:<24} {row['n_results']:>2} results  "
                f"{row['seconds']:>5.1f}s  {'; '.join(row['reasons'])}",
                flush=True,
            )

        advisory = []
        if args.expand > 0:
            categories = sorted({c.get("category", "?") for c in cases})
            generated = _expand_queries(settings, categories, args.expand)
            print(f"expanding: {len(generated)} advisory queries", flush=True)
            for case in generated:
                outcome = run_query(adapters, parse_intent(case["query"]), reranker=reranker)
                # Advisory cases have no golden bounds; only leaks matter.
                row = _score(
                    {**case, "must_include": [], "min_results": 0, "max_results": 10_000}, outcome
                )
                advisory.append(row)

    passed = sum(1 for r in rows if r["passed"])
    total_leaks = sum(len(r["leaks"]) for r in rows)
    precision = passed / len(rows)
    gate_ok = precision >= PASS_THRESHOLD and total_leaks == 0

    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "reranker": not args.no_rerank,
        "pass_threshold": PASS_THRESHOLD,
        "precision": round(precision, 4),
        "passed": passed,
        "total": len(rows),
        "total_leaks": total_leaks,
        "gate_ok": gate_ok,
        "wall_seconds": round(time.monotonic() - t_start, 1),
        "cases": rows,
        "advisory": advisory,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(
        f"\nprecision {passed}/{len(rows)} = {precision:.1%}  "
        f"leaks={total_leaks}  gate={'OK' if gate_ok else 'FAILED'}"
    )
    print(f"report → {out_path}")
    return 0 if gate_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
