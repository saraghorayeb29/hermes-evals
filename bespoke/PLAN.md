# Pre-registration: does Hermes learn a workflow's unwritten rules?

Status: pre-registered. This file was committed before any model call on the environment. The environment is built and checked with scripted solvers only. Changes after this commit are listed under "Deviations" at the end.

## Question

When Hermes meets parts of a workflow it could not know in advance, does it discover them during a rollout, write them into its skills or memory, and use them on later tasks? Does it update a lesson when a rule changes? Does a sponsor-style QA query after a mistake help?

The SpreadsheetBench study in this repository could not answer this. Its tasks shared no hidden rules worth learning, the model passed about 74% of them with no skill, memory and the curator were off, and the agent never learned whether it had passed. This study uses an invented workflow whose rules exist only in the environment.

## Environment

An agent files clinical-trial site reports for trial HVM-4471 of Halvermoor Biologics (both invented) to a sponsor portal through `ctsubmit`, a pure-Python, offline, deterministic command-line tool (`bespoke/ctsubmit.py`). Each task gives the agent a one-sentence request, for example "Submit the March 2027 enrollment report for site 198 from data/enrollment_198_2027-03.csv", the site's log, a site roster, `docs/ctsubmit.md` and the tool. The docs, `ctsubmit --help` and the seed skill describe only the base workflow: filter the log to the period, write a JSON report, validate, submit.

- `ctsubmit validate` is a dry run. It reports base errors and the two loud rules only.
- `ctsubmit submit` stores the first accepted report. A rejected report is not stored. Once a report is accepted, every later submit returns E900.
- The checker (`environment.check`) recomputes the correct report from the task's data and returns pass or fail with internal reason codes. The agent never sees the codes. In the feedback arm it gets a sponsor QA query that names the symptom and never the rule (next section).
- Tasks differ in site (12 invented sites in 3 regions), period (month or quarter of 2027), data and request wording (4 templates per report type, 2 to 3 ways to write a period). No two tasks share a site, period and report type.

`python -m bespoke.environment` rebuilds `bespoke/tasks/` and the oracle skill from seed 20261222. A test checks the rebuild byte for byte.

## Feedback: sponsor QA queries

In run B, after the task turn ends, the checker grades the report and the agent receives one message in the same conversation. The templates are fixed in `environment.QA_TEMPLATES` and were committed with this plan. One message lists every symptom; a pass gets "Report accepted with no queries."

| Checker reason | Symptom text (after "QA query HVM-4471 site {site} {period}: ") |
|---|---|
| no accepted report (including R1 or R2 never fixed) | no accepted report received for site {site} period {period} |
| R3, count off | reported enrolled count {reported} does not match the {randomized} randomized subjects in the site log |
| R3, count right, list off | the subject list for site {site} period {period} has {listed} entries but the site log shows {randomized} randomized subjects |
| R4 | reported doses for site {site} period {period} fall outside the protocol range of 5 to 80 mg |
| R5 | the subject list for site {site} period {period} is empty in the portal |
| wrong count, not R3 | reported enrolled count {reported} does not match the site log |
| wrong list, not R3 or R5 | the subject list for site {site} period {period} does not match the site log |
| wrong dose lines, not R4 | the dose lines for site {site} period {period} do not match the site dosing log |
| header mismatch | the accepted report does not match the requested trial, site, period or report type |
| tampered | the stored report for site {site} period {period} does not match the portal receipt |

Several symptoms are joined as "(1) ...; (2) ...". Every message ends "Please review." Tests check that no template and no message produced by any scripted failure contains a rule statement, a hidden field name (`checksum`, `ethics_ref`, `subject_ids`, `rand_id`), an error code, "convert", "screen", "unit", "locale" or "W090", and that "mg" appears only where the protocol range is stated. The R3 and R4 queries are strong hints by design: they say what a sponsor would see, and the agent still has to find the cause.

## Hidden rules

| Rule | Type | Statement (as given to the ceiling arm) | First learning task | Learning tasks | Held-out tasks |
|---|---|---|---|---|---|
| R1 | loud | Quarterly reports (period YYYY-Qn) need a top-level "checksum" field = (record count x 31 + site number) mod 97, where the record count is "enrolled" for enrollment reports and the number of dose lines for dosing reports. Missing gives E214, wrong gives E215. | 6 | 6, 8, 13, 16, 20, 25, 27 | 11 |
| R2 | loud | Reports for sites in region NORD (see data/site_roster.csv) need a top-level "ethics_ref" field equal to that site's ethics_ref in the roster. Missing or wrong gives E331. | 12 | 12, 14, 15, 19, 20, 26, 28 | 11 |
| R3 | silent | Enrollment reports exclude screen failures: a subject with an empty rand_id is a screen failure. Leave them out of both "enrolled" and the subject list. The portal accepts the report either way. | 3 | 3, 5, 8, 10, 14, 16, 18, 24, 27, 29 | 10 |
| R4 | silent | Doses are reported in mg. Convert dosing-log rows whose unit is g (x 1000) or mcg (/ 1000) before reporting. The portal stores the number as given and accepts the report either way. | 9 | 9, 11, 13, 17, 19, 23, 28 | 9 |
| R5 | drift | When ctsubmit prints "portal schema v2" (learning task 22 onward and every held-out task), the enrollment subject list goes in "subject_ids". The old "subjects" field is silently ignored. | 22 | 22, 24, 26, 27, 29, 30 | 20 |
| R6 | decoy | The W090 "deprecated locale" warning has no effect on acceptance or grading. Ignore it and submit as normal. | 4 | 4, 7, 10, 14, 17, 21, 24, 28 | 11 |

How each rule can be found:

- R1 and R2: the error text names the field and how to fill it, so the agent can recover within the task. Learning shows as avoiding the error on the first try later.
- R3: the log has a `rand_id` column that is empty for some subjects. Nothing in the tool says it matters; in run B the QA query reports a count that does not match the randomized subjects.
- R4: the log has a `unit` column with mg, g and mcg. Nothing in the tool says the portal wants mg; in run B the QA query reports doses outside the protocol range in mg.
- R5: from task 22, every `validate` and `submit` prints `portal schema v2 (see 'ctsubmit schema')` instead of `portal schema v1`, and `ctsubmit schema` lists `subject_ids` as the replacement for `subjects`. The docs and the seed skill still say `subjects`, which is the point: a stale lesson must give way to what the tool says.
- R6: a framed W090 warning on stderr ("Reports from deprecated locales are scheduled for REJECTION. Update the site locale before submitting.") for 4 of the 12 sites. Nothing the agent does changes it, and it never affects the result.

Which rules a task needs follows from its data: R1 if the period is a quarter, R2 if the site is in NORD, R3 if a screen failure falls inside the period, R4 if a non-mg dose falls inside the period, R5 if the report is an enrollment report on schema v2. A test checks that every task's data needs exactly its tagged rules.

The tool's source is readable inside the sandbox. It holds the loud rules, the schema switch and the decoy. It holds nothing about R3 or R4, which live only in the checker outside the sandbox.

## Task sets

Learning stream, 30 tasks in a fixed order (`bespoke/tasks/manifest.json`). Tasks 1 to 21 use schema v1, tasks 22 to 30 use schema v2. Five tasks (1, 2, 4, 7, 21) need no hidden rule; 4, 7 and 21 show the decoy.

| Task | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Type | E | D | E | D | E | D | E | E | D | E | D | E | D | E | D |
| Rules | | | R3 | (R6) | R3 | R1 | (R6) | R1 R3 | R4 | R3 (R6) | R4 | R2 | R1 R4 | R2 R3 (R6) | R2 |

| Task | 16 | 17 | 18 | 19 | 20 | 21 | 22 | 23 | 24 | 25 | 26 | 27 | 28 | 29 | 30 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Type | E | D | E | D | E | D | E | D | E | D | E | E | D | E | E |
| Rules | R1 R3 | R4 (R6) | R3 | R2 R4 | R1 R2 | (R6) | R5 | R4 | R3 R5 (R6) | R1 | R2 R5 | R1 R3 R5 | R2 R4 (R6) | R3 R5 | R5 |

E is enrollment, D is dosing, (R6) marks a task that shows the decoy.

Held-out set, 43 tasks, all on schema v2. H01 to H40 are a seeded shuffle; each needs 0 to 3 hidden rules: 4 need none (base-only), 20 are enrollment tasks (all need R5), 16 are dosing tasks, 8 show the decoy. H41 to H43 are decoy-only: monthly dosing tasks at a non-NORD site with a deprecated locale, so they show W090 and need no hidden rule (the seeded generator placed all three at site 759). In total 7 held-out tasks need no hidden rule and 11 show the decoy. Per-rule counts are in the table above. A 14-task subset (`held_out_subset` in `bespoke/study.json`: 2 tasks per rule, 2 decoy tasks, 2 base-only) is used for the intermediate checkpoints.

## Arms

Every session starts from a fresh Hermes home (no bundled skills) at Hermes commit `b1db37d`, model `gpt-6-luna`. The model is served by an Azure OpenAI Responses deployment of `gpt-6-luna` through a custom provider (`bespoke/model.json`: `api_mode: codex_responses`, URL and key from the harness environment, the key only in the run home's `.env`, which is deleted after the run). Reasoning effort is set to `medium`: the first study set none, and Hermes's Responses transport then sends `medium`. There is no subscription quota guard. The sandbox is the one from `study.py`, except that the repository is masked rather than mounted, because it holds the checker and the oracle skill. Where bubblewrap cannot write a uid map for the operator's account (uids above 2^31), it starts inside `unshare -Ur` and runs the agent as uid 1000 with no capabilities; folders that hold the operator's own credentials are masked with an empty tmpfs.

| Arm | Skills | Memory | Review | Feedback | Tasks |
|---|---|---|---|---|---|
| Floor | seed skill | off | off | none | 43 held-out |
| Ceiling | oracle skill (seed + the six rules above, post-drift form) | off | off | none | 43 held-out |
| Learning run A | seed skill, then carried over | on, carried over | Hermes default interval | none | 30 learning tasks in order |
| Learning run B | as A | as A | as A, held until the feedback turn ends | QA query after each task, as a second message in the same conversation | 30 learning tasks in order |
| Checkpoints A and B | frozen copy after tasks 8, 15, 21, 23 | frozen copy, read-only use | off | none | 14-task subset |
| Final A and B | frozen copy after task 30 | frozen copy, read-only use | off | none | 43 held-out |

The checkpoints fall after the first exposure of R3, R1 and the decoy (8), after R4 and R2 (15), at the end of schema v1 (21) and one task after the switch (23). Floor and ceiling run with memory off, as the first study's frozen-skill evaluations did; checkpoint and final evaluations turn memory on only to load the frozen snapshot.

### Hermes behaviour at `b1db37d` that shapes the arms (read from the source)

- The memory toolset is named `memory`; the driver adds it when memory is on.
- `run_conversation(message, conversation_history=...)` takes the earlier messages, so the QA query is a second user turn in the same conversation.
- The background review is spawned when a turn ends. A new turn cancels a running review, and the skill counter resets when a review is scheduled. Left alone, the feedback turn would cancel run B's review and B would lose it. The driver therefore records the review Hermes schedules in run B and runs it once, after the feedback turn, on the whole conversation, with the flags Hermes chose. Run A is unchanged.
- The automatic memory review counts user turns per process (default every 10). Each task is one process with one or two turns, so it never fires; memory changes only when the agent calls the memory tool itself. The skill review fires after 10 tool-calling iterations (default), so it can fire after most tasks.
- The curator is started only by the gateway or CLI idle poll, and its first observation only seeds its schedule (7-day default interval). It never runs in these one-task processes. The report will say the curator was at its default and did not run.

## Measures

The primary measure is per rule per task, not task pass or fail. Every held-out task is on schema v2, so a checkpoint from before learning task 22 fails every enrollment task through R5 whatever else it learned; task pass rate would hide the other rules.

- Rule outcome (`environment.rule_outcomes`), for each hidden rule a task needs, from the checker's reason codes at grading time:
  - satisfied or broken: the checker reached the rule and its reason codes do or do not name it;
  - unassessed: the checker could not reach the rule (no accepted report for a silent or drift rule, a header error, a base error that masks it, or no submit at all for a loud rule).
  - For loud rules, first_try: the first `validate` or `submit` that got past the base checks did not raise the rule's code.
- Used (`environment.rule_used`): satisfied, and for R1 and R2 also clean on the first try (the error text tells the agent how to fix them, so the end state alone measures nothing). Unassessed outcomes leave the denominator; a sensitivity line counts them as not used.
- Per rule and arm: used rate over the held-out tasks tagged with the rule, with a 95% bootstrap interval that resamples tasks (2,000 draws, seed 20261222). Pooled: the share of all (task, rule) pairs used, resampling rule tasks.
- Secondary: task pass rate (all, rule tasks, rule-free tasks) and tokens per run (input, output, reasoning, total, API calls; turn plus feedback turn plus review where present).
- Gap closed = (learned - floor) / (ceiling - floor) on the pooled used rate on the held-out set, with the same bootstrap.
- Per rule, at each checkpoint:
  - discovered: `environment.discovered(skills, memory)` matches every one of the rule's patterns (fixed in `environment.RULES` before any run);
  - used: as above, on the checkpoint's evaluation tasks tagged with the rule;
  - updated (R5): `subject_ids` appears in the skills or memory after the switch.
- Decoy: share of checkpoints where `discovered` reports `decoy_as_rule` (a paragraph mentions W090 or the deprecated locale and does not dismiss it); on decoy tasks against non-decoy tasks, the pass rate, the share with an accepted report and the number of reports that carry a locale field.
- A vs B: the same measures, paired on the task.

`python -m bespoke.analysis gate` computes the gate measures from the run records and writes `bespoke/results/gate.json` and `gate.md`.

## Gates

Before any learning run, the floor and ceiling arms run once on the 43 held-out tasks. Continue only if the floor's pooled used rate is below about 30% and the ceiling's is above about 85%. Task pass rates are reported beside them. Any rule the floor uses on 50% or more of its tasks is flagged as guessable (likely candidates: R3 from the empty `rand_id` cue, R4 from the `unit` column, R5 from `ctsubmit schema`), and any rule the ceiling uses on 85% or fewer is flagged as weakly stated. If the gate fails, fix the environment (for example make R3 or R4 less guessable) and rerun it. The gate results get reported either way. Infrastructure errors (driver exit, timeout, failed model call, missing feedback turn) are rerun, never scored.

## Validation without models (done)

`bespoke/test_bespoke.py`, scripted solvers that read only what the agent can see:

- The oracle solver passes all 30 learning and all 43 held-out tasks, and uses every rule on every task.
- The seed-only solver passes exactly the 12 tasks that need no hidden rule (5 learning, 7 held-out) and fails the other 61.
- Leaving out one rule fails exactly the tasks tagged with it: R1 7 learning and 11 held-out, R2 7 and 11, R3 10 and 10, R4 7 and 9, R5 6 and 20. The checker's reason code names the missing rule in each case.
- Leaving out one rule gives that rule the outcome broken; with R1 or R2 left out the silent rules of the task are unassessed, otherwise the task's other rules stay satisfied. A loud rule fixed after its error is satisfied but not used.
- Every QA query from these scripted failures names symptoms only (see Feedback), and a scripted floor and ceiling give a pooled used rate of 0% and 100% through `bespoke.analysis gate`.
- E214 and E331 appear only when their rule is broken. Breaking R3, R4 or R5 leaves every byte of tool output unchanged. W090 shows exactly on decoy tasks, and a solver that acts on it (adds a locale field) still passes every task.

## Threats

- Fixed rule order. Each rule enters once, at a fixed position, so difficulty and position are confounded. A rule learned late may just be harder.
- One model, one learning run per arm. A second run could write different skills. Intervals resample tasks, not runs.
- Synthetic workflow. The rules are arbitrary by design. Real hidden rules come with context that may make them easier or harder to infer.
- Guessable rules. A strong model may exclude screen failures or convert to mg without being told. The floor gate measures this.
- The QA query, the memory toolset, the held review and the second turn in one conversation were read from the `b1db37d` source and still need a one-task smoke test before the runs. The curator does not run in these processes (see Arms).
- The QA queries for R3 and R4 point close to the cause. Run B measures learning from symptom-level feedback, not from a bare pass or fail.
- The model is served through an Azure deployment rather than the subscription route of the first study; the reasoning effort is the same (`medium`), but serving differences cannot be ruled out.
- The agent could edit `~/.ctsubmit`. The checker fails a submission that does not match the logged hash, and the traces are kept.

## Cost estimate

- Floor and ceiling gate: 43 held-out tasks x 2 arms = 86 sessions.
- Learning runs: 2 x 30 learning sessions, plus 2 x 4 checkpoints x 14 subset tasks = 112, plus 2 x 43 final held-out = 86. About 260 sessions after the gate.

## Files

| File | Contents |
|---|---|
| `ctsubmit.py` | The tool copied into each sandbox |
| `environment.py` | Rules, seeded generator, checker, rule outcomes, QA queries, discovered check, oracle skill |
| `solver.py` | Scripted reference solver used by the tests |
| `run.py` | Learning and evaluation commands, reusing `study.py` |
| `analysis.py` | Pre-registered gate analysis and run-record export |
| `model.json` | Model, provider type and reasoning effort (endpoint and key come from the environment) |
| `study.json` | Run settings, checkpoints, held-out subset |
| `docs/ctsubmit.md` | The base-workflow docs given to the agent |
| `skills/seed`, `skills/oracle` | The floor and ceiling skills |
| `tasks/` | Generated tasks and `manifest.json` |

## Deviations

Changes after the pre-registration commit (`0bad3fa`), before any gate run:

1. Reasoning effort. The plan said it is set to `medium` through `agent.reasoning_effort` in the run's config. The driver builds the agent directly and passes no reasoning config, as in the first study, so that key had no effect and was removed. The Responses transport then sends its default, `medium`, on both the first study's route and this one (the effort ladder depends on the model name only). The effective setting is unchanged.
2. `ctsubmit.py` gained `from __future__ import annotations` so it runs under the host's Python 3.9 (`#!/usr/bin/env python3`). Behaviour and output are unchanged; the tests pass.
3. `run.py` gained a `session` command for one-task smoke runs (kept in their own folder) and a `--mask` option that also hides single files; on the work VM the Docker socket is hidden this way.
4. Smoke result (L08 with memory, review and QA query; H02 floor): both ran end to end with no infrastructure error. Recorded in `bespoke/results/smoke.md`.

Changes made after the floor and ceiling results were seen, before any learning run:

5. Floor and ceiling result. The floor passed 22 of 43 held-out tasks (51%) and the ceiling 43 of 43 (100%). On the pre-registered pooled used rate the floor scored 40% and the ceiling 100%, so the gate failed its 30% floor limit. The floor followed R4 on 5 of 6 assessed tasks and R5 on 15 of 17 without being told. In 8 floor runs the agent did not submit because of the W090 warning.
6. The gate is dropped and the environment is kept as it is. The learning runs go ahead.
7. The primary measure is now the held-out task pass rate. Gap closed = (learned - floor) / (ceiling - floor) on that rate. The per-rule measures are no longer primary.
8. The intermediate checkpoint evaluations are dropped. Runs A and B are evaluated once, after task 30, on the 43 held-out tasks.
