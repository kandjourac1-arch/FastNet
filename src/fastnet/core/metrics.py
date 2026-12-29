import threading
import time


class Metrics:
    """Compteurs de téléchargement, utilisables depuis plusieurs threads."""

    def __init__(self):
        self.start = time.perf_counter()
        self.downloaded = 0
        self.errors = 0
        self.retries = 0
        self._lock = threading.Lock()

    def add_download(self, amount):
        with self._lock:
            self.downloaded += amount

    def error(self):
        with self._lock:
            self.errors += 1

    def retry(self):
        with self._lock:
            self.retries += 1

    def snapshot(self):
        elapsed = max(time.perf_counter() - self.start, 0.001)

        with self._lock:
            downloaded = self.downloaded
            errors = self.errors
            retries = self.retries

        return {
            "uptime": round(elapsed, 2),
            "downloaded": downloaded,
            "errors": errors,
            "retries": retries,
            "average_speed": round(downloaded / elapsed, 2),
        }
