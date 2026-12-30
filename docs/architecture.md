# Architecture

```mermaid
flowchart TB
  CLI[cli.py] --> DIAG[diagnostics/]
  CLI --> DL[download/]
  CLI --> SYS[system/tune.py]
  CLI --> DAEMON[daemon.py]
  DIAG --> LINK[link.py: Ethernet and Wi-Fi]
  DIAG --> PROBE[probe.py, icmp.py: latency, DNS, first request]
  DIAG --> CAUSES[diagnose.py: verdict]
  NB[NetBoost.bat, server.ps1, index.html] --> PS1[data/link.ps1]
  LINK --> PS1
```

## Diagnosis

`diagnose` measures, in parallel and within a time limit: the link, the router, two internet targets, DNS servers, and one complete HTTPS request (DNS, TCP, TLS, first byte). Latency uses 20 samples after 2 warm-up samples. ICMP is used first, then TCP if ICMP is blocked.

Causes are listed in the order they should be fixed:

1. the link in use (cable or Wi-Fi);
2. PC to router;
3. router to internet;
4. an Ethernet card that has a fault but is not in use;
5. DNS;
6. latency under load.

A fault in a lower layer distorts everything above it, which is why the order is fixed. An unplugged cable does not hide an internet outage when the router answers over Wi-Fi.

### Ethernet rules

| Code | Condition |
|---|---|
| `disabled` | The card is turned off |
| `no_link` | No signal on the cable |
| `no_dhcp` | Link up, but no address from the router |
| `half_duplex` | Half duplex negotiated |
| `unstable` | 3 or more drops in 24 hours |
| `forced_speed` | Speed set by hand, below what the card can do |
| `below_capability` | Negotiated below what the card can do |
| `errors` | Damaged frames counted |
| `not_used` | Link is fine, traffic goes elsewhere |
| `ok` | Nothing to report |

Drops counted by Windows include sleep and deliberate unplugging. The Python and web versions of these rules are tested against one file, `tests/contracts/ethernet_cases.json`.

## Download engine

```mermaid
sequenceDiagram
  participant M as Manager
  participant S as Server
  participant W as Workers
  participant D as Disk
  M->>S: HEAD (or Range 0-0)
  S-->>M: size, Range, ETag
  M->>D: preallocate, disk space check
  loop until no byte is missing
    W->>S: GET Range + If-Range
    S-->>W: 206
    W->>D: write at the right position
  end
  M->>D: check size and SHA-256, sync, rename
```

- **Planner** (`plan.py`): a list of missing intervals. The first requests share the file equally. Later ones aim for at least 3 seconds each. An idle connection takes half of the largest remaining part.
- **Controller** (`controller.py`, `auto` mode): starts at 4 connections, doubles, then adds a few at a time. No decision is made on less than 512 KiB of data, because noise looks like a gain on a very slow line. An increase is kept only if total speed rises by 30 % of the theoretical gain, and by 10 % at least. On `429`, `503`, a timeout or a cut, the number is halved.
- **Integrity**: with a strong `ETag`, `If-Range` guarantees that all parts belong to one version. Otherwise size and `Last-Modified` are compared. If the file changed, the download restarts, twice at most.
- **Resume**: `<file>.parts/state.json` lists the bytes received. Data is flushed to disk *before* the state is written, so a power cut cannot leave a state that promises missing data. The URL is stored only as a hash.
- **Fallback**: no `Range`, a small file or an unreliable server means one connection.

## Files written

State, logs and backups go to `%LOCALAPPDATA%\FastNet` on Windows, `~/.local/state/fastnet` on Linux and `~/Library/Application Support/FastNet` on macOS. `--state-dir` or `FASTNET_STATE_DIR` changes it. Importing the package writes nothing.

## JSON formats

`fastnet.diagnose/1`, `fastnet.ethernet/1`, `fastnet.tune/1` and `fastnet.benchmark/1`. The number changes if a field is removed or changes meaning. New fields may appear at any time.
