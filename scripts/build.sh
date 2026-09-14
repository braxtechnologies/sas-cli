#!/bin/sh
set -e
# SAS CLI build & release-packaging script.
#
# Produces exactly two files in dist/:
#   - sas-cli.v<version>.tar.gz          (release tarball consumed by install/install.sh,
#                                         containing sas_cli-<version>-py3-none-any.whl)
#   - sas-cli.v<version>.tar.gz.sha256   (checksum for the tarball)
#
# Usage:
#   ./scripts/build.sh

# Move to the repository root regardless of where the script is invoked from.
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
cd "$ROOT_DIR"

# Locate poetry: prefer one on PATH, fall back to the project virtualenv.
if command -v poetry >/dev/null 2>&1; then
  POETRY=poetry
elif [ -x "$ROOT_DIR/.venv/bin/poetry" ]; then
  POETRY="$ROOT_DIR/.venv/bin/poetry"
else
  echo "Error: poetry not found on PATH or in .venv/bin. Install it (see requirements.txt)." >&2
  exit 1
fi

# Pick a sha256 tool (Linux: sha256sum, macOS: shasum -a 256).
if command -v sha256sum >/dev/null 2>&1; then
  sha256() { sha256sum "$1"; }
elif command -v shasum >/dev/null 2>&1; then
  sha256() { shasum -a 256 "$1"; }
else
  echo "Error: no sha256 tool found (need sha256sum or shasum)." >&2
  exit 1
fi

VERSION=$("$POETRY" version -s)
WHEEL="sas_cli-${VERSION}-py3-none-any.whl"
RELEASE="sas-cli.v${VERSION}.tar.gz"

echo "# Building SAS CLI v${VERSION}"

# Start from a clean dist/ so stale artifacts never ship.
rm -rf dist
mkdir -p dist

# Refuse to build a wheel that would install an appliance that cannot
# activate. See the README beside the binary for how to produce it.
WATCHER_BINARY=sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/license-checker
if [ ! -x "$WATCHER_BINARY" ]; then
    echo "build refused: $WATCHER_BINARY is missing." >&2
    echo "See the README beside it. A wheel without it installs an appliance" >&2
    echo "that cannot activate, and fails at the customer rather than here." >&2
    exit 1
fi

# Build the wheel only (the sdist is not part of the release).
"$POETRY" build --format wheel

# Sanity-check the wheel install.sh expects actually got produced.
if [ ! -f "dist/${WHEEL}" ]; then
  echo "Error: expected wheel dist/${WHEEL} was not produced." >&2
  exit 1
fi

# Package the release tarball: the wheel at the archive root, so that
# `tar -xzf` in install.sh yields ${WHEEL} directly (no leading directory).
echo "# Packaging release tarball dist/${RELEASE}"
tar -C dist -czf "dist/${RELEASE}" "${WHEEL}"

# Drop the loose wheel; the tarball is the only distributed artifact.
rm -f "dist/${WHEEL}"

# Generate the checksum. The bare filename lets `sha256sum -c` work from dist/.
echo "# Generating checksum dist/${RELEASE}.sha256"
( cd dist && sha256 "${RELEASE}" > "${RELEASE}.sha256" )

echo
echo "# Build complete. Artifacts in dist/:"
ls -1 dist
