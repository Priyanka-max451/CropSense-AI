# CropSense AI — Deployment Readiness Report

**Assessment date:** 29 Nov 2026

## Verdict

**DEPLOYMENT BLOCKED.** The frontend is publicly reachable, but it is not connected to a verified backend. Do not expose the current backend until prediction history has authentication and per-user authorization.

## Verified

| Check | Result |
|---|---|
| Backend tests | 92 passed; 2 live tests excluded from the offline suite |
| Frontend tests | 6 passed |
| Frontend production build | Succeeded; one large-chunk advisory |
| Frontend dependency audit | `npm audit`: 0 vulnerabilities |
| ML models | Random Forest (8 features, 23 classes) and soil CNN (7 classes) load locally |
| Local API health | `GET /health` returned HTTP 200; both models and SQLite reported ready |
| Public frontend | `https://frontend-lemon-iota-jmxx3bzc15.vercel.app/` returned HTTP 200 |
| Vercel production environment | No production environment variables; `VITE_API_URL` is unset |
| Render backend | No verified Render service or public health URL |
| Docker | Current Docker build did not complete; runtime and persistent-volume behavior are unverified |
| GitHub Actions | CI workflow was pushed on `main`; its run was still in progress at assessment time |

The backend tests use `HF_HUB_OFFLINE=1` to load the cached chatbot embedding model/index. Two live-network tests are excluded from that run; do not interpret the offline suite as external API verification.

## Production security blocker

The `/history` routes in `backend/main.py` have no authentication or per-user authorization. Callers can list, read, and delete records, including coordinates. CORS does not protect the API from direct callers. Do not deploy the backend publicly with real user data until identity and record ownership are implemented and tested.

## Outstanding deployment work

1. Implement and test authentication and per-user history isolation, or explicitly decide to use a single-user/private deployment behind a trusted access-control layer.
2. Verify Docker build, model startup, health, and persistent SQLite behavior.
3. Create/apply the Render Blueprint from the GitHub repository after the security gate is resolved.
4. Test the exact Render `/health` URL and a real prediction; do not use a guessed URL.
5. Set Vercel Production `VITE_API_URL` to that verified backend origin and redeploy.
6. Confirm browser-to-backend CORS and end-to-end prediction, history, comparison, report, and chatbot behavior.

## User-side prerequisites

- Authenticate to Render and connect `Priyanka-max451/CropSense-AI`.
- Confirm Render plan and persistent disk availability/pricing for the model workload.
- Set optional integration secrets only in Render's environment settings.
- Configure Vercel Production only after a real backend passes the health and prediction checks.

See [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) for the Render Blueprint configuration and verification commands, and [SECURITY_AUDIT_REPORT.md](SECURITY_AUDIT_REPORT.md) for the security finding.
