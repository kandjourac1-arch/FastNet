"""Boîte à outils : chaque fonctionnalité recensée et son comportement attendu."""

import datetime
import json
import os
import tempfile
import unittest
from pathlib import Path

from fastnet.toolbox import (
    FEATURES,
    catalogue,
    filetypes,
    hashing,
    names,
    netinfo,
    redaction,
    sizes,
    space,
    stats,
    timing,
    urls,
)
from fastnet.toolbox import text as tb_text


class RegistryTests(unittest.TestCase):
    def test_at_least_one_hundred_features(self):
        self.assertGreaterEqual(len(FEATURES), 100)

    def test_every_feature_is_documented_and_callable(self):
        for item in catalogue():
            self.assertTrue(callable(item.func), item.name)
            self.assertTrue(item.summary.strip(), item.name)
            self.assertIn(".", item.name)

    def test_duplicate_registration_is_refused(self):
        from fastnet.toolbox.registry import feature

        def format_bytes():
            """Doublon volontaire de sizes.format_bytes."""

        format_bytes.__module__ = "fastnet.toolbox.sizes"
        with self.assertRaises(RuntimeError):
            feature("doublon")(format_bytes)


class SizeTests(unittest.TestCase):
    def test_format_bytes(self):
        self.assertEqual(sizes.format_bytes(0), "0 o")
        self.assertEqual(sizes.format_bytes(1536), "1.5 Kio")
        self.assertEqual(sizes.format_bytes(5 * 1024**3), "5.0 Gio")
        with self.assertRaises(ValueError):
            sizes.format_bytes(-1)

    def test_parse_size(self):
        self.assertEqual(sizes.parse_size("500k"), 500 * 1024)
        self.assertEqual(sizes.parse_size("2 GiB"), 2 * 1024**3)
        self.assertEqual(sizes.parse_size("1,5 M"), int(1.5 * 1024**2))
        with self.assertRaises(ValueError):
            sizes.parse_size("beaucoup")

    def test_duration_round_trip(self):
        self.assertEqual(sizes.format_duration(3725), "1 h 02 min 05 s")
        self.assertEqual(sizes.format_duration(65), "1 min 05 s")
        self.assertEqual(sizes.parse_duration("1h30m"), 5400)
        self.assertEqual(sizes.parse_duration("90"), 90)
        with self.assertRaises(ValueError):
            sizes.parse_duration("bientôt")

    def test_percent_and_bars(self):
        self.assertEqual(sizes.percent(1, 4), 25.0)
        self.assertEqual(sizes.percent(5, 0), 0.0)
        self.assertEqual(sizes.percent(9, 4), 100.0)
        self.assertEqual(sizes.progress_bar(0.5, 4), "[##..]")
        self.assertEqual(sizes.ratio_text(3, 10), "3/10 (30 %)")

    def test_group_digits_and_rate(self):
        self.assertEqual(sizes.group_digits(1234567), "1 234 567")
        self.assertEqual(sizes.format_rate(2 * 1024**2), "2.0 Mio/s")
        self.assertEqual(sizes.megabits_per_second(125_000), 1.0)


class HashingTests(unittest.TestCase):
    def test_hash_bytes_known_vector(self):
        self.assertEqual(
            hashing.hash_bytes(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )
        self.assertEqual(hashing.hash_bytes(b"abc", "md5"), "900150983cd24fb0d6963f7d28e17f72")

    def test_hash_file_multiple_algorithms(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "f.bin"
            target.write_bytes(b"abc")
            digests = hashing.hash_file(target, ("md5", "sha256"))
            self.assertEqual(digests["md5"], "900150983cd24fb0d6963f7d28e17f72")
            self.assertEqual(len(digests["sha256"]), 64)
            self.assertEqual(hashing.crc32_file(target), "352441c2")

    def test_guess_and_validate_digests(self):
        self.assertEqual(hashing.guess_algorithm("a" * 64), "sha256")
        self.assertIsNone(hashing.guess_algorithm("xyz"))
        self.assertTrue(hashing.is_hex_digest("ABCDEF", 6))
        self.assertEqual(hashing.normalize_digest("  " + "AB" * 32 + "  "), "ab" * 32)
        with self.assertRaises(ValueError):
            hashing.normalize_digest("12")

    def test_digests_match_ignores_case_and_rejects_garbage(self):
        self.assertTrue(hashing.digests_match("AB" * 16, "ab" * 16))
        self.assertFalse(hashing.digests_match("ab" * 16, "zz" * 16))

    def test_checksum_file_parsing(self):
        text = "# commentaire\nba7816bf  texte.txt\nba7816bf *binaire.bin\nSHA256 (bsd.iso) = ABCDEF01\n"
        parsed = hashing.parse_checksum_file(text)
        self.assertEqual(parsed["texte.txt"], "ba7816bf")
        self.assertEqual(parsed["binaire.bin"], "ba7816bf")
        self.assertEqual(parsed["bsd.iso"], "abcdef01")
        self.assertIsNone(hashing.parse_checksum_line("pas une somme"))

    def test_fingerprint_text_is_stable(self):
        self.assertEqual(hashing.fingerprint_text("abc"), hashing.hash_bytes(b"abc"))


class NameTests(unittest.TestCase):
    def test_sanitize_removes_invalid_characters_and_reserved_names(self):
        self.assertEqual(names.sanitize_filename('a<b>:c"d/e?.txt'), "a_b__c_d_e_.txt")
        self.assertEqual(names.sanitize_filename("CON.txt"), "_CON.txt")
        self.assertEqual(names.sanitize_filename("  ...  "), "fichier")

    def test_split_extension_handles_compound_suffix(self):
        self.assertEqual(names.split_extension("archive.tar.gz"), ("archive", ".tar.gz"))
        self.assertEqual(names.split_extension("notes.txt"), ("notes", ".txt"))
        self.assertEqual(names.split_extension(".bashrc"), (".bashrc", ""))

    def test_truncate_keeps_extension_and_bytes_budget(self):
        long_name = "é" * 200 + ".zip"
        shortened = names.truncate_filename(long_name, 100)
        self.assertLessEqual(len(shortened.encode("utf-8")), 100)
        self.assertTrue(shortened.endswith(".zip"))

    def test_content_disposition_variants(self):
        self.assertEqual(names.filename_from_content_disposition('attachment; filename="rapport.pdf"'), "rapport.pdf")
        self.assertEqual(
            names.filename_from_content_disposition("attachment; filename*=UTF-8''r%C3%A9sum%C3%A9.pdf"),
            "résumé.pdf",
        )
        self.assertEqual(names.filename_from_content_disposition('filename="../../etc/passwd"'), ".._.._etc_passwd")
        self.assertIsNone(names.filename_from_content_disposition("inline"))

    def test_filename_from_url_and_slug(self):
        self.assertEqual(names.filename_from_url("https://ex.test/dl/Mon%20fichier.iso?x=1"), "Mon fichier.iso")
        self.assertEqual(names.filename_from_url("https://ex.test/"), "fichier")
        self.assertEqual(names.slugify("Mon Fichier é !"), "mon-fichier-e")
        self.assertEqual(names.strip_accents("ça"), "ca")

    def test_unique_path_and_case_insensitive_comparison(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "photo.jpg"
            base.write_bytes(b"x")
            self.assertEqual(names.unique_path(base).name, "photo (2).jpg")
            self.assertEqual(names.unique_path(Path(folder) / "libre.jpg").name, "libre.jpg")
        self.assertTrue(names.same_name_ignoring_case("README.md", "readme.MD"))
        self.assertTrue(names.is_reserved_windows_name("nul.log"))


class NetworkTests(unittest.TestCase):
    def test_split_host_port(self):
        self.assertEqual(netinfo.split_host_port("192.0.2.1:8080"), ("192.0.2.1", 8080))
        self.assertEqual(netinfo.split_host_port("[2001:db8::1]:443"), ("2001:db8::1", 443))
        self.assertEqual(netinfo.split_host_port("example.com"), ("example.com", None))
        with self.assertRaises(ValueError):
            netinfo.split_host_port("hote:99999")

    def test_ip_classes(self):
        self.assertEqual(netinfo.ip_class("192.168.1.10"), "private")
        self.assertEqual(netinfo.ip_class("127.0.0.1"), "loopback")
        self.assertEqual(netinfo.ip_class("8.8.8.8"), "public")
        self.assertEqual(netinfo.ip_class("169.254.1.1"), "link-local")
        self.assertEqual(netinfo.ip_class("exemple.fr"), "not-ip")
        self.assertTrue(netinfo.is_ipv4("10.0.0.1"))
        self.assertTrue(netinfo.is_ipv6("[::1]"))
        self.assertFalse(netinfo.is_ipv4("999.1.1.1"))

    def test_int_conversions_and_cidr(self):
        self.assertEqual(netinfo.ipv4_to_int("0.0.1.0"), 256)
        self.assertEqual(netinfo.int_to_ipv4(256), "0.0.1.0")
        self.assertTrue(netinfo.in_cidr("192.168.4.2", "192.168.0.0/16"))
        self.assertFalse(netinfo.in_cidr("10.0.0.1", "192.168.0.0/16"))

    def test_mac_and_proxy_masking(self):
        self.assertEqual(netinfo.normalize_mac("AA-BB-CC-DD-EE-FF"), "aa:bb:cc:dd:ee:ff")
        proxies = netinfo.proxy_from_env({"HTTP_PROXY": "http://alice:secret@proxy.local:3128", "NO_PROXY": "a.fr"})
        self.assertEqual(proxies["http_proxy"], "http://***@proxy.local:3128")
        self.assertNotIn("secret", str(proxies))
        self.assertTrue(netinfo.no_proxy_matches("www.a.fr", "*.a.fr, localhost"))
        self.assertFalse(netinfo.no_proxy_matches("b.fr", "a.fr"))
        self.assertEqual(netinfo.user_agent("1.2.3"), "FastNet/1.2.3")


class UrlTests(unittest.TestCase):
    def test_parse_and_default_ports(self):
        info = urls.parse_url_info("HTTPS://Exemple.FR/a/b?x=1&y=2")
        self.assertEqual(info["host"], "exemple.fr")
        self.assertEqual(info["port"], 443)
        self.assertEqual(info["query_keys"], ["x", "y"])
        self.assertEqual(urls.default_port("http"), 80)
        self.assertFalse(urls.is_http_url("ftp://exemple.fr/x"))

    def test_redact_url_hides_credentials_and_tokens(self):
        redacted = urls.redact_url("https://user:pw@ex.test/f.zip?token=abc&page=2")
        self.assertNotIn("pw", redacted)
        self.assertNotIn("abc", redacted)
        self.assertIn("page=2", redacted)
        self.assertTrue(urls.has_embedded_credentials("https://user@ex.test/"))

    def test_normalize_same_origin_and_query_param(self):
        self.assertEqual(urls.normalize_url("HTTP://EX.test:80/a#frag"), "http://ex.test/a")
        self.assertTrue(urls.same_origin("https://a.test/x", "https://A.test:443/y"))
        self.assertFalse(urls.same_origin("https://a.test/", "http://a.test/"))
        self.assertEqual(urls.add_query_param("https://a.test/?p=1&q=2", "p", "9"), "https://a.test/?q=2&p=9")

    def test_extract_and_private_hosts(self):
        found = urls.extract_urls("voir https://a.test/x, puis https://a.test/x.")
        self.assertEqual(found, ["https://a.test/x"])
        self.assertTrue(urls.is_private_host("localhost"))
        self.assertTrue(urls.is_private_host("192.168.1.1"))
        self.assertFalse(urls.is_private_host("exemple.fr"))


class TimingTests(unittest.TestCase):
    def test_eta_and_average(self):
        self.assertEqual(timing.eta_seconds(1000, 100), 10)
        self.assertIsNone(timing.eta_seconds(1000, None))
        self.assertIsNone(timing.average_rate(10, 0))

    def test_rate_meter_smooths_samples(self):
        meter = timing.RateMeter(alpha=0.5)
        self.assertIsNone(meter.update(0, 0.0))
        self.assertEqual(meter.update(100, 1.0), 100)
        self.assertEqual(meter.update(300, 2.0), 150)

    def test_backoff_is_capped(self):
        self.assertEqual(timing.backoff_delay(0), 1.0)
        self.assertEqual(timing.backoff_delay(3), 8.0)
        self.assertEqual(timing.backoff_delay(20, cap=30), 30)

    def test_clock_windows_cross_midnight(self):
        start, end = timing.parse_clock("22:00"), timing.parse_clock("06:30")
        self.assertTrue(timing.in_time_window(timing.parse_clock("23:15"), start, end))
        self.assertTrue(timing.in_time_window(timing.parse_clock("01:00"), start, end))
        self.assertFalse(timing.in_time_window(timing.parse_clock("12:00"), start, end))
        self.assertEqual(timing.format_clock(65), "01:05")
        self.assertEqual(timing.minutes_until(timing.parse_clock("23:00"), timing.parse_clock("01:00")), 120)

    def test_day_helpers(self):
        self.assertEqual(timing.day_key(datetime.datetime(2026, 3, 9, 8, 0)), "2026-03-09")
        self.assertTrue(timing.is_weekend(datetime.date(2026, 1, 3)))
        self.assertTrue(timing.utc_timestamp().endswith("Z"))


class FileTypeTests(unittest.TestCase):
    def test_sniff_kinds(self):
        self.assertEqual(filetypes.sniff_kind(b"%PDF-1.7 ..."), "pdf")
        self.assertEqual(filetypes.sniff_kind(b"PK\x03\x04rest"), "zip")
        self.assertEqual(filetypes.sniff_kind(b"<!DOCTYPE html><html>"), "html")
        self.assertEqual(filetypes.sniff_kind(b"simple text\n"), "text")
        self.assertEqual(filetypes.sniff_kind(b"\x00\x01\x02\x03"), "unknown")

    def test_mismatch_and_failed_download_warning(self):
        self.assertTrue(filetypes.extension_mismatch("image.png", b"%PDF-1.4"))
        self.assertFalse(filetypes.extension_mismatch("doc.pdf", b"%PDF-1.4"))
        self.assertIsNone(filetypes.extension_mismatch("x.bin", b"\x00\x01"))
        self.assertIsNotNone(filetypes.download_looks_failed("setup.exe", b"<html><body>Erreur</body>"))
        self.assertIsNone(filetypes.download_looks_failed("page.html", b"<html>"))

    def test_categories_and_entropy(self):
        self.assertEqual(filetypes.file_category("film.MKV"), "video")
        self.assertTrue(filetypes.is_archive_name("backup.tar.gz"))
        self.assertEqual(filetypes.entropy(b""), 0.0)
        self.assertAlmostEqual(filetypes.entropy(bytes(range(256))), 8.0)
        self.assertEqual(filetypes.mime_for_name("sans.extension_inconnue_xyz"), "application/octet-stream")


class SpaceTests(unittest.TestCase):
    def test_space_queries_work_on_missing_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "a" / "b" / "c.bin"
            self.assertGreater(space.free_space(missing), 0)
            self.assertTrue(space.is_writable_dir(folder))
            plain_file = Path(folder) / "fichier.txt"
            plain_file.write_text("x", encoding="utf-8")
            self.assertFalse(space.is_writable_dir(plain_file))
            self.assertTrue(space.has_room_for(folder, 1, reserve=0))
            self.assertEqual(space.required_space(1000, 0.1), 1100)
            self.assertTrue(space.same_volume(folder, folder))

    def test_safe_join_refuses_escape(self):
        with tempfile.TemporaryDirectory() as folder:
            inside = space.safe_join(folder, "sous/dossier.txt")
            self.assertTrue(str(inside).startswith(str(Path(folder).resolve())))
            with self.assertRaises(ValueError):
                space.safe_join(folder, os.path.join("..", "evasion.txt"))


class StatsTests(unittest.TestCase):
    def test_summary_and_percentile(self):
        data = [1.0, 2.0, 3.0, 4.0]
        self.assertEqual(stats.percentile(data, 50), 2.5)
        summary = stats.summarize(data)
        self.assertEqual(summary["count"], 4)
        self.assertEqual(summary["max"], 4.0)
        self.assertEqual(stats.summarize([]), {"count": 0})

    def test_smoothing_and_moving_average(self):
        self.assertEqual(stats.moving_average([1, 2, 3], 2), [1.0, 1.5, 2.5])
        self.assertEqual(stats.exponential_smoothing([10, 20], 0.5), [10, 15.0])
        self.assertEqual(stats.cumulative([1, 2, 3]), [1, 3, 6])

    def test_outliers_histogram_and_clamp(self):
        self.assertEqual(stats.outliers_iqr([1, 2, 3, 4, 100]), [100])
        self.assertEqual(stats.histogram([0, 1, 2, 3], 2), [2, 2])
        self.assertEqual(stats.clamp(15, 0, 10), 10)
        self.assertIsNone(stats.percent_change(0, 5))
        self.assertEqual(stats.percent_change(100, 150), 50.0)


class TextTests(unittest.TestCase):
    def test_table_and_truncation(self):
        rendered = tb_text.table(["Nom", "Taille"], [("a", 1), ("bbbb", 22)])
        self.assertIn("bbbb", rendered)
        self.assertEqual(tb_text.truncate_middle("abcdefghij", 5), "ab…ij")
        self.assertEqual(len(tb_text.truncate_middle("x" * 50, 10)), 10)

    def test_plural_masks_and_labels(self):
        self.assertEqual(tb_text.pluralize_fr(1, "fichier"), "1 fichier")
        self.assertEqual(tb_text.pluralize_fr(3, "fichier"), "3 fichiers")
        self.assertEqual(tb_text.mask_secret("abcdefgh"), "abcd****")
        self.assertEqual(tb_text.status_label("ok"), "[ok]")
        self.assertEqual(tb_text.strip_ansi("\x1b[31mrouge\x1b[0m"), "rouge")
        self.assertEqual(tb_text.ascii_safe("é"), "?")


class RedactionTests(unittest.TestCase):
    def test_sensitive_keys_are_masked_recursively(self):
        data = {"name": "x", "api_key": "123", "nested": [{"Authorization": "Bearer t"}]}
        redacted = redaction.redact_mapping(data)
        self.assertEqual(redacted["api_key"], redaction.MASK)
        self.assertEqual(redacted["nested"][0]["Authorization"], redaction.MASK)
        self.assertEqual(redacted["name"], "x")

    def test_redact_text_and_headers(self):
        self.assertEqual(redaction.redact_text("mot de passe: hunter2", ["hunter2", ""]), "mot de passe: ***")
        self.assertEqual(redaction.mask_headers({"Cookie": "a=b", "Accept": "*/*"})["Cookie"], redaction.MASK)
        self.assertFalse(redaction.is_safe_header_value("ok\r\nInjection: 1"))
        self.assertTrue(redaction.is_safe_header_name("X-Custom-1"))

    def test_canonical_json_and_safe_values(self):
        payload = {"b": Path("c:/x"), "a": {3, 1}}
        expected = '{"a":[1,3],"b":' + json.dumps(str(Path("c:/x"))) + "}"
        self.assertEqual(redaction.canonical_json(payload), expected)
        self.assertEqual(redaction.validate_port("443"), 443)
        with self.assertRaises(ValueError):
            redaction.validate_port(70000)
        self.assertTrue(redaction.is_valid_hostname("serveur-1.exemple.fr"))
        self.assertFalse(redaction.is_valid_hostname("-mauvais.fr"))


if __name__ == "__main__":
    unittest.main()
