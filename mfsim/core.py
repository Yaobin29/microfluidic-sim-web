"""Simulation request models and the local job store.

The FastAPI backend and the MCP server share this module, so both surfaces
validate requests and run jobs the same way.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNNER_SCRIPT = "scripts/run_t_junction_ratio_sweep.py"


@dataclass(frozen=True)
class SimPaths:
    """Where the runner script lives and where jobs and outputs are written."""

    repo_root: Path
    jobs_root: Path
    output_root: Path


def resolve_paths() -> SimPaths:
    """Read the paths from the environment, falling back to the monorepo layout.

    ``MFSIM_REPO_ROOT`` is the directory that contains ``scripts/run_t_junction_ratio_sweep.py``.
    ``MFSIM_JOBS_ROOT`` and ``MFSIM_OUTPUT_ROOT`` override where job state and outputs go.
    """

    repo_root = Path(os.environ.get("MFSIM_REPO_ROOT") or PROJECT_ROOT.parents[1]).resolve()
    jobs_root = Path(os.environ.get("MFSIM_JOBS_ROOT") or PROJECT_ROOT / "local-runtime" / "jobs").resolve()
    output_root = Path(
        os.environ.get("MFSIM_OUTPUT_ROOT")
        or repo_root / "outputs" / "research" / "2026-05" / "microfluidic-sim-web-jobs"
    ).resolve()
    return SimPaths(repo_root=repo_root, jobs_root=jobs_root, output_root=output_root)


class JobNotFound(LookupError):
    """No job with the requested id exists in the jobs root."""


class _StrictModel(BaseModel):
    """Reject unknown fields, so a misspelled parameter never silently runs with its default."""

    model_config = ConfigDict(extra="forbid")


class GeometrySpec(_StrictModel):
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


class MaterialSpec(_StrictModel):
    gelma_wt_percent: float = Field(5.0, ge=0.0, le=30.0)
    sigma_n_m: float = Field(0.008, gt=0.0001, le=0.1)
    contact_angle_deg: float = Field(110.0, ge=0.0, le=180.0)
    water_density: float = Field(1000.0, gt=500.0, le=1500.0)
    oil_density: float = Field(838.0, gt=500.0, le=1500.0)
    water_kinematic_viscosity: float = Field(1.0e-5, gt=1.0e-7, le=1.0e-3)
    oil_kinematic_viscosity: float = Field(3.198090692124105e-5, gt=1.0e-7, le=1.0e-3)


class RenderSpec(_StrictModel):
    aspect_ratio: Literal["16:9", "4:3"] = "16:9"
    fps: int = Field(24, ge=12, le=60)
    comparison_duration_s: float = Field(6.0, ge=2.0, le=30.0)
    single_case_duration_s: float = Field(3.0, ge=1.0, le=20.0)


class SimulationRequest(_StrictModel):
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


class JobStore:
    """Job state on disk: one ``<jobs_root>/<job_id>/job.json`` per job."""

    def __init__(self, paths: SimPaths | None = None) -> None:
        self.paths = paths or resolve_paths()

    def job_dir(self, job_id: str) -> Path:
        return self.paths.jobs_root / job_id

    def job_state_path(self, job_id: str) -> Path:
        return self.job_dir(job_id) / "job.json"

    def read_job(self, job_id: str) -> dict:
        path = self.job_state_path(job_id)
        if not path.exists():
            raise JobNotFound(job_id)
        return json.loads(path.read_text())

    def write_job(self, job: dict) -> None:
        self.job_dir(job["id"]).mkdir(parents=True, exist_ok=True)
        path = self.job_state_path(job["id"])
        # Write aside and rename, so a concurrent reader sees the old or the new state, never a partial file.
        temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            temp.write_text(json.dumps(job, indent=2) + "\n")
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)

    def list_jobs(self) -> list[dict]:
        self.paths.jobs_root.mkdir(parents=True, exist_ok=True)
        return [json.loads(path.read_text()) for path in sorted(self.paths.jobs_root.glob("*/job.json"), reverse=True)]

    def output_dir(self, job_id: str) -> Path:
        return self.paths.output_root / job_id

    def relative_output_root(self, job_id: str) -> str:
        output = self.output_dir(job_id)
        try:
            return str(output.relative_to(self.paths.repo_root))
        except ValueError:
            return str(output)

    def build_command(self, job: dict) -> list[str]:
        payload = job["request"]
        geometry = payload["geometry"]
        material = payload["material"]
        render = payload["render"]
        return [
            sys.executable,
            RUNNER_SCRIPT,
            "--output-root",
            self.relative_output_root(job["id"]),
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

    def collect_artifacts(self, job_id: str) -> dict:
        root = self.output_dir(job_id)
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

    def create_job(self, payload: SimulationRequest, *, background: bool = True) -> dict:
        """Persist a queued job and start it; ``background=False`` runs it before returning."""

        job_id = uuid.uuid4().hex[:12]
        job = {
            "id": job_id,
            "title": payload.title,
            "status": "queued",
            "created_at": now_iso(),
            "request": payload.model_dump(),
            "output_root": str(self.output_dir(job_id)),
        }
        self.write_job(job)
        if background:
            threading.Thread(target=self.run_job, args=(job_id,), daemon=True).start()
        else:
            self.run_job(job_id)
        return self.read_job(job_id)

    def run_job(self, job_id: str) -> None:
        job = self.read_job(job_id)
        command = self.build_command(job)
        job.update({"status": "running", "started_at": now_iso(), "command": command})
        self.write_job(job)
        log_path = self.job_dir(job_id) / "runner.log"
        if job["request"]["run_mode"] == "dry-run":
            job.update({"status": "dry-run", "finished_at": now_iso(), "artifacts": self.collect_artifacts(job_id)})
            self.write_job(job)
            return
        runner = self.paths.repo_root / RUNNER_SCRIPT
        if not runner.exists():
            job.update({
                "status": "failed",
                "finished_at": now_iso(),
                "error": f"runner script not found: {runner}. Set MFSIM_REPO_ROOT to the directory that contains {RUNNER_SCRIPT}.",
            })
            self.write_job(job)
            return
        try:
            with log_path.open("w") as log:
                # The MCP server's stdin carries the protocol; a runner that inherits it would swallow messages.
                subprocess.run(
                    command,
                    cwd=self.paths.repo_root,
                    check=True,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            job.update({"status": "succeeded", "finished_at": now_iso(), "artifacts": self.collect_artifacts(job_id)})
        except subprocess.CalledProcessError as exc:
            job.update({"status": "failed", "finished_at": now_iso(), "error": str(exc), "log_path": str(log_path)})
        self.write_job(job)
