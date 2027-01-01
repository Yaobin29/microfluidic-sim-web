from __future__ import annotations

import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mfsim.core import JobNotFound, JobStore, SimulationRequest  # noqa: E402


store = JobStore()

app = FastAPI(title="Microfluidic Simulation Web", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def read_job_or_404(job_id: str) -> dict:
    try:
        return store.read_job(job_id)
    except JobNotFound:
        raise HTTPException(status_code=404, detail="job not found") from None


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "repo_root": str(store.paths.repo_root), "output_root": str(store.paths.output_root)}


@app.post("/api/jobs")
def create_job(payload: SimulationRequest) -> dict:
    return store.create_job(payload)


@app.get("/api/jobs")
def list_jobs() -> dict:
    return {"jobs": store.list_jobs()}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    return read_job_or_404(job_id)


@app.get("/api/jobs/{job_id}/artifacts")
def get_artifacts(job_id: str) -> dict:
    return store.collect_artifacts(job_id)


@app.get("/api/jobs/{job_id}/file")
def get_file(job_id: str, path: str) -> FileResponse:
    root = store.output_dir(job_id).resolve()
    target = Path(path)
    if not target.is_absolute():
        target = root / target
    target = target.resolve()
    if root not in target.parents and target != root:
        raise HTTPException(status_code=403, detail="file is outside this job output")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="file not found")
    return FileResponse(target)
