# Troubleshooting

Start with `fastnet diagnose`. It lists the causes in the order to fix them.

## Ethernet

| Message | Meaning | What to do |
|---|---|---|
| *Aucun lien physique* | Nothing detected on the cable | Replug both ends, other port, other cable |
| *Lien instable* | 3 or more drops in 24 h | Watch the link while moving the cable, then replace it |
| *n'a jamais dépassé 100 Mb/s* | 4 wires out of 8, or a 100 Mb/s port | Check the router port, then use a Cat 5e cable or better |
| *Half duplex* | Negotiation failed | Set the card back to automatic, change the cable |
| *Aucune adresse* | The router does not answer DHCP | Restart the router, try another port |

If all cables and ports fail, test the card on another router, or a USB 3 Ethernet adapter. That separates the card from the rest.

**Drops while the computer sleeps** are counted too. Look at the time of the last drop before replacing anything.

## Router answers, internet does not

The fault is behind the router: 4G signal, fibre or provider. Restart the router, wait two minutes, run `fastnet diagnose` again. If nothing changes, call the provider with the output.

If a large download was running at the same time, stop it and measure again: a full line can look like an outage.

## Downloads

| Symptom | Explanation |
|---|---|
| No faster with more connections | The line or the server is the limit. This is normal |
| `429` | The server refuses so many connections. FastNet reduces them; or use `eco` |
| Restarts from zero | The remote file changed, or the server gives no way to check it |
| Exit code 3 | The hash does not match. The file is deleted. Check the hash, then the source |
| Exit code 4 | Free some space and run the same command: it resumes |

## NetBoost

| Symptom | What to do |
|---|---|
| Nothing opens | Read the message in the window. Ports 8765 to 8770 may all be in use |
| "Access denied" on a setting | Accept the administrator request at launch |
| Windows warns about the file | It is a script downloaded from the internet. Read it before running it |

## First `fastnet ethernet` is slow

The first run after starting Windows can take up to 20 seconds, while Windows loads its network modules. Later runs take one or two seconds.
