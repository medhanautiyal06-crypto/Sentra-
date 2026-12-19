from fastapi.testclient import TestClient

from app.main import app

DEHRADUN = {"lat": 30.3165, "lon": 78.0322}


def test_post_case_returns_ranking_with_explanations():
    with TestClient(app) as client:
        body = {**DEHRADUN, "assessment": {"conscious": False, "head_injury": True}}
        res = client.post("/cases", json=body)
    assert res.status_code == 200
    data = res.json()
    assert data["case_id"].startswith("C-") and data["patient_ref"].startswith("P-")
    assert data["severity"] == "critical"
    assert data["ranked"], "expected at least one hospital"
    top = data["ranked"][0]
    assert top["eta_method"] == "fallback"
    assert top["reasons"][0].startswith("ranked 1st")
    assert all(r[0].startswith("excluded:") for r in (e["reasons"] for e in data["excluded"]))


def test_case_can_be_fetched_again():
    with TestClient(app) as client:
        created = client.post("/cases", json={**DEHRADUN, "assessment": {"conscious": True, "minor_only": True}}).json()
        fetched = client.get(f"/cases/{created['case_id']}").json()
    assert fetched["severity"] == "stable"
    assert fetched["ranked"] == created["ranked"]


def test_invalid_location_is_rejected():
    with TestClient(app) as client:
        res = client.post("/cases", json={"lat": 999, "lon": 78, "assessment": {"conscious": True}})
    assert res.status_code == 422
