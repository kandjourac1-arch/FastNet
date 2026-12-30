## What and why

<!-- One or two sentences. Link the issue if there is one. -->

## Checks

- [ ] `python -m unittest discover -s tests`
- [ ] `ruff check .`, `ruff format --check .` and `mypy`
- [ ] New behaviour has a test that fails without the change
- [ ] `CHANGELOG.md` updated if users can notice the change
- [ ] README.md **and** README.fr.md updated if the CLI changed

## Performance changes only

- [ ] JSON results before and after, from `scripts/benchmark.py`, at least 5 repetitions
- [ ] The `plafond-global` scenario (no possible gain) is included
