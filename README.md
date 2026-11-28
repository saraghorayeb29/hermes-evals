# hermes-evals

Does Hermes Agent get better at a kind of task after it has done that kind of task?

Hermes writes skills from its own work. After a turn, a background review reads the conversation and creates a skill or patches an existing one. This repository tests two claims about that review:

1. **Self-improvement:** a skill that the review has patched many times beats the same skill as first written.
2. **Transfer:** a self-written skill helps on tasks that Hermes has not seen.

## The design

The treatment is the content of the skill folder that a fresh Hermes starts with. The model, the Hermes commit, the tools, the prompt and the tasks stay fixed.

1. **Learn.** One Hermes starts with an empty skill folder and solves 30 learning tasks in a fixed order, with the skill review on. Each task starts from the skill folder that the previous task left. The folder is copied after each task.
2. **Freeze.** The copies are the checkpoints. The copy after task 1 is the skill as first written. The copies after tasks 10, 20 and 30 hold the skill after more rounds of review.
3. **Test.** A fresh Hermes loads one frozen copy, with the review off, and solves a task. Each run gets its own copy, so no run can change the skills that another run reads.
4. **Score.** The benchmark authors' grader scores each run. Every comparison is paired on the task.

There are two tests.

| Test | Tasks | Arms | Repeats | Question |
|---|---|---|---|---|
| Same-task | The 30 learning tasks, run again fresh | No skill, skill after task 1, skill after task 30 | 3 | Did the review make the skill better on the work it learned from? |
| Held-out | 40 tasks that Hermes never saw | No skill, skill after tasks 10, 20 and 30, shipped skill | 2 | Does a self-written skill help on new work? |

The same-task test is the direct test of the review. Task 30 against task 1 holds the authorship constant: both skills are Hermes-written, and they differ only by 29 rounds of review. The held-out test needs the same-task test to succeed first, because a patch that does not help on its own task is unlikely to help on another one.

The **shipped skill** is the `microsoft-office` skill from the pinned Hermes checkout, unchanged. It separates "a skill that Hermes wrote" from "any spreadsheet skill".

**Stored answers.** A skill can pass a learning task by holding its answer. `analysis.py --data` searches each checkpoint for the golden formulas and text values of the 30 learning tasks.

## What is measured

| Quantity | Definition |
|---|---|
| Pass rate | Mean over tasks of the task's pass rate over its repeats |
| Paired difference | One arm minus another on the same tasks, with a 95% bootstrap interval that resamples tasks |
| Fix rate | Pass rate of an arm on the learning tasks that Hermes failed while it learned |
| Retention | Gain on held-out tasks minus gain on learning tasks, both against the no-skill arm (Piao et al.) |
| Cost of learning | Tokens of each learning task, and tokens of the review that followed it |
| Cost of use | Tokens per run, paired against the no-skill arm |
| Repeat noise | Share of tasks where two repeats of one arm disagree |

The paired difference is a total effect: what changes when this skill folder is installed. It is not the effect of loading a skill in a run. The report also counts the runs in which the agent called `skill_view`, as a description and not as a causal contrast (Zhang, section 3.5).

Counts of tasks that got better or worse describe flips between runs. Read them against the repeat noise of one arm. They are not the share of tasks that a skill harms.

## Tasks and grading

The tasks are SpreadsheetBench Verified (Ma et al., NeurIPS 2024): 400 spreadsheet questions from Excel forums, each with an initial workbook and a golden workbook. The agent edits the workbook with Python in a terminal.

- `study.py fetch` downloads the data, the grader and the prompt from the authors' repository at commit `49b73a9` and checks a SHA-256 for each file. Nothing from the benchmark is stored here.
- The grader is the authors' `compare_workbooks`, imported unchanged. Their LibreOffice step recalculates formulas first.
- The prompt is the authors' multi-round template. One sentence replaces their code-execution protocol, because Hermes has its own terminal.

**Controls, no model call.** A task enters the study only if its golden workbook passes the grader and its initial workbook fails. On the study machine 378 of 400 tasks qualify. 16 golden workbooks fail after LibreOffice recalculates them, 4 fail to convert, and 2 initial workbooks already pass.

**Split.** A seeded split of the eligible tasks, with both instruction types in proportion. It reads no agent outcome.

**Outcomes.** A run is a pass or a fail only when the agent finished and the grader ran. A timeout, a crashed driver, a failed model call or a failed recalculation is an infrastructure error. Such a run is kept on disk, counted per arm, and rerun. It is never a task failure.

## Three facts about Hermes that shape an evaluation

These come from the pinned source (`b1db37d`) and from smoke runs on it.

1. **One-shot mode never runs the skill review.** `hermes -z` and `hermes chat -q` mark the turn as finite, and `load_background_review_settings` returns disabled for a finite turn. The process would exit before the review ends, so this is deliberate. The effect on evaluation: a harness that drives Hermes through `-z` measures Hermes with self-improvement off. Two smoke runs through `-z`, one with the review interval set to 2, made 9 and 10 model calls and wrote no skill. `hermes_turn.py` uses the documented Python interface, where the review runs, and joins the review thread before it exits.
2. **The review counter starts at zero in each process.** The review runs when 10 tool-calling steps have built up (`skills.creation_nudge_interval`). A task of 7 to 9 steps in a fresh process never reaches 10. This study sets the interval to 1, so each learning task is followed by one review. This is a study setting, not the default.
3. **The review is not free.** In the first smoke run through the Python interface, the task used 59,528 tokens and the review that followed made 6 model calls. The stream figure reports both for every learning task.

## Isolation

Each run gets a new Hermes home with one model, memory off, no bundled skills and the curator off. The run executes inside bubblewrap: the host is read-only, the user's home is empty, and only the run's own folders are writable.

The credential in that home is a copy of the provider entry with the refresh token removed. A run can call the model. It cannot rotate the owner's login.

Hermes runs the agent's `python3` with its own interpreter. `openpyxl` and `pandas` live in one folder outside the Hermes checkout, and one `.pth` file adds that folder to the interpreter's path.

## Run it

Requirements: Linux with `bwrap`, Python 3.12, `uv`, LibreOffice, and a Hermes login for the provider in `study.json`.

```
python study.py fetch
python study.py controls
python study.py split
python study.py learn
python study.py evaluate --tasks held_out --repeats 2
python study.py evaluate --tasks learn --arms no_skills learned_1 learned_30 --repeats 3
python analysis.py ~/hermes-evals-study/runs --data ~/hermes-evals-study/data --out results
python -m unittest test_study
```

`learn` and `evaluate` skip runs that already have a pass or a fail, so a stopped run resumes. `evaluate` works through one seeded order of all runs, so an early stop leaves each arm with a similar share. A quota guard reads the subscription window before each batch and stops the run above the limit in `study.json`.

| File | Contents |
|---|---|
| `study.py` | The commands above, the fresh home, the sandbox and the outcome rule |
| `tasks.py` | Pinned download, controls, split, prompt and grading |
| `hermes_turn.py` | One Hermes session, run inside the sandbox by the Hermes interpreter |
| `analysis.py` | Statistics and figures |
| `study.json` | Model, pinned Hermes commit, seed, sizes and arms |

## Results

One learning run, on `gpt-6-luna` with Hermes at `b1db37d`. The held-out test ran at study commit `6a85b9f` and the same-task test at `6c877a1`; the two commits differ in the analysis and the arm list, not in how a run is executed. All 670 sessions ended as a pass or a fail: no infrastructure error, and no run where the agent's terminal lacked a task library. `results/report.json` holds every number below.

### 1. Self-improvement: the review did not make the skill better

![Same-task test](results/figures/same_tasks.png)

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

- **No gain from the review is established.** After 29 rounds of review, the skill passes 3.3 points more than the skill as first written, and the interval includes zero. It passes exactly as often as no skill.
- **The review did not fix its own failures.** Hermes failed 7 learning tasks while it learned. On those 7, the final skill passes 19% of runs, the first skill 14% and no skill 24%. The review saw each failure, and the patched skill still does not pass these tasks.
- **The cost of the review is established.** Each round of review made the skill longer, and the 29 rounds add 9,500 tokens to every later run.
- **The skill holds no stored answers.** The search found no golden formula and no golden value of a learning task in any checkpoint. Its one hit is the header word `residuals` in the final skill, which is a column label and not an answer.

### 2. Transfer: no gain on unseen tasks is established

![Held-out pass rate against experience](results/figures/held_out_curve.png)

| Skill folder | Held-out pass rate (95% interval) | Difference from no skill (95% interval) | Tasks better, worse | Tokens per run |
|---|---|---|---|---|
| No skill | 62.5% (48.8 to 75.0) | | | 24,144 |
| Hermes skill after 10 tasks | 66.2% (52.5 to 78.8) | +3.8 (-5.0 to +12.5) | 6, 4 | 32,774 |
| Hermes skill after 20 tasks | 60.0% (47.5 to 72.5) | -2.5 (-11.2 to +6.2) | 6, 8 | 36,120 |
| Hermes skill after 30 tasks | 68.8% (55.0 to 81.2) | +6.2 (-1.2 to +13.8) | 8, 3 | 39,468 |
| Shipped `microsoft-office` skill | 62.5% (48.8 to 75.0) | 0.0 (-10.0 to +10.0) | 7, 8 | 58,800 |

40 held-out tasks, 2 repeats per task and arm.

![Paired difference from the no-skill arm](results/figures/paired_difference.png)

- **Every interval includes zero.** The curve goes up, down and up, so it shows no trend with experience.
- **Repeat noise is as large as the differences.** In the no-skill arm, two repeats disagree on 8 of 40 tasks. The "better" and "worse" counts are of that size.
- **The shipped skill costs the most and changes nothing.** It adds 34,656 tokens per run (30,211 to 38,559), and its pass rate equals the no-skill arm.

### 3. What the review did

![Learning stream](results/figures/learning_stream.png)

- **It appends.** It kept one skill and patched it 32 times. The file grew from 1.2 kB after task 1 to 5.6 kB, 10.2 kB and 16.3 kB after tasks 10, 20 and 30. Most of its 26 lines are a rule for one kind of task. `results/skills/` holds the three checkpoints.
- **It costs as much as the work.** The 30 learning tasks used 1,179,932 tokens. The 30 reviews used 1,166,897 tokens, in 94 model calls against 149 for the tasks.

### Reading

For this model and task family, the review turns each task into a new rule and adds it to one skill. The skill grows, every later run pays to read it, and no pass-rate gain is established, on the tasks it came from or on new ones. Two changes are the first to test, and this design can test both on the same tasks:

- **Consolidation:** a review that rewrites the skill to a fixed size and does not only append.
- **Selective review:** a review that patches the skill only after a failed task.

At 80% power the same-task test detects a gain of about 9 points, and the held-out test about 11 points. A 5-point gain needs about 90 same-task tasks or 180 held-out tasks, at the same repeats. These sizes come from the observed intervals of the task 30 comparisons.

### A discarded run

A first full run is not reported. In all 460 of its sessions, the agent's terminal could not import `openpyxl`: Hermes runs the agent's `python3` with its own interpreter, and the library was installed for another one. The agent edited workbooks as raw XML or stopped. The grader still returned a pass or a fail for each run, so the outcome rule did not catch it. Two changes came from this:

- `study.py` imports the task libraries inside the sandbox, with the agent's interpreter, before each stage. It stops if the import fails.
- A run whose trace holds `No module named 'openpyxl'` or `'pandas'` is an infrastructure error.

## Limits

- One model (`gpt-6-luna`), one task family, one learning order and one learning run. A second learning run can write different skills. The result describes this stream, not Hermes in general.
- The tasks are within one task type. The study says nothing about transfer to another type.
- The review interval is 1, not the default 10. Memory is off.
- LibreOffice stands in for Excel in the grader. The golden-workbook control removes the tasks where that changes the answer, so the surviving set is not the full benchmark.
- 30 same-task and 40 held-out tasks give wide intervals. The report states the interval for every difference.
- The intervals resample tasks. They do not cover the variation between two learning runs.

## Sources

- Piao, Wang, Chen. Do self-evolving skills generalize to held-out tasks? arXiv 2609.39148. Frozen skills, a locked test set, and retention.
- Zhang. What does a skill actually do? Estimands and evaluation validity for tool and skill use in LLM agents. arXiv 2609.33153. Total effect against trigger-conditioned contrasts, and flips against harm.
- Ma et al. SpreadsheetBench: towards challenging real world spreadsheet manipulation. NeurIPS 2024, arXiv 2406.14991. Data under CC BY-SA 4.0.
- Hermes Agent, commit `b1db37d2b950d6baee178d0d329e94775af3c527`.