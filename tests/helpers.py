import tempfile
import unittest
from pathlib import Path

from fastnet.download.manager import DownloadManager

MIB = 1024 * 1024


def make_payload(size, seed=0):
    pattern = bytes((i * 7 + seed) % 256 for i in range(251))
    return (pattern * (size // len(pattern) + 1))[:size]


def manager(mode="performance", connections=4, **options):
    result = DownloadManager(mode, connections, verbose=False, **options)
    result.retry_base_delay = 0.01
    return result


class TempDirCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.output = self.tmp / "sortie.bin"

    def assert_clean(self):
        """Aucun fichier temporaire à côté de la sortie."""
        self.assertEqual([p.name for p in self.tmp.iterdir() if p != self.output], [])
