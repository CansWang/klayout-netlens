"""Bind circuit anchors to conductor clusters and retain their layer identity."""
from collections import defaultdict
from dataclasses import dataclass, field
import re

from .adapters.align import unit_owners
from .model import read, validate_anchor


@dataclass
class Route:
    evidence: list = field(default_factory=list)
    shapes: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    hints: list = field(default_factory=list)
    clusters: set = field(default_factory=set)
    diagnostic_shapes: list = field(default_factory=list)

    @property
    def visible_shapes(self):
        return self.diagnostic_shapes if self.errors else self.shapes

    @property
    def status(self):
        if self.errors or len(self.clusters) > 1:
            return "conflict"
        return "matched" if self.shapes else "unmapped"


def placements(top, project):
    remaining = project.circuit.blocks.copy()
    if not remaining:
        return
    for inst in top.each_inst():
        cell = inst.cell.name
        concrete = re.sub(r"(_X\d+_Y\d+)_\d+$", r"\1", cell)
        template = re.sub(r"_X\d+_Y\d+$", "", concrete)
        choices = [k for k, (t, _) in remaining.items() if t == template]
        if len(choices) != 1 or inst.is_regular_array() or inst.cplx_trans.is_complex():
            raise ValueError(f"Unsupported or ambiguous placement {cell}: {choices}")
        name, = choices
        remaining.pop(name)
        if "/" in concrete or "\\" in concrete:
            raise ValueError("Invalid primitive name")
        yield name, inst, read(project.source / "2_primitives" / (concrete + ".json"))
    if remaining:
        raise ValueError(f"Missing placements: {sorted(remaining)}")


def placed_pins(db, layout, top, project):
    scale = project.config["circuit"].get("units_um", 0.001) / layout.dbu
    for name, inst, primitive in placements(top, project):
        _, mapping = project.circuit.blocks[name]
        pins = primitive["terminals"]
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
    missing, spellings = [], defaultdict(set)
    for label, metal in rules["labels"].items():
        if indices[label] is None:
            missing.append(f"{label} {project.layers[label]}")
            continue
        for shape in top.shapes(indices[label]).each():
            if shape.is_text():
                text = shape.text_string
                spellings[text.casefold()].add(text)
                if text in routes:
                    anchor(text, metal, shape.text.trans.disp.to_p(), "label " + label)
    for index, pin in enumerate(project.config.get("anchors", [])):
        validate_anchor(pin, index, routes, rules["conductors"])
        point = db.DPoint(*pin["xy_um"]).to_itype(layout.dbu)
        anchor(pin["net"], pin["layer"], point, "manual " + str(point))

    unresolved = {name for name, r in routes.items() if not r.evidence}
    # Child labels are clues only. Local labels can repeat under many instances.
    if unresolved:
        for label in rules["labels"]:
            if indices[label] is None:
                continue
            for cell_id in top.called_cells():
                for shape in layout.cell(cell_id).shapes(indices[label]).each():
                    if shape.is_text() and shape.text_string in unresolved:
                        routes[shape.text_string].hints.append(
                            f"Label in child {layout.cell(cell_id).name}. Add a top-level label or anchor.")
                        unresolved.remove(shape.text_string)
    for name, route in routes.items():
        if not route.evidence:
            if name.casefold() in spellings:
                route.hints.append("Check label case: " + ", ".join(sorted(spellings[name.casefold()])))
            if missing:
                route.hints.append("Absent label layers: " + ", ".join(missing))
            if not route.hints:
                route.hints.append("No top-level label or anchor. Check the layer map and pin names.")
        if len(route.clusters) > 1:
            route.errors.append("Disconnected conductors")
        for cid in route.clusters:
            if len(owners[cid]) > 1:
                route.errors.append("Shared route: " + ", ".join(sorted(owners[cid])))
        # Only the viewer may use diagnostic geometry. A failed match must
        # never become terminal evidence for device recognition.
        output = route.diagnostic_shapes if route.errors else route.shapes
        for cid in route.clusters:
            for layer, region in layers.items():
                polygons = l2n.shapes_of_net(clusters[cid], region, True)
                output.extend((indices[layer], p.to_dtype(layout.dbu)) for p in polygons.each())
    return routes


def at_point(routes, point, layer=None, *, diagnostics=False):
    """Resolve all candidates so a crossing on different metals is never guessed."""
    return [name for name, route in routes.items()
            if any((layer is None or layer == index) and poly.inside(point)
                   for index, poly in (route.visible_shapes if diagnostics else route.shapes))]


def extract_devices(db, layout, project, routes):
    """Return device overlays separately so incomplete device data cannot change net matches."""
    if not project.device_rules:
        return {}
    indices = {role: layout.find_layer(*project.layers[name])
               for role, name in project.device_rules.items() if role != "recognizer"}
    result = {}
    top = layout.cell(project.config["top"])
    for block, inst, primitive in placements(top, project):
        devices = {key: dev for key, dev in project.circuit.devices.items() if key[0] == block}
        try:
            owners = unit_owners(block, primitive, devices)
            result.update(_paired_fingers(db, layout, indices, inst, routes, devices, owners))
        except ValueError as error:
            # Never display a partial or shifted assignment within an ambiguous block.
            for key in devices:
                result[key] = Route(errors=[f"{block}: {error}"])
    return result


def _paired_fingers(db, layout, indices, inst, routes, devices, owners):
    """ALIGN single-row pair units. A gate bridge joins two fingers around one drain."""
    def region(role):
        index = indices[role]
        if index is None:
            return db.Region()
        return db.Region(inst.cell.begin_shapes_rec(index)).merged()

    poly, active = region("poly"), region("active")
    bridges, local, cuts = region("gate_bridge"), region("diffusion_contact"), region("contact")
    selects = {kind: region(kind) for kind in ("NMOS", "PMOS")}
    kinds = [kind for kind, mask in selects.items() if not (active & mask).is_empty()]
    if len(kinds) != 1 or not (active - selects[kinds[0]]).is_empty():
        raise ValueError("Ambiguous or missing device select layer")
    kind, = kinds

    def terminal(area, label):
        contacts = list(cuts.overlapping(area).each())
        if not contacts:
            raise ValueError(f"Missing {label} contact")
        names = set()
        for cut in contacts:
            point = (inst.trans * cut.bbox().center()).to_dtype(layout.dbu)
            hits = at_point(routes, point, indices["contact"])
            if len(hits) != 1:
                raise ValueError(f"Unresolved {label} contact at {point}")
            names.add(hits[0])
        if len(names) != 1:
            raise ValueError(f"Conflicting {label} connections")
        return names.pop()

    def diffusion(area, label):
        conductors = local.overlapping(area)
        if conductors.count() != 1:
            raise ValueError(f"Expected one {label} local interconnect")
        return terminal(conductors, label)

    # Active islands away from poly contain body taps. Edge dummy gates have
    # diffusion on only one side and must never be assigned to either device.
    body_nets = {terminal(local.overlapping(db.Region(tap)), "body")
                 for tap in active.not_interacting(poly).each()}
    if len(body_nets) != 1:
        raise ValueError("Missing or inconsistent body taps")
    body, = body_nets
    sd = active - poly
    gates = db.Region()
    for channel in (poly & active).each():
        if sd.interacting(db.Region(channel)).count() == 2:
            gates.insert(channel)
    ordered = sorted(bridges.each(), key=lambda p: p.bbox().left)
    if len(ordered) != len(owners) or gates.count() != 2 * len(owners):
        raise ValueError("Gate count disagrees with ALIGN placement")
    result = {key: Route() for key in devices}
    remaining = gates
    for column, (bridge, key) in enumerate(zip(ordered, owners)):
        link = db.Region(bridge)
        fingers = poly.overlapping(link)
        pair = remaining.overlapping(fingers)
        if fingers.count() != 2 or pair.count() != 2:
            raise ValueError(f"Invalid gate pair at X{column}")
        remaining = remaining - pair
        left, right = sorted(pair.each(), key=lambda p: p.bbox().left)
        sides = sd.interacting(db.Region(left)) | sd.interacting(db.Region(right))
        if sides.count() != 3:
            raise ValueError(f"Invalid diffusion at X{column}")
        a, center, b = sorted(sides.each(), key=lambda p: p.bbox().left)
        source = diffusion(db.Region(a), "source")
        if source != diffusion(db.Region(b), "source"):
            raise ValueError(f"Split source at X{column}")
        pins = {"G": terminal(link, "gate"), "D": diffusion(db.Region(center), "drain"),
                "S": source, "B": body}
        matches = [k for k, dev in devices.items() if dev == (kind, pins)]
        if len(matches) > 1:
            raise ValueError(f"Ambiguous transistor at X{column}")
        if matches != [key]:
            raise ValueError(f"Terminal or type mismatch at X{column} for {key[1]} ({pins})")
        result[key].evidence.append(f"X{column}  " + "  ".join(f"{p}={n}" for p, n in pins.items()))
        result[key].shapes.extend((indices["poly"], p.transformed(inst.trans).to_dtype(layout.dbu))
                                  for p in (left, right))
    return result
