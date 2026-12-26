"""Organize external layouts without copying them or writing into the design run."""
import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .model import project, read, validate_config


def live_path(path):
    """Collapse redundant path components without dereferencing a live pointer."""
    path = Path(path).expanduser().absolute()
    clean = Path(os.path.normpath(path))
    if clean != path and path.parent.resolve() != clean.parent.resolve():
        return path
    return clean


def layout_path(path):
    path = live_path(path)
    raw = path.with_suffix("") if path.suffix.lower() == ".gz" else path
    if not path.is_file() or raw.suffix.lower() not in (".gds", ".gdsii", ".gds2", ".oas", ".oasis"):
        raise ValueError(f"Expected an existing GDS or OASIS file (optionally .gz): {path}")
    return path


def default_name(root, layout, link_name):
    """Prefer a prior registration, even if the original short name was freed."""
    stem = Path(layout.stem).stem if layout.suffix.lower() == ".gz" else layout.stem
    prefix = f"{stem}-{layout.parent.name or 'run'}"
    first_free = None
    # Inspect only names this policy could have generated.
    candidates = [stem, prefix]
    if root.is_dir():
        candidates.extend(sorted(p.name for p in root.iterdir()
                                 if p.name.startswith(prefix + "-")
                                 and p.name[len(prefix)+1:].isdigit()))
    for candidate in candidates:
        folder = root / candidate
        if folder.is_symlink():
            continue
        if not folder.exists():
            first_free = first_free or candidate
            continue
        link = folder / link_name
        if link.is_symlink() and live_path(link.readlink()) == layout:
            return candidate
    if first_free:
        return first_free
    n = 2
    while (root / f"{prefix}-{n}").exists() or (root / f"{prefix}-{n}").is_symlink():
        n += 1
    return f"{prefix}-{n}"


def differences(old, new):
    return ", ".join(sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k)))


def linked_config(layout, template, circuit, profile, top, *, allow_bare_profile=False, nickname=None):
    """Translate a template's relative paths into stable references to its inputs."""
    if template is None:
        for adjacent in (layout.with_name(layout.name + ".netlens.json"), layout.with_name("project.json")):
            if not adjacent.is_file():
                continue
            try:
                cfg = read(adjacent)
            except (OSError, ValueError) as exc:
                if adjacent.name != "project.json":
                    raise ValueError(f"Invalid {adjacent}: {exc}") from exc
                print(f"Skipping unreadable adjacent {adjacent}: {exc}", file=sys.stderr)
                continue
            if (isinstance(cfg, dict) and isinstance(cfg.get("layout"), str)
                    and isinstance(cfg.get("circuit"), dict)
                    and {"technology", "top"} <= cfg.keys()
                    and (adjacent.parent / cfg["layout"]).resolve() == layout.resolve()):
                template = adjacent
                break
            if adjacent.name != "project.json":
                raise ValueError(f"Expected a matching NetLens project in {adjacent}")
    if template is None:
        if circuit or (profile and not allow_bare_profile) or top:
            raise ValueError("Supply --template to override circuit, technology or top")
        return None
    template = template.expanduser().resolve(strict=True)
    cfg = read(template)
    validate_config(cfg, template)
    if nickname:
        cfg["registration"] = dict(nickname=nickname, template=str(template), top=top,
                                   circuit=str(live_path(circuit)) if circuit else None)
    base = template.parent
    cfg["layout"] = layout.name
    cfg["technology"] = str(live_path(profile or base / cfg["technology"]))
    src = cfg["circuit"]
    src["path"] = str(live_path(circuit or base / src["path"]))
    if top:
        cfg["top"] = top
    if "display" in cfg:
        cfg["display"] = str((base / cfg["display"]).resolve(strict=True))
    return cfg


def link_layout(layout, workspace, *, name=None, template=None, circuit=None, profile=None, top=None, update=False):
    # Preserve the final symlink if the producer maintains a "latest" pointer.
    layout = layout_path(layout)
    root = workspace.expanduser().absolute()
    name = default_name(root, layout, layout.name) if name is None else name
    if not name or name in (".", "..") or Path(name).name != name:
        raise ValueError("Use a single folder name for --name")
    cfg = linked_config(layout, template, circuit, profile, top, nickname=name)
    folder = root / name
    link = folder / layout.name
    manifest = folder / "project.json"
    output = manifest if cfg is not None else link
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or folder.exists():
        if folder.is_symlink() or not link.is_symlink() or live_path(link.readlink()) != layout:
            raise FileExistsError(f"{folder} points elsewhere. Choose another --name.")
        if manifest.is_symlink():
            raise FileExistsError(f"Refusing redirected manifest {manifest}")
        if manifest.exists():
            current = read(manifest)
            if current.get("layout") != layout.name:
                raise FileExistsError(f"Different layout in {manifest}")
            if cfg is not None and "registration" not in current:
                cfg.pop("registration", None)
            if cfg is None or current == cfg:
                project(manifest)
                return manifest
            if not update:
                raise FileExistsError(f"Changed {differences(current, cfg)} in {manifest}. "
                                      "Use --update to refresh with a backup.")
        elif cfg is None:
            return link
        with TemporaryDirectory(dir=folder) as tmp:
            candidate = Path(tmp) / "project.json"
            candidate.write_text(json.dumps(cfg, indent=2) + "\n")
            project(candidate)
            if manifest.exists():
                backup = folder / "project.json.bak"
                if backup.exists() or backup.is_symlink():
                    raise FileExistsError(f"Move existing backup before updating: {backup}")
                os.link(manifest, backup)
            candidate.replace(manifest)
        return manifest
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
    parser.add_argument("layout", type=Path, help="Existing GDS or OASIS file in the design run")
    parser.add_argument("--name", help="Workspace folder name (defaults to the layout stem)")
    parser.add_argument("--workspace", type=Path,
                        default=Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "netlens")
    parser.add_argument("--template", type=Path, help="NetLens project.json to adapt")
    parser.add_argument("--circuit", type=Path, help="Circuit file or ALIGN work directory")
    parser.add_argument("--technology", type=Path, help="Directory containing the layer and connectivity files")
    parser.add_argument("--top", help="Layout top cell")
    parser.add_argument("--update", action="store_true", help="Refresh a changed project and keep a backup")
    parser.add_argument("--open", action="store_true", help="Launch the project or bare layout")
    args = parser.parse_args()
    try:
        target = link_layout(args.layout, args.workspace, name=args.name, template=args.template,
                             circuit=args.circuit, profile=args.technology, top=args.top, update=args.update)
        print(target, flush=True)
        if args.open:
            if target.name == "project.json":
                return os.execv(sys.executable, [sys.executable, "-m", "netlens.cli", str(target)])
            binary = os.getenv("NETLENS_KLAYOUT", "klayout")
            return os.execvp(binary, [binary, "-ne", "-t", str(target)])
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
