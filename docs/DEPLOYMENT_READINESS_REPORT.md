# CropSense AI — Deployment Readiness Report

**Assessment date:** 29 Nov 2026

## Verdict

**BACKEND DEPLOYMENT NOT VERIFIED.** The frontend is publicly reachable, but it is not connected to a verified backend. History access is protected in the current source by a single-administrator session outside development; public deployment still requires setting secrets and verifying the cross-origin login flow.

## Verified

| Check | Result |
|---|---|
| Backend tests | 95 passed; 2 live tests excluded from the offline suite |
| Frontend tests | 6 passed |
| Frontend production build | Succeeded; one large-chunk advisory |
| Frontend dependency audit | `npm audit`: 0 vulnerabilities |
| ML models | Random Forest (8 features, 23 classes) and soil CNN (7 classes) load locally |
| Local API health | `GET /health` returned HTTP 200; both models and SQLite reported ready |
| Public frontend | `https://frontend-lemon-iota-jmxx3bzc15.vercel.app/` returned HTTP 200 |
| Vercel production environment | No production environment variables; `VITE_API_URL` is unset |
| History access control | Single-admin signed session implemented; not yet verified on a deployed service |
| Render backend | No verified Render service or public health URL; Blueprint is configured for a free-tier experiment |
| Docker | Current Docker build did not complete; free-tier model startup and ephemeral SQLite behavior are unverified |
| GitHub Actions | CI workflow was pushed on `main`; its run was still in progress at assessment time |

The backend tests use `HF_HUB_OFFLINE=1` to load the cached chatbot embedding model/index. Two live-network tests are excluded from that run; do not interpret the offline suite as external API verification.

## Production security blocker

The current `/history` routes require a single-administrator session outside development. The backend refuses to start without the admin password and signing secret. History is still shared for the administrator, not partitioned among farmer accounts; public `/predict` calls append to that history. Verify login and all history operations against the real service before storing real data.

## Outstanding deployment work

1. Verify the Docker build, model startup, `/health`, and temporary SQLite behavior on Render Free; the 512 MB limit is below the documented 3 GB minimum and may prevent startup.
2. Authenticate to Render, apply the Free Blueprint, and enter the two required backend secrets.
3. Test the exact Render `/health` URL, public prediction, admin login, and history access; do not use a guessed URL.
4. Set Vercel Production `VITE_API_URL` to that verified backend origin and redeploy.
5. Confirm browser-to-backend CORS/cookie behavior and end-to-end prediction, history, comparison, report, and chatbot behavior.

## User-side prerequisites

- Authenticate to Render and connect `Priyanka-max451/CropSense-AI`.
- Generate and enter independent admin-password and session-signing secrets in Render.
- For a production deployment, use at least 4 GB RAM and a persistent disk; the current Free Blueprint is only an experiment, and its history is lost on restart, redeploy, or spin-down.
- Set optional integration secrets only in Render's environment settings.
- Configure Vercel Production only after a real backend passes the health and prediction checks.

See [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) for the Render Blueprint configuration and verification commands, and [SECURITY_AUDIT_REPORT.md](SECURITY_AUDIT_REPORT.md) for the security finding.
