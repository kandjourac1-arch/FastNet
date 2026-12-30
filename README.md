![FastNet](docs/assets/banner.svg)

# FastNet

[![CI](https://github.com/OWNER/fastnet/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/fastnet/actions/workflows/ci.yml)
[![Docs](https://github.com/OWNER/fastnet/actions/workflows/docs.yml/badge.svg)](https://OWNER.github.io/fastnet/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)

**Find out why your connection is slow, starting with the Ethernet cable, and download files safely over several connections.**

[Français](README.fr.md) · [Documentation](docs/index.md) · [Benchmarks](docs/benchmarks.md) · [Changelog](CHANGELOG.md)

> No software can exceed the speed sold by your provider. FastNet never promises a "boost". It measures, says which part is at fault, and uses the capacity you already have.

## 30 seconds

Real output on a laptop with an Ethernet fault (messages are in French for now):

```text
Ethernet - Intel(R) Ethernet Connection (4) I219-LM
  État       : PAS DE LIEN
  Maximum    : 1000 Mb/s
  30 jours   : 93 coupures (dont 24 en 24 h), meilleure vitesse 100 Mb/s, 13 fois en half-duplex
  Dernière coupure : 2026-12-30 01:26:43
  (les mises en veille et débranchements volontaires comptent aussi)

  [!!] Aucun lien physique : la carte ne détecte rien au bout du câble.
       -> Rebranchez les deux bouts jusqu'au clic, puis essayez un autre port de la box et un autre câble.
  [ !] Lien instable : 24 coupures en 24 h.
       -> Remplacez le câble en premier (Cat 5e ou mieux), puis testez un autre port de la box.
  [ !] Le lien n'a jamais dépassé 100 Mb/s alors que la carte gère 1 Gb/s.
       -> Vérifiez si le port de la box est gigabit. Si oui, le câble n'a que 4 fils utilisables : remplacez-le par un Cat 5e ou mieux.

Internet passe actuellement par le Wi-Fi.
```

## Why FastNet

| Problem | What FastNet does |
|---|---|
| "My cable is plugged in but slow" | Reads the negotiated speed, duplex, drops and resets, and says what to replace |
| "Is it my PC, my router or my provider?" | Measures link, router, internet and DNS separately, then gives the first cause to fix |
| A server limits each connection | Opens more connections only while the total speed really increases |
| Downloads break halfway | Resumes, and refuses to mix two versions of the remote file |

What it does **not** do: bypass a provider or server limit, change system settings behind your back, disable security, or speed up a line that is already full.

## Install

Python 3.10 or later.

```bash
pipx install git+https://github.com/OWNER/fastnet
```

From a copy of this folder:

```bash
python -m pip install .
```

**Without installing:** `python -m pip install -r requirements.txt`, then `python main.py ethernet`. This also works in Termux on Android.

**Windows, without Python:** double-click `NetBoost.bat`. It opens a local page with the Ethernet card, live link tracking and optional, reversible settings.

<img src="docs/assets/netboost.png" alt="NetBoost showing an Ethernet card without a link" width="600">

## Quick start

```bash
fastnet ethernet                 # cable, speed, duplex, drops
fastnet ethernet --watch 120     # move the cable and watch the link live
fastnet diagnose                 # link, router, internet, DNS, verdict
fastnet diagnose --load          # also latency under load (uses 5 MB)
fastnet download https://example.com/file.iso file.iso --sha256 <64 hex digits>
```

## Commands

| Command | Options |
|---|---|
| `ethernet` | `--watch S`, `--days N`, `--json` |
| `diagnose` | `--load`, `--load-url URL`, `--days N`, `--json` |
| `download URL FILE [MODE]` | `--connections N` (1–32), `--sha256 HEX`, `--limit RATE` (`500K`, `2M`, bytes/s), `--interface NAME`, `--header 'N: V'`, `--discard-partial`, `--progress text\|json\|none` |
| `tune` | dry run by default; `--only KEY`, `--apply`, `--yes`, `--json` |
| `restore` | `--yes`, `--json` |
| `monitor` | `--interval S`, `--once` |

General options: `--version`, `--state-dir DIR`, `help`.

`MODE` is `auto` (adaptive, default), `eco` (2 connections), `balanced` (4) or `performance` (8).

| Exit code | Meaning |
|---|---|
| 0 | Success |
| 1 | Failure |
| 2 | Wrong usage |
| 3 | Integrity error |
| 4 | Disk full or not writable |
| 5 | Link problem found (`ethernet`) |
| 130 | Interrupted |

## How it works

```mermaid
flowchart LR
  D[Diagnosis<br/>link, router, internet, DNS] --> V[Verdict]
  U[URL] --> I[Size, Range, ETag]
  I --> P[Planner<br/>missing bytes]
  P --> W[Workers<br/>Range + If-Range]
  W --> F[(File on disk)]
  W --> C[Controller<br/>measured speed]
  C -->|more or fewer connections| W
  F --> S[Size and SHA-256]
  S --> R[Atomic rename]
  F -.->|interruption| P
```

More in [docs/architecture.md](docs/architecture.md).

## Benchmarks

![Speed compared with one connection](docs/assets/benchmarks.svg)

<!-- benchmarks:start -->

| Scenario | 1 connection | `performance` (8) | `auto` | `auto` gain |
|---|---|---|---|---|
| 8 MiB, 2 MiB/s cap per connection | **2.0** (1.9–2.0) | **8.5** (6.8–11.5) | **7.3** (5.3–8.2) | ×3.7 |
| 64 MiB, 4 MiB/s cap per connection | **4.0** (3.8–4.0) | **24.3** (20.4–25.9) | **16.5** (14.1–30.7) | ×4.1 |
| 8 MiB, same cap, 300–400 ms latency | **1.8** (1.8–1.8) | **6.6** (5.0–7.4) | **4.1** (3.7–4.2) | ×2.3 |
| 8 MiB, same cap, 429 above 4 connections | **1.9** (1.8–2.0) | **6.5** (5.8–7.0) | **5.4** (3.9–5.6) | ×2.9 |
| 16 MiB, saturated line (8 MiB/s shared) | **7.7** (7.5–8.1) | **7.2** (7.1–7.5) | **7.0** (6.9–7.2) | ×0.9 |
| 64 MiB, no cap, local loop | **52.1** (45.0–53.7) | **30.6** (26.8–39.1) | **35.5** (29.4–41.3) | ×0.7 |

Median in MiB/s (min–max), 5 runs, Windows 11, Python 3.12.10, local server.

<!-- benchmarks:end -->

These numbers come from a local server with known limits, not from the internet. Method, "before" numbers and raw data: [docs/benchmarks.md](docs/benchmarks.md).

```bash
python scripts/benchmark.py par-connexion-8m
```

## Limits, plainly

- **Full line** (`plafond-global` above): several connections gain nothing and cost a little.
- **Server limiting by address**: same result. Too many connections can even be refused (`429`); FastNet then slows down.
- **`auto` is not always the fastest.** It starts with 4 connections and needs time to measure. On short files behind a per-connection cap, `performance` wins.
- **Wi-Fi, cable and router** matter more than any Windows setting. See [docs/tuning.md](docs/tuning.md).
- HTTP/1.1 only. HTTP/2 and HTTP/3 are [not implemented](docs/roadmap.md).
- Messages are in French.

## Compared with other tools

Checked in the official manuals on 30 December 2026. Details and sources: [docs/comparison.md](docs/comparison.md).

| | FastNet | curl | wget2 | aria2 |
|---|---|---|---|---|
| Splits one file over several connections | yes | no | yes, opt-in | yes |
| Connections adapt to measured speed | yes | – | no | no |
| Checks a hash you give | yes | no | Metalink | yes |
| HTTP/2 | no | yes | yes | no |
| Several mirrors, BitTorrent | no | no | Metalink | yes |
| Explains Ethernet and Wi-Fi faults | yes | no | no | no |

For scripts, FTP, HTTP/2 or torrents, use those tools: they are older and cover more.

## Troubleshooting

| Symptom | Try |
|---|---|
| Link at 100 Mb/s on a gigabit card | Another cable (Cat 5e or better, 8 wires), then another router port |
| Link drops | `fastnet ethernet --watch 120` while moving each end |
| Exit code 5 | A link problem was found: read the advice printed |
| `Reprise impossible` | The remote file changed; the download restarts cleanly |

Full guide: [docs/troubleshooting.md](docs/troubleshooting.md). Questions: [docs/faq.md](docs/faq.md).

## Project

[Roadmap](docs/roadmap.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Support](SUPPORT.md) · [Governance](GOVERNANCE.md) · [Citation](CITATION.cff) · [MIT license](LICENSE)
