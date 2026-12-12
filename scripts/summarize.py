"""Rebuild paired comparisons from the published scores and task roster."""

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from random import Random
from statistics import mean, median
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS = {"longtail-swe": ("original", "repeat"), "swe-bench-live": ("original",)}
MODELS = ("gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna")
ARMS = ("plain", "settled")


class Run(NamedTuple):
    solved: int
    seconds: float
    credits: float | None


def load_data():
    manifest = json.loads((ROOT / "data/tasks.json").read_text())
    tasks = {}
    for suite in BENCHMARKS:
        rows = manifest[suite]["tasks"]
        tasks[suite] = {t["id"]: t["repo"] for t in rows}
        if len(rows) != len(tasks[suite]):
            raise ValueError(f"Duplicate task in {suite}")
    expected = {(suite, task, model, draw, arm)
                for suite, draws in BENCHMARKS.items() for task in tasks[suite]
                for model in MODELS for draw in draws for arm in ARMS}
    runs = {}
    with (ROOT / "data/scores.csv").open(newline="") as file:
        for row in csv.DictReader(file):
            key = tuple(row[field] for field in ("benchmark", "task_id", "model", "draw", "workflow"))
            if key not in expected or key in runs:
                raise ValueError(f"Unexpected or duplicate cell {key}")
            solved, seconds = int(row["solved"]), float(row["seconds"])
            credits = float(row["estimated_credits"]) if row["estimated_credits"] else None
            if solved not in (0, 1) or not math.isfinite(seconds) or seconds <= 0:
                raise ValueError(f"Invalid score or duration for {key}")
            if credits is not None and (not math.isfinite(credits) or credits < 0):
                raise ValueError(f"Invalid credit estimate for {key}")
            runs[key] = Run(solved, seconds, credits)
    if missing := expected - runs.keys():
        raise ValueError(f"Missing {len(missing)} cells, including {min(missing)}")
    return tasks, runs


def by_draw(tasks, runs):
    results = {}
    for suite, draws in BENCHMARKS.items():
        for model in MODELS:
            for draw in draws:
                pairs = [{arm: runs[suite, task, model, draw, arm] for arm in ARMS} for task in tasks[suite]]
                complete = [pair for pair in pairs if all(run.credits is not None for run in pair.values())]
                results[f"{suite}/{model}/{draw}"] = {
                    "issues": len(pairs),
                    "both_solved": sum(all(run.solved for run in pair.values()) for pair in pairs),
                    "plain_only": sum(pair["plain"].solved > pair["settled"].solved for pair in pairs),
                    "settled_only": sum(pair["settled"].solved > pair["plain"].solved for pair in pairs),
                    "matched_credit_pairs": len(complete),
                    "workflows": {arm: {
                        "solved": sum(pair[arm].solved for pair in pairs),
                        "median_seconds": median(pair[arm].seconds for pair in pairs),
                        "complete_credit_runs": sum(pair[arm].credits is not None for pair in pairs),
                        "median_matched_estimated_credits": median(pair[arm].credits for pair in complete)
                        if complete else None,
                    } for arm in ARMS},
                }
    return results


def pooled(tasks, runs):
    issue_count = sum(map(len, tasks.values()))
    issues = {suite: len(tasks[suite]) for suite in BENCHMARKS}
    task_rates = {
        (suite, task, model, arm): mean(runs[suite, task, model, draw, arm].solved for draw in draws)
        for suite, draws in BENCHMARKS.items() for task in tasks[suite] for model in MODELS for arm in ARMS
    }
    clusters = {}
    for suite in BENCHMARKS:
        groups = defaultdict(list)
        for task, repo in sorted(tasks[suite].items()):
            groups[repo].append(task)
        clusters[suite] = list(groups.values())
    effects = {(suite, task, model): task_rates[suite, task, model, "settled"] - task_rates[suite, task, model, "plain"]
               for suite in BENCHMARKS for task in tasks[suite] for model in MODELS}
    rng = Random(147)
    bootstrap = {model: [] for model in MODELS}
    for _ in range(10_000):
        sampled = {suite: [task for group in rng.choices(groups, k=len(groups)) for task in group]
                   for suite, groups in clusters.items()}
        for model in MODELS:
            effect = sum(issues[suite] / issue_count * mean(effects[suite, task, model] for task in sample)
                         for suite, sample in sampled.items())
            bootstrap[model].append(effect)

    def interval(values):
        ordered = sorted(values)
        return [100 * ordered[250], 100 * ordered[9749]]

    models = {}
    for model in MODELS:
        solve_rates = {arm: mean(task_rates[suite, task, model, arm]
                                 for suite in BENCHMARKS for task in tasks[suite]) for arm in ARMS}
        suite_rates = {suite: {arm: mean(task_rates[suite, task, model, arm] for task in tasks[suite])
                               for arm in ARMS} for suite in BENCHMARKS}
        models[model] = {
            "solve_rates": solve_rates,
            "benchmark_rates": suite_rates,
            "difference_points": 100 * (solve_rates["settled"] - solve_rates["plain"]),
            "repo_cluster_bootstrap_95pct_points": interval(bootstrap[model]),
        }
    average = {arm: mean(result["solve_rates"][arm] for result in models.values()) for arm in ARMS}
    return {
        "issues": issues,
        "models": models,
        "equal_model_average": {
            "solve_rates": average,
            "difference_points": 100 * (average["settled"] - average["plain"]),
            "repo_cluster_bootstrap_95pct_points": interval(map(mean, zip(*(bootstrap[m] for m in MODELS), strict=True))),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the complete machine-readable summary")
    args = parser.parse_args()
    tasks, runs = load_data()
    report = pooled(tasks, runs)
    if args.json:
        payload = {"scored_runs": len(runs), "by_draw": by_draw(tasks, runs), "pooled": report}
        print(json.dumps(payload, indent=2))
        return
    print(f"{len(runs)} scores across {sum(report['issues'].values())} issues\n")
    print(f"{'Model':<18} {'Plain':>8} {'Settled':>8} {'Δ (pp)':>8}   95% interval (pp)")
    for model, row in {**report["models"], "Equal-model mean": report["equal_model_average"]}.items():
        rates = row["solve_rates"]
        low, high = row["repo_cluster_bootstrap_95pct_points"]
        print(f"{model:<18} {rates['plain']:>8.1%} {rates['settled']:>8.1%} "
              f"{row['difference_points']:>+8.1f}   [{low:+.1f}, {high:+.1f}]")


if __name__ == "__main__":
    main()
