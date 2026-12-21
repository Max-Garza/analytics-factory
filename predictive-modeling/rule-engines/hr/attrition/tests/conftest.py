"""Let the tests import the engine's modules, as running its script does."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
