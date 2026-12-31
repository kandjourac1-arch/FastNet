# Maintenance

## Release

1. Update `__version__` in `src/fastnet/__init__.py`, `version` and `date-released` in `CITATION.cff`, and `CHANGELOG.md`.
2. `python scripts/check_repo.py --release v1.0.1`
3. Merge, then tag:

```bash
git tag -a v1.0.1 -m "FastNet 1.0.1"
git push origin v1.0.1
```

The `Release` workflow tests, builds, installs the package in a clean environment, then publishes the files with SHA-256 sums and a provenance attestation. Users can check a file:

```bash
gh attestation verify fastnet-1.0.1-py3-none-any.whl --repo kandjourac1-arch/fastnet
```

## PyPI (optional)

Nothing is published until this is set up:

1. Check that the name `fastnet` is free on PyPI. If it is taken, change `name` in `pyproject.toml`.
2. On PyPI, *Publishing*, add a *pending publisher*: owner, repository `fastnet`, workflow `publish-pypi.yml`, environment `pypi`.
3. On GitHub, create the `pypi` environment and require a reviewer.
4. Run the *Publish to PyPI* workflow with the tag.

No token is stored anywhere.

## Versions

[Semantic Versioning](https://semver.org). The public interface is the command line, its exit codes and the JSON formats. Python modules may change in a minor version.

## Every month

- Merge the Dependabot updates once the checks pass.
- Look at the CodeQL and Scorecard results.
- Close or answer issues with no news for 60 days.

## Every year

- Check [the comparison](comparison.md) against the manuals, and change its date.
- Remove Python versions that no longer receive security fixes.
