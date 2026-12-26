"""Logical data only. No dependency on a running KLayout session."""
from dataclasses import dataclass, field
import json
import math
from difflib import get_close_matches
from pathlib import Path


def read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: {exc}") from exc


def fields(data, where, required, optional=()):
    if not isinstance(data, dict):
        raise ValueError(f"{where}: expected an object")
    missing = set(required) - data.keys()
    if missing:
        raise ValueError(f"{where}: missing {', '.join(sorted(missing))}")
    valid = set(required) | set(optional)
    for key in sorted(data.keys() - valid):
        near = get_close_matches(key, valid, n=1)
        if near:
            raise ValueError(f"{where}: unknown {key}. Did you mean {near[0]}?")


def validate_config(cfg, path):
    fields(cfg, path, ("layout", "technology", "circuit", "top"),
           ("name", "anchors", "routing_view", "display", "drawing", "registration"))
    src = cfg["circuit"]
    fields(src, f"{path} circuit", ("path", "format"), ("models", "units_um", "top", "first_line_title"))
    if src["format"] == "align" and not src.get("top"):
        raise ValueError(f"{path}: missing circuit.top for ALIGN")
    if not isinstance(src.get("models", {}), dict):
        raise ValueError(f"{path}: circuit.models must be an object")
    if not isinstance(cfg.get("registration", {}), dict):
        raise ValueError(f"{path}: registration must be an object")
    if not isinstance(cfg.get("anchors", []), list):
        raise ValueError(f"{path}: anchors must be a list")


def validate_anchor(pin, index, nets, metals):
    where = f"anchors[{index}]"
    fields(pin, where, ("net", "layer", "xy_um"))
    for key, allowed in (("net", nets), ("layer", metals)):
        if not isinstance(pin[key], str) or pin[key] not in allowed:
            raise ValueError(f"{where}: unknown {key} {pin[key]}")
    xy = pin["xy_um"]
    if not isinstance(xy, list) or len(xy) != 2 or any(
            type(n) not in (int, float) or not math.isfinite(n) for n in xy):
        raise ValueError(f"{where}: xy_um must contain two finite numbers")


@dataclass
class Circuit:
    ports: set
    devices: dict = field(default_factory=dict)
    blocks: dict = field(default_factory=dict)

    def add(self, key, kind, pins):
        if key in self.devices:
            raise ValueError(f"Duplicate device {key}")
        if not pins or not all(isinstance(n, str) and n for n in pins.values()):
            raise ValueError(f"Invalid terminals on {key}")
        self.devices[key] = (kind, pins)

    @property
    def nets(self):
        return self.ports | {net for _, pins in self.devices.values() for net in pins.values()}

    def terminals(self, net):
        return ["/".join(filter(None, key)) + "." + pin
                for key, (_, pins) in self.devices.items()
                for pin, name in pins.items() if name == net]


@dataclass
class Project:
    root: Path
    config: dict
    circuit: Circuit
    layers: dict
    rules: dict
    device_rules: dict = field(default_factory=dict)

    @property
    def layout(self):
        return (self.root / self.config["layout"]).resolve()

    @property
    def source(self):
        return (self.root / self.config["circuit"]["path"]).resolve()


def profile_rules(profile):
    layer_file = read(profile / "layers.json")
    fields(layer_file, profile / "layers.json", ("layers",))
    layers = layer_file["layers"]
    rules = read(profile / "connectivity.json")
    where = profile / "connectivity.json"
    fields(rules, where, ("conductors", "vias", "labels"), ("direct",))
    if not isinstance(layers, dict) or not isinstance(rules["labels"], dict):
        raise ValueError(f"{profile}: layers and labels must be objects")
    if not isinstance(rules["conductors"], list):
        raise ValueError(f"{where}: conductors must be a list")
    for field, size in (("vias", 3), ("direct", 2)):
        if not isinstance(rules.get(field, []), list):
            raise ValueError(f"{where}: {field} must be a list")
        for i, row in enumerate(rules.get(field, [])):
            if not isinstance(row, list) or len(row) != size:
                raise ValueError(f"{where}: {field}[{i}] needs {size} layer names")
    for name, pair in layers.items():
        if not isinstance(pair, list) or len(pair) != 2 or any(
                type(n) is not int or n < 0 for n in pair):
            raise ValueError(f"Invalid layer {name}")
    if len(set(map(tuple, layers.values()))) != len(layers):
        raise ValueError("Duplicate layer/datatype pair")
    metals = set(rules["conductors"])
    if not metals or not metals <= layers.keys():
        raise ValueError("Missing conductor definition")
    for a, via, b in rules["vias"]:
        if a not in metals or b not in metals or via not in layers or via in metals or a == b:
            raise ValueError(f"Invalid via connection {a}, {via}, {b}")
    for label, metal in rules["labels"].items():
        if label not in layers or metal not in metals or label in metals:
            raise ValueError(f"Invalid label connection {label}, {metal}")
    for a, b in rules.get("direct", []):
        if {a, b} - metals:
            raise ValueError("Invalid direct connection")
    return layers, rules


def project(path):
    from .adapters import align, spice
    path = Path(path).expanduser().resolve()
    cfg = read(path)
    validate_config(cfg, path)
    cfg.setdefault("name", path.stem)
    root = path.parent
    profile = root / cfg["technology"]
    layers, rules = profile_rules(profile)
    src = cfg["circuit"]
    source = root / src["path"]
    if src["format"] == "align":
        circuit = align.load(source, src["top"])
    elif src["format"] == "spice":
        model_file = profile / "spice_models.json"
        models = read(model_file) if model_file.is_file() else {}
        if not isinstance(models, dict):
            raise ValueError(f"{model_file}: expected a model map")
        models = {name.upper(): spec for name, spec in models.items()}
        models.update({name.upper(): spec for name, spec in src.get("models", {}).items()})
        circuit = spice.load(source, src.get("top"), models,
                             first_line_title=src.get("first_line_title", False))
    elif src["format"] == "json":
        data = read(source)
        circuit = Circuit(set(data.get("ports", [])))
        for dev in data["devices"]:
            circuit.add(("", dev["name"]), dev["kind"], dev["pins"])
    else:
        raise ValueError(f"Unsupported circuit format {src['format']}")
    if not circuit.devices:
        raise ValueError("Empty circuit")
    devices = profile / "devices.json"
    device_rules = {}
    if src["format"] == "align" and devices.is_file():
        device_rules = read(devices)
        roles = ("poly", "active", "gate_bridge", "diffusion_contact", "contact", "NMOS", "PMOS")
        if (not isinstance(device_rules, dict)
                or device_rules.get("recognizer") != "align_paired_fingers"
                or set(device_rules) != {"recognizer", *roles}
                or any(not isinstance(device_rules[r], str) or device_rules[r] not in layers for r in roles)
                or len({device_rules[r] for r in roles}) != len(roles)
                or device_rules["contact"] not in rules["conductors"]):
            raise ValueError("Invalid ALIGN device rules in devices.json")
    return Project(root, cfg, circuit, layers, rules, device_rules)
