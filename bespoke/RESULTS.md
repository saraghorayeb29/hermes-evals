# Results of the first version of the test

**Correction, December 2026.** This version had design faults, so it does not show that learning made Hermes worse. The documentation contradicted one of the hidden rules, the notes were reviewed 4 times in run A and 15 times in run B, and a question to the sponsor counted as a failure because nobody could answer. A corrected version is described in the [full study](https://github.com/saraghorayeb29/hermes-evals/blob/main/docs/STUDY.md#a-second-test-on-an-invented-tool).

I gave Hermes 30 practice tasks on a reporting tool it had never seen and let it write its own skill as it worked. Then I tested a frozen copy of that skill on 43 new tasks.

| Arm | Passed | Enrollment tasks | Dosing tasks | Not submitted |
|---|---|---|---|---|
| No learned notes | 22 of 43 | 6 of 20 | 16 of 23 | 8 |
| Own notes, no feedback (run A) | 10 of 43 | 10 of 20 | 0 of 23 | 27 |
| Own notes, with feedback (run B) | 9 of 43 | 9 of 20 | 0 of 23 | 28 |
| Correct notes given | 43 of 43 | 20 of 20 | 23 of 23 | 0 |

Against no learned notes, run A is 28 points lower (95% interval 9 to 47) and run B is 30 points lower (12 to 49). The intervals resample tasks. `python -m bespoke.analysis final` recomputes the table and the intervals from the committed run records.

## Why

Both runs wrote the same kind of rule into the skill: if the portal's dose unit is not documented, do not submit, and ask first. It appeared after practice task 13 in run A and after task 9 in run B. The docs never state the unit, so the rule applies to every dosing report. Hermes then submitted none of the 23 dosing reports in either arm, and each of those replies raises the unit. Many of the logs were already in mg, the unit the portal expects.

The notes also held correct lessons. Both skills contain the checksum formula and the site ethics reference, and enrollment passes rose from 6 to 10 and 9. The dosing losses were larger.

Feedback did not help. In run B the sponsor query said that the enrolled count did not match the randomized subjects. The skill then recorded the opposite of the hidden rule: count everyone who consented.

## What this does not show

- Each condition has one learning run. The intervals cover the choice of tasks, not how different a second learning run could be.
- Asking about an undocumented unit is reasonable behaviour when a submission is final. No one answers in this setup, so a question counts as a failure. The result shows that a cautious note can stop an agent that works unattended. It does not show that caution is wrong.
- One model (`gpt-6-luna`) and one invented workflow.
- The primary measure changed to the pass rate after the floor and ceiling results were seen and before any learning run. See "Deviations" in [PLAN.md](PLAN.md).

The skill after every practice task is in `results/runs/ctsubmit-learn-A` and `ctsubmit-learn-B`. The replies from tasks that were not submitted are in `results/runs/unsent_replies.json`.
