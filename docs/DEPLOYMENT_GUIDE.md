# Deployment Guide

> **Status:** the Vercel frontend is publicly reachable, but has no production `VITE_API_URL`; no verified public FastAPI backend is deployed. Local backend/frontend validation passed, but the current Docker build and runtime are unverified. See the [deployment readiness report](DEPLOYMENT_READINESS_REPORT.md) for the current gate and evidence.

## 1. What the backend needs from a host

| Requirement | Why |
|---|---|
| **≥ 3 GB RAM** (4 GB recommended) | TensorFlow (soil CNN) and PyTorch (chatbot embeddings) are loaded in one process |
| Long-running process, ≥ 120 s start-up allowance | Model loading takes about 70 s on a modest CPU |
| ≥ 60 s request timeout | `/predict` waits for live weather and SoilGrids (observed up to about 57 s) |
| Persistent disk (≥ 1 GB) | SQLite history (`CROPSENSE_DB_PATH`) |
| Outbound HTTPS | Open-Meteo, SoilGrids, optional OpenWeatherMap and LLM APIs |
| Image size about 3–4 GB | TensorFlow + PyTorch CPU wheels |

**Not suitable for the backend:**
- Serverless function platforms with small memory, short timeouts or size limits (e.g. Vercel/Netlify functions, AWS Lambda without containers).
- Free tiers with 512 MB RAM.
- Purely stateless platforms (e.g. Cloud Run) *unless* history is moved to an external database. Cloud Run's filesystem is not persistent, so SQLite would lose data.

**Suitable:**
- Any VM or container host with a persistent volume, for example:
  - a small cloud VM (2 vCPU / 4 GB) running Docker Compose: the simplest and most predictable option
  - Fly.io machines with a volume
  - Render or Railway services with a persistent disk on a plan with ≥ 4 GB RAM
  - Hugging Face Spaces (Docker) with persistent storage enabled

Check each provider's current limits and pricing before choosing.

**Frontend:** static files. Use any static host or CDN (Netlify, Vercel static, Cloudflare Pages, GitHub Pages, S3+CloudFront), or the nginx container in `docker-compose.yml`.

## 2. Local development

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-dev.txt
python -m pip check
copy .env.example backend\.env
uvicorn backend.main:app --host 127.0.0.1 --port 8000        # terminal 1
cd frontend; copy .env.example .env; npm ci; npm start       # terminal 2
```

## 3. Production builds

```bash
# Frontend (static files in frontend/dist)
cd frontend
VITE_API_URL=https://api.your-domain.org npm run build

# Backend image (installs pinned deps, prebuilds the chatbot index, runs pip-audit)
docker build -f Dockerfile.backend -t cropsense-backend:1.0.0 .
docker run --rm cropsense-backend:1.0.0 cat /app/requirements.lock > requirements.lock   # exact versions
```

## 4. Option A: single server with Docker Compose (recommended)

1. Install Docker and Docker Compose on the server. Open ports 80/443 (via a reverse proxy), not 8000/3000.
2. `git clone` the repository (model files are included).
3. `cp .env.production.example backend/.env.production` and edit:
   - `CORS_ORIGINS=https://app.your-domain.org`
   - `TRUST_PROXY=true`
   - optional keys
4. `PUBLIC_API_URL=https://api.your-domain.org docker compose up -d --build`
5. Put a TLS reverse proxy (Caddy, nginx or Traefik) in front:
   - `app.your-domain.org` → `localhost:3000`
   - `api.your-domain.org` → `localhost:8000`
   - allow a 120 s read timeout and a 10 MB request body on the API
6. History lives in the named volume `cropsense-data`. Back it up with:
   `docker run --rm -v cropsense-data:/d -v $PWD:/b alpine tar czf /b/cropsense-data.tgz -C /d .`

## 5. Option B: managed container host + static frontend

1. Backend:
   - Deploy `Dockerfile.backend` as a web service with ≥ 4 GB RAM, health check path `/health`, a start-up grace of ≥ 120 s, and a request timeout of ≥ 60 s.
   - Attach a persistent volume at `/app/data-runtime`.
2. Set the environment variables from `.env.production.example` in the platform's secret manager. See [ENVIRONMENT_VARIABLES.md](ENVIRONMENT_VARIABLES.md).
3. Frontend:
   - Build with `VITE_API_URL=<public backend URL>` and deploy `frontend/dist/` to the static host.
   - Configure single-page-app fallback to `index.html`.
4. Add the frontend's origin to the backend's `CORS_ORIGINS`.

## 6. Model files
- Shipped in git: `models/crop_model.pkl`, `models/soil_cnn_model.keras`, `models/soil_classes.json`, `models/soil_cnn_metrics.json`. The image copies only these.
- **Keep them consistent:** the CNN's output size must equal the number of entries in `soil_classes.json`, and the crop model's soil encoding must match. The server refuses to predict if they don't match.
- To update: retrain (see [ML_VALIDATION_REPORT.md](ML_VALIDATION_REPORT.md)), run `python -m pytest`, commit models, metrics and class file together, tag a release, and rebuild the image.
- If model files grow past about 50 MB, move them to Git LFS or an artefact bucket and download them in the Dockerfile with a checksum.

## 7. API URL configuration
`VITE_API_URL` is compiled into the frontend. Changing the backend URL means **rebuilding** the frontend. The backend's `CORS_ORIGINS` must contain the frontend's exact origin (scheme + host + port).

## 8. Post-deployment verification

```bash
curl -fsS https://api.your-domain.org/health      # status "ok", crop_model.loaded, soil_model.loaded, history_store.ok
curl -s -o /dev/null -w "%{http_code}\n" https://api.your-domain.org/docs     # 404 in production
curl -s -H "Origin: https://evil.example" -I https://api.your-domain.org/health | grep -i access-control || echo "CORS OK (no header)"
curl -F "image=@cnn/dataset/test/black/black_0001.jpg;type=image/jpeg" -F latitude=15.50 -F longitude=75.10 https://api.your-domain.org/predict
```

Then in a browser:
1. Open the app, allow location, upload a soil photo, and check the results, PDF, comparison and history.
2. Restart the backend and confirm the history is still there.
3. Run the E2E test against the deployment: `E2E_APP_URL=https://app.your-domain.org python tests/e2e/run_e2e.py`.

## 9. Rollback
1. Images are tagged by version (`cropsense-backend:1.0.0`). Redeploy the previous tag: `docker compose up -d` with the old tag, or use the platform's "rollback to previous deploy".
2. The frontend redeploys the previous build, which static hosts keep as deploy history.
3. The database schema is versioned (`meta.schema_version`). Version 1 is the first SQLite schema; a future migration must keep data readable by the previous version, or take a backup first: `sqlite3 cropsense.db ".backup pre-upgrade.db"`.
4. The legacy JSON history is never deleted by migration (`*.migrated-<timestamp>.json`).

## 10. Monitoring hooks
- `GET /health` for uptime checks; the Docker `HEALTHCHECK` is built in.
- Structured logs on stdout (`cropsense.api`, `cropsense.predict`, `cropsense.environment`, `cropsense.history`). Forward them to the platform's log service.
- External API failures are logged as warnings with the service name and reason, never with keys.
- To add error tracking (e.g. Sentry), initialise its SDK in `backend/main.py` behind an environment variable; it isn't bundled, to avoid sending data to a third party by default.

## Render deployment from GitHub

The repository includes [`render.yaml`](../render.yaml), a Blueprint for the Docker backend. It uses the repository root as the build context, `Dockerfile.backend` as the Dockerfile, and the Dockerfile's Uvicorn command as the start command. Render supplies `PORT`; the container now binds to that port (defaulting to 8000 for local Docker). Runtime Python dependencies are installed from the root `requirements.txt` inside the image. No separate Render build or start command is needed.

**History protection:** outside development, all `/history` routes require a single-administrator login. The login uses a `Secure`, `HttpOnly`, signed cookie, and the backend refuses to start without `CROPSENSE_ADMIN_PASSWORD` (16+ characters) and `CROPSENSE_SESSION_SECRET` (32+ characters). Set both as Render secrets; never put them in Vercel variables. The public `/predict` workflow remains available, and its records go into one shared administrator history. This does not provide individual farmer accounts or per-user history.

| Render setting | Configuration |
|---|---|
| Repository / branch | `Priyanka-max451/CropSense-AI` / `main` |
| Root directory | Repository root (leave the dashboard field blank; the Blueprint has no `rootDir`) |
| Runtime / Docker context | Docker / `.` |
| Dockerfile | `./Dockerfile.backend` |
| Build command | None; Render builds the Dockerfile |
| Start command | Dockerfile `CMD`: Uvicorn `backend.main:app`, binding to Render's `PORT` |
| Python dependencies | Python 3.11 image; root `requirements.txt` (CPU PyTorch installed first) |
| Plan / storage | Free plan; `/app/data-runtime` is ephemeral (no persistent disk) |
| History access | `CROPSENSE_ADMIN_PASSWORD` and `CROPSENSE_SESSION_SECRET` entered as dashboard secrets |

The Blueprint is configured for a **free-tier experiment only**. Render Free has 0.1 CPU and 512 MB RAM, while this backend requires at least 3 GB for TensorFlow and PyTorch; model startup may be killed before `/health` becomes ready. Free services cannot attach persistent disks, so SQLite history under `/app/data-runtime` is lost on restart, redeploy, or spin-down. Render spins an idle free service down after 15 minutes; waking it takes about a minute, followed by model startup. Do not use this deployment for production or real prediction history.

Render Free also has monthly instance-hour, bandwidth, and build-pipeline limits. Check the workspace's included usage and spend limit before deploying; usage beyond included bandwidth or build minutes can incur charges when billing is enabled. A production deployment needs at least 4 GB RAM and a persistent disk; restore a paid compute plan and disk in `render.yaml` before using it for real users.

1. Push the repository, including `render.yaml` and `Dockerfile.backend`, to the `main` branch on GitHub.
2. In Render, choose **New → Blueprint**, connect the GitHub account if prompted, and select `Priyanka-max451/CropSense-AI`. Review that `cropsense-api` is on the **Free** plan with no disk, then apply the Blueprint.
3. In the service's **Environment** settings, enter two independent secrets. Generate each with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Use one as `CROPSENSE_ADMIN_PASSWORD` and the other as `CROPSENSE_SESSION_SECRET`. Save and redeploy; the app deliberately fails startup if either is missing or too short.
4. Wait for the Docker build and deploy to finish. Check the service logs for out-of-memory or model-loading errors. The health path is `/health`; it returns `503` until both models and the history store are ready, then returns `200` with `"status": "ok"`, both model `loaded` values as `true`, and `history_store.ok` as `true`. On Render Free, failure to reach this state is likely due to the 512 MB memory limit; do not treat a running container alone as a successful deployment.
5. Copy the service's exact URL from Render and verify it directly:

   ```powershell
   $BackendOrigin = Read-Host "Paste the exact HTTPS URL shown by Render"
   $response = Invoke-WebRequest -Uri "$($BackendOrigin.TrimEnd('/'))/health" -UseBasicParsing -TimeoutSec 60
   $health = $response.Content | ConvertFrom-Json
   if ($response.StatusCode -ne 200 -or $health.status -ne "ok" -or
       -not $health.crop_model.loaded -or -not $health.soil_model.loaded -or
       -not $health.history_store.ok) { throw "Backend health verification failed." }
   $health | ConvertTo-Json -Depth 6
   ```

   Do not configure the frontend until this returns a healthy JSON response from the deployed service. A `404`, `5xx`, `"degraded"` status, or unloaded model is a failed deployment to investigate in Render logs.
6. In Vercel, open the frontend project's **Settings → Environment Variables** and set `VITE_API_URL` to the verified backend origin only, without a trailing path. Apply it to Production and redeploy the frontend.
7. Confirm the Vercel frontend origin is present in Render's `CORS_ORIGINS` (the Blueprint currently allows `https://frontend-lemon-iota-jmxx3bzc15.vercel.app`). If the production Vercel domain changes, update the value in `render.yaml`, sync the Blueprint, and redeploy.
8. In a browser, sign in from the deployed frontend, verify history loads and can be managed, then sign out and verify history requests are denied. Vercel and Render are different sites; the session uses `SameSite=None; Secure`. If the browser blocks third-party cookies, use a same-site custom domain/reverse proxy and retest before exposing history.

The Blueprint does not define optional provider secrets. Add `OPENWEATHER_API_KEY`, `GEMINI_API_KEY`, or `ANTHROPIC_API_KEY` through the Render service's Environment settings only if you use those integrations. Open-Meteo and SoilGrids do not require keys. Never commit secrets to the manifest.
