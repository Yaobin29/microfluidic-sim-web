import threading
from pathlib import Path

import pytest
from pydantic import ValidationError

from mfsim.core import RUNNER_SCRIPT, JobNotFound, JobStore, SimPaths, SimulationRequest


@pytest.fixture
def store(tmp_path: Path) -> JobStore:
    return JobStore(SimPaths(repo_root=tmp_path / "repo", jobs_root=tmp_path / "jobs", output_root=tmp_path / "out"))


def test_defaults_are_valid() -> None:
    request = SimulationRequest()
    assert request.water_flow_ul_min == 20.0
    assert request.oil_flows_ul_min == [60, 90, 120, 150, 180, 220]


def test_reservoir_must_end_upstream() -> None:
    with pytest.raises(ValidationError):
        SimulationRequest.model_validate({"geometry": {"water_reservoir_xmax_mm": 0.1}})


def test_dry_run_job_records_command(store: JobStore) -> None:
    job = store.create_job(SimulationRequest(run_mode="dry-run", oil_flows_ul_min=[60, 120]), background=False)
    assert job["status"] == "dry-run"
    assert job["command"][1] == "scripts/run_t_junction_ratio_sweep.py"
    flows = job["command"][job["command"].index("--oil-flows") + 1:job["command"].index("--water-flow")]
    assert flows == ["60.0", "120.0"]
    assert [j["id"] for j in store.list_jobs()] == [job["id"]]


def test_openfoam_without_runner_fails_with_hint(store: JobStore) -> None:
    job = store.create_job(SimulationRequest(run_mode="openfoam"), background=False)
    assert job["status"] == "failed"
    assert "MFSIM_REPO_ROOT" in job["error"]


def test_missing_job(store: JobStore) -> None:
    with pytest.raises(JobNotFound):
        store.read_job("nope")


def test_paths_from_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from mfsim.core import resolve_paths

    monkeypatch.setenv("MFSIM_REPO_ROOT", str(tmp_path / "r"))
    monkeypatch.setenv("MFSIM_JOBS_ROOT", str(tmp_path / "j"))
    monkeypatch.delenv("MFSIM_OUTPUT_ROOT", raising=False)
    paths = resolve_paths()
    assert paths.jobs_root == (tmp_path / "j").resolve()
    assert paths.output_root == (tmp_path / "r" / "outputs" / "research" / "2026-05" / "microfluidic-sim-web-jobs").resolve()


@pytest.mark.parametrize(
    "payload",
    [
        {"oil_flow_ul_min": [300]},
        {"geometry": {"depth": 0.2}},
        {"material": {"gelma_percent": 10}},
        {"render": {"frames": 30}},
    ],
)
def test_unknown_fields_are_rejected(payload: dict) -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        SimulationRequest.model_validate(payload)


def test_job_file_is_never_read_half_written(store: JobStore) -> None:
    job = {"id": "abc", "status": "running", "padding": "x" * 200_000}
    store.write_job(job)
    done = threading.Event()

    def rewrite() -> None:
        try:
            for _ in range(200):
                store.write_job(job)
        finally:
            done.set()

    writer = threading.Thread(target=rewrite)
    writer.start()
    try:
        while not done.is_set():
            assert store.read_job("abc") == job
    finally:
        writer.join()
    assert [path.name for path in store.job_dir("abc").iterdir()] == ["job.json"]


def test_runner_failure_is_recorded(store: JobStore) -> None:
    runner = store.paths.repo_root / RUNNER_SCRIPT
    runner.parent.mkdir(parents=True)
    runner.write_text("raise SystemExit(3)")
    job = store.create_job(SimulationRequest(run_mode="openfoam"), background=False)
    assert job["status"] == "failed"
