"""Today's model spend against the daily cap (decision 019): what the UI's spend-cap banner shows.

The worker's LLM client keeps the ledger (hisaab_worker.llm.SpendLedger) and refuses model
calls once the UTC day's total reaches MAX_DAILY_SPEND_USD. The ledger key is defined here so
the worker and the API read the same one, as they share the queue name.
"""

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from redis import Redis

from hisaab_api.queue import get_redis
from hisaab_api.settings import get_settings
from hisaab_schemas.api import Spend

MICRO = Decimal("0.000001")

router = APIRouter(tags=["spend"])


def spend_key(day: str) -> str:
    """The day's total spend in integer micro-dollars; `day` is a UTC date, YYYY-MM-DD."""
    return f"llm:spend:{day}"


def spent_on(redis: Any, day: str) -> Decimal:
    return Decimal(int(redis.get(spend_key(day)) or 0)) * MICRO


@router.get("/spend", response_model=Spend)
def get_spend(redis: Annotated[Redis, Depends(get_redis)]) -> Spend:
    today = datetime.now(UTC).date()
    spent = spent_on(redis, today.isoformat())
    cap = get_settings().max_daily_spend_usd
    return Spend(
        day=today,
        spent_usd=spent,
        cap_usd=cap,
        capped=spent >= cap,
        resets_at=datetime.combine(today + timedelta(days=1), time(), UTC),
    )
