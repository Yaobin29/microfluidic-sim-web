from __future__ import annotations

import json
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator


REPO_ROOT = Path(__file__).resolve().parents[3]
PROJECT_ROOT = Path(__file__).resolve().parents[1]
JOBS_ROOT = PROJECT_ROOT / "local-runtime" / "jobs"
OUTPUT_ROOT = REPO_ROOT / "outputs" / "research" / "2026-05" / "microfluidic-sim-web-jobs"


class GeometrySpec(BaseModel):
    depth_mm: float = Field(0.3, gt=0.05, le=2.0)
    water_reservoir_xmin_mm: float = Field(-2.0, ge=-10.0, lt=-0.1)
    water_reservoir_xmax_mm: float = Field(-0.6, ge=-5.0, le=-0.05)
    water_reservoir_half_height_mm: float = Field(0.2, gt=0.02, le=2.0)
    nozzle_half_height_mm: float = Field(0.06, gt=0.01, le=0.5)
    oil_half_width_mm: float = Field(0.1, gt=0.02, le=1.0)
    oil_half_height_mm: float = Field(1.2, gt=0.2, le=5.0)
    outlet_xmax_mm: float = Field(3.0, gt=0.5, le=20.0)
    outlet_half_height_mm: float = Field(0.15, gt=0.02, le=2.0)

    @field_validator("water_reservoir_xmax_mm")
    @classmethod
    def reservoir_must_end_upstream(cls, value: float) -> float:
        if value >= 0:
            raise ValueError("water reservoir must end upstream of the junction")
        return value


class MaterialSpec(BaseModel):
    gelma_wt_percent: float = Field(5.0, ge=0.0, le=30.0)
    sigma_n_m: float = Field(0.008, gt=0.0001, le=0.1)
    contact_angle_deg: float = Field(110.0, ge=0.0, le=180.0)
    water_density: float = Field(1000.0, gt=500.0, le=1500.0)
    oil_density: float = Field(838.0, gt=500.0, le=1500.0)
    water_kinematic_viscosity: float = Field(1.0e-5, gt=1.0e-7, le=1.0e-3)
    oil_kinematic_viscosity: float = Field(3.198090692124105e-5, gt=1.0e-7, le=1.0e-3)


class RenderSpec(BaseModel):
    aspect_ratio: Literal["16:9", "4:3"] = "16:9"
    fps: int = Field(24, ge=12, le=60)
    comparison_duration_s: float = Field(6.0, ge=2.0, le=30.0)
    single_case_duration_s: float = Field(3.0, ge=1.0, le=20.0)


class SimulationRequest(BaseModel):
    title: str = Field("T-junction ratio sweep", min_length=1, max_length=120)
    water_flow_ul_min: float = Field(20.0, gt=0.1, le=500.0)
    oil_flows_ul_min: list[float] = Field(default_factory=lambda: [60, 90, 120, 150, 180, 220])
    end_time_s: float = Field(0.06, gt=0.002, le=0.5)
    write_interval_s: float = Field(0.002, gt=0.0001, le=0.05)
    target_cell_mm: float = Field(0.035, gt=0.005, le=0.2)
    run_mode: Literal["openfoam", "dry-run"] = "openfoam"
    geometry: GeometrySpec = Field(default_factory=GeometrySpec)
    material: MaterialSpec = Field(default_factory=MaterialSpec)
    render: RenderSpec = Field(default_factory=RenderSpec)

    @field_validator("oil_flows_ul_min")
    @classmethod
    def validate_oil_flows(cls, value: list[float]) -> list[float]:
        if not value or len(value) > 8:
            raise ValueError("provide between 1 and 8 oil-flow values")
        if any(flow <= 0 or flow > 1000 for flow in value):
            raise ValueError("oil-flow values must be within 0 to 1000 uL/min")
        return value


GeometrySpec.model_rebuild()
MaterialSpec.model_rebuild()
RenderSpec.model_rebuild()
SimulationRequest.model_rebuild()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def job_dir(job_id: str) -> Path:
    return JOBS_ROOT / job_id


def job_state_path(job_id: str) -> Path:
    return job_dir(job_id) / "job.json"


def read_job(job_id: str) -> dict:
    path = job_state_path(job_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail="job not found")
    return json.loads(path.read_text())


def write_job(job: dict) -> None:
    folder = job_dir(job["id"])
    folder.mkdir(parents=True, exist_ok=True)
    job_state_path(job["id"]).write_text(json.dumps(job, indent=2) + "\n")


def relative_output_root(job_id: str) -> str:
    return str((OUTPUT_ROOT / job_id).relative_to(REPO_ROOT))


def build_command(job: dict) -> list[str]:
    payload = job["request"]
    geometry = payload["geometry"]
    material = payload["material"]
    render = payload["render"]
    cmd = [
        sys.executable,
        "scripts/run_t_junction_ratio_sweep.py",
        "--output-root",
        relative_output_root(job["id"]),
        "--oil-flows",
        *[str(flow) for flow in payload["oil_flows_ul_min"]],
        "--water-flow",
        str(payload["water_flow_ul_min"]),
        "--end-time-s",
        str(payload["end_time_s"]),
        "--write-interval-s",
        str(payload["write_interval_s"]),
        "--target-cell-mm",
        str(payload["target_cell_mm"]),
        "--fps",
        str(render["fps"]),
        "--comparison-duration-s",
        str(render["comparison_duration_s"]),
        "--single-case-duration-s",
        str(render["single_case_duration_s"]),
        "--depth-mm",
        str(geometry["depth_mm"]),
        "--water-reservoir-xmin-mm",
        str(geometry["water_reservoir_xmin_mm"]),
        "--water-reservoir-xmax-mm",
        str(geometry["water_reservoir_xmax_mm"]),
        "--water-reservoir-half-height-mm",
        str(geometry["water_reservoir_half_height_mm"]),
        "--nozzle-half-height-mm",
        str(geometry["nozzle_half_height_mm"]),
        "--oil-half-width-mm",
        str(geometry["oil_half_width_mm"]),
        "--oil-half-height-mm",
        str(geometry["oil_half_height_mm"]),
        "--outlet-xmax-mm",
        str(geometry["outlet_xmax_mm"]),
        "--outlet-half-height-mm",
        str(geometry["outlet_half_height_mm"]),
        "--sigma-n-m",
        str(material["sigma_n_m"]),
        "--contact-angle-deg",
        str(material["contact_angle_deg"]),
        "--water-density",
        str(material["water_density"]),
        "--oil-density",
        str(material["oil_density"]),
        "--water-kinematic-viscosity",
        str(material["water_kinematic_viscosity"]),
        "--oil-kinematic-viscosity",
        str(material["oil_kinematic_viscosity"]),
    ]
    return cmd


def collect_artifacts(job_id: str) -> dict:
    root = OUTPUT_ROOT / job_id
    summary = root / "t-junction-ratio-sweep-summary.json"
    report = root / "t-junction-ratio-sweep-result.md"
    comparison = root / "summary-videos" / "t-junction-ratio-sweep-comparison.mp4"
    sequence = root / "summary-videos" / "t-junction-ratio-sweep-single-sequence.mp4"
    preview = root / "summary-videos" / "t-junction-ratio-sweep-comparison-preview.png"
    files = {
        "output_root": str(root),
        "summary_json": str(summary) if summary.exists() else None,
        "report_md": str(report) if report.exists() else None,
        "comparison_mp4": str(comparison) if comparison.exists() else None,
        "single_sequence_mp4": str(sequence) if sequence.exists() else None,
        "preview_png": str(preview) if preview.exists() else None,
    }
    if summary.exists():
        files["summary"] = json.loads(summary.read_text())
    return files


def run_job(job_id: str) -> None:
    job = read_job(job_id)
    command = build_command(job)
    job.update({"status": "running", "started_at": now_iso(), "command": command})
    write_job(job)
    log_path = job_dir(job_id) / "runner.log"
    if job["request"]["run_mode"] == "dry-run":
        job.update({"status": "dry-run", "finished_at": now_iso(), "artifacts": collect_artifacts(job_id)})
        write_job(job)
        return
    try:
        with log_path.open("w") as log:
            subprocess.run(command, cwd=REPO_ROOT, check=True, stdout=log, stderr=subprocess.STDOUT)
        job.update({"status": "succeeded", "finished_at": now_iso(), "artifacts": collect_artifacts(job_id)})
    except subprocess.CalledProcessError as exc:
        job.update({"status": "failed", "finished_at": now_iso(), "error": str(exc), "log_path": str(log_path)})
    write_job(job)


app = FastAPI(title="Microfluidic Simulation Web", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "repo_root": str(REPO_ROOT), "output_root": str(OUTPUT_ROOT)}


@app.post("/api/jobs")
def create_job(payload: SimulationRequest) -> dict:
    job_id = uuid.uuid4().hex[:12]
    job = {
        "id": job_id,
        "title": payload.title,
        "status": "queued",
        "created_at": now_iso(),
        "request": payload.model_dump(),
        "output_root": str(OUTPUT_ROOT / job_id),
    }
    write_job(job)
    threading.Thread(target=run_job, args=(job_id,), daemon=True).start()
    return read_job(job_id)


@app.get("/api/jobs")
def list_jobs() -> dict:
    JOBS_ROOT.mkdir(parents=True, exist_ok=True)
    jobs = [json.loads(path.read_text()) for path in sorted(JOBS_ROOT.glob("*/job.json"), reverse=True)]
    return {"jobs": jobs}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    return read_job(job_id)


@app.get("/api/jobs/{job_id}/artifacts")
def get_artifacts(job_id: str) -> dict:
    return collect_artifacts(job_id)


@app.get("/api/jobs/{job_id}/file")
def get_file(job_id: str, path: str) -> FileResponse:
    root = (OUTPUT_ROOT / job_id).resolve()
    target = Path(path)
    if not target.is_absolute():
        target = root / target
    target = target.resolve()
    if root not in target.parents and target != root:
        raise HTTPException(status_code=403, detail="file is outside this job output")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="file not found")
    return FileResponse(target)
