# syntax=docker/dockerfile:1

# ---- builder: rebuild the release tarball from source ----
FROM python:3.10-slim AS builder

RUN pip install --no-cache-dir poetry

WORKDIR /src
COPY . .

# Reuse the repo's own build script so the artifact matches the GitHub Release.
RUN chmod +x scripts/build.sh && ./scripts/build.sh

# ---- final: carry artifacts + sync script ----
FROM debian:stable-slim AS final

# sha256sum ships in coreutils; debian-slim already includes it. Guard anyway.
RUN command -v sha256sum >/dev/null 2>&1 || ( \
      apt-get update && apt-get install -y --no-install-recommends coreutils && \
      rm -rf /var/lib/apt/lists/* )

COPY --from=builder /src/dist/sas-cli.v*.tar.gz /src/dist/sas-cli.v*.tar.gz.sha256 /artifacts/
COPY build/docker/sync.sh /usr/local/bin/sync.sh
RUN chmod +x /usr/local/bin/sync.sh

ENTRYPOINT ["/usr/local/bin/sync.sh"]
