# Telescopic OTA

**TL;DR** This folder contains a self-contained operational transconductance amplifier (OTA) example. Run `netlens examples/telescopic_ota/project.json` from the repository root.

The layout is the original `TELESCOPIC_OTA_0.gds` produced by ALIGN for a hypothetical process. The [project](project.json) uses the [matching technology profile](../../profiles/align_example/).

The files in `align/1_topology` describe ten transistors and their connections. The five files in `align/2_primitives` retain the 25 placed block pin definitions. The layout supplies placement and orientation. Together they identify all 15 routes, including five internal nets without top-level labels.

These are reduced inspection inputs. They omit unrelated generator settings, device sizing, routing logs and unused primitive variants. A complete ALIGN run is unnecessary to view the example.
