# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions: [Semantic Versioning](https://semver.org).

## [Unreleased]

### Added

- `fastnet info`: system, memory, state folder, engine limits, modes, proxies (credentials masked). `--json` for scripts.
- `fastnet fileinfo FICHIER`: size, real type read from the content, extension mismatch, HTML-instead-of-file warning, entropy, hashes (`--algo`, repeatable).
- `fastnet urlinfo URL`: decomposes an address offline, redacts credentials and sensitive query values, warns about plain HTTP, local hosts and invalid names.
- `fastnet features [--filter TEXTE]`: catalogue of the 213 functions of the new `fastnet.toolbox` package (sizes, hashing, file names, URLs, timing, file types, disk space, statistics, text, redaction, network addresses), each registered with a description. The last 100 cover DNS and subnet addresses, Ethernet goodput and bandwidth-delay maths, bufferbloat grades, French dates and wording, and numeric helpers.

- NetBoost live dashboard: download and upload gauges compared with your plan, live curve, connection diagram (PC, network card, box, Internet), latency and loss gauges. Plan and targets are kept in the browser.
- NetBoost advanced settings: TCP autotuning, congestion provider, ECN, RSS, and the network card's receive and transmit buffers, interrupt moderation, flow control and large send offload. Each change is read back; original values go to `backup.json` and are restored by « Tout restaurer ».
- NetBoost « Optimiser et mesurer »: measures download and latency under load, applies a profile, measures again. The change is kept only if download gains 3 % or more, or loaded latency drops by 20 % or more without losing download. Otherwise it is reverted.
- NetBoost PC priority: Windows QoS rules that mark real-time applications (DSCP 46) and cap upload for background applications. Only rules named `NetBoost-*` are created or removed.
- NetBoost statistics for live traffic and optimisation runs, a connections donut and a loaded-latency chart.
- NetBoost « Performances du PC »: processor, memory, disks, graphics card and network, read every 1 to 2 seconds from the same Windows counters as Task Manager. Each element has a curve of its recent history, average and maximum, and its own details: base and current speed, cache, virtualisation, per-core load, memory committed and pools, memory modules, disk type and response time, GPU engines and processes using the GPU, driver. The most active processes are listed by CPU and by memory. Disk temperature and wear need administrator rights (`NetBoost.bat` without `--no-admin`). Nothing leaves the PC.
- NetBoost « Serveur DNS » accepts any IPv4 address (primary, optional secondary). « Tester cette adresse » measures it without changing any setting; « Appliquer ce DNS » sets it, and the server refuses malformed, `0.0.0.0`, broadcast or multicast addresses. The last address used is remembered in the browser, and « Tout restaurer » brings back the original DNS.

### Fixed

- `auto` no longer changes the number of connections before it has received 512 KiB. On a very slow line it mistook noise for a gain, and opened connections that only cost data.

## [1.0.0] - 2026-12-30

First public version. The command line, exit codes and JSON formats are now stable.

### Added

- `fastnet ethernet`: negotiated speed, duplex, drops, driver resets, best speed seen, and what to do. `--watch` follows the link live.
- `fastnet diagnose`: link, router, internet, DNS and first request measured separately, latency under load on request, causes listed in the order to fix them. Versioned JSON.
- `auto` mode that changes the number of connections according to the measured speed, and slows down on `429`, `503` or cuts.
- `fastnet tune` and `fastnet restore`: dry run by default, confirmation, backup, read-back.
- `--limit`, `--interface`, `--header`, `--discard-partial`, `--progress json`, `--state-dir`, `--version`.
- NetBoost: Ethernet card, live link tracking, reversible Energy Efficient Ethernet setting, `--no-admin`.
- Benchmarks with latency, refusals and a saturated line, five runs each, tables generated from the data.
- Installable package, documentation site, continuous integration.

### Changed

- **Breaking:** modules moved into the `fastnet` package. `python main.py`, `python daemon.py` and `python benchmark.py` still work.
- **Breaking:** logs and state moved out of the program folder, to the user's state folder. Old files in `logs/` are left untouched.
- New exit codes: 3 integrity, 4 disk, 5 link problem (`ethernet`), 130 interrupted.
- Fewer, longer requests, and an equal first share for each connection.
- Resume format 4. Downloads interrupted with the previous version can still be resumed.
- Python 3.10 or later (was 3.12).

### Fixed

- Parts of two versions of a remote file could be combined if the file changed during the download.
- After a power cut, the resume state could count data that had not reached the disk.
- An unplugged Ethernet card could be shown as the active one.
- `Retry-After` longer than the limit led to an early retry instead of a clear failure.
- NetBoost did not start from a folder whose name contains an apostrophe or parentheses.

### Removed

- `download/parallel.py`, replaced by the planner and the controller.

### Security

- `If-Range` on every partial request when the server gives a strong `ETag`.
- Private headers are not sent to another host after a redirect.
- Query strings are masked in messages and logs. Resume files no longer contain the URL.
- NetBoost checks the `Host` header, limits request size and sets a strict content policy.

[Unreleased]: https://github.com/kandjourac1-arch/fastnet/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/kandjourac1-arch/fastnet/releases/tag/v1.0.0
