# hermes-evals

Do AI agents that write notes to themselves after each task actually get better at the job?

Several agent designs assume they do. Reflexion agents write a reflection after a failed attempt and read it on the next one (Shinn et al., 2023), Voyager keeps a growing library of code skills (Wang et al., 2023), and Agent Workflow Memory stores routines from past tasks for later ones (Wang et al., 2025). Huang et al. (2024) give a reason for doubt. Without outside feedback, models asked to correct their own reasoning often do not improve, and sometimes get worse. Hermes Agent ships such a loop. After a task, a background review reads the conversation and creates or patches a skill file.

In this study I could not detect a gain. Across 670 graded Hermes sessions on SpreadsheetBench Verified tasks (Ma et al., 2024), the skill after 29 rounds of review passed 3.3 points more often than its first version, with a 95% interval of -2.2 to +10.0, and exactly as often as no skill at all. The cost was clear: the skill grew from 1.2 kB to 16.3 kB and added about 9,500 tokens to every later run. This is one model, one task family and one learning run, and the intervals are wide enough that a real gain of a few points would not show, so the fair summary is "no gain detected", not "no gain".

## What I ran

The only thing that changes between arms is the skill folder that a fresh Hermes starts with. The model (`gpt-6-luna`), the Hermes commit (`b1db37d`), the tools, the prompt and the tasks stay the same.

First, one Hermes instance started with an empty skill folder and worked through 30 learning tasks in a fixed order, with the skill review running after every task. I copied the skill folder after each task. Those copies are frozen checkpoints. The copy after task 1 is the skill as first written, and the copies after tasks 10, 20 and 30 hold the same skill after more rounds of review.

Then I tested the checkpoints. Each test run starts a new Hermes with one frozen copy and the review switched off, so no run can change what another run reads. The benchmark authors' grader scores the output, and every comparison is paired on the task.

There are two tests.

| Test | Tasks | Arms | Repeats | Question |
|---|---|---|---|---|
| Same-task | The 30 learning tasks, run again fresh | No skill, skill after task 1, skill after task 30 | 3 | Did the review improve the skill on the work it learned from? |
| Held-out | 40 tasks Hermes never saw | No skill, skill after tasks 10, 20 and 30, shipped skill | 2 | Does a self-written skill help on new work? |

The same-task test is the direct test of the review. Comparing the skill after task 30 with the skill after task 1 holds authorship fixed, since Hermes wrote both and they differ only by 29 rounds of review. The held-out test adds the `microsoft-office` skill that ships with Hermes, unchanged, to separate "a skill Hermes wrote" from "any spreadsheet skill".

The tasks come from SpreadsheetBench Verified (Ma et al., 2024), a set of 400 spreadsheet questions from Excel forums, each with an initial and a golden workbook. The agent edits the workbook with Python in a terminal. A task was eligible only if its golden workbook passes the grader and its initial workbook fails. A seeded split then assigned eligible tasks to the learning and held-out sets before any agent ran. A run counts as a pass or a fail only if the agent finished and the grader ran. Timeouts, crashes and failed model calls are infrastructure errors, which get rerun and never count as failures. None occurred in the reported runs.

A pass rate is the mean over tasks of each task's pass rate over its repeats. Intervals are 95% bootstrap intervals that resample tasks. The paired difference measures the total effect of installing a skill folder, not the effect of the agent opening the skill in a given run (Zhang, section 3.5).

## Results

The held-out test ran at study commit `6a85b9f` and the same-task test at `6c877a1`. The two commits differ in the analysis and the arm list, not in how a run is executed. All numbers below come from `results/report.json`, which `analysis.py` rebuilds from the run records in `results/runs/`.

### The review did not measurably improve the skill

![Same-task test](../results/figures/same_tasks.png)

| Arm, on the 30 learning tasks | Pass rate (95% interval) | Tokens per run |
|---|---|---|
| No skill | 74.4% (60.0 to 87.8) | 25,160 |
| Skill after task 1 (1.2 kB, never patched) | 71.1% (56.7 to 84.4) | 30,973 |
| Skill after task 30 (16.3 kB, 32 patches) | 74.4% (61.1 to 86.7) | 40,475 |

30 tasks, 3 repeats per task and arm.

| Comparison | Difference in points (95% interval) | Tasks better, worse | Extra tokens per run (95% interval) |
|---|---|---|---|
| 29 rounds of review: task 30 against task 1 | +3.3 (-2.2 to +10.0) | 4, 2 | 9,502 (7,665 to 11,536) |
| Writing a skill: task 1 against no skill | -3.3 (-11.1 to +4.4) | 3, 4 | 5,813 (3,950 to 7,557) |
| Both: task 30 against no skill | 0.0 (-6.7 to +7.8) | 3, 4 | 15,314 (12,792 to 17,583) |

After 29 rounds of review the skill passes 3.3 points more often than the first version, and the interval includes zero. It passes exactly as often as no skill. The cost, on the other hand, is clear. Each round made the skill longer, and by task 30 it added about 9,500 tokens to every run compared with the first version.

The review also did not fix the tasks it watched Hermes fail. Hermes failed 7 of the 30 learning tasks while it learned. On those 7, the final skill passes 19% of runs, the first skill 14% and no skill 24%.

Rerunning the learning tasks invites one obvious worry, that a skill simply stores their answers. A search of every checkpoint for the golden formulas and text values of the 30 learning tasks found a single hit, the column header `residuals` in the final skill, which is a label and not an answer.

### No gain on unseen tasks was detected either

![Held-out pass rate against experience](../results/figures/held_out_curve.png)

| Skill folder | Held-out pass rate (95% interval) | Difference from no skill (95% interval) | Tasks better, worse | Tokens per run |
|---|---|---|---|---|
| No skill | 62.5% (48.8 to 75.0) | | | 24,144 |
| Hermes skill after 10 tasks | 66.2% (52.5 to 78.8) | +3.8 (-5.0 to +12.5) | 6, 4 | 32,774 |
| Hermes skill after 20 tasks | 60.0% (47.5 to 72.5) | -2.5 (-11.2 to +6.2) | 6, 8 | 36,120 |
| Hermes skill after 30 tasks | 68.8% (55.0 to 81.2) | +6.2 (-1.2 to +13.8) | 8, 3 | 39,468 |
| Shipped `microsoft-office` skill | 62.5% (48.8 to 75.0) | 0.0 (-10.0 to +10.0) | 7, 8 | 58,800 |

40 held-out tasks, 2 repeats per task and arm.

![Paired difference from the no-skill arm](../results/figures/paired_difference.png)

Every interval includes zero, and the curve goes up, down and up again, so there is no trend with experience. The "better" and "worse" counts are the size of the noise. In the no-skill arm alone, the two repeats of the same task disagree on 8 of 40 tasks. The shipped skill is the most expensive arm, adding 34,656 tokens per run (30,211 to 38,559) for the same pass rate as no skill.

### What the review actually did

![Learning stream](../results/figures/learning_stream.png)

The review kept a single skill and kept appending to it. It patched that skill 32 times, and the file grew from 1.2 kB after task 1 to 5.6 kB, 10.2 kB and 16.3 kB after tasks 10, 20 and 30. Most of its lines are rules for one kind of task. The three checkpoints are in `results/skills/`.

Learning cost about as much as the work itself. The 30 learning tasks used 1,179,932 tokens and the 30 reviews that followed them used 1,166,897.

My reading is that, for this model and this task family, the review turns each task into a new rule and adds it to one growing file. Every later run pays to read that file, and neither test shows a pass-rate gain. Two variants seem worth testing next with the same design: a review that rewrites the skill to a fixed size instead of appending, and a review that only patches after a failed task.

## A second test on an invented tool

`ctsubmit` is a reporting tool I made up, so no model has seen it. Its documentation leaves out several rules. Some give an error message when broken, and others are accepted and only show up in the grading.

**First version.** With `gpt-6-luna`, Hermes passed 22 of 43 new tasks without notes, 10 with notes written without feedback and 9 with notes written with feedback. I no longer read this as evidence about learning, for these reasons:

- The documentation said to count subjects who consented, and the hidden rule was to count only those who were randomized.
- A submission was final, the dose unit was not documented, and nobody could answer a question. Both sets of notes told Hermes to ask first, so it submitted none of the 23 dosing reports.
- The notes were reviewed after 4 of the 30 practice tasks without feedback and after 15 with it, so the two conditions differed in more than the feedback.
- There was one learning run per condition.

The runs are on the [`bespoke-env` branch](https://github.com/saraghorayeb29/hermes-evals/blob/bespoke-env/bespoke/RESULTS.md).

**Second version.** I fixed these faults, reviewed the notes after every practice task, and used three learning runs per condition with the practice tasks in a different order. Each set of notes was tested on 60 new tasks, twice. The model was `claude-sonnet-4-6`. `gpt-6-luna` did not go further than the first check, because it guessed one of the hidden rules without notes.

| Notes | New tasks passed | Each learning run | Difference from no notes |
|---|---|---|---|
| None | 23% [13%, 35%] | | |
| Own, no feedback | 23% [13%, 35%] | 23%, 23%, 23% | 0 points [0, 0] |
| Own, with feedback | 41% [23%, 58%] | 50%, 23%, 50% | +18 points [0, +35] |
| Own, with feedback, at most 3.5 kB | 41% [23%, 58%] | 50%, 23%, 50% | +18 points [0, +35] |
| Correct notes | 100% | | |

The feedback named the symptom, for example a dose total that did not match, and not the rule. The runs that improved had learned the dose conversion. In the run with feedback that did not improve, Hermes left the 16 tasks that needed the conversion unsubmitted.

From practice task 22 the tool read the subject list from a different field and ignored the old one without an error. None of the nine sets of notes led Hermes to use the new field, so all 30 enrollment tasks failed in every learned condition. Limiting the size of the notes gave the same pass rate with about a fifth of the text.

**What this comparison can show.** My script wrote the feedback by comparing each report with the correct answer. Without feedback, Hermes had no way to learn the dose conversion, so it was bound to fail the 16 tasks that needed it. It could learn other rules from the error messages, but it already passed those tasks without notes by correcting the error and trying again. The gain therefore comes from one rule, and the table does not compare two equal chances to learn. It shows that Hermes can turn a correction into a rule and reuse it, in two of three runs. It does not show a general gain in ability, or that learning without feedback fails. The model also differs from the first version, so the change between the versions cannot be put down to the fixes alone.

The intervals resample both tasks and learning runs. With three learning runs they are rough, and this is one model and one invented tool. The summary is in [`results/ctsubmit_v2`](../results/ctsubmit_v2/report.md). The code and run records of this version are not in the repository yet.

## Limitations

These limits are for the spreadsheet study. It is one model, one task family, one learning order and one learning run. A second learning run could write a different skill, so the result describes this run and not Hermes in general. The study used 30 learning tasks and 40 held-out tasks, all spreadsheet tasks of one type, and I chose the benchmark, the split rule and the harness myself. The intervals on the differences span roughly 10 points either side of the estimate, so a real gain of a few points would not show up here. The fair summary is "no gain detected", not "no gain". The intervals resample tasks and do not cover variation between learning runs. Two settings differ from Hermes defaults: the review runs after every task instead of after every 10 tool-calling steps, and memory is off. The grader recalculates workbooks with LibreOffice rather than Excel, and the eligibility check drops the tasks where that changes the answer.

## How Hermes shaped the harness

Three things in the pinned Hermes source matter for anyone evaluating its learning loop.

1. One-shot mode never runs the skill review. `hermes -z` and `hermes chat -q` mark the turn as finite, and the background review is disabled for finite turns, so a harness that drives Hermes through `-z` measures Hermes with self-improvement switched off. `hermes_turn.py` uses the Python interface instead, where the review runs, and waits for the review thread before exiting.
2. The review counter starts at zero in each process and fires after 10 tool-calling steps (`skills.creation_nudge_interval`), so a short task in a fresh process may never trigger it. This study sets the interval to 1.
3. The review makes model calls of its own, which is why the learning-stream figure shows review tokens next to task tokens.

Each run gets a fresh Hermes home inside a bubblewrap sandbox. The host is read-only, the user's home is empty, and only the run's own folders are writable. The credential copied into that home has its refresh token removed, so a run can call the model but cannot rotate the owner's login.

I threw away a first full run. The agent's terminal could not import `openpyxl` in any session, because Hermes runs the agent's `python3` with its own interpreter and the library was installed for a different one. The grader still returned a pass or a fail for every run, so the outcome rule did not catch it. `study.py` now checks the task libraries inside the sandbox before each stage, and a run whose trace shows the missing import counts as an infrastructure error.

## Rerunning the analysis

The analysis makes no model call. `results/runs/` holds the `run.json` record of each of the 670 evaluation sessions and the 30 learning tasks (task, outcome, token usage, tool and skill calls, review usage), plus the skill folder after each learning task. Agent traces, workbooks and logs are not included, and `analysis.py` does not read them.

From the repository root, this rebuilds the report into a scratch folder and compares it with the committed one:

```
uv run --with matplotlib --with openpyxl python analysis.py --out check
```

Every section of `check/report.json` matches `results/report.json` except `stored_answers`, which is missing. That check needs the benchmark's golden workbooks, which are not stored here. To rebuild the full report and figures byte for byte, download the pinned benchmark files first (the download verifies a SHA-256 for each file) and regenerate in place:

```
uv run --with openpyxl python -c "import tasks, pathlib; tasks.fetch(pathlib.Path('data'))"
uv run --with matplotlib --with openpyxl --with numpy --with tqdm python analysis.py --data data
git status --short results/
```

`git status` should print nothing. The tests include a check that the committed records reproduce `results/report.json`:

```
uv run --with pytest python -m pytest -q test_study.py
```

### Running the study again

This part makes model calls. It needs Linux with `bwrap`, Python 3.12, `uv`, LibreOffice and a Hermes login for the provider in `study.json`.

```
python study.py fetch
python study.py controls
python study.py split
python study.py learn
python study.py evaluate --tasks held_out --repeats 2
python study.py evaluate --tasks learn --arms no_skills learned_1 learned_30 --repeats 3
python analysis.py ~/hermes-evals-study/runs --data ~/hermes-evals-study/data --out results
```

`learn` and `evaluate` skip runs that already have a pass or a fail, so a stopped run resumes where it left off. `evaluate` works through one seeded order of all runs, so an early stop leaves each arm with a similar share. A quota guard checks the subscription window before each batch and stops above the limits in `study.json`.

| File | Contents |
|---|---|
| `study.py` | The commands above, the fresh home, the sandbox and the outcome rule |
| `tasks.py` | Pinned download, controls, split, prompt and grading |
| `hermes_turn.py` | One Hermes session, run inside the sandbox by the Hermes interpreter |
| `analysis.py` | Statistics and figures |
| `study.json` | Model, pinned Hermes commit, seed, sizes and arms |
| `results/` | The report, figures, skill checkpoints and run records |

## Sources

- Shinn, Cassano, Berman et al. "Reflexion: Language Agents with Verbal Reinforcement Learning." NeurIPS 2023. [arXiv:2303.11366](https://arxiv.org/abs/2303.11366).
- Wang, Xie, Jiang et al. "Voyager: An Open-Ended Embodied Agent with Large Language Models." 2023. [arXiv:2305.16291](https://arxiv.org/abs/2305.16291).
- Wang, Mao, Fried, Neubig. "Agent Workflow Memory." ICML 2025. [arXiv:2409.07429](https://arxiv.org/abs/2409.07429).
- Huang, Chen, Mishra et al. "Large Language Models Cannot Self-Correct Reasoning Yet." ICLR 2024. [arXiv:2310.01798](https://arxiv.org/abs/2310.01798).
- Ma, Zhang, Zhang et al. "SpreadsheetBench: Towards Challenging Real World Spreadsheet Manipulation." NeurIPS 2024 Datasets and Benchmarks Track. [arXiv:2406.14991](https://arxiv.org/abs/2406.14991). Data under CC BY-SA 4.0.
- Piao, Wang, Chen. "Do Self-Evolving Skills Generalize to Held-Out Tasks?" 2026. [arXiv:2609.39148](https://arxiv.org/abs/2609.39148). The frozen-checkpoint and held-out design.
- Zhang. "What Does a Skill Actually Do? Estimands and Evaluation Validity for Tool and Skill Use in LLM Agents: A Critical Review." 2026. [arXiv:2609.33153](https://arxiv.org/abs/2609.33153).
- Hermes Agent, commit `b1db37d2b950d6baee178d0d329e94775af3c527`, [github.com/NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent).
