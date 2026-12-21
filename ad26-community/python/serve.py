"""Fixed AD26-only software entry. Never starts or selects an Altium process."""
import json
from pathlib import Path
import sys
import client
import runtime_config

root = Path(__file__).resolve().parent
if Path(sys.prefix).resolve() != (root / '.venv').resolve() or sys.prefix == sys.base_prefix:
    raise RuntimeError('Use the dedicated AD26 virtual environment')
profile, release = runtime_config.load()
client.stdio(profile)
