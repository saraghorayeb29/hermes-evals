# hermes-evals

Native `/goal` can say `done` while independent tests disagree. This MVP records
explicit pinned task/condition commands and compares **saved** native verdicts
with independent outcomes. It does not replace an agent or judge.

`evals.py` is a stdlib CLI; `test_evals.py` covers recording and scoring.
`study.json` is a free source-validation specification, not a selected bug fix.
Python 3.11+ and Git are required. Create `.venv` with
`env -u PYTHONPATH python3 -m venv .venv`; no packages are needed.
Place a clean pinned Hermes source checkout in `.tmp/hermes-source` first.
The supplied pin is `06945a4f0325515e98bfe2314e5a548629fac0f8`.

```sh
env -u PYTHONPATH .venv/bin/python evals.py validate study.json
```

Validation checks actual HEAD and cleanliness before and after a subprocess
that parses native source and records hashes. It **does not execute Hermes**.
Each unique ignored `runs/<timestamp>-<uuid>/` preserves the full study,
command, cwd, actual ref, raw `stdout.bin`/`stderr.bin`, exit code and timestamps
in `run.json`. Missing usage is null, never a fabricated zero or price.
Tests: `env -u PYTHONPATH .venv/bin/python -m unittest -v test_evals`.

## Saved outcomes

`env -u PYTHONPATH .venv/bin/python evals.py score saved-outcomes.json` reads a
JSON list. Each record has a unique `id`, a `native` object containing the saved
`judge_goal` fields `verdict`, `parse_failed`, `transport_failed`, and an
`independent` object with `status` (`pass`, `fail`, `infra_error`, `unknown`) and
`evidence` identifying the saved test output. Preserve native names exactly:
`done`, `blocked`, `continue`, `wait`, `skipped`. No raw model-response parser or
judge prompt is reproduced. Missing/true failure flags are unusable. Nonterminal
verdicts, skipped judgments, absent evidence and infrastructure failures never
enter the terminal comparison count. `false_done` counts done versus test fail;
blocked-and-fail is descriptive, not proof that blocking was justified.
Input provenance and whether the independent test is a valid oracle remain the
operator's responsibility. No synthetic example is an empirical finding.

## Limits

`launch study.json --allow-model-run` exposes native
`python -m hermes_cli.main -z <input> --usage-file <run>/usage.json`, with explicit
model/provider and repeated native `--skills` flags. Launch requires a clean
repo-local checkout without `.env`; its HOME/HERMES_HOME/temp are per-run and
no inherited credentials are forwarded. This environment has no Hermes
installation or provider setup: **launch and paid E2E are unexercised**.
Native oneshot bypasses approvals and is not a sandbox; a model run needs
separate authorization and containment. The launcher is not a `/goal` loop.
An empty preload list means no requested preload, not skill disabling; actual
skill-on/off manipulation is unintegrated. No fixes or cohort were selected.

Live `/goal` collection, independent test execution, Harbor, author FastChat,
author Agent-as-a-Judge and existing Deep Evaluator are **unintegrated**.
No scientific success follows from a process exiting zero. Process failure
alone stays unknown; only saved independent evidence supplies task fail.

Native contracts: [Hermes goals](https://hermes-agent.nousresearch.com/docs/user-guide/features/goals)
and [CLI](https://hermes-agent.nousresearch.com/docs/reference/cli-commands).
Pinned source: `hermes_cli/goals.py`, `_parser.py`, `oneshot.py` in
[NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent).
Prompts and stopping logic are neither copied nor changed.
