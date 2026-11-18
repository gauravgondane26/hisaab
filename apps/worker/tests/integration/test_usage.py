from datetime import UTC, datetime
from decimal import Decimal

from conftest import FakeRedis
from hisaab_api.models import EvalRun
from hisaab_worker.llm import SpendLedger, TokenUsage
from hisaab_worker.usage import report


def test_report_reconciles_ledger_with_saved_costs(session) -> None:
    day = datetime.now(UTC).date().isoformat()
    ledger = SpendLedger(FakeRedis())
    ledger.add(Decimal("0.004000"), "fake-cheap", TokenUsage(2_000, 400, cache_read_tokens=100))
    ledger.add(Decimal("0.001000"), "fake-cheap", TokenUsage(500, 100), failed=True)
    # One eval run saved $0.004; the failed call's $0.001 was billed but never saved.
    session.add(
        EvalRun(
            config_name="x",
            config={},
            git_sha="abc",
            document_count=1,
            total_cost_usd=Decimal("0.004000"),
        )
    )
    session.commit()

    text = report(ledger, session, day)

    assert "| `fake-cheap` | 2 | 1 | 2,500 | 100 | 0 | 500 | $0.005000 |" in text
    assert "Ledger total: $0.005000" in text
    assert "$0.004000 in eval runs" in text
    assert "Billed but not saved: $0.001000" in text
