#!/usr/bin/env python3
"""Compatibilité : le banc de mesure est dans scripts/benchmark.py."""

import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parent / "scripts" / "benchmark.py"), run_name="__main__")
