"""Lien physique, sondes et verdict. Aucun accès Internet."""

import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from fastnet.diagnostics import diagnose, icmp, link, probe
from tests.http_server import LocalFileServer

CONTRACT = json.loads(Path(__file__).with_name("contracts").joinpath("ethernet_cases.json").read_text("utf-8"))


class EthernetTests(unittest.TestCase):
    def test_contract_cases(self):
        for case in CONTRACT["cases"]:
            with self.subTest(case["name"]):
                found = link.assess_ethernet({**CONTRACT["base"], **case["set"]})
                self.assertEqual([f["code"] for f in found], case["codes"])
                self.assertTrue(all(f["title"] and f["action"] for f in found))

    def test_linux_sysfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = {
                "proc/net/route": "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
                "wlan0 00000000 FE01A8C0 0003 0 0 600 00000000 0 0 0\n"
                "eth0 00000000 0101A8C0 0003 0 0 100 00000000 0 0 0\n",
                "etc/resolv.conf": "# test\nnameserver 192.168.1.1\nnameserver fe80::1\n",
                "sys/class/net/eth0/carrier": "1",
                "sys/class/net/eth0/speed": "100",
                "sys/class/net/eth0/duplex": "full",
                "sys/class/net/eth0/operstate": "up",
                "sys/class/net/eth0/carrier_down_count": "4",
                "sys/class/net/eth0/statistics/rx_errors": "2",
                "sys/class/net/eth0/statistics/tx_errors": "1",
                "sys/class/net/eth0/device/vendor": "",
                "sys/class/net/lo/carrier": "1",
                "sys/class/net/docker0/carrier": "1",
            }
            for name, text in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            with patch.object(link.shutil, "which", return_value=None):
                facts = link.linux_facts(root)
        self.assertEqual((facts["gateway"], facts["dns"]), ("192.168.1.1", ["192.168.1.1"]))
        (adapter,) = facts["adapters"]
        self.assertEqual((adapter["speed_mbps"], adapter["duplex"], adapter["errors"]), (100, "full", 3))
        self.assertTrue(adapter["default_route"])
        self.assertEqual(adapter["history"]["down"], 4)

    def test_ethtool(self):
        text = (
            "Settings for eth0:\n\tSupported link modes:   10baseT/Half 100baseT/Full\n\t                        "
            "1000baseT/Full\n\tSupported pause frame use: No\n\tAdvertised link modes:  2500baseT/Full\n"
            "\tAuto-negotiation: off\n"
        )
        self.assertEqual(link.parse_ethtool(text), (1000, False))
        self.assertEqual(link.parse_ethtool("rien"), (None, None))

    def test_watch_counts_drops(self):
        states = iter(
            [(True, 100, "full"), (True, 100, "full"), (False, 0, None), (True, 1000, "full"), (False, 0, None)]
        )
        ticks = iter(range(100))
        lines = []
        drops = link.watch(
            "e", 5, lines.append, read=lambda _: next(states), clock=lambda: next(ticks), sleep=lambda _: None
        )
        self.assertEqual(drops, 2)
        self.assertEqual(len(lines), 4)
        self.assertIn("1 Gb/s", lines[2])

    @unittest.skipUnless(sys.platform == "win32", "Windows uniquement")
    def test_windows_script_contract(self):
        facts = link.collect(1)
        self.assertEqual(set(facts), {"adapters", "gateway", "dns"})
        for adapter in facts["adapters"]:
            self.assertEqual(set(adapter), set(link.empty_adapter("x", "ethernet")))
            # Une carte sans lien ne peut pas porter la route par défaut.
            self.assertFalse(adapter["default_route"] and not adapter["up"])

    def test_script_is_ascii(self):
        root = Path(link.__file__).resolve().parents[1]
        (root / "data" / "link.ps1").read_text(encoding="ascii")


class ProbeTests(unittest.TestCase):
    def test_statistics(self):
        result = probe.summarize([10, 20, 10, 40], 5)
        self.assertEqual((result["p50_ms"], result["p95_ms"], result["loss_pct"]), (15, 40, 20.0))
        self.assertAlmostEqual(result["jitter_ms"], 16.67)
        self.assertIsNone(probe.summarize([], 4)["p50_ms"])
        self.assertIsNone(probe.summarize([5], 1)["jitter_ms"])

    def test_sample_stops_on_silence(self):
        result = probe.sample(lambda: None, interval=0)
        self.assertEqual((result["sent"], result["loss_pct"], result["complete"]), (4, 100.0, False))

    def test_icmp_blocked_falls_back_to_tcp(self):
        with socket.create_server(("127.0.0.1", 0)) as server, patch.object(icmp, "echo", return_value=None):
            result = probe.latency("127.0.0.1", server.getsockname()[1], samples=5)
        self.assertEqual((result["method"], result["received"]), ("tcp", 5))

    def test_icmp_forbidden_and_no_tcp(self):
        with patch.object(icmp, "echo", side_effect=icmp.IcmpUnavailable("non")):
            self.assertEqual(probe.latency("127.0.0.1", None)["method"], "none")

    def test_loopback_icmp(self):
        try:
            value = icmp.echo("127.0.0.1", 1.0, 3)
        except icmp.IcmpUnavailable:
            self.skipTest("ICMP non privilégié interdit ici")
        self.assertIsNotNone(value)

    def test_dns_query(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server:
            server.bind(("127.0.0.1", 0))
            server.settimeout(5)

            def answer():
                for flags in (0x8180, 0x8183):
                    data, client = server.recvfrom(512)
                    server.sendto(data[:2] + struct.pack("!H", flags) + data[4:], client)

            thread = threading.Thread(target=answer, daemon=True)
            thread.start()
            port = server.getsockname()[1]
            self.assertIsNotNone(probe.dns_query("127.0.0.1", "example.com", port=port))
            # NXDOMAIN : le serveur répond, mais la résolution échoue.
            self.assertIsNone(probe.dns_query("127.0.0.1", "example.com", port=port))
            thread.join(5)

    def test_first_request_and_bufferbloat(self):
        with LocalFileServer(data=b"x" * 600_000, rate=300_000) as server:
            first = probe.first_request(server.url())
            self.assertIsNone(first["failed_at"])
            self.assertIsNone(first["tls_ms"])
            self.assertGreater(first["ttfb_ms"], 0)
            with patch.object(icmp, "echo", return_value=80.0):
                loaded = probe.bufferbloat("127.0.0.1", server.url(), 10.0, 600_000, seconds=3)
        self.assertEqual((loaded["increase_ms"], loaded["grade"]), (70.0, "moderate"))
        self.assertGreater(loaded["download_mbps"], 0)

    def test_first_request_reports_failing_step(self):
        with socket.create_server(("127.0.0.1", 0)) as server:
            port = server.getsockname()[1]
        self.assertEqual(probe.first_request(f"http://127.0.0.1:{port}/")["failed_at"], "tcp")


def series(p50=20.0, loss=0.0, received=20):
    return {"sent": 20, "received": received, "loss_pct": loss, "p50_ms": p50, "jitter_ms": 1.0, "method": "icmp"}


class VerdictTests(unittest.TestCase):
    def report(self, **values):
        adapter = {**CONTRACT["base"], **values.pop("ethernet", {})}
        adapter["findings"] = link.assess_ethernet(adapter)
        adapters = [adapter, *values.pop("others", [])]
        return {
            "link": {"adapters": adapters},
            "gateway": series(1.0),
            "internet": [{"target": "a", **series()}],
            "dns": {"system": {"median_ms": 20.0}, "google": {"median_ms": 15.0}},
            "bufferbloat": None,
            **values,
        }

    def codes(self, **values):
        return [c["code"] for c in diagnose.causes(self.report(**values))]

    def test_healthy(self):
        self.assertEqual(self.codes(), [])

    def test_physical_link_comes_first(self):
        bad = {"target": "a", **series(400.0, 10.0)}
        self.assertEqual(
            self.codes(ethernet={"duplex": "half"}, gateway=series(40.0), internet=[bad]),
            ["half_duplex", "lan", "internet"],
        )

    def test_unplugged_cable_does_not_hide_an_internet_outage(self):
        wifi = {
            **CONTRACT["base"],
            "name": "Wi-Fi",
            "kind": "wifi",
            "wifi": {"signal_pct": 40, "band_ghz": 2, "channel": 1},
        }
        unplugged = {"up": False, "default_route": False, "history": {"down_24h": 17, "best_mbps": 100}}
        dead = {"target": "a", **series(None, 100.0, 0)}
        self.assertEqual(
            self.codes(ethernet=unplugged, others=[wifi], internet=[dead]),
            ["wifi_weak", "wifi_24ghz", "offline", "no_link", "unstable", "below_capability"],
        )

    def test_empty_port_is_not_a_fault_on_wifi(self):
        wifi = {**CONTRACT["base"], "kind": "wifi", "wifi": {"signal_pct": 90, "band_ghz": 5}}
        self.assertEqual(self.codes(ethernet={"up": False, "default_route": False}, others=[wifi]), [])

    def test_dns_and_bufferbloat(self):
        self.assertEqual(self.codes(dns={"system": {"median_ms": None}, "google": {"median_ms": 9.0}}), ["dns_down"])
        self.assertEqual(self.codes(dns={"system": {"median_ms": 50.0}, "google": {"median_ms": 9.0}}), ["dns_slow"])
        self.assertEqual(self.codes(bufferbloat={"grade": "severe", "increase_ms": 300}), ["bufferbloat"])

    def test_run_survives_failing_steps_and_hides_addresses(self):
        facts = {"adapters": [dict(CONTRACT["base"])], "gateway": "192.168.1.1", "dns": ["192.168.1.1"]}
        with (
            patch.object(probe, "latency", return_value=series()),
            patch.object(probe, "first_request", side_effect=RuntimeError("x")),
            patch.object(probe, "dns_server", return_value={"median_ms": 1.0, "failures": 0, "queries": 5}),
        ):
            report = diagnose.run(collect=lambda _: facts)
        self.assertEqual((report["schema"], report["verdict"], report["mode"]), (diagnose.SCHEMA, "ok", "performance"))
        self.assertTrue(report["partial"])
        self.assertEqual(report["errors"], ["première requête : RuntimeError"])
        self.assertNotIn("192.168", json.dumps(report))


class NetBoostScriptTests(unittest.TestCase):
    """Même contrat Ethernet dans l'interface web (nécessite Node)."""

    def test_javascript_matches_contract(self):
        from shutil import which

        if not which("node"):
            self.skipTest("Node absent")
        root = Path(__file__).resolve().parents[1]
        html = (root / "index.html").read_text(encoding="utf-8")
        code = html.split("// <contrat-ethernet>")[1].split("// </contrat-ethernet>")[0]
        script = (
            code
            + "\nconst c=JSON.parse(require('fs').readFileSync(process.argv[1],'utf8'));"
            + "console.log(JSON.stringify(c.cases.map(x=>assessEthernet({...c.base,...x.set}).map(f=>f.code))))"
        )
        contract = str(root / "tests" / "contracts" / "ethernet_cases.json")
        result = subprocess.run(
            ["node", "-e", script, contract], capture_output=True, encoding="utf-8", timeout=30, env=os.environ
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [c["codes"] for c in CONTRACT["cases"]])


if __name__ == "__main__":
    unittest.main()
