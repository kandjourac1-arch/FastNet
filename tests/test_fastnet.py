import contextlib
import hashlib
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from fastnet import cli, daemon
from fastnet.config import CONNECT_TIMEOUT
from fastnet.core.autopilot import AutoPilot
from fastnet.core.cache import Cache
from fastnet.core.console import clear_screen
from fastnet.core.engine import FastNetEngine
from fastnet.core.failure import FailureEngine
from fastnet.core.health import HealthEngine
from fastnet.core.metrics import Metrics
from fastnet.core.network import NetworkEngine
from fastnet.download.manager import (
    DownloadError,
    DownloadManager,
    IntegrityError,
)
from fastnet.download.plan import SegmentPlan
from fastnet.download.transfer import url_key
from fastnet.download.verifier import sha256_file
from fastnet.mobile import battery as mobile_battery
from fastnet.mobile import connectivity as mobile_connectivity
from tests.http_server import LocalFileServer


def make_payload(size):
    pattern = bytes(range(256))
    return (pattern * (size // len(pattern) + 1))[:size]


class FakeConnection:
    def __init__(self):
        self.entered = False
        self.exited = False

    def __enter__(self):
        self.entered = True
        return self

    def __exit__(self, *exc):
        self.exited = True
        return False


class NetworkEngineTests(unittest.TestCase):
    def test_internet_available_closes_socket_and_falls_back(self):
        fake = FakeConnection()
        engine = NetworkEngine(tcp_targets=(("a", 1), ("b", 2)))

        with patch(
            "fastnet.core.network.socket.create_connection",
            side_effect=[OSError("down"), fake],
        ) as create:
            self.assertTrue(engine.internet_available())

        self.assertEqual(create.call_count, 2)
        self.assertTrue(fake.entered)
        self.assertTrue(fake.exited)
        engine.close()

    def test_internet_available_false_when_all_targets_fail(self):
        engine = NetworkEngine(tcp_targets=(("a", 1), ("b", 2)))
        with patch(
            "fastnet.core.network.socket.create_connection",
            side_effect=OSError("down"),
        ):
            self.assertFalse(engine.internet_available())
        engine.close()

    def test_ping_tries_fallback_host_and_closes_response(self):
        engine = NetworkEngine(hosts=("http://a", "http://b"), timeout=1)
        response = MagicMock()
        response.close = MagicMock()

        engine.session.head = MagicMock(side_effect=[requests.ConnectionError("boom"), response])

        value = engine.ping()

        self.assertIsInstance(value, float)
        self.assertEqual(engine.session.head.call_count, 2)
        response.close.assert_called_once()
        engine.close()

    def test_measure_http_samples(self):
        engine = NetworkEngine(samples=3)
        engine._warmed_up = True
        values = [100.0, 120.0, 110.0]

        with patch.object(engine, "ping", side_effect=values), patch("fastnet.core.network.time.sleep"):
            result = engine.measure()

        self.assertTrue(result["online"])
        self.assertEqual(result["latency"], 110.0)
        self.assertEqual(result["jitter"], 15.0)
        self.assertEqual(result["packet_loss"], 0.0)
        self.assertEqual(result["probe"], "http")
        engine.close()

    def test_measure_partial_packet_loss(self):
        engine = NetworkEngine(samples=3)
        engine._warmed_up = True

        with patch.object(engine, "ping", side_effect=[100.0, None, 100.0]), patch("fastnet.core.network.time.sleep"):
            result = engine.measure()

        self.assertTrue(result["online"])
        self.assertEqual(result["latency"], 100.0)
        self.assertAlmostEqual(result["packet_loss"], 33.3, places=1)
        engine.close()

    def test_measure_http_down_but_tcp_alive_is_not_offline(self):
        engine = NetworkEngine(samples=3)
        engine._warmed_up = True

        with (
            patch.object(engine, "ping", return_value=None),
            patch.object(engine, "_tcp_latency", side_effect=[30.0, 32.0, 28.0]),
            patch("fastnet.core.network.time.sleep"),
        ):
            result = engine.measure()

        self.assertTrue(result["online"])
        self.assertEqual(result["probe"], "tcp")
        self.assertEqual(result["latency"], 30.0)
        self.assertEqual(result["jitter"], 3.0)
        self.assertEqual(result["packet_loss"], 100.0)
        engine.close()

    def test_measure_offline(self):
        engine = NetworkEngine(samples=3)
        engine._warmed_up = True

        with (
            patch.object(engine, "ping", return_value=None),
            patch.object(engine, "_tcp_latency", return_value=None),
            patch("fastnet.core.network.time.sleep"),
        ):
            result = engine.measure()

        self.assertFalse(result["online"])
        self.assertIsNone(result["latency"])
        self.assertIsNone(result["jitter"])
        self.assertEqual(result["probe"], "none")
        self.assertEqual(result["optimization"], "offline")
        engine.close()


class HealthAutopilotTests(unittest.TestCase):
    def setUp(self):
        self.health = HealthEngine()
        self.autopilot = AutoPilot()

    def test_offline(self):
        result = self.health.evaluate({"online": False})
        self.assertEqual(result, {"status": "offline", "score": 0})
        self.assertEqual(self.autopilot.choose_mode(result), "eco")

    def test_score_and_status_boundaries(self):
        cases = [
            ({"latency": 120, "jitter": 10}, 85, "excellent", "performance"),
            ({"latency": 200, "jitter": 40}, 75, "good", "balanced"),
            ({"latency": 400, "jitter": 50}, 55, "unstable", "eco"),
            ({"latency": 600, "jitter": 0}, 40, "unstable", "eco"),
            ({"latency": 900, "jitter": 300, "packet_loss": 50}, 0, "poor", "eco"),
            ({"latency": 20, "jitter": 5}, 100, "excellent", "performance"),
        ]

        for values, score, status, mode in cases:
            network = {"online": True, **values}
            health = self.health.evaluate(network)
            self.assertEqual(health["score"], score, values)
            self.assertEqual(health["status"], status, values)
            self.assertEqual(self.autopilot.choose_mode(health), mode, values)

    def test_packet_loss_and_missing_latency(self):
        health = self.health.evaluate({"online": True, "latency": 20, "jitter": 5, "packet_loss": 20})
        self.assertEqual(health["score"], 75)
        self.assertEqual(health["status"], "good")

        health = self.health.evaluate({"online": True, "latency": None})
        self.assertEqual(health["score"], 40)
        self.assertEqual(health["status"], "unstable")

    def test_autopilot_legacy_score_only(self):
        self.assertEqual(self.autopilot.choose_mode({"score": 90}), "performance")
        self.assertEqual(self.autopilot.choose_mode({"score": 70}), "balanced")
        self.assertEqual(self.autopilot.choose_mode({"score": 10}), "eco")

    def test_daemon_adaptation_matches_status(self):
        base = {"network": {"online": True}, "mode": "performance"}
        expected = {
            "excellent": "PERFORMANCE",
            "good": "EQUILIBRAGE",
            "unstable": "PROTECTION",
            "poor": "PROTECTION",
        }
        for status, action in expected.items():
            result = {**base, "health": {"status": status, "score": 50}}
            self.assertEqual(daemon.adaptation(result)[0], action)
        offline = {
            "network": {"online": False},
            "health": {"status": "offline", "score": 0},
            "mode": "eco",
        }
        self.assertEqual(daemon.adaptation(offline)[0], "RESEAU COUPE")

    def test_engine_injects_dependencies_and_closes(self):
        network = MagicMock()
        network.measure.return_value = {"online": True, "latency": 20, "jitter": 5}
        with FastNetEngine(network=network) as engine:
            result = engine.diagnose()
        self.assertEqual(result["mode"], "performance")
        network.close.assert_called_once()


class UtilitiesTests(unittest.TestCase):
    def test_failure_engine_rejects_zero_retries(self):
        with self.assertRaises(ValueError):
            FailureEngine().retry(lambda: 1, retries=0)

    def test_failure_engine_retries_and_backoff(self):
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise RuntimeError("pas prêt")
            return "ok"

        with patch("fastnet.core.failure.time.sleep") as sleep:
            self.assertEqual(FailureEngine().retry(flaky, retries=3, delay=1), "ok")

        self.assertEqual(calls["n"], 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2])

    def test_failure_engine_raises_last_error(self):
        def always():
            raise ValueError("toujours")

        with patch("fastnet.core.failure.time.sleep"):
            with self.assertRaises(ValueError):
                FailureEngine().retry(always, retries=2)

    def test_cache_atomic_save_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Cache(tmp)
            key = cache.key("https://example.com/fichier")
            cache.save(key, {"url": "https://example.com/fichier", "nom": "été"})
            self.assertEqual(
                cache.load(key),
                {"url": "https://example.com/fichier", "nom": "été"},
            )
            leftovers = [p.name for p in Path(tmp).iterdir() if p.name.endswith(".tmp")]
            self.assertEqual(leftovers, [])

            cache.path(key).write_text("{corrompu", encoding="utf-8")
            self.assertIsNone(cache.load(key))
            self.assertIsNone(cache.load("inconnu"))

    def test_metrics(self):
        metrics = Metrics()
        metrics.add_download(1000)
        metrics.error()
        metrics.retry()
        snapshot = metrics.snapshot()
        self.assertEqual(snapshot["downloaded"], 1000)
        self.assertEqual(snapshot["errors"], 1)
        self.assertEqual(snapshot["retries"], 1)
        self.assertGreater(snapshot["average_speed"], 0)

    def test_clear_screen_does_nothing_when_redirected(self):
        with patch("fastnet.core.console.sys.stdout", io.StringIO()), patch("fastnet.core.console.os.system") as system:
            clear_screen()
        system.assert_not_called()

    def test_mobile_helpers_handle_missing_api_and_failures(self):
        failed = MagicMock(returncode=1, stdout="")
        success = MagicMock(returncode=0, stdout='{"percentage": 80}\n')

        with patch.object(mobile_battery.subprocess, "run", return_value=failed):
            self.assertEqual(mobile_battery.battery(), "Termux:API non disponible")
        with patch.object(mobile_battery.subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(mobile_battery.battery(), "Termux:API non disponible")
        with patch.object(mobile_battery.subprocess, "run", return_value=success):
            self.assertEqual(mobile_battery.battery(), '{"percentage": 80}')

        with patch.object(mobile_connectivity.subprocess, "run", return_value=failed):
            self.assertEqual(
                mobile_connectivity.get_mobile_network(),
                "Termux:API non disponible",
            )
        with patch.object(
            mobile_connectivity.subprocess,
            "run",
            side_effect=__import__("subprocess").TimeoutExpired("x", 5),
        ):
            self.assertEqual(
                mobile_connectivity.get_mobile_network(),
                "Termux:API non disponible",
            )
        with patch.object(mobile_connectivity.subprocess, "run", return_value=success):
            self.assertEqual(
                mobile_connectivity.get_mobile_network(),
                '{"percentage": 80}',
            )


class DownloadManagerUnitTests(unittest.TestCase):
    def test_connections_validation(self):
        for invalid in (0, -1, 33, True, "4", 2.5):
            with self.assertRaises(ValueError, msg=repr(invalid)):
                DownloadManager("performance", invalid)

        self.assertEqual(DownloadManager("performance", 1).workers, 1)
        self.assertEqual(DownloadManager("performance", 32).workers, 32)
        self.assertEqual(DownloadManager("eco").workers, 2)
        self.assertEqual(DownloadManager("inconnu").mode, "balanced")

    def test_read_timeouts_tolerate_slow_networks(self):
        # La connexion réelle mesurée (4G Orange Guinée) a des RTT de
        # 0,5 à 2,6 s : un délai de lecture de 10 s provoquait des
        # reprises répétées. Tous les modes doivent tolérer >= 30 s.
        for mode in ("eco", "balanced", "performance"):
            with DownloadManager(mode, verbose=False) as manager:
                connect, read = manager._timeout()
                self.assertEqual(connect, CONNECT_TIMEOUT)
                self.assertGreaterEqual(read, 30)

    def test_choose_chunk_size_and_segments(self):
        self.assertIsNone(DownloadManager.choose_chunk_size(None))
        self.assertIsNone(DownloadManager.choose_chunk_size(100))
        self.assertIsNone(DownloadManager.choose_chunk_size(1024 * 1024 - 1))
        self.assertEqual(DownloadManager.choose_chunk_size(1024 * 1024), 256 * 1024)
        self.assertEqual(DownloadManager.choose_chunk_size(8 * 1024 * 1024), 256 * 1024)
        self.assertEqual(DownloadManager.choose_chunk_size(64 * 1024 * 1024), 1024 * 1024)
        self.assertEqual(DownloadManager.choose_chunk_size(300 * 1024 * 1024), 4 * 1024 * 1024)
        self.assertEqual(DownloadManager.choose_chunk_size(2 * 1024**3), 8 * 1024 * 1024)

        huge = 100 * 1024**3
        chunk = DownloadManager.choose_chunk_size(huge)
        self.assertLessEqual((huge + chunk - 1) // chunk, 4096)

        perf = DownloadManager("performance")
        self.assertEqual(perf.choose_segments(500 * 1024), 1)
        self.assertEqual(perf.choose_segments(1024 * 1024), 4)
        self.assertEqual(perf.choose_segments(8 * 1024 * 1024), 8)
        forced = DownloadManager("performance", 3)
        self.assertEqual(forced.choose_segments(8 * 1024 * 1024), 3)
        self.assertEqual(DownloadManager("eco").choose_segments(8 * 1024 * 1024), 2)


class DownloadManagerIntegrationTests(unittest.TestCase):
    def setUp(self):
        # Ces tests comptent les octets envoyés. Un vol de travail interrompt une
        # réponse et laisse des octets en vol, en nombre variable ; il est testé
        # à part, dans test_scheduler et test_protocol.
        steal = patch.object(SegmentPlan, "MIN_STEAL", 1 << 40)
        steal.start()
        self.addCleanup(steal.stop)

    def test_small_file_single_stream(self):
        payload = make_payload(300 * 1024)
        with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "petit.bin"
            with DownloadManager("performance", verbose=False) as manager:
                manager.download(server.url("/file"), output)
            self.assertTrue(manager._closed)
            self.assertEqual(output.read_bytes(), payload)
            self.assertEqual(server.state.range_requests, 0)
            self.assertEqual(server.state.get_requests, 1)

    def test_parallel_download_splits_and_assembles(self):
        payload = make_payload(3 * 1024 * 1024)
        with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "gros.bin"
            with DownloadManager("performance", 4, verbose=False) as manager:
                manager.download(server.url("/file"), output)
            self.assertEqual(output.read_bytes(), payload)
            # Au plus une requête par morceau ; elles grossissent avec le débit.
            self.assertGreaterEqual(server.state.range_requests, 4)
            self.assertLessEqual(server.state.range_requests, 12)
            self.assertEqual(server.state.bytes_sent, len(payload))
            self.assertFalse(Path(str(output) + ".parts").exists())

    def test_parallel_failure_degrades_to_fewer_connections(self):
        payload = make_payload(3 * 1024 * 1024)
        with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "degrade.bin"
            with DownloadManager("performance", 4, verbose=False) as manager:
                original = manager.download_parallel
                calls = []

                def flaky(url, output, size, workers, etag=None, last_modified=None):
                    calls.append(workers)
                    if workers > 1:
                        raise requests.ConnectionError("réseau saturé (simulation)")
                    return original(
                        url,
                        output,
                        size,
                        workers,
                        etag=etag,
                        last_modified=last_modified,
                    )

                manager.download_parallel = flaky
                manager.download(server.url("/file"), output)
            self.assertEqual(output.read_bytes(), payload)
            self.assertEqual(calls, [4, 2, 1])
            self.assertFalse(Path(str(output) + ".parts").exists())

    def test_parallel_failure_fallback_resumes_from_progress(self):
        payload = make_payload(3 * 1024 * 1024)
        with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "degrade-reprise.bin"
            chunk, _chunks = self._prepare_parallel_resume(server, output, payload)
            with DownloadManager("performance", 4, verbose=False) as manager:
                original = manager.download_parallel
                calls = []

                def flaky(url, output, size, workers, etag=None, last_modified=None):
                    calls.append(workers)
                    if workers > 2:
                        raise requests.ConnectionError("4 flux bloqués (simulation)")
                    return original(
                        url,
                        output,
                        size,
                        workers,
                        etag=etag,
                        last_modified=last_modified,
                    )

                manager.download_parallel = flaky
                manager.download(server.url("/file"), output)
            self.assertEqual(output.read_bytes(), payload)
            self.assertEqual(calls, [4, 2])
            # Les morceaux du premier essai sont réutilisés : seuls les
            # octets manquants sont redemandés.
            self.assertEqual(server.state.bytes_sent, len(payload) - chunk - 10000)
            self.assertFalse(Path(str(output) + ".parts").exists())

    def test_forced_single_connection_is_sequential(self):
        payload = make_payload(2 * 1024 * 1024)
        with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "seq.bin"
            with DownloadManager("performance", 1, verbose=False) as manager:
                manager.download(server.url("/file"), output)
            self.assertEqual(output.read_bytes(), payload)
            self.assertEqual(server.state.range_requests, 0)
            self.assertEqual(server.state.get_requests, 1)

    def test_redirect_and_head_405(self):
        payload = make_payload(2 * 1024 * 1024)

        with LocalFileServer(data=payload, redirect=True) as server, tempfile.TemporaryDirectory() as tmp:
            manager = DownloadManager("performance", 4, verbose=False)
            info = manager.get_file_info(server.url("/redirect"))
            self.assertTrue(info["url"].endswith("/file"))
            self.assertEqual(info["size"], len(payload))
            self.assertTrue(info["ranges"])
            output = Path(tmp) / "redir.bin"
            manager.download(server.url("/redirect"), output)
            self.assertEqual(output.read_bytes(), payload)
            manager.close()

        with LocalFileServer(data=payload, head_status=405) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "sanshead.bin"
            with DownloadManager("performance", 4, verbose=False) as manager:
                manager.download(server.url("/file"), output)
            self.assertEqual(output.read_bytes(), payload)
            self.assertEqual(server.state.head_requests, 1)

    def test_server_ignoring_range_falls_back_to_single_stream(self):
        payload = make_payload(2 * 1024 * 1024)
        with LocalFileServer(data=payload, support_ranges=False) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "norange.bin"
            with DownloadManager("performance", 4, verbose=False) as manager:
                manager.download(server.url("/file"), output)
            self.assertEqual(output.read_bytes(), payload)
            self.assertEqual(server.state.range_requests, 0)

    def test_range_refused_after_analysis_falls_back(self):
        payload = make_payload(2 * 1024 * 1024)
        with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
            manager = DownloadManager("performance", 4, verbose=False)
            info = manager.get_file_info(server.url("/file"))
            self.assertTrue(info["ranges"])
            server.state.support_ranges = False
            output = Path(tmp) / "fallback.bin"
            with patch.object(manager, "get_file_info", return_value=info):
                manager.download(server.url("/file"), output)
            self.assertEqual(output.read_bytes(), payload)
            self.assertFalse(Path(str(output) + ".parts").exists())
            manager.close()

    def test_retry_after_zero_is_honoured(self):
        payload = make_payload(100 * 1024)
        with LocalFileServer(data=payload, fail_first=2) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "flaky.bin"
            with DownloadManager("performance", verbose=False) as manager:
                manager.retry_base_delay = 5
                started = time.perf_counter()
                manager.download(server.url("/flaky"), output)
                elapsed = time.perf_counter() - started
                self.assertEqual(output.read_bytes(), payload)
                self.assertLess(elapsed, 2.0)
                self.assertEqual(manager.metrics.retries, 2)
                self.assertEqual(manager.metrics.errors, 2)

    def test_non_retryable_404_is_not_retried(self):
        with LocalFileServer(data=b"x") as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "absent.bin"
            with DownloadManager("performance", verbose=False) as manager:
                manager.retry_base_delay = 5
                started = time.perf_counter()
                with self.assertRaises(requests.HTTPError):
                    manager.download(server.url("/missing"), output)
                elapsed = time.perf_counter() - started
                self.assertLess(elapsed, 1.0)
                self.assertEqual(manager.metrics.errors, 0)
                self.assertEqual(server.state.get_requests, 2)
            self.assertFalse(output.exists())

    def test_empty_file(self):
        for head_status in (200, 405):
            with LocalFileServer(data=b"", head_status=head_status) as server, tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp) / "vide.bin"
                with DownloadManager("performance", 4, verbose=False) as manager:
                    manager.download(server.url("/file"), output)
                self.assertTrue(output.exists())
                self.assertEqual(output.stat().st_size, 0)

    @staticmethod
    def _single_meta(server, output, size):
        meta = {
            "version": 1,
            "url_sha256": url_key(server.url("/file")),
            "size": size,
            "etag": server.state.etag,
            "last_modified": None,
        }
        Path(f"{output}.part.json").write_text(json.dumps(meta), encoding="utf-8")

    def test_single_stream_resume(self):
        payload = make_payload(300 * 1024)
        with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "reprise.bin"
            part = Path(str(output) + ".part")
            part.write_bytes(payload[:100000])
            self._single_meta(server, output, len(payload))
            with DownloadManager("performance", verbose=False) as manager:
                manager.download(server.url("/file"), output)
            self.assertEqual(output.read_bytes(), payload)
            self.assertFalse(part.exists())
            self.assertEqual(server.state.bytes_sent, len(payload) - 100000)

    def test_single_stream_resume_incoherent_restarts(self):
        payload = make_payload(300 * 1024)
        with LocalFileServer(data=payload, wrong_range_start=True) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "reprise-fausse.bin"
            part = Path(str(output) + ".part")
            part.write_bytes(payload[:50000])
            self._single_meta(server, output, len(payload))
            with DownloadManager("performance", verbose=False) as manager:
                manager.retries = 1
                manager.retry_base_delay = 0.01
                manager.download(server.url("/file"), output)
                self.assertGreaterEqual(manager.metrics.retries, 1)
            self.assertEqual(output.read_bytes(), payload)

    def _prepare_parallel_resume(self, server, output, payload, etag=None, state=None):
        chunk = DownloadManager.choose_chunk_size(len(payload))
        chunks = len(payload) // chunk
        url = server.url("/file")
        parts = Path(str(output) + ".parts")
        parts.mkdir(parents=True)
        meta = {
            "version": 3,
            "url": url,
            "size": len(payload),
            "etag": etag if etag is not None else server.state.etag,
            "last_modified": None,
            "chunk_size": chunk,
            "chunks": chunks,
        }
        (parts / "meta.json").write_text(json.dumps(meta), encoding="utf-8")

        data = bytearray(len(payload))
        data[:chunk] = payload[:chunk]
        data[chunk : chunk + 10000] = payload[chunk : chunk + 10000]
        (parts / "data").write_bytes(bytes(data))

        progress = [chunk, 10000] + [0] * (chunks - 2)
        state_payload = state if state is not None else {"version": 1, "progress": progress}
        (parts / "state.json").write_text(json.dumps(state_payload), encoding="utf-8")
        return chunk, chunks

    def test_parallel_resume_reuses_completed_and_partial_chunks(self):
        payload = make_payload(3 * 1024 * 1024)
        with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "reprise-par.bin"
            chunk, chunks = self._prepare_parallel_resume(server, output, payload)
            with DownloadManager("performance", 4, verbose=False) as manager:
                manager.download(server.url("/file"), output)
            self.assertEqual(output.read_bytes(), payload)
            self.assertLessEqual(server.state.range_requests, chunks - 1)
            self.assertEqual(server.state.bytes_sent, len(payload) - chunk - 10000)
            self.assertFalse(Path(str(output) + ".parts").exists())

    def test_parallel_resume_ignores_parts_when_etag_changes(self):
        payload = make_payload(3 * 1024 * 1024)
        with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "reprise-etag.bin"
            self._prepare_parallel_resume(server, output, payload, etag='"ancien"')
            with DownloadManager("performance", 4, verbose=False) as manager:
                manager.download(server.url("/file"), output)
            self.assertEqual(output.read_bytes(), payload)
            self.assertEqual(server.state.bytes_sent, len(payload))

    def test_parallel_resume_ignores_corrupt_or_inconsistent_state(self):
        payload = make_payload(3 * 1024 * 1024)
        bad_states = [
            {"version": 1, "progress": "corrompu"},
            {"version": 1, "progress": [len(payload)]},
            {"version": 99, "progress": [0] * 12},
            {"version": 1, "progress": [-5] + [0] * 11},
        ]
        for bad_state in bad_states:
            with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp) / "etat-invalide.bin"
                self._prepare_parallel_resume(server, output, payload, state=bad_state)
                with DownloadManager("performance", 4, verbose=False) as manager:
                    manager.download(server.url("/file"), output)
                self.assertEqual(output.read_bytes(), payload)
                self.assertEqual(server.state.bytes_sent, len(payload))

    def test_parallel_resume_incoherent_range_recovers(self):
        payload = make_payload(3 * 1024 * 1024)
        with LocalFileServer(data=payload, wrong_range_start=True) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "reprise-par-fausse.bin"
            self._prepare_parallel_resume(server, output, payload)
            with DownloadManager("performance", 2, verbose=False) as manager:
                manager.retries = 0
                manager.download(server.url("/file"), output)
            self.assertEqual(output.read_bytes(), payload)

    def test_truncated_partial_responses_are_continued(self):
        payload = make_payload(1024 * 1024)
        with LocalFileServer(data=payload, max_range_length=64 * 1024) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "tronque.bin"
            with DownloadManager("performance", 4, verbose=False) as manager:
                manager.retries = 0
                manager.download(server.url("/file"), output)
                self.assertEqual(manager.metrics.retries, 0)
            self.assertEqual(output.read_bytes(), payload)
            # 4 morceaux de 256 Kio, servis par tranches de 64 Kio.
            self.assertEqual(server.state.range_requests, 16)

    def test_sha256_verification(self):
        payload = make_payload(1536 * 1024)
        digest = hashlib.sha256(payload).hexdigest()

        with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "verifie.bin"
            with DownloadManager("performance", 4, verbose=False) as manager:
                manager.download(server.url("/file"), output, expected_sha256=digest.upper())
            self.assertEqual(output.read_bytes(), payload)
            self.assertEqual(sha256_file(output), digest)

            output2 = Path(tmp) / "faux.bin"
            with DownloadManager("performance", 4, verbose=False) as manager:
                with self.assertRaises(IntegrityError):
                    manager.download(server.url("/file"), output2, expected_sha256="0" * 64)
            self.assertFalse(output2.exists())

    def test_insufficient_disk_space_is_detected(self):
        payload = make_payload(2 * 1024 * 1024)
        with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "disque.bin"
            with patch("fastnet.download.manager.disk_info", return_value={"free": 1024}):
                with DownloadManager("performance", verbose=False) as manager:
                    with self.assertRaises(DownloadError) as context:
                        manager.download(server.url("/file"), output)
            self.assertIn("Espace disque insuffisant", str(context.exception))
            self.assertEqual(server.state.get_requests, 0)
            self.assertFalse(output.exists())


class CommandLineTests(unittest.TestCase):
    def run_main(self, argv):
        output = io.StringIO()
        with (
            patch.object(cli.sys, "argv", argv),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(output),
        ):
            code = cli.main()
        return code, output.getvalue()

    def test_help_and_errors(self):
        code, text = self.run_main(["main.py"])
        self.assertEqual(code, 0)
        self.assertIn("Commandes", text)

        code, text = self.run_main(["main.py", "inconnue"])
        self.assertEqual(code, 2)
        self.assertIn("Commande inconnue", text)

        code, text = self.run_main(["main.py", "help"])
        self.assertEqual(code, 0)
        self.assertIn("daemon.py", text)

        code, text = self.run_main(["main.py", "download"])
        self.assertEqual(code, 2)

        code, text = self.run_main(["main.py", "download", "u", "f", "turbo"])
        self.assertEqual(code, 2)

        code, text = self.run_main(["main.py", "download", "u", "f", "--connections", "0"])
        self.assertEqual(code, 2)
        self.assertIn("--connections", text)

        code, text = self.run_main(["main.py", "download", "u", "f", "--connections", "33"])
        self.assertEqual(code, 2)

        code, text = self.run_main(["main.py", "download", "u", "f", "--connections"])
        self.assertEqual(code, 2)

        code, text = self.run_main(["main.py", "download", "u", "f", "--sha256", "abc"])
        self.assertEqual(code, 2)

        code, text = self.run_main(["main.py", "download", "u", "f", "--sha256"])
        self.assertEqual(code, 2)

    def test_download_command_with_options(self):
        payload = make_payload(2 * 1024 * 1024)
        digest = hashlib.sha256(payload).hexdigest()

        with LocalFileServer(data=payload) as server, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "cli.bin"
            code, text = self.run_main(
                [
                    "main.py",
                    "download",
                    server.url("/file"),
                    str(output),
                    "performance",
                    "--connections",
                    "2",
                    "--sha256",
                    digest,
                ]
            )
            self.assertEqual(code, 0, text)
            self.assertEqual(output.read_bytes(), payload)
            self.assertIn("Fichier enregistré", text)

            missing = Path(tmp) / "absent.bin"
            code, text = self.run_main(
                [
                    "main.py",
                    "download",
                    server.url("/missing"),
                    str(missing),
                    "performance",
                ]
            )
            self.assertEqual(code, 1)
            self.assertIn("ERREUR", text)
            self.assertFalse(missing.exists())

    def test_options_can_surround_mode(self):
        args = cli.build_parser("download").parse_intermixed_args(
            ["u", "f", "--connections", "4", "eco", "--sha256", "A" * 64]
        )
        self.assertEqual((args.connections, args.mode, args.sha256), (4, "eco", "a" * 64))


class DaemonTests(unittest.TestCase):
    class FakeEngine:
        def __init__(self, result):
            self.result = result
            self.calls = 0
            self.closed = False

        def diagnose(self):
            self.calls += 1
            return self.result

        def close(self):
            self.closed = True

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    def test_log_result_and_run_cycles(self):
        result = {
            "network": {
                "online": True,
                "latency": 120.0,
                "jitter": 10.0,
                "packet_loss": 0.0,
                "probe": "http",
                "optimization": "normal",
            },
            "health": {"status": "excellent", "score": 85},
            "mode": "performance",
        }
        fake = self.FakeEngine(result)

        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / "journal.jsonl"
            pid_file = Path(tmp) / "fastnet.pid"

            with (
                patch.object(daemon, "FastNetEngine", return_value=fake),
                patch.object(daemon, "LOG_FILE", log_file),
                patch.object(daemon, "PID_FILE", pid_file),
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                daemon.run(interval=0, cycles=2, screen=False, log=True, manage_pid=True)

            lines = log_file.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)
            entry = json.loads(lines[0])
            self.assertEqual(entry["mode"], "performance")
            self.assertEqual(entry["health"]["score"], 85)
            self.assertEqual(entry["network"]["latency"], 120.0)
            self.assertIn("time", entry)
            self.assertEqual(fake.calls, 2)
            self.assertTrue(fake.closed)
            self.assertFalse(pid_file.exists())
            self.assertIn("PERFORMANCE", output.getvalue())

    def test_pid_file_helpers(self):
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "fastnet.pid"
            daemon._write_pid(pid_file, 123)
            self.assertEqual(pid_file.read_text(encoding="utf-8"), "123")
            daemon._remove_pid(pid_file, 999)
            self.assertTrue(pid_file.exists())
            daemon._remove_pid(pid_file, 123)
            self.assertFalse(pid_file.exists())

    def test_bar_is_clamped(self):
        self.assertEqual(len(daemon.bar(150)), 20)
        self.assertEqual(daemon.bar(-10), "░" * 20)
        self.assertEqual(daemon.bar(100), "█" * 20)

    def test_parse_arguments(self):
        args = daemon.parse_arguments(["--interval", "2.5", "--once"])
        self.assertEqual(args.interval, 2.5)
        self.assertTrue(args.once)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                daemon.parse_arguments(["--interval", "-1"])


if __name__ == "__main__":
    unittest.main()
