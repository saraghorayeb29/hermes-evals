# hermes-evals

Hermes Agent writes notes to itself after a task and reads them on later ones. I wanted to know whether this makes it better at the job.

## Approach

I separated learning from testing. Hermes first works through a set of practice tasks and updates its notes after each one. I then freeze the notes and give them to a fresh Hermes, which attempts tasks it has not seen. The model, tools and prompt stay the same, so any difference comes from the notes.

I ran this in two settings:

- **Spreadsheet tasks from a public benchmark.** Hermes reviews its own work and nobody tells it whether the result was correct.
- **A reporting tool I invented.** Its documentation leaves out some of the rules, so the model cannot know them in advance. After each practice report, Hermes can receive a message saying what looks wrong, but not why.

## What I learned

On the spreadsheet tasks, I found no clear improvement. Hermes kept adding to its notes, and every later run had to read them, which made it more expensive.

Feedback on the invented tool gave Hermes something to learn from. In most runs it worked out a missing unit conversion, wrote it down and applied it correctly to new reports. It also missed another rule every time, despite being told that something was wrong.

My conclusion is that the notes can help Hermes retain a correction, but not reliably. I did not find evidence that it improves by reviewing its own work without feedback.

The [full study](docs/STUDY.md) covers the design, results and limitations.

## Reproduce the spreadsheet analysis

This rebuilds the results from the saved runs, without calling a model.

```bash
uv run --with matplotlib --with openpyxl python analysis.py --out check
```
