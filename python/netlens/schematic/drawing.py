from html import escape

W, H = 440, 606
GOLD = "#ffdc54"
INK = "#dce9f5"
BG = "#101824"


class Drawing:
    """Shared wire geometry for rendering and hit testing."""
    width, height = W, H

    def __init__(self, ports):
        self.ports = ports
        self.device_targets = {}
        self.wires, self.labels, self.symbols = [], [], []
        self.dots, self.notes, self.boxes = [], [], []

    def label(self, name, x, y):
        self.labels.append((name, x, y, max(44, 10 * len(name) + 16)))

    def symbol(self, key, x, y, side, kind, name):
        self.symbols.append((x, y, side, kind, name))
        # Leave space for the adjacent gate wire and its net label.
        edge = 32 if kind == "PMOS" else 27
        self.device_targets[key] = (name, x-(42 if side == 1 else edge), y-20, 42+edge, 40)

    def hit(self, x, y):
        for name, u, v, width in self.labels:
            if abs(x-u) <= width/2+3 and abs(y-v) <= 16:
                return name
        for name, a, b, c, d in self.wires:
            if min(a,c)-7 <= x <= max(a,c)+7 and min(b,d)-7 <= y <= max(b,d)+7:
                return name
        for key, (_, a, b, w, h) in self.device_targets.items():
            if a <= x <= a+w and b <= y <= b+h:
                return key
        return None

    def svg_content(self, selected, hover):
        def color(net):
            if net in selected:
                return selected[net]
            if net == hover:
                return "#ffffff"
            return "#64e2cf" if net in self.ports else "#9fb8f5"

        parts = ['<g font-family="DejaVu Sans" font-size="14" text-anchor="middle">']
        for net, x, y, u, v in self.wires:
            width = 4 if net in selected else 2
            parts.append(f'<path d="M{x} {y} L{u} {v}" stroke="{color(net)}" stroke-width="{width}"/>')
        for x, y, side, kind, name in self.symbols:
            parts.append(f'<g transform="translate({x},{y}) scale({side},1)" stroke="{INK}" fill="none">'
                         '<path d="M0 -15 H16 V15 H0 M16 -20 V20 M23 -18 V18" stroke-width="2.6"/>')
            if kind == "PMOS":
                parts.append('<circle cx="27.5" cy="0" r="4.5" stroke-width="2"/>')
            parts.append(f'</g><text x="{x-side*24}" y="{y+5}" fill="{INK}">{escape(name)}</text>')
        for net, x, y in self.dots:
            parts.append(f'<circle cx="{x}" cy="{y}" r="4" fill="{color(net)}"/>')
        for name, x, y, width in self.labels:
            c = color(name)
            fill, text = (c, BG) if name in selected else ("#182a3c", c)
            parts.append(f'<rect x="{x-width/2}" y="{y-13}" width="{width}" height="26" rx="5" '
                         f'fill="{fill}" stroke="{c}"/>'
                         f'<text x="{x}" y="{y+5}" font-weight="bold" fill="{text}">{escape(name)}</text>')
        for x, y, width, height in self.boxes:
            parts.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" '
                         f'fill="#182a3c" stroke="#496782" rx="6"/>')
        for x, y, text in self.notes:
            parts.append(f'<text x="{x}" y="{y}" fill="#c4d6eb" font-size="13">{escape(text)}</text>')
        for key, (_, x, y, w, h) in self.device_targets.items():
            if key in selected or key == hover:
                c = color(key)
                parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" '
                             f'stroke="{c}" stroke-width="2" fill="{c}" fill-opacity="0.14"/>')
        return "".join(parts) + "</g>"


def make_drawing(project):
    drawing = _drawing(project)
    if not project.device_rules:
        drawing.device_targets.clear()
    return drawing


def _drawing(project):
    circuit = project.circuit
    if project.config.get("drawing") == "telescopic_ota":
        from .telescopic import Telescopic
        return Telescopic(circuit.devices, circuit.ports)
    if project.config.get("drawing", "auto") != "auto":
        raise ValueError("Unknown drawing template")
    d = Drawing(circuit.ports)
    # Recognize an inverter by topology, independent of device names.
    by_type = {kind: (key, pins) for key, (kind, pins) in circuit.devices.items()}
    if len(circuit.devices) == 2 and set(by_type) == {"PMOS", "NMOS"}:
        (pkey, p), (nkey, n) = by_type["PMOS"], by_type["NMOS"]
        if (set(p) == set(n) == set("DGSB") and p["G"] == n["G"] and p["D"] == n["D"]
                and p["S"] == p["B"] and n["S"] == n["B"] and len(circuit.nets) == 4
                and len({p["S"], n["S"], p["D"], p["G"]}) == 4
                and max(map(len, circuit.nets)) <= 10 and max(len(pkey[1]),len(nkey[1])) <= 10):
            d.height = 440
            d.symbol(pkey, 246, 136, -1, "PMOS", pkey[1])
            d.symbol(nkey, 246, 304, -1, "NMOS", nkey[1])
            d.wires = [(p["S"], 246, 60, 246, 121), (n["S"], 246, 319, 246, 380),
                       (p["D"], 246, 151, 246, 289), (p["D"], 246, 220, 360, 220),
                       (p["G"], 160, 136, 214, 136), (p["G"], 160, 304, 223, 304),
                       (p["G"], 160, 136, 160, 304), (p["G"], 78, 220, 160, 220)]
            d.dots = [(p["D"], 246, 220), (p["G"], 160, 220)]
            for name, x, y in [(p["S"], 246, 60), (n["S"], 246, 380),
                               (p["G"], 78, 220), (p["D"], 360, 220)]:
                d.label(name, x, y)
            d.notes.append((220, 426, "Bodies tied to sources"))
            return d

    # General fallback uses named connections, including every body pin.
    longest = max(len("/".join(filter(None, key))) + len(kind)
                  for key, (kind, pins) in circuit.devices.items())
    box_width = max(148, 9 * longest + 36,
                    max(len(k)*10+24 for _, pins in circuit.devices.values() for k in pins))
    half = max(64, max(map(len, circuit.nets))*5+12)
    d.width = box_width + 2*half + 108
    y = 18
    for key, (kind, pins) in circuit.devices.items():
        title = "/".join(filter(None, key)) + " · " + kind
        h = 40 + len(pins)*36
        d.boxes.append((18, y, box_width, h))
        d.device_targets[key] = ("/".join(filter(None, key)), 18, y, box_width, h)
        d.notes.append((18+box_width/2, y+24, title))
        for i, (pin, name) in enumerate(pins.items()):
            line = y+51+36*i
            d.notes.append((18+box_width/2, line+4, pin))
            d.wires.append((name, 18+box_width, line, d.width-half-18, line))
            d.label(name, d.width-half-18, line)
        y += h+20
    d.height = y
    return d
