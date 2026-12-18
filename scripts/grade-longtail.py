"""Grade a patch with the published Longtail verifier in a separate Docker container."""

import argparse
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from prepare import LONGTAIL_GRADER_FILES, TASKS, find_task

EXCLUDES = (
    "test/**", "tests/**", "spec/**", "ci/**", "**/test/**", "**/tests/**",
    "**/__tests__/**", "**/*.test.*", "**/*.spec.*", "**/test_*", "**/*_test.*",
    "**/*Test.*", "docs/superpowers/**", ".superpowers/**", ".agents/**",
)

VERIFY = r"""
set -euo pipefail
if ! command -v python3 >/dev/null && [ -x /opt/benchmark/py/bin/python3 ]; then
    PATH="$PATH:/opt/benchmark/py/bin"
fi
command -v python3 >/dev/null
git -c safe.directory="$PWD" rev-parse --verify HEAD | grep -Fx -- "$EXPECTED_BASE"
git config --global --add safe.directory "$PWD"
git restore --source="$EXPECTED_BASE" --staged --worktree -- .
if [ -s /candidate.patch ]; then
    git apply --check "$@" /candidate.patch
    git apply --numstat "$@" /candidate.patch > /logs/verifier/applied-paths.txt
    git apply "$@" /candidate.patch
fi
touch /logs/verifier/applied-paths.txt
timeout 3600 bash /tests/test.sh
test -s /logs/verifier/report.json
"""


def patch_paths(path):

    headers = re.findall(r"^(?:--- a/|\+\+\+ b/)(.+)$", path.read_text(), flags=re.MULTILINE)
    return sorted({name.split("\t", 1)[0] for name in headers})


def grade(task, fixtures, patch, output, portable_python, also_exclude=()):
    if task["needs_portable_python"] and (portable_python is None or not (portable_python / "bin/python3").is_file()):
        raise ValueError("This task requires the pinned standalone Python runtime")
    for file in LONGTAIL_GRADER_FILES:
        if not (fixtures / file).is_file():
            raise ValueError(f"Missing upstream verifier file {file}")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="superpowers-grader-", dir="/tmp") as temp:
        scratch = Path(temp)
        # Rootless Docker needs to traverse the bind mount's parent directory.
        scratch.chmod(0o711)
        tests, logs = scratch / "tests", scratch / "logs"
        tests.mkdir()
        tests.chmod(0o755)
        for file in LONGTAIL_GRADER_FILES:
            destination = scratch / file
            shutil.copyfile(fixtures / file, destination)
            destination.chmod(0o644)
        logs.mkdir()
        logs.chmod(0o777)
        candidate = scratch / "candidate.patch"
        shutil.copyfile(patch, candidate)
        candidate.chmod(0o644)
        excludes = [*EXCLUDES, *also_exclude, *patch_paths(tests / "test.patch")]
        if task["language"] == "Swift":
            excludes.extend(TASKS["longtail-swe"]["additional_swift_test_exclusions"])
        rules = [*(f"--exclude={p}" for p in excludes), "--include=*"]
        command = [
            "docker", "run", "--rm", "--pull=missing", "--platform=linux/amd64", "--network=none",
            "--memory=8g", "--cpus=2", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--mount", f"type=bind,src={tests},dst=/tests,readonly",
            "--mount", f"type=bind,src={candidate},dst=/candidate.patch,readonly",
            "--mount", f"type=bind,src={logs},dst=/logs/verifier",
            "--env", f"EXPECTED_BASE={task['base_commit']}", "--workdir", task["workdir"],
            "--entrypoint", "/bin/bash",
        ]
        if portable_python:
            command += ["--mount", f"type=bind,src={portable_python},dst=/opt/benchmark/py,readonly"]
        with (output / "console.log").open("wb") as log:
            subprocess.run(command + [task["image"], "-c", VERIFY, "benchmark", *rules],
                           check=True, stdout=log, stderr=subprocess.STDOUT)
        reward = (logs / "reward.txt").read_text().strip()
        if reward not in {"0", "1"}:
            raise ValueError("Verifier did not produce a binary score")
        shutil.copyfile(logs / "report.json", output / "report.json")
        (output / "reward.txt").write_text(reward + "\n")
        return reward


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task")
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("patch", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--portable-python", type=Path)
    parser.add_argument("--also-exclude", action="append", default=[], metavar="PATH",
                        help="Leave this path out of the candidate patch as well, e.g. a build file line that lists an excluded test file")
    args = parser.parse_args()
    task = find_task("longtail-swe", args.task)
    if task is None:
        parser.error("Task is absent from the frozen roster")
    print(grade(task, args.fixtures.resolve(), args.patch.resolve(), args.output.resolve(),
                args.portable_python.resolve() if args.portable_python else None, args.also_exclude))
