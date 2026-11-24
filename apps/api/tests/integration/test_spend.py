from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from hisaab_api.settings import get_settings
from hisaab_api.spend import spend_key


@pytest.mark.parametrize(
    ("micro", "spent", "capped"), [(0, "0.000000", False), (250_000, "0.250000", False),
                                   (1_000_000, "1.000000", True)]
)  # fmt: skip
def test_spend_reports_todays_ledger_against_the_cap(
    client, queue, monkeypatch, micro, spent, capped
) -> None:
    monkeypatch.setattr(get_settings(), "max_daily_spend_usd", Decimal("1.00"))
    today = datetime.now(UTC).date()
    queue.connection.set(spend_key(today.isoformat()), micro)  # the worker's ledger

    assert client.get("/spend").json() == {
        "day": today.isoformat(),
        "spent_usd": spent,
        "cap_usd": "1.00",
        "capped": capped,  # reached counts: the client refuses at spent >= cap
        "resets_at": f"{today + timedelta(days=1)}T00:00:00Z",
    }
