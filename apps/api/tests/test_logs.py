import json
import logging

from hisaab_api.logs import CONTEXT_FIELDS, JsonFormatter, current_context, log_context


def formatted(message: str, **kwargs) -> dict:
    record = logging.LogRecord("hisaab.test", logging.INFO, __file__, 1, message, None, None)
    record.__dict__.update(kwargs)
    return json.loads(JsonFormatter().format(record))


def test_every_line_carries_the_context_fields_null_when_unset() -> None:
    line = formatted("hello")
    assert line["message"] == "hello"
    assert (line["level"], line["logger"]) == ("INFO", "hisaab.test")
    assert line["ts"].endswith("+00:00")
    assert {field: line[field] for field in CONTEXT_FIELDS} == dict.fromkeys(CONTEXT_FIELDS)


def test_context_nests_and_is_restored_after_the_block() -> None:
    with log_context(request_id="r1", document_id="d1"):
        with log_context(tier="strong", document_id="d2"):
            inner = formatted("inner")
        outer = formatted("outer")
    after = formatted("after")

    assert (inner["request_id"], inner["document_id"], inner["tier"]) == ("r1", "d2", "strong")
    assert (outer["document_id"], outer["tier"]) == ("d1", None)
    assert after["request_id"] is None and current_context() == {}


def test_extra_fields_and_exceptions_are_included() -> None:
    try:
        raise ValueError("bad page")
    except ValueError:
        import sys

        line = formatted("failed", fields={"pages": 2, "cost_usd": 0.5}, exc_info=sys.exc_info())
    assert (line["pages"], line["cost_usd"]) == (2, 0.5)
    assert "ValueError: bad page" in line["exc"]
