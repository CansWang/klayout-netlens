"""Bind circuit anchors to conductor clusters and retain their layer identity."""
from collections import defaultdict
from dataclasses import dataclass, field
import re

from .model import read


@dataclass
class Route:
    evidence: list = field(default_factory=list)
    shapes: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    clusters: set = field(default_factory=set)

    @property
    def status(self):
        if self.errors or len(self.clusters) > 1:
            return "conflict"
        return "matched" if self.shapes else "unmapped"


def placed_pins(db, layout, top, project):
    cfg = project.config["circuit"]
    remaining = project.circuit.blocks.copy()
    if not remaining:
        return
    scale = cfg.get("units_um", 0.001) / layout.dbu
    for inst in top.each_inst():
        cell = inst.cell.name
        concrete = re.sub(r"(_X\d+_Y\d+)_\d+$", r"\1", cell)
        template = re.sub(r"_X\d+_Y\d+$", "", concrete)
        choices = [k for k, (t, _) in remaining.items() if t == template]
        if len(choices) != 1 or inst.is_regular_array() or inst.cplx_trans.is_complex():
            raise ValueError(f"Unsupported or ambiguous placement {cell}: {choices}")
        name, = choices
        _, mapping = remaining.pop(name)
        if "/" in concrete or "\\" in concrete:
            raise ValueError("Invalid primitive name")
        pins = read(project.source / "2_primitives" / (concrete + ".json"))["terminals"]
        found = set()
        for pin in pins:
            if pin["netType"] != "pin":
                continue
            formal = pin["netName"]
            point = db.Box(*(round(v*scale) for v in pin["rect"])).center()
            yield mapping[formal], pin["layer"], inst.trans * point, name + "/" + formal
            found.add(formal)
        if found != set(mapping):
            raise ValueError(f"Missing pins on {name}: {set(mapping)-found}")
    if remaining:
        raise ValueError(f"Missing placements: {sorted(remaining)}")


def extract(db, layout, project):
    top = layout.cell(project.config["top"])
    if top is None:
        raise ValueError("Layout is missing the specified top cell")
    rules = project.rules
    l2n = db.LayoutToNetlist(top.name, layout.dbu)
    indices = {name: layout.find_layer(*pair) for name, pair in project.layers.items()}
    layers = {}
    conductors = list(rules["conductors"]) + [via for _, via, _ in rules["vias"]]
    for name in dict.fromkeys(conductors):
        index = indices[name]
        if index is None:
            continue
        region = db.Region(top.begin_shapes_rec(index))
        region.flatten()
        l2n.register(region, name)
        l2n.connect(region)
        layers[name] = region
    if not layers:
        raise ValueError("No routing layers found. Check the technology profile.")
    for chain in rules.get("direct", []) + rules["vias"]:
        for a, b in zip(chain, chain[1:]):
            if a in layers and b in layers:
                l2n.connect(layers[a], layers[b])
    l2n.extract_netlist()
    routes = {name: Route() for name in sorted(project.circuit.nets)}
    clusters, owners = {}, defaultdict(set)

    def anchor(name, layer, point, source):
        route = routes[name]
        route.evidence.append(source)
        net = l2n.probe_net(layers[layer], point) if layer in layers else None
        if net is None:
            route.errors.append(f"No conductor at {source} on {layer}")
            return
        cid = net.cluster_id
        route.clusters.add(cid)
        owners[cid].add(name)
        clusters[cid] = net

    for item in placed_pins(db, layout, top, project):
        anchor(*item)
    for label, metal in rules["labels"].items():
        if indices[label] is None:
            continue
        for shape in top.shapes(indices[label]).each():
            if shape.is_text() and shape.text_string in routes:
                anchor(shape.text_string, metal, shape.text.trans.disp.to_p(), "label " + label)
    for pin in project.config.get("anchors", []):
        point = db.DPoint(*pin["xy_um"]).to_itype(layout.dbu)
        anchor(pin["net"], pin["layer"], point, "manual " + str(point))

    for name, route in routes.items():
        if len(route.clusters) > 1:
            route.errors.append("Disconnected conductors")
        for cid in route.clusters:
            if len(owners[cid]) > 1:
                route.errors.append("Shared route: " + ", ".join(sorted(owners[cid])))
        if route.errors:
            continue
        for cid in route.clusters:
            for layer, region in layers.items():
                polygons = l2n.shapes_of_net(clusters[cid], region, True)
                route.shapes.extend((indices[layer], p.to_dtype(layout.dbu)) for p in polygons.each())
    return routes


def at_point(routes, point, layer=None):
    """Resolve all candidates so a crossing on different metals is never guessed."""
    return [name for name, route in routes.items()
            if any((layer is None or layer == index) and poly.inside(point)
                   for index, poly in route.shapes)]
