"""Explicit package-root bootstrap, including embedded Python isolated mode."""
from pathlib import Path
import runpy
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
runpy.run_module('arena.server', run_name='__main__')
