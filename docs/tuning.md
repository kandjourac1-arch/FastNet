# What helps, what does not

In order of usual effect:

1. **Cable and port.** A damaged or 4-wire cable limits a gigabit link to 100 Mb/s. Half duplex and drops are worse.
2. **Wi-Fi.** Get closer, use 5 or 6 GHz, choose a free channel.
3. **Router.** Restart it, update it, enable SQM/QoS if latency climbs during downloads.
4. **Provider and plan.** Nothing on the computer goes beyond them.
5. **System settings.** Usually nothing to gain: current defaults are good.

## Ethernet, step by step

1. `fastnet ethernet`: read the speed, duplex and drops.
2. Unplug and replug both ends until they click.
3. `fastnet ethernet --watch 120`, then gently move each end. If the link drops, the cable or connector is at fault.
4. Try another cable, Cat 5e or better, then another router port. Change one thing at a time.
5. Check that the router port is gigabit. Many 4G routers only have 100 Mb/s ports: 100 Mb/s is then normal.
6. Only then, for a link that keeps dropping, try turning off Energy Efficient Ethernet.

A 100 Mb/s link does not slow the internet if your plan is slower than that. It does slow copies between your own devices.

## `fastnet tune`

It shows what it would do and changes nothing. With `--apply` it asks for confirmation, saves the old value, applies, then reads the value back. `fastnet restore` puts everything back.

| Key | System | When |
|---|---|---|
| `tcp-autotuning` | Windows | Receive window tuning was turned off, often by an "optimizer" |
| `ethernet-autoneg` | Windows | Speed forced by hand on the card |
| `ethernet-eee` | Windows | Suggested only if the link is unstable |
| `bbr`, `fq` | Linux | Only if you ask for them with `--only`. They affect data you *send*, not downloads |

These settings need administrator rights. NetBoost also offers Wi-Fi power saving and Windows Update peer sharing, with backup and restore.

## What FastNet refuses to do

- `TcpAckFrequency`, `NetworkThrottlingIndex`, "reserved 20 % bandwidth" and similar registry recipes: no measurable benefit established for downloads.
- Turning off the firewall, antivirus, updates or TLS checks.
- Forcing 1 Gb/s on a link that negotiates 100 Mb/s: the cable fault remains, and the link may fail completely.

Sources and details, in French: [RECHERCHE.md](RECHERCHE.md).
