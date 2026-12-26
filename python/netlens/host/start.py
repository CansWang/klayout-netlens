"""KLayout startup script for the command-line launcher."""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from netlens.host.viewer import register, open_project
finally:
    sys.path.pop(0)
register()
open_project(os.environ["NETLENS_PROJECT"])
