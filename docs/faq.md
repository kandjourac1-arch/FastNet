# FAQ

**Will FastNet make my internet faster?**
Not beyond your plan. It can find a fault that slows you down, and use several connections when a server limits each one.

**Why does the Ethernet part matter so much?**
Because a cable fault slows everything and no software can repair it. It is also cheap to fix.

**My link shows 100 Mb/s. Is that bad?**
Only if both the card and the router port can do 1 Gb/s, and your plan or local copies need more than 100 Mb/s.

**Why does `auto` open fewer connections than `performance`?**
It adds connections only when they bring speed. That spares the server and keeps latency low for others on your line.

**Is it safe to use many connections?**
Some servers refuse or block that. Keep `auto`, and never use FastNet to get around a limit the server sets on purpose.

**Does it send data anywhere?**
No telemetry. `diagnose` contacts public targets (Google, Cloudflare and DNS servers) to measure the connection.

**Can I use it on a phone?**
Yes, in Termux, for downloads. Link details are limited there.

**Are the messages available in English?**
Not yet. See the [roadmap](roadmap.md).
