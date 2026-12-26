"""Run inside KLayout with the package installed in an isolated KLAYOUT_HOME."""
import os
from pathlib import Path
import traceback
import sys

import pya


def events():
    for _ in range(3):
        pya.Application.instance().process_events()


def click(canvas, x, y):
    left, top, scale = canvas.placement()
    point = pya.QPointF(left+x*scale, top+y*scale)
    event = pya.QMouseEvent(pya.QEvent.MouseButtonPress, point, pya.Qt.LeftButton,
                            pya.Qt.LeftButton, pya.Qt.NoModifier)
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
    panel.fit.click()
    panel.auto.checked = False
    full = panel.view.box()
    click(panel.canvas, 246, 184)
    assert list(panel.canvas.selected) == ["OUT"] and full == panel.view.box()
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
    window.create_view()
    panel.select("OUT")
    assert not panel.markers
    window.close_current_view()
    panel.select("IN")
    assert len(panel.markers) == 5
    print("PASS hide, reopen, switch_view", flush=True)
    if os.environ.get("NETLENS_OTA"):
        panel = open_project(root / "examples/telescopic_ota/project.json")
        events()
        assert len(panel.routes) == 15
        for name, x, y, _ in panel.canvas.drawing.labels:
            click(panel.canvas, x, y)
            assert list(panel.canvas.selected) == [name] and panel.markers, name
            if name == "NET10" and "NETLENS_SHOTS" in os.environ:
                assert window.grab().save(os.environ["NETLENS_SHOTS"] + "/ota.png")
        print("PASS ota_clicks", flush=True)


try:
    test_gui()
except Exception:
    traceback.print_exc()
    pya.Application.instance().exit(1)
else:
    print("PASS GUI", flush=True)
