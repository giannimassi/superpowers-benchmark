"""Render a score table as one HTML page: the paired comparison and the article's three charts."""

import argparse
import csv
import html
import math
from pathlib import Path
from statistics import median, quantiles

import summarize

ARM_LABELS = {"plain": "Plain", "settled": "Superpowers"}
WIDTH, HEIGHT, LEFT, RIGHT, TOP, BOTTOM = 720, 340, 56, 16, 20, 44
STYLE = """
:root{--surface:#fff;--text:#191919;--muted:#666;--grid:#e6e6e6;--s1:#257de0;--s2:#f47230}
@media (prefers-color-scheme:dark){:root{--surface:#191919;--text:#efefef;--muted:#9c9c9c;--grid:#383838;--s1:#338ced;--s2:#e76624}}
body{background:var(--surface);color:var(--text);font:15px/1.45 system-ui,sans-serif;max-width:760px;margin:32px auto;padding:0 16px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:36px 0 2px}p{color:var(--muted);margin:4px 0 12px}
svg{width:100%;height:auto;display:block}svg text{fill:var(--text);font:12px system-ui,sans-serif}
svg .muted{fill:var(--muted)}.grid{stroke:var(--grid);stroke-width:1}.plain{fill:var(--s1)}.settled{fill:var(--s2)}
.line{stroke:var(--text);stroke-width:2}.whisker{stroke:var(--muted);stroke-width:1.5}.ring{stroke:var(--surface);stroke-width:2}
.legend{display:flex;gap:18px;margin:6px 0;font-size:13px}.legend i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px}
table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}th,td{padding:5px 8px;border-bottom:1px solid var(--grid);text-align:right}
th:first-child,td:first-child{text-align:left}details{margin:6px 0}summary{cursor:pointer;color:var(--muted);font-size:13px}
"""


def only_draws(draws):
    """Keep only these passes over the issues, for a study that ran each issue once."""
    summarize.BENCHMARKS = {suite: tuple(draw for draw in kept if draw in draws)
                            for suite, kept in summarize.BENCHMARKS.items()}


def load(path, models, draws=None):
    """Read a score table with the published columns, for any model list. Every cell has to be present."""
    tasks, _ = summarize.load_data()  # checks the published table against the full design, so narrow after it
    if draws:
        only_draws(draws)
    expected = {(suite, task, model, draw, arm)
                for suite, draws in summarize.BENCHMARKS.items() for task in tasks[suite]
                for model in models for draw in draws for arm in summarize.ARMS}
    runs = {}
    with path.open(newline="") as file:
        for row in csv.DictReader(file):
            key = tuple(row[field] for field in ("benchmark", "task_id", "model", "draw", "workflow"))
            if row["model"] not in models or (draws and row["draw"] not in draws):
                continue
            if key not in expected or key in runs:
                raise ValueError(f"Unexpected or duplicate cell {key}")
            cost = next((row[name] for name in ("estimated_usd", "estimated_credits") if row.get(name)), "")
            runs[key] = summarize.Run(int(row["solved"]), float(row["seconds"]), float(cost) if cost else None)
    if missing := expected - runs.keys():
        raise ValueError(f"Missing {len(missing)} cells, including {min(missing)}")
    return tasks, runs


def box(values):
    """Quartiles, whiskers at the furthest point within 1.5 interquartile ranges, and the points beyond."""
    ordered = sorted(values)
    if len(ordered) == 1:
        low = mid = high = ordered[0]
    else:
        low, mid, high = quantiles(ordered, n=4, method="inclusive")
    reach = 1.5 * (high - low)
    inside = [value for value in ordered if low - reach <= value <= high + reach]
    return {"q1": low, "median": mid, "q3": high, "low": inside[0], "high": inside[-1],
            "outliers": [value for value in ordered if value < low - reach or value > high + reach], "n": len(ordered)}


def axis_top(value):
    """Smallest 1, 2 or 5 times a power of ten that gives four even steps covering the value."""
    step = 10 ** math.floor(math.log10(value / 4)) if value > 0 else 1
    for factor in (1, 2, 2.5, 5, 10):
        if step * factor * 4 >= value:
            return step * factor * 4
    return step * 40


def frame(top, unit, models, labels):
    """Grid, y labels and model names shared by the three charts. Returns the SVG parts and the two scales."""
    plot_width, plot_height = WIDTH - LEFT - RIGHT, HEIGHT - TOP - BOTTOM
    band = plot_width / len(models)

    def y(value):
        return TOP + plot_height * (1 - value / top)

    parts = []
    for tick in range(5):
        value = top * tick / 4
        parts.append(f'<line class="grid" x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y(value):.1f}" y2="{y(value):.1f}"/>')
        parts.append(f'<text class="muted" x="{LEFT - 8}" y="{y(value) + 4:.1f}" text-anchor="end">{value:g}{unit}</text>')
    for index, model in enumerate(models):
        parts.append(f'<text x="{LEFT + band * (index + 0.5):.1f}" y="{HEIGHT - 16}" text-anchor="middle">'
                     f'{html.escape(labels[model])}</text>')
    return parts, y, band


def svg(parts, label):
    return (f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{html.escape(label)}">'
            + "".join(parts) + "</svg>")


def bar_chart(rates, models, labels):
    parts, y, band = frame(100, "%", models, labels)
    width = min(72, band * 0.3)
    for index, model in enumerate(models):
        for slot, arm in enumerate(summarize.ARMS):
            value = 100 * rates[model][arm]
            x = LEFT + band * (index + 0.5) + (slot - 1) * (width + 2) + 1
            top, base = y(value), y(0)
            parts.append(
                f'<path class="{arm}" d="M{x:.1f},{base:.1f}V{top + 4:.1f}q0,-4 4,-4h{width - 8:.1f}q4,0 4,4V{base:.1f}Z">'
                f'<title>{html.escape(labels[model])}, {ARM_LABELS[arm]}: {value:.1f}% solved</title></path>')
            parts.append(f'<text x="{x + width / 2:.1f}" y="{top - 6:.1f}" text-anchor="middle">{value:.1f}%</text>')
    return svg(parts, "Issues solved by model and workflow")


def box_chart(stats, models, labels, unit, fmt, label):
    top = axis_top(max(max([s["high"], *s["outliers"]]) for by_arm in stats.values() for s in by_arm.values()))
    parts, y, band = frame(top, unit, models, labels)
    width = min(64, band * 0.26)
    for index, model in enumerate(models):
        for slot, arm in enumerate(summarize.ARMS):
            s = stats[model][arm]
            x = LEFT + band * (index + 0.5) + (slot - 1) * (width + 10) + 5
            mid = x + width / 2
            tip = (f'{html.escape(labels[model])}, {ARM_LABELS[arm]}: median {fmt(s["median"])}, '
                   f'middle half {fmt(s["q1"])} to {fmt(s["q3"])}, n={s["n"]}')
            parts.append(f'<line class="whisker" x1="{mid:.1f}" x2="{mid:.1f}" y1="{y(s["high"]):.1f}" y2="{y(s["low"]):.1f}"/>')
            parts.append(f'<rect class="{arm}" x="{x:.1f}" y="{y(s["q3"]):.1f}" width="{width:.1f}" rx="4" '
                         f'height="{max(2, y(s["q1"]) - y(s["q3"])):.1f}"><title>{tip}</title></rect>')
            parts.append(f'<line class="line" x1="{x:.1f}" x2="{x + width:.1f}" y1="{y(s["median"]):.1f}" y2="{y(s["median"]):.1f}"/>')
            for value in s["outliers"]:
                parts.append(f'<circle class="{arm} ring" cx="{mid:.1f}" cy="{y(value):.1f}" r="4">'
                             f'<title>{html.escape(labels[model])}, {ARM_LABELS[arm]}: {fmt(value)}</title></circle>')
            peak = max([s["high"], *s["outliers"]])
            parts.append(f'<text x="{mid:.1f}" y="{y(peak) - 9:.1f}" text-anchor="middle">{fmt(s["median"])}</text>')
    return svg(parts, label)


def table(head, rows):
    cells = "".join(f"<th>{html.escape(name)}</th>" for name in head)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(cell))}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{cells}</tr></thead><tbody>{body}</tbody></table>"


def spread(tasks, runs, models, pick):
    """One value per issue, model and workflow: the mean over that issue's draws, as in the pooled solve rate."""
    stats = {}
    for model in models:
        stats[model] = {}
        for arm in summarize.ARMS:
            values = []
            for suite, draws in summarize.BENCHMARKS.items():
                for task in tasks[suite]:
                    seen = [pick(runs[suite, task, model, draw, arm]) for draw in draws]
                    seen = [value for value in seen if value is not None]
                    if seen:
                        values.append(sum(seen) / len(seen))
            stats[model][arm] = box(values) if values else None
    return stats


def render(title, note, tasks, runs, models, labels, cost_unit):
    summarize.MODELS = tuple(models)
    report = summarize.pooled(tasks, runs)
    rates = {model: report["models"][model]["solve_rates"] for model in models}
    legend = ('<div class="legend">' + "".join(f'<span><i style="background:var(--s{slot})"></i>{name}</span>'
              for slot, name in enumerate(ARM_LABELS.values(), 1)) + "</div>")
    rows = []
    for model, row in {**report["models"], "Equal-model mean": report["equal_model_average"]}.items():
        low, high = row["repo_cluster_bootstrap_95pct_points"]
        rows.append([labels.get(model, model), f'{row["solve_rates"]["plain"]:.1%}', f'{row["solve_rates"]["settled"]:.1%}',
                     f'{row["difference_points"]:+.1f}', f"{low:+.1f} to {high:+.1f}"])
    minutes = spread(tasks, runs, models, lambda run: run.seconds / 60)
    cost = spread(tasks, runs, models, lambda run: run.credits)
    has_cost = all(s is not None for by_arm in cost.values() for s in by_arm.values())

    def box_rows(stats, fmt):
        return [[labels[m], ARM_LABELS[a], fmt(s["median"]), fmt(s["q1"]), fmt(s["q3"]), s["n"]]
                for m in models for a, s in stats[m].items()]

    def minutes_fmt(value):
        return f"{value:.1f}"

    def cost_fmt(value):
        return f"{value:.2f}"

    out = [f"<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>{html.escape(title)}</title>"
           f"<style>{STYLE}</style></head><body><h1>{html.escape(title)}</h1><p>{html.escape(note)}</p>",
           "<h2>Issues solved</h2><p>Share of the 42 issues solved, each issue weighted equally. "
           "Change is Superpowers minus plain, with a 95% interval from resampling repositories.</p>",
           legend, bar_chart(rates, models, labels),
           table(["Model", "Plain", "Superpowers", "Change (pp)", "95% interval (pp)"], rows),
           "<h2>Runtime per issue</h2><p>Minutes of agent wall clock. The line is the median, the box the middle half, "
           "the whiskers the rest within 1.5 box heights, dots beyond. Numbers are medians.</p>",
           legend, box_chart(minutes, models, labels, "", minutes_fmt, "Runtime in minutes per issue"),
           "<details><summary>Runtime table (minutes)</summary>"
           + table(["Model", "Workflow", "Median", "Q1", "Q3", "Issues"], box_rows(minutes, minutes_fmt)) + "</details>"]
    if has_cost:
        out += [f"<h2>Estimated cost per issue</h2><p>{html.escape(cost_unit)} per issue, main session plus subagents, "
                "for issues with a complete usage record. Numbers are medians.</p>", legend,
                box_chart(cost, models, labels, "", cost_fmt, f"Estimated cost per issue in {cost_unit}"),
                f"<details><summary>Cost table ({html.escape(cost_unit)})</summary>"
                + table(["Model", "Workflow", "Median", "Q1", "Q3", "Issues"], box_rows(cost, cost_fmt)) + "</details>"]
    return "".join(out) + "</body></html>"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scores", type=Path, help="Score table with the published columns")
    parser.add_argument("output", type=Path, help="HTML file to write")
    parser.add_argument("--model", action="append", required=True, metavar="ID=LABEL", help="Repeat per model, in chart order")
    parser.add_argument("--draw", action="append", choices=("original", "repeat"),
                        help="Only these passes over the issues; default is both passes of the original design")
    parser.add_argument("--title", default="Superpowers benchmark")
    parser.add_argument("--note", default="")
    parser.add_argument("--cost-unit", default="US dollars")
    args = parser.parse_args()
    names = dict(item.split("=", 1) if "=" in item else (item, item) for item in args.model)
    roster, cells = load(args.scores.resolve(), list(names), args.draw)
    args.output.write_text(render(args.title, args.note, roster, cells, list(names), names, args.cost_unit))
    print(args.output)
