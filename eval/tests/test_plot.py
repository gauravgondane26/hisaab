import uuid
import xml.etree.ElementTree as ET
from decimal import Decimal

import pytest

from eval.plot import _label_groups, _ticks_125, latest_points, render
from hisaab_api.models import Document, EvalResult, EvalRun

SVG = "{http://www.w3.org/2000/svg}"
POINTS = {
    "synthetic-v1": [
        {"config": "cheap-only", "run": 1, "cost": 0.0011, "accuracy": 99.1},
        {"config": "cascade-0.8", "run": 2, "cost": 0.00300, "accuracy": 100.0},
        {"config": "cascade-0.9", "run": 3, "cost": 0.00305, "accuracy": 100.0},
        {"config": "strong-only", "run": 4, "cost": 0.0071, "accuracy": 99.1},
    ],
    "synthetic-heavy": [
        {"config": "cheap-only", "run": 5, "cost": 0.0019, "accuracy": 54.5},
    ],
}
# synthetic-heavy's latest runs (32, 49, 23, 38, 43): 0.7 and 0.8 share a label, crowded by
# strong below and 0.6 above; the label used to land on top of strong's.
CROWDED = {
    "synthetic-heavy": [
        {"config": "cheap-only", "run": 32, "cost": 0.00101, "accuracy": 57.7},
        {"config": "cascade-0.6", "run": 49, "cost": 0.00778, "accuracy": 60.9},
        {"config": "strong-only", "run": 23, "cost": 0.00826, "accuracy": 53.2},
        {"config": "cascade-0.7", "run": 38, "cost": 0.00957, "accuracy": 57.3},
        {"config": "cascade-0.8", "run": 43, "cost": 0.01124, "accuracy": 56.4},
    ],
}


def test_ticks_cover_the_range_in_1_2_5_steps() -> None:
    assert _ticks_125(0.00102, 0.0111) == pytest.approx([0.001, 0.002, 0.005, 0.01, 0.02])


def test_points_drawn_on_top_of_each_other_share_one_label() -> None:
    groups = _label_groups([(10, 50, "0.9"), (14, 50, "0.8"), (60, 50, "strong")])
    # The shared label spans its dots (leftmost to rightmost x), so it's placed clear of both.
    assert groups == [(10, 14, 50, "0.8 · 0.9"), (60, 60, 50, "strong")]


def test_a_shared_label_sits_beside_its_rightmost_dot_not_on_it() -> None:
    root = ET.fromstring(render(CROWDED))
    labels = {
        t.text: float(t.get("x")) for t in root.iter(f"{SVG}text") if t.get("class") == "label"
    }
    dots = sorted(float(c.get("cx")) for c in root.iter(f"{SVG}circle"))
    # 0.7 and 0.8 merge; beside them on the right, the label starts past the rightmost dot.
    assert labels["0.7 · 0.8"] > dots[-1]


def test_render_is_valid_svg_with_a_labelled_point_per_run() -> None:
    root = ET.fromstring(render(POINTS))
    texts = [t.text for t in root.iter(f"{SVG}text")]
    assert "synthetic-v1" in texts and "synthetic-heavy" in texts
    assert "synthetic-scan" not in texts  # no runs, no panel
    assert {"cheap", "strong", "0.8 · 0.9"} <= set(texts)
    tooltips = [t.text for c in root.iter(f"{SVG}circle") for t in c.iter(f"{SVG}title")]
    assert len(tooltips) == 5 and tooltips[0].startswith("cheap-only · run 1")
    assert "prefers-color-scheme: dark" in root.find(f"{SVG}style").text


def test_latest_run_per_config_and_dataset_is_plotted(session) -> None:
    doc = Document(
        id=uuid.uuid4(), storage_key="k", filename="f.pdf", content_type="application/pdf"
    )
    session.add(doc)
    for cost, correct in ((Decimal("0.02"), False), (Decimal("0.04"), True)):
        run = EvalRun(
            config_name="cheap-only",
            config={"dataset": "synthetic-v1"},
            git_sha="abc",
            document_count=2,
            total_cost_usd=cost,
        )
        session.add(run)
        session.flush()
        session.add(
            EvalResult(
                run_id=run.id,
                document_id=doc.id,
                field_name="grand_total",
                predicted="1",
                expected="1",
                correct=correct,
                tier_used="cheap",
                cost_usd=cost,
            )
        )
    session.commit()

    (point,) = latest_points(session)["synthetic-v1"]
    assert (point["config"], point["cost"], point["accuracy"]) == ("cheap-only", 0.02, 100.0)
