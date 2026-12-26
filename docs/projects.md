# Adapting NetLens

**TL;DR** Copy the [inverter project](../examples/inverter/project.json) and [profile folder](../profiles/template/). Set the layout, top cell, circuit and technology paths. JSON is a text format for structured data. Paths are resolved from the project file's parent directory.

## How the files interact

**TL;DR** Readers produce a common circuit model. The renderer and the physical extractor independently use the model's exact net names.

```text
  SPICE, ALIGN or JSON → Circuit → schematic labels and wires
                            │                ↕
  profile + layout → conductor clusters → Route per name → temporary markers
```

1. [project()](../python/netlens/model.py) reads the profile and circuit. The layout top cell is `top`. An optional `circuit.top` names the source subcircuit.
2. [extract()](../python/netlens/extraction.py) connects intersecting shapes on each conductor and joins layers through configured vias. A via is a physical contact between layers. It uses top-cell text, placed ALIGN pins and optional explicit points to associate a circuit net with a conducting region.
3. [Inspector](../python/netlens/host/viewer.py) draws the matched shapes. For example, the inverter's OUT label picks up two horizontal conductors, two vias and one vertical conductor. Picking a shape uses both its layer and its position, so routes crossing on different layers remain distinct.

## Profile rules

**TL;DR** Edit `layers.json` and `connectivity.json` together. The [ALIGN example](../profiles/align_example/) illustrates six metal layers.

- `layers` maps symbolic names to distinct pairs of nonnegative integers representing GDS layer and datatype.
- `conductors` names layers with physical wiring. Each `vias` entry lists lower metal, via layer and upper metal. Use `direct` pairs for touching layers that require no via.
- `labels` maps text layers to their physical conductors. Matching is exact and case-sensitive. Internal nets without labels need placement data or explicit anchors.
- Set `routing_view` to true for project-local routing colors and to hide unrelated layers. An optional `display` points to a KLayout layer-properties file with a .lyp extension. It controls appearance only.
- Add an optional `anchors` array to the project. Each point is measured in micrometers in top-cell coordinates. For example, the inverter output route contains the point below.

```json
{"anchors": [{"net": "OUT", "layer": "M2", "xy_um": [4.825, 2.25]}]}
```

## Circuit inputs

**TL;DR** Set `circuit.format` to `spice`, `align` or `json`. A netlist describes connections. It usually carries no physical routing locations.

- **SPICE** reads structural M, R, C and X instances for four-terminal transistors, resistors, capacitors and subcircuits. Use plain positional ports. A named subcircuit requires `circuit.top`. Use `circuit.models` such as `{"my_nfet":"NMOS","my_pfet":"PMOS"}` to map transistor types. Nested local names use a slash separator. Global ground is `0`. The reader ignores model and parameter values. It rejects unsupported directives including external includes and simulator controls. Use a comment starting with an asterisk for a title.
- **ALIGN** reads the flat top module's formal-to-actual pin mapping and primitive library in `1_topology`, then transformed pin rectangles in `2_primitives`. Set `circuit.units_um` to the primitive coordinate scale in micrometers. The supported naming convention is `template_Xn_Yn` with an optional numeric suffix. Repeated templates, arrays and arbitrary-angle placements are rejected. The optional `telescopic_ota` drawing is specific to the supplied example. Its M numbers follow the encoded block names and are inferred. Physical matching uses the primitive pin maps.
- **JSON** accepts explicit device terminal names. For example, a separate circuit file could contain the following.

```json
{
  "ports": ["A", "B"],
  "devices": [{"name": "R1", "kind": "R", "pins": {"+": "A", "-": "B"}}]
}
```
