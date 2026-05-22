# Deployment Architecture

## Current Repository Capability

This repository is currently a local-first web control-plane MVP.

What works now:

- React/Vite frontend for entering microfluidic simulation parameters.
- FastAPI backend for creating simulation jobs.
- `dry-run` mode for validating the request and generating the exact command that would run the simulation.
- `openfoam` mode when this project is placed inside the Robin workspace that contains the simulation scripts and a working OpenFOAM/Docker runtime.
- GitHub Actions for basic backend syntax check and frontend build.

What is not yet self-contained:

- The repository does not yet vendor the OpenFOAM runner scripts as an independent package.
- The repository does not install OpenFOAM, ParaView, or Docker automatically.
- There is no production job queue, authentication, job cancellation, or multi-user compute isolation yet.
- Generated simulation outputs are intentionally not committed to GitHub.

Therefore, a new user can download the repository and run the website UI plus backend API, but real VOF simulation output requires a prepared compute server with the required CFD runtime and runner scripts.

## Target Product Architecture

The intended production system should separate the website, API, queue, worker, and storage.

```text
User browser
  -> Web frontend
  -> FastAPI simulation API
  -> Job queue
  -> OpenFOAM worker server
  -> Output storage
  -> Browser result viewer
```

Recommended components:

- Frontend: Vite/React static site, deployed on GitHub Pages, Vercel, Cloudflare Pages, or the same server as the API.
- API server: FastAPI with authentication, request validation, project ownership, and job records.
- Queue: Redis + RQ/Celery, or a simple database-backed queue for the first private version.
- Worker: Linux server with Docker, OpenFOAM image, ParaView/ffmpeg, and the validated simulation runner scripts.
- Storage: local disk for private MVP; S3-compatible object storage for larger or shared deployments.
- Database: SQLite for local MVP; Postgres for multi-user deployment.

## Reusable Chip Model Strategy

The most practical route is to maintain a small library of fixed, validated chip templates.

Each template should define:

- geometry family, such as T-junction, flow-focusing, Y-junction, co-flow, or serpentine mixer
- editable parameters, such as nozzle height, channel height, depth, outlet length, and inlet positions
- allowed parameter ranges
- phase model and material presets
- default mesh size and runtime budget
- renderer crop, aspect ratio, and evidence metrics
- post-processing rules and report template

For the current T-junction droplet model, user-editable parameters can safely start with:

- water/GelMA flow rate
- total oil flow or oil-flow sweep list
- chip depth
- reservoir height
- nozzle height
- oil channel width and height
- outlet height and length
- surface tension
- contact angle
- effective phase viscosities and densities
- video aspect ratio, defaulting to 16:9

Parameters that should remain fixed until validated:

- topology of the T-junction
- boundary patch semantics
- alpha thresholds used for connected-component evidence
- full left reservoir plus nozzle initialization
- solver family: OpenFOAM `incompressibleVoF`

## Deployment Stages

### Stage 1: Private Workstation App

- Run frontend and backend locally.
- Backend launches jobs on the same workstation.
- Outputs stay under the local `outputs/research/...` folder.
- Best for internal testing and parameter exploration.

### Stage 2: Private Lab Server

- Deploy backend and worker on a lab server with Docker/OpenFOAM.
- Frontend is accessible on the lab network or behind a private login.
- Users submit jobs, but only the server runs OpenFOAM.
- Add simple job queue, job status, logs, and result download links.

### Stage 3: Controlled Multi-User Web App

- Add authentication, per-user projects, quotas, and job cancellation.
- Store videos, reports, and VTK/ParaView files in object storage.
- Add template library and versioned simulation presets.
- Add automated regression cases for known chips.

### Stage 4: Public Product

- Harden runtime isolation.
- Add billing or quota rules if needed.
- Add documentation, examples, and validation datasets.
- Separate exploratory visualizations from evidence-grade simulation outputs.

## Safety and Scientific Boundaries

- The frontend must not present interpolated video frames as new physical time points.
- The backend must preserve raw solver logs, case metadata, and connected-component JSON.
- Reports must distinguish direct VOF evidence from design inference.
- Template presets should be versioned so old results remain reproducible.
- Uploaded user geometry should not be executed as arbitrary code; only validated parameters should be passed to runners.
