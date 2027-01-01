# Contributing to hermes-evals

Bug reports, new task environments, and analysis checks are welcome.

## Development setup

Requires Python 3.12+.

```bash
python -m unittest -v test_study
uv run --with matplotlib --with openpyxl python analysis.py --out check
```

## Guidelines

- Separate learning and held-out evaluation tasks cleanly so skill updates cannot leak into test scoring.
- Verify `python -m unittest -v test_study` passes before opening a pull request.
