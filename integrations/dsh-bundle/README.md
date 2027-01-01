# @c2c/dsh-microfluidic-sim

DeepSeek Harness bundle for the T-junction microdroplet simulation. It adds one row, `mfsim-mcp-server`, which registers the `microfluidic-sim` MCP server with the Host's MCP manager. dsh shows its tools as `mcp__microfluidic-sim__microfluidic_*`:

| Tool | Use |
|---|---|
| `microfluidic_describe_parameters` | Every parameter with its default and allowed range, for explaining choices to a first-time user |
| `microfluidic_validate_request` | Check a request without running it; returns the normalized request or the unknown and out-of-range fields |
| `microfluidic_submit_job` | Submit a job; `dry-run` records the runner command only, `openfoam` starts a real run in the background |
| `microfluidic_get_job` | One job's status, request, command and artifacts |
| `microfluidic_list_jobs` | All jobs, newest first |

The tools are global, so they also appear in sessions that use the Clinical-to-Chip preset from `@c2c/dsh-core`. The two bundles install, update and roll back independently.

## Requirements

- dsh `>=0.3.0-rc.4 <0.4.0`, with a profile that mounts the MCP manager (the shipped `web` profile does).
- The simulation package with its MCP extra, installed editable so its default paths resolve inside the checkout:

```sh
pip install -e "/path/to/microfluidic-sim-web[mcp]"
```

- For `openfoam` runs: Docker/OpenFOAM/ParaView/ffmpeg and the validated runner `scripts/run_t_junction_ratio_sweep.py`. Point `MFSIM_REPO_ROOT` at the directory that contains it.

## Install

```sh
dsh plugin --profile web add /path/to/microfluidic-sim-web/integrations/dsh-bundle
```

To set the command or paths, override the row in `$DSH_HOME/profiles/web/cordis.patch.yml`. A listed `config` replaces the row's whole config:

```yaml
- id: mfsim-mcp-server
  config:
    serverName: microfluidic-sim
    transport: stdio
    command: /path/to/venv/bin/mfsim-mcp
    args: []
    env:
      MFSIM_REPO_ROOT: /path/to/runner-repo
```

## Versioning

The bundle version in `package.json` is independent of the Python package version in `pyproject.toml`. Changing a row here restarts only this MCP server; other servers keep running.
