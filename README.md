# NetLens for KLayout

**TL;DR** Open the included telescopic amplifier and click a schematic wire to see its route in KLayout. Select a layout shape to find the net in the schematic. Both examples run directly from this repository.

GDS is the chip layout file. A net is a set of electrically connected terminals. OTA means operational transconductance amplifier.

## Try the amplifier

**TL;DR** Run these commands from the repository root in your activated NetLens environment. You need the desktop KLayout application on your path for the last command.

```sh
netlens --check examples/telescopic_ota/project.json
netlens examples/telescopic_ota/project.json
```

Expect **15 matched nets**. Click **NET10** to see an internal connection between the input pair and the tail transistor. Try **Keep nets** with **VOUTN** and **VOUTP** to compare the two outputs. **Clear** removes the overlays.

The [amplifier folder](examples/telescopic_ota/) contains the actual GDS from a hypothetical process and the circuit and placement evidence needed for all 15 nets. For a smaller example, run `netlens examples/inverter/project.json`.

## First installation or upgrade

**TL;DR** Start here for a new checkout. If you already have the Conda environment, use the second block to install or refresh both commands.

```sh
git clone https://github.com/CansWang/klayout-netlens.git
cd klayout-netlens
conda env create -f environment.yml
```

```sh
conda activate netlens
python -m pip install --no-deps --no-build-isolation -e .
netlens --check examples/telescopic_ota/project.json
netlens examples/telescopic_ota/project.json
```

Conda supplies the Python layout engine for checks. Install desktop KLayout separately for interactive use. Set `NETLENS_KLAYOUT` to choose its executable. See [Rocky Linux 9.7 without sudo](docs/rocky.md).

## Keep your own layouts outside Git

**TL;DR** Leave the GDS where your layout tool generates it. Run `netlens-link` to create a symbolic link, a local pointer that follows the source file when the tool replaces it.

Try the workflow with the bundled amplifier. Run this from the repository root.

```sh
project=$(netlens-link examples/telescopic_ota/TELESCOPIC_OTA_0.gds --name ota-demo)
netlens --check "$project"
netlens "$project"
```

The command prints the project path. By default it creates the following files under `~/.local/share/netlens/`, or `$XDG_DATA_HOME/netlens/` if set.

```text
ota-demo/
├── TELESCOPIC_OTA_0.gds → original layout file
└── project.json          local settings referencing the circuit and technology
```

For a layout from another tool, paste this command and enter the GDS path when prompted.

```sh
read -r -p "GDS path: " gds
netlens-link "$gds" --open
```

A matching adjacent `project.json` enables schematic cross-probing. A bare GDS opens in KLayout for layout inspection. To add the schematic, supply a compatible project with `--template` and the matching circuit with `--circuit`. See [linking external runs](docs/projects.md#linking-external-runs).

Repeat an identical command to reuse a link. Choose a new `--name` if a folder already contains a different project. Reopen after a layout change. Moving or deleting the source breaks the link. NetLens never copies the layout into Git or writes to the source file.

## Configure and test

**TL;DR** Start with the [technology template](profiles/template/). Run `tools/test` for the Python tests and both offscreen KLayout examples.

- [Project and circuit formats](docs/projects.md) cover structural SPICE, ALIGN and JSON. The inverter and OTA have wired drawings. Other circuits use blocks with named terminals.
- [Technology profiles](profiles/) define metal layers, vias and labels separately from code. NetLens checks known connection points. A matched label alone cannot verify every transistor connection.
- For a permanent **Tools → NetLens – Open project…** menu on Linux, run the following once from this checkout and restart KLayout. The command-line launcher works independently.

```sh
salt="${KLAYOUT_HOME:-$HOME/.klayout}/salt"
mkdir -p "$salt"
ln -sT "$PWD" "$salt/netlens"
```

Remove only this link with `unlink "$salt/netlens"` after confirming its target. The test runner uses a private KLayout home under `TMPDIR` and prints its log location. Set `NETLENS_SHOTS` to an existing directory to save screenshots.
