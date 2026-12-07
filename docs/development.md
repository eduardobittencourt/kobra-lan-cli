# Development and validation

With uv, use the committed development dependency lock:

```sh
uv sync --locked
uv run --locked ruff check kobra_lan scripts tests
uv run --locked coverage run -m unittest discover -s tests -v
uv run --locked coverage xml
uv run --locked coverage report
```

With `/usr/bin/python3` 3.11 or newer and `python3-cryptography` already installed on Linux, use
`/usr/bin/python3 -m unittest discover -s tests -v`. On macOS (`arm64`), use Python `>=3.11`
via `uv sync --locked` or an isolated virtual environment (Apple's `/usr/bin/python3` is 3.9);
on Windows (`amd64`), use Python `>=3.11` via `uv sync --locked` (`.venv\Scripts\python.exe -m unittest discover -s tests -v`)
or an isolated virtual environment. Optional `ffmpeg` on `PATH` is needed only if running live
`camera snapshot` commands. See [macOS installation](releases.md#macos-arm64-source-and-wheel-installation)
and [Windows installation](releases.md#windows-amd64-source-and-wheel-installation) for setup details.

The original 28 offline application tests cover multipart preservation, MQTT framing, TLS pinning, response correlation, hashes, dry runs, existing files, busy state, slot/material mapping, reviewed plans, scoped hardware qualification, upload receipts, ACK versus confirmation, and timeouts without replay. Additional release tests cover version rejection, draft recovery, acceptance gates and asset verification. Automated tests never access real printers.


See [CONTRIBUTING.md](../CONTRIBUTING.md) for the full contribution workflow.

CI also runs dedicated macOS (`macos-latest`, `arm64`) and Windows (`windows-latest`,
`amd64`, Python `3.12`) offline jobs. The macOS job covers `ruff`, `sh -n kobra-lan`,
`./kobra-lan --version`, the locked offline unit suite with non-skipping native `zsh`
completion verification, and `scripts/check_python.py` outside-checkout wheel/sdist
acceptance against hash-locked `requirements-runtime.txt` wheels. The Windows job covers
`ruff`, the full locked offline unit suite (including Windows protected DACL, NTFS
junction/reparse-point refusal, `LockFileEx` contention, and `O_BINARY` binary output
checks), and `scripts/check_python.py` outside-checkout wheel/sdist acceptance against
the hash-locked `win_amd64` wheels in `requirements-runtime.txt`. CI also runs a
5-target `binary` matrix (`linux_amd64` on `ubuntu-24.04` in `debian:12`,
`linux_arm64` on `ubuntu-24.04-arm` in `debian:12`, `macos_arm64` on
`macos-latest`, `macos_x86_64` on `macos-15-intel`, and `windows_amd64` on
`windows-latest`) using PyInstaller locked in the non-default `[dependency-groups]`
`packaging` group in `pyproject.toml` / `uv.lock` (leaving `requirements-runtime.txt`,
sdist/wheel `Requires-Dist`, and Debian `Depends` unchanged) to build `--onefile`
archives via `scripts/build_binary.py` and verify them offline via
`scripts/accept_binary.py` (inside Python-free `debian:12-slim` `--network none`
containers for Linux targets). See
[local standalone binary build and offline acceptance](releases.md#local-standalone-binary-build-and-offline-acceptance)
for local commands. On Linux, CI also
instruments the existing Python archive and Debian build/content gates.
The build container installs the hash-locked dev wheels into an isolated tooling
directory; those tools are not packaged or installed in application acceptance
environments. Sonar imports unit `coverage.xml` and `build-coverage.xml` from the
same run. Package scripts executed only in these gates are not covered by the
local unit-only report. Both sets of checks must succeed before analysis.

## CLI 0.5.0 contract checks

The offline suite covers the canonical command tree, sanitized parser failures,
root option placement, text and version-1 JSON, reviewed execution routes and
device markers preserved by normal operations. Named-only pairing and null
defaults are tested without legacy conversion or root-config discovery. Completion metadata is derived from argparse; bash,
zsh, and fish smoke tests run when available (missing shells are explicitly
skipped, Bash filename quoting is verified on both Bash 3.2 and Bash 4+, and
macOS CI requires native `zsh` including real file-option completion without
skipping). Installed archive/Debian probes use `--json` before operational
commands and exercise `gcode inspect`, all completion generators and safe parse
failures outside the checkout. See [usage](usage.md) for the supported workflow.
