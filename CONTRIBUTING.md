# Contributing

Thank you for helping. Comments and messages in the code are in French; issues and pull requests are welcome in English or French.

## Set up

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev,docs]"
```

## Check your change

```bash
python -m unittest discover -s tests
ruff check . && ruff format --check .
mypy
mkdocs build --strict       # documentation only
```

Tests never use the internet: `tests/http_server.py` simulates slow, broken and hostile servers. Some tests need Windows (`NetBoost.bat`) or Node.js (web interface rules); they are skipped elsewhere.

## Performance changes

Send the JSON files, not just a number:

```bash
python scripts/benchmark.py --list
python scripts/benchmark.py par-connexion-8m --json before.json
```

- at least 5 repetitions, on an otherwise idle machine;
- before and after, on the same machine;
- always include `plafond-global`, where no gain is possible.

After replacing files in `docs/benchmarks/v1/`, run `python scripts/render_benchmarks.py`. It rewrites the tables and the chart. Never edit them by hand.

## Ethernet rules

The rules exist twice: in `src/fastnet/diagnostics/link.py` and in `index.html`. Both are tested against `tests/contracts/ethernet_cases.json`. Add your case there first.

## Commits and pull requests

- [Conventional Commits](https://www.conventionalcommits.org): `feat:`, `fix:`, `perf:`, `docs:`, `test:`, `chore:`.
- One subject per pull request.
- No contributor agreement. By contributing you accept that your work is published under the [MIT license](LICENSE).

A review looks at correctness first, then at failure cases, then at simplicity. A change that bypasses an ISP limit, a paywall, DRM or a security control will be refused.
