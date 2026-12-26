import argparse
import os
from pathlib import Path
import sys

from . import catalog
from .model import project


def launch(executable, args, **extra):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **extra)
    for key in ("PYTHONHOME", "PYTHONPATH", "KLAYOUT_PYTHONPATH"):
        env.pop(key, None)
    return os.execvpe(executable, [executable, "-ne", "-t", *args], env)


def inspect_project(path, executable, check):
    design = project(path)
    if check:
        import klayout.db as db
        from .extraction import extract
        from .schematic.drawing import make_drawing
        make_drawing(design)
        layout = db.Layout()
        layout.read(str(design.layout))
        routes = extract(db, layout, design)
        for name, route in routes.items():
            print(name, route.status, len(route.shapes), "shapes", *route.errors, *route.hints)
        return int(any(r.status != "matched" for r in routes.values()))
    script = Path(__file__).with_name("host") / "start.py"
    return launch(executable, ["-rr", str(script)], NETLENS_PROJECT=str(path))


def main():
    parser = argparse.ArgumentParser(description="Inspect a project or manage local layouts",
                                     epilog="Existing usage: netlens [--check] path/to/project.json")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="Register an external layout in the local catalog")
    add.add_argument("layout", type=Path)
    add.add_argument("--pdk", required=True, help="Bundled profile name or path to a PDK profile directory")
    add.add_argument("--name", help="Nickname (defaults to the filename without its extension)")
    add.add_argument("--template", type=Path, help="Compatible project.json for schematic probing")
    add.add_argument("--circuit", type=Path, help="Override the template circuit or ALIGN directory")
    add.add_argument("--top", help="Override the template layout top cell")
    update = commands.add_parser("update", help="Refresh a local registration")
    update.add_argument("name")
    update.add_argument("--template", type=Path)
    update.add_argument("--circuit", type=Path)
    update.add_argument("--top")
    commands.add_parser("info", help="Show sources and template").add_argument("name")
    commands.add_parser("list", help="List local layouts and their PDKs")
    commands.add_parser("profiles", help="Show installed PDK profiles")
    remove = commands.add_parser("remove", help="Forget an entry without deleting source files")
    remove.add_argument("name")
    for command, description in [("open", "Inspect a catalog entry by nickname"),
                                 ("project", "Inspect a project.json file")]:
        viewer = commands.add_parser(command, help=description)
        viewer.add_argument("path", metavar="NAME" if command == "open" else "PROJECT")
        viewer.add_argument("--klayout", default=os.getenv("NETLENS_KLAYOUT", "klayout"))
        viewer.add_argument("--check", action="store_true", help="Require every circuit net to map uniquely")
    argv = sys.argv[1:]
    if argv and argv[0] not in commands.choices and argv[0] not in ("--help", "-h"):
        argv.insert(0, "project")
    args = parser.parse_args(argv)
    try:
        if args.command == "profiles":
            for path in sorted((catalog.CHECKOUT / "profiles").glob("*/layers.json")):
                if path.with_name("connectivity.json").is_file():
                    print(path.parent.name, path.parent, sep="\t")
            return
        if args.command == "info":
            return catalog.describe(args.name)
        if args.command == "list":
            return catalog.listing()
        if args.command == "add":
            folder = catalog.add(args.layout, args.pdk, args.name, args.template, args.circuit, args.top)
            print(f"Registered {folder.name} in {folder}")
            return
        if args.command == "update":
            print("Updated", catalog.update(args.name, args.template, args.circuit, args.top))
            return
        if args.command == "remove":
            catalog.remove(args.name)
            print(f"Removed local entry {args.name}")
            return
        if args.command == "open":
            path = catalog.target(args.path)
            if path.name == "layout.gds":
                if args.check:
                    parser.error("Layout-only entry. Add a circuit template to check nets.")
                return launch(args.klayout, ["-nn", str(path.with_name("technology.lyt")), str(path)])
        else:
            path = Path(args.path).expanduser().resolve()
        return inspect_project(path, args.klayout, args.check)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    sys.exit(main())
