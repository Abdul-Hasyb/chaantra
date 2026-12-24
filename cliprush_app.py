"""Old name of the app. Kept so an old "Cliprush" shortcut still opens the app - it's called Chaantra now.
Run install_app.bat once to replace the old shortcut with the Chaantra one."""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parent / "chaantra_app.py"), run_name="__main__")
