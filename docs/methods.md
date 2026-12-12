# Study methods

## Compared workflows

Both workflows received the same task statement and base checkout for each issue. Plain Codex received the common handoff prompt. The Superpowers run received the pinned skills and an explicit instruction to use them. Automatic plugin and skill discovery were disabled. The study used Codex CLI 0.174.0 and high reasoning effort for GPT-6.2 Sol, GPT-6.1 Terra, and GPT-6 Luna. The Superpowers prompt requested the same model at high effort for the applicable builder check and final review.

The settled-requirements patch retains repository exploration, approach selection, a written design even on small tasks, and the applicable builder check. It lets Codex resolve requirements from the task and repository without an interactive approval loop. The patched planning skill hands off to inline execution. Test-first rules remain in force. The [workflow manifest](../workflows/manifest.json) includes the exact upstream commit and file hashes. The [plain](../workflows/plain.txt) and [settled](../workflows/settled.txt) templates preserve the common instructions and workflow-specific instructions as sent.

## Task selection

- Longtail-SWE v1.2 hard contributed 30 tasks derived from separate GitHub pull requests. The upstream release included additional contract requirements for 25 of them. The candidate order used seed 14730 and favored coverage across languages and repositories. Eligible issues had both passes and failures in prior attempts that could be matched to the pinned task release. The pilot issues were excluded. Of 74 screened candidates, 30 passed qualification and entered the roster. Each selected task had a failing empty patch and a passing reference patch under the study grader. [Dataset release](https://github.com/SWE-rebench/Longtail-SWE/tree/5edc0f694d503c5efc6e47a6559192d74c8c135a)
- SWE-bench-Live contributed 12 issues, with 4 each from Python, TypeScript, and Go. Screening started from recent records in pinned public datasets and looked for bounded non-security work with enough observable behavior to derive a regression test. A candidate needed a failing empty patch and 3 passing reference runs. The initial wave locked 7 qualified tasks. The other slots filled in parallel as candidates qualified. All 3 models used the same frozen 12 issues. [Python dataset](https://huggingface.co/datasets/SWE-bench-Live/SWE-bench-Live/tree/babb27e45e072219195db7a744bbf0d3c1a36e56), [MultiLang dataset](https://huggingface.co/datasets/SWE-bench-Live/MultiLang/tree/b0c7fbf2a4b5c67823518c9a249cbdc4d61d67f2)

These cohorts measure the selected issues. Longtail-SWE was screened for mixed historical results and usable graders. SWE-bench-Live was a check on 3 mainstream languages with a small qualified sample.

## Coding and grading

Each run began in a fresh Codex thread and a clean Linux container based on the pinned repository tree. The coding container had no network access, post-base Git history, or evaluator fixtures. Codex ran from a separate host with a remote shell in the coding container. The grader ran on separate infrastructure and received the saved patch. The grading containers also had networking disabled.

Longtail-SWE excluded the agent's changes to conventional test paths, named test fixtures, and workflow files from grading. The verifier required the published behavior checks to pass. It also checked regressions where the benchmark supplied them. A Swift task needed explicit protection for 2 additional published test files. Affected original patches were regraded, and the repeats used the protections from the start. SWE-bench-Live checked the pinned base, excluded changes to acceptance fixture paths during candidate patch application, and used the pinned upstream evaluator's scoring. Where needed, graders restored the tracked base or used dependencies cached before grading. The task roster records the pinned images and the selected base revisions. [SWE-bench-Live evaluator](https://github.com/microsoft/SWE-bench-Live/tree/f04ca5c17493fea076b3ae0eee7d21916c074bda)

The coding deadline was 60 minutes, and a model timeout could still yield a score from its exported patch. Recoverable setup, transport, and grader interruptions were retried. Mechanical attempts excluded during audit contribute no result rows. Time is the wall clock for the Codex invocation, including reviewer waits and excluding setup and grading.

## Analysis

A score of 1 means the task passed its grader. Longtail-SWE has 2 draws per issue, model, and workflow. SWE-bench-Live has a single draw. The pooled calculation first averages the draws within each issue, model, and workflow. Each of the 42 issues has equal weight for a given model, and the pooled line averages the 3 model comparisons.

The interval uses 10,000 repository-level bootstrap resamples within each benchmark with seed 147. Tasks from the same repository travel together, including every model, workflow, and draw. The relative benchmark weights stay fixed across resamples. Each model's reported difference is Superpowers minus plain Codex.

Estimated credits sum uncached input, cached input, and output charges at the [recorded Codex rate card](../data/rate-card.json). A reported estimate includes the main thread and observed subagent threads when their usage records are complete. Blank cells include original Longtail-SWE runs with no comparable all-thread records. The by-draw cost summary uses issues with an estimate for both workflows and reports the number of matched pairs.

## Sources and terms

New project code and documentation use the [MIT license](../LICENSE). The task manifest records public identifiers and pins. The checkout includes the edited SWE-bench-Live coding statements. Other issue statements, candidate patches, test fixtures, and model traces stay outside Git. Longtail-SWE licenses its original dataset contributions under CC BY 4.0 and its upstream code under MIT. Third-party tasks retain their original licenses. The SWE-bench-Live dataset cards and evaluator specify MIT. The Superpowers patch includes upstream context under the [Superpowers license](../workflows/SUPERPOWERS-LICENSE). Consult upstream terms when obtaining task fixtures. [Longtail-SWE license notes](https://github.com/SWE-rebench/Longtail-SWE/blob/5edc0f694d503c5efc6e47a6559192d74c8c135a/README.md#license), [SWE-bench-Live evaluator license](https://github.com/microsoft/SWE-bench-Live/blob/f04ca5c17493fea076b3ae0eee7d21916c074bda/LICENSE)
