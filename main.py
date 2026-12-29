#!/usr/bin/env python3
"""Compatibilité : « python main.py » équivaut à « fastnet »."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from fastnet.cli import main

if __name__ == "__main__":
    sys.exit(main())
