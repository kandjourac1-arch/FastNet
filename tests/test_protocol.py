"""Protocole et intégrité, contre un serveur local qui simule les pannes."""

import errno
import hashlib
import json
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch

import requests

from fastnet.download import http, transfer
from fastnet.download.errors import DiskError, DownloadError, IntegrityError, RemoteChanged
from tests.helpers import MIB, TempDirCase, make_payload, manager
from tests.http_server import LocalFileServer


class HeaderTests(unittest.TestCase):
    def test_content_range(self):
        cases = {
            "bytes 0-9/100": (0, 9, 100),
            "bytes 5-9/*": (5, 9, None),
            "bytes */100": (None, None, 100),
            "bytes 9-5/100": None,
            "bytes 0-100/100": None,
            "items 0-9/100": None,
            "bytes 0-9": None,
            "": None,
            None: None,
        }
        for value, expected in cases.items():
            self.assertEqual(http.parse_content_range(value), expected, value)

    def test_retry_after_seconds_and_date(self):
        response = requests.Response()
        self.assertIsNone(http.retry_after(response))
        for value, low, high in (
            ("7", 7, 7),
            (format_datetime(datetime.now(timezone.utc) + timedelta(seconds=30), usegmt=True), 27, 30),
            (format_datetime(datetime.now(timezone.utc) - timedelta(days=1), usegmt=True), 0, 0),
        ):
            response.headers["Retry-After"] = value
            self.assertTrue(low <= http.retry_after(response) <= high, value)
        response.headers["Retry-After"] = "bientôt"
        self.assertIsNone(http.retry_after(response))

    def test_validators(self):
        self.assertTrue(http.same_version({"ETag": 'W/"a"'}, '"a"', None))
        self.assertFalse(http.same_version({"ETag": '"b"'}, '"a"', None))
        self.assertFalse(http.same_version({"Last-Modified": "x"}, None, "y"))
        self.assertTrue(http.same_version({}, '"a"', "y"))
        self.assertFalse(http.is_strong('W/"a"'))


class ChangeTests(TempDirCase):
    def test_file_changing_midway_never_mixes_versions(self):
        old, new = make_payload(3 * MIB, 1), make_payload(3 * MIB, 99)
        with LocalFileServer(data=old, swap_after=3, swap_data=new) as server, manager() as m:
            m.download(server.url(), self.output)
        self.assertEqual(self.output.read_bytes(), new)
        self.assert_clean()

    def test_change_without_etag_is_detected_by_last_modified(self):
        old = make_payload(2 * MIB, 1)
        with LocalFileServer(data=old, etag=None, last_modified="Mon, 01 Jan 2024 00:00:00 GMT") as server:
            with manager() as m:
                info = m.get_file_info(server.url())
                server.state.last_modified = "Tue, 02 Jan 2024 00:00:00 GMT"
                m.requested_url = server.url()
                with self.assertRaises(RemoteChanged):
                    m.download_parallel(server.url(), self.output, len(old), 2, last_modified=info["last_modified"])

    def test_single_stream_resume_restarts_when_file_changed(self):
        old, new = make_payload(400_000, 1), make_payload(400_000, 2)
        with LocalFileServer(data=old, cut_after=130_000, cuts=99) as server, manager(connections=1) as m:
            m.retries = 0
            with self.assertRaises((requests.RequestException, DownloadError)):
                m.download(server.url(), self.output)
            self.assertGreater(Path(f"{self.output}.part").stat().st_size, 0)
            server.state.cuts, server.state.data, server.state.etag = 0, new, '"v2"'
            m.download(server.url(), self.output)
        self.assertEqual(self.output.read_bytes(), new)
        self.assert_clean()

    def test_unidentified_partial_file_is_never_reused(self):
        payload = make_payload(300_000)
        Path(f"{self.output}.part").write_bytes(b"x" * 100_000)
        with LocalFileServer(data=payload) as server, manager() as m:
            m.download(server.url(), self.output)
        self.assertEqual(self.output.read_bytes(), payload)


class FailureTests(TempDirCase):
    def test_cut_connections_resume_where_they_stopped(self):
        payload = make_payload(3 * MIB)
        with LocalFileServer(data=payload, cut_after=100_000, cuts=5) as server, manager() as m:
            m.download(server.url(), self.output)
            # Une coupure prévue au-delà de la fin d'une réponse reste sans effet.
            self.assertGreaterEqual(m.metrics.retries, 3)
            self.assertLess(server.state.bytes_sent, len(payload) + 6 * 65536)
        self.assertEqual(self.output.read_bytes(), payload)
        self.assert_clean()

    def test_429_reduces_connections(self):
        payload = make_payload(4 * MIB)
        with (
            LocalFileServer(data=payload, rate=2 * MIB, max_parallel=2, fail_status=429, retry_after=None) as server,
            manager(connections=8) as m,
        ):
            m.retries = 20
            m.download(server.url(), self.output)
            self.assertGreater(server.state.rejected, 0)
            self.assertIn("congestion", [reason for _, reason in m.controller_history])
        self.assertEqual(self.output.read_bytes(), payload)

    def test_retry_after_is_respected(self):
        payload = make_payload(100_000)
        with LocalFileServer(data=payload, fail_first=1, retry_after="1") as server, manager() as m:
            started = time.monotonic()
            m.download(server.url("/flaky"), self.output)
            self.assertGreaterEqual(time.monotonic() - started, 1.0)

    def test_excessive_retry_after_fails_instead_of_hammering(self):
        with LocalFileServer(data=make_payload(1000), fail_first=9, retry_after="3600") as server, manager() as m:
            started = time.monotonic()
            with self.assertRaises(requests.HTTPError):
                m.download(server.url("/flaky"), self.output)
            self.assertLess(time.monotonic() - started, 5)
            self.assertEqual(server.state.fail_first, 8)

    def test_disk_full_stops_at_once_and_keeps_progress(self):
        payload = make_payload(3 * MIB)
        original = transfer.PositionalFile.write
        written = []

        def full(self, data, offset):
            if len(written) >= 4:
                raise OSError(errno.ENOSPC, "No space left on device")
            written.append(offset)
            original(self, data, offset)

        with LocalFileServer(data=payload) as server, manager() as m:
            with patch.object(transfer.PositionalFile, "write", full), self.assertRaises(DiskError):
                m.download(server.url(), self.output)
            self.assertFalse(self.output.exists())
            state = json.loads(Path(f"{self.output}.parts", "state.json").read_text(encoding="utf-8"))
            self.assertEqual(sum(b - a for a, b in state["done"]), 4 * 65536)
            m.download(server.url(), self.output)
        self.assertEqual(self.output.read_bytes(), payload)
        self.assert_clean()

    def test_definitive_failure_leaves_no_orphan(self):
        with LocalFileServer(data=make_payload(2 * MIB)) as server, manager() as m:
            with self.assertRaises(requests.HTTPError):
                m.download(server.url("/missing"), self.output)
        self.assert_clean()

    def test_discard_partial(self):
        with LocalFileServer(data=make_payload(3 * MIB), cut_after=100_000, cuts=999) as server:
            with manager(keep_partial=False) as m:
                m.retries = 0
                with self.assertRaises((requests.RequestException, DownloadError)):
                    m.download(server.url(), self.output)
        self.assert_clean()

    def test_wrong_hash_keeps_the_previous_file(self):
        self.output.write_bytes(b"version precedente")
        with LocalFileServer(data=make_payload(2 * MIB)) as server, manager() as m:
            with self.assertRaises(IntegrityError):
                m.download(server.url(), self.output, expected_sha256="0" * 64)
        self.assertEqual(self.output.read_bytes(), b"version precedente")
        self.assert_clean()

    def test_keyboard_interrupt_saves_progress_then_resumes(self):
        payload = make_payload(4 * MIB)
        with LocalFileServer(data=payload, rate=MIB) as server, manager() as m:
            real_wait = threading.Event.wait
            main = threading.current_thread()
            started = time.monotonic()

            def wait(event, timeout=None):
                if threading.current_thread() is main and time.monotonic() - started > 0.6 and timeout == 0.05:
                    raise KeyboardInterrupt
                return real_wait(event, timeout)

            with patch.object(threading.Event, "wait", wait), self.assertRaises(KeyboardInterrupt):
                m.download(server.url(), self.output)
            self.assertFalse(self.output.exists())
            server.state.rate = None
            before = server.state.bytes_sent
            m.download(server.url(), self.output)
            self.assertLess(server.state.bytes_sent - before, len(payload))
        self.assertEqual(self.output.read_bytes(), payload)
        self.assert_clean()

    def test_untrusted_certificate_is_not_retried(self):
        error = requests.exceptions.SSLError("CERTIFICATE_VERIFY_FAILED")
        with manager() as m, patch.object(m, "request", side_effect=error) as request:
            with self.assertRaises(requests.exceptions.SSLError):
                m.download("https://exemple.invalid/f", self.output)
            # HEAD, sonde, puis un seul essai de téléchargement.
            self.assertEqual(request.call_count, 3)


class VariantTests(TempDirCase):
    def test_forced_compression_is_decoded_in_one_stream(self):
        import gzip

        payload = make_payload(200_000)
        with LocalFileServer(data=gzip.compress(payload), content_encoding="gzip") as server, manager() as m:
            m.download(server.url(), self.output)
        self.assertEqual(self.output.read_bytes(), payload)

    def test_large_segments_and_hash(self):
        payload = make_payload(40 * MIB)
        with LocalFileServer(data=payload) as server, manager("auto", None) as m:
            m.download(server.url(), self.output, expected_sha256=hashlib.sha256(payload).hexdigest())
            self.assertLess(server.state.range_requests, 40)
        self.assertEqual(self.output.stat().st_size, len(payload))

    def test_directory_output_uses_url_name(self):
        with LocalFileServer(data=b"abc") as server, manager() as m:
            self.assertEqual(m.download(server.url("/mon%20fichier.iso?x=1"), self.tmp), self.tmp / "mon fichier.iso")

    def test_rate_limit(self):
        with LocalFileServer(data=make_payload(MIB // 2)) as server, manager(limit=MIB) as m:
            started = time.monotonic()
            m.download(server.url(), self.output)
            self.assertGreaterEqual(time.monotonic() - started, 0.35)

    def test_events_and_source_address(self):
        events = []
        with LocalFileServer(data=make_payload(2 * MIB)) as server:
            with manager(on_event=events.append, source="127.0.0.1") as m:
                m.download(server.url(), self.output)
        self.assertEqual(events[-1]["event"], "done")
        self.assertIn({"progress"}, [{e["event"]} for e in events])


class RefusalTests(TempDirCase):
    def test_connections_that_work_survive_a_429(self):
        # Le serveur accepte 4 connexions sur 8 : les 4 acceptées continuent.
        payload = make_payload(6 * MIB)
        with (
            LocalFileServer(data=payload, rate=MIB, max_parallel=4, fail_status=429, retry_after=None) as server,
            manager("performance", None) as m,
        ):
            m.download(server.url(), self.output)
            state = server.state
            # Aucun octet n'est redemandé, au tampon réseau près.
            self.assertLess(state.bytes_sent, len(payload) * 1.1)
            self.assertLess(m.metrics.snapshot()["retries"], 5)
        self.assertEqual(self.output.read_bytes(), payload)


class DurabilityTests(TempDirCase):
    def test_state_is_written_after_its_data_is_on_disk(self):
        # Coupure de courant : l'état ne doit jamais promettre des octets
        # restés dans la mémoire du système.
        events = []
        real_flush, real_write = transfer.flush, transfer.write_json

        def flush(path):
            events.append("flush")
            real_flush(path)

        def write_json(path, payload):
            if path.name == "state.json":
                events.append("state")
            real_write(path, payload)

        payload = make_payload(3 * MIB)
        with (
            LocalFileServer(data=payload, rate=MIB // 2) as server,
            patch.object(transfer, "flush", flush),
            patch.object(transfer, "write_json", write_json),
            patch.object(transfer, "STATE_SAVE_INTERVAL", 0.1),
            manager("performance", 4) as m,
        ):
            m.download(server.url(), self.output)
        self.assertEqual(self.output.read_bytes(), payload)
        self.assertGreater(events.count("state"), 2)
        self.assertEqual(events, ["flush", "state"] * events.count("state"))


if __name__ == "__main__":
    unittest.main()
