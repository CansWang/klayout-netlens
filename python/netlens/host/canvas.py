import pya

from ..schematic.drawing import BG


class Canvas(pya.QSvgWidget):
    def __init__(self, parent, drawing, select):
        super().__init__(parent)
        self.drawing = drawing
        self.select = select
        self.focusPolicy = pya.Qt.StrongFocus
        self.selected, self.hover = {}, None
        self.zoom = 1.0
        self.center = drawing.width / 2, drawing.height / 2
        self.drag = None
        self.setMinimumSize(min(360, drawing.width), 200)
        self.setSizePolicy(pya.QSizePolicy.Expanding, pya.QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.redraw()

    def redraw(self):
        x, y, scale = self.placement()
        doc = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{self.height}">'
               f'<rect width="{self.width}" height="{self.height}" fill="{BG}"/>'
               f'<g transform="translate({x},{y}) scale({scale})">'
               + self.drawing.svg_content(self.selected, self.hover) + '</g></svg>')
        if not self.renderer().load(pya.QXmlStreamReader(doc)):
            raise ValueError("Cannot render schematic")
        self.update()

    def placement(self):
        W, H = self.drawing.width, self.drawing.height
        scale = min(self.width / W, self.height / H) * self.zoom
        cx, cy = self.center
        return self.width/2 - cx*scale, self.height/2 - cy*scale, scale

    def fit_drawing(self, *args):
        self.zoom = 1.0
        self.center = self.drawing.width / 2, self.drawing.height / 2
        self.hover = self.drag = None
        self.unsetCursor()
        self.redraw()

    def move_center(self, x, y):
        # Keep some of the schematic in reach, even at extreme pan distances.
        self.center = (max(0, min(x, self.drawing.width)),
                       max(0, min(y, self.drawing.height)))

    def wheelEvent(self, event):
        steps = event.angleDelta().y / 120 or event.pixelDelta().y / 100
        if not steps:
            event.ignore()
            return
        event.accept()
        old_scale = self.placement()[2]
        # One notch magnifies by 25%. Allow tall block drawings to reach
        # readable scale even when the entire design fits in a small dock.
        limit = max(16, 4 * self.zoom / old_scale)
        zoom = min(limit, self.zoom * 1.25 ** max(-32, min(steps, 32)))
        if zoom <= 1.000001:
            self.fit_drawing()
            return
        pos = event.position() if hasattr(event, "position") else event.posF()
        self.zoom = zoom
        # Solve for the new center with the same drawing point under the mouse.
        delta = 1 / old_scale - 1 / self.placement()[2]
        cx, cy = self.center
        self.move_center(cx + (pos.x - self.width/2) * delta,
                         cy + (pos.y - self.height/2) * delta)
        self.hover = self.target(event)
        self.redraw()

    def resizeEvent(self, event):
        self.redraw()

    def target(self, event):
        x, y, scale = self.placement()
        pos = event.position() if hasattr(event, "position") else event.pos()
        return self.drawing.hit((pos.x-x)/scale, (pos.y-y)/scale)

    def mousePressEvent(self, event):
        if event.button() == pya.Qt.MiddleButton and self.zoom > 1:
            self.drag = event.x(), event.y()
            self.hover = None
            self.setCursor(pya.QCursor(pya.Qt.ClosedHandCursor))
            self.redraw()
        elif event.button() == pya.Qt.LeftButton:
            self.setFocus()
            # KLayout wraps Qt flags as objects, even a zero flag is truthy.
            toggle = int(event.modifiers & pya.Qt.ControlModifier) != 0
            self.select(self.target(event), toggle=toggle)

    def event(self, event):
        # Claim Escape before KLayout's global cancel shortcut consumes it.
        if (event.type() == pya.QEvent.ShortcutOverride and self.selected
                and event.key() == int(pya.Qt.Key_Escape)):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if event.key() == int(pya.Qt.Key_Escape):
            self.select(None)
            event.accept()
        else:
            event.ignore()

    def mouseReleaseEvent(self, event):
        if event.button() == pya.Qt.MiddleButton and self.drag is not None:
            self.drag = None
            self.unsetCursor()
            self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            scale = self.placement()[2]
            cx, cy = self.center
            self.move_center(cx + (self.drag[0]-event.x())/scale,
                             cy + (self.drag[1]-event.y())/scale)
            self.drag = event.x(), event.y()
            self.redraw()
            return
        name = self.target(event)
        if name != self.hover:
            self.hover = name
            self.setCursor(pya.QCursor(pya.Qt.PointingHandCursor if name else pya.Qt.ArrowCursor))
            self.redraw()

    def leaveEvent(self, event):
        self.hover = None
        self.redraw()
