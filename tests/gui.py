"""Run inside KLayout with the package installed in an isolated KLAYOUT_HOME."""
import os
import json
from tempfile import TemporaryDirectory
from pathlib import Path
import traceback
import sys

import pya


def events():
    for _ in range(3):
        pya.Application.instance().process_events()


def click(canvas, x, y, ctrl=False):
    left, top, scale = canvas.placement()
    point = pya.QPointF(left+x*scale, top+y*scale)
    event = pya.QMouseEvent(pya.QEvent.MouseButtonPress, point, pya.Qt.LeftButton,
                            pya.Qt.LeftButton, pya.Qt.ControlModifier if ctrl else pya.Qt.NoModifier)
    pya.QApplication.sendEvent(canvas, event)
    events()


def select_shape(panel, layer, x):
    obj = pya.ObjectInstPath()
    obj.cv_index = panel.view.active_cellview_index
    obj.layer = panel.layout.find_layer(*layer)
    cell = panel.view.active_cellview().cell
    obj.top = cell.cell_index()
    obj.shape = next(s for s in cell.shapes(obj.layer).each() if s.bbox().center().x == x)
    panel.view.object_selection = [obj]
    # Programmatic selection does not emit the interactive mouse signal.
    panel.from_layout()
    events()


def test_gui():
    app = pya.Application.instance()
    window = app.main_window()
    print(app.version(), sys.version, flush=True)
    assert hasattr(pya, "_netlens_action") and window.menu().action("tools_menu.netlens_open")
    from netlens.host.viewer import open_project
    root = Path(__file__).resolve().parents[1]
    project = root / "examples/inverter/project.json"
    window.resize(1500, 940)
    window.show()
    timer = pya.QTimer(window)

    def pick_file():
        for w in pya.QApplication.topLevelWidgets():
            if w.visible and w.windowTitle == "Open NetLens project":
                w.setDirectory(str(project.parent))
                w.findChild("fileNameEdit").text = project.name
                w.accept()

    timer.timeout += pick_file
    timer.start(150)
    window.menu().action("tools_menu.netlens_open").trigger()
    timer.stop()
    panel = pya._netlens
    events()
    assert panel.active() and panel.canvas.visible and panel.canvas.renderer().isValid()
    for name, x, y, _ in panel.canvas.drawing.labels:
        click(panel.canvas, x, y)
        assert list(panel.canvas.selected) == [name], (name, panel.canvas.selected)
        assert len(panel.markers) == (5 if name in ("IN", "OUT") else 1)
    print("PASS package, open_menu, inverter_clicks", flush=True)
    panel.names.update({"alias1": "A&B", "alias2": "A&C"})
    panel.search.text = "A&"
    panel.find()
    assert panel.info.textFormat == pya.Qt.RichText
    assert panel.info.text == "A&amp;B, A&amp;C"
    panel.names.clear()
    panel.routes["OUT"].evidence.extend(["XI<0>/M1.D", "A&B"])
    panel.select("OUT")
    assert panel.info.toolTip.startswith("<qt>")
    assert "XI&lt;0&gt;/M1.D<br>A&amp;B" in panel.info.toolTip
    print("PASS escaped_hits, multiline_tooltip", flush=True)
    panel.fit.click()
    panel.auto.checked = False
    full = panel.view.box()
    click(panel.canvas, 246, 184)
    assert list(panel.canvas.selected) == ["OUT"] and full == panel.view.box()
    click(panel.canvas, 160, 270, ctrl=True)
    assert set(panel.canvas.selected) == {"IN", "OUT"} and len(panel.markers) == 10
    click(panel.canvas, 160, 270, ctrl=True)
    assert list(panel.canvas.selected) == ["OUT"] and len(panel.markers) == 5
    print("PASS ctrl_nets", flush=True)
    panel.keep.checked = True
    panel.search.text = "in"
    panel.find()
    events()
    assert len(set(panel.canvas.selected.values())) == 2 and len(panel.markers) == 10
    panel.clear.click()
    assert not panel.markers
    panel.keep.checked = False
    viewport, = [w for w in pya.QApplication.allWidgets()
                 if w.visible and w.objectName == "canvas"]
    point = panel.view.viewport_trans() * pya.DPoint(4.825, 2.25)
    pos = pya.QPointF(point.x, panel.view.viewport_height() - point.y)
    left, none = pya.Qt.LeftButton, pya.Qt.NoButton
    for kind, button, buttons in [(pya.QEvent.MouseMove, none, none),
                                  (pya.QEvent.MouseButtonPress, left, left),
                                  (pya.QEvent.MouseButtonRelease, left, none)]:
        event = pya.QMouseEvent(kind, pos, button, buttons, pya.Qt.NoModifier)
        pya.QApplication.sendEvent(viewport, event)
        events()
    assert len(panel.view.object_selection) == 1
    assert list(panel.canvas.selected) == ["OUT"], panel.info.text
    if "NETLENS_SHOTS" in os.environ:
        assert window.grab().save(os.environ["NETLENS_SHOTS"] + "/inverter.png")
    select_shape(panel, (3, 4), 1275)
    assert list(panel.canvas.selected) == ["IN"], panel.info.text
    print("PASS wire, fit, keep, search, clear, reverse_shape, reverse_label", flush=True)
    panel.dock.hide()
    assert not panel.markers
    panel = open_project(project)
    events()
    assert panel.active()
    tabs, width, dock = window.views(), panel.view.viewport_width(), panel.dock
    for _ in range(5):
        panel = open_project(project)
        events()
        assert window.views() == tabs and panel.dock == dock
        assert panel.view.viewport_width() == width, (width, panel.view.viewport_width())
    print("PASS reopen_stable", width, flush=True)
    window.create_view()
    panel.select("OUT")
    assert not panel.markers
    window.close_current_view()
    panel.select("IN")
    assert len(panel.markers) == 5
    print("PASS hide, reopen, switch_view", flush=True)
    panel = open_project(root / "examples/telescopic_ota/project.json")
    events()
    assert len(panel.routes) == 15
    for name, x, y, _ in panel.canvas.drawing.labels:
        click(panel.canvas, x, y)
        assert list(panel.canvas.selected) == [name] and panel.markers, name
        if name == "NET10" and "NETLENS_SHOTS" in os.environ:
            assert window.grab().save(os.environ["NETLENS_SHOTS"] + "/ota.png")
    print("PASS ota_clicks", flush=True)
    drawing = panel.canvas.drawing
    panel.reset()
    assert len(panel.devices) == 10 and "10/10 devices" in panel.info.text, panel.info.text
    for key, (name, x, y, w, h) in drawing.device_targets.items():
        click(panel.canvas, x+w/2, y+h/2)
        assert list(panel.canvas.selected) == [key], (name, panel.info.text)
        assert len(panel.markers) == len(panel.devices[key].shapes) > 0
    click(panel.canvas, 350, 390)
    assert list(panel.canvas.selected) == ["VINN"]
    panel.search.text = "m3"
    panel.find()
    events()
    assert "6 fingers" in panel.info.text and len(panel.markers) == 6
    panel.keep.checked = True
    click(panel.canvas, 302, 390)
    assert len(panel.markers) == 12 and len(set(panel.canvas.selected.values())) == 2
    if "NETLENS_SHOTS" in os.environ:
        assert window.grab().save(os.environ["NETLENS_SHOTS"] + "/pair.png")
    panel.clear.click()
    panel.keep.checked = False
    assert not panel.markers
    print("PASS device_clicks, device_search, keep_pair, clear_pair", flush=True)
    obj = pya.ObjectInstPath()
    obj.cv_index = panel.view.active_cellview_index
    obj.layer = panel.layout.find_layer(1, 0)
    cell = panel.view.active_cellview().cell
    obj.top = cell.cell_index()
    inst = next(i for i in cell.each_inst() if i.cell.name.startswith("DP_"))
    obj.append_path(pya.InstElement.new(inst))
    obj.shape = next(s for s in inst.cell.shapes(obj.layer).each() if s.bbox().center().x == 280)
    panel.view.object_selection = [obj]
    panel.from_layout()
    events()
    assert list(panel.canvas.selected) == [("X_M3_M4", "M1")], panel.info.text
    print("PASS reverse_poly", flush=True)
    check_multi_select(panel, window)
    check_wheel(panel, window)
    with TemporaryDirectory() as tmp:
        from netlens.link import linked_config
        live = Path(tmp) / "live.gds"
        live.write_bytes((project.parent / "routing.gds").read_bytes())
        cfg = live.with_suffix(".json")
        cfg.write_text(json.dumps(linked_config(live, project, None, None, None, nickname="run-01")))
        panel = open_project(cfg)
        events()
        assert "run-01" in panel.dock.windowTitle
        print("PASS nickname_title", flush=True)
        count = window.views()
        assert count == tabs + 2 and panel.routes["OUT"].status == "matched"
        changed = pya.Layout()
        changed.read(str(live))
        bridge = changed.top_cell().shapes(changed.find_layer(3, 0))
        bar = bridge.insert(pya.Box(1250, 2675, 4800, 2900))
        changed.write(str(live))
        panel = open_project(cfg)
        events()
        panel.keep.checked = True
        panel.select("VDD")
        panel.search.text = "no-such-name"
        panel.find()
        assert list(panel.canvas.selected) == ["VDD"]
        panel.select("OUT")
        assert list(panel.canvas.selected) == ["VDD", "OUT"]
        panel.keep.checked = False
        print("PASS keep_search_conflict", flush=True)
        select_shape(panel, (3, 0), 3025)
        assert "IN, OUT" in panel.info.text and panel.markers
        assert all(m.color == 0xffff4545 for m in panel.markers)
        print("PASS short_overlay", flush=True)
        bridge.erase(bar)
        changed.top_cell().shapes(changed.find_layer(3, 4)).clear()
        changed.write(str(live))
        panel = open_project(cfg)
        events()
        assert window.views() == count and panel.routes["OUT"].status == "unmapped"
        panel = open_project(project)
        events()
        assert window.views() == count and panel.routes["OUT"].status == "matched"
        print("PASS live_reload, switch_back", flush=True)


def check_wheel(panel, window):
    canvas = panel.canvas
    panel.auto.checked = False
    click(canvas, 114, 390)
    click(canvas, 220, 444, ctrl=True)
    selected = canvas.selected.copy()
    initial = canvas.placement()
    layout = panel.view.box()
    left, top, scale = initial
    anchor = pya.QPointF(left + 114*scale, top + 390*scale)

    def wheel(angle, pixels=0):
        event = pya.QWheelEvent(anchor, anchor, pya.QPoint(0, pixels), pya.QPoint(0, angle),
                                pya.Qt.NoButton, pya.Qt.NoModifier, pya.Qt.NoScrollPhase, False)
        pya.QApplication.sendEvent(canvas, event)
        events()
        x, y, z = canvas.placement()
        assert abs(x + 114*z - anchor.x) < 0.01 and abs(y + 390*z - anchor.y) < 0.01
        assert panel.view.box() == layout and canvas.selected == selected
        assert len(panel.markers) == 105 and canvas.renderer().isValid()

    wheel(120)
    assert abs(canvas.placement()[2] / scale - 1.25) < 0.001
    wheel(-120)
    assert canvas.placement() == initial
    wheel(-120)
    assert canvas.placement() == initial
    wheel(120 * 32)
    assert canvas.zoom == 16
    wheel(120)
    assert canvas.zoom == 16
    wheel(-120 * 32)
    assert canvas.placement() == initial
    wheel(0, 50)
    assert 1 < canvas.zoom < 1.25
    wheel(360)
    print("PASS wheel_anchor, wheel_limits, pixel_scroll, independent_zoom", flush=True)
    if "NETLENS_SHOTS" in os.environ:
        assert window.grab().save(os.environ["NETLENS_SHOTS"] + "/zoom.png")
    before = canvas.placement()
    moved = pya.QPointF(anchor.x + 47, anchor.y - 38)
    middle, none = pya.Qt.MiddleButton, pya.Qt.NoButton
    for kind, point, button, buttons in [
            (pya.QEvent.MouseButtonPress, anchor, middle, middle),
            (pya.QEvent.MouseMove, moved, none, middle),
            (pya.QEvent.MouseButtonRelease, moved, middle, none)]:
        event = pya.QMouseEvent(kind, point, button, buttons, pya.Qt.NoModifier)
        pya.QApplication.sendEvent(canvas, event)
        events()
    x, y, z = canvas.placement()
    assert abs(x-before[0]-47) < 0.01 and abs(y-before[1]+38) < 0.01
    assert z == before[2] and canvas.drag is None and canvas.selected == selected
    click(canvas, 114, 390, ctrl=True)
    assert list(canvas.selected) == ["NET10"]
    click(canvas, 220, 444, ctrl=True)
    assert not canvas.selected
    click(canvas, 114, 390)
    panel.fit_schematic.click()
    events()
    assert canvas.placement() == initial and list(canvas.selected) == [("X_M3_M4", "M1")]
    assert panel.view.box() == layout and len(panel.markers) == 6
    panel.auto.checked = True
    panel.reset()
    print("PASS middle_pan, zoom_hit_tests, fit_schematic", flush=True)


def check_multi_select(panel, window):
    # Offscreen Qt has no active window after the file picker closes.
    window.activateWindow()
    events()
    canvas = panel.canvas
    m3, m4 = ("X_M3_M4", "M1"), ("X_M3_M4", "M2")
    click(canvas, 114, 390)
    click(canvas, 302, 390, ctrl=True)
    assert list(canvas.selected) == [m3, m4] and len(panel.markers) == 12
    click(canvas, 220, 444, ctrl=True)
    initial = canvas.selected.copy()
    assert list(initial) == [m3, m4, "NET10"] and len(set(initial.values())) == 3
    assert len(panel.markers) == 111
    # KLayout returns opaque ARGB values in marker creation order.
    expected = [int("ff" + color[1:], 16) for key, color in initial.items()
                for _ in panel.targets[key].shapes]
    assert [m.color for m in panel.markers] == expected
    if "NETLENS_SHOTS" in os.environ:
        assert window.grab().save(os.environ["NETLENS_SHOTS"] + "/mixed.png")
    click(canvas, 302, 390, ctrl=True)
    assert canvas.selected == {m3: initial[m3], "NET10": initial["NET10"]}
    assert len(panel.markers) == 105 and "NET10" in panel.info.text
    click(canvas, 350, 390, ctrl=True)
    assert canvas.selected["VINN"] == initial[m4]
    assert canvas.selected["NET10"] == initial["NET10"]
    click(canvas, 302, 390)
    assert list(canvas.selected) == [m4] and len(panel.markers) == 6
    click(canvas, 302, 390, ctrl=True)
    assert not canvas.selected and not panel.markers
    print("PASS ctrl_devices, mixed_colors, stable_colors, replace, toggle_last", flush=True)
    panel.keep.checked = True
    click(canvas, 114, 390)
    click(canvas, 302, 390)
    click(canvas, 114, 390, ctrl=True)
    assert list(canvas.selected) == [m4] and panel.keep.checked
    click(canvas, 10, 10)
    assert not canvas.selected and not panel.markers
    panel.keep.checked = False
    for _, x, y, _ in canvas.drawing.labels:
        click(canvas, x, y, ctrl=True)
    assert len(set(canvas.selected.values())) == len(panel.routes) == 15
    assert canvas.hasFocus()
    event = pya.QKeyEvent(pya.QEvent.KeyPress, int(pya.Qt.Key_Escape), pya.Qt.NoModifier)
    pya.QApplication.sendEvent(pya.QApplication.focusWidget(), event)
    events()
    assert not canvas.selected and not panel.markers
    print("PASS ctrl_with_keep, blank_clear, palette_extension, escape_clear", flush=True)


try:
    test_gui()
except Exception:
    traceback.print_exc()
    pya.Application.instance().exit(1)
else:
    print("PASS GUI", flush=True)
