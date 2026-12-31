"""Serveur NetBoost réel, en lecture seule (Windows). Aucune écriture système."""

import contextlib
import http.client
import json
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class StaticTests(unittest.TestCase):
    def test_page_is_safe(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(html, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(")
        self.assertEqual(re.findall(r"<(?:script|link|img)[^>]+(?:src|href)=", html), [])
        self.assertIn("Un logiciel ne peut pas dépasser le débit vendu par votre fournisseur.", html)

    def test_every_route_used_by_the_page_exists(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        server = (ROOT / "server.ps1").read_text(encoding="ascii")
        used = set(re.findall(r'"(/api/\w+)"', html))
        served = set(re.findall(r"'(?:GET|POST) (/api/\w+)'", server))
        self.assertEqual(used, served)
        self.assertNotIn("Access-Control-Allow", server)

    def test_sampler_is_ascii_and_read_only(self):
        # Le script est lu en ANSI par Windows PowerShell 5.1 : pas d'accent, et aucune écriture système.
        sampler = (ROOT / "src/fastnet/data/sysstats.ps1").read_text(encoding="ascii")
        for forbidden in ("Set-", "New-Item", "Remove-Item", "Stop-Service", "Start-Process", "Invoke-Expression"):
            self.assertNotIn(forbidden, sampler)


@unittest.skipUnless(sys.platform == "win32", "Windows uniquement")
class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Chemin volontairement hostile : espace, apostrophe, parenthèses.
        cls.directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        base = Path(cls.directory.name) / "dossier d'essai (1)"
        (base / "src/fastnet/data").mkdir(parents=True)
        for name in ("NetBoost.bat", "server.ps1", "index.html", "src/fastnet/data/link.ps1", "src/fastnet/data/sysstats.ps1"):
            shutil.copy(ROOT / name, base / name)
        cls.base = base
        cls.process, cls.port = cls.launch()
        cls.token = re.search(r'TOKEN = "(\w+)"', cls.call("GET", "/")[1])[1]

    @staticmethod
    def drain(process):
        with process.stdout:
            process.stdout.read()

    @classmethod
    def launch(cls):
        process = subprocess.Popen(
            [str(cls.base / "NetBoost.bat"), "--no-admin", "-NoBrowser"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
        )
        lines = []
        guard = threading.Timer(60, process.kill)
        guard.start()
        try:
            for line in process.stdout:
                lines.append(line)
                found = re.search(r"http://localhost:(\d+)/", line)
                if found:
                    threading.Thread(target=cls.drain, args=(process,), daemon=True).start()
                    return process, int(found[1])
        finally:
            guard.cancel()
        raise AssertionError("".join(lines))

    @classmethod
    def tearDownClass(cls):
        try:
            cls.call("POST", "/api/quit", token=cls.token)
            cls.process.wait(20)
        finally:
            if cls.process.poll() is None:
                cls.process.kill()
            cls.directory.cleanup()

    @classmethod
    def call(cls, method, path, token=None, host=None, body=None):
        connection = http.client.HTTPConnection("localhost", cls.port, timeout=60)
        headers = {"Host": host or f"localhost:{cls.port}"}
        if token:
            headers["X-Token"] = token
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        text = response.read().decode("utf-8", "replace")
        cls.headers = response.headers
        connection.close()
        return response.status, text

    def test_port_range(self):
        self.assertIn(self.port, range(8765, 8771))

    def test_busy_ports_are_skipped(self):
        # Un autre programme occupe le port suivant ; le nôtre est déjà pris.
        with socket.socket() as other:
            busy = {self.port}
            for port in range(8765, 8770):
                if port not in busy:
                    with contextlib.suppress(OSError):
                        other.bind(("127.0.0.1", port))
                        other.listen()
                        busy.add(port)
                    break
            process, port = self.launch()
            try:
                self.assertNotIn(port, busy)
                self.assertIn(port, range(8765, 8771))
                connection = http.client.HTTPConnection("localhost", port, timeout=60)
                connection.request("GET", "/")
                page = connection.getresponse().read().decode("utf-8")
                token = re.search(r'TOKEN = "(\w+)"', page)[1]
                self.assertNotEqual(token, self.token)
                connection.request("POST", "/api/quit", headers={"X-Token": token})
                connection.getresponse().read()
                connection.close()
                process.wait(20)
            finally:
                if process.poll() is None:
                    process.kill()

    def test_token_is_required(self):
        for token in (None, "faux", self.token.upper()):
            self.assertEqual(self.call("GET", "/api/live", token=token)[0], 403)

    def test_foreign_host_is_refused(self):
        for host in ("evil.example", f"evil.example:{self.port}", "localhost:1"):
            status, text = self.call("GET", "/", host=host)
            self.assertGreaterEqual(status, 400, host)
            self.assertNotIn(self.token, text)

    def test_security_headers(self):
        self.call("GET", "/")
        self.assertIn("default-src 'none'", self.headers["Content-Security-Policy"])
        self.assertIsNone(self.headers["Access-Control-Allow-Origin"])

    def test_unknown_routes_and_bad_bodies(self):
        self.assertEqual(self.call("GET", "/server.ps1")[0], 404)
        self.assertEqual(self.call("GET", "/api/dns", token=self.token)[0], 404)
        self.assertEqual(self.call("POST", "/api/inconnu", token=self.token, body="{")[0], 400)
        self.assertEqual(self.call("POST", "/api/inconnu", token=self.token, body="x" * 5000)[0], 413)

    def test_ethernet_contract(self):
        status, text = self.call("GET", "/api/ethernet", token=self.token)
        self.assertEqual(status, 200, text)
        from fastnet.diagnostics.link import assess_ethernet, empty_adapter

        for adapter in json.loads(text)["data"]["adapters"]:
            self.assertEqual(set(adapter), set(empty_adapter("x", "ethernet")))
            self.assertTrue(assess_ethernet(adapter))
        # Les lectures ne créent aucune sauvegarde.
        self.assertFalse((self.base / "backup.json").exists())

    def test_system_snapshot(self):
        # Le relevé arrive en arrière-plan, une fois par seconde : on attend le premier.
        deadline = time.monotonic() + 90
        data = None
        while time.monotonic() < deadline:
            status, text = self.call("GET", "/api/system", token=self.token)
            self.assertEqual(status, 200, text)
            data = json.loads(text)["data"]
            if data.get("ready"):
                break
            time.sleep(1)
        self.assertTrue(data and data.get("ready"), data)
        for key in ("cpu", "memory", "disks", "gpu", "network", "processes", "time"):
            self.assertIn(key, data)
        self.assertGreater(data["memory"]["totalBytes"], 0)
        self.assertGreater(data["cpu"]["logicalProcessors"], 0)
        self.assertIsNotNone(data["cpu"]["utilization"])
        self.assertLessEqual(data["cpu"]["utilization"], 100)
        self.assertIsInstance(data["disks"], list)
        self.assertIsNotNone(data["processes"]["byCpu"])

    def test_system_snapshot_needs_token(self):
        self.assertEqual(self.call("GET", "/api/system")[0], 403)


if __name__ == "__main__":
    unittest.main()
