# Runner image for the DRIT live harness (experiments/live).
# Python 3.12 + psycopg 3 (probes, promotion, issue counts) + networkx (to evaluate the working-tree DRIT engine),
# the Docker CLI and its compose plugin (drives the host engine through the mounted /var/run/docker.sock) and
# iproute2 (tc/netem in a sidecar that shares the replica's network namespace).
FROM docker:27-cli AS dockercli

FROM python:3.12-slim
COPY --from=dockercli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=dockercli /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose
RUN apt-get update \
 && apt-get install -y --no-install-recommends iproute2 \
 && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir "psycopg[binary]==3.3.11" "networkx==3.7"
WORKDIR /work
