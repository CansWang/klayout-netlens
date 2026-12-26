"""ALIGN topology reader. Keep physical placement separate from logic."""
from ..model import Circuit, read


def load(work, top):
    folder = work / "1_topology"
    modules = read(folder / (top + ".verilog.json"))["modules"]
    module, = [m for m in modules if m["name"] == top]
    library = {p["name"]: p for p in read(folder / "__primitives_library__.json")}
    circuit = Circuit(set(module["parameters"]))
    for inst in module["instances"]:
        template = inst["abstract_template_name"]
        name = inst["instance_name"]
        mapping = {p["formal"]: p["actual"] for p in inst["fa_map"]}
        if name in circuit.blocks:
            raise ValueError(f"Duplicate block {name}")
        circuit.blocks[name] = (template, mapping)
        for element in library[template]["elements"]:
            pins = {k: mapping.get(v, name + "/" + v) for k, v in element["pins"].items()}
            model = library[element["model"]]
            circuit.add((name, element["name"]), model.get("base") or model["name"], pins)
    return circuit
