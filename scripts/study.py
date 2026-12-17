"""Drive the rerun: queue the matched runs, grade Longtail patches, and collect the score table."""

import importlib.util
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading

from prepare import ROOT, TASKS, find_task

SCRIPTS = Path(__file__).resolve().parent
DRAWS = {"longtail-swe": ("original", "repeat"), "swe-bench-live": ("original",)}
COLUMNS = ("benchmark", "task_id", "model", "draw", "workflow", "solved", "seconds", "estimated_usd")
STOP_AFTER_FAILURES = 3


def cells(models, benchmarks, draws=None):
    """Every run of the study, both workflows of an issue next to each other in the order the original used.
    With draws given, only those passes over the issues (the original ran the Longtail issues twice)."""
    for model in models:
        for suite in benchmarks:
            for draw in DRAWS[suite]:
                if draws and draw not in draws:
                    continue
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


def slots(level, args):
    """How many runs may be in flight at this weekly usage level: none from the stop level on, one from the taper
    level on, so that runs still in flight cannot carry the account far past the stop level."""
    if level is not None and level >= args.stop_at_utilization:
        return 0
    if level is not None and level >= args.taper_at:
        return 1
    return args.parallel


def runner():
    """The single-run script as a module, for the functions that read a session log."""
    spec = importlib.util.spec_from_file_location("run_claude", SCRIPTS / "run-claude.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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
    todo = [cell for cell in cells(args.model, args.benchmark, args.draw) if not (folder(args.runs, *cell) / "run.json").is_file()]
    print(f"{len(todo)} runs to do", flush=True)
    failures, stop, lock, spent, reason = [0], threading.Event(), threading.Lock(), [0.0], []
    level, flying, gate, read_limit = [None], {}, threading.Condition(lock), runner().limit

    def freshest():
        """The highest weekly level seen so far, in finished runs and in the logs of the runs in flight."""
        seen = [level[0]] + [(read_limit(log) or {}).get("weekly_utilization") for log in flying.values() if log.is_file()]
        seen = [value for value in seen if value is not None]
        return max(seen) if seen else None

    def one(cell):
        target = folder(args.runs, *cell)
        with gate:
            while not stop.is_set():
                now = freshest()
                free = slots(now, args)
                if free == 0:
                    reason.append(f"the weekly limit is {now:.0%} used (stop level {args.stop_at_utilization:.0%})")
                    stop.set()
                    gate.notify_all()
                elif len(flying) < free:
                    break
                else:
                    gate.wait(60)
            if stop.is_set():
                return
            flying[cell] = target / "claude.jsonl"
        try:
            launch(cell, target)
        finally:
            with gate:
                flying.pop(cell, None)
                gate.notify_all()

    def launch(cell, target):
        model, suite, task, draw, arm = cell
        if target.exists():  # left by an interrupted attempt
            shutil.rmtree(target)
        done = subprocess.run([sys.executable, str(SCRIPTS / "run-claude.py"), suite, task, model, arm, "--draw", draw,
                               "--output", str(args.runs), "--skills", str(args.skills),
                               "--deadline-minutes", f"{args.deadline_minutes:g}",
                               *(["--allow-overage"] if args.allow_overage else [])], capture_output=True, text=True)
        record = json.loads((target / "run.json").read_text()) if (target / "run.json").is_file() else None
        good = done.returncode == 0 and record is not None and counts(record)
        with lock:
            used = ((record or {}).get("limit") or {}).get("weekly_utilization")
            if used is not None:
                level[0] = used if level[0] is None else max(level[0], used)
            if not good and record is not None:  # a voided run still says where the account stands
                why = budget_reached(record, spent[0], args)
                if why and not stop.is_set():
                    reason.append(why)
                    stop.set()
            if good:
                failures[0] = 0
                spent[0] += (record.get("usage") or {}).get("total_cost_usd") or 0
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
    for cell in cells(args.model, [suite for suite in args.benchmark if suite == "longtail-swe"], args.draw):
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
    if "swe-bench-live" in args.benchmark:
        grade_live(args)


def touched(patch):
    """Paths a patch changes."""
    names = re.findall(r"^(?:--- a/|\+\+\+ b/)(.+)$", patch, flags=re.MULTILINE)
    return {name.split("\t", 1)[0] for name in names}


def without_paths(patch, paths):
    """The patch without the file sections that touch one of the paths."""
    keep = []
    for section in re.split(r"(?m)^(?=diff --git )", patch):
        header = re.match(r"diff --git a/(.+?) b/(.+)\n", section)
        if not (header and (header.group(1) in paths or header.group(2) in paths)):
            keep.append(section)
    return "".join(keep)


def grade_live(args):
    """SWE-bench-Live goes through the pinned upstream evaluator, one batch per model and workflow. As in the original
    study, the agent's changes to the acceptance test files are left out when its patch is applied."""
    if not args.live_dataset.is_file():
        print(f"swe-bench-live skipped: no grading records at {args.live_dataset}", flush=True)
        return
    rows = {row["instance_id"]: row for row in map(json.loads, args.live_dataset.read_text().splitlines())}
    # The evaluator prunes untagged images after every instance, and an image pulled by digest has no tag.
    for suite in DRAWS:
        for task in TASKS[suite]["tasks"]:
            subprocess.run(["docker", "tag", task["image"], f"spb-task:{task['id']}"], capture_output=True)
    for model in args.model:
        for arm in ("plain", "settled"):
            batch, predictions = {}, {}
            for task in TASKS["swe-bench-live"]["tasks"]:
                target = folder(args.runs, model, "swe-bench-live", task["id"], "original", arm)
                name = f"{model}/swe-bench-live/{task['id']}/original/{arm}"
                if not (target / "run.json").is_file() or (target / "grade" / "reward.txt").is_file():
                    continue
                candidate = (target / "candidate.patch").read_text(errors="replace")
                patch = without_paths(candidate, touched(rows[task["instance_id"]]["test_patch"]))
                if (target / "grade").exists():
                    shutil.rmtree(target / "grade")
                (target / "grade").mkdir()
                (target / "grade" / "graded.patch").write_text(patch)
                if not patch.strip():
                    # The evaluator skips empty predictions. The base fails the acceptance tests (checked as a control).
                    (target / "grade" / "reward.txt").write_text("0\n")
                    print(f"{name} -> 0 (nothing to apply)", flush=True)
                    continue
                batch[task["instance_id"]] = (name, target)
                predictions[task["instance_id"]] = {"model_patch": patch}
            if not batch:
                continue
            work = args.runs.parent / "live-grade" / model / arm
            if work.exists():
                shutil.rmtree(work)
            work.mkdir(parents=True)
            (work / "predictions.json").write_text(json.dumps(predictions))
            done = subprocess.run(
                [str(args.live_python), "-m", "evaluation.evaluation", "--dataset", str(args.live_dataset.resolve()),
                 "--patch_dir", str((work / "predictions.json").resolve()), "--platform", "linux",
                 "--workers", str(args.live_workers), "--output_dir", str((work / "out").resolve()), "--overwrite", "1"],
                cwd=args.live_evaluator, capture_output=True, text=True)
            (work / "console.log").write_text(done.stdout + done.stderr)
            results = json.loads((work / "out" / "results.json").read_text()) if (work / "out" / "results.json").is_file() else {}
            for instance, (name, target) in batch.items():
                if instance in results.get("success_ids", ()):
                    reward = "1"
                elif instance in results.get("failure_ids", ()):
                    reward = "0"
                else:  # left ungraded, so the next grade call tries again
                    shutil.rmtree(target / "grade")
                    print(f"{name} -> grader error, see {work / 'console.log'}", flush=True)
                    continue
                if (work / "out" / instance).is_dir():
                    shutil.copytree(work / "out" / instance, target / "grade" / "evaluator")
                (target / "grade" / "reward.txt").write_text(reward + "\n")
                print(f"{name} -> {reward}", flush=True)


def status(args):
    """Where the study stands: runs done, graded and solved per model and workflow, list-price usage, weekly limit."""
    newest = None
    for model in args.model:
        for arm in ("plain", "settled"):
            total = done = graded = solved = 0
            spent = seconds = 0.0
            for cell in cells([model], args.benchmark, args.draw):
                if cell[4] != arm:
                    continue
                total += 1
                target = folder(args.runs, *cell)
                if not (target / "run.json").is_file():
                    continue
                record = json.loads((target / "run.json").read_text())
                done += 1
                spent += (record.get("usage") or {}).get("total_cost_usd") or 0
                seconds += record["seconds"]
                stamp = (target / "run.json").stat().st_mtime
                if record.get("limit") and (newest is None or stamp > newest[0]):
                    newest = (stamp, record["limit"])
                reward = target / "grade" / "reward.txt"
                if reward.is_file():
                    graded += 1
                    solved += reward.read_text().strip() == "1"
            mean = f", {seconds / done / 60:.1f} min and ${spent / done:.2f} per run" if done else ""
            print(f"{model} {arm}: {done}/{total} run, {solved}/{graded} graded runs solved, ${spent:.2f}{mean}")
    failed = args.runs.parent / "failed"
    print(f"attempts set aside as mechanical failures: {len(list(failed.glob('*/attempt-*'))) if failed.is_dir() else 0}")
    if newest:
        used = newest[1].get("weekly_utilization")
        print(f"weekly limit at the newest run: {'unknown' if used is None else format(used, '.0%')} used, "
              f"paid extra usage {'in use' if newest[1].get('using_overage') else 'not in use'}")


def collect(args):
    rows, missing = [], 0
    for cell in cells(args.model, args.benchmark, args.draw):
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
    parser.add_argument("command", choices=("run", "grade", "collect", "status"))
    parser.add_argument("--model", action="append", required=True, help="Repeat per model, in run order")
    parser.add_argument("--benchmark", action="append", choices=tuple(DRAWS), help="Repeat per benchmark, in run order")
    parser.add_argument("--draw", action="append", choices=("original", "repeat"),
                        help="Only these passes over the issues; default is the original design")
    parser.add_argument("--runs", type=Path, default=ROOT / ".local/runs")
    parser.add_argument("--tasks", type=Path, default=ROOT / ".local/tasks")
    parser.add_argument("--skills", type=Path, default=ROOT / ".local/skills")
    parser.add_argument("--parallel", type=int, default=6)
    parser.add_argument("--stop-at-utilization", type=float, default=0.9, metavar="FRACTION",
                        help="Take no more runs once the account's weekly limit is this much used")
    parser.add_argument("--taper-at", type=float, default=0.8,
                        help="From this share of the weekly limit on, one run at a time")
    parser.add_argument("--allow-overage", action="store_true", help="Keep going when the account uses paid extra usage")
    parser.add_argument("--deadline-minutes", type=float, default=60, help="Time each run gets before it is stopped and graded")
    parser.add_argument("--max-usd", type=float, help="Take no more runs once list-price usage of this invocation reaches this")
    parser.add_argument("--portable-python", type=Path)
    parser.add_argument("--live-dataset", type=Path, default=ROOT / ".local/live/grading.jsonl",
                        help="SWE-bench-Live grading records made with prepare.py grader-input, one per line")
    parser.add_argument("--live-evaluator", type=Path, default=ROOT / ".local/live/src",
                        help="Checkout of the pinned SWE-bench-Live evaluator")
    parser.add_argument("--live-python", type=Path, default=ROOT / ".local/live/env/bin/python",
                        help="Python with that evaluator installed")
    parser.add_argument("--live-workers", type=int, default=1)
    parser.add_argument("--output", type=Path, default=ROOT / "data/claude/scores.csv")
    options = parser.parse_args()
    options.benchmark = options.benchmark or list(DRAWS)
    {"run": run, "grade": grade, "collect": collect, "status": status}[options.command](options)
