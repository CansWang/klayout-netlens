"""Organize external layouts without copying them or writing into the design run."""
import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .model import project, read


def linked_config(layout, template, circuit, profile, top, *, allow_bare_profile=False):
    """Translate a template's relative paths into stable references to its inputs."""
    if template is None:
        adjacent = layout.with_name("project.json")
        if adjacent.is_file():
            cfg = read(adjacent)
            if isinstance(cfg, dict) and isinstance(cfg.get("layout"), str):
                if (adjacent.parent / cfg["layout"]).resolve() == layout.resolve():
                    template = adjacent
    if template is None:
        if circuit or (profile and not allow_bare_profile) or top:
            raise ValueError("Supply --template to override circuit, technology or top")
        return None
    template = template.expanduser().resolve(strict=True)
    cfg = read(template)
    base = template.parent
    cfg["layout"] = layout.name
    cfg["technology"] = str((profile.expanduser() if profile else base / cfg["technology"]).absolute())
    src = cfg["circuit"]
    src["path"] = str((circuit.expanduser() if circuit else base / src["path"]).absolute())
    if top:
        cfg["top"] = top
    if "display" in cfg:
        cfg["display"] = str((base / cfg["display"]).resolve(strict=True))
    return cfg


def link_layout(layout, workspace, *, name=None, template=None, circuit=None, profile=None, top=None):
    # Preserve the final symlink if the producer maintains a "latest" pointer.
    layout = layout.expanduser().absolute()
    if not layout.is_file() or layout.suffix.lower() not in (".gds", ".gdsii"):
        raise ValueError(f"Expected an existing .gds or .gdsii file: {layout}")
    name = layout.stem if name is None else name
    if not name or name in (".", "..") or Path(name).name != name:
        raise ValueError("Use a single folder name for --name")
    cfg = linked_config(layout, template, circuit, profile, top)
    root = workspace.expanduser().absolute()
    folder = root / name
    link = folder / layout.name
    manifest = folder / "project.json"
    output = manifest if cfg is not None else link
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or folder.exists():
        if (not folder.is_symlink() and link.is_symlink() and link.readlink() == layout
                and not manifest.is_symlink()):
            if cfg is None and not manifest.exists():
                return output
            if cfg is not None and manifest.is_file() and read(manifest) == cfg:
                project(manifest)
                return output
        raise FileExistsError(f"{folder} already exists. Choose another --name.")
    # Stage inside the destination filesystem so failed validation leaves no project.
    with TemporaryDirectory(dir=root, prefix=".link-") as temp:
        staging = Path(temp)
        (staging / layout.name).symlink_to(layout)
        if cfg is not None:
            path = staging / "project.json"
            path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
            project(path)
        staging.rename(folder)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layout", type=Path, help="Existing GDS file in the design run")
    parser.add_argument("--name", help="Workspace folder name (defaults to the layout stem)")
    parser.add_argument("--workspace", type=Path,
                        default=Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "netlens")
    parser.add_argument("--template", type=Path, help="NetLens project.json to adapt")
    parser.add_argument("--circuit", type=Path, help="Circuit file or ALIGN work directory")
    parser.add_argument("--technology", type=Path, help="Directory containing the layer and connectivity files")
    parser.add_argument("--top", help="Layout top cell")
    parser.add_argument("--open", action="store_true", help="Launch the project or bare layout")
    args = parser.parse_args()
    try:
        target = link_layout(args.layout, args.workspace, name=args.name, template=args.template,
                             circuit=args.circuit, profile=args.technology, top=args.top)
        print(target, flush=True)
        if args.open:
            if target.name == "project.json":
                return os.execv(sys.executable, [sys.executable, "-m", "netlens.cli", str(target)])
            binary = os.getenv("NETLENS_KLAYOUT", "klayout")
            return os.execvp(binary, [binary, "-ne", "-t", str(target)])
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
