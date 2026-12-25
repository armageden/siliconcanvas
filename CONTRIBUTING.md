# Contributing to SiliconCanvas

## Development setup

Requirements: Python 3.11 or newer and the packages in `pyproject.toml`.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e . pytest pytest-qt pytest-cov ruff mypy build
```

On Windows, activate with `.venv\Scripts\activate`.

## Checks

Run these before opening a pull request:

```bash
ruff check .
ruff format --check .
mypy
pytest
python scripts/docs-check.py
```

If the local `mw2/` reference corpus is present, also run:

```bash
python scripts/verify.py
```

`mw2/` is an untracked compatibility corpus copied from the legacy freeware release. Do not add it, its binary, or its assets to the repository. Tests that need it must skip cleanly when it is absent. New tests should use the self-authored fixtures in `tests/fixtures/`.

## Style

- Keep the existing behavior of the engine modules intact. Rectangular geometry, `.MSK` round trips, `.rul` parsing, extraction, and simulation convergence are protected by tests.
- Use type hints on new functions and avoid broad refactors mixed into behavior changes.
- Keep documentation single-homed. Update `README.md`, `docs/FORMATS.md`, `docs/REVERSE_ENGINEERING.md`, or `docs/DESIGN_RESEARCH.md` in place when behavior changes.
- After code or config changes, run `python scripts/docs-check.py` and update affected docs.

## Pull requests

- Describe the user-visible change and the tests that cover it.
- Keep changes focused. Separate engine changes from GUI restructuring.
- Do not include generated caches, local reports, or the reference corpus.
