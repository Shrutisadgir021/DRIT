# Dev container / GitHub Codespaces

`devcontainer.json` opens the repository in an Ubuntu container with Docker (docker-in-docker), Node.js 20 and
Python 3.12. After the container is created it runs `docker compose up -d --build`, which builds the image and
starts all 7 services. The first build takes a few minutes.

Forwarded ports:

| Port | What |
|---|---|
| 8000 | Dashboard and API (`/docs` for the API reference); opened in the browser automatically |
| 3000 | Grafana |
| 9090 | Prometheus |

Demo logins are listed in [RUN_GUIDE.md](../RUN_GUIDE.md#3-open-it).

## Who pays

Codespaces usage is billed to the account of the person who creates the codespace, not to the repository owner.
GitHub personal accounts include a free monthly quota (GitHub Free: 120 compute hours and 15 GB-month of storage).
Compute hours are counted with a multiplier equal to the machine's core count, and this configuration asks for a
4-core machine, so the free quota lasts about 30 hours of running time. Stop the codespace when you are done, and
delete it to free the storage. Current numbers:
[GitHub Codespaces billing](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces).

## Other editors

The same file works with the VS Code Dev Containers extension and the `devcontainer` CLI on any machine with Docker.
