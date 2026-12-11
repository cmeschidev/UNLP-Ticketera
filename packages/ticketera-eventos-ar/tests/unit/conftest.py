"""Permite importar `fabrica` desde los tests unitarios."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
