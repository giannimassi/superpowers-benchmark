"""Put several runs of the habits suite side by side.

Each --run names a model label and one or more summary.json files written by the suite's collect.py;
a later file replaces the cases it contains (the suite's published run was partly rerun that way).
Writes one CSV row per label, case and arm, and prints per-label totals as JSON.
"""

import argparse
import csv
import json
from pathlib import Path
import statistics
import sys

FIELDS = ("label", "case", "arm", "runs", "score", "outcome_rate", "process_rate", "solved_rate",
          "cost_usd", "turns", "seconds", "runs_with_skill", "runs_that_ran_tests", "errors", "delta", "delta_lo", "delta_hi")


def load(paths):
    """Cases keyed by name, each arm also carrying the mean wall-clock seconds from the raw result beside the summary."""
    cases = {}
    for path in paths:
        raw = {case["name"]: case["arms"] for case in
               json.loads(Path(path).with_name("aggregate-result.json").read_text())["cases"]}
        for case in json.loads(Path(path).read_text())["cases"]:
            for arm, summary in case["arms"].items():
                summary["secondsMean"] = statistics.fmean(run["durationSeconds"] for run in raw[case["case"]][arm])
            cases[case["case"]] = case
    return cases


def rate(block):
    return None if not block or not block.get("of") else block["rate"]


def rows(label, cases):
    for name in sorted(cases):
        case = cases[name]
        for arm in ("with", "without"):
            a = case["arms"][arm]
            low, high = case.get("deltaCi95") or (None, None)
            yield {
                "label": label, "case": name, "arm": arm, "runs": a["runs"], "score": a["scoreMean"],
                "outcome_rate": rate(a.get("outcome")), "process_rate": rate(a.get("process")),
                "solved_rate": a["solved"] / a["runs"] if a["runs"] else None,
                "cost_usd": a["costMean"], "turns": a["turnsMean"], "seconds": round(a["secondsMean"], 1),
                "runs_with_skill": max(a["runsWithSkill"].values(), default=0),
                "runs_that_ran_tests": a["runsThatRanTests"], "errors": len(a["errors"]),
                "delta": case["delta"], "delta_lo": low, "delta_hi": high,
            }


def totals(cases):
    """Macro averages over cases, so a case counts once whatever its number of graders."""
    arm = lambda name, key: [case["arms"][name][key] for case in cases.values()]
    with_cost, without_cost = arm("with", "costMean"), arm("without", "costMean")
    with_turns, without_turns = arm("with", "turnsMean"), arm("without", "turnsMean")
    with_seconds, without_seconds = arm("with", "secondsMean"), arm("without", "secondsMean")
    deltas = [case["delta"] for case in cases.values()]

    def kind(key, name):  # mean pass rate over the cases that have graders of this kind
        rates = [rate(case["arms"][name].get(key)) for case in cases.values()]
        return statistics.fmean(r for r in rates if r is not None)
    clear = lambda sign: sorted(name for name, case in cases.items()
                                if case.get("deltaCi95") and sign * case["deltaCi95"][0 if sign > 0 else 1] > 0)
    return {
        "cases": len(cases),
        "runs": sum(case["arms"][name]["runs"] for case in cases.values() for name in ("with", "without")),
        "errors": sum(len(case["arms"][name]["errors"]) for case in cases.values() for name in ("with", "without")),
        "score_with": statistics.fmean(arm("with", "scoreMean")),
        "score_without": statistics.fmean(arm("without", "scoreMean")),
        "mean_delta": statistics.fmean(deltas),
        "outcome_with": kind("outcome", "with"), "outcome_without": kind("outcome", "without"),
        "process_with": kind("process", "with"), "process_without": kind("process", "without"),
        "cases_clearly_better_with": clear(1),
        "cases_clearly_worse_with": clear(-1),
        "cost_ratio_of_sums": sum(with_cost) / sum(without_cost),
        "cost_ratio_mean_per_case": statistics.fmean(w / o for w, o in zip(with_cost, without_cost)),
        "turns_ratio_of_sums": sum(with_turns) / sum(without_turns),
        "seconds_ratio_of_sums": sum(with_seconds) / sum(without_seconds),
        "seconds_per_run_with": statistics.fmean(with_seconds),
        "seconds_per_run_without": statistics.fmean(without_seconds),
        "cost_usd_per_run_with": statistics.fmean(with_cost),
        "cost_usd_per_run_without": statistics.fmean(without_cost),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="append", required=True, metavar="LABEL=summary.json[,summary.json]")
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args()
    out, table = {}, []
    for spec in args.run:
        label, paths = spec.split("=", 1)
        cases = load(paths.split(","))
        out[label] = totals(cases)
        table.extend(rows(label, cases))
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", newline="") as file:
            writer = csv.DictWriter(file, FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)
    json.dump(out, sys.stdout, indent=1)
    print()
