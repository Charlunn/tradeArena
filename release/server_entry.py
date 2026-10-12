"""Explicit package-root bootstrap, including embedded Python isolated mode."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Keep the live server registered under its canonical module identity.
# World routes resolve this module to share ROOMS, locks and management state.
from arena.server import main

if __name__ == '__main__':
    main()
