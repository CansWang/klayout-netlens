# NetLens

**TL;DR** Click a wire in a schematic to find its route in KLayout. Select a routed shape with KLayout's Select tool to find its net in the schematic. NetLens opens the project in a new tab and overlays temporary markers. It never writes the layout.

## Run a project

**TL;DR** Use Conda for development and the command line. KLayout supplies its own Python and Qt window toolkit for the interactive panel.

From the repository root, create the environment once.

```sh
conda env create -f environment.yml
conda activate netlens
python -m pip install --no-deps --no-build-isolation -e .
```

With the environment active, try the self-contained inverter. The sample uses a SPICE circuit description and a tiny GDS layout file with four illustrative routes. Its geometry is intended to test routing, without physical transistors.

```sh
netlens --check examples/inverter/project.json
netlens examples/inverter/project.json
```

The first command returns a nonzero exit status if any net lacks a unique route. The interactive command uses the desktop `klayout` executable on your path. Set `NETLENS_KLAYOUT` or use `--klayout /path/to/klayout` to select another version. The Python package installed by Conda's pip step provides the layout engine for checks. The desktop application is installed separately. See [Rocky Linux without sudo](docs/rocky.md).

Select **OUT**, then turn on **Keep nets** and select **IN**. **Auto zoom** fits the selected routes together. **Fit layout** frames all matched routes. **Clear** removes the overlays. Enter a full net name or a unique substring in the search field. Hover over the results text for terminal names and mapping evidence.

For the optional telescopic operational transconductance amplifier (OTA), place the existing ALIGN work directory at `../layout-inspection/work` relative to the repository, or adjust the paths in a local project copy.

```sh
netlens examples/telescopic_ota/project.json
```

## Install as a KLayout add-on

**TL;DR** For a permanent menu entry on Linux, link this checkout into KLayout's per-user Salt package directory and restart KLayout. The command-line launcher also works independently of this step.

```sh
salt="${KLAYOUT_HOME:-$HOME/.klayout}/salt"
mkdir -p "$salt"
ln -sT "$PWD" "$salt/netlens"
```

Use **Tools → NetLens – Open project…** and select a project file. To remove the link, run `unlink "$salt/netlens"` after confirming it points to this checkout. Only one project panel is active at a time. Switching projects leaves previously opened layouts in their tabs. Reopen the project after edits or a layout reload.

## What is supported

**TL;DR** NetLens matches known circuit connections to metal geometry. It checks the available physical evidence, without performing a transistor-level layout-versus-schematic comparison.

- Inputs include a [structural SPICE subset, ALIGN output and simple JSON](docs/projects.md). Inverters and the supplied OTA have wired schematic drawings. Other designs use automatically arranged blocks with named terminal connections.
- [Technology profiles](profiles/template) separate layer numbers and connectivity rules from code. Change the profile for a different process design kit (PDK).
- A match means all provided anchors for a net agree on one conductor cluster. A single label is sufficient to locate a route. It cannot prove that every intended device terminal reaches that route. Unmapped and conflicting nets stay unhighlighted.
- Extraction flattens a copy of the selected routing layers in memory. Start with small blocks. The current version has no hierarchical browsing, automatic analog placement for arbitrary topologies, or direct import of KLayout technology rules.

## Tests

**TL;DR** With the Conda environment active, run `tools/test`. For the external amplifier regression use `NETLENS_OTA=1 tools/test`.

The runner creates a unique folder under `TMPDIR`, uses a private KLayout home, and prints the location of the offscreen log. Choose a scratch directory for `TMPDIR`. Set `NETLENS_SHOTS` to an existing directory to capture test windows. The unit tests use the installed Python layout engine. The graphical tests start the selected KLayout executable, load the package and send mouse events in both directions. See [the test matrix](docs/rocky.md).
