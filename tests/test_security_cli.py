"""Sécurité, réglages système simulés et ligne de commande."""

import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from fastnet import cli, daemon, paths, security
from fastnet.download import http
from fastnet.system import tune
from tests.helpers import MIB, TempDirCase, make_payload, manager
from tests.http_server import LocalFileServer


class SecurityTests(TempDirCase):
    def test_redaction(self):
        cases = {
            "GET https://bob:secret@h.io/a?sig=abc&x=1 ko": "GET https://h.io/a?[masqué] ko",
            "exceeded with url: /f.iso?token=abc (Caused": "exceeded with url: /f.iso?[masqué] (Caused",
            "https://h.io/a": "https://h.io/a",
            "Que faire ? Rien.": "Que faire ? Rien.",
        }
        for text, expected in cases.items():
            self.assertEqual(security.redact(text), expected)

    def test_url_validation(self):
        self.assertEqual(security.validate_url(" https://h.io/a "), "https://h.io/a")
        for bad in ("ftp://h/a", "file:///etc/passwd", "h.io/a", "http:///a", "http://h:99999/", "http://h/\r\nX: 1"):
            with self.assertRaises(security.UnsafeInput, msg=bad):
                security.validate_url(bad)

    def test_file_names(self):
        cases = {
            "http://h/a/b.iso": "b.iso",
            "http://h/..%2f..%2fetc%2fpasswd": "passwd",
            "http://h/..%5c..%5cboot.ini": "boot.ini",
            "http://h/": "telechargement.bin",
            "http://h/..": "telechargement.bin",
            "http://h/NUL.txt": "telechargement.bin",
            "http://h/a%3Ab": "a_b",
        }
        for url, expected in cases.items():
            self.assertEqual(security.filename_from_url(url), expected)
        for bad in ("", "a\0b"):
            with self.assertRaises(security.UnsafeInput):
                security.resolve_output(bad, "http://h/a")
        if os.name == "nt":
            for bad in ("CON", "nul.txt", "a.txt:flux"):
                with self.assertRaises(security.UnsafeInput):
                    security.resolve_output(bad, "http://h/a")

    def test_private_headers_do_not_cross_origins(self):
        secret = {"X-Api-Key": "s3cret", "Authorization": "Bearer t"}
        with LocalFileServer(data=make_payload(2 * MIB)) as other:
            with LocalFileServer(redirect_to=other.url()) as first, manager(headers=secret) as m:
                m.download(first.url("/away"), self.output)
                sent = [h for _, path, h in first.state.seen_headers if path == "/away"]
                leaked = [h for _, _, h in other.state.seen_headers]
        self.assertTrue(all(h["X-Api-Key"] == "s3cret" for h in sent))
        self.assertTrue(leaked)
        self.assertFalse([h for h in leaked if "X-Api-Key" in h or "Authorization" in h])

    def test_redirect_limits(self):
        with LocalFileServer(data=b"x", redirect_to="file:///etc/passwd") as server, manager() as m:
            with self.assertRaises(requests.TooManyRedirects):
                m.download(server.url("/loop"), self.output)
            with self.assertRaises(security.UnsafeInput):
                m.download(server.url("/away"), self.output)
        self.assertFalse(self.output.exists())

    def test_no_downgrade_to_http(self):
        response = requests.Response()
        response.status_code, response.url = 302, "https://h.io/a"
        response.headers["Location"] = "http://h.io/a"
        with self.assertRaises(requests.exceptions.InvalidURL):
            http.SafeSession().get_redirect_target(response)

    def test_signed_url_is_not_written_to_disk(self):
        with LocalFileServer(data=make_payload(3 * MIB), cut_after=100_000, cuts=999) as server, manager() as m:
            m.retries = 0
            with contextlib.suppress(Exception):
                m.download(server.url("/file?sig=SECRET123"), self.output)
        texts = [p.read_text("utf-8") for p in Path(f"{self.output}.parts").glob("*.json")]
        self.assertEqual(len(texts), 2)
        self.assertNotIn("SECRET123", "".join(texts))

    def test_interface_selection(self):
        with self.assertRaisesRegex(ValueError, "Carte inconnue"):
            http.interface_address("carte-absente")

    def test_import_creates_nothing(self):
        code = "import fastnet.cli, fastnet.daemon, fastnet.download.manager"
        env = {**os.environ, "FASTNET_STATE_DIR": str(self.tmp / "etat"), "PYTHONPATH": os.pathsep.join(sys.path)}
        subprocess.run([sys.executable, "-c", code], cwd=self.tmp, env=env, check=True, timeout=60)
        self.assertEqual(list(self.tmp.iterdir()), [])


class FakeSystem:
    def __init__(self, **values):
        self.values = values
        self.writes = []
        self.stuck = set()

    def setting(self, key, wanted, reason="utile", explicit=False):
        def write(value):
            self.writes.append((key, value))
            if key not in self.stuck:
                self.values[key] = value

        return tune.Setting(key, key, "effet", wanted, lambda: self.values.get(key), write, lambda *_: reason, explicit)


class TuneTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.backup = self.tmp / "etat" / "sauvegarde.json"
        self.system = FakeSystem(tcp="Disabled", eee="1", bon="0", bbr="cubic")
        self.settings = [
            self.system.setting("tcp", "Normal"),
            self.system.setting("eee", "0", reason=None),
            self.system.setting("bon", "0"),
            self.system.setting("bbr", "bbr", explicit=True),
            self.system.setting("absent", "0"),
        ]

    def rows(self, only=None):
        return tune.plan(self.settings, {"adapters": []}, only)

    def test_plan_changes_nothing(self):
        self.assertEqual(
            [r["status"] for r in self.rows()],
            ["à modifier", "non utile ici", "déjà bon", "non utile ici", "illisible"],
        )
        self.assertEqual([r["status"] for r in self.rows(["eee"])], ["à modifier"])
        self.assertEqual(self.system.writes, [])
        self.assertFalse(self.backup.exists())
        with self.assertRaises(tune.TuneError):
            self.rows(["inconnu"])

    def test_apply_is_idempotent_and_restore_is_complete(self):
        results = tune.apply(self.settings, self.rows(), self.backup)
        self.assertEqual([(r["key"], r["ok"]) for r in results], [("tcp", True)])
        self.assertEqual(tune.apply(self.settings, self.rows(), self.backup), [])
        # Une dérive ultérieure ne remplace pas la valeur d'origine.
        self.system.values["tcp"] = "Restricted"
        tune.apply(self.settings, self.rows(), self.backup)
        self.assertEqual(tune.load_backup(self.backup)["values"], {"tcp": "Disabled"})
        self.assertTrue(all(r["ok"] for r in tune.restore(self.settings, self.backup)))
        self.assertEqual(self.system.values["tcp"], "Disabled")
        self.assertFalse(self.backup.exists())

    def test_unverified_write_is_reported_and_backup_kept(self):
        self.system.stuck.add("tcp")
        self.assertFalse(tune.apply(self.settings, self.rows(), self.backup)[0]["ok"])
        self.system.values["tcp"] = "Normal"
        self.assertFalse(tune.restore(self.settings, self.backup)[0]["ok"])
        self.assertEqual(tune.load_backup(self.backup)["values"], {"tcp": "Disabled"})

    def test_corrupt_backup_blocks_writes(self):
        self.backup.parent.mkdir()
        self.backup.write_text("{", encoding="utf-8")
        with self.assertRaises(tune.TuneError):
            tune.apply(self.settings, self.rows(), self.backup)
        self.assertEqual(self.system.writes, [])

    def test_eee_only_suggested_for_unstable_links(self):
        adapter = {"kind": "ethernet", "enabled": True, "up": False, "history": {"down_24h": 17}}
        self.assertIn("17", tune._eee_reason({"adapters": [adapter]}, "1"))
        adapter["history"] = None
        self.assertIsNone(tune._eee_reason({"adapters": [adapter]}, "1"))


class CliTests(TempDirCase):
    FACTS = {
        "adapters": [
            {
                "name": "Ethernet", "description": "Carte", "kind": "ethernet", "enabled": True, "up": True,
                "speed_mbps": 100, "max_mbps": 1000, "duplex": "full", "autoneg": True, "eee": True, "ip": "ok",
                "default_route": True, "errors": 0, "wifi": None,
                "history": {
                    "days": 30, "down": 9, "down_24h": 5, "up": 9, "half_duplex": 1, "best_mbps": 100,
                    "last_down": "2026-12-29T23:41:01", "resets": 0,
                },
            }
        ],
        "gateway": None,
        "dns": [],
    }  # fmt: skip

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--state-dir", str(self.tmp / "etat"), *argv])
        self.addCleanup(paths.set_state_dir, None)
        return code, out.getvalue(), err.getvalue()

    def test_version_and_usage(self):
        self.assertEqual(self.run_cli("--version")[:2], (0, f"fastnet {cli.__version__}\n"))
        self.assertEqual(self.run_cli("download", "ftp://h/a", "f")[0], cli.EXIT_USAGE)
        self.assertEqual(self.run_cli("download", "http://h/a", "f", "--limit", "x")[0], cli.EXIT_USAGE)
        self.assertEqual(self.run_cli("download", "http://h/a", "f", "--header", "sans deux points")[0], 2)
        self.assertEqual(cli.main(["--state-dir"]), 2)

    def test_exit_codes(self):
        with LocalFileServer(data=make_payload(1000)) as server:
            url = server.url()
            code, out, _ = self.run_cli("download", url, str(self.output), "--progress", "json")
            events = [json.loads(line) for line in out.splitlines()]
            self.assertEqual((code, events[-1]["event"]), (0, "done"))
            code, _, err = self.run_cli("download", url, str(self.output), "--sha256", "0" * 64)
            self.assertEqual(code, cli.EXIT_INTEGRITY)
            code, _, err = self.run_cli("download", server.url("/missing?token=abc"), str(self.output))
            self.assertEqual(code, cli.EXIT_FAILURE)
            self.assertNotIn("abc", err)
            with patch("fastnet.download.manager.disk_info", return_value={"free": 1}):
                self.assertEqual(self.run_cli("download", url, str(self.output))[0], cli.EXIT_DISK)
            code, _, err = self.run_cli("download", url, str(self.output), "--interface", "absente")
            self.assertEqual(code, cli.EXIT_FAILURE)
            with patch("fastnet.download.manager.DownloadManager.download", side_effect=KeyboardInterrupt):
                self.assertEqual(self.run_cli("download", url, str(self.output))[0], cli.EXIT_INTERRUPTED)

    def test_ethernet_command(self):
        with patch("fastnet.diagnostics.link.collect", return_value=self.FACTS):
            code, out, _ = self.run_cli("ethernet")
            self.assertEqual(code, cli.EXIT_PROBLEM)
            self.assertIn("négocié à 100 Mb/s", out)
            code, out, _ = self.run_cli("ethernet", "--json")
        report = json.loads(out)
        self.assertEqual(report["schema"], "fastnet.ethernet/1")
        self.assertEqual([f["code"] for f in report["adapters"][0]["findings"]], ["unstable", "below_capability"])

    def test_tune_is_a_dry_run_by_default(self):
        system = FakeSystem(tcp="Disabled")
        settings = [system.setting("tcp", "Normal")]
        with (
            patch("fastnet.diagnostics.link.collect", return_value=self.FACTS),
            patch.object(tune, "available_settings", return_value=settings),
        ):
            code, out, _ = self.run_cli("tune")
            self.assertEqual((code, system.writes), (0, []))
            self.assertIn("Simulation", out)
            with patch.object(tune, "is_admin", return_value=False):
                self.assertEqual(self.run_cli("tune", "--apply", "--yes")[0], 1)
            self.assertEqual(system.writes, [])
            with patch.object(tune, "is_admin", return_value=True):
                with patch.object(cli.sys, "stdin", io.StringIO()):
                    self.assertEqual(self.run_cli("tune", "--apply")[0], 1)
                self.assertEqual(system.writes, [])
                self.assertEqual(self.run_cli("tune", "--apply", "--yes")[0], 0)
                self.assertEqual(self.run_cli("restore", "--yes")[0], 0)
            self.assertEqual(system.values["tcp"], "Disabled")
            self.assertIn("rien à restaurer", self.run_cli("restore")[1])

    def test_log_rotation(self):
        log = self.tmp / "j.jsonl"
        log.write_bytes(b"x" * 100)
        with patch.object(daemon, "LOG_MAX_BYTES", 50):
            daemon.log_result({"network": {}, "health": {}, "mode": "eco"}, log)
        self.assertEqual(len(log.read_text("utf-8").splitlines()), 1)
        self.assertTrue(log.with_name("j.jsonl.1").exists())


if __name__ == "__main__":
    unittest.main()
