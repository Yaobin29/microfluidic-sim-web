# Microfluidic Simulation Web

Local-first web control plane for T-junction microdroplet VOF simulations.

## What This MVP Does

- Collects water/GelMA flow, oil-flow sweep, chip dimensions, material properties, and rendering settings in a browser UI.
- Creates simulation jobs through a FastAPI backend.
- Calls the validated repository runner: `scripts/run_t_junction_ratio_sweep.py`.
- Stores outputs under `outputs/research/2026-05/microfluidic-sim-web-jobs/<job-id>/`.
- Returns generated videos, reports, summary JSON, and ParaView-readable case outputs.

The browser does not simulate fluid physics directly. It submits parameters to a backend that runs OpenFOAM VOF, then serves the resulting artifacts.

## Current Practical Status

This repository is a private MVP control plane, not yet a fully self-contained SaaS product.

- A new user can run the frontend and backend locally.
- `dry-run` mode works as a lightweight validation path.
- Real `openfoam` mode requires a prepared compute environment with Docker/OpenFOAM/ParaView/ffmpeg and the validated simulation runner scripts.
- The intended production architecture is documented in [docs/deployment-architecture.md](docs/deployment-architecture.md).

## Local Development

Backend:

```bash
cd projects/microfluidic-sim-web
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload --port 8787
```

Frontend:

```bash
cd projects/microfluidic-sim-web/frontend
npm install
npm run dev
```

Open the frontend at `http://localhost:5173`.

## Run Modes

- `dry-run`: validates the request and records the exact command without launching OpenFOAM.
- `openfoam`: runs the real local OpenFOAM/ParaView workflow. This can take time and requires the same Docker/Colima or local OpenFOAM setup used by the CLI workflow.

## GitHub Management

Recommended GitHub workflow:

- Keep this project as a normal repository folder or split it into its own GitHub repo later.
- Use PRs for frontend/backend changes.
- Use CI for Python syntax/import checks and frontend builds.
- Do not commit generated simulation outputs; keep them in `outputs/research/...` or external object storage.
- For a server deployment, run the backend on a controlled workstation or cloud VM with Docker/OpenFOAM, and keep the frontend as a static Vite app.

## Agent plugin (MCP)

`mfsim/` holds the request models and job store shared by the FastAPI backend and an MCP server. Install the package and run the server over stdio:

```bash
pip install -e ".[mcp]"
mfsim-mcp
```

`MFSIM_REPO_ROOT` (directory containing `scripts/run_t_junction_ratio_sweep.py`), `MFSIM_JOBS_ROOT` and `MFSIM_OUTPUT_ROOT` override the default paths. The DeepSeek Harness bundle that connects this server is in [`integrations/dsh-bundle`](integrations/dsh-bundle/README.md).

Tests: `pip install -e ".[dev]" && python -m pytest -q`.

## Next Engineering Steps

- Add a proper queue worker instead of background threads for multi-user runs.
- Add authentication before exposing real compute.
- Add object storage for MP4/VTK outputs.
- Add a job cancellation endpoint.
- Add real-time logs through WebSocket or server-sent events.
- Add validated presets for common GelMA/oil formulations.
