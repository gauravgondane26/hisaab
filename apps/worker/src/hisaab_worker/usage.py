"""One UTC day of LLM spend as we recorded it, to compare with the provider's dashboard (W2D12).

    python -m hisaab_worker.usage [--date YYYY-MM-DD]      (default: today, UTC)

Three views of the same money, which should agree:
- the spend ledger's day total (what the daily cap enforces);
- the ledger's per-model counts (calls, tokens by kind, cost), the numbers to hold against the
  provider's usage page model by model;
- costs saved in Postgres that day (extraction attempts plus eval runs). Anything the ledger
  has beyond these was billed but not saved: an eval run that stopped before committing, a
  call that failed after billing, or a run that started the day before.
"""

import argparse
from datetime import UTC, date, datetime
from decimal import Decimal

from redis import Redis
from sqlalchemy import Date, cast, func, select
from sqlalchemy.orm import Session

from hisaab_api.db import get_engine
from hisaab_api.models import EvalRun, ExtractionAttempt
from hisaab_api.settings import get_settings
from hisaab_worker.llm import MICRO, SpendLedger


def saved_costs(session: Session, day: str) -> dict[str, Decimal]:
    """Costs written to Postgres on a UTC day, by where they were written."""

    def on_day(column):
        return cast(func.timezone("UTC", column), Date) == date.fromisoformat(day)

    attempts = session.scalar(
        select(func.coalesce(func.sum(ExtractionAttempt.cost_usd), 0)).where(
            on_day(ExtractionAttempt.created_at)
        )
    )
    runs = session.scalar(
        select(func.coalesce(func.sum(EvalRun.total_cost_usd), 0)).where(on_day(EvalRun.created_at))
    )
    return {"extraction_attempts": Decimal(attempts), "eval_runs": Decimal(runs)}


def report(ledger: SpendLedger, session: Session, day: str) -> str:
    total = ledger.spent_on(day)
    lines = [
        f"LLM spend on {day} (UTC), from our ledger",
        "",
        "| Model | Calls | Billed failures | Input | Cached input | Cache write | Output | Cost |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for model, u in ledger.usage_on(day).items():
        lines.append(
            f"| `{model}` | {u['calls']} | {u['failed_calls']} | {u['input_tokens']:,} | "
            f"{u['cache_read_tokens']:,} | {u['cache_write_tokens']:,} | "
            f"{u['output_tokens']:,} | ${Decimal(u['cost_micro']) * MICRO:.6f} |"
        )
    saved = saved_costs(session, day)
    unsaved = total - sum(saved.values())
    lines += [
        "",
        f"Ledger total: ${total:.6f}",
        f"Saved in Postgres: ${saved['extraction_attempts']:.6f} in extraction attempts, "
        f"${saved['eval_runs']:.6f} in eval runs",
        f"Billed but not saved: ${unsaved:.6f}",
    ]
    if not ledger.usage_on(day) and total:
        lines.append("(No per-model counts: they started being kept in W2D12.)")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m hisaab_worker.usage")
    parser.add_argument("--date", default=datetime.now(UTC).date().isoformat())
    args = parser.parse_args()
    settings = get_settings()
    ledger = SpendLedger(Redis.from_url(settings.redis_url))
    with Session(get_engine()) as session:
        print(report(ledger, session, args.date))


if __name__ == "__main__":
    main()
