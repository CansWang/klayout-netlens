from .drawing import Drawing


class Telescopic(Drawing):
    """Fixed placement for this topology. Wires and click targets share geometry."""
    def __init__(self, devices, ports):
        super().__init__(ports)
        self.used = set()

        def transistor(pair, index, x, y, direction, kind):
            key = ("X_" + pair, "M" + str(index))
            model, pins = devices[key]
            if model != kind or pins["B"] != ("0" if kind == "NMOS" else "VDD"):
                raise ValueError(f"Unexpected type or body tie on {key}")
            self.used.add(key)
            self.symbols.append((x, y, direction, model, pair.split("_")[index-1]))
            return pins

        def joint(*names):
            if len(set(names)) != 1:
                raise ValueError(f"Unexpected connection in OTA drawing: {names}")
            return names[0]

        def wire(net, x, y, u, v):
            self.wires.append((net, x, y, u, v))

        def label(net, x, y):
            self.label(net, x, y)

        rows = []
        for x, side, idx in [(114, 1, 1), (326, -1, 2)]:
            load = transistor("M10_M9", 3-idx, x, 84, side, "PMOS")
            upper = transistor("M7_M8", idx, x, 186, side, "PMOS")
            lower = transistor("M5_M6", idx, x, 288, side, "NMOS")
            inp = transistor("M3_M4", idx, x, 390, -side, "NMOS")
            rows.append((load, upper, lower, inp))
            wire(load["S"], x, 28, x, 69)
            for y, net in [(135, joint(load["D"], upper["S"])),
                           (237, joint(upper["D"], lower["D"])),
                           (339, joint(lower["S"], inp["D"]))]:
                wire(net, x, y-36, x, y+36)
                if net in ports:
                    wire(net, x, y, x-side*60, y)
                    label(net, x-side*60, y)
                else:
                    label(net, x, y)
            wire(inp["G"], x-side*23, 390, x-side*60, 390)
            label(inp["G"], x-side*60, 390)
            wire(inp["S"], x, 405, x, 444)

        left, right = rows
        supply = joint(left[0]["S"], right[0]["S"], "VDD")
        wire(supply, 114, 28, 326, 28)
        label(supply, 220, 28)
        for i, y, gap in [(0, 84, 32), (1, 186, 32), (2, 288, 23)]:
            gate = joint(left[i]["G"], right[i]["G"])
            wire(gate, 114+gap, y, 326-gap, y)
            label(gate, 220, y)

        ref = transistor("M1_M2", 1, 72, 504, 1, "NMOS")
        tail = transistor("M1_M2", 2, 220, 504, -1, "NMOS")
        common = joint(left[3]["S"], right[3]["S"], tail["D"])
        wire(common, 114, 444, 326, 444)
        wire(common, 220, 444, 220, 489)
        label(common, 220, 444)
        bias = joint(ref["D"], ref["G"], tail["G"])
        wire(bias, 72, 455, 72, 489)
        wire(bias, 72, 472, 146, 472)
        wire(bias, 146, 472, 146, 504)
        wire(bias, 95, 504, 197, 504)
        label(bias, 72, 444)
        ground = joint(ref["S"], tail["S"], "0")
        for x in (72, 220):
            wire(ground, x, 519, x, 552)
        wire(ground, 72, 552, 220, 552)
        label(ground, 220, 552)
        if self.used != devices.keys() or {n for n, *_ in self.labels} != {w[0] for w in self.wires}:
            raise ValueError("Incomplete transistor or net drawing")

        self.dots = [(bias, 72, 472), (bias, 146, 504)]
        self.notes = [(220, 591, "Bodies connected to VDD (PMOS) and 0 (NMOS)")]
