import pya

from ..schematic.drawing import BG


class Canvas(pya.QSvgWidget):
    def __init__(self, parent, drawing, select):
        super().__init__(parent)
        self.drawing = drawing
        self.select = select
        self.focusPolicy = pya.Qt.StrongFocus
        self.selected, self.hover = {}, None
        self.setMinimumSize(min(420, drawing.width), max(360, int(drawing.height * 0.85)))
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
        scale = min(self.width / W, self.height / H)
        return (self.width-W*scale)/2, (self.height-H*scale)/2, scale

    def resizeEvent(self, event):
        self.redraw()

    def target(self, event):
        x, y, scale = self.placement()
        return self.drawing.hit((event.x()-x)/scale, (event.y()-y)/scale)

    def mousePressEvent(self, event):
        if event.button() == pya.Qt.LeftButton:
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

    def mouseMoveEvent(self, event):
        name = self.target(event)
        if name != self.hover:
            self.hover = name
            self.setCursor(pya.QCursor(pya.Qt.PointingHandCursor if name else pya.Qt.ArrowCursor))
            self.redraw()

    def leaveEvent(self, event):
        self.hover = None
        self.redraw()
