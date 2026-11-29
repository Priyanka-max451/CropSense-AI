# CropSense AI — Security Audit Report

**Audit date:** 29 Nov 2026
**Scope:** source changes, backend routes and middleware, SQLite history, file uploads, frontend API integration, Docker/Compose, dependencies and CI.

## Summary

No evidence of exploitation was observed. One high-severity production exposure remains: prediction history is global and unauthenticated. Because the backend is not currently deployed, this has not yet exposed a public production database; deploying the public service would make it exploitable.

| Area | Result |
|---|---|
| FastAPI input/file handling | Restricted formats and size, MIME and magic-byte checks, coordinate validation |
| CORS | Explicit configured origins; wildcard origin rejected |
| Error responses | Stable JSON codes; unhandled errors do not expose internals |
| Secrets | API keys remain server-side/environment-based; no key values are returned by `/health` |
| SQLite | Parameterized queries; WAL mode; transaction handling; **records are not user-isolated** |
| Container | Non-root backend user, read-only application setup, persistent volume for runtime data |
| Frontend dependencies | `npm audit`: 0 vulnerabilities |
| Python dependencies | `pip check`: no broken requirements; `pip-audit`: no known vulnerabilities reported |

## Residual limitations

1. **Critical production blocker — shared history:** `/history` is not isolated by user. There is no authentication/session ownership. Any caller who can reach the API can list, read, or delete prediction records, including coordinates. Do not expose the backend publicly or store real user data until authentication and per-user authorization are implemented. CORS does not protect API routes from direct callers.
2. **In-memory rate limiting:** limits apply per backend process and are reset/replaced by scaling or restarting.
3. **Nominatim is called directly by the browser:** browser code sends place names to a third-party service. Do not enter personal or sensitive location information.
4. **Chatbot providers:** keys are environment-only and provider availability is not audited without credentials.
5. **CPU PyTorch audit:** the installed local `torch` wheel is not represented on standard PyPI, so `pip-audit` could not audit that wheel.
6. **Frontend Vite build:** the production build has a large bundle advisory. This is an optimization warning, not a reported vulnerability.
