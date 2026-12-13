"""Tests des reinen Kerns: `contract_core` wird ohne das Paket `energy_contracts` (und damit ohne Home Assistant)
importiert. Aufruf: `python3 -m unittest discover -s tests -t .`
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "custom_components" / "energy_contracts"))
