"""Serveur HTTP local de test / benchmark.

Il reproduit un serveur qui limite le débit *par connexion* (le cas
typique où un seul flux TCP n'exploite pas toute la bande passante
disponible), ainsi que plusieurs comportements défectueux de serveurs
réels : Range ignoré, HEAD refusé, 503 passagers, Content-Range faux...
"""

import re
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
        self.send_header("ETag", self.state.etag)
        self.send_header("Accept-Ranges", "bytes" if self.state.support_ranges else "none")

    def do_HEAD(self):

        state = self.state

        if self.path.startswith("/missing"):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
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

        if state.redirect and self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/file")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if self.path.startswith("/flaky") and state.fail_first > 0:
            with state.lock:
                state.fail_first -= 1
            self.send_response(503)
            self.send_header("Retry-After", "0")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        data = state.data
        total = len(data)
        range_header = self.headers.get("Range")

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

        state.next_get()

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
            payload = data[served_start:end + 1]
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

        step = 64 * 1024
        started = time.monotonic()
        sent = 0

        for offset in range(0, len(payload), step):

            block = payload[offset:offset + step]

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
    # Petit serveur manuel / sous-processus de benchmark :
    # python tests/http_server.py [octets] [débit_octets_par_seconde] [port]
    import sys

    size = int(sys.argv[1]) if len(sys.argv) > 1 else 8 * 1024 * 1024
    rate = int(sys.argv[2]) if len(sys.argv) > 2 else 2 * 1024 * 1024
    port = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    payload = (bytes(range(256)) * (size // 256 + 1))[:size]
    server = LocalFileServer(data=payload, rate=rate, port=port)
    with server:
        print(f"READY {server.url('/file')}", flush=True)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
