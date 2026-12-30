# Security policy

## Supported versions

Only the latest `1.x` release receives security fixes.

## Reporting a vulnerability

Report it privately on GitHub: repository **Security** tab, then **Report a vulnerability**. Please do not open a public issue.

Include the version, the steps to reproduce and the impact. Volunteers maintain this project. They aim to answer within about two weeks, without a guarantee.

## Scope

In scope, for example:

- writing outside the chosen output path;
- accepting data from two versions of a remote file, or a wrong hash;
- sending `--header` values to another host after a redirect;
- secrets or signed URLs in logs, state files or messages;
- a web page or another machine driving the NetBoost local server;
- a system setting changed without confirmation or backup.

Out of scope: an attacker who already controls your user account, and the content of the files you choose to download.

The protections in place and their limits are described in [docs/security.md](docs/security.md).
