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

- **SPICE** reads structural M, R, C and X instances for four-terminal transistors, resistors, capacitors and subcircuits. Use plain positional ports. A named subcircuit requires `circuit.top`. Use `circuit.models` such as `{"my_nfet":"NMOS","my_pfet":"PMOS"}` to map transistor types. Nested local names use a slash separator. Global ground is `0`. The reader ignores model and parameter values. It rejects unsupported directives including external includes and simulator controls. Node names within SPICE are case-insensitive. Use a comment starting with an asterisk or `.title` for a title. For decks with a free-text title on the first physical line set `circuit.first_line_title` to true. NetLens otherwise reads the first line as a statement and rejects ambiguous initial R or C values such as bare words. Enclose symbolic values in braces. Subcircuit ports stop before `PARAMS:` or the first assignment.
- **ALIGN** reads the flat top module's formal-to-actual pin mapping and primitive library in `1_topology`, then transformed pin rectangles in `2_primitives`. Set `circuit.units_um` to the primitive coordinate scale in micrometers. The supported naming convention is `template_Xn_Yn` with an optional numeric suffix. Repeated templates, arrays and arbitrary-angle placements are rejected. The optional `telescopic_ota` drawing is specific to the supplied example. Its M numbers follow the encoded block names and are inferred. Physical matching uses the primitive pin maps.
- **JSON** accepts explicit device terminal names. For example, a separate circuit file could contain the following.

```json
{
  "ports": ["A", "B"],
  "devices": [{"name": "R1", "kind": "R", "pins": {"+": "A", "-": "B"}}]
}
```

## ALIGN device highlighting

**TL;DR** KLayout supplies polygon operations and connectivity extraction. The optional [devices.json](../profiles/align_example/devices.json) in the technology profile names the recognition method and maps each role to a [layer](../profiles/align_example/layers.json). NetLens checks the actual channel geometry, transistor type and four terminal nets against ALIGN placement and topology. This is a targeted check. Full layout versus schematic (LVS) verification requires a process-specific rule deck.

For the bundled input pair, the schematic labels come from the block name. The local element names in the primitive are M1 and M2. Each unit has two fingers.

```text
Local column      X0   X1   X2   X3   X4   X5
ALIGN element     M1   M2   M1   M2   M1   M2
Schematic         M3   M4   M3   M4   M3   M4
Channel fingers   ||   ||   ||   ||   ||   ||
```

1. [unit_owners()](../python/netlens/adapters/align.py) reads `subinsts` keys such as `M1_X0_Y0` from each placed primitive in `2_primitives`. Columns must start at zero and be consecutive within a single row. Keep the complete original JSON files when linking your own ALIGN run.
2. [extract_devices()](../python/netlens/extraction.py) uses the `align_paired_fingers` rule. In this profile Nselect and Pselect identify polarity. Poly crossing Active with diffusion on both sides forms a candidate channel. Each Pc gate bridge must connect two fingers around a central drain with sources on the outside. Lisd connects diffusion and separate body taps to the CONTACT layer. The gate also reaches CONTACT through Pc.
3. NetLens transforms each contact into top-cell coordinates and checks the routed gate, drain, source and body nets. For M3 these are VINP, NET8, NET10 and 0 respectively. A unique match must agree with the placement owner. Only the channel polygons are highlighted, excluding edge dummies and shared diffusion.
4. [Inspector](../python/netlens/host/viewer.py) accepts symbol clicks, device names, generic block titles and Poly shape selections. Hover over the status text for the full instance path and column evidence. A conflict suppresses the affected block’s device overlays. Click its symbol to inspect the reason. Net selection remains available.

A profile without `devices.json` enables net probing alone. The existing `--check` command checks nets only. The viewer evaluates devices when opening a project. This recognizer assumes separate body tap regions and the paired-finger topology above. It does not verify sizes, extract well connectivity, or cover arbitrary flattened layouts, custom generators or multi-row units.

## Linking external runs

**TL;DR** Use a project template for the same design and technology. Link to the output in place. A bare layout opens in KLayout with its selected technology. Schematic cross-probing requires matching circuit data.

For an ALIGN run of the same telescopic amplifier, set the run directory when prompted. The example below expects the same top cell, primitive naming convention and process as the bundled design.

```sh
read -r -p "ALIGN work directory: " run
netlens add "$run/TELESCOPIC_OTA_0.gds" --pdk align_example \
  --name ota-run \
  --template examples/telescopic_ota/project.json \
  --circuit "$run"
netlens open ota-run --check
netlens open ota-run
```

For a SPICE example, use the bundled inverter as a template. These paths work directly from the repository root.

```sh
netlens add examples/inverter/routing.gds \
  --name inverter-demo \
  --template examples/inverter/project.json \
  --circuit examples/inverter/inverter.sp \
  --pdk template \
  --top INV
netlens open inverter-demo
```

The template selects the circuit reader, schematic style and circuit top. The `--top` option overrides only the layout top cell. If the netlist, pin locations or technology change between runs, point to the corresponding updated files and rerun the check. A layout link alone cannot update stale circuit evidence.

## Existing path-based workflows

**TL;DR** The separate `netlens-link` helper still prints a path for scripts and stores projects outside the catalog. Existing projects remain in their original locations.

```sh
project=$(netlens-link examples/inverter/routing.gds --name inverter-demo)
netlens --check "$project"
netlens "$project"
```

This helper defaults to `~/.local/share/netlens/` or `$XDG_DATA_HOME/netlens/`. Pass `--workspace` to choose another parent directory. For nickname-based opening, register the original GDS separately with `netlens add` and a PDK profile.

Repeat a legacy link command with `--template FILE` to add a schematic. For a changed project, pass `--update` to keep the previous version as `project.json.bak`. Move that backup before the next update.

## SPICE transistor wrappers

**TL;DR** Declare external four-terminal X primitives in a profile’s optional `spice_models.json` or in `circuit.models`. A project mapping overrides the profile. Local subcircuit definitions take precedence over wrapper mappings.

```json
{"foundry_n": "NMOS", "foundry_p": {"kind": "PMOS", "pins": "SGDB"}}
```

D, G, S and B mean drain, gate, source and body. String entries default to DGSB. The pins field specifies the X wrapper’s positional order. Ordinary M devices always use DGSB. Only map wrappers whose four terminals and type you have checked. This structural reader never loads simulation libraries.
