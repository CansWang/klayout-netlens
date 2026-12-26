"""Generate a tiny teaching layout with four isolated routes and two via stacks."""
from pathlib import Path
import klayout.db as db

layout = db.Layout()
layout.dbu = 0.001
top = layout.create_cell("INV")


def rect(layer, *xy):
    top.shapes(layout.layer(layer, 0)).insert(db.Box(*xy))


def label(layer, name, x, y):
    top.shapes(layout.layer(layer, 4)).insert(db.Text(name, x, y))


for y, name in [(0, "0"), (6000, "VDD")]:
    rect(1, 0, y, 6000, y+350)
    label(1, name, 600, y+175)
for y in (1300, 4700):
    rect(1, 1100, y, 2300, y+350)
    rect(1, 3800, y, 5000, y+350)
    for x in (1100, 4650):
        rect(2, x+50, y+50, x+300, y+300)
for x, name in [(1100, "IN"), (4650, "OUT")]:
    rect(3, x, 1300, x+350, 5050)
    label(3, name, x+175, 3175)
options = db.SaveLayoutOptions()
options.gds2_write_timestamps = False
layout.write(str(Path(__file__).with_name("routing.gds")), options)
