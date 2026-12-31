import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from dri import models  # noqa: F401  (register tables on Base)
from dri.config import Settings
from dri.db import Base
from dri.main import create_app


@pytest.fixture()
def client(tmp_path):
    # DRI_TEST_DATABASE_URL runs the suite against another database (e.g. PostgreSQL); tables are reset per test.
    url = os.environ.get("DRI_TEST_DATABASE_URL")
    if url:
        engine = create_engine(url)
        Base.metadata.drop_all(engine)
        engine.dispose()
    app = create_app(Settings(data_dir=tmp_path / "data", frontend_dist=tmp_path / "nofrontend", seed_demo=True,
                              database_url=url))
    with TestClient(app) as c:
        yield c


def _login(client, user):
    r = client.post("/api/auth/login", json={"username": user, "password": f"{user}123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def admin(client):
    return _login(client, "admin")


@pytest.fixture()
def operator(client):
    return _login(client, "operator")


@pytest.fixture()
def viewer(client):
    return _login(client, "viewer")


@pytest.fixture()
def app_detail(client, admin):
    return client.get("/api/applications/1", headers=admin).json()


def resource_id(detail, key, side):
    c = next(c for c in detail["components"] if c["key"] == key)
    return c["resources"][side]["id"]


def check(run, check_id):
    return next(r for r in run["results"] if r["check_id"] == check_id)


def strategy(run_or_opt, t):
    opt = run_or_opt.get("optimization", run_or_opt)
    return next(s for s in opt["strategies"] if s["type"] == t)
