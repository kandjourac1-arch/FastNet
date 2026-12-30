#!/usr/bin/env python3
"""Installe le wheel dans un environnement neuf et s'en sert vraiment.

python scripts/smoke_test.py dist
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.http_server import LocalFileServer  # noqa: E402

SIZE = 12 * 1024 * 1024


def main():
    wheel = next(Path(sys.argv[1]).resolve().glob("*.whl"))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        tmp = Path(directory)
        venv.create(tmp / "venv", with_pip=True)
        scripts = tmp / "venv" / ("Scripts" if os.name == "nt" else "bin")
        environment = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        environment.update(FASTNET_STATE_DIR=str(tmp / "state"), PYTHONIOENCODING="utf-8")
        subprocess.run([scripts / "python", "-m", "pip", "install", "-q", str(wheel)], check=True, env=environment)

        def fastnet(*arguments, codes=(0,)):
            command = [scripts / "fastnet", *map(str, arguments)]
            done = subprocess.run(command, capture_output=True, encoding="utf-8", env=environment, cwd=tmp, timeout=120)
            if done.returncode not in codes:
                raise SystemExit(f"{arguments[0]} : code {done.returncode}\n{done.stdout}\n{done.stderr}")
            return done.stdout

        print("version    ", fastnet("--version").strip())
        # Hors ligne (1) ou sans câble (5), la commande doit rester utilisable.
        report = json.loads(fastnet("diagnose", "--json", codes=(0, 1, 5)))
        print("diagnose   ", report["schema"])
        report = json.loads(fastnet("ethernet", "--json", codes=(0, 1, 5)))
        print("ethernet   ", report["schema"])

        payload = os.urandom(SIZE)
        digest = hashlib.sha256(payload).hexdigest()
        with LocalFileServer(data=payload) as server:
            fastnet("download", server.url(), "complet.bin", "--sha256", digest)
        print("download    12 Mio, SHA-256 vérifié")

        with LocalFileServer(data=payload, rate=1024 * 1024) as server:
            output = tmp / "reprise.bin"
            command = [scripts / "fastnet", "download", server.url(), output, "--connections", "4"]
            process = subprocess.Popen(command, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            state = tmp / "reprise.bin.parts" / "state.json"
            deadline = time.monotonic() + 30
            while not state.exists() and time.monotonic() < deadline and process.poll() is None:
                time.sleep(0.05)
            # Arrêt brutal, comme une coupure de courant pour le programme.
            if os.name == "nt":
                # fastnet.exe lance un second processus Python.
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
            else:
                process.kill()
            process.wait(10)
            if output.exists() or not state.exists():
                raise SystemExit("L'interruption n'a pas eu lieu en cours de transfert.")
            kept = sum(end - start for start, end in json.loads(state.read_text(encoding="utf-8"))["done"])
            server.state.bytes_sent = 0
            fastnet("download", server.url(), output, "--connections", "4", "--sha256", digest)
            sent = server.state.bytes_sent
            if not kept or sent > SIZE - kept + 1024 * 1024:
                raise SystemExit(f"Reprise inefficace : {kept} octets gardés, {sent} renvoyés.")
        print(f"reprise     {kept / 1048576:.1f} Mio gardés après arrêt brutal, {sent / 1048576:.1f} Mio renvoyés")
    return 0


if __name__ == "__main__":
    sys.exit(main())
