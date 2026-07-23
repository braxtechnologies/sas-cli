#!/bin/sh
# Copy the release artifacts built into the image into the release-server bind
# mount, under sas-cli/v<version>/, verify the checksum, then stay alive so the
# orchestrator sees a healthy long-running service.
#
# Env:
#   ARTIFACT_DIR   where the build stage left the artifacts (default /artifacts)
#   INSTALL_MOUNT  bind-mount target inside the container (default /install)
#   SYNC_ONESHOT   if "1", exit 0 after copying instead of sleeping (tests)
set -eu

ARTIFACT_DIR="${ARTIFACT_DIR:-/artifacts}"
MOUNT="${INSTALL_MOUNT:-/install}"

TARBALL="$(ls "$ARTIFACT_DIR"/sas-cli.v*.tar.gz 2>/dev/null | head -n1)"
if [ -z "$TARBALL" ]; then
  echo "sync: no tarball found in $ARTIFACT_DIR" >&2
  exit 1
fi

BASENAME="$(basename "$TARBALL")"   # e.g. sas-cli.v0.1.8.tar.gz
VER="${BASENAME#sas-cli.}"          # v0.1.8.tar.gz
VER="${VER%.tar.gz}"                # v0.1.8

DEST="$MOUNT/sas-cli/$VER"
mkdir -p "$DEST"
cp "$TARBALL" "$TARBALL.sha256" "$DEST/"

# Verify integrity in the destination (the .sha256 holds a bare filename).
( cd "$DEST" && sha256sum -c "$BASENAME.sha256" )

echo "sync: placed $BASENAME and .sha256 in $DEST"

if [ "${SYNC_ONESHOT:-0}" = "1" ]; then
  exit 0
fi
exec sleep infinity
