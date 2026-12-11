"""Where the tests find the unpacked game data: the folder NMS_SAVECRAFT_TEST_GAMEDATA names (the
nmsdata folder). A test that needs it skips when it is not set or not there."""
import os
from pathlib import Path

import pytest

GAMEDATA = Path(os.environ["NMS_SAVECRAFT_TEST_GAMEDATA"]) if os.environ.get("NMS_SAVECRAFT_TEST_GAMEDATA") else None
needs_gamedata = pytest.mark.skipif(GAMEDATA is None or not GAMEDATA.is_dir(), reason="set NMS_SAVECRAFT_TEST_GAMEDATA to the unpacked game data (nmsdata) folder")
