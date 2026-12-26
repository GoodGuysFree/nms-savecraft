"""``python -m nms_savecraft`` opens the window."""
import sys

if __name__ == "__main__":
    # Linux: an update putting the new version in place holds the folder alone; a window
    # started now would load a mix of old and new files, and the update starts Savecraft
    # itself when it is done (review 3 F1): leave before importing the window's modules
    from .updates import swap_running
    if swap_running():
        sys.exit(0)
    from .gui.app import main
    main()
