# Runner image for the DRIT real-measurement harness (experiments/real).
# Contains: Python 3.12 + psycopg 3 (orchestrator, load generator, probes), the Docker CLI (talks to the host
# engine through the mounted /var/run/docker.sock) and iproute2 (tc/netem, used from a sidecar that shares
# the target container's network namespace).
FROM docker:27-cli AS dockercli

FROM python:3.12-slim
COPY --from=dockercli /usr/local/bin/docker /usr/local/bin/docker
RUN apt-get update \
 && apt-get install -y --no-install-recommends iproute2 procps \
 && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir "psycopg[binary]==3.2.3"
WORKDIR /work
