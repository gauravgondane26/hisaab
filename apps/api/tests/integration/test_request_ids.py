import re
import uuid
from pathlib import Path

from hisaab_api.queue import job_id

SAMPLE_PDF = Path(__file__).resolve().parents[4] / "eval" / "datasets" / "synthetic-v1" / "0001.pdf"


def requests_logged(log_lines) -> list[dict]:
    return [line for line in log_lines() if line["logger"] == "hisaab_api.requests"]


def test_a_request_gets_an_id_echoed_and_logged_with_its_outcome(client, log_lines) -> None:
    doc_id = uuid.uuid4()
    resp = client.get(f"/documents/{doc_id}")

    request_id = resp.headers["X-Request-ID"]
    assert re.fullmatch(r"[0-9a-f]{32}", request_id)
    (line,) = requests_logged(log_lines)
    assert (line["message"], line["level"], line["request_id"]) == ("request", "INFO", request_id)
    assert (line["method"], line["path"], line["status"]) == ("GET", f"/documents/{doc_id}", 404)
    assert line["document_id"] == str(doc_id)
    assert isinstance(line["duration_ms"], int)


def test_a_callers_request_id_is_kept_and_a_malformed_one_replaced(client) -> None:
    kept = client.get("/spend", headers={"X-Request-ID": "trace-42.a_b"})
    assert kept.headers["X-Request-ID"] == "trace-42.a_b"

    replaced = client.get("/spend", headers={"X-Request-ID": "bad id\nwith newline"})
    assert re.fullmatch(r"[0-9a-f]{32}", replaced.headers["X-Request-ID"])


def test_probes_log_at_debug_only(client, log_lines) -> None:
    client.get("/healthz")
    (line,) = requests_logged(log_lines)
    assert (line["level"], line["path"]) == ("DEBUG", "/healthz")


def test_an_upload_hands_its_request_id_to_the_job(client, queue) -> None:
    resp = client.post(
        "/documents",
        files={"file": ("a.pdf", SAMPLE_PDF.read_bytes())},
        headers={"X-Request-ID": "upload-7"},
    )
    job = queue.fetch_job(job_id(uuid.UUID(resp.json()["id"]), "cheap"))
    assert job.meta == {"request_id": "upload-7"}
