"""Run one task with Claude Code in a disposable container and export the patch for separate grading."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

from prepare import ROOT, TASKS, find_task

MODELS = json.loads((ROOT / "data/claude/models.json").read_text())
DRAWS = {"longtail-swe": ("original", "repeat"), "swe-bench-live": ("original",)}
NETWORK, PROXY = "spb-agents", "spb-proxy"
CREDENTIALS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")

# Some images point XDG_DATA_HOME at a folder of their own. The agent's checkout must not gain the binary.
INSTALL = ('curl -fsSL https://downloads.claude.ai/claude-code-releases/bootstrap.sh | bash -s -- "$1" >/dev/null && '
           'bin=$(readlink -f "$HOME/.local/bin/claude") && '
           'case "$bin" in "$PWD"/*) echo "Claude Code was installed inside the checkout: $bin" >&2; exit 1;; esac && '
           '"$HOME/.local/bin/claude" --version')
# A fresh repository from the base tree: no upstream history or remotes for the agent to read.
SEED = r"""
set -euo pipefail
rm -rf .git
git init --quiet
git config user.name benchmark
git config user.email benchmark@localhost
git config --global --add safe.directory "$PWD"
git add --all
git commit --quiet --message base
git rev-parse HEAD
"""
# Everything since the seed commit: commits made during the run, staged, unstaged and new files.
EXPORT = 'git add --all >/dev/null && git diff --binary --cached "$1"'


def docker(*args, **kwargs):
    return subprocess.run(["docker", *args], check=True, **kwargs)


def network_up():
    """Agents get an internal network whose only way out is a proxy that forwards to the model API."""
    # Runs that start at the same moment share this setup: one creates it, the others wait and find it there.
    with (Path(tempfile.gettempdir()) / "spb-network.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if subprocess.run(["docker", "network", "inspect", NETWORK], capture_output=True).returncode:
            docker("network", "create", "--internal", NETWORK, stdout=subprocess.DEVNULL)
        state = subprocess.run(["docker", "inspect", "--format", "{{.State.Running}}", PROXY], capture_output=True, text=True)
        if state.stdout.strip() != "true":
            subprocess.run(["docker", "rm", "--force", PROXY], capture_output=True)
            docker("build", "--quiet", "--tag", PROXY, str(ROOT / "runner/proxy"), stdout=subprocess.DEVNULL)
            docker("run", "--detach", "--name", PROXY, "--restart", "unless-stopped", "--network", "bridge", PROXY,
                   stdout=subprocess.DEVNULL)
            docker("network", "connect", NETWORK, PROXY)


def render_prompt(arm, model, statement):
    prefix = (ROOT / "workflows" / f"{arm}.txt").read_bytes().replace(b"{model_name}", MODELS[model].encode())
    return prefix + statement.read_bytes()


def usage(log):
    """The final result event carries cost, token counts per model and turn count for the whole session tree."""
    result = None
    with log.open() as file:
        for line in file:
            if line.startswith("{") and '"type":"result"' in line.replace(" ", ""):
                result = json.loads(line)
    if result is None:
        return None
    return {key: result.get(key) for key in
            ("subtype", "is_error", "num_turns", "duration_ms", "duration_api_ms", "total_cost_usd", "modelUsage")}


def limit(log):
    """Where the account's weekly usage limit stood when Claude Code last reported it. The log may still be growing.
    Claude Code reports two weekly readings that can differ by a point; the higher one is kept."""
    info = None
    with log.open(errors="replace") as file:
        for line in file:
            if line.startswith("{") and '"type":"rate_limit_event"' in line.replace(" ", ""):
                try:
                    info = json.loads(line).get("rate_limit_info") or info
                except ValueError:  # a line that is still being written
                    continue
    if info is None:
        return None
    windows = info.get("unifiedWindows") or {}
    readings = [(windows.get(name) or {}).get("utilization") for name in ("seven_day", "seven_day_overage_included")]
    readings = [value for value in readings if value is not None]
    return {"status": info.get("status"), "weekly_utilization": max(readings) if readings else None,
            "resets_at": info.get("resetsAt"), "using_overage": bool(info.get("isUsingOverage"))}


def run(args):
    suite, task = args.benchmark, find_task(args.benchmark, args.task)
    if task is None:
        raise SystemExit("Task is absent from the frozen roster")
    if args.draw not in DRAWS[suite]:
        raise SystemExit(f"{suite} has draws {DRAWS[suite]}")
    credential = next((name for name in CREDENTIALS if os.environ.get(name)), None)
    if args.fake_agent is None and credential is None:
        raise SystemExit(f"Set one of {CREDENTIALS} in the environment")
    statement = args.statements / task["id"] / "statement.md"
    output = args.output / args.model / suite / task["id"] / args.draw / args.arm
    output.mkdir(parents=True, exist_ok=False)
    (output / "prompt.txt").write_bytes(render_prompt(args.arm, args.model, statement))
    workdir = task.get("workdir", "/testbed")
    name = f"spb-{uuid.uuid4().hex[:12]}"
    record = {"benchmark": suite, "task_id": task["id"], "model": args.model, "draw": args.draw, "workflow": args.arm,
              "claude_code_version": args.claude_version, "effort": args.effort, "fake_agent": args.fake_agent is not None,
              "deadline_seconds": round(args.deadline_minutes * 60)}

    def inside(script, *params, **kwargs):
        return docker("exec", "--workdir", workdir, *kwargs.pop("flags", ()), name, "bash", "-c", script, "run", *params, **kwargs)

    network_up()
    docker("run", "--detach", "--name", name, "--platform=linux/amd64", "--network", "bridge",
           f"--memory={args.memory}", f"--cpus={args.cpus}", "--entrypoint", "/bin/bash", task["image"],
           "-c", "sleep infinity", stdout=subprocess.DEVNULL)
    # An image pulled by digest has no tag, and the SWE-bench-Live evaluator prunes untagged images. Keep this one.
    subprocess.run(["docker", "tag", task["image"], f"spb-task:{task['id']}"], capture_output=True)
    try:
        if args.fake_agent is None:
            installed = inside(INSTALL, args.claude_version, capture_output=True, text=True)
            record["claude_code_reported"] = installed.stdout.strip().splitlines()[-1]
        # From here on the container can reach the proxy and nothing else.
        docker("network", "disconnect", "bridge", name)
        docker("network", "connect", NETWORK, name)
        record["start_commit"] = inside(SEED, capture_output=True, text=True).stdout.strip()
        if args.arm == "settled":
            # Some repositories ship skills of their own in this folder: add to it, never nest or replace.
            inside('mkdir -p .agents/skills && printf "/.agents/skills/\\n" >> .git/info/exclude')
            docker("cp", f"{args.skills.resolve()}/.", f"{name}:{workdir}/.agents/skills/")
        if args.fake_agent is None:
            flags = ["--interactive", "--env", credential, "--env", f"HTTPS_PROXY=http://{PROXY}:8888",
                     "--env", "IS_SANDBOX=1", "--env", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1",
                     "--env", "DISABLE_AUTOUPDATER=1", "--env", "CLAUDE_CONFIG_DIR=/claude-config"]
            agent = ('timeout --signal=INT "$1" "$HOME/.local/bin/claude" --print --model "$2" --effort "$3" '
                     "--dangerously-skip-permissions --disallowedTools WebSearch,WebFetch "
                     "--output-format stream-json --verbose")
            params = (str(record["deadline_seconds"]), args.model, args.effort)
        else:
            flags, agent, params = ["--interactive"], args.fake_agent, ()
        started = time.monotonic()
        with (output / "prompt.txt").open("rb") as prompt, (output / "claude.jsonl").open("wb") as log, \
                (output / "claude.stderr.log").open("wb") as errors:
            session = subprocess.Popen(["docker", "exec", "--workdir", workdir, *flags, name, "bash", "-c", agent, "run", *params],
                                       stdin=prompt, stdout=log, stderr=errors)
            while True:
                try:
                    code = session.wait(timeout=args.watch_seconds)
                    break
                except subprocess.TimeoutExpired:
                    seen = limit(output / "claude.jsonl")
                    if seen and seen["using_overage"] and not args.allow_overage:
                        # Paid extra usage is real money: end the session now and void the run.
                        record["stopped"] = "the account started using paid extra usage"
                        subprocess.run(["docker", "kill", name], capture_output=True)
                        code = session.wait()
                        break
        record.update(seconds=round(time.monotonic() - started, 3), exit_code=code, timed_out=code == 124)
        if "stopped" not in record:
            with (output / "candidate.patch").open("wb") as patch:
                inside(EXPORT, record["start_commit"], stdout=patch)
            record["patch_bytes"] = (output / "candidate.patch").stat().st_size
        record["usage"] = usage(output / "claude.jsonl")
        record["limit"] = limit(output / "claude.jsonl")
    finally:
        subprocess.run(["docker", "rm", "--force", name], capture_output=True)
    (output / "run.json").write_text(json.dumps(record, indent=2) + "\n")
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", choices=tuple(DRAWS))
    parser.add_argument("task")
    parser.add_argument("model", choices=tuple(MODELS))
    parser.add_argument("arm", choices=("plain", "settled"))
    parser.add_argument("--draw", default="original")
    parser.add_argument("--effort", default="high")
    parser.add_argument("--claude-version", default="2.1.347", help="Claude Code release installed in the container")
    parser.add_argument("--statements", type=Path, default=ROOT / ".local/tasks", help="Folder with <task>/statement.md")
    parser.add_argument("--skills", type=Path, default=ROOT / ".local/skills", help="Built settled skill tree")
    parser.add_argument("--output", type=Path, default=ROOT / ".local/runs")
    parser.add_argument("--allow-overage", action="store_true", help="Let the session go on into paid extra usage")
    parser.add_argument("--deadline-minutes", type=float, default=60,
                        help="The session is stopped after this long and what it changed until then is graded")
    parser.add_argument("--watch-seconds", type=float, default=20, help="How often the running session's log is checked")
    parser.add_argument("--memory", default="8g")
    parser.add_argument("--cpus", default="2")
    parser.add_argument("--fake-agent", metavar="SHELL", help="Run this shell command in place of Claude Code. "
                        "For checking the pipeline without a model call; such runs are never scored.")
    run(parser.parse_args())
