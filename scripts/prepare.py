"""Prepare one task from the pinned public sources or render an exact prompt prefix."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
TASKS = json.loads((ROOT / "data/tasks.json").read_text())
WORKFLOW = json.loads((ROOT / "workflows/manifest.json").read_text())
LONGTAIL_GRADER_FILES = ("tests/test.sh", "tests/test.patch", "tests/grade.py", "tests/config.json")
LIVE_GRADER_FIELDS = (
    "created_at", "instance_id", "repo", "base_commit", "patch", "test_patch",
    "test_cmds", "rebuild_cmds", "print_cmds", "log_parser", "parser", "FAIL_TO_PASS", "PASS_TO_PASS",
)


def find_task(suite, task_id):
    return next((task for task in TASKS[suite]["tasks"] if task["id"] == task_id), None)


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def fetch(url):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=45) as response:
        return response.read()


def longtail_source(task):
    return f"https://hub.harborframework.com/api/tasks/longtail-swe/{task['id']}/{task['harbor_task_revision']}/files"


def live_source(task):
    source = TASKS["swe-bench-live"]["sources"][task["split"]]
    return (f"https://huggingface.co/datasets/{source['dataset']}/resolve/"
            f"{source['revision']}/data/{task['split']}-00000-of-00001.parquet")


def write_new(path, payload):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "wb") as output:
        output.write(payload)


def longtail_input(task, output, for_grading):
    base_url = longtail_source(task)
    if for_grading:
        output.mkdir(mode=0o700, parents=True, exist_ok=False)
        for file in LONGTAIL_GRADER_FILES:
            write_new(output / file, fetch(f"{base_url}/{file}"))
        return
    payload = fetch(f"{base_url}/instruction.md")
    if digest(payload) != task["instruction_sha256"]:
        raise ValueError("Published instruction digest mismatch")
    write_new(output, payload)


def live_grader_input(task, parquet, output):
    from pyarrow.parquet import ParquetFile

    parquet = ParquetFile(parquet)
    selected = [field for field in LIVE_GRADER_FIELDS if field in parquet.schema_arrow.names]
    index = task["row_index"]
    for group in range(parquet.num_row_groups):
        count = parquet.metadata.row_group(group).num_rows
        if index < count:
            row = parquet.read_row_group(group, columns=selected).slice(index, 1).to_pylist()[0]
            break
        index -= count
    else:
        raise ValueError("Dataset row index is outside the pinned split")
    if any(row[key] != task[key] for key in ("instance_id", "base_commit")):
        raise ValueError("Dataset row does not match the frozen manifest")
    if any(not row.get(field) for field in ("test_patch", "patch", "FAIL_TO_PASS")):
        raise ValueError("Grading fields are missing")
    row["docker_image"] = task["image"]
    write_new(output, (json.dumps(row, default=str) + "\n").encode())


def live_statement(task):
    path = ROOT / "data/swe-bench-live-statements" / f"{task['id']}.md"
    payload = path.read_bytes()
    if digest(payload) != task["coding_statement_sha256"]:
        raise ValueError("Archived statement digest mismatch")
    return payload


def prompt_prefix(arm, model):
    template = (ROOT / "workflows" / f"{arm}.txt").read_bytes()
    prefix = template.replace(b"{model_name}", WORKFLOW["models"][model].encode())
    if digest(prefix) != WORKFLOW["prompt_prefix_sha256"][arm][model]:
        raise ValueError("Prompt prefix digest mismatch")
    return prefix


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for verb in ("show", "source-url", "statement", "grader-input", "reference"):
        command = commands.add_parser(verb)
        command.add_argument("benchmark", choices=("longtail-swe", "swe-bench-live"))
        command.add_argument("task")
        if verb in ("statement", "grader-input", "reference"):
            command.add_argument("output", type=Path)
        if verb == "grader-input":
            command.add_argument("--parquet", type=Path, help="Pinned Parquet file for SWE-bench-Live only")
    render = commands.add_parser("prompt")
    render.add_argument("workflow", choices=WORKFLOW["prompt_prefix_sha256"])
    render.add_argument("model", choices=WORKFLOW["models"])
    render.add_argument("statement", type=Path)
    args = parser.parse_args()
    if args.command == "prompt":
        sys.stdout.buffer.write(prompt_prefix(args.workflow, args.model) + args.statement.read_bytes())
        return
    task = find_task(args.benchmark, args.task)
    if task is None:
        parser.error("Task is absent from the frozen roster")
    longtail = args.benchmark == "longtail-swe"
    if args.command == "show":
        print(json.dumps(task, indent=2))
    elif args.command == "source-url":
        print(longtail_source(task) if longtail else live_source(task))
    elif args.command == "reference":
        if not longtail:
            parser.error("Use the upstream gold-patch command for SWE-bench-Live")
        write_new(args.output, fetch(f"{longtail_source(task)}/solution/gold.patch"))
    elif longtail:
        longtail_input(task, args.output, args.command == "grader-input")
    elif args.command == "statement":
        write_new(args.output, live_statement(task))
    else:
        if not args.parquet:
            parser.error("Provide the pinned Parquet file with --parquet")
        live_grader_input(task, args.parquet, args.output)


if __name__ == "__main__":
    main()
