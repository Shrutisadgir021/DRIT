"""Case studies (experiments/case_studies): definitions load, every value has provenance, results are deterministic,
match the committed results, and the registration payload gives the same T0 decision through the API."""
import copy
import json

from sqlalchemy import select

from dri.case_studies import CASE_DIR, CASE_IDS, definition_problems, hashable, load_cases, provenance_paths, run_all
from dri.engine.util import sha256_hex


def test_definitions_load_with_full_provenance():
    defs = load_cases()
    assert [d["case_study"] for d in defs] == list(CASE_IDS)
    for d in defs:
        app = d["application"]
        assert app["name"].startswith("Case study: ")
        assert "Not affiliated with" in app["description"] and d["sources"][0] in app["description"]
        assert definition_problems(d) == []
        paths = provenance_paths(app)
        assert paths and all(p in d["provenance"] for p in paths)
        for tp in d["time_points"]:
            assert tp["provenance"] and all(ch["provenance"] for ch in tp["state_changes"])


def test_missing_or_empty_provenance_is_rejected():
    d = copy.deepcopy(load_cases()[0])
    d["provenance"].pop("components.db.data_size_gb")
    d["provenance"]["policy.max_rpo_min"] = {"source": d["sources"][0]}  # a source without a quote is not enough
    d["time_points"][1]["state_changes"][0]["provenance"] = {}
    probs = " ".join(definition_problems(d))
    assert "provenance[components.db.data_size_gb]: provenance missing" in probs
    assert "provenance[policy.max_rpo_min]: source without quote_or_section" in probs
    assert "state_changes[0]" in probs


def test_run_is_deterministic_isolated_and_matches_committed_results(client, tmp_path):
    from dri.db import SessionLocal
    from dri.models import Application
    r1 = run_all(tmp_path / "a")
    r2 = run_all(tmp_path / "b")
    assert r1["expectation_mismatches"] == []
    h = sha256_hex(hashable(r1))
    assert h == sha256_hex(hashable(r2))
    committed = json.loads((CASE_DIR / "results.json").read_text(encoding="utf-8"))
    assert committed["manifest"]["results_sha256"] == h, "run scripts/run_case_studies.py to refresh the outputs"
    with SessionLocal() as s:  # nothing was registered in the product database
        assert [a.name for a in s.scalars(select(Application))] == ["Banking API"]
    t0 = {c["id"]: c["time_points"][0]["outcome"] for c in r1["cases"]}
    assert t0["gitlab_2017"]["decision"] == "RECOVERY_APPROVABLE"
    assert any(x["check_id"] == "backup.integrity:db" and x["status"] == "fail" for x in t0["gitlab_2017"]["checks"])


def test_registration_payload_gives_the_same_t0_decision_via_the_api(client, admin, tmp_path):
    before = client.get("/api/applications/1", headers=admin).json()
    expected = {c["id"]: c["time_points"][0]["outcome"]["decision"] for c in run_all(tmp_path)["cases"]}
    for d in load_cases():
        r = client.post("/api/applications", json=d["application"], headers=admin)
        assert r.status_code == 201, r.text
        run = client.post(f"/api/applications/{r.json()['id']}/validate", headers=admin).json()
        assert run["final_decision"] == expected[d["case_study"]]
        assert client.post("/api/applications", json=d["application"], headers=admin).status_code == 409  # idempotent by name
    after = client.get("/api/applications/1", headers=admin).json()
    assert {k: after[k] for k in ("name", "components", "dependencies", "policy", "strategies")} == \
           {k: before[k] for k in ("name", "components", "dependencies", "policy", "strategies")}
