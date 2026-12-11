"""Launch the UI prototype:  uv run python prototype/run.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from savecraft_proto.app import main  # noqa: E402

if __name__ == "__main__":
    main()
