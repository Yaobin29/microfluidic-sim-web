import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp.server.fastmcp")
from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TOOLS = {
    "microfluidic_describe_parameters",
    "microfluidic_validate_request",
    "microfluidic_submit_job",
    "microfluidic_get_job",
    "microfluidic_list_jobs",
}


async def _session_run(tmp: Path) -> dict:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mfsim.mcp_server"],
        cwd=str(ROOT),
        env={**os.environ, "MFSIM_REPO_ROOT": str(tmp / "repo"), "MFSIM_JOBS_ROOT": str(tmp / "jobs")},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            names = {tool.name for tool in (await session.list_tools()).tools}

            async def call(name: str, args: dict) -> dict:
                result = await session.call_tool(name, args)
                return json.loads(result.content[0].text)

            return {
                "names": names,
                "describe": await call("microfluidic_describe_parameters", {}),
                "invalid": await call("microfluidic_validate_request", {"request": {"water_flow_ul_min": -1}}),
                "submit": await call("microfluidic_submit_job", {"request": {"run_mode": "dry-run"}}),
                "default_validate": await call("microfluidic_validate_request", {"request": {}}),
                "default_submit": await call("microfluidic_submit_job", {"request": {}}),
            }


def test_mcp_tools(tmp_path: Path) -> None:
    out = asyncio.run(asyncio.wait_for(_session_run(tmp_path), timeout=60))
    assert TOOLS <= out["names"]
    names = [p["name"] for p in out["describe"]["parameters"]]
    assert "water_flow_ul_min" in names and "geometry" in names
    assert out["invalid"]["valid"] is False
    assert out["invalid"]["errors"][0]["field"] == "water_flow_ul_min"
    assert out["submit"]["submitted"] is True
    assert out["submit"]["job"]["status"] == "dry-run"
    assert out["default_validate"]["request"]["run_mode"] == "dry-run"
    assert out["default_submit"]["job"]["status"] == "dry-run"
