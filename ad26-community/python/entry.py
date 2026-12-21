"""Isolated Python bootstrap: import only the adjacent AD26 implementation."""
from pathlib import Path
import runpy
import sys

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root))
runpy.run_path(str(root / 'serve.py'), run_name='__main__')
