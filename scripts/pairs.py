"""Print the paired outcome of a one-pass score table: per benchmark, what each workflow solved alone and together."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

ARMS = ("plain", "settled")


def summary(path, model, draw="original"):
    cells = defaultdict(dict)
    with Path(path).open(newline="") as file:
        for row in csv.DictReader(file):
            if row["model"] == model and row["draw"] == draw:
                cells[row["benchmark"], row["task_id"]][row["workflow"]] = row
    out = {}
    for suite in sorted({suite for suite, _ in cells}):
        both = {task: arms for (name, task), arms in cells.items() if name == suite and len(arms) == len(ARMS)}
        solved = {arm: {task for task, arms in both.items() if arms[arm]["solved"] == "1"} for arm in ARMS}
        out[suite] = {
            "pairs": len(both),
            "both": len(solved["plain"] & solved["settled"]),
            "neither": len(both) - len(solved["plain"] | solved["settled"]),
            "plain_only": sorted(solved["plain"] - solved["settled"]),
            "settled_only": sorted(solved["settled"] - solved["plain"]),
            "workflows": {arm: {
                "solved": len(solved[arm]),
                "mean_minutes": round(sum(float(arms[arm]["seconds"]) for arms in both.values()) / 60 / len(both), 1),
                "usd": round(sum(float(arms[arm]["estimated_usd"] or 0) for arms in both.values()), 2),
            } for arm in ARMS},
        }
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scores", type=Path, help="Score table with the published columns and a US dollar cost")
    parser.add_argument("--model", required=True)
    parser.add_argument("--draw", default="original")
    args = parser.parse_args()
    print(json.dumps(summary(args.scores, args.model, args.draw), indent=2))
