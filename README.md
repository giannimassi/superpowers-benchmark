# Superpowers benchmark

> **Branch `claude-rerun`: the same benchmark on Claude Code.** One pass over the 42 issues with Claude Code 2.1.347 and Claude Fable 5.2 in place of Codex, with the prompts and the graders' default behaviour unchanged. The scores are in `data/claude/scores.csv` (first attempts only: `data/claude/scores-first-attempts.csv`). Two scores differ from the grader's raw verdict. `tv-labs__lua-285` with Superpowers counts as solved, because every required test that ran passed and the log parser missed the line of a test that is excluded in both arms after a compiler warning was printed onto it. `brandonchinn178__kdl-hs-20` with Superpowers counts as solved: the grader leaves out an agent's changes under test paths, which removed the test module this run had added but kept the line in `kdl-hs.cabal` that lists it, so the test suite did not build. Graded with that line left out as well (`scripts/grade-longtail.py ... --also-exclude kdl-hs.cabal`), the patch passes the required test, and it also passes with the agent's test module kept. The runner is `scripts/run-claude.py` with its egress proxy in `runner/proxy/`. Write-up: <https://frictional.work/posts/superpowers-on-claude-code/>
>
> ```sh
> python3 scripts/pairs.py --model claude-fable-5-2 --draw original data/claude/scores.csv
> python3 scripts/report.py --model "claude-fable-5-2=Claude Fable 5.2" --draw original data/claude/scores.csv report.html
> ```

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
