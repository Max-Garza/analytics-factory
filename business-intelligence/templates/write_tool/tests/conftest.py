"""Let the tests import the app's modules, as ``streamlit run`` does."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
