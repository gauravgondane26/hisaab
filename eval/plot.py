"""Cost per document vs scalar field accuracy, one panel per dataset (W2D14).

    make plot        (python -m eval.plot > docs/cost-vs-accuracy.svg)

Reads the latest eval run of each (config, dataset) from Postgres and writes a standalone
SVG: no plotting library, so nothing new to install. Each point is directly labelled with its
config; colour only separates single-tier baselines from cascades.
"""

import math
import sys
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from hisaab_api.db import get_engine
from hisaab_api.eval_runs import latest_runs, summarize
from hisaab_api.models import EvalResult

DATASETS = ("synthetic-v1", "synthetic-scan", "synthetic-heavy")
CONFIGS = (
    "cheap-only",
    "cascade-0.6",
    "cascade-0.7",
    "cascade-0.8",
    "cascade-0.9",
    "strong-only",
)
SHORT = {
    "cheap-only": "cheap",
    "strong-only": "strong",
    **{f"cascade-0.{t}": f"0.{t}" for t in (6, 7, 8, 9)},
}

# Palette: reference categorical slots 1-2 (validated all-pairs), text and surface tokens.
STYLE = """
.viz { --surface:#fcfcfb; --ink:#0b0b0b; --ink-2:#52514e; --ink-3:#8a8984; --grid:#e6e5e1;
       --s1:#2a78d6; --s2:#eb6834; font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; }
@media (prefers-color-scheme: dark) {
  .viz { --surface:#1a1a19; --ink:#f0efec; --ink-2:#c3c2b7; --ink-3:#8f8e88; --grid:#33322f;
         --s1:#3987e5; --s2:#d95926; }
}
.bg { fill: var(--surface); }
.title { fill: var(--ink); font-size: 17px; font-weight: 600; }
.sub { fill: var(--ink-2); font-size: 12.5px; }
.panel { fill: var(--ink); font-size: 13.5px; font-weight: 600; }
.axis, .tick { fill: var(--ink-2); font-size: 11px; }
.grid { stroke: var(--grid); stroke-width: 1; }
.label { fill: var(--ink); font-size: 11px; }
.base { fill: var(--s1); } .cascade { fill: var(--s2); }
.ring { stroke: var(--surface); stroke-width: 2; }
.legend { fill: var(--ink-2); font-size: 12px; }
"""


def latest_points(session: Session) -> dict[str, list[dict]]:
    """{dataset: [{config, cost, accuracy, run}]} from the latest run of each pair."""
    points: dict[str, list[dict]] = defaultdict(list)
    for (config, dataset), run in latest_runs(session).items():  # same runs as the dashboard
        if config not in CONFIGS or dataset not in DATASETS:
            continue
        rows = session.scalars(select(EvalResult).where(EvalResult.run_id == run.id)).all()
        s = summarize(run, rows)  # the same numbers as the report and GET /eval/runs/{id}
        points[dataset].append(
            {
                "config": config,
                "run": run.id,
                "cost": float(s.cost_per_document_usd),
                "accuracy": 100 * s.scalar_accuracy.hits / s.scalar_accuracy.total,
            }
        )
    return points


def _ticks_125(lo: float, hi: float) -> list[float]:
    """1-2-5 steps covering [lo, hi]: ..., 0.001, 0.002, 0.005, 0.01, 0.02, ..."""
    ticks, decade = [], 10 ** math.floor(math.log10(lo))
    while not ticks or ticks[-1] < hi:
        ticks += [m * decade for m in (1, 2, 5)]
        decade *= 10
    first = max(t for t in ticks if t <= lo)
    last = min(t for t in ticks if t >= hi)
    return [t for t in ticks if first <= t <= last]


def _label_groups(
    marks: list[tuple[float, float, str]],
) -> list[tuple[float, float, float, str]]:
    """Merge labels of points drawn on top of each other ("0.8 · 0.9"): (leftmost x,
    rightmost x, y, text), so a label beside the group clears all of its dots."""
    groups: list[list[tuple[float, float, str]]] = []
    for mark in marks:
        for group in groups:
            if abs(group[0][0] - mark[0]) < 12 and abs(group[0][1] - mark[1]) < 6:
                group.append(mark)
                break
        else:
            groups.append([mark])
    return [
        (min(m[0] for m in g), max(m[0] for m in g), g[0][1], " · ".join(sorted(m[2] for m in g)))
        for g in groups
    ]


def render(points: dict[str, list[dict]]) -> str:
    panels = [d for d in DATASETS if points.get(d)]
    pw, ph, left, top, gap = 270, 320, 64, 118, 48
    width = left + len(panels) * pw + (len(panels) - 1) * gap + 28
    height = top + ph + 64
    costs = [p["cost"] for d in panels for p in points[d]]
    accs = [p["accuracy"] for d in panels for p in points[d]]
    ticks = _ticks_125(min(costs) * 0.9, max(costs) * 1.1)
    x_lo, x_hi = ticks[0], ticks[-1]
    y_lo, y_hi = max(0, 10 * math.floor((min(accs) - 2) / 10)), 100

    def sx(cost: float, x0: float) -> float:
        return x0 + (math.log10(cost) - math.log10(x_lo)) / math.log10(x_hi / x_lo) * pw

    def sy(acc: float) -> float:
        return top + (y_hi - acc) / (y_hi - y_lo) * ph

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" class="viz" role="img" '
        'aria-labelledby="t d">',
        f"<style>{STYLE}</style>",
        '<title id="t">Cost per document vs scalar field accuracy</title>',
        '<desc id="d">One panel per dataset; each point is one eval config. Single-tier '
        "baselines and cascades are labelled by name or threshold.</desc>",
        f'<rect class="bg" width="{width}" height="{height}" rx="8"/>',
        f'<text class="title" x="{left}" y="30">Cost per document vs scalar field accuracy</text>',
        f'<text class="sub" x="{left}" y="50">Latest eval run per config and dataset · '
        "cost on a log scale · 20 invoices per dataset</text>",
    ]
    # Legend: two series, so a legend; every point is also labelled directly.
    lx = left
    for cls, name in (("base", "single tier (cheap, strong)"), ("cascade", "cascade (threshold)")):
        out.append(f'<circle class="{cls} ring" cx="{lx + 5}" cy="74" r="5"/>')
        out.append(f'<text class="legend" x="{lx + 15}" y="78">{name}</text>')
        lx += 15 + 7 * len(name) + 24

    for i, dataset in enumerate(panels):
        x0 = left + i * (pw + gap)
        out.append(f'<text class="panel" x="{x0}" y="{top - 14}">{dataset}</text>')
        for tick in ticks:
            x = sx(tick, x0)
            out.append(f'<line class="grid" x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{top + ph}"/>')
            out.append(
                f'<text class="tick" x="{x:.1f}" y="{top + ph + 16}" text-anchor="middle">'
                f"${tick:g}</text>"
            )
        for acc in range(int(y_lo), y_hi + 1, 10 if y_hi - y_lo > 30 else 5):
            y = sy(acc)
            out.append(f'<line class="grid" x1="{x0}" y1="{y:.1f}" x2="{x0 + pw}" y2="{y:.1f}"/>')
            if i == 0:
                out.append(
                    f'<text class="tick" x="{x0 - 8}" y="{y + 4:.1f}" '
                    f'text-anchor="end">{acc}%</text>'
                )
        out.append(
            f'<text class="axis" x="{x0 + pw / 2}" y="{top + ph + 36}" text-anchor="middle">'
            "cost per document (USD)</text>"
        )
        marks = []
        for p in sorted(points[dataset], key=lambda p: (p["cost"], p["accuracy"])):
            x, y = sx(p["cost"], x0), sy(p["accuracy"])
            cls = "cascade" if p["config"].startswith("cascade") else "base"
            out.append(
                f'<circle class="{cls} ring" cx="{x:.1f}" cy="{y:.1f}" r="5">'
                f"<title>{p['config']} · run {p['run']} · {p['accuracy']:.1f}% · "
                f"${p['cost']:.5f}/doc</title></circle>"
            )
            marks.append((x, y, SHORT[p["config"]]))
        out += _place_labels(_label_groups(marks), [(m[0], m[1]) for m in marks])
    out.append(
        f'<text class="axis" transform="translate(16 {top + ph / 2}) rotate(-90)" '
        'text-anchor="middle">scalar field accuracy</text>'
    )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _place_labels(labels: list[tuple[float, float, float, str]], dots: list[tuple[float, float]]):
    """Direct labels: the first spot (right, below, above, left, further below) that hits
    neither another label nor a point."""
    placed: list[tuple[float, float, float, float]] = []  # label boxes: x0, y0, x1, y1
    out = []
    for x_lo, x_hi, y, text in labels:
        w = 6.3 * len(text)
        x_mid = (x_lo + x_hi) / 2
        for x, dx, dy, anchor in ((x_hi, 9, 4, "start"), (x_mid, 0, 19, "middle"),
                                  (x_mid, 0, -10, "middle"), (x_lo, -9, 4, "end"),
                                  (x_mid, 0, 31, "middle")):  # fmt: skip
            tx, ty = x + dx, y + dy
            bx0 = tx - (w if anchor == "end" else w / 2 if anchor == "middle" else 0)
            box = (bx0, ty - 10, bx0 + w, ty + 2)
            clear = all(
                box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3] for b in placed
            ) and all(not (box[0] - 6 < px < box[2] + 6 and box[1] - 6 < py < box[3] + 6)
                      for px, py in dots)  # fmt: skip
            if clear:
                break
        placed.append(box)
        out.append(
            f'<text class="label" x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}">{text}</text>'
        )
    return out


def main() -> None:
    """The SVG goes to stdout (`make plot` saves it under docs/, which the eval container
    doesn't mount); the points behind it go to stderr."""
    with Session(get_engine()) as session:
        points = latest_points(session)
    sys.stdout.write(render(points))
    for dataset in DATASETS:
        for p in sorted(points.get(dataset, []), key=lambda p: p["cost"]):
            print(
                f"{dataset:16} {p['config']:12} run {p['run']:3} {p['accuracy']:5.1f}% "
                f"${p['cost']:.6f}/doc",
                file=sys.stderr,
            )


if __name__ == "__main__":
    main()
