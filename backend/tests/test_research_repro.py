"""Priority 5: reproducible research."""
from datetime import timedelta

from dri.engine.research import code_fingerprint, input_fingerprint, run_research, strip_volatile
from dri.services import load_state


def _state(client):
    from dri.db import SessionLocal
    from dri.models import Application
    with SessionLocal() as s:
        st = load_state(s, s.get(Application, 1))
    st.now = max(b.created_at for b in st.backups) + timedelta(minutes=60)
    return st


def test_strip_volatile_removes_timings_only():
    d = {"a": 1, "targeted_ms": 3.2, "x_ms": 1, "rows": [{"ms": 1, "k": 2, "timings": {}}], "measured": {"t": 1}}
    assert strip_volatile(d) == {"a": 1, "rows": [{"k": 2}]}


def test_code_fingerprint_is_stable():
    a, b = code_fingerprint(), code_fingerprint()
    assert a == b and len(a["sha256"]) == 64 and a["files"] > 10


def test_research_is_bit_for_bit_reproducible_with_manifest(client, tmp_path):
    st = _state(client)
    r1 = run_research(st.clone(), tmp_path / "s1", (11,))
    r2 = run_research(st.clone(), tmp_path / "s2", (11,))
    m1, m2 = r1["manifest"], r2["manifest"]
    assert m1["results_sha256"] == m2["results_sha256"]
    assert m1["input_sha256"] == m2["input_sha256"] == input_fingerprint(st)
    assert m1["seeds"]["h4_seed_blocks"] == [11]
    for k in ("code", "environment", "reference_time", "parameters", "volatile_fields_excluded"):
        assert m1[k]
    # a different seed block changes H4 (and therefore the results hash) but not the input hash
    r3 = run_research(st.clone(), tmp_path / "s3", (12,))
    assert r3["manifest"]["input_sha256"] == m1["input_sha256"]
    assert r3["manifest"]["results_sha256"] != m1["results_sha256"]


def test_research_endpoint_accepts_reference_time_and_seeds(client, operator):
    app = client.get("/api/applications/1", headers=operator).json()
    rp = next(c for c in app["components"] if c["key"] == "database")["backups"][0]["recovery_point"]
    body = {"reference_time": rp, "h4_seed_blocks": [3]}
    r1 = client.post("/api/applications/1/research", json=body, headers=operator).json()
    r2 = client.post("/api/applications/1/research", json=body, headers=operator).json()
    assert r1["manifest"]["reference_time"].startswith(rp.replace("Z", "")[:19])
    assert r1["manifest"]["results_sha256"] == r2["manifest"]["results_sha256"]
    assert client.post("/api/applications/1/research", json={"h4_seed_blocks": [-1]}, headers=operator).status_code == 422
    assert client.post("/api/applications/1/research", headers=operator).status_code == 200  # body stays optional
