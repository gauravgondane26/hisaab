"""Check every dashboard number against eval_runs / eval_results directly (W6D42).

    python -m eval.check_dashboard [--api http://localhost:8000]

Recomputes each number `GET /eval/dashboard` serves, with its own SQL rather than
`eval_runs.summarize()`, so a mistake in that code shows up as a mismatch: which run is
latest per config, field and document accuracy, cost per document, per-field counts, routing
rates, calibration buckets, and the web app's "wrong, not flagged" for single-tier runs.
Reads the database at DATABASE_URL and the API at --api. Exits 1 on any mismatch.
"""

import argparse
import json
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.engine import Connection

from hisaab_api.db import get_engine
from hisaab_schemas import SCALAR_FIELDS

ROUTED = [*SCALAR_FIELDS, "line_item_count"]  # the router's fields; line_items_sum is scored only
SCALAR = list(SCALAR_FIELDS)


def fetch(api: str, dataset: str | None = None) -> dict:
    query = f"?{urllib.parse.urlencode({'dataset': dataset})}" if dataset else ""
    with urllib.request.urlopen(f"{api}/eval/dashboard{query}") as resp:  # noqa: S310 (local API)
        return json.load(resp)


def ratio(hits: int, total: int) -> dict:
    return {"hits": hits, "total": total}


def latest(conn: Connection) -> dict[str, dict[str, int]]:
    """{dataset: {config: run id}}: the newest run per (config, dataset), queued runs left out."""
    rows = conn.execute(
        text(
            """
            select distinct on (config_name, config->>'dataset')
                   config->>'dataset' as dataset, config_name, id
            from eval_runs
            where coalesce(config->>'trigger', '') <> 'queued'
            order by config_name, config->>'dataset', id desc
            """
        )
    )
    out: dict[str, dict[str, int]] = defaultdict(dict)
    for dataset, config, run_id in rows:
        out[dataset][config] = run_id
    return out


def expected(conn: Connection, run_id: int) -> dict:
    """Every dashboard number of one run, straight from SQL."""
    p = {"id": run_id, "scalar": SCALAR, "routed": ROUTED}
    total_cost, docs = conn.execute(
        text("select total_cost_usd, document_count from eval_runs where id = :id"), p
    ).one()
    fields = {
        name: {
            "correct": ratio(hits, total),
            "routed": routed,
            "escalated": esc,
            "needs_review": rev,
            "wrong_unflagged": wu,
        }
        for name, total, hits, routed, esc, rev, wu in conn.execute(
            text(
                """
                select field_name, count(*), count(*) filter (where correct),
                       count(*) filter (where needs_review is not null
                                        and field_name = any(:routed)),
                       count(*) filter (where needs_review is not null
                                        and field_name = any(:routed) and tier_used = 'strong'),
                       count(*) filter (where needs_review and field_name = any(:routed)),
                       count(*) filter (where needs_review = false and not correct
                                        and field_name = any(:routed))
                from eval_results where run_id = :id group by field_name
                """
            ),
            p,
        )
    }
    doc_hits, doc_total = conn.execute(
        text(
            """
            select count(*) filter (where ok), count(*) from (
                select document_id, bool_and(correct) as ok from eval_results
                where run_id = :id and field_name = any(:scalar) group by document_id) d
            """
        ),
        p,
    ).one()
    r = conn.execute(
        text(
            """
            select count(*), count(*) filter (where tier_used = 'strong'),
                   count(*) filter (where needs_review),
                   count(*) filter (where not needs_review and not correct),
                   count(distinct document_id),
                   count(distinct document_id) filter (where tier_used = 'strong'),
                   count(distinct document_id) filter (where needs_review)
            from eval_results
            where run_id = :id and needs_review is not null and field_name = any(:routed)
            """
        ),
        p,
    ).one()
    routing = None
    if r[0]:
        routing = {
            "escalated_fields": ratio(r[1], r[0]),
            "escalated_documents": ratio(r[5], r[4]),
            "review_fields": ratio(r[2], r[0]),
            "review_documents": ratio(r[6], r[4]),
            "wrong_unflagged": r[3],
        }
    buckets = {
        b: ratio(hits, n)
        for b, n, hits in conn.execute(
            text(
                """
            select case when confidence < 0.5 then 0 when confidence < 0.6 then 1
                        when confidence < 0.7 then 2 when confidence < 0.8 then 3
                        when confidence < 0.9 then 4 else 5 end as b,
                   count(*), count(*) filter (where correct)
            from eval_results
            where run_id = :id and confidence is not null and field_name = any(:routed)
            group by b
            """
            ),
            p,
        )
    }
    scalar_hits = sum(fields[f]["correct"]["hits"] for f in SCALAR if f in fields)
    scalar_total = sum(fields[f]["correct"]["total"] for f in SCALAR if f in fields)
    single_tier_wrong = conn.execute(
        text(
            "select count(*) from eval_results where run_id = :id and not correct"
            " and field_name = any(:routed)"
        ),
        p,
    ).scalar_one()
    return {
        "cost_per_document_usd": (total_cost / docs).quantize(Decimal("0.000001")) if docs else 0,
        "scalar_accuracy": ratio(scalar_hits, scalar_total),
        "document_accuracy": ratio(doc_hits, doc_total),
        "fields": fields,
        "routing": routing,
        "calibration": [buckets.get(i, ratio(0, 0)) for i in range(6)],
        "single_tier_wrong": single_tier_wrong,
    }


def check_run(got: dict, want: dict, where: str, problems: list[str]) -> int:
    """Compare one served run with the SQL numbers; returns how many numbers were checked."""
    checks = 0

    def same(name: str, served, computed) -> None:
        nonlocal checks
        checks += 1
        if served != computed:
            problems.append(f"{where} {name}: API {served!r}, eval tables {computed!r}")

    same("cost per document", Decimal(got["cost_per_document_usd"]), want["cost_per_document_usd"])
    same("field accuracy", got["scalar_accuracy"], want["scalar_accuracy"])
    same("document accuracy", got["document_accuracy"], want["document_accuracy"])
    served_fields = {f["field_name"]: f for f in got["fields"]}
    same("fields scored", sorted(served_fields), sorted(want["fields"]))
    for name, w in want["fields"].items():
        f = served_fields.get(name, {})
        same(f"{name} correct", f.get("correct"), w["correct"])
        if w["routed"]:  # the API reports routing per field only where the router ran
            for key in ("escalated", "needs_review", "wrong_unflagged"):
                same(f"{name} {key}", f.get(key), w[key])
    same("routing", got["routing"], want["routing"])
    same("calibration", [b["correct"] for b in got["calibration"]], want["calibration"])
    if got["routing"] is None:
        # The web app's single-tier "wrong, not flagged" (dashboard.wrongUnflagged).
        client = sum(
            f["correct"]["total"] - f["correct"]["hits"]
            for f in got["fields"]
            if f["field_name"] != "line_items_sum"
        )
        same("wrong, not flagged (single tier)", client, want["single_tier_wrong"])
    return checks


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m eval.check_dashboard")
    parser.add_argument("--api", default="http://localhost:8000")
    args = parser.parse_args()
    problems: list[str] = []
    total = 0
    with get_engine().connect() as conn:
        runs_by_dataset = latest(conn)
        served_datasets = fetch(args.api)["datasets"]
        if sorted(served_datasets) != sorted(runs_by_dataset):
            problems.append(
                f"datasets: API {served_datasets}, eval tables {sorted(runs_by_dataset)}"
            )
        for dataset in sorted(runs_by_dataset):
            board = fetch(args.api, dataset)
            served = {r["config_name"]: r for r in board["runs"]}
            want_ids = runs_by_dataset[dataset]
            total += 1
            if {c: r["id"] for c, r in served.items()} != want_ids:
                problems.append(f"{dataset} runs: API {served}, eval tables {want_ids}")
            n = 0
            for config, run_id in sorted(want_ids.items()):
                if config in served:
                    n += check_run(
                        served[config],
                        expected(conn, run_id),
                        f"{dataset} {config} (run {run_id})",
                        problems,
                    )
            total += n
            print(f"{dataset}: {len(want_ids)} runs, {n} numbers")
    for p in problems:
        print(f"MISMATCH {p}", file=sys.stderr)
    print(f"{total} checks, {len(problems)} mismatches")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
