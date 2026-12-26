"""The only long-lived objects belong to the active NetLens panel."""
from html import escape
from pathlib import Path

import pya

from ..model import project
from ..extraction import extract, extract_devices, at_point
from ..schematic.drawing import make_drawing, GOLD
from .canvas import Canvas

COLORS = [GOLD, "#ff79ae", "#55ebff", "#a0fa7d", "#e799ff"]


def next_color(selected):
    """Reuse free palette slots, then choose bright, saturated colors."""
    used = set(selected.values())
    for color in COLORS:
        if color not in used:
            return color
    # An odd step visits every 24-bit RGB value before repeating.
    for i in range(1 << 24):
        rgb = (0xff5433 + i * 0x9e3779) & 0xffffff
        channels = (rgb >> 16, (rgb >> 8) & 255, rgb & 255)
        if max(channels) >= 215 and min(channels) <= 95:
            color = f"#{rgb:06x}"
            if color not in used:
                return color
    return GOLD


class Inspector:
    def __init__(self, window, design, view, routes, devices, drawing, dock=None):
        self.window, self.design, self.view = window, design, view
        self.layout = view.active_cellview().layout()
        self.routes, self.devices, self.markers = routes, devices, []
        self.targets = {**routes, **devices}
        self.names = {k: drawing.device_targets[k][0] for k in devices}
        self.dock = dock if dock is not None else pya.QDockWidget(window)
        nickname = design.config.get("registration", {}).get("nickname")
        self.dock.windowTitle = "NetLens  ·  " + (nickname + "  ·  " if nickname else "") + design.config["name"]
        self.dock.objectName = "netlens_inspector"
        panel = pya.QWidget(self.dock)
        box = pya.QVBoxLayout(panel)
        box.setContentsMargins(4, 4, 4, 6)
        bar = pya.QHBoxLayout()
        self.search = pya.QLineEdit(panel)
        self.search.placeholderText = "Find a net and press Enter"
        self.search.returnPressed += self.find
        if devices:
            self.search.placeholderText = "Find a net or device and press Enter"
        self.keep = pya.QCheckBox("Keep highlights" if devices else "Keep nets", panel)
        bar.addWidget(self.search)
        bar.addWidget(self.keep)
        box.addLayout(bar)
        self.canvas = Canvas(panel, drawing, self.select)
        self.canvas.toolTip = ("Wheel to zoom at the pointer. Middle-drag to pan. "
                               "Ctrl-click toggles highlights. Escape clears them.")
        box.addWidget(self.canvas, 1)
        self.info = pya.QLabel(panel)
        self.info.textFormat = pya.Qt.RichText
        self.info.setAlignment(pya.Qt.AlignCenter)
        self.info.setStyleSheet("font-size: 12px;")
        self.info.wordWrap = True
        box.addWidget(self.info)
        controls = pya.QHBoxLayout()
        self.auto = pya.QCheckBox("Auto zoom", panel)
        self.auto.checked = True
        self.fit_schematic = pya.QPushButton("Fit schematic", panel)
        self.fit_schematic.clicked += self.canvas.fit_drawing
        self.fit = pya.QPushButton("Fit layout", panel)
        self.clear = pya.QPushButton("Clear", panel)
        self.fit.clicked += self.fit_all
        self.clear.clicked += self.reset
        for button in (self.auto, self.fit_schematic, self.fit, self.clear):
            controls.addWidget(button)
        box.addLayout(controls)
        self.dock.setWidget(panel)
        if dock is None:
            window.addDockWidget(pya.Qt.LeftDockWidgetArea, self.dock, pya.Qt.Horizontal)
        else:
            self.dock.show()
        self.timer = pya.QTimer(panel)
        self.timer.singleShot = True
        self.timer.timeout += self.size_panel if dock is None else self.fit_all
        self.timer.start(0)
        self.dock.visibilityChanged += self.visibility
        view.on_cellview_changed += self.reset
        view.on_selection_changed += self.from_layout
        window.on_current_view_changed += self.reset
        self.reset()

    def dispose(self):
        self.timer.stop()
        self.markers.clear()
        self.window.on_current_view_changed -= self.reset
        if not self.view._destroyed():
            self.view.on_cellview_changed -= self.reset
            self.view.on_selection_changed -= self.from_layout
        self.dock.visibilityChanged -= self.visibility
        self.dock.widget.hide()
        self.dock.widget.deleteLater()

    def size_panel(self):
        self.window.resizeDocks([self.dock], [min(470, int(self.window.width*.34))], pya.Qt.Horizontal)
        self.fit_all()

    def visibility(self, visible):
        if not visible:
            self.reset()

    def active(self):
        if self.view._destroyed() or self.window.current_view() != self.view:
            return False
        cv = self.view.active_cellview()
        return (cv.is_valid() and cv.layout() == self.layout and not cv.is_dirty() and cv.cell is not None
                and cv.cell.name == self.design.config["top"])

    def reset(self, *args):
        self.select(None)

    def fit_all(self, *args):
        if self.active():
            self.zoom(self.routes)

    def zoom(self, names):
        bounds = pya.DBox()
        for name in names:
            for _, poly in self.targets[name].visible_shapes:
                bounds += poly.bbox()
        if not bounds.empty():
            self.view.zoom_box(bounds.enlarged(max(.12, .09*max(bounds.width(), bounds.height()))))

    def find(self, *args):
        query = self.search.text.strip()
        names = {n: n for n in self.routes}
        names.update(self.names)
        exact = [key for key, label in names.items() if query.casefold() == label.casefold()]
        hits = exact or [key for key, label in names.items() if query.casefold() in label.casefold()]
        if query in self.routes:
            self.select(query)
        elif len(hits) == 1:
            self.select(hits[0])
        else:
            self.info.text = escape(", ".join(names[k] for k in hits[:12])) if hits else "No match"

    def from_layout(self, *args):
        if not self.active() or not self.dock.visible:
            return
        selection = list(self.view.each_object_selected())
        if len(selection) != 1 or selection[0].is_cell_inst():
            return
        obj = selection[0]
        if obj.cv_index != self.view.active_cellview_index:
            return
        shape = obj.shape
        if shape.is_text():
            self.select(shape.text_string if shape.text_string in self.routes and
                        obj.layer in self.label_indices() and obj.path_length() == 0 else None)
            return
        if not (shape.is_box() or shape.is_polygon() or shape.is_path()):
            self.reset()
            return
        # A bounding-box center can belong to an unrelated wire inside a bend.
        polygon = shape.polygon
        center = polygon.bbox().center()
        if not polygon.inside(center):
            center = next(polygon.each_point_hull())
        point = (obj.trans() * center).to_dtype(self.layout.dbu)
        hits = at_point(self.routes, point, obj.layer, diagnostics=True)
        if len(hits) > 1 and all(self.routes[n].errors for n in hits):
            self.select(hits[0])
            self.info.text = "<b>Conflicting nets</b> · " + escape(", ".join(hits))
            return
        if not hits and self.devices:
            # The center of a long poly line may lie outside its channel.
            placed = polygon.transformed(obj.trans()).to_dtype(self.layout.dbu)
            hits = [key for key, device in self.devices.items()
                    if any(layer == obj.layer and placed.inside(channel.bbox().center())
                           for layer, channel in device.shapes)]
        self.select(hits[0] if len(hits) == 1 else None)
        if len(hits) != 1:
            self.info.text = "Ambiguous or unmapped shape"

    def label_indices(self):
        return [self.layout.find_layer(*self.design.layers[k]) for k in self.design.rules["labels"]]

    def select(self, name, *, toggle=False):
        active = self.active()
        selected = self.canvas.selected
        if not active or not name or not (toggle or self.keep.checked):
            selected.clear()
        elif toggle and name in selected:
            del selected[name]
            name = next(reversed(selected), None)
        self.markers.clear()
        self.info.toolTip = ""
        if not active:
            self.info.text = "Return to the original top cell or reopen the project after edits."
        elif not name:
            count = sum(r.status == "matched" for r in self.routes.values())
            message = "Select a net or a routed shape."
            devices = str(len(self.design.circuit.devices))
            if self.devices:
                message = "Select a device, net or layout shape."
                matched = sum(d.status == "matched" for d in self.devices.values())
                devices = f"{matched}/{len(self.devices)}"
            self.info.text = (f"{message}<br>{devices} devices"
                              f" · {count}/{len(self.routes)} nets matched")
        else:
            route = self.targets[name]
            if route.diagnostic_shapes:
                shared = any(error.startswith("Shared route:") for error in route.errors)
                selected[name] = "#ff4545" if shared else "#ff942e"
            elif route.status == "matched" and name not in selected:
                selected[name] = next_color(selected)
            elif route.status != "matched" and not (toggle or self.keep.checked):
                selected.clear()
            if name in self.devices:
                unit = "fingers"
                label = self.names[name]
                detail = route.errors or route.evidence[:1]
                hint = ["/".join(name)] + route.errors + route.evidence
            else:
                unit, label = "shapes", name
                detail = route.errors or route.hints or self.design.circuit.terminals(name)
                hint = detail + route.evidence
            self.info.text = (f"<b>{escape(label)}</b> · {route.status} · {len(route.visible_shapes)} {unit}<br>"
                              + escape("  ".join(detail[:3])))
            self.info.toolTip = "<qt>" + "<br>".join(escape(line) for line in hint) + "</qt>"
            if self.auto.checked and selected:
                self.zoom(selected)
        for net, color in selected.items():
            for _, poly in self.targets[net].visible_shapes:
                marker = pya.Marker(self.view)
                marker.set_polygon(poly)
                marker.color = int(color[1:], 16)
                marker.dither_pattern = 0 if net in self.devices else 3
                marker.line_width = 2
                marker.halo = True
                self.markers.append(marker)
        self.canvas.redraw()


def routing_view(view, design):
    """Apply project-local display settings without changing global preferences."""
    view.set_config("background-color", "#101824")
    view.set_config("grid-visible", "false")
    view.set_config("text-color", "#f7f1bd")
    names = {tuple(pair): name for name, pair in design.layers.items()}
    rules = design.device_rules
    hidden = {rules[k] for k in ("gate_bridge", "diffusion_contact", "NMOS", "PMOS")} if rules else set()
    palette = [0x76a8c8, 0x66cabb, 0xc191e3, 0x749fed, 0xee9473, 0x88a391]
    for i, node in enumerate(view.each_layer()):
        pair = node.source_layer, node.source_datatype
        name = names.get(pair)
        node.visible = bool(name) and name not in hidden
        if name:
            node.name = f"{name}  {pair[0]}/{pair[1]}"
            color = 0xfff1be if name in design.rules["labels"] else palette[i % len(palette)]
            node.frame_color = color
            node.fill_color = color
            node.dither_pattern = 3 if name in design.rules["conductors"] else 0
            if name in (rules.get("poly"), rules.get("active")):
                node.dither_pattern = 3
                node.frame_color = node.fill_color = 0x566779


def open_project(path):
    design = project(path)
    drawing = make_drawing(design)
    window = pya.Application.instance().main_window()
    previous = getattr(pya, "_netlens", None)
    identity = Path(path).resolve()
    # Reuse only our own clean, single-layout tab. Never replace user edits.
    tabs = getattr(previous, "tabs", {}).copy()
    tabs = {key: v for key, v in tabs.items() if not v._destroyed()}
    view = tabs.get(identity)
    reuse = (view is not None and view.cellviews() == 1 and not view.is_dirty()
             and Path(view.active_cellview().filename()).resolve() == design.layout)
    if reuse:
        window.current_view_index = next(i for i in range(window.views()) if window.view(i) == view)
        view.reload_layout(0)
        cv = view.active_cellview()
    else:
        cv = window.load_layout(str(design.layout), 1)
    try:
        layout = cv.layout()
        top = layout.cell(design.config["top"])
        if top is None:
            raise ValueError("Unknown layout top cell")
        cv.cell = top
        routes = extract(pya, layout, design)
        devices = extract_devices(pya, layout, design, routes)
        view = window.current_view()
        view.max_hier()
        if design.config.get("routing_view"):
            routing_view(view, design)
        if "display" in design.config:
            view.load_layer_props(str(design.root / design.config["display"]))
    except Exception:
        if not reuse:
            window.close_current_view()
        raise
    if previous:
        previous.dispose()
    pya._netlens = Inspector(window, design, view, routes, devices, drawing,
                             previous.dock if previous else None)
    tabs[identity] = view
    pya._netlens.tabs = tabs
    return pya._netlens


def choose(*args):
    window = pya.Application.instance().main_window()
    path = pya.QFileDialog.getOpenFileName(window, "Open NetLens project", "", "NetLens project (*.json)")
    if path:
        try:
            open_project(path)
        except Exception as error:
            pya.MessageBox.warning("NetLens", str(error), pya.MessageBox.Ok)


def register():
    if hasattr(pya, "_netlens_action"):
        return
    action = pya.Action()
    action.title = "NetLens – Open project…"
    action.on_triggered += choose
    menu = pya.Application.instance().main_window().menu()
    menu.insert_item("tools_menu.end", "netlens_open", action)
    pya._netlens_action = action
