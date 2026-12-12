# Superpowers benchmark

This benchmark compares plain Codex with Codex explicitly prompted to follow Superpowers v7.0.2 after requirements are settled. The Superpowers workflow keeps a written design, inline execution, and required test-first development. The archive covers 42 coding tasks from Longtail-SWE and SWE-bench-Live, with 432 scored runs across GPT-6.2 Sol, GPT-6.1 Terra, and GPT-6 Luna.

## Inspect the results

Run this from the checkout with Python 3.10 or newer. The summary needs only the files in this repository.

```sh
python3 scripts/summarize.py
python3 scripts/summarize.py --json
```

The [score table](data/scores.csv) contains a row for each accepted run. The [task manifest](data/tasks.json) pins the public source and base revision for each issue.

## Prepare a small rerun

The workflow can be rebuilt with Git and Python. This step makes no model calls.

```sh
mkdir -p .local
git clone --depth 1 --branch v7.0.2 https://github.com/obra/superpowers.git .local/superpowers
python3 scripts/build-workflow.py .local/superpowers .local/skills
```

Use the [rerun guide](docs/rerun.md) to prepare a matched pair and grade it with public upstream fixtures. The [study methods](docs/methods.md) cover task selection, grading, and the pooled estimate.
