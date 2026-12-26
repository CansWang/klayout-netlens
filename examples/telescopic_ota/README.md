# Telescopic OTA

**TL;DR** This folder contains a self-contained operational transconductance amplifier (OTA) example. Run `netlens examples/telescopic_ota/project.json` from the repository root.

The layout is the original `TELESCOPIC_OTA_0.gds` produced by ALIGN for a hypothetical process. The [project](project.json) uses the [matching technology profile](../../profiles/align_example/).

The files in `align/1_topology` describe ten transistors and their connections. The five files in `align/2_primitives` retain the 25 placed block pin definitions and 18 `subinsts` keys identifying the owners of the paired fingers. The empty values intentionally omit sizing data. The layout supplies placement and orientation. Together they identify all 15 routes, including five internal nets without top-level labels.

Click **M3** and **M4** with **Keep highlights** enabled to compare the input pair. The [recognition profile](../../profiles/align_example/devices.json) and the GDS supply the physical layers for 36 fingers across ten devices. A device name on this drawing comes from the block name. For example, M3 refers to `X_M3_M4/M1` in the ALIGN topology.

These are reduced inspection inputs. They omit unrelated generator settings, device sizing, routing logs and unused primitive variants. A complete ALIGN run is unnecessary to view the example.
