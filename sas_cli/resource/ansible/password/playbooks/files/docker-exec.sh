#!/usr/bin/env bash
# Run a command inside the container of a given Swarm service.
# Usage: docker-exec.sh <service> <command>
set -euo pipefail

service=$1
command=$2

container_id="$(docker ps --filter "name=${service}." --format '{{.ID}}' | head -n1)"
if [ -z "$container_id" ]; then
  echo "No running container found for service: ${service}" >&2
  exit 1
fi

docker exec "$container_id" sh -c "$command"
