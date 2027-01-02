"""Login rate limiting and the default (demo) password warning."""
import threading

import pytest

from dri.config import Settings
from dri.security import LoginLimiter

LOGIN = "/api/auth/login"


def _login(client, user, pw):
    return client.post(LOGIN, json={"username": user, "password": pw})


def test_lockout_after_five_failures(client, admin):
    for _ in range(5):
        assert _login(client, "viewer", "wrong").status_code == 401
    r = _login(client, "viewer", "viewer123")  # even the right password is refused while locked out
    assert r.status_code == 429
    assert 1 <= int(r.headers["Retry-After"]) <= 300
    assert "too many failed sign-in attempts" in r.json()["detail"]
    # other users from the same address are not affected
    assert _login(client, "admin", "admin123").status_code == 200
    log = client.get("/api/audit", headers=admin).json()
    (lock,) = [entry for entry in log if entry["action"] == "auth.lockout"]
    assert lock["actor"] == "viewer" and lock["outcome"] == "locked" and lock["target"] == "client:testclient"
    assert lock["details"]["failures"] == 5 and lock["details"]["window_s"] == 300
    assert sum(1 for entry in log if entry["action"] == "auth.login" and entry["outcome"] == "denied") == 5


def test_success_resets_the_counter(client):
    for _ in range(4):
        assert _login(client, "operator", "nope").status_code == 401
    assert _login(client, "operator", "operator123").status_code == 200
    for _ in range(4):
        assert _login(client, "operator", "nope").status_code == 401
    assert _login(client, "operator", "operator123").status_code == 200


def test_unknown_users_are_limited_too(client):
    for _ in range(5):
        assert _login(client, "mallory", "x").status_code == 401
    assert _login(client, "mallory", "x").status_code == 429


def test_limiter_window_and_keys():
    now = [1000.0]
    lim = LoginLimiter(max_failures=2, window_s=10, clock=lambda: now[0])
    k = ("alice", "10.0.0.1")
    assert lim.failure(k) is None and lim.retry_after(k) is None
    assert lim.failure(k) == 10 and lim.retry_after(k) == 10
    assert lim.retry_after(("alice", "10.0.0.2")) is None  # per (username, IP)
    now[0] += 4.2
    assert lim.retry_after(k) == 6
    now[0] += 6
    assert lim.retry_after(k) is None  # oldest failure left the window
    lim.failure(k)
    lim.reset(k)
    assert lim.retry_after(k) is None
    off = LoginLimiter(max_failures=0, window_s=10)
    for _ in range(50):
        assert off.failure(k) is None
    assert off.retry_after(k) is None


def test_limiter_is_thread_safe():
    lim = LoginLimiter(max_failures=1000, window_s=60)
    k = ("bob", "1.2.3.4")
    threads = [threading.Thread(target=lambda: [lim.failure(k) for _ in range(100)]) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(lim._failures[k]) == 800


def test_limiter_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("DRI_LOGIN_MAX_FAILURES", "3")
    monkeypatch.setenv("DRI_LOGIN_WINDOW_S", "60")
    s = Settings(data_dir=tmp_path)
    assert (s.login_max_failures, s.login_window_s) == (3, 60)
    monkeypatch.setenv("DRI_LOGIN_WINDOW_S", "0")
    with pytest.raises(ValueError, match="DRI_LOGIN_WINDOW_S"):
        Settings(data_dir=tmp_path)


def test_default_passwords_reported_to_admins_only(client, admin, operator, viewer):
    s = client.get("/api/system", headers=admin).json()
    assert s["default_passwords_in_use"] == ["admin", "operator", "viewer"]
    for h in (operator, viewer):
        assert "default_passwords_in_use" not in client.get("/api/system", headers=h).json()
    users = {u["username"]: u["id"] for u in client.get("/api/users", headers=admin).json()}
    client.patch(f"/api/users/{users['viewer']}", json={"password": "a-better-pass-1"}, headers=admin)
    client.post("/api/auth/password", json={"current_password": "operator123", "new_password": "another-pass-2"},
                headers=operator)
    assert client.get("/api/system", headers=admin).json()["default_passwords_in_use"] == ["admin"]
    # a warning only: the demo admin login keeps working
    assert _login(client, "admin", "admin123").status_code == 200
