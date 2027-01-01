"""MCP server for the T-junction microdroplet simulation.

Exposes parameter help, request validation and the local job store as MCP tools,
so an agent host (for example DeepSeek Harness) can plan and submit simulations.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ValidationError

from mfsim import __version__
from mfsim.core import JobNotFound, JobStore, SimulationRequest

MCP = FastMCP(
    "microfluidic-sim",
    instructions=(
        "Plan and run T-junction microdroplet (water/GelMA in oil) VOF simulations. "
        "Call microfluidic_describe_parameters first, validate a request before submitting it, "
        "and use run_mode 'dry-run' unless the user asks for a real OpenFOAM run."
    ),
)


def _describe(model: type[BaseModel]) -> list[dict[str, Any]]:
    fields = []
    for name, info in model.model_fields.items():
        nested = info.annotation if isinstance(info.annotation, type) and issubclass(info.annotation, BaseModel) else None
        if nested is not None:
            fields.append({"name": name, "fields": _describe(nested)})
            continue
        bounds = {}
        for item in info.metadata:
            for key in ("gt", "ge", "lt", "le", "min_length", "max_length"):
                value = getattr(item, key, None)
                if value is not None:
                    bounds[key] = value
        default = info.get_default(call_default_factory=True)
        fields.append({"name": name, "default": default, "bounds": bounds, "type": str(info.annotation)})
    return fields


def _errors(exc: ValidationError) -> list[dict[str, Any]]:
    return [{"field": ".".join(str(part) for part in err["loc"]), "message": err["msg"]} for err in exc.errors()]


@MCP.tool()
def microfluidic_describe_parameters() -> dict[str, Any]:
    """List every simulation parameter with its default and allowed range.

    Units are in the field names: _mm millimetres, _ul_min microlitres per minute,
    _s seconds, _deg degrees, sigma_n_m surface tension in N/m, densities in kg/m^3,
    kinematic viscosities in m^2/s. Use this to explain choices to a first-time user.
    """

    return {"server_version": __version__, "parameters": _describe(SimulationRequest)}


def _with_mcp_defaults(request: dict[str, Any]) -> dict[str, Any]:
    """Default run_mode to 'dry-run' so an agent never starts OpenFOAM by omission."""

    if isinstance(request, dict) and "run_mode" not in request:
        return {**request, "run_mode": "dry-run"}
    return request


@MCP.tool()
def microfluidic_validate_request(request: dict[str, Any]) -> dict[str, Any]:
    """Check a simulation request without running it.

    Omitted fields take their defaults, except run_mode, which defaults to 'dry-run' here.
    Returns the complete normalized request, or the list of fields that are
    unknown or out of range with the reason.
    """

    try:
        normalized = SimulationRequest.model_validate(_with_mcp_defaults(request))
    except ValidationError as exc:
        return {"valid": False, "errors": _errors(exc)}
    return {"valid": True, "request": normalized.model_dump()}


@MCP.tool()
def microfluidic_submit_job(request: dict[str, Any]) -> dict[str, Any]:
    """Validate and submit a simulation job.

    run_mode 'dry-run' records the job and its runner command without computing anything.
    run_mode 'openfoam' starts a real OpenFOAM run in the background; it needs a prepared
    compute environment and can take a long time. Omitted run_mode means 'dry-run'. Poll microfluidic_get_job for its status.
    """

    try:
        payload = SimulationRequest.model_validate(_with_mcp_defaults(request))
    except ValidationError as exc:
        return {"submitted": False, "errors": _errors(exc)}
    store = JobStore()
    job = store.create_job(payload, background=payload.run_mode == "openfoam")
    return {"submitted": True, "job": job}


@MCP.tool()
def microfluidic_get_job(job_id: str) -> dict[str, Any]:
    """Read one job's status, request, runner command and, when finished, its artifacts."""

    try:
        return {"found": True, "job": JobStore().read_job(job_id)}
    except JobNotFound:
        return {"found": False, "job_id": job_id}


@MCP.tool()
def microfluidic_list_jobs() -> dict[str, Any]:
    """List all jobs, newest first, with their status."""

    jobs = JobStore().list_jobs()
    return {"count": len(jobs), "jobs": [{key: job.get(key) for key in ("id", "title", "status", "created_at")} for job in jobs]}


def main() -> None:
    MCP.run(transport="stdio")


if __name__ == "__main__":
    main()
