"""Logical data only. No dependency on a running KLayout session."""
from dataclasses import dataclass, field
import json
from pathlib import Path


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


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


def project(path):
    from .adapters import align, spice
    path = Path(path).expanduser().resolve()
    cfg = read(path)
    root = path.parent
    profile = root / cfg["technology"]
    layers = read(profile / "layers.json")["layers"]
    rules = read(profile / "connectivity.json")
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
    src = cfg["circuit"]
    source = root / src["path"]
    if src["format"] == "align":
        circuit = align.load(source, src["top"])
    elif src["format"] == "spice":
        model_file = profile / "spice_models.json"
        models = read(model_file) if model_file.is_file() else {}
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
                or device_rules["contact"] not in metals):
            raise ValueError("Invalid ALIGN device rules in devices.json")
    return Project(root, cfg, circuit, layers, rules, device_rules)
