"""Offline projection of vendor memory + retrieval on real eval results (no model calls).

For each document in the chosen eval runs, assume the seller is a repeat vendor whose profile
(name, GSTIN) was confirmed by a reviewer earlier, then replay the planned rules:

1. identify the vendor: exact lookup on the predicted seller GSTIN (already checksum-repaired by
   the pipeline); if that misses, lexical retrieval over the OCR text against every known
   vendor (a stand-in for the pgvector search, which needs embeddings);
2. per seller field: agree with the profile -> accept; disagree -> take the profile value only
   if it appears in this invoice's OCR text (the guard), else send the field to review.

Writes JSON with per-run outcomes for the report. Read-only against the compose Postgres and
object storage (`make up`): `uv run python -m eval.vendor_sim out.json`. This produced the
projected numbers in the RAG project report (2026-11-25).
"""

import json
import re
import sys
from collections import Counter, defaultdict

from sqlalchemy import create_engine, text

from hisaab_api.settings import get_settings
from hisaab_api.storage import get_store
from hisaab_validators.normalize import normalize_name

RUNS = {  # run id -> (config, dataset)
    30: ("cheap-only", "synthetic-v1"),
    31: ("cheap-only", "synthetic-scan"),
    33: ("cheap-only", "synthetic-scan-heldout"),
    32: ("cheap-only", "synthetic-heavy"),
    34: ("cheap-only", "synthetic-heavy-heldout"),
    35: ("cascade-0.7", "synthetic-v1"),
    36: ("cascade-0.7", "synthetic-scan"),
    37: ("cascade-0.7", "synthetic-scan-heldout"),
    38: ("cascade-0.7", "synthetic-heavy"),
    41: ("cascade-0.7", "synthetic-heavy-heldout"),
}
SELLER = ("seller_name", "seller_gstin")
FOLD = str.maketrans({"o": "0", "i": "1", "l": "1", "s": "5", "b": "8", "z": "2", "g": "6"})
ACCEPT_SCORE, ACCEPT_MARGIN = 0.6, 0.15  # fixed before looking at results


def canon(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", s.casefold())


def fold(s: str) -> str:
    return canon(s).translate(FOLD)


def appears(value: str, ocr: str, field: str) -> bool:
    """The guard: the remembered value is printed on this invoice (look-alikes folded for
    GSTINs, as the GSTIN repair already does)."""
    if field == "seller_gstin":
        return fold(value) in fold(ocr)
    return canon(value) in canon(ocr)


def same(field: str, a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return a == b
    return normalize_name(a) == normalize_name(b) if field == "seller_name" else a == b


def trigrams(s: str) -> set[str]:
    return {s[i : i + 3] for i in range(len(s) - 2)}


def retrieve(ocr: str, vendors: list[dict]) -> tuple[dict | None, float, float, dict]:
    """Lexical retrieval: name trigram containment in the OCR text, plus a bonus when the
    vendor's GSTIN (look-alikes folded) appears. Returns best vendor if accepted."""
    grams, folded = trigrams(canon(ocr)), fold(ocr)
    scored = []
    for v in vendors:
        name = trigrams(canon(v["name"]))
        s = len(name & grams) / len(name) if name else 0.0
        if fold(v["gstin"]) in folded:
            s += 1.0
        scored.append((s, v))
    scored.sort(key=lambda t: -t[0])
    (s1, best), (s2, _) = scored[0], scored[1]
    ok = s1 >= ACCEPT_SCORE and s1 - s2 >= ACCEPT_MARGIN
    return (best if ok else None), s1, s2, best


def main(out_path: str) -> None:
    engine = create_engine(get_settings().database_url)
    store = get_store()
    with engine.connect() as c:
        rows = c.execute(
            text(
                "select run_id, document_id::text, field_name, predicted, expected, correct,"
                " needs_review, confidence from eval_results where run_id = any(:ids)"
            ),
            {"ids": list(RUNS)},
        ).all()
    by_doc: dict[tuple[int, str], dict[str, dict]] = defaultdict(dict)
    for run_id, doc, field, pred, exp, correct, review, conf in rows:
        by_doc[(run_id, doc)][field] = {
            "pred": pred,
            "exp": exp,
            "correct": correct,
            "review": bool(review),
            "conf": float(conf) if conf is not None else None,
        }

    # Vendor pool: every distinct seller across the five datasets (what memory would hold).
    vendors = {}
    for (_, _), fields in by_doc.items():
        name, gstin = fields["seller_name"]["exp"], fields["seller_gstin"]["exp"]
        vendors[gstin] = {"name": name, "gstin": gstin}
    pool = list(vendors.values())

    ocr_cache: dict[str, str] = {}

    def ocr_text(doc: str) -> str:
        if doc not in ocr_cache:
            data = json.loads(store.get(f"documents/{doc}/ocr.json"))
            ocr_cache[doc] = "\n".join(p["text"] for p in data["pages"])
        return ocr_cache[doc]

    results = {}
    retrieval_log = {}
    for run_id, (config, dataset) in RUNS.items():
        docs = sorted(d for (r, d) in by_doc if r == run_id)
        tally = Counter()
        doc_review_before = doc_review_after = 0
        scalar_silent_before = scalar_silent_after = 0
        for doc in docs:
            fields = by_doc[(run_id, doc)]
            truth = {
                "seller_name": fields["seller_name"]["exp"],
                "seller_gstin": fields["seller_gstin"]["exp"],
            }
            ocr = ocr_text(doc)
            pred_gstin = fields["seller_gstin"]["pred"]
            if pred_gstin and pred_gstin in vendors:
                vendor, route = vendors[pred_gstin], "exact"
            else:
                vendor, s1, s2, top = retrieve(ocr, pool)
                retrieval_log[doc] = {
                    "s1": s1,
                    "s2": s2,
                    "top_ok": top["gstin"] == truth["seller_gstin"],
                }
                if vendor is None:
                    route = "none"
                elif vendor["gstin"] == truth["seller_gstin"]:
                    route = "retrieved"
                else:
                    route = "retrieved_wrong"
            tally[f"route_{route}"] += 1

            seller_flag_after = {}
            for field in SELLER:
                b = fields[field]
                before_wrong_unflagged = (not b["correct"]) and not b["review"]
                tally["fields"] += 1
                tally["correct_before"] += b["correct"]
                tally["silent_before"] += before_wrong_unflagged
                tally["review_before"] += b["review"]
                if vendor is None:
                    correct, flagged, how = b["correct"], b["review"], "unchanged"
                else:
                    remembered = vendor["name"] if field == "seller_name" else vendor["gstin"]
                    if same(field, b["pred"], remembered):
                        correct = same(field, remembered, truth[field])
                        flagged, how = False, "agree"
                    elif appears(remembered, ocr, field):
                        correct = same(field, remembered, truth[field])
                        flagged, how = False, "filled"
                    else:
                        correct, flagged, how = b["correct"], True, "to_review"
                tally[f"how_{how}"] += 1
                tally["correct_after"] += correct
                tally["silent_after"] += (not correct) and not flagged
                tally["review_after"] += flagged
                if how == "filled":
                    tally["fixed"] += correct and not b["correct"]
                    tally["introduced"] += (not correct) and b["correct"]
                if how == "to_review":
                    tally["caught"] += not b["correct"] and not b["review"]
                    tally["false_alarm"] += b["correct"] and not b["review"]
                if how == "agree" and b["review"]:
                    tally["review_cleared"] += 1
                seller_flag_after[field] = (correct, flagged)
                if before_wrong_unflagged and not ((not correct) and not flagged):
                    tally[f"silent_removed_by_{route}"] += 1
                if b["review"] and not flagged:
                    tally[f"review_removed_by_{route}"] += 1

            # Document level: needs review if any field is flagged; silent errors over all scalars.
            others = [
                f
                for f in fields
                if f not in SELLER and f not in ("line_item_count", "line_items_sum")
            ]
            any_other_flag = any(fields[f]["review"] for f in fields if f not in SELLER)
            before_flag = any_other_flag or any(fields[f]["review"] for f in SELLER)
            after_flag = any_other_flag or any(fl for _, fl in seller_flag_after.values())
            doc_review_before += before_flag
            doc_review_after += after_flag
            other_silent = sum(
                (not fields[f]["correct"]) and not fields[f]["review"] for f in others
            )
            scalar_silent_before += other_silent + sum(
                (not fields[f]["correct"]) and not fields[f]["review"] for f in SELLER
            )
            scalar_silent_after += other_silent + sum(
                (not c) and not fl for c, fl in seller_flag_after.values()
            )
        results[run_id] = {
            "config": config,
            "dataset": dataset,
            "documents": len(docs),
            **tally,
            "doc_review_before": doc_review_before,
            "doc_review_after": doc_review_after,
            "scalar_fields": len(docs) * 11,
            "scalar_silent_before": scalar_silent_before,
            "scalar_silent_after": scalar_silent_after,
        }

    # Retrieval accuracy on every document, regardless of the exact lookup (stand-in quality).
    retr = Counter()
    for doc in {d for (_, d) in by_doc}:
        fields = next(v for (r, d), v in by_doc.items() if d == doc)
        truth_g = fields["seller_gstin"]["exp"]
        ds = next(RUNS[r][1] for (r, d) in by_doc if d == doc)
        vendor, s1, s2, top = retrieve(ocr_text(doc), pool)
        retr[(ds, "n")] += 1
        retr[(ds, "top1")] += top["gstin"] == truth_g
        retr[(ds, "accepted")] += vendor is not None
        retr[(ds, "accepted_right")] += vendor is not None and vendor["gstin"] == truth_g
        retr[(ds, "gstin_in_ocr")] += fold(truth_g) in fold(ocr_text(doc))
        retr[(ds, "name_in_ocr")] += canon(fields["seller_name"]["exp"]) in canon(ocr_text(doc))
        retr[(ds, "ocr_chars")] += len(ocr_text(doc))
    retrieval = defaultdict(dict)
    for (ds, k), v in retr.items():
        retrieval[ds][k] = v

    json.dump(
        {"pool": len(pool), "runs": results, "retrieval": retrieval}, open(out_path, "w"), indent=1
    )
    for run_id, r in results.items():
        print(
            run_id,
            r["config"],
            r["dataset"],
            {k: v for k, v in r.items() if k not in ("config", "dataset")},
        )
    print("pool", len(pool))
    for ds, v in retrieval.items():
        print(ds, dict(v))


if __name__ == "__main__":
    main(sys.argv[1])
