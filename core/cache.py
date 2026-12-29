from pathlib import Path
import hashlib
import json
import os
import threading


class Cache:

    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def key(self, value):
        return hashlib.sha256(
            str(value).encode("utf-8")
        ).hexdigest()

    def path(self, key):
        return self.directory / f"{key}.json"

    def save(self, key, data):
        # Écriture atomique : un arrêt brutal pendant l'écriture ne
        # laisse plus un fichier JSON tronqué/corrompu.
        path = self.path(key)
        temporary = path.with_name(
            f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
        )
        try:
            temporary.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def load(self, key):

        path = self.path(key)

        if not path.exists():
            return None

        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
