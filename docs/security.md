# Security design

How to report a problem: see [SECURITY.md](https://github.com/kandjourac1-arch/fastnet/blob/main/SECURITY.md).

| Risk | Protection |
|---|---|
| Interception | TLS always verified, no option to turn it off |
| Dangerous URL | `http` and `https` only; control characters refused |
| Redirects | 10 at most. `--header` values are never sent to another host, port or scheme |
| Writing in the wrong place | Names taken from a URL are cleaned; device names and folders are refused |
| Corrupted file | Position, size and version checked for each part, optional SHA-256, then atomic rename |
| Full disk | Space checked first; a write error stops the transfer and keeps the resume data |
| Secret in a log | Query strings, user names and passwords in URLs are masked. Resume files store only a hash of the URL |
| Command injection | No shell, arguments passed as a list |
| System change | Dry run by default, confirmation, backup, read-back, `restore` |

## NetBoost

The local server listens on `127.0.0.1` only. Each launch creates a random token; requests without it are refused. The `Host` header is checked against DNS rebinding, there is no CORS, bodies are limited to 4 KB and routes come from a fixed list. The page loads no code from the internet and has a strict content policy. Its speed test downloads data from Cloudflare, only when you start it.

NetBoost asks for administrator rights to change settings. `NetBoost.bat --no-admin` runs in read-only conditions: diagnosis works, changes fail.

## Known limits

- Without a strong `ETag` or a `--sha256`, a server that changes a file without changing its size or date cannot be detected.
- Another program running under your account can read your files and the NetBoost token.
- `--header` values are visible in the process list while the command runs.
