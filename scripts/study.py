"""Drive the rerun: queue the matched runs, grade Longtail patches, and collect the score table."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading

from prepare import ROOT, TASKS, find_task

SCRIPTS = Path(__file__).resolve().parent
DRAWS = {"longtail-swe": ("original", "repeat"), "swe-bench-live": ("original",)}
COLUMNS = ("benchmark", "task_id", "model", "draw", "workflow", "solved", "seconds", "estimated_usd")
STOP_AFTER_FAILURES = 3


def cells(models, benchmarks):
    """Every run of the study, both workflows of an issue next to each other in the order the original used."""
    for model in models:
        for suite in benchmarks:
            for draw in DRAWS[suite]:
                for task in TASKS[suite]["tasks"]:
                    for arm in task.get("original_relative_order", ("plain", "settled")):
                        yield model, suite, task["id"], draw, arm


def folder(runs, model, suite, task, draw, arm):
    return runs / model / suite / task / draw / arm


def counts(record):
    """A run is a result when the session ended on its own or hit the deadline. Anything else is a mechanical
    failure (usage limit, transport, setup) and is set aside to be run again, as in the original study."""
    usage = record.get("usage") or {}
    return record.get("timed_out") or (usage.get("subtype") == "success" and not usage.get("is_error"))


def budget_reached(record, spent, args):
    """Why the queue should take no more runs after this one, or None. Runs already started are left to finish."""
    limit = record.get("limit") or {}
    if limit.get("using_overage") and not args.allow_overage:
        return "the account started using paid extra usage"
    used = limit.get("weekly_utilization")
    if used is not None and used >= args.stop_at_utilization:
        return f"the weekly limit is {used:.0%} used (stop level {args.stop_at_utilization:.0%})"
    if args.max_usd is not None and spent >= args.max_usd:
        return f"list-price usage reached ${spent:.2f} (cap ${args.max_usd:.2f})"
    return None


def run(args):
    todo = [cell for cell in cells(args.model, args.benchmark) if not (folder(args.runs, *cell) / "run.json").is_file()]
    print(f"{len(todo)} runs to do", flush=True)
    failures, stop, lock, spent, reason = [0], threading.Event(), threading.Lock(), [0.0], []

    def one(cell):
        if stop.is_set():
            return
        model, suite, task, draw, arm = cell
        target = folder(args.runs, *cell)
        if target.exists():  # left by an interrupted attempt
            shutil.rmtree(target)
        done = subprocess.run([sys.executable, str(SCRIPTS / "run-claude.py"), suite, task, model, arm, "--draw", draw,
                               "--output", str(args.runs), "--skills", str(args.skills)], capture_output=True, text=True)
        record = json.loads((target / "run.json").read_text()) if (target / "run.json").is_file() else None
        good = done.returncode == 0 and record is not None and counts(record)
        with lock:
            if good:
                failures[0] = 0
                spent[0] += (record.get("usage") or {}).get("total_cost_usd") or 0
                used = (record.get("limit") or {}).get("weekly_utilization")
                print(f"ok    {'/'.join(cell)} {record['seconds']:.0f}s  ${spent[0]:.2f} so far"
                      + (f", week {used:.0%} used" if used is not None else ""), flush=True)
                why = budget_reached(record, spent[0], args)
                if why and not stop.is_set():
                    reason.append(why)
                    stop.set()
                return
            failures[0] += 1
            kept = args.runs.parent / "failed" / "-".join(cell)
            kept.mkdir(parents=True, exist_ok=True)
            aside = kept / f"attempt-{len(list(kept.iterdir())) + 1}"
            if target.exists():
                shutil.move(str(target), str(aside))
            print(f"FAIL  {'/'.join(cell)} kept at {aside}: {(done.stderr or '').strip()[-300:]}", flush=True)
            if failures[0] >= STOP_AFTER_FAILURES and not stop.is_set():
                reason.append(f"{STOP_AFTER_FAILURES} failures in a row. Check the kept folders")
                stop.set()

    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        list(pool.map(one, todo))
    if stop.is_set():
        raise SystemExit(f"Stopped: {reason[0]}. Start again to go on with the runs that are left.")


def grade(args):
    for cell in cells(args.model, ["longtail-swe"]):
        model, suite, task, draw, arm = cell
        target = folder(args.runs, *cell)
        if not (target / "run.json").is_file() or (target / "grade" / "reward.txt").is_file():
            continue
        if (target / "grade").exists():
            shutil.rmtree(target / "grade")
        command = [sys.executable, str(SCRIPTS / "grade-longtail.py"), task, str(args.tasks / task / "fixtures"),
                   str(target / "candidate.patch"), str(target / "grade")]
        if find_task(suite, task)["needs_portable_python"]:
            if not args.portable_python:
                print(f"{'/'.join(cell)} skipped: needs --portable-python", flush=True)
                continue
            command += ["--portable-python", str(args.portable_python)]
        done = subprocess.run(command, capture_output=True, text=True)
        print(f"{'/'.join(cell)} -> {done.stdout.strip() or 'grader error: ' + done.stderr.strip()[-200:]}", flush=True)


def collect(args):
    rows, missing = [], 0
    for cell in cells(args.model, args.benchmark):
        target = folder(args.runs, *cell)
        reward = target / "grade" / "reward.txt"
        if not reward.is_file():
            missing += 1
            continue
        record = json.loads((target / "run.json").read_text())
        if record.get("fake_agent"):
            raise SystemExit(f"{target} was produced without a model and cannot be scored")
        cost = (record.get("usage") or {}).get("total_cost_usd")
        model, suite, task, draw, arm = cell
        rows.append([suite, task, model, draw, arm, reward.read_text().strip(), record["seconds"],
                     "" if cost is None else f"{cost:.6f}"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(COLUMNS)
        writer.writerows(rows)
    print(f"{len(rows)} scored runs written to {args.output}, {missing} cells not graded yet")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "grade", "collect"))
    parser.add_argument("--model", action="append", required=True, help="Repeat per model, in run order")
    parser.add_argument("--benchmark", action="append", choices=tuple(DRAWS))
    parser.add_argument("--runs", type=Path, default=ROOT / ".local/runs")
    parser.add_argument("--tasks", type=Path, default=ROOT / ".local/tasks")
    parser.add_argument("--skills", type=Path, default=ROOT / ".local/skills")
    parser.add_argument("--parallel", type=int, default=6)
    parser.add_argument("--stop-at-utilization", type=float, default=0.9, metavar="FRACTION",
                        help="Take no more runs once the account's weekly limit is this much used")
    parser.add_argument("--allow-overage", action="store_true", help="Keep going when the account uses paid extra usage")
    parser.add_argument("--max-usd", type=float, help="Take no more runs once list-price usage of this invocation reaches this")
    parser.add_argument("--portable-python", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "data/claude/scores.csv")
    options = parser.parse_args()
    options.benchmark = options.benchmark or list(DRAWS)
    {"run": run, "grade": grade, "collect": collect}[options.command](options)
