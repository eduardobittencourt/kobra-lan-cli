# Releases and compatibility

The CLI and its JSON automation interface are experimental and under active
development. Versioned packages support testing and feedback within the recorded
hardware limits; they do not establish a stable API or a complete validated print
cycle. Published downloads are listed on
[GitHub Releases](https://github.com/eduardobittencourt/kobra-lan-cli/releases).
Only a public version with its `.deb`, standalone binary archives (attached starting with `0.8.0`), and `SHA256SUMS` assets is an available
package release; source versions, merged PRs and CI artifacts are not publication.

The source of truth is the literal `__version__` in `kobra_lan/__init__.py`.
Python metadata and `kobra-lan --version` derive from it. A release accepts only
final `X.Y.Z` versions (for example `0.8.0`), matching `vX.Y.Z` tags and Debian
version `X.Y.Z-1`. Leading zeroes, prereleases (`0.8.0-rc.1`, `0.8.0rc1`) and
build metadata (`0.8.0+build`) fail validation. They need explicit Python/Debian
ordering rules before they can be supported. Do not use packaging-only revisions:
changed published bytes require a new application version.

## Compatibility and version preparation

The public interface includes commands, flags, JSON output, exit codes (0, 2, 3),
configuration and durable upload receipts/start attempt markers. In the experimental
0.x series, new functionality and incompatible changes increment MINOR; compatible
fixes increment PATCH. Starting with 1.0, incompatible changes increment MAJOR,
compatible features increment MINOR, and compatible fixes increment PATCH.
Preserving duplicate protection and explaining state migrations are part of this
contract. Package availability does not expand the hardware qualification in README.

For each release, the maintainer chooses the version and records compatibility,
migration and hardware limitations in `CHANGELOG.md` under `## X.Y.Z`. Update the
literal version, move the relevant Unreleased notes into that section, then run:

```sh
python3 scripts/release_version.py --tag v0.8.0  # after setting version 0.8.0
python3 -m unittest discover -s tests -v
```

The build baseline is Debian 13 with setuptools >=77 for SPDX license metadata.
Ubuntu 24.04 consumes the same Debian-built package; installation requires only
the declared system Python runtime and `python3-cryptography (>=41)`, without setuptools or other build tools. Python distributions declare `cryptography>=41`; installers resolve it before the command runs. Debian 13 provides version 43 and Ubuntu 24.04 provides version 41. The package remains pure Python; its crypto dependency uses distro-supported native libraries. macOS (`arm64`, Python `>=3.11`) and Windows (`amd64`, Python `>=3.11`) are validated in CI for Python source and wheel/venv installation against the same hash-locked `requirements-runtime.txt` wheel closure; Debian `.deb` builds and acceptance remain Linux-only.

Debian packages keep Markdown guides uncompressed so relative links resolve.
The upstream changelog is installed as `changelog.gz`; Debian's `copyright`
uses `License: GPL-3`, specifies version 3 only, and points to `/usr/share/common-licenses/GPL-3` for the full
license. Source and Python distributions retain the repository LICENSE file.

## Debian build validation

The binary package is built with debhelper and pybuild's pyproject plugin, without
installer-time pip, bundled Python or custom maintainer hooks. Lintian must report
no errors. The expected `initial-upload-closes-no-bugs` warning is justified: this
is a GitHub-distributed package with no Debian ITP bug or Debian archive upload.
Do not invent a Debian bug number to suppress it.

Build in a disposable Debian 13 amd64 system (these dependencies are build-only):

```sh
apt-get update
apt-get install --no-install-recommends build-essential debhelper dh-sequence-python3 \
  pybuild-plugin-pyproject python3-all python3-setuptools python3-wheel \
  python3-build python3-venv python3-cryptography lintian
python3 scripts/release_version.py --tag v0.8.0
python3 scripts/build_deb.py --output build/debian --tag v0.8.0
python3 scripts/check_deb.py build/debian/kobra-lan-cli_0.8.0-1_all.deb
lintian build/debian/kobra-lan-cli_0.8.0-1_all.deb
(cd build/debian && sha256sum --check SHA256SUMS)
python3 scripts/check_python.py build/python-acceptance
```

Replace example versions with the current source version. Output includes
`kobra-lan-cli_X.Y.Z-1_all.deb`, `SHA256SUMS`, staging sources and Debian build
records. Keep outputs under ignored `build/` or a task directory under
`~/research/kobra-lan-cli/`. Use a fresh output directory for each build;
the helper refuses to reuse staging trees. It fixes SOURCE_DATE_EPOCH to the
source commit timestamp (or an explicit override in an exported source tree).
Byte-for-byte reproducibility across build environments is not yet promised.

The supported acceptance targets are Debian 13 and Ubuntu 24.04 on amd64.
`Architecture: all` describes the pure Python package; it does not claim physical
testing on other CPUs or wider printer support. Both systems consume the same
Debian-built artifact. Acceptance provisions Python, python3-cryptography with its distro dependency closure, passwd and util-linux,
then runs `scripts/accept_deb.py PACKAGE VERSION` as root in a disposable system
with networking disabled and `/run/kobra-package-acceptance` containing
`disposable`. It intentionally installs/upgrades/removes/purges the package and
creates a synthetic non-root user's fixtures. Never run it on the host system.
The CI workflow provides the complete disposable-container invocation.
Installed checks include pairing help, refusal of existing config before network
access, and synthetic onboarding followed by ordinary status. No real printer is
contacted, and installation hooks never provision a printer.

Development and the CI unit job use the committed `uv.lock`:

```sh
uv sync --locked
uv run --locked python -m unittest discover -s tests -v
```

Update the lockfile deliberately with `uv lock` when changing runtime dependencies,
then regenerate the pip manifest used for package validation:

```sh
uv export --locked --no-dev --no-emit-project --no-header --no-annotate \
  --format requirements-txt --output-file requirements-runtime.txt > /dev/null
```

CI checks that this export matches the committed `requirements-runtime.txt`.
This development lock records exact versions and hashes. Distribution metadata
continues to allow `cryptography>=41` for distro and third-party installers;
their dependency versions need not match the development lock. The Debian build
and acceptance paths explicitly verify the supported distro runtime closure.

The offline unit suite requires the runtime dependency and pip-enabled virtual
environments (`python3-cryptography` and `python3-venv` for distro Python, or
`pip install 'cryptography>=41'` in an environment with venv/ensurepip support).
The runtime-install tests create fresh virtual environments and invoke pip offline.
`scripts/check_python.py` builds sdist and wheel, checks
exact dependency metadata and content allowlists, and prepares the runtime closure
from `requirements-runtime.txt`. Both download and installation require hashes
and `--only-binary=:all:`; source dependency builds are refused. It then installs
the application wheel with `--no-deps --no-index` before outside-checkout probes.
For offline dependency preparation, supply the complete locked wheel closure:

```sh
python3 -m venv build/runtime-download
build/runtime-download/bin/python -m pip download --require-hashes --only-binary=:all: \
  --requirement requirements-runtime.txt --dest build/runtime-wheels
python3 scripts/check_python.py build/python-acceptance --wheelhouse build/runtime-wheels
```

The build job uses this explicit wheelhouse flow. If `--wheelhouse` is omitted,
the helper downloads the same locked, hash-verified wheels during preparation.
Installation always uses `--no-index`, requires pinned hashes and rejects sdists,
including with a caller-supplied wheelhouse. No runtime dependency fetches are
performed by `kobra-lan` itself.

## Download, install and deliberately switch commands

Download the package and `SHA256SUMS` from the same GitHub version release into
an empty directory, verify, and install the local package. The example uses
0.8.0; use the actual `.deb` filename from your selected release:

```sh
sha256sum --ignore-missing --check SHA256SUMS
sudo apt install ./kobra-lan-cli_0.8.0-1_all.deb
/usr/bin/kobra-lan --version
/usr/bin/kobra-lan --help
command -v kobra-lan
type -a kobra-lan
```

Checksums identify bytes and detect transfer corruption; they are not an
independent package signature. This is a downloadable package channel, with no
hosted/signed apt feed or automatic update discovery. To upgrade, download and
verify a newer version and run `sudo apt install ./kobra-lan-cli_NEW-1_all.deb`.
Removal uses `sudo apt remove kobra-lan-cli`; `sudo apt purge kobra-lan-cli`
also removes package metadata. Both preserve configuration, keys, upload receipts
and start attempt markers under user home directories.

The existing `~/.local/bin/kobra-lan` symlink can precede `/usr/bin` in PATH.
Installing a package does not replace that launcher. Use `/usr/bin/kobra-lan`
explicitly while validating. When deliberately migrating, inspect `type -a` and
the link target, save the known launcher/link target, then rename only that
symlink (for example to `kobra-lan.checkout`) and refresh shell command lookup
(`hash -r` in bash). Verify `command -v` and the version again. Do not remove or
reset private configuration or state to switch executables.

Rollback requires reviewing the previous version's state-format compatibility.
Restore the saved checkout launcher, or install a previously verified package
with `sudo apt install --allow-downgrades ./kobra-lan-cli_OLD-1_all.deb` after that
review. Never delete durable markers to make an older version run. An authorized migration must also update the installation documentation and check
command consumers. Package validation does not authorize a live migration.

## Standalone release binaries (Linux, macOS, Windows)

Tagged releases starting with `0.8.0` attach standalone `--onefile` executables built
from the single Python codebase (`kobra_lan`) with PyInstaller for five desktop
targets alongside the Debian `.deb` and one unified `SHA256SUMS`:

- `kobra-lan-cli_<VERSION>_linux_amd64.tar.gz` (built in `debian:12` glibc `2.36`)
- `kobra-lan-cli_<VERSION>_linux_arm64.tar.gz` (built in `debian:12` glibc `2.36`)
- `kobra-lan-cli_<VERSION>_macos_arm64.tar.gz`
- `kobra-lan-cli_<VERSION>_macos_x86_64.tar.gz` (`macos-15-intel` CI runner; note GitHub's scheduled Intel macOS runner retirement in November 2027)
- `kobra-lan-cli_<VERSION>_windows_amd64.zip`

Each archive contains only one top-level directory `kobra-lan-cli_<VERSION>_<target>/`
holding the executable (`kobra-lan` on Linux/macOS, `kobra-lan.exe` on Windows),
`LICENSE` (GPL-3.0-only), and `NOTICE.md`. No system Python installation is
required at runtime. Optional `ffmpeg` on `PATH` is required only for
`camera snapshot`; `camera status` and `camera pipe` require no external video
binaries. Standalone binaries preserve private user configuration and operational
state and never contact a printer on install or extraction.

**Unsigned binaries**: Standalone executables are **not** Apple-notarized or
signed with a Windows EV code-signing certificate. Always verify `SHA256SUMS`
against the downloaded archive before running. On macOS, Gatekeeper will
quarantine downloaded archives until you inspect the checksum and clear the
quarantine attribute; on Windows, SmartScreen may warn on first run. If you
prefer not to run unsigned executables, use the `.deb` package (Linux) or
source/wheel/venv installation below. PyPI, Homebrew, `winget`, `mise`, and
hosted `apt` channels are not yet published.

### Linux (`amd64` / `arm64`) standalone binary

Download the matching `.tar.gz` and `SHA256SUMS` from the same release into an
empty directory (replace `<VERSION>` and `linux_amd64` / `linux_arm64`):

```sh
sha256sum --ignore-missing --check SHA256SUMS
tar -xzf kobra-lan-cli_<VERSION>_linux_amd64.tar.gz
./kobra-lan-cli_<VERSION>_linux_amd64/kobra-lan --version
./kobra-lan-cli_<VERSION>_linux_amd64/kobra-lan --help
```

To place `kobra-lan` on your `PATH`, copy the extracted binary into a directory
on `PATH` (for example `~/.local/bin/kobra-lan`). Check `type -a kobra-lan` if
a `.deb` or checkout launcher is already installed. Linux standalone binaries
are verified in CI inside clean Python-free `debian:12-slim` containers with
networking disabled (`--network none`). Live printer runs on `linux_arm64`
remain untested.

### macOS (`arm64` / `x86_64`) standalone binary

Download `kobra-lan-cli_<VERSION>_macos_arm64.tar.gz` (Apple Silicon) or
`kobra-lan-cli_<VERSION>_macos_x86_64.tar.gz` (Intel) and `SHA256SUMS` into an
empty directory:

```sh
shasum -a 256 --ignore-missing --check SHA256SUMS
tar -xzf kobra-lan-cli_<VERSION>_macos_arm64.tar.gz
xattr -d com.apple.quarantine ./kobra-lan-cli_<VERSION>_macos_arm64/kobra-lan
./kobra-lan-cli_<VERSION>_macos_arm64/kobra-lan --version
./kobra-lan-cli_<VERSION>_macos_arm64/kobra-lan --help
```

Clearing `com.apple.quarantine` is required only because the executable is
unsigned (not Apple-notarized); run `xattr -d` only after `shasum` confirms the
archive digest. Standalone macOS binaries are offline-validated in CI
(`macos-latest` and `macos-15-intel`); live hardware runs on `macos_x86_64` and
mutating macOS runs remain untested.

### Windows (`amd64`) standalone binary

Download `kobra-lan-cli_<VERSION>_windows_amd64.zip` and `SHA256SUMS` from the
same release into an empty directory, then verify the SHA-256 hash in PowerShell
before extracting:

```powershell
$archive = "kobra-lan-cli_<VERSION>_windows_amd64.zip"
$expected = (Select-String -Path SHA256SUMS -Pattern ([regex]::Escape($archive))).Line.Split()[0].ToLowerInvariant()
$actual = (Get-FileHash -Algorithm SHA256 $archive).Hash.ToLowerInvariant()
if ($actual -ne $expected) { throw "SHA-256 mismatch for $archive" }
Expand-Archive -Path $archive -DestinationPath .
.\kobra-lan-cli_<VERSION>_windows_amd64\kobra-lan.exe --version
.\kobra-lan-cli_<VERSION>_windows_amd64\kobra-lan.exe --help
```

Because `kobra-lan.exe` is unsigned, Windows Defender SmartScreen may display a
warning on first launch; proceed ("More info" → "Run anyway") only after
verifying `SHA256SUMS`. Default config and state locations remain
`%USERPROFILE%\.config\kobra-lan` and `%USERPROFILE%\.local\share\kobra-lan\uploads`.
Windows standalone binaries are offline-validated in CI (`windows-latest`); live
printer hardware runs from Windows remain untested.

### Local standalone binary build and offline acceptance

PyInstaller is locked in a dedicated non-default `[dependency-groups]`
`packaging` group in `pyproject.toml` and `uv.lock`, keeping package runtime
dependencies (`Requires-Dist: cryptography>=41`, `requirements-runtime.txt`, and
Debian `Depends`) completely unchanged. To build and verify a standalone archive
locally on your current host platform:

```sh
UV_PROJECT_ENVIRONMENT=build/packaging-venv uv sync --locked --no-default-groups --group packaging --no-build --no-install-project
build/packaging-venv/bin/python scripts/build_binary.py --output build/binary
python3 scripts/accept_binary.py build/binary/kobra-lan-cli_<VERSION>_<target>.tar.gz <VERSION> \
  --target <target> --report build/binary/<target>.json
```

On Intel macOS (`macos_x86_64`), upstream `cryptography>=49` no longer ships
prebuilt macOS `x86_64` wheels, so building the hash-verified locked
`cryptography` sdist locally requires Xcode Command Line Tools (C compiler),
a Rust toolchain (`rustc` / `cargo`), and Homebrew `openssl@3`; omit
`--no-build` and link statically against OpenSSL 3 (matching CI):

```sh
OPENSSL_DIR="$(brew --prefix openssl@3)" OPENSSL_STATIC=1 \
  UV_PROJECT_ENVIRONMENT=build/packaging-venv uv sync --locked --no-default-groups --group packaging --no-install-project
```

On Linux with Docker available, pass `--docker-image debian:12-slim` to
`scripts/accept_binary.py` to execute the extracted binary inside a Python-free
container with `--network none`. On Windows, invoke
`build\packaging-venv\Scripts\python.exe` with `--target windows_amd64` and the
`.zip` path.

## macOS (arm64) source and wheel installation

macOS on Apple Silicon (`arm64`) is validated offline in CI (`macos-latest`) for
Python `>=3.11` source and wheel/venv installs, including native `zsh`
completion runtime verification and `scripts/check_python.py` outside-checkout
wheel acceptance. PyPI and Homebrew channels are not yet published; for a
zero-Python download, see
[macOS standalone binaries](#macos-arm64--x86_64-standalone-binary).

Apple's system `/usr/bin/python3` on macOS is Python 3.9, which is below
`Requires-Python: >=3.11`. Install Python `>=3.11` first (for example via
`uv`, Homebrew `python@3.12`, or python.org) and ensure that `python3` is on
`PATH` or use a dedicated virtual environment.

From a source checkout with an isolated virtual environment and hash-locked
runtime wheels:

```sh
git clone https://github.com/eduardobittencourt/kobra-lan-cli.git
cd kobra-lan-cli
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r requirements-runtime.txt
.venv/bin/python -m pip install --no-deps .
.venv/bin/kobra-lan --version
```

Alternatively, install into a virtual environment from a locally built wheel
(`python3 -m build --wheel`), or run the portable source checkout launcher
`./kobra-lan` directly with a Python `>=3.11` environment containing
`cryptography>=41` on `PATH` (for example after `uv sync --locked` with
`.venv/bin` on `PATH`). `./kobra-lan` resolves symlinks portably in POSIX
`/bin/sh` and selects `python3` from `PATH` (falling back to `/usr/bin/python3`).

Optional `ffmpeg` on `PATH` (for example `brew install ffmpeg`) is required
only for `camera snapshot`; `camera status` and `camera pipe` require no
external video binaries.

## Windows (amd64) source and wheel installation

Windows (`amd64`) is validated offline in CI (`windows-latest`, Python `3.12`)
for Python `>=3.11` source and wheel/venv installs, including protected
current-user/token-owner DACL enforcement, symlink and NTFS directory-junction
refusal, non-blocking OS file locking (`LockFileEx`), binary `O_BINARY` image
preservation, and `scripts/check_python.py` outside-checkout wheel acceptance
against hash-locked `win_amd64` wheels in `requirements-runtime.txt`. Live
printer hardware runs from Windows remain untested. PyPI and `winget` channels
are not yet published; for a zero-Python download, see
[Windows standalone binaries](#windows-amd64-standalone-binary).

From PowerShell with Python `>=3.11` installed (for example via python.org or
`uv`), create an isolated virtual environment and install the hash-locked
runtime wheels and package:

```powershell
git clone https://github.com/eduardobittencourt/kobra-lan-cli.git
cd kobra-lan-cli
python -m venv .venv
.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements-runtime.txt
.venv\Scripts\python.exe -m pip install --no-deps .
.venv\Scripts\kobra-lan.exe --version
```

Alternatively, install into a virtual environment from a locally built wheel
(`python -m build --wheel`) or run with `uv sync --locked` and
`.venv\Scripts\python.exe -m kobra_lan.cli`. The POSIX `/bin/sh` launcher
`./kobra-lan` is for Linux and macOS; on Windows, use the installed
`.venv\Scripts\kobra-lan.exe` console script.

By default, profiles use `%USERPROFILE%\.config\kobra-lan` and local
operational state uses `%USERPROFILE%\.local\share\kobra-lan\uploads` (the
same home-relative layout as Linux and macOS); `--state-dir` overrides only
local operational state, while `--config` selects one explicit configuration
file without moving profile storage. Profile storage and uploads are hardened
with protected owner DACLs. Optional `ffmpeg` on
`PATH` is required only for `camera snapshot`; `camera status` and
`camera pipe` require no external video binaries. PowerShell completion
generation is not yet implemented (`completion bash|zsh|fish` remains
unchanged).

## Tag-driven release and recovery

1. Prepare the literal version and its `## X.Y.Z` changelog section, including
   compatibility/migration notes. Merge reviewed code and require the package
   checks to pass. Creating a release tag is a separate authorized action.
2. On the exact reviewed commit, run `python3 scripts/release_version.py --tag
   vX.Y.Z`, then `git tag -a vX.Y.Z -m 'Release X.Y.Z'` and
   `git push origin vX.Y.Z`. The workflow listens to all `v*` tags so unsupported
   formats fail visibly; final tags must exactly match the source version.
3. The release workflow checks out the event commit, reruns offline tests and
   source/wheel/Debian archive checks, builds one candidate `.deb`, and builds
   standalone `--onefile` binary archives across all 5 targets (`linux_amd64`
   and `linux_arm64` in `debian:12`, `macos_arm64` on `macos-latest`,
   `macos_x86_64` on `macos-15-intel`, and `windows_amd64` on `windows-latest`).
   Both disposable Debian distribution jobs (`debian13`, `ubuntu2404`) install
   that identical `.deb` with networking disabled and emit digest-bound
   acceptance reports, and all 5 standalone binary jobs run
   `scripts/accept_binary.py` (using Python-free `debian:12-slim` with
   `--network none` for Linux targets) to emit digest-bound proofs. Any failed
   or missing proof among the 7 acceptance targets prevents the publish job and
   is also rejected by the publication helper.
4. Only the final publish job has `contents: write`, through the workflow's
   `GITHUB_TOKEN`. Other jobs have `contents: read`; no personal token or follow-up
   release-event workflow is required. Actions are pinned by commit. Runs for
   the same tag serialize without cancelling an active run.
5. The publish job downloads the `.deb`, all 5 standalone binary archives, and
   all 7 acceptance proofs, validates every artifact against its digest-bound
   proof(s), assembles one unified canonically sorted `SHA256SUMS` covering all
   6 release artifacts, and checks that the remote tag resolves to the tested
   commit (including annotated tags). It creates or recovers an unpublished draft
   only for that exact tag/commit. It uploads all 6 artifacts plus the unified
   `SHA256SUMS` (7 assets total), downloads every uploaded asset and compares
   its complete bytes, then publishes. Notes come only from that version's
   changelog section and identify the tag, commit, supported targets, and
   unsigned standalone binary status.

If validation or acceptance fails, inspect the failed job and fix the cause;
there is no new public release. A malformed tag needs a correctly prepared final
version/tag. Never move a published tag. If the source must change, select a new
version and new tag rather than rewriting released history.

If upload is interrupted or remote verification fails, the helper returns a
nonzero status and leaves a draft. Inspect the draft and workflow logs, verify
its tag and commit, then rerun **all jobs** of the same workflow to repeat every
gate. This is necessary because artifacts/reports are scoped to the run attempt.
An unpublished matching draft may have incomplete assets deleted and replaced.
A draft pointing at another commit is rejected and requires manual investigation.
No public release or public asset is deleted/replaced by the helper.

If publication succeeded but the response was lost, a retry fails on the already
published version without mutation. Inspect/download the public assets and check
the manifest; do not force an overwrite or retag. Any changed public artifact
requires a new application version. GitHub-hosted CI execution and the actual
release API remain separate from local fixture-based verification. Those tests
do not by themselves establish that a version is published.
After the workflow succeeds, inspect the public release's tag and commit, download
both public assets into a fresh directory and run `sha256sum --check SHA256SUMS`.
Record the release URL and verified digest without installing it on a live host.

References: [setuptools pyproject configuration](https://setuptools.pypa.io/en/latest/userguide/pyproject_config.html),
[Debian Python packaging](https://www.debian.org/doc/manuals/debmake-doc/ch14.en.html#python),
[GitHub release API](https://docs.github.com/en/rest/releases/releases).


## Named profiles and CLI 0.5.0

The breaking experimental interface replaces flat commands without aliases and
changes output to text by default. Scripts use the canonical commands and root
`--json` version 1. Pairing requires `--name` and rejects global selectors;
there is no unnamed setup, root-config discovery, old-default migration or legacy
inventory. Registry version 1 uses a null default or a named selection object.
Earlier string-default registries are unsupported. This breaking preview
provides no automatic migration. Inspect the documented named setup before
upgrading; preserve credentials and durable markers and do not delete state to
bypass an uncertain attempt.

Private config fields and device/file receipt and attempt identities remain
unchanged for current operations. Normal profile deletion and package lifecycle
never clear device markers. The owner's separate complete local setup reset is
not part of package install/upgrade/removal and adds no reset/retry command.
Do not downgrade or reinterpret incompatible registry data automatically.

Both packages include cli_output.py and completions.py. Installed probes cover
named setup, missing-name refusal before provisioning, explicit/default target
selection, empty inventory, removal, healthy/failed diagnosis, safe errors,
local inspection and all offline completion generators outside the checkout.
Native shell tests explicitly record unavailable shells. Package availability
does not authorize pairing, upload or physical printer operations. Creating a
version tag and publishing a release remain explicit maintainer actions through
the gated workflow above.

## Print cycle, multicolor, and camera preview 0.6.0

Version 0.6.0 expands the experimental 0.x CLI with `print watch`, reviewed
intentional reprints (`--reprint-from`), offline `jobs list|info`, guarded
`print pause|resume|cancel`, guarded `files delete --execute`, read-only
`slots list`, multicolor-aware `gcode inspect`, reviewed multicolor
`print plan|start`, centralized qualification (`kobra_lan/qualification.py` and
[docs/compatibility.md](compatibility.md)), and LAN camera commands
(`camera status|snapshot|pipe`).

Breaking 0.x changes: repeatable `--slot-map PAINT_INDEX=SLOT` replaces
`--slot` on `print plan` and `print start`, `slot_mapping` replaces
`selected_slot` on `print plan`, `print start`, and `jobs info`, and
`jobs info` reports `material_type` per `slot_mapping` entry. Both root starts
and reprints now use canonical attempt-keyed local records under
`starts/<device>/<attempt_id>.*`, and mutating device commands sharing a
`--state-dir` hold a single per-device `.device.lock` lease (stopping creation
of `.upload.lock` and `.start.lock`; different `--state-dir` paths, other
clients, and 0.5.0 / older binaries do not share `.device.lock`, so stop all
0.5.0 / older processes for a device before running 0.6.0 mutating commands).
Existing upload receipts/markers, watch observations, and canonical
attempt-keyed start receipts and reprint chains remain readable in place without
migration; preexisting legacy file-keyed (`<file_sha256>.*`) start files remain
untouched and read-only on disk, surface as `incomplete` in `jobs list|info`,
and refuse `print start --execute` for that file rather than bypassing them.

Runtime dependencies remain unchanged (`python3 >= 3.11` and
`python3-cryptography >= 41` / `cryptography>=41`). The Debian package adds
optional `Suggests: ffmpeg` for `camera snapshot`; `camera status` and
`camera pipe` require no external video binaries. Stored-file download
(`files download`) remains unimplemented because the 2026-11-25 investigation
of stock Kobra X firmware 2.0.2.2 found no LAN download endpoint. Creating the `v0.6.0` tag and publishing the
release remain explicit maintainer actions through the gated workflow above
after code review and package checks pass.

## Discovery, print-start matrix, and macOS arm64 preview 0.7.0

Version 0.7.0 is an additive experimental 0.x preview with no breaking CLI,
JSON, configuration, or local-state changes relative to 0.6.0. Existing private
profiles, credentials, upload receipts/markers, canonical attempt-keyed start
receipts/markers, watch observations, and shared `--state-dir` `.device.lock`
leases remain compatible in place without migration.

This release completes Milestone 1 and Milestone 3 exit evidence on Kobra X
model `20030` / firmware `2.0.2.2` and begins Milestone 4 platform expansion:
strictly read-only same-subnet SSDP discovery (`printer discover`), firmware
client-limit diagnostics (`code 19002`) during `printer pair` with documented
fresh-install onboarding and non-destructive profile replacement, promoted
`hardware_delete_validated: true` after live local-state preservation
verification, live post-reboot cold-start camera verification, expanded
`hardware_start_validated: true` coverage across all four onboard slots,
remapped/sparse/shared-slot mappings, observed single-filament alternative
preparation flags on `0=1`, and single-filament `PETG` on slot `4` (keeping
unobserved combinations, untested materials, and external ACE units
unqualified), and macOS (`arm64`, Python `>=3.11`) offline CI and live
read-only LAN qualification (keeping mutating macOS runs, Intel `x86_64` macOS,
Windows, Linux `arm64`, PyPI, `mise`, Homebrew, and a hosted apt repository
explicitly unqualified/unpublished).

Runtime dependencies remain unchanged (`python3 >= 3.11` and
`python3-cryptography >= 41` / `cryptography>=41`, with Debian optional
`Suggests: ffmpeg` for `camera snapshot`). Creating the `v0.7.0` tag and
publishing the release remain explicit maintainer actions through the gated
workflow above after code review and package checks pass.

## Light control, file previews, Windows amd64, and standalone binaries preview 0.8.0

Version 0.8.0 is an additive experimental 0.x preview with no breaking CLI,
JSON, configuration, or local-state changes relative to 0.7.0. Existing private
profiles (defaulting cleanly to `qualification_tier: "qualified"` when omitted),
credentials, upload receipts/markers, canonical attempt-keyed start
receipts/markers, watch observations, and shared `--state-dir` `.device.lock`
leases remain compatible in place without migration.

This release expands Kobra X daily observation and control, broadens read-only
LAN-family diagnostics, qualifies Windows (`amd64`), and introduces
cross-platform standalone release binaries: continuous `print watch` phase
tracking (`preparing`, filament-change, `printing`, `paused`, `resuming`,
`stopping`, sanitized `stderr` progress with `--quiet`, bounded clock-skew
tolerance), reversible chamber light control (`light status|on|off` omitting
`--execute` while retaining fresh qualification and `.device.lock`), enriched
`status`/`slots list`/`print watch` telemetry, Kobra X firmware `2.0.2.8`
qualification (`hardware_light_validated: true`,
`hardware_camera_validated: true`, `hardware_preview_validated: true`, with
mutating print/file commands and discovery remaining unvalidated on `2.0.2.8`
until observed live), read-only PNG `files preview` and push-only
`storage`/`network` diagnostics, opt-in `--experimental-model` read-only pairing
for known LAN-family models (`20024`–`20029`) with generalized read-only
`slots list` (onboard, single-spool, and external ACE), native Windows (`amd64`)
offline CI qualification (`kobra_lan/fs.py` with protected DACLs, NTFS
junction refusal, `LockFileEx`, and `O_BINARY`), and five unsigned standalone
`--onefile` binary archives (`linux_amd64`, `linux_arm64`, `macos_arm64`,
`macos_x86_64`, `windows_amd64`) published alongside the `.deb` and one unified
`SHA256SUMS`.

Runtime dependencies remain unchanged (`python3 >= 3.11` and
`python3-cryptography >= 41` / `cryptography>=41`, with PyInstaller isolated in
the non-default `packaging` dependency group and Debian keeping optional
`Suggests: ffmpeg` for `camera snapshot`). Live Windows LAN runs, mutating
macOS runs, live hardware runs of standalone binaries, `linux_arm64`/`macos_x86_64`
hardware runs, mutating Kobra X `2.0.2.8` print/file operations, PyPI, `mise`,
Homebrew, `winget`, and a hosted apt repository remain untested or unpublished.
Creating the `v0.8.0` tag and publishing the release remain explicit maintainer
actions through the gated workflow above after code review and package checks
pass.
