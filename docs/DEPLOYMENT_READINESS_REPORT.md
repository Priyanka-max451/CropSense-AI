# CropSense AI — Deployment Readiness Report

**Assessment date:** 29 Nov 2026

## Verdict

**CONDITIONALLY READY FOR DEPLOYMENT**

The application passes backend, frontend, browser, dependency and live-software integration checks. Final Docker runtime verification and public-host configuration remain external/manual prerequisites.

## Verified

| Check | Status |
|---|---|
| Backend tests | 90 passed, 2 live tests excluded from normal suite |
| Live SoilGrids tests | 2 passed |
| Frontend dependencies | `npm ci`; 0 npm vulnerabilities |
| Frontend tests | 6 passed |
| Frontend production build | Passed |
| Browser E2E | 33/33 passed |
| Open-Meteo live endpoint | HTTP 200 |
| Nominatim live endpoint | HTTP 200 |
| Direct SoilGrids REST probe | Timeout; application fallback and live WCS tests passed |
| Docker Compose syntax | Passed |
| Backend Docker image | Built; 1.57 GB |
| Frontend Docker image | Built |
| Frontend Docker migration | `/app/dist` copied to nginx |
| ML compatibility | Random Forest retrained and pinned to scikit-learn 1.9.1 |
| GitHub Actions | Added for main pushes and pull requests |

## Container status

Both Docker images built successfully in an isolated Compose project. The frontend image is 75.9 MB and the backend image is 1.57 GB. Backend image dependency installation and `pip-audit` completed; the audit reported no known vulnerabilities.

Container creation subsequently stalled before Docker exposed a running container/process. Direct `docker run` also stalled. Docker Compose runtime health, container prediction, and database persistence-by-restart are therefore **not claimed verified** in this environment.

## Deployment prerequisites

1. Copy `.env.production.example` to `backend/.env.production`.
2. Set exact frontend origin in `CORS_ORIGINS`.
3. Set `TRUST_PROXY=true` only behind a trusted proxy/load balancer.
4. Set public frontend and backend URLs before building.
5. Mount `/app/data-runtime` on a persistent volume.
6. Keep API keys out of source control and frontend variables.
7. Run `/health` and a real `/predict` request after startup.
8. Configure authentication or document shared-history limitations before public use.

## External services

- OpenWeatherMap key: not available; live success and provider fallback remain externally unverified.
- Gemini key: not available.
- Anthropic key: not available.
- SoilGrids REST: direct probe timed out once; live WCS tests passed and the app has availability/error handling.

## Vercel deployment status

The frontend is prepared for Vercel with [frontend/vercel.json](../frontend/vercel.json). Deployment was not claimed or attempted as a live release because no Vercel CLI authentication/token was available.

A Vercel deployment must be:

1. Hosted from `frontend/` (Vite static output).
2. Built with `VITE_API_URL` set to the publicly reachable FastAPI backend URL.
3. Backed by a separate FastAPI host with persistent SQLite storage.

The complete backend is not suitable for an ordinary Vercel serverless deployment because TensorFlow/PyTorch and the bundled models require approximately 1.57 GB in the container plus startup time and persistent storage.

## Live frontend

- Production URL: https://frontend-lemon-iota-jmxx3bzc15.vercel.app
- Public HTTP verification: HTTP 200
- Vercel project: `portfolio-fdea/frontend`
- Deployment protection did not block the direct public HTTP probe.
- GitHub auto-connect requires a Vercel Login Connection before pushes can be linked automatically.

The submitted backend URL `https://api.CropSense.com` was not connected because DNS resolution failed at verification time.
The later `https://cropsense-api.onrender.com` host resolved, but `/` and `/health` both returned 404, so it was also not connected.
