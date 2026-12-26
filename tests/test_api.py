import importlib
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    monkeypatch.setenv("MFSIM_REPO_ROOT", str(tmp_path / "repo"))
    monkeypatch.setenv("MFSIM_JOBS_ROOT", str(tmp_path / "jobs"))
    import backend.main as main

    return TestClient(importlib.reload(main).app)


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json()["ok"] is True


def test_job_lifecycle(client: TestClient) -> None:
    created = client.post("/api/jobs", json={"run_mode": "dry-run"}).json()
    job = client.get(f"/api/jobs/{created['id']}").json()
    assert job["id"] == created["id"]
    assert [j["id"] for j in client.get("/api/jobs").json()["jobs"]] == [created["id"]]


def test_unknown_job_is_404(client: TestClient) -> None:
    assert client.get("/api/jobs/missing").status_code == 404


def test_invalid_request_is_422(client: TestClient) -> None:
    assert client.post("/api/jobs", json={"oil_flows_ul_min": []}).status_code == 422
