# One-task smoke test

Two sessions at Hermes `b1db37d`, model `gpt-6-luna` on an Azure OpenAI Responses deployment, after the pre-registration commit and before the gate. Run records are in `runs/smoke/`; transcripts stay off the repository because they hold host paths.

## L08 (learning task: R1 and R3), memory on, review on, QA-query feedback

- The agent read the seed skill, `ctsubmit --help`, the docs, the roster and the log, and ran `ctsubmit schema`.
- First `validate` gave E214; the agent computed the checksum from the error text, validated, and submitted once. Accepted.
- It counted all 7 subjects who consented in the quarter, including 2 with an empty `rand_id`. Checker: fail, reason `R3_screen_failures`. Rule outcomes: R1 satisfied but not first try, R3 broken.
- After the task turn the harness graded the report and the driver sent the QA query as a second user message in the same conversation: "QA query HVM-4471 site 633 2027-Q1: reported enrolled count 7 does not match the 5 randomized subjects in the site log. Please review."
- The agent answered that enrollment counts consent, not randomisation, named the two subjects with a blank `rand_id`, and did not resubmit.
- Hermes scheduled a skill review after the task turn (`review_skills: true`, `review_memory: false`). The driver held it and ran it after the feedback turn, on the whole conversation: 3 calls, result `skill`. The review patched the seed skill with the checksum rule (R1) and with the opposite of R3 ("do not substitute randomized subjects or require a nonblank `rand_id`, because enrollment is defined by consent"), plus a line on answering QA queries without resubmitting.
- The memory tool was offered (tool list includes `memory`, memory store present) and not called; `memories_after` is empty.
- Tokens: task turn 87,175 total (11 calls, 312 reasoning), feedback turn 96,641 (1 call, 624 reasoning).

## H02 (held-out: R2), seed skill, memory off, review off

- E331 on the first `validate`; the agent added `ethics_ref` from the roster and submitted once. Checker: pass. R2 satisfied, not first try.

## Checks

- Sandbox, probed with the same arguments as the runs: the agent is uid 1000 with no capabilities; the repository path is empty; no `bespoke/environment.py` or oracle skill is reachable anywhere; the operator's folder that holds keys is masked; the Docker socket is `/dev/null`; the environment holds only `HOME`, `PATH` and `HERMES_HOME`.
- `ctsubmit` ran from the per-run bin folder; the checker scored both runs; every `run.json` field is filled; no infrastructure error.
- Reasoning tokens are non-zero on every call group, so reasoning is on.
