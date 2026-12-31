# Benchmarks

![Speed compared with one connection](assets/benchmarks.svg)

## What is measured

`scripts/benchmark.py` starts a local HTTP server in a separate process. The server applies known limits, so the possible gain is known in advance. Each result is checked: a run counts only if the file is complete.

- 5 runs per mode, after one warm-up download that is thrown away.
- The order of the modes is random in each round, so a machine that slows down does not favour one of them.
- Time covers everything the user waits for: discovery, transfer, disk sync, final rename.
- "Before" is the engine as it was before 1.0.0, run on the same machine and the same day, but not at the same hour. Do not read anything into small differences.

## What it does not show

- **Your own gain.** It depends on the server and the line. On a full line it is zero or slightly negative: see *saturated line*.
- **Internet speed.** No request leaves the machine.
- **Packet loss and TCP behaviour.** The local loop has neither. Latency is simulated as a delay before the first byte.

## Reproduce

```bash
python scripts/benchmark.py --list
python scripts/benchmark.py par-connexion-8m --json result.json
python scripts/benchmark.py plafond-global
```

Leave the computer idle meanwhile: background work changes the results.

## Results

<!-- tables:start -->

### 8 MiB, 2 MiB/s cap per connection

| Mode | Before | 1.0.0 | Gain over 1 connection | Requests | Most connections |
|---|---|---|---|---|---|
| 1 connection | **2.0** (2.0–2.0) | **2.0** (2.0–2.0) | ×1.0 | 1 | 2 |
| `eco` | **3.7** (3.6–3.8) | **3.8** (3.8–3.9) | ×1.9 | 2 | 2 |
| `balanced` | **7.0** (6.8–7.4) | **7.3** (7.2–7.5) | ×3.7 | 4 | 4 |
| `performance` | **12.0** (11.1–13.0) | **8.9** (6.3–13.0) | ×4.5 | 8 | 8 |
| `auto` | – | **9.2** (8.9–9.4) | ×4.7 | 12 | 8 |

Median MiB/s (min–max). Data: [par-connexion-8m.json](benchmarks/v1/par-connexion-8m.json), [before](benchmarks/v1/par-connexion-8m.avant.json).

### 64 MiB, 4 MiB/s cap per connection

| Mode | Before | 1.0.0 | Gain over 1 connection | Requests | Most connections |
|---|---|---|---|---|---|
| 1 connection | **4.0** (4.0–4.0) | **4.0** (4.0–4.0) | ×1.0 | 1 | 1 |
| `performance` | **23.6** (21.2–26.8) | **22.4** (20.0–25.3) | ×5.6 | 10 | 8 |
| `auto` | – | **23.5** (19.5–34.6) | ×5.9 | 24 | 18 |

Median MiB/s (min–max). Data: [par-connexion-64m.json](benchmarks/v1/par-connexion-64m.json), [before](benchmarks/v1/par-connexion-64m.avant.json).

### 8 MiB, same cap, 300–400 ms latency

| Mode | Before | 1.0.0 | Gain over 1 connection | Requests | Most connections |
|---|---|---|---|---|---|
| 1 connection | **1.8** (1.8–1.8) | **1.8** (1.8–1.8) | ×1.0 | 1 | 1 |
| `performance` | **3.8** (3.5–3.9) | **7.6** (5.2–8.0) | ×4.2 | 8 | 8 |
| `auto` | – | **4.4** (4.3–4.4) | ×2.4 | 8 | 4 |

Median MiB/s (min–max). Data: [latence-300ms.json](benchmarks/v1/latence-300ms.json), [before](benchmarks/v1/latence-300ms.avant.json).

### 8 MiB, same cap, 429 above 4 connections

| Mode | Before | 1.0.0 | Gain over 1 connection | Requests | Most connections |
|---|---|---|---|---|---|
| 1 connection | **2.0** (2.0–2.0) | **2.0** (2.0–2.0) | ×1.0 | 1 | 3 |
| `performance` | **3.7** (3.6–4.0) | **7.1** (7.1–7.3) | ×3.6 | 8 | 4 |
| `auto` | – | **4.9** (4.7–5.5) | ×2.5 | 12 | 4 |

Median MiB/s (min–max). Data: [limite-429.json](benchmarks/v1/limite-429.json), [before](benchmarks/v1/limite-429.avant.json).

### 16 MiB, saturated line (8 MiB/s shared)

| Mode | Before | 1.0.0 | Gain over 1 connection | Requests | Most connections |
|---|---|---|---|---|---|
| 1 connection | **8.0** (8.0–8.1) | **7.9** (7.6–8.0) | ×1.0 | 1 | 1 |
| `performance` | **7.6** (7.6–7.8) | **7.7** (7.5–7.8) | ×1.0 | 8 | 8 |
| `auto` | – | **7.4** (7.3–7.6) | ×0.9 | 16 | 8 |

Median MiB/s (min–max). Data: [plafond-global.json](benchmarks/v1/plafond-global.json), [before](benchmarks/v1/plafond-global.avant.json).

### 1.5 MiB, poor mobile line (0.16 MB/s)

| Mode | Before | 1.0.0 | Gain over 1 connection | Requests | Most connections |
|---|---|---|---|---|---|
| 1 connection | **0.14** (0.13–0.14) | **0.13** (0.13–0.14) | ×1.0 | 1 | 1 |
| `performance` | **0.14** (0.14–0.14) | **0.14** (0.14–0.14) | ×1.1 | 6 | 6 |
| `auto` | – | **0.14** (0.14–0.14) | ×1.1 | 5 | 4 |

Median MiB/s (min–max). Data: [ligne-lente.json](benchmarks/v1/ligne-lente.json), [before](benchmarks/v1/ligne-lente.avant.json).

### 64 MiB, no cap, local loop

| Mode | Before | 1.0.0 | Gain over 1 connection | Requests | Most connections |
|---|---|---|---|---|---|
| 1 connection | **164.7** (86.0–246.0) | **96.5** (95.0–99.2) | ×1.0 | 1 | 1 |
| `performance` | **75.6** (57.4–182.3) | **51.9** (49.5–66.7) | ×0.5 | 15 | 8 |
| `auto` | – | **70.2** (57.7–74.2) | ×0.7 | 9 | 4 |

Median MiB/s (min–max). Data: [sans-plafond.json](benchmarks/v1/sans-plafond.json), [before](benchmarks/v1/sans-plafond.avant.json).

<!-- tables:end -->

## How to read them

- **A cap per connection is where several connections help**, up to the number of connections the server accepts.
- **On a saturated line there is no gain.** FastNet loses 3 to 7 % compared with one connection: discovery, disk sync and the end of the transfer have a cost.
- **On a poor mobile line all modes are equal.** The small difference is within the random latency.
- **`auto` is slower than `performance` on short transfers with high latency or refusals.** It starts with 4 connections and must measure before adding more.
- **Compared with the previous engine**, 1.0.0 is much faster with high latency (fewer requests) and when the server refuses connections. It is about the same on 64 MiB. It is *slower* on short downloads over a fast link: it now makes sure the data is really on the disk before announcing success, which took 0.15 to 0.3 seconds per file on this machine.
- **The "no cap" scenario measures the disk more than FastNet.** On this laptop the same run varies from 11 to 347 MiB/s. Treat it as an indication only.
- The computer was in normal use, not isolated. The ranges show it.

## Older files

`avant.json`, `apres*.json` in [benchmarks/](https://github.com/kandjourac1-arch/fastnet/tree/main/docs/benchmarks) come from the first audit (29 December 2026). They used one run per mode and an older server, so they should not be compared with the tables above. They are kept as evidence for [the audit](AUDIT.md).
