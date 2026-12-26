import argparse
import os
from pathlib import Path
import sys

from .model import project


def main():
    parser = argparse.ArgumentParser(description="Inspect a NetLens project")
    parser.add_argument("path", type=Path)
    parser.add_argument("--klayout", default=os.getenv("NETLENS_KLAYOUT", "klayout"))
    parser.add_argument("--check", action="store_true", help="require all nets to map uniquely")
    args = parser.parse_args()
    path = args.path.resolve()
    design = project(path)
    if args.check:
        import klayout.db as db
        from .extraction import extract
        from .schematic.drawing import make_drawing
        make_drawing(design)
        layout = db.Layout()
        layout.read(str(design.layout))
        routes = extract(db, layout, design)
        for name, route in routes.items():
            print(name, route.status, len(route.shapes), "shapes", *route.errors)
        return int(any(r.status != "matched" for r in routes.values()))
    script = Path(__file__).with_name("host") / "start.py"
    env = dict(os.environ, NETLENS_PROJECT=str(path), PYTHONDONTWRITEBYTECODE="1")
    for key in ("PYTHONHOME", "PYTHONPATH", "KLAYOUT_PYTHONPATH"):
        env.pop(key, None)
    os.execvpe(args.klayout, [args.klayout, "-ne", "-t", "-rr", str(script)], env)


if __name__ == "__main__":
    sys.exit(main())
