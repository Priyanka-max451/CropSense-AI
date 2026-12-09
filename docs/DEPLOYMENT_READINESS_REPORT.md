# CropSense AI — Deployment Readiness Report

**Assessment date:** 9 Dec 2026

## Verdict

**NOT END-TO-END READY.** The Vercel frontend is public, but no backend URL is configured or verified. The frontend's `/health` path returns 404. OCI A1 deployment files are prepared, but no OCI account/VM, public API hostname, or SSH context is available here; therefore the backend and public application workflows remain undeployed.

## Verified

| Check | Result |
|---|---|
| Backend tests | 96 passed; 2 live tests excluded, including the persistent-history failure regression test |
| Frontend tests/build/audit | Previous run: 6 passed, build succeeded, `npm audit --audit-level=moderate` clean after Terser 5.51.4 lock update |
| Backend dependency audit | Previous run: `pip-audit -r requirements.txt` reported no known vulnerabilities |
| Public frontend | Vercel production URL: `https://frontend-lemon-iota-jmxx3bzc15.vercel.app/`; current bundle was deployed and browser-rendered on 5 Dec |
| Public API path | `GET https://frontend-lemon-iota-jmxx3bzc15.vercel.app/health` returned HTTP 404; this is a static frontend, not a backend health check |
| Vercel production environment | No production environment variables; `VITE_API_URL` is unset |
| OCI deployment files | `compose.oci.yaml`, Caddy HTTPS config, ARM64 Docker model preflight, and secret-free `.env.oci.example` added; Compose syntax validated; not deployed |
| ARM64 package evidence | PyPI publishes CPython 3.11 AArch64 wheels for TensorFlow 2.22.0, FAISS CPU 1.16.1, scikit-learn 1.9.1, OpenCV headless; PyTorch CPU index publishes `2.15.0+cpu` CPython 3.11 AArch64. Wheel availability is not proof the project's full image/models run on ARM |
| ARM64 Docker validation | Native ARM64 GitHub Actions job ran on 6 Dec. The image build reached the final dependency audit, which failed on 22 `filelock==4.2.4` advisories (audit output recommends `filelock>=4.3.0`); the SQLite restart/readiness test was skipped. The ARM64 runtime/model preflight is not fully proven until CI passes after the dependency fix |
| Free-hosting alternatives | Current Hugging Face documentation requires a paid plan to create Docker Spaces on compute; its free disk is ephemeral. Render Free's 512 MB is insufficient. Cloud Run has a metered free allowance but requires billing and has ephemeral storage. OCI A1 remains the most suitable strict-free hosted option if capacity and $0 resource eligibility are confirmed |
| SQLite data integrity | Prediction now returns HTTP 503 `history_unavailable` if persistence fails; focused regression test added. OCI Compose bind-mounts `/app/data-runtime` to a VM directory |
| Public backend, models, persistent DB, auth/CORS, public workflows | Not yet deployed or verified |

The backend tests use `HF_HUB_OFFLINE=1` to load the cached chatbot embedding model/index. Two live-network tests are excluded from that run; do not interpret the offline suite as external API verification.

The prior Vercel deployment remains static only; no API URL was invented or configured. The OCI image and models are not considered ARM64-verified until the native GitHub Actions job passes.

## Production security blocker

The current `/history` routes require a single-administrator session outside development. The backend refuses to start without the admin password and signing secret. History is still shared for the administrator, not partitioned among farmer accounts; public `/predict` calls append to that history. Verify login and all history operations against the real service before storing real data.

## Outstanding deployment work

1. Re-run the native ARM64 Docker build and health/persistent-volume restart test after the `filelock>=4.3.0` dependency fix; the previous run stopped at the final vulnerability audit and skipped readiness checks.
2. In OCI, provision only an A1 Always Free VM/storage allocation within account quota. Confirm the VM image/shape, any public IPv4, and required storage/egress are $0 before creating resources; capacity is regional and idle Always Free instances can be reclaimed.
3. Configure ingress, DNS, a reachable hostname, and local SSH access; deploy from `compose.oci.yaml`. The exact hostname and `/health` result are unknown until the user completes OCI provisioning.
4. Configure independent admin/session secrets locally on the VM, exact `CORS_ORIGINS`, and offline chatbot mode. Do not expose secrets in Vercel or source control.
5. Only after the API's actual HTTPS `/health` returns 200 with both models and SQLite ready, set Vercel Production `VITE_API_URL` and redeploy.
6. Verify real public prediction/missing-input behavior, admin login/logout and session cookies, SQLite persistence after container restart, comparison, PDF, and offline chatbot.
7. After pushing the change set, inspect the regular CI suite and ARM64 container job; fix any failures before deployment.

## User-side prerequisites

- Complete OCI account sign-in, choose a home region with A1 Always Free capacity, and create the VM/network/security rules; these console actions require the user's account.
- Confirm public ingress, volumes, DNS/hostname, and actual OCI cost estimate are within free quota. No DNS hostname or OCI VM details were provided.
- Add the locally generated public SSH key to OCI and SSH from the user's computer. The private key must remain local.
- Set independent application secrets in `.env.oci` on the VM only; do not share them.
- After successful backend health verification, add the real `VITE_API_URL` in the Vercel Production environment.
- The previous report found the Vercel alias is public; current Vercel Authentication/2FA/account policy must be checked before future deploys.

See [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) for the exact OCI/SSH sequence and [SECURITY_AUDIT_REPORT.md](SECURITY_AUDIT_REPORT.md) for the security review.
