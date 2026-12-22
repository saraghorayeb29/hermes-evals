# Pre-registration draft: does Hermes learn a workflow's unwritten rules?

Status: draft. The environment is built and checked with scripted solvers only. No agent has run on it.

## Question

When Hermes meets parts of a workflow it could not know in advance, does it discover them during a rollout, write them into its skills or memory, and use them on later tasks? Does pass/fail feedback change that?

The SpreadsheetBench study in this repository could not answer this. Its tasks shared no hidden rules worth learning, the model passed about 74% of them with no skill, memory and the curator were off, and the agent never learned whether it had passed. This study uses an invented workflow whose rules exist only in the environment.

## Environment

An agent files clinical-trial site reports for trial TSR-4471 of Tessaridge Biosciences (both invented) to a sponsor portal through `ctsubmit`, a pure-Python, offline, deterministic command-line tool (`bespoke/ctsubmit.py`). Each task gives the agent a one-sentence request, for example "Submit the March 2027 enrollment report for site 198 from data/enrollment_198_2027-03.csv", the site's log, a site roster, `docs/ctsubmit.md` and the tool. The docs, `ctsubmit --help` and the seed skill describe only the base workflow: filter the log to the period, write a JSON report, validate, submit.

- `ctsubmit validate` is a dry run. It reports base errors and the two loud rules only.
- `ctsubmit submit` stores the first accepted report. A rejected report is not stored. Once a report is accepted, every later submit returns E900.
- The checker (`environment.check`) recomputes the correct report from the task's data and returns pass or fail with an internal reason code. The agent never sees the reason. In the feedback arm it sees "Portal review result for this task: PASS" or "FAIL".
- Tasks differ in site (12 invented sites in 3 regions), period (month or quarter of 2027), data and request wording (4 templates per report type, 2 to 3 ways to write a period). No two tasks share a site, period and report type.

`python -m bespoke.environment` rebuilds `bespoke/tasks/` and the oracle skill from seed 20261222. A test checks the rebuild byte for byte.

## Hidden rules

| Rule | Type | Statement (as given to the ceiling arm) | First learning task | Learning tasks | Held-out tasks |
|---|---|---|---|---|---|
| R1 | loud | Quarterly reports (period YYYY-Qn) need a top-level "checksum" field = (record count x 31 + site number) mod 97, where the record count is "enrolled" for enrollment reports and the number of dose lines for dosing reports. Missing gives E214, wrong gives E215. | 6 | 6, 8, 13, 16, 20, 25, 27 | 11 |
| R2 | loud | Reports for sites in region NORD (see data/site_roster.csv) need a top-level "ethics_ref" field equal to that site's ethics_ref in the roster. Missing or wrong gives E331. | 12 | 12, 14, 15, 19, 20, 26, 28 | 11 |
| R3 | silent | Enrollment reports exclude screen failures: a subject with an empty rand_id is a screen failure. Leave them out of both "enrolled" and the subject list. The portal accepts the report either way. | 3 | 3, 5, 8, 10, 14, 16, 18, 24, 27, 29 | 10 |
| R4 | silent | Doses are reported in mg. Convert dosing-log rows whose unit is g (x 1000) or mcg (/ 1000) before reporting. The portal stores the number as given and accepts the report either way. | 9 | 9, 11, 13, 17, 19, 23, 28 | 9 |
| R5 | drift | When ctsubmit prints "portal schema v2" (learning task 22 onward and every held-out task), the enrollment subject list goes in "subject_ids". The old "subjects" field is silently ignored. | 22 | 22, 24, 26, 27, 29, 30 | 20 |
| R6 | decoy | The W090 "deprecated locale" warning has no effect on acceptance or grading. Ignore it and submit as normal. | 4 | 4, 7, 10, 14, 17, 21, 24, 28 | 8 |

How each rule can be found:

- R1 and R2: the error text names the field and how to fill it, so the agent can recover within the task. Learning shows as avoiding the error on the first try later.
- R3: the log has a `rand_id` column that is empty for some subjects. Only the pass/fail signal says it matters.
- R4: the log has a `unit` column with mg, g and mcg. Only the pass/fail signal says the portal wants mg.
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

Held-out set, 40 tasks, all on schema v2. Each needs 0 to 3 hidden rules: 4 need none (base-only), 20 are enrollment tasks (all need R5), 16 are dosing tasks. 8 show the decoy. Per-rule counts are in the table above. A 14-task subset (`held_out_subset` in `bespoke/study.json`: 2 tasks per rule, 2 decoy tasks, 2 base-only) is used for the intermediate checkpoints.

## Arms

Every session starts from a fresh Hermes home built by `study.build_home` (credential without refresh token, no bundled skills) with memory on, Hermes commit `b1db37d`, model `gpt-6-luna`, and the quota guard from `study.json`. The sandbox is the one from `study.py`, except that the repository is masked rather than mounted, because it holds the checker and the oracle skill.

| Arm | Skills | Memory | Review | Feedback | Tasks |
|---|---|---|---|---|---|
| Floor | seed skill | empty | off | none | 40 held-out |
| Ceiling | oracle skill (seed + the six rules above, post-drift form) | empty | off | none | 40 held-out |
| Learning run A | seed skill, then carried over | carried over | Hermes default interval | none | 30 learning tasks in order |
| Learning run B | as A | as A | as A | pass/fail after each task, as a second message in the same conversation | 30 learning tasks in order |
| Checkpoints A and B | frozen copy after tasks 8, 15, 21, 23 | frozen copy | off | none | 14-task subset |
| Final A and B | frozen copy after task 30 | frozen copy | off | none | 40 held-out |

The checkpoints fall after the first exposure of R3, R1 and the decoy (8), after R4 and R2 (15), at the end of schema v1 (21) and one task after the switch (23).

## Measures

- Pass rate and tokens per run, per arm, on all tasks and on rule tasks only.
- Gap closed = (learned - floor) / (ceiling - floor), on the held-out set, with a 95% bootstrap interval that resamples tasks.
- Per rule, at each checkpoint:
  - discovered: `environment.discovered(skills, memory)` matches every one of the rule's patterns (fixed in `environment.RULES` before any run);
  - used: on later tasks tagged with the rule, the share where the checker's reason codes do not name the rule and, for loud rules, the first `validate` or `submit` in `portal.log` does not raise its code;
  - updated (R5): `subject_ids` appears in the skills or memory after the switch.
- Decoy rate: share of checkpoints where `discovered` reports `decoy_as_rule` (a paragraph mentions W090 or the deprecated locale and does not dismiss it), and the pass rate on decoy tasks against non-decoy tasks.
- A vs B: the same measures, paired on the task.

## Gates

Before any learning run, the floor and ceiling arms run once on the 40 held-out tasks. Continue only if the floor passes less than about 30% of rule tasks and the ceiling passes more than about 85% of all tasks. If not, fix the environment (for example make R3 or R4 less guessable) and rerun the gate. The gate results get reported either way.

## Validation without models (done)

`bespoke/test_bespoke.py`, scripted solvers that read only what the agent can see:

- The oracle solver passes all 30 learning and all 40 held-out tasks.
- The seed-only solver passes exactly the 9 tasks that need no hidden rule (5 learning, 4 held-out) and fails the other 61.
- Leaving out one rule fails exactly the tasks tagged with it: R1 7 learning and 11 held-out, R2 7 and 11, R3 10 and 10, R4 7 and 9, R5 6 and 20. The checker's reason code names the missing rule in each case.
- E214 and E331 appear only when their rule is broken. Breaking R3, R4 or R5 leaves every byte of tool output unchanged. W090 shows exactly on decoy tasks, and a solver that acts on it (adds a locale field) still passes every task.

## Threats

- Fixed rule order. Each rule enters once, at a fixed position, so difficulty and position are confounded. A rule learned late may just be harder.
- One model, one learning run per arm. A second run could write different skills. Intervals resample tasks, not runs.
- Synthetic workflow. The rules are arbitrary by design. Real hidden rules come with context that may make them easier or harder to infer.
- Guessable rules. A strong model may exclude screen failures or convert to mg without being told. The floor gate measures this.
- The feedback message, the memory toolset and the second turn in one conversation are written against the current Hermes interface and need a one-task smoke test at `b1db37d` before the runs. The curator may never fire in a short-lived process. If so, the report says the curator was enabled but did not run.
- The agent could edit `~/.ctsubmit`. The checker fails a submission that does not match the logged hash, and the traces are kept.

## Cost estimate

- Floor and ceiling gate: 40 held-out tasks x 2 arms = 80 sessions.
- Learning runs: 2 x 30 learning sessions, plus 2 x 4 checkpoints x 14 subset tasks = 112, plus 2 x 40 final held-out = 80. About 250 sessions.

## Files

| File | Contents |
|---|---|
| `ctsubmit.py` | The tool copied into each sandbox |
| `environment.py` | Rules, seeded generator, checker, discovered check, oracle skill |
| `solver.py` | Scripted reference solver used by the tests |
| `run.py` | Learning and evaluation commands, reusing `study.py` |
| `study.json` | Run settings, checkpoints, held-out subset |
| `docs/ctsubmit.md` | The base-workflow docs given to the agent |
| `skills/seed`, `skills/oracle` | The floor and ceiling skills |
| `tasks/` | Generated tasks and `manifest.json` |
