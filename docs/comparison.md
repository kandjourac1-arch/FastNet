# Comparison

Checked on **30 December 2026** in the official manuals listed below. No speed comparison was made: only features. If a line is out of date, please open an issue.

| | FastNet 1.0 | curl | wget2 | aria2 |
|---|---|---|---|---|
| Splits one file over several connections | yes, from 1 MiB | no (`--parallel` is for several transfers) | yes, with `--chunk-size` | yes, with `-x` / `-s` |
| Default connections for one file | 4, then adaptive up to 16 | 1 | 1 (up to 5 threads with chunks) | 1 per server |
| Adapts connections to measured speed | yes | – | not documented | not documented |
| Resume | yes | yes (`-C`) | yes (`-c`) | yes (`-c`) |
| Checks a hash you give | SHA-256 | no | through Metalink | yes (`--checksum`) |
| HTTP/2 | no | yes | yes | not documented |
| HTTP/3 | no | yes, depending on the build | not documented | not documented |
| FTP, BitTorrent, Metalink | no | FTP | Metalink | all three |
| Recursive website download | no | no | yes | no |
| Speed limit | yes | yes | yes | yes |
| Link, router and DNS diagnosis | yes | no | no | no |
| Needs | Python | nothing (single program) | nothing (single program) | nothing (single program) |

**Choose curl** for APIs and scripts, **wget2** to copy websites, **aria2** for mirrors and torrents. **Choose FastNet** to understand a slow connection, or for a verified download that adapts by itself.

"Not documented" means that the manual does not mention it, not that it is impossible.

Sources: [curl manual](https://curl.se/docs/manpage.html), [wget2 manual](https://gitlab.com/gnuwget/wget2/-/blob/master/docs/wget2.md), [aria2 manual](https://aria2.github.io/manual/en/html/aria2c.html).
