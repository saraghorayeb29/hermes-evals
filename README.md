# hermes-evals

A testbed for evaluating a self-improving harness: controlled fixes, explicit skill
conditions, and native `/goal` judgments against independent task tests.
This MVP records pinned source validation or native oneshot commands and scores
saved outcomes. It neither replaces the agent nor invents a completion judge.

Python 3.11+, Git and a clean Hermes checkout at `.tmp/hermes-source` are required.
The supplied study pins `06945a4f0325515e98bfe2314e5a548629fac0f8`.
Create `.venv` with `env -u PYTHONPATH python3 -m venv .venv`; no packages needed.

```
env -u PYTHONPATH .venv/bin/python evals.py validate study.json
```

Unique ignored run directories preserve the study, argv, refs, condition, input,
raw stdout/stderr, exit status and available usage. Missing usage stays null.
Validation parses upstream source; it is not a Hermes session or task success.

`score saved-outcomes.json` accepts a JSON list with unique `id`, `native`
(`verdict`, `parse_failed`, `transport_failed`) and `independent` (`status`,
`evidence`). Evidence must be a nonblank string reference to saved test output
(for example `tests/run-1.txt`); whitespace, booleans and numbers remain unknown.
Native names stay unchanged. Parse/transport failures are unusable;
nonterminal verdicts and infrastructure faults are not task failures.
Tests: `env -u PYTHONPATH .venv/bin/python -m unittest -v test_evals`.

`launch study.json --allow-model-run` exposes upstream
`python -m hermes_cli.main -z ... --usage-file ...` with explicit model/provider
and skill preloads. It requires an isolated installed checkout, separate provider
setup and containment; no inherited credentials are forwarded. It is unexercised
and does not run `/goal`. Empty preloads do not disable skills.

Live `/goal`, skill ablation, independent test execution, Harbor, FastChat,
Agent-as-a-Judge and Deep Evaluator integration remain absent. No cohort or clean
revert was selected; process exit zero is not a scientific verdict.
Native prompts and stopping logic are untouched.
Reference: https://hermes-agent.nousresearch.com/docs/user-guide/features/goals
