"""Rapports d'information et commandes CLI associées."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from fastnet import cli, sysinfo


def run_cli(*args: str) -> tuple[int, str]:
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = cli.main(list(args))
    return code, output.getvalue()


class SysinfoTests(unittest.TestCase):
    def test_collect_reports_expected_sections(self):
        data = sysinfo.collect()
        for key in ("fastnet", "python", "system", "memory", "state", "limits", "modes", "environment", "features"):
            self.assertIn(key, data)
        self.assertGreaterEqual(data["features"], 100)
        self.assertEqual(data["schema"], sysinfo.SCHEMA)

    def test_file_report_detects_type_and_hashes(self):
        with tempfile.TemporaryDirectory() as folder:
            content = b"%PDF-1.4 faux pdf"
            target = Path(folder) / "image.png"
            target.write_bytes(content)
            report = sysinfo.file_report(target, ("md5", "sha256"))
            self.assertEqual(report["size"], len(content))
            self.assertEqual(report["detected"], "pdf")
            self.assertTrue(report["extension_mismatch"])
            self.assertEqual(set(report["hashes"]), {"md5", "sha256"})

    def test_file_report_rejects_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            sysinfo.file_report(Path("ce-fichier-n-existe-pas.bin"))

    def test_url_report_warns_without_network(self):
        report = sysinfo.url_report("http://user:pw@192.168.1.5:8080/dl/app.zip?token=xyz")
        self.assertEqual(report["host_kind"], "private")
        self.assertEqual(report["suggested_filename"], "app.zip")
        self.assertNotIn("pw", report["url"])
        self.assertNotIn("xyz", report["url"])
        self.assertNotIn("xyz", report["normalized"])
        joined = " ".join(report["warnings"])
        self.assertIn("non chiffrée", joined)
        self.assertIn("identifiants", joined)
        self.assertIn("privée", joined)


class SysinfoCliTests(unittest.TestCase):
    def test_info_json_is_valid(self):
        code, output = run_cli("info", "--json")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(json.loads(output)["schema"], sysinfo.SCHEMA)

    def test_info_text_mentions_version(self):
        code, output = run_cli("info")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("Limites du moteur", output)

    def test_features_filter(self):
        code, output = run_cli("features", "--filter", "hash", "--json")
        self.assertEqual(code, cli.EXIT_OK)
        items = json.loads(output)
        self.assertIn("hashing.hash_bytes", [item["name"] for item in items])
        self.assertTrue(all("hash" in (item["name"] + item["summary"]).lower() for item in items))

    def test_fileinfo_and_urlinfo(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "note.txt"
            target.write_text("bonjour\n", encoding="utf-8")
            code, output = run_cli("fileinfo", str(target), "--algo", "md5", "--json")
            self.assertEqual(code, cli.EXIT_OK)
            self.assertEqual(json.loads(output)["detected"], "text")
            code, output = run_cli("fileinfo", str(Path(folder) / "absent.bin"))
            self.assertEqual(code, cli.EXIT_FAILURE)
        code, output = run_cli("urlinfo", "https://exemple.fr/fichier.iso?page=2")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("fichier.iso", output)
        self.assertIn("Aucun avertissement", output)

    def test_urlinfo_rejects_other_schemes(self):
        code, _ = run_cli("urlinfo", "ftp://exemple.fr/x")
        self.assertEqual(code, cli.EXIT_USAGE)


if __name__ == "__main__":
    unittest.main()
