import pya

from ..schematic.drawing import BG


class Canvas(pya.QSvgWidget):
    def __init__(self, parent, drawing, select):
        super().__init__(parent)
        self.drawing = drawing
        self.select_net = select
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
            self.select_net(self.target(event))

    def mouseMoveEvent(self, event):
        name = self.target(event)
        if name != self.hover:
            self.hover = name
            self.setCursor(pya.QCursor(pya.Qt.PointingHandCursor if name else pya.Qt.ArrowCursor))
            self.redraw()

    def leaveEvent(self, event):
        self.hover = None
        self.redraw()
