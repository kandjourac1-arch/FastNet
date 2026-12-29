"""Serveur HTTP local de test / benchmark.

Il reproduit un serveur qui limite le débit *par connexion* (le cas
typique où un seul flux TCP n'exploite pas toute la bande passante
disponible), ainsi que plusieurs comportements défectueux de serveurs
réels : Range ignoré, HEAD refusé, 503 passagers, Content-Range faux...
"""

import json
import random
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RANGE_RE = re.compile(r"bytes=(\d+)-(\d*)$")


class ServerState:
    def __init__(
        self,
        data=b"",
        rate=None,
        etag='"fastnet-v1"',
        support_ranges=True,
        head_status=200,
        fail_first=0,
        wrong_range_start=False,
        redirect=False,
        max_range_length=None,
        global_rate=None,
        latency=0.0,
        jitter=0.0,
        fail_status=503,
        retry_after="0",
        cut_after=None,
        cuts=0,
        swap_after=None,
        swap_data=None,
        swap_etag='"fastnet-v2"',
        last_modified=None,
        content_encoding=None,
        max_parallel=None,
        redirect_to=None,
    ):
        self.data = data
        self.rate = rate
        self.etag = etag
        self.support_ranges = support_ranges
        self.head_status = head_status
        self.fail_first = fail_first
        # Si vrai, la PREMIÈRE réponse 206 dont le début > 0 décale le
        # Content-Range (et les octets) d'un cran : simule une réponse
        # de reprise incohérente.
        self.wrong_range_left = 1 if wrong_range_start else 0
        self.redirect = redirect
        self.max_range_length = max_range_length
        # Plafond partagé par toutes les connexions (ligne saturée).
        self.global_rate = global_rate
        self.global_next = 0.0
        # Délai avant le premier octet : latence fixe + gigue uniforme.
        self.latency = latency
        self.jitter = jitter
        self.fail_status = fail_status
        self.retry_after = retry_after
        # Coupe brutalement les `cuts` premières réponses après N octets.
        self.cut_after = cut_after
        self.cuts = cuts
        # Le fichier change de contenu après N requêtes GET.
        self.swap_after = swap_after
        self.swap_data = swap_data
        self.swap_etag = swap_etag
        self.last_modified = last_modified
        self.content_encoding = content_encoding
        # Au-delà de ce nombre de requêtes simultanées : fail_status.
        self.max_parallel = max_parallel
        self.redirect_to = redirect_to
        self.rejected = 0
        self.seen_headers = []

        self.lock = threading.Lock()
        self.requests = 0
        self.get_requests = 0
        self.head_requests = 0
        self.range_requests = 0
        self.active = 0
        self.max_active = 0
        self.bytes_sent = 0

    def next_get(self):
        with self.lock:
            self.requests += 1
            self.get_requests += 1
            if self.swap_after is not None and self.get_requests > self.swap_after:
                self.data, self.etag, self.swap_after = self.swap_data, self.swap_etag, None
            return self.get_requests


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    @property
    def state(self):
        return self.server.state

    def _common_headers(self, length):
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(length))
        if self.state.etag:
            self.send_header("ETag", self.state.etag)
        if self.state.last_modified:
            self.send_header("Last-Modified", self.state.last_modified)
        if self.state.content_encoding:
            self.send_header("Content-Encoding", self.state.content_encoding)
        self.send_header("Accept-Ranges", "bytes" if self.state.support_ranges else "none")

    def _special(self):
        """Redirections particulières ; vrai si la réponse est déjà envoyée."""
        with self.state.lock:
            self.state.seen_headers.append((self.command, self.path, dict(self.headers)))
        target = {"/loop": "/loop", "/away": self.state.redirect_to}.get(self.path)
        if target is None:
            return False
        self.send_response(302)
        self.send_header("Location", target)
        self.send_header("Content-Length", "0")
        self.end_headers()
        return True

    def _refuse(self):
        self.send_response(self.state.fail_status)
        if self.state.retry_after is not None:
            self.send_header("Retry-After", self.state.retry_after)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):

        state = self.state

        if self.path.startswith("/missing"):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if self._special():
            return

        if state.redirect and self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/file")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        with state.lock:
            state.head_requests += 1

        if state.head_status != 200:
            self.send_response(state.head_status)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        self.send_response(200)
        self._common_headers(len(state.data))
        self.end_headers()

    def do_GET(self):

        state = self.state

        if self.path.startswith("/missing"):
            with state.lock:
                state.get_requests += 1
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if self._special():
            return

        if state.redirect and self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/file")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if self.path.startswith("/flaky") and state.fail_first > 0:
            with state.lock:
                state.fail_first -= 1
            self._refuse()
            return

        if state.latency or state.jitter:
            time.sleep(state.latency + random.uniform(0, state.jitter))

        with state.lock:
            refuse = state.max_parallel is not None and state.active >= state.max_parallel
            state.rejected += refuse
        if refuse:
            self._refuse()
            return

        state.next_get()
        data = state.data
        total = len(data)
        range_header = self.headers.get("Range")
        condition = self.headers.get("If-Range")
        if condition and condition not in (state.etag, state.last_modified):
            range_header = None

        start, end = 0, total - 1
        partial = False

        if range_header and state.support_ranges:
            with state.lock:
                state.range_requests += 1
            match = RANGE_RE.match(range_header.strip())
            if not match:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{total}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            start = int(match.group(1))
            end = int(match.group(2)) if match.group(2) else total - 1
            if start >= total or start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{total}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            end = min(end, total - 1)
            if state.max_range_length:
                end = min(end, start + state.max_range_length - 1)
            partial = True

        if partial:
            self.send_response(206)
            served_start = start
            if start > 0 and state.wrong_range_left > 0:
                with state.lock:
                    shifted = state.wrong_range_left > 0
                    if shifted:
                        state.wrong_range_left -= 1
                if shifted:
                    served_start = start - 1
            payload = data[served_start : end + 1]
            self.send_header(
                "Content-Range",
                f"bytes {served_start}-{end}/{total}",
            )
            self._common_headers(len(payload))
            self.end_headers()
        else:
            self.send_response(200)
            self._common_headers(total)
            self.end_headers()
            payload = data

        with state.lock:
            state.active += 1
            state.max_active = max(state.max_active, state.active)

        try:
            self._send_throttled(payload, state.rate)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            with state.lock:
                state.active -= 1

    def _send_throttled(self, payload, rate):

        state = self.state
        step = 64 * 1024
        with state.lock:
            cut = state.cut_after if state.cuts > 0 else None
            state.cuts -= cut is not None
        started = time.monotonic()
        sent = 0

        for offset in range(0, len(payload), step):
            block = payload[offset : offset + step]

            if cut is not None and sent + len(block) > cut:
                self.wfile.write(block[: cut - sent])
                self.wfile.flush()
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return

            if state.global_rate:
                with state.lock:
                    now = time.monotonic()
                    # Un réveil tardif (15 ms sous Windows) est rattrapé, sinon
                    # la ligne simulée serait plus lente avec un seul flux.
                    state.global_next = max(now - 0.25, state.global_next) + len(block) / state.global_rate
                    delay = state.global_next - now
                if delay > 0:
                    time.sleep(delay)

            if rate:
                target = started + (sent + len(block)) / rate
                delay = target - time.monotonic()
                if delay > 0:
                    time.sleep(delay)

            self.wfile.write(block)
            self.wfile.flush()
            sent += len(block)

            with self.state.lock:
                self.state.bytes_sent += len(block)


class QuietThreadingHTTPServer(ThreadingHTTPServer):
    """Serveur de test qui ignore les déconnexions keep-alive normales."""

    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        import sys

        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


class LocalFileServer:
    def __init__(self, state=None, port=0, **kwargs):
        self.state = state if state is not None else ServerState(**kwargs)
        self.httpd = QuietThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.httpd.state = self.state
        self.thread = threading.Thread(
            target=self.httpd.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )

    @property
    def base_url(self):
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}"

    def url(self, path="/file"):
        return self.base_url + path

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


if __name__ == "__main__":
    # Serveur en sous-processus (benchmarks, essais manuels) :
    # python tests/http_server.py 8388608 '{"rate": 2097152}'
    # Affiche l'URL, puis les compteurs en JSON quand l'entrée standard se ferme.
    import sys

    size = int(sys.argv[1]) if len(sys.argv) > 1 else 8 * 1024 * 1024
    options = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    payload = (bytes(range(256)) * (size // 256 + 1))[:size]
    with LocalFileServer(data=payload, **options) as server:
        print(f"READY {server.url('/file')}", flush=True)
        for _ in sys.stdin:
            counters = ("get_requests", "head_requests", "bytes_sent", "max_active", "rejected")
            print(json.dumps({name: getattr(server.state, name) for name in counters}), flush=True)
            for name in counters:
                setattr(server.state, name, 0)
