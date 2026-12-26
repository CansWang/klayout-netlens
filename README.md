# NetLens for KLayout

**TL;DR** Open the included telescopic amplifier and click a schematic wire to see its route in KLayout. Select a layout shape to find the net in the schematic. Both examples run directly from this repository.

GDS is the chip layout file. A net is a set of electrically connected terminals. OTA means operational transconductance amplifier. A PDK is a process design kit. Its NetLens profile defines the layout layers and the rules for connecting them.

## First installation or upgrade

**TL;DR** Clone the repository and install NetLens in Conda. The Python package handles layout checks. Interactive viewing also needs the KLayout desktop application.

For a new installation, run this once in a shell with Conda available.

```sh
git clone https://github.com/CansWang/klayout-netlens.git
cd klayout-netlens
conda env create -f environment.yml
```

For both a new install and an upgrade, run the following from the repository root.

```sh
conda activate netlens
python -m pip install --no-deps --no-build-isolation -e .
```

## Install KLayout without sudo on Rocky Linux 9.7

**TL;DR** On Rocky Linux 9.7 x86-64, the included installer puts KLayout 0.30.14 under your home directory. Skip this step if a compatible desktop KLayout already runs with `klayout -v`.

You need Bash, curl, rpm2archive, sha256sum, tar, about 1 GiB of free space and a graphical display for the viewer. Run the installer once from the repository root.

```sh
tools/rocky-local
```

Set the executable in each new shell before opening NetLens. The version check should print KLayout 0.30.14.

```sh
export NETLENS_KLAYOUT="$HOME/.local/opt/netlens-klayout-0.30.14/klayout"
"$NETLENS_KLAYOUT" -v
```

See the [Rocky installation guide](docs/rocky.md) for offline packages and custom locations. On other systems, install [desktop KLayout](https://www.klayout.de/build.html) for your platform.

## Try the amplifier

**TL;DR** Run these commands from the repository root in your activated NetLens environment. You need the desktop KLayout application on your path or selected with `NETLENS_KLAYOUT` for the last command.

```sh
netlens --check examples/telescopic_ota/project.json
netlens examples/telescopic_ota/project.json
```

Expect **15 matched nets** from `--check`. The viewer also checks **10 transistors** when opening the amplifier.

- Roll the **mouse wheel** over the schematic to zoom around the pointer. While zoomed in, drag with the **middle mouse button** to pan. **Fit schematic** restores the whole drawing. These controls keep your highlights and leave the layout view alone.
- Click **M3** or type `M3` in the search box and press Enter. The six yellow strips mark its conducting channels, where the gate crosses active silicon. Each strip is one finger.
- Hold **Ctrl** and click **M4**. Its six fingers appear in a second color between M3’s pairs. Ctrl-click **NET10** to add its route in a third color. Ctrl-click any selected item again to remove just that highlight.
- A plain schematic click replaces the selection. Enable **Keep highlights** (**Keep nets** in net-only projects) to add with plain clicks. Click empty schematic space or press **Esc** with the schematic focused to clear everything.
- Select a gate line on the **Poly** layer in KLayout to find its transistor.
- Click **Clear**, then **NET10** to see the route from the input pair to the tail transistor.

The [device rules](docs/projects.md#align-device-highlighting) support the single-row ALIGN geometry in this example. Profiles without device rules keep the original net probing workflow.

The [amplifier folder](examples/telescopic_ota/) contains the actual GDS from a hypothetical process and the circuit and placement evidence needed for all 15 nets. For a smaller example, run `netlens examples/inverter/project.json`.

## Add a layout once and open it from anywhere

**TL;DR** Run `netlens add` with a GDS or OASIS layout (`.gds`, `.gdsii`, `.gds2`, `.oas`, `.oasis`, optionally gzipped) and a required `--pdk` profile. The first add creates a private, Git-ignored `.netlens/` catalog in the installed checkout. Only layouts you add appear there.

Try this from the repository root in the activated environment.

```sh
netlens profiles
netlens add examples/telescopic_ota/TELESCOPIC_OTA_0.gds --pdk align_example --name ota
netlens list
netlens info ota
netlens open ota --check
netlens open ota
```

You can now run `netlens open ota` from any directory. Without `--name`, NetLens uses the filename without its extension. For collisions it appends the run directory and, if needed, a number. An explicit nickname is never reassigned. Both absolute and relative paths work. For a layout from another tool, paste this block into Bash and enter the file path and profile when prompted.

```sh
netlens profiles
read -r -p "GDS path: " gds
read -r -p "PDK profile name or directory: " pdk
netlens add "$gds" --pdk "$pdk"
netlens list
```

- **Choose a process.** Use a name listed by `netlens profiles` or a path such as `./my-process` containing `layers.json` and `connectivity.json`. A bare name always means an installed profile.
- **Open a layout.** KLayout uses the chosen layers and Trace Net connections. For schematic probing and `--check`, provide a matching file beside the layout (`sample.gds.netlens.json` for `sample.gds`, then `project.json` as a fallback) or pass `--template` and optionally `--circuit` to `add`. See [linking external runs](docs/projects.md#linking-external-runs).
- **Manage entries.** Repeat an add with the same layout and profile to reuse an entry. Add `--template FILE` to upgrade a layout-only entry. Use `netlens update ota` to refresh the recorded template and overrides, `netlens update ota --template FILE` to select a new template, or `netlens update ota --circuit DIR` to change the ALIGN run. Updates protect locally edited projects. `netlens list` reports missing targets. Run `netlens remove ota` to forget the registration and its local settings. The source layout, PDK and circuit stay in place.
- **Keep data local.** Each folder holds symbolic links to the original layout and PDK, registration metadata and either a schematic project or KLayout display and connectivity files. The catalog starts empty. Normal Git staging skips the entire folder. Keep private source files outside tracked directories and avoid force-adding the catalog.
- **Use a live run.** Reopen the entry when the producing tool replaces a GDS at the same path. Use `netlens update ota` to refresh a layout-only profile. Register a moved layout again. Existing `netlens-link` projects still open by path and are never imported automatically.

For an editable install, the catalog belongs to that checkout. A standalone package install without a checkout uses `$XDG_DATA_HOME/netlens/catalog` or `~/.local/share/netlens/catalog` and requires a profile directory path.

## Configure and test

**TL;DR** Start with the [technology template](profiles/template/). Run `tools/test` for the Python tests and both offscreen KLayout examples.

- [Project and circuit formats](docs/projects.md) cover structural SPICE, ALIGN and JSON. The inverter and OTA have wired drawings. Other circuits use blocks with named terminals.
- [Technology profiles](profiles/) define metal layers, vias and labels separately from code. NetLens checks known connection points. A matched label alone cannot verify every transistor connection.
- **Conflicts.** Red overlays mark shared conductors. Orange overlays show disconnected or otherwise disputed routes. Select a shared conductor to see the conflicting names. These shapes are excluded from transistor matching.
- For a permanent **Tools → NetLens – Open project…** menu on Linux, run the following once from this checkout and restart KLayout. The command-line launcher works independently.

```sh
salt="${KLAYOUT_HOME:-$HOME/.klayout}/salt"
mkdir -p "$salt"
ln -sT "$PWD" "$salt/netlens"
```

Remove only this link with `unlink "$salt/netlens"` after confirming its target. The test runner uses a private KLayout home under `TMPDIR` and prints its log location. Set `NETLENS_SHOTS` to an existing directory to save screenshots.
