# Rerun a matched pair

Use the README summary command for offline reanalysis. New runs require a model account and isolated Linux environments. Start with 1 task and 1 model. The documented commands prepare public inputs and illustrate grading. The original runs used a separate Codex-to-container transport and a study operator for scheduling, isolation, qualification, and evidence capture.

## Prepare the coder

Build the skills using the [README](../README.md#prepare-a-small-rerun). The following example fetches the published Longtail-SWE statement and renders both prompts. Keep the prompt files outside the agent's repository.

```sh
task=agentjido__jido-153
model=gpt-6.2-sol
mkdir -p .local
python3 scripts/prepare.py show longtail-swe "$task"
python3 scripts/prepare.py statement longtail-swe "$task" .local/statement.md
python3 scripts/prepare.py prompt plain "$model" .local/statement.md > .local/plain-prompt.txt
python3 scripts/prepare.py prompt settled "$model" .local/statement.md > .local/settled-prompt.txt
```

Create 2 disposable checkouts from the same pinned image and base commit in the task record. Seed a fresh Git repository from the base tree in each coding environment. Remove upstream history, remotes, and access to the evaluator. Keep dependencies from the base image as needed. Copy the built skill tree to `.agents/skills/` for the settled run and add `/.agents/skills/` to that checkout's `.git/info/exclude`. Run each prompt in a fresh Codex 0.174.0 session with high reasoning effort, the selected model, and no extra skills or web search. Keep the model connection in the operator process and put the shell tools in a network-disabled coding environment. Capture a patch for each run, including staged, unstaged, and new files. Use the starting commit for the diff so it includes any commits made during the run. The model ID has to be available to your account. [Codex CLI release](https://github.com/openai/codex/releases/tag/rust-v0.174.0)

## Grade a Longtail-SWE patch

Run the following on a separate grader with Docker and access to the pinned Linux amd64 images. Place the exported patch at `.local/candidate.patch` on that grader. Keep the verifier files and output private.

```sh
task=agentjido__jido-153
python3 scripts/prepare.py grader-input longtail-swe "$task" .local/fixtures
python3 scripts/prepare.py reference longtail-swe "$task" .local/reference.patch
: > .local/empty.patch
python3 scripts/grade-longtail.py "$task" .local/fixtures .local/empty.patch .local/empty-grade
python3 scripts/grade-longtail.py "$task" .local/fixtures .local/reference.patch .local/reference-grade
python3 scripts/grade-longtail.py "$task" .local/fixtures .local/candidate.patch .local/grade
```

This portable wrapper applies the study's patch exclusions and runs the published verifier offline. Use a fresh output directory for each patch. Check that the empty patch scores 0 and the reference scores 1 before using the candidate result in `.local/grade/reward.txt`. The task manifest lists 3 images that require the recorded standalone Python runtime. Download its [pinned archive](https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.12.16%2B20261201-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz), check the digest in the task manifest, and pass the extracted root containing `bin/python3` with `--portable-python`.

## Use SWE-bench-Live

The release includes the edited coding statements used in the experiment. The command checks the statement against its archived digest. Render the 2 workflow prompts and follow the coding setup above.

```sh
task=go-04
mkdir -p .local
python3 scripts/prepare.py statement swe-bench-live "$task" .local/live-statement.md
```

On the separate grader, use Python 3.12, Docker, and the pinned upstream evaluator with its RepoLaunch submodule. Install `pyarrow==22.0.0` in the Python environment running prepare. The split file contains answer data. Keep it on the grader and use the extractor to produce a single grading record. This command assumes the candidate patch has been copied to `.local/candidate.patch` on that grader.

```sh
task=go-04
mkdir -p .local
curl -fL "$(python3 scripts/prepare.py source-url swe-bench-live "$task")" -o .local/live.parquet
python3 scripts/prepare.py grader-input swe-bench-live "$task" .local/live-grading.jsonl --parquet .local/live.parquet
git clone https://github.com/microsoft/SWE-bench-Live.git .local/swe-bench-live
git -C .local/swe-bench-live checkout --detach f04ca5c17493fea076b3ae0eee7d21916c074bda
git -C .local/swe-bench-live submodule update --init launch
python3.12 -m venv .local/live-env
.local/live-env/bin/python -m pip install ./.local/swe-bench-live ./.local/swe-bench-live/launch
python3 - <<'PY'
import json
from pathlib import Path

folder = Path(".local")
task = json.loads((folder / "live-grading.jsonl").read_text())
predictions = {task["instance_id"]: {"model_patch": (folder / "candidate.patch").read_text()}}
(folder / "predictions.json").write_text(json.dumps(predictions))
PY
(
  cd .local/swe-bench-live
  ../live-env/bin/python -m evaluation.evaluation \
    --dataset ../live-grading.jsonl --patch_dir ../predictions.json \
    --platform linux --workers 1 --output_dir ../live-grade --overwrite 0
)
```

The stock evaluator provides a portable check. The study ran its graders offline, restored the frozen base tree where required, and excluded changes to acceptance fixture paths before applying candidate patches. The manifest records the base-restore flag. The study prewarmed the dependency cache where offline tests needed it. The stock command uses its own container setup and patch handling. [Pinned evaluator guide](https://github.com/microsoft/SWE-bench-Live/blob/f04ca5c17493fea076b3ae0eee7d21916c074bda/evaluation/README.md)

The batch command skips empty predictions. To check the empty control, run the acceptance tests against the frozen base with only the evaluator's test patch applied. For the reference control, use `--patch_dir gold` and a fresh `--output_dir`. Confirm that the base fails a required test and the reference passes before comparing scores.
