# GitHub launch

Nothing here has been done: it needs your GitHub account. The commands use the official [GitHub CLI](https://cli.github.com) and run in PowerShell, from the project folder.

## 1. Sign in and set the address

```powershell
gh auth login
$owner = gh api user --jq .login
git grep -l "OWNER" -- "*.md" "*.yml" ":!docs/github-launch.md" ":!PROMPT_FASTNET_MASTER.md" | ForEach-Object {
  $path = Join-Path (Get-Location) $_
  $text = [IO.File]::ReadAllText($path)
  $text = $text -creplace 'OWNER/fastnet', "$owner/fastnet" -creplace 'OWNER\.github\.io', "$owner.github.io"
  [IO.File]::WriteAllText($path, $text)
}
git commit -am "docs: set the repository address"
```

The commits so far are signed `FastNet contributors <fastnet@example.invalid>`. To use your own name from now on, set `git config user.name` and `git config user.email`. GitHub offers a private `…@users.noreply.github.com` address in *Settings, Emails*.

## 2. Create and push

```powershell
gh repo create fastnet --public --source . --push --description "Find out why your connection is slow, starting with the Ethernet cable, and download files safely. Honest, reproducible measurements."
```

## 3. Settings

```powershell
gh repo edit --enable-issues --enable-discussions --enable-wiki=false --delete-branch-on-merge --enable-squash-merge --enable-merge-commit=false
gh repo edit --homepage "https://$owner.github.io/fastnet/"
gh repo edit --add-topic network,download-manager,http-range,throughput,bandwidth,python,windows,termux,connection-diagnostics,benchmark,ethernet
gh api -X PUT "repos/$owner/fastnet/private-vulnerability-reporting"
gh api -X PUT "repos/$owner/fastnet/vulnerability-alerts"
gh api -X POST "repos/$owner/fastnet/pages" -f build_type=workflow
```

Then run the `Docs` workflow again: `gh workflow run docs.yml`.

**Social image:** *Settings, General, Social preview*, upload `docs/assets/social.png`. GitHub has no command for this.

## 4. Labels

```powershell
gh label create performance --color 1D76DB --description "Speed of a link or transfer"
gh label create ethernet --color 0E8A16 --description "Cable, port, card"
gh label create netboost --color 5319E7 --description "Windows interface"
```

`bug`, `enhancement`, `documentation` and `good first issue` already exist.

## 5. Protect `main`

After the first green run, in *Settings, Rules, Rulesets*, create a rule for `main`:

- require a pull request;
- require the checks *Lint, types, audit*, *Package* and the *Tests* jobs;
- block force pushes and deletion.

## 6. First release

```powershell
git tag -a v1.0.0 -m "FastNet 1.0.0"
git push origin v1.0.0
```

The `Release` workflow does the rest. For PyPI, see [Maintenance](maintenance.md#pypi-optional).

## 7. Discussions

Keep the *Announcements*, *Q&A*, *Ideas* and *Show and tell* categories. First topics:

- **Announcement:** what FastNet measures, what it cannot do, how to reproduce the numbers.
- **Q&A:** "What does `fastnet ethernet` say about your link?"
- **Ideas:** "Which message should be clearer?"

## 8. First issues

Real tasks, small enough for a first contribution. Create them one by one with `gh issue create --label "good first issue" --title "…" --body "…"`.

1. **Benchmark: add a scenario where the server cuts connections.** `tests/http_server.py` can already truncate responses. Add an entry to `SCENARIOS` and its title in `render_benchmarks.py`. Done when the scenario runs and appears in the tables.
2. **English messages for `fastnet ethernet`.** The texts are in `diagnostics/link.py`. Propose a simple language choice without a new dependency. Done when both languages are tested.
3. **Show the negotiated speed on macOS.** `ifconfig` gives the media type. Done when a test parses a real sample.
4. **Accept `--limit` in bits per second.** For example `20Mbit`. Done when the parser and the help are updated, with tests for invalid values.
5. **Shell completion for bash and PowerShell.** Generated from `build_parser`, without a dependency.
6. **Document the Ethernet port speed of common routers.** A page in `docs/`, each line with a link to the maker's data sheet.
7. **Test resume after a clock change.** The state must not depend on the date. Done when a test covers it.

## 9. Making it known

Good documentation, quick answers and reproducible numbers. No bought stars, no mass posting, no invented users.
