"""Local, per-installation layout catalog. No global index or layout copies."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from .link import linked_config, live_path, differences, default_name
from .model import project, read

CHECKOUT = Path(__file__).resolve().parents[2]
VERSION = 1


def root():
    if (CHECKOUT / "pyproject.toml").is_file() and (CHECKOUT / "profiles").is_dir():
        path = CHECKOUT / ".netlens"
    else:
        data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        path = data / "netlens/catalog"
    if path.is_symlink():
        raise ValueError(f"Refusing redirected catalog {path}")
    return path


def resolve_pdk(value):
    # A bare name always identifies a bundled profile, even if cwd has a namesake.
    path = Path(value).expanduser()
    if value == path.name and value not in (".", ".."):
        path = CHECKOUT / "profiles" / value
    path = path.resolve(strict=True)
    if not path.is_dir():
        raise ValueError(f"Expected a PDK profile directory: {path}")
    return path


def technology(profile):
    """Translate NetLens layer definitions to KLayout's native Trace Net format."""
    layers = read(profile / "layers.json")["layers"]
    rules = read(profile / "connectivity.json")
    pairs = {}
    for name, pair in layers.items():
        if not isinstance(pair, list) or len(pair) != 2 or any(
                type(n) is not int or n < 0 for n in pair):
            raise ValueError(f"Invalid layer {name}")
        pairs[name] = f"{pair[0]}/{pair[1]}"
    if len(set(pairs.values())) != len(pairs):
        raise ValueError("Duplicate layer/datatype pair")
    metals = set(rules["conductors"])
    if not metals or not metals <= pairs.keys():
        raise ValueError("Missing conductor definition")
    props = ET.Element("layer-properties")
    for name, pair in pairs.items():
        item = ET.SubElement(props, "properties")
        ET.SubElement(item, "name").text = f"{name}  {pair}"
        ET.SubElement(item, "source").text = pair + "@1"
    tech = ET.Element("technology")
    ET.SubElement(tech, "name").text = "NetLens-" + profile.name
    ET.SubElement(tech, "layer-properties_file").text = "layers.lyp"
    connectivity = ET.SubElement(tech, "connectivity")

    def connect(a, via, b):
        ET.SubElement(connectivity, "connection").text = f"{pairs[a]},{via},{pairs[b]}"

    for a, via, b in rules["vias"]:
        if a == b or {a, b} - metals or via in metals or via not in pairs:
            raise ValueError(f"Invalid via {a}, {via}, {b}")
        connect(a, pairs[via], b)
    for a, b in rules.get("direct", []):
        if {a, b} - metals:
            raise ValueError(f"Invalid direct connection {a}, {b}")
        connect(a, "", b)
    for label, metal in rules["labels"].items():
        if label not in pairs or label in metals or metal not in metals:
            raise ValueError(f"Invalid label {label}, {metal}")
        connect(metal, "", label)
    return {filename: ET.tostring(xml, encoding="utf-8", xml_declaration=True)
            for filename, xml in [("layers.lyp", props), ("technology.lyt", tech)]}


def directory(name):
    if (not name or name.startswith(".") or Path(name).name != name
            or not name.isprintable() or name.strip() != name):
        raise ValueError("Use a single visible folder name for the nickname")
    folder = root() / name
    if folder.is_symlink():
        raise ValueError(f"Refusing redirected entry {name}")
    return folder


def metadata(folder):
    path = folder / "entry.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"No catalog entry for {folder.name}")
    info = read(path)
    if info.get("version") != VERSION:
        raise ValueError(f"Unknown catalog entry format in {folder.name}")
    return info


def add(layout, pdk, name=None, template=None, circuit=None, top=None):
    layout = live_path(layout)
    if not layout.is_file() or layout.suffix.lower() not in (".gds", ".gdsii"):
        raise ValueError(f"Expected an existing GDS file: {layout}")
    folder = directory(default_name(root(), layout, "layout.gds") if name is None else name)
    profile = resolve_pdk(pdk)
    native = technology(profile)
    config = linked_config(layout, template, circuit, profile, top, allow_bare_profile=True, nickname=folder.name)
    if config:
        config.update(layout="layout.gds", technology="pdk")
    info = {"version": VERSION, "source": str(layout), "pdk": str(profile),
            "schematic": config is not None}
    if folder.exists():
        old = metadata(folder)
        if live_path(old["source"]) != layout or old["pdk"] != str(profile):
            raise FileExistsError(f"Different source or PDK for {folder.name}: "
                                  f"{old['source']} ({old['pdk']}). Choose another --name.")
        existing = target(folder.name)
        if config is None:
            return folder
        if old["schematic"]:
            current = read(existing)
            if "registration" not in current:
                config.pop("registration", None)
            if current != config:
                raise FileExistsError(f"Changed {differences(current, config)}. "
                                      f"Use netlens update {folder.name} --template FILE")
            project(existing)
            return folder
        return update(folder.name, template, circuit, top)
    if config:
        info["generated"] = config
    folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent, prefix=".adding-") as temp:
        stage = Path(temp)
        (stage / "layout.gds").symlink_to(layout)
        (stage / "pdk").symlink_to(profile, target_is_directory=True)
        (stage / "entry.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
        if config:
            manifest = stage / "project.json"
            manifest.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
            project(manifest)
        else:
            for filename, data in native.items():
                (stage / filename).write_bytes(data)
        stage.rename(folder)
    return folder


def update(name, template=None, circuit=None, top=None):
    """Validate replacement files first. Leave links and unrelated files alone."""
    folder = directory(name)
    info = metadata(folder)
    source, profile = Path(info["source"]), Path(info["pdk"])
    if ((folder / "layout.gds").readlink() != source or (folder / "pdk").readlink() != profile
            or not source.is_file()):
        raise ValueError(f"Missing or modified layout or PDK link in {folder}")
    native = technology(profile)
    manifest = folder / "project.json"
    if info["schematic"]:
        target(name)
        current = read(manifest)
        if "generated" in info and current != info["generated"]:
            raise ValueError(f"Local edits to {manifest}. Save them as a separate project first.")
        if template is None:
            origin = current.get("registration", {})
            template = Path(origin.get("template", manifest))
            if circuit is None and origin.get("circuit"):
                circuit = Path(origin["circuit"])
            top = top or origin.get("top")
        elif "generated" not in info:
            raise ValueError("Legacy project has no change history. Use a new --name to keep local edits.")
    config = linked_config(source, template, circuit, profile, top, allow_bare_profile=True, nickname=folder.name)
    if config:
        config.update(layout="layout.gds", technology="pdk")
    files = {"entry.json", "project.json"} if info["schematic"] else {"entry.json", *native}
    for item in folder.iterdir():
        if item.name in ("layout.gds", "pdk"):
            continue
        if item.name not in files or item.is_symlink() or not item.is_file():
            raise ValueError(f"Refusing to overwrite unexpected file {item}")
    with TemporaryDirectory(dir=folder, prefix=".update-") as tmp:
        stage = Path(tmp)
        if config:
            info.update(schematic=True, generated=config)
            (stage / "project.json").write_text(json.dumps(config, indent=2) + "\n")
            (stage / "pdk").symlink_to(profile)
            (stage / "layout.gds").symlink_to(source)
            project(stage / "project.json")
            outputs = ["project.json"]
        else:
            for filename, data in native.items():
                (stage / filename).write_bytes(data)
            outputs = list(native)
        (stage / "entry.json").write_text(json.dumps(info, indent=2) + "\n")
        outputs.append("entry.json")
        for filename in files:
            if (folder / filename).exists():
                os.link(folder / filename, stage / (filename + ".old"))
        try:
            for filename in outputs:
                (stage / filename).replace(folder / filename)
            for filename in files.difference(outputs):
                (folder / filename).unlink(missing_ok=True)
        except OSError:
            for filename in files.union(outputs):
                old = stage / (filename + ".old")
                if old.exists():
                    old.replace(folder / filename)
                else:
                    (folder / filename).unlink(missing_ok=True)
            raise
    return folder


def target(name):
    folder = directory(name)
    info = metadata(folder)
    layout, pdk = folder / "layout.gds", folder / "pdk"
    if layout.readlink() != Path(info["source"]) or pdk.readlink() != Path(info["pdk"]):
        raise ValueError(f"Modified links in {folder}")
    if not layout.is_file():
        raise FileNotFoundError(f"Missing GDS: {info['source']}")
    native = technology(pdk.resolve(strict=True))
    if info["schematic"]:
        manifest = folder / "project.json"
        if manifest.is_symlink() or not manifest.is_file():
            raise ValueError(f"Missing or redirected project in {folder}")
        config = read(manifest)
        if config["layout"] != "layout.gds" or config["technology"] != "pdk":
            raise ValueError(f"Changed layout or PDK reference in {folder}")
        return manifest
    for filename, data in native.items():
        path = folder / filename
        if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
            raise ValueError(f"Changed profile for {name}. Run netlens update {name} to refresh.")
    return layout


def describe(name):
    folder = directory(name)
    info = metadata(folder)
    print(f"Name: {name}\nFolder: {folder}\nLayout: {info['source']}\nPDK: {info['pdk']}")
    if info["schematic"]:
        cfg = read(target(name))
        print("Template:", cfg.get("registration", {}).get("template", "unrecorded"))
        print("Circuit:", cfg["circuit"]["path"])
        print("Top:", cfg["top"])


def listing():
    home = root()
    print(f"Catalog  {home}")
    print("NAME\tPDK\tVIEW\tSTATUS\tSOURCE")
    if not home.exists():
        return
    for folder in sorted(home.iterdir()):
        if folder.name.startswith(".") or folder.is_symlink() or not folder.is_dir():
            continue
        info = {}
        try:
            info = metadata(folder)
            path = target(folder.name)
            if info["schematic"]:
                project(path)
            status = "ready"
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as error:
            status = f"unavailable ({error})"
        print(folder.name, Path(info.get("pdk", "")).name, "schematic" if info.get("schematic")
              else "layout", status, info.get("source", ""), sep="\t")


def remove(name):
    """Unlink only the known local files. Never traverse a design or profile link."""
    folder = directory(name)
    info = metadata(folder)
    links = {"layout.gds", "pdk"}
    files = {"entry.json"} | ({"project.json"} if info["schematic"]
                              else {"technology.lyt", "layers.lyp"})
    children = list(folder.iterdir())
    for item in children:
        if item.name in links and item.is_symlink():
            continue
        if item.name in files and not item.is_symlink() and item.is_file():
            continue
        raise ValueError(f"Refusing to remove unexpected file {item}")
    for item in children:
        item.unlink()
    folder.rmdir()
