"""Chemins propres à chaque système, simulés, et rendu du diagnostic complet."""

import contextlib
import io
import os
import socket
import struct
import subprocess
import sys
import tempfile
import unittest
from collections import namedtuple
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import psutil  # noqa: F401 (chargé avant de simuler un autre système)

from fastnet import cli, paths
from fastnet.diagnostics import icmp, link
from fastnet.system import tune

Stat = namedtuple("Stat", "isup duplex speed")


class FakeIcmpSocket:
    """Répond comme le noyau : d'abord un paquet étranger, puis le nôtre."""

    def __init__(self, ip_header=False, silent=False):
        self.ip_header, self.silent = ip_header, silent
        self.replies = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def settimeout(self, _):
        pass

    def sendto(self, packet, address):
        # Somme de contrôle juste : la somme de tout le paquet vaut zéro.
        assert icmp._checksum(packet) == 0
        sequence = struct.unpack("!H", packet[6:8])[0]
        header = b"\x45" + bytes(19) if self.ip_header else b""
        self.replies = [header + struct.pack("!BBHHH", 0, 0, 0, 0, n) for n in (sequence + 1, sequence)]

    def recv(self, _):
        if self.silent:
            raise TimeoutError
        return self.replies.pop(0)


class IcmpPosixTests(unittest.TestCase):
    def test_reply_with_and_without_ip_header(self):
        for ip_header in (False, True):
            fake = FakeIcmpSocket(ip_header)
            with patch.object(icmp.socket, "socket", return_value=fake):
                self.assertGreaterEqual(icmp._echo_posix("192.0.2.1", 1, 7), 0)
            self.assertEqual(fake.replies, [])

    def test_silence_and_refusal(self):
        with patch.object(icmp.socket, "socket", return_value=FakeIcmpSocket(silent=True)):
            self.assertIsNone(icmp._echo_posix("192.0.2.1", 1, 7))
        with patch.object(icmp.socket, "socket", side_effect=PermissionError("interdit")):
            with self.assertRaises(icmp.IcmpUnavailable):
                icmp._echo_posix("192.0.2.1", 1, 7)


class LinkTests(unittest.TestCase):
    STATS = {"en0": Stat(True, 2, 0), "en5": Stat(True, 1, 100), "lo0": Stat(True, 0, 0)}
    COMMANDS = {
        "networksetup": "Hardware Port: Wi-Fi\nDevice: en0\nHardware Port: LAN\nDevice: en5\n",
        "route": "   gateway: 192.0.2.1\n  interface: en5\n",
    }

    def test_macos(self):
        addresses = {
            "en0": [SimpleNamespace(family=socket.AF_INET, address="169.254.1.2")],
            "en5": [SimpleNamespace(family=socket.AF_INET, address="192.0.2.9")],
        }
        with (
            patch.object(link.sys, "platform", "darwin"),
            patch.object(link, "_windows_facts", return_value=None),
            patch.object(link, "run_text", side_effect=lambda args, **_: self.COMMANDS[args[0]]),
            patch("psutil.net_if_stats", return_value=self.STATS),
            patch("psutil.net_if_addrs", return_value=addresses),
        ):
            facts = link.collect(1)
        found = {a["name"]: (a["kind"], a["duplex"], a["ip"], a["default_route"]) for a in facts["adapters"]}
        self.assertEqual(found["en0"], ("wifi", "full", "apipa", False))
        self.assertEqual(found["en5"], ("ethernet", "half", "ok", True))
        self.assertNotIn("lo0", found)
        self.assertEqual(facts["gateway"], "192.0.2.1")

    def test_linux_falls_back_without_sysfs(self):
        with (
            patch.object(link.sys, "platform", "linux"),
            patch.object(link, "_windows_facts", return_value=None),
            patch.object(link, "linux_facts", return_value={"adapters": [], "gateway": None, "dns": []}),
            patch("psutil.net_if_stats", return_value={"eth0": Stat(False, 0, 0)}),
        ):
            facts = link.collect(1)
        self.assertEqual([(a["name"], a["up"], a["speed_mbps"]) for a in facts["adapters"]], [("eth0", False, None)])

    def test_unreadable_windows_answers(self):
        for answer in (None, "", "pas du JSON", "[]", '{"adapters": null}'):
            with patch.object(link, "run_text", return_value=answer):
                self.assertIsNone(link._windows_facts(1), answer)

    def test_commands_never_raise(self):
        self.assertIsNone(link.run_text(["commande-absente-fastnet"]))
        self.assertIsNone(link.run_text([sys.executable, "-c", "raise SystemExit(3)"]))
        self.assertEqual(link.run_text([sys.executable, "-c", "print(42)"], timeout=30).strip(), "42")

    def test_snapshot(self):
        with patch("psutil.net_if_stats", return_value=self.STATS):
            self.assertEqual(link.snapshot("en5"), (True, 100, "half"))
            self.assertEqual(link.snapshot("absente"), (False, 0, None))


class SettingsTests(unittest.TestCase):
    FACTS = {"adapters": [{"name": "L'Ethernet $(x)", "kind": "ethernet", "enabled": True, "up": True}]}

    def test_windows_values_never_enter_the_script(self):
        calls = []

        def run(args, env, **_):
            calls.append((args[-1], {k: v for k, v in env.items() if k.startswith("FASTNET_")}))
            return subprocess.CompletedProcess(args, 0, stdout="*EEE\n" if "Where-Object" in args[-1] else "1\n")

        with patch("subprocess.run", run):
            settings = {s.key: s for s in tune.windows_settings(self.FACTS)}
            self.assertEqual(set(settings), {"tcp-autotuning", "ethernet-autoneg", "ethernet-eee"})
            for setting in settings.values():
                self.assertEqual(setting.read(), "1")
                setting.write("0")
        self.assertTrue(all("L'Ethernet" not in script for script, _ in calls))
        self.assertEqual(calls[-1][1]["FASTNET_NAME"], "L'Ethernet $(x)")
        self.assertEqual(calls[-1][1]["FASTNET_VALUE"], "0")
        self.assertIn("Vitesse forcée", settings["ethernet-autoneg"].reason({}, "4"))
        self.assertIn("bride", settings["tcp-autotuning"].reason({}, "Disabled"))

    def test_windows_failure_is_an_error(self):
        failed = subprocess.CompletedProcess([], 1, stdout="")
        with patch("subprocess.run", return_value=failed):
            (setting,) = tune.windows_settings({"adapters": []})
            self.assertIsNone(setting.read())
            with self.assertRaises(tune.TuneError):
                setting.write("Normal")
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("powershell", 60)):
            self.assertIsNone(tune._powershell("x"))

    def test_linux(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "net"
            for name, value in (
                ("ipv4/tcp_available_congestion_control", "reno cubic bbr\n"),
                ("ipv4/tcp_congestion_control", "cubic\n"),
            ):
                (base / name).parent.mkdir(parents=True, exist_ok=True)
                (base / name).write_text(value, encoding="ascii")
            written = []
            with (
                patch.object(tune, "Path", lambda text: Path(tmp) if text == "/proc/sys" else Path(text)),
                patch.object(tune, "run_text", side_effect=lambda args: written.append(args) or ""),
            ):
                bbr, fq = tune.linux_settings()
                self.assertEqual((bbr.read(), fq.read()), ("cubic", None))
                self.assertTrue(bbr.explicit and fq.explicit)
                bbr.write("bbr")
                self.assertEqual(written, [["sysctl", "-w", "net.ipv4.tcp_congestion_control=bbr"]])
                (base / "ipv4/tcp_available_congestion_control").write_text("cubic", encoding="ascii")
                self.assertEqual(tune.linux_settings(), [])


class PathTests(unittest.TestCase):
    def test_state_directory(self):
        self.addCleanup(paths.set_state_dir, None)
        home = Path.home()
        clean = {k: v for k, v in os.environ.items() if k not in ("FASTNET_STATE_DIR", "XDG_STATE_HOME")}
        with patch.dict(os.environ, clean, clear=True):
            self.assertEqual(paths.state_dir().name.lower(), "fastnet")
            fake = SimpleNamespace(name="posix", environ=os.environ)
            for platform, expected in (
                ("darwin", home / "Library" / "Application Support" / "FastNet"),
                ("linux", home / ".local" / "state" / "fastnet"),
            ):
                with patch.object(paths, "os", fake), patch.object(paths.sys, "platform", platform):
                    self.assertEqual(paths.state_dir(), expected)
            os.environ["FASTNET_STATE_DIR"] = "ailleurs"
            self.assertEqual(paths.state_dir(), Path("ailleurs"))
        paths.set_state_dir("choisi")
        self.assertEqual(paths.log_file().parts[0], "choisi")


class DiagnoseCommandTests(unittest.TestCase):
    SERIES = {
        "method": "icmp", "sent": 20, "received": 20, "loss_pct": 0.0, "p50_ms": 3.0, "p95_ms": 9.0, "jitter_ms": None,
    }  # fmt: skip

    def report(self):
        return {
            "link": {"adapters": [{**link.empty_adapter("Wi-Fi", "wifi"), "up": True, "default_route": True}]},
            "gateway": self.SERIES,
            "internet": [{"target": "a", **self.SERIES}, {"target": "b", **self.SERIES, "received": 0}],
            "dns": {"system": {"median_ms": 12.5, "failures": 0}, "google": {"median_ms": None, "failures": 5}},
            "first_request": {"dns_ms": 1.0, "tcp_ms": 2.0, "tls_ms": None, "ttfb_ms": None},
            "bufferbloat": {
                "idle_p50_ms": 20.0, "loaded": {"p50_ms": 300.0}, "grade": "severe", "download_mbps": 4.5,
            },
            "health": {"status": "poor", "score": 10},
            "causes": [link.finding("bufferbloat", "warn", "Latence sous charge.", "Activez la QoS.")],
            "errors": ["DNS quad9"],
        }  # fmt: skip

    def run_cli(self, report, *argv):
        out = io.StringIO()
        with (
            patch("fastnet.diagnostics.diagnose.run", return_value=report) as run,
            contextlib.redirect_stdout(out),
        ):
            code = cli.main(["diagnose", *argv])
        return code, out.getvalue(), run

    def test_text(self):
        code, out, run = self.run_cli(self.report(), "--load-url", "https://h.example/f", "--days", "7")
        self.assertEqual(code, 0)
        self.assertEqual(run.call_args.kwargs, {"load": True, "load_url": "https://h.example/f", "days": 7})
        for expected in (
            "gigue non mesuré", "Internet (b)          : pas de réponse", "DNS google            : non mesuré",
            "TLS non mesuré", "20 ms -> 300 ms (severe)", "Activez la QoS.", "Mesure incomplète : DNS quad9",
            "Un logiciel ne peut pas dépasser le débit vendu",
        ):  # fmt: skip
            self.assertIn(expected, out)

    def test_healthy(self):
        report = {**self.report(), "causes": [], "errors": [], "bufferbloat": None, "first_request": None}
        self.assertIn("Aucun problème mesuré", self.run_cli(report)[1])

    def test_unsafe_load_url(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.run_cli(self.report(), "--load-url", "file:///etc/passwd")[0], cli.EXIT_USAGE)

    def test_ethernet_without_card_and_watch(self):
        out = io.StringIO()
        with (
            patch.object(link, "collect", return_value={"adapters": [], "gateway": None, "dns": []}),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(cli.main(["ethernet"]), 0)
        self.assertIn("Aucune carte Ethernet", out.getvalue())
        facts = {"adapters": [link.empty_adapter("eth0", "ethernet")], "gateway": None, "dns": []}

        def watch(name, seconds, report):
            report("lien perdu")
            return 1

        with (
            patch.object(link, "collect", return_value=facts),
            patch.object(link, "watch", watch),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(cli.main(["ethernet", "--watch", "3"]), cli.EXIT_PROBLEM)
        self.assertIn("lien perdu", out.getvalue())
        self.assertIn("Coupures pendant le suivi : 1", out.getvalue())


if __name__ == "__main__":
    unittest.main()
