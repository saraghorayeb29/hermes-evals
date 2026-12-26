# hermes-evals

Hermes Agent writes notes to itself after a task and reads them on later ones. I wanted to know whether that makes it better at the job.

In my tests it did not. On spreadsheet tasks the notes made no measurable difference, and they made every run more expensive.

![Pass rate on 40 new tasks after 0, 10, 20 and 30 practice tasks, with wide overlapping intervals](results/figures/held_out_curve.png)

## What I did

Hermes worked through 30 spreadsheet tasks and updated its notes after each one. I froze copies of the notes along the way, then gave each copy to a fresh Hermes and tested it on 40 tasks it had not seen. The model, tools and prompt stayed the same.

| | No notes | Notes after 30 tasks |
|---|---|---|
| New tasks passed | 62.5% | 68.8% |
| Tokens per run | 24,144 | 39,468 |

The difference in pass rate is within the noise (95% interval from 1 point worse to 14 points better). The notes only ever grew, from 1.2 kB to 16.3 kB, and every later run had to read them. This is one model and one learning run, so a small gain could still exist.

## A second test

I then invented a reporting tool that no model could have seen in training. Without notes, Hermes passed 22 of 43 tasks. With its own notes it passed 10 in one run and 9 in another. Both times it had written itself a rule to ask before submitting when a dose unit was not documented, which is sensible, but nobody was there to answer. [Results of the second test](https://github.com/saraghorayeb29/hermes-evals/blob/bespoke-env/bespoke/RESULTS.md).

## Check the numbers

This rebuilds the results from the saved runs, without calling a model.

```bash
uv run --with matplotlib --with openpyxl python analysis.py --out check
```

The [full study](docs/STUDY.md) covers the design, all the comparisons and how to run it again.
