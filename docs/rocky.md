# Rocky Linux 9.7 without sudo

**TL;DR** The [local installer](../tools/rocky-local) unpacks the [official KLayout 0.30.14 Rocky 9 package](https://www.klayout.de/build.html) and a pinned set of runtime packages into a new directory owned by the current user. It does not run a system package transaction.

## Install

**TL;DR** Use an x86-64 Rocky Linux 9.7 account with a graphical display. The installer needs Bash, curl, rpm2archive, sha256sum and tar. Allow 1 GiB of free space for the runtime.

```sh
tools/rocky-local
export NETLENS_KLAYOUT="$HOME/.local/opt/netlens-klayout-0.30.14/klayout"
"$NETLENS_KLAYOUT" -v
conda activate netlens
netlens examples/inverter/project.json
```

Run the [Conda setup](../README.md) once before using the launcher. Alternatively install the Salt link and start `"$NETLENS_KLAYOUT"` directly. The wrapper sets the Qt plugin, font and shared library paths for its child process and disables RubyGems for this isolated runtime. It leaves shell startup files alone. Other add-ons requiring RubyGems should use their own KLayout environment.

For a custom destination, pass a new path as the first argument. For offline installation, set `NETLENS_RPMS` to the directory containing the original RPM package files. Include `klayout-0.30.14-0.x86_64.rpm` and every file in the [runtime manifest](../packaging/rocky-9.7-x86_64.lock), keeping the filenames and dropping the directory components. The installer verifies SHA-256 file fingerprints before extraction. The paths in the manifest are relative to [Rocky's 9.7 vault](https://dl.rockylinux.org/vault/rocky/9.7/). If a download fails, choose another empty destination for a retry.

## Tested configurations

**TL;DR** All four configurations passed offscreen panel tests for the inverter and external amplifier. Offscreen testing exercises the graphical application without a monitor.

| System | KLayout | Embedded Python | Runtime used |
|---|---|---|---|
| Rocky 9.7 | 0.30.14 | 3.9 | Local installer with previously downloaded packages |
| Rocky 9.7 | 0.30.12 | 3.9 | Unpacked package with local libraries |
| Ubuntu 24.04 | 0.30.14 | 3.12 | Unpacked Ubuntu package |
| Ubuntu 24.04 | 0.29.4 | 3.10 | System installation |

Rocky tests used the official 9.7 container filesystem, an unprivileged user and an Ubuntu host kernel. Physical desktop launch, remote X forwarding, other Linux distributions, macOS and Windows remain unverified. The installer pins one release. To use another compatible executable, set `NETLENS_KLAYOUT` independently.
