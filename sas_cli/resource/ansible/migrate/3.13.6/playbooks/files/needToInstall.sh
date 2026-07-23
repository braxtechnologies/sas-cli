#!/bin/bash
set -e

verlte() {
  printf '%s\n%s' "$1" "$2" | sort -C -V
}

if [ -z "$(command -v "docker")" ]; then
  exit 0
fi

currentVersion=$(docker version --format '{{.Server.Version}}')

if [[ "$currentVersion" = "${1}" ]]; then
  exit 1
fi

verlte $currentVersion ${1} && exit 0 || exit 1
