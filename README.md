# hermes-evals

Does Hermes Agent get better at a kind of task after it has done that kind of task?

Hermes writes skills from its own work. After a turn, a background review reads the conversation and creates or corrects a skill. This repository measures the effect of those skills on tasks that the agent has not seen, with the skills frozen.

## The question and the design

The treatment is the content of the skill folder that a fresh Hermes starts with. The model, the Hermes commit, the tools, the prompt and the tasks stay fixed.

1. **Learn.** One Hermes starts with an empty skill folder and solves 30 learning tasks in a fixed order. The skill review is on. Each task starts from the skill folder that the previous task left. The folder is copied after each task.
2. **Freeze.** The copies after 0, 10, 20 and 30 tasks are the checkpoints. Checkpoint 0 is the empty folder.
3. **Test.** For each checkpoint, a fresh Hermes loads the copy and solves the same 40 held-out tasks. The review is off and each run gets its own copy, so no run can change the skills that another run reads.
4. **Compare.** Each task is scored by the benchmark authors' grader. Every comparison is paired on the task.

Two more arms run on the same held-out tasks:

- **Shipped skill.** The `microsoft-office` skill from the pinned Hermes checkout, unchanged. It separates "a skill that Hermes wrote" from "any spreadsheet skill".
- **Learning tasks.** The no-skill arm and the last checkpoint also run on the 30 learning tasks. The gain there against the gain on held-out tasks is the retention.

## What is measured

| Quantity | Definition |
|---|---|
| Held-out pass rate | Mean over tasks of the task's pass rate over its repeats |
| Paired difference | Arm minus no-skill arm on the same tasks, with a 95% bootstrap interval that resamples tasks |
| Retention | Gain on held-out tasks minus gain on learning tasks, both against the no-skill arm (Piao et al.) |
| Cost of learning | Tokens of each learning task, and tokens of the review that followed it |
| Cost of use | Tokens per held-out run, paired against the no-skill arm |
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

## Run it

Requirements: Linux with `bwrap`, Python 3.12, `uv`, LibreOffice, and a Hermes login for the provider in `study.json`.

```
python study.py fetch
python study.py controls
python study.py split
python study.py learn
python study.py evaluate --tasks held_out --repeats 2
python study.py evaluate --tasks learn --arms no_skills learned_30 --repeats 1
python analysis.py ~/hermes-evals-study/runs --out results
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

## Status

The code and the tests are complete. The first full run is in progress. This file reports no result yet.

## Limits

- One model (`gpt-6-luna`), one task family, one learning order and one learning run. A second learning run can write different skills. The result describes this stream, not Hermes in general.
- The tasks are within one task type. The study says nothing about transfer to another type.
- The review interval is 1, not the default 10. Memory is off.
- LibreOffice stands in for Excel in the grader. The golden-workbook control removes the tasks where that changes the answer, so the surviving set is not the full benchmark.
- 40 held-out tasks give wide intervals. The report states the interval for every difference.

## Sources

- Piao, Wang, Chen. Do self-evolving skills generalize to held-out tasks? arXiv 2609.39148. Frozen skills, a locked test set, and retention.
- Zhang. What does a skill actually do? Estimands and evaluation validity for tool and skill use in LLM agents. arXiv 2609.33153. Total effect against trigger-conditioned contrasts, and flips against harm.
- Ma et al. SpreadsheetBench: towards challenging real world spreadsheet manipulation. NeurIPS 2024, arXiv 2406.14991. Data under CC BY-SA 4.0.
- Hermes Agent, commit `b1db37d2b950d6baee178d0d329e94775af3c527`.
