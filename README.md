# hermes-evals

Controlled evaluation of whether Hermes Agent improves on unseen tasks by writing and reusing its own skill notes.

## Experimental setup

Learning and testing run in separate phases. During learning, Hermes completes a sequence of practice tasks and updates its notes after each task. The resulting notes are frozen and loaded into a fresh Hermes instance on held-out tasks while keeping the model, tools, and system prompt fixed.

Two task environments test different feedback regimes:

- Public spreadsheet tasks where Hermes reviews its own output without external correctness feedback.
- A custom reporting CLI (`ctsubmit`) with undocumented rules where Hermes receives an error signal after practice submissions saying what looks wrong without stating the underlying rule.

## Findings

Without external feedback on the spreadsheet tasks, self-written notes produced no clear gain and increased prompt tokens on every subsequent run as the notes grew.

With external error feedback on the reporting CLI, Hermes usually inferred a missing unit conversion, saved it, and applied it to held-out tasks, while consistently missing a second undocumented rule. The evidence supports skill notes as a mechanism for retaining explicit corrections rather than unsupervised self-improvement.

Full experimental design, tables, and caveats are in [docs/STUDY.md](docs/STUDY.md).

## Code and data layout

- `study.py`, `hermes_turn.py`, `tasks.py`, `analysis.py`: runner, environment wrapper, and analysis scripts.
- `test_study.py`: unit and regeneration tests (`python -m unittest -v test_study`).
- `results/runs/`: committed per-run records and skill checkpoints for the spreadsheet study, used to rebuild the report offline.
- `results/ctsubmit_v2/report.md`: summary output from the `ctsubmit` experiment (its environment runner and raw logs are not yet merged onto `main`).

## Reproduce offline

Requires Python 3.12+. Rebuilds the analysis from the committed run records with no model calls:

```bash
uv run --with matplotlib --with openpyxl python analysis.py --out check
```
