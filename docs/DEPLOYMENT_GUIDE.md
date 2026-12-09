# Deployment Guide

> **Status (6 Dec 2026):** Vercel serves the frontend, but no production backend is deployed or configured. OCI Always Free A1 is the selected backend target; the deployment files and ARM64 image/readiness checks are in this repository. Provisioning, DNS, a verified public `/health`, and Vercel `VITE_API_URL` still require an OCI VM and hostname. See the [deployment readiness report](DEPLOYMENT_READINESS_REPORT.md).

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

**Free-hosting assessment (9 Dec 2026):**

- **OCI Always Free A1 VM:** best fit if an [Always Free A1 allocation](https://www.oracle.com/cloud/free/) is available in your home region. It provides a long-running ARM64 VM and persistent boot storage without the host RAM restriction of this project owner's PC. Account verification, capacity, network ingress, and selected-resource cost must be checked in the OCI Console before creation. See Section 5.
- **This computer + Cloudflare Quick Tunnel:** temporary demo only. It preserves local SQLite and avoids a hosted VM, but this machine recently had only 0.49 GiB RAM available while the loaded backend needs about 1.52 GiB. The safe startup script refuses to run below 2.0 GiB free RAM. See [QUICK_TUNNEL_DEMO.md](QUICK_TUNNEL_DEMO.md).
- **Render Free:** not suitable: 512 MB RAM is below the measured backend requirement, and the filesystem is ephemeral. Persistent disks and larger instances are paid ([current pricing](https://render.com/pricing)).
- **Hugging Face Spaces:** current [Spaces documentation](https://huggingface.co/docs/hub/spaces-overview) says creating Docker Spaces that run on compute requires a paid plan; free compute is limited to ZeroGPU Spaces and is not a general-purpose free Docker host. [Space disk is ephemeral](https://huggingface.co/docs/hub/spaces-storage) unless an attached Storage Bucket is configured. Do not rely on the older claim that free Docker Spaces provide persistent deployment storage.
- **Cloud Run:** has a monthly request-based free allowance, but it is metered usage that requires a billing account and can incur charges beyond included quotas ([pricing](https://cloud.google.com/run/pricing)). Its container filesystem is not persistent, so SQLite history would be lost; an external database and cost controls would be required. This is not a strict no-billing/no-cost alternative.

Under the strict free-only requirement, OCI A1 is the practical hosted option found for the full backend plus persistent SQLite. Other managed hosts need paid compute/storage or require additional billing/database changes. Always verify provider limits and the console cost estimate before provisioning.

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

## 5. OCI Always Free A1 (Ubuntu ARM64)

The OCI-specific production stack is `compose.oci.yaml`; it runs only the FastAPI backend and Caddy. Caddy terminates HTTPS and forwards to the API over the private Compose network. Port 8000 is not published. SQLite, the legacy-history migration file, and Keras runtime config are bind-mounted at `./data-runtime`, so they survive container replacement/restart on the VM's boot volume.

### ARM64 compatibility and build-time gates

- The backend image uses the multi-architecture `python:3.11-slim` base and is built natively on the A1 VM (`platform: linux/arm64`); do not build it on Windows/x86 and copy that image to the VM.
- Python 3.11 Linux AArch64 binary wheels are published for TensorFlow (PyPI's current TensorFlow release), PyTorch CPU (the PyTorch CPU index), FAISS CPU, scikit-learn 1.9.1, and OpenCV headless. TensorFlow's install guide notes that Linux ARM64 CPU builds are maintained by AWS. See [TensorFlow install](https://www.tensorflow.org/install/pip), [TensorFlow on PyPI](https://pypi.org/project/tensorflow/), [PyTorch CPU wheels](https://download.pytorch.org/whl/cpu/torch/), [FAISS CPU on PyPI](https://pypi.org/project/faiss-cpu/), and [scikit-learn on PyPI](https://pypi.org/project/scikit-learn/).
- The Docker build runs `pip check`, imports the native libraries, loads the actual checked-in Random Forest and MobileNetV2 Keras models, and checks their expected feature/class dimensions. Compose passes `REQUIRE_ARM64=1`, so it fails rather than silently producing a non-ARM deployment. It also builds the RAG/FAISS index on target architecture.
- GitHub Actions has a native ARM64 Docker build + container readiness job. The OCI deployment is still **not verified** until that job passes and the same image starts healthy on the provisioned VM.

### 1. Create an SSH key on your own computer

PowerShell (Windows):

```powershell
ssh-keygen -t ed25519 -a 64 -f "$env:USERPROFILE\.ssh\cropsense_oci" -C "cropsense-oci"
Get-Content "$env:USERPROFILE\.ssh\cropsense_oci.pub"
```

Enter only the `.pub` public key into OCI. Keep the private key in your local SSH directory; never upload or share it.

### 2. Provision only Always Free resources in OCI

In the OCI Console, select your tenancy's **home region** and create:

1. A VCN using **Start VCN Wizard → Create VCN with Internet Connectivity**.
2. A Compute VM using an Ubuntu 24.04 **AArch64/ARM64** image explicitly marked **Always Free Eligible** and shape `VM.Standard.A1.Flex`. Allocate at most the free quota (recommended: 2 OCPUs, 12 GB memory).
3. A boot volume only within the tenancy's remaining Always Free block-volume allowance. Budget disk space for the multi-GB ML image plus Docker layers, model cache, and SQLite; keep all attached volumes within the current Always Free quota.
4. A public subnet and ephemeral public IPv4 only if the OCI cost estimate marks them as $0. Add ingress TCP 22 only from your current public IP `/32`; allow TCP 80 and 443 from the internet for HTTP redirect/Let's Encrypt and HTTPS. Do not open port 8000. If the console shows any charge or the free quota is exhausted, stop and do not create the resource.
5. Before creating the VM, review the final cost estimate and account usage. OCI documents Always Free A1 compute/storage quotas, but capacity is regional, free resources can be unavailable, and Oracle can reclaim idle Always Free instances. Do not select a paid shape, reserved capacity, paid boot volume, load balancer, or paid domain.

Use a domain you already own or a genuinely free DNS hostname. Add an `A` record for the API hostname pointing at the VM's assigned public IPv4. HTTPS issuance by Caddy requires a real DNS name that resolves publicly to this VM and reachable ports 80/443; do not substitute a made-up hostname. If no suitable hostname or $0 public ingress is available, stop here rather than paying for one.

### 3. Connect and install open-source Docker packages

Replace `<VM_PUBLIC_IP>` with the address shown by OCI:

```powershell
ssh -i "$env:USERPROFILE\.ssh\cropsense_oci" ubuntu@<VM_PUBLIC_IP>
```

On the Ubuntu VM:

```bash
sudo apt-get update
sudo apt-get install -y docker.io docker-compose-v2 git curl
sudo systemctl enable --now docker
sudo docker version
sudo docker compose version
uname -m
```

`uname -m` must print `aarch64`. Do not add the `ubuntu` user to the `docker` group; Docker socket access is root-equivalent, so use `sudo docker`.

### 4. Fetch the deployment and create private runtime config

```bash
sudo install -d -o ubuntu -g ubuntu -m 0750 /opt/cropsense
cd /opt/cropsense
git clone --branch main --depth 1 https://github.com/Priyanka-max451/CropSense-AI.git
cd /opt/cropsense/CropSense-AI
cp .env.oci.example .env.oci
chmod 600 .env.oci
```

Generate two independent values locally on the VM with `openssl rand -hex 32` (run it twice). Use a local terminal editor such as `nano .env.oci` to fill `API_DOMAIN` with the exact DNS hostname, keep `CORS_ORIGINS=https://frontend-lemon-iota-jmxx3bzc15.vercel.app`, and set the two generated values as `CROPSENSE_ADMIN_PASSWORD` and `CROPSENSE_SESSION_SECRET`. Keep `LLM_PROVIDER=offline` to avoid paid LLM APIs. Do not paste secrets into chat, GitHub, or this repository. The app rejects production startup if the password is under 16 characters or signing secret under 32.

Prepare the persistent bind mount for the non-root container user (UID/GID 10001):

```bash
sudo install -d -o 10001 -g 10001 -m 0750 data-runtime
sudo docker compose --env-file .env.oci -f compose.oci.yaml config --quiet
```

### 5. Build on A1, deploy, and validate before touching Vercel

The first build downloads Python wheels and the chatbot embedding model and may take a while. It does not use a paid API:

```bash
sudo docker compose --env-file .env.oci -f compose.oci.yaml build --pull
sudo docker compose --env-file .env.oci -f compose.oci.yaml up -d
sudo docker compose --env-file .env.oci -f compose.oci.yaml ps
sudo docker compose --env-file .env.oci -f compose.oci.yaml logs --tail=100 backend
```

Verify readiness locally on the VM and externally using the real hostname:

```bash
curl --fail --show-error https://<API_DOMAIN>/health
```

The response must be HTTP 200 and JSON must have `"status":"ok"`, `crop_model.loaded=true`, `soil_model.loaded=true`, and `history_store.ok=true`. The first boot may take several minutes while both ML models warm. A running container or Caddy certificate alone is not a successful deployment. The API docs should return 404 in production.

Only after that succeeds, use Vercel **Project → Settings → Environment Variables** to set `VITE_API_URL` to `https://<API_DOMAIN>` for **Production**, then redeploy the frontend. Never set admin/session secrets in Vercel. The Vercel frontend origin is the exact allowed CORS origin in `.env.oci`; if it changes, update the backend CORS value and recreate the backend container.

### 6. Public workflow and persistence checks

1. Open the public Vercel URL and confirm a prediction uses a real soil photo and live external data. An unavailable weather/soil/NPK input must return the explicit missing-input response, not invented defaults.
2. Sign in to History; verify listing/details, stats, delete, clear, and logout. The session cookie is Secure/HttpOnly/SameSite=None for the separate Vercel/API origins. Some browsers block cross-site cookies; test the actual target browsers. If admin history cannot retain its session, use a custom frontend/API hostname under the same registrable domain (or a same-origin HTTPS proxy) before launch.
3. Confirm comparison and PDF report generation on the public site, plus chatbot retrieval in offline mode.
4. After saving a prediction, restart the backend and verify the record remains:

   ```bash
   sudo docker compose --env-file .env.oci -f compose.oci.yaml restart backend
   curl --retry 60 --retry-delay 5 --retry-connrefused --fail https://<API_DOMAIN>/health
   ```

5. Back up `data-runtime` regularly to storage you control. The VM's boot volume is persistent, but it is not a backup; a VM/volume deletion can still destroy data. Keep backups encrypted and do not commit them.

The backend now returns an explicit HTTP 503 `history_unavailable` instead of returning a successful prediction when SQLite persistence fails. A prediction must not appear successful if its history row could not be saved.

## 6. Option B: managed container host + static frontend

1. Backend:
   - Deploy `Dockerfile.backend` as a web service with ≥ 4 GB RAM, health check path `/health`, a start-up grace of ≥ 120 s, and a request timeout of ≥ 60 s.
   - Attach a persistent volume at `/app/data-runtime`.
2. Set the environment variables from `.env.production.example` in the platform's secret manager. See [ENVIRONMENT_VARIABLES.md](ENVIRONMENT_VARIABLES.md).
3. Frontend:
   - Build with `VITE_API_URL=<public backend URL>` and deploy `frontend/dist/` to the static host.
   - Configure single-page-app fallback to `index.html`.
4. Add the frontend's origin to the backend's `CORS_ORIGINS`.

## 7. Model files
- Shipped in git: `models/crop_model.pkl`, `models/soil_cnn_model.keras`, `models/soil_classes.json`, `models/soil_cnn_metrics.json`. The image copies only these.
- **Keep them consistent:** the CNN's output size must equal the number of entries in `soil_classes.json`, and the crop model's soil encoding must match. The server refuses to predict if they don't match.
- To update: retrain (see [ML_VALIDATION_REPORT.md](ML_VALIDATION_REPORT.md)), run `python -m pytest`, commit models, metrics and class file together, tag a release, and rebuild the image.
- If model files grow past about 50 MB, move them to Git LFS or an artefact bucket and download them in the Dockerfile with a checksum.

## 8. API URL configuration
`VITE_API_URL` is compiled into the frontend. Changing the backend URL means **rebuilding** the frontend. The backend's `CORS_ORIGINS` must contain the frontend's exact origin (scheme + host + port).

## 9. Post-deployment verification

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

## 10. Rollback
1. Images are tagged by version (`cropsense-backend:1.0.0`). Redeploy the previous tag: `docker compose up -d` with the old tag, or use the platform's "rollback to previous deploy".
2. The frontend redeploys the previous build, which static hosts keep as deploy history.
3. The database schema is versioned (`meta.schema_version`). Version 1 is the first SQLite schema; a future migration must keep data readable by the previous version, or take a backup first: `sqlite3 cropsense.db ".backup pre-upgrade.db"`.
4. The legacy JSON history is never deleted by migration (`*.migrated-<timestamp>.json`).

## 11. Monitoring hooks
- `GET /health` for uptime checks; the Docker `HEALTHCHECK` is built in.
- Structured logs on stdout (`cropsense.api`, `cropsense.predict`, `cropsense.environment`, `cropsense.history`). Forward them to the platform's log service.
- External API failures are logged as warnings with the service name and reason, never with keys.
- To add error tracking (e.g. Sentry), initialise its SDK in `backend/main.py` behind an environment variable; it isn't bundled, to avoid sending data to a third party by default.

## Render Blueprint: free-tier experiment only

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
