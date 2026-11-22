"""Hace importable `fabricas` (datos de prueba compartidos) desde unit/ e integration/."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
