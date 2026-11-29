# CropSense AI — Security Audit Report

**Assessment date:** 29 Nov 2026

## Summary

The prior high-severity issue was unauthenticated access to the shared prediction-history API. The current source protects every `/history` route outside development with a single-administrator login and signed `HttpOnly` session cookie. Non-development startup fails unless independent backend-only password and signing-secret values are configured. Focused API tests cover unauthenticated denial, authenticated access, logout, and missing production secrets.

The fix is in the repository source, but has not yet been verified on a public Render deployment. The SQLite database remains one shared administrator history, not separate farmer accounts or per-user history. `/predict` remains public and writes new records to that shared history; only the administrator can view or manage them.

| # | Severity | File | Lines | Vulnerability | Confidence |
|---|----------|------|-------|---------------|------------|
| 1 | 🟠 HIGH | `backend/main.py` | 112, 363-396 | Resolved in source: history routes now require a signed administrator session outside development. Public deployment still requires setting secrets and verifying the real service. | 10/10 |

## Controls reviewed

| Area | Result |
|---|---|
| FastAPI input/file handling | Restricted formats, size, MIME and magic-byte checks, coordinate validation |
| CORS | Explicit configured origins; credentials allowed only for listed origins; wildcard rejected |
| Login | Constant-time password comparison, short-lived HMAC-signed session, secure HttpOnly cookie outside development |
| Login abuse | Per-client rate limit; configure `TRUST_PROXY` only behind the trusted Render proxy |
| Error responses | Stable JSON codes; unhandled errors do not expose internals |
| Secrets | Backend environment only; `/health` does not return secret values |
| SQLite | Parameterized queries, WAL mode and transaction handling |
| Container | Non-root backend user and persistent volume configured; Docker runtime remains unverified |
| Frontend dependencies | `npm audit`: 0 vulnerabilities |
| Python dependencies | `pip check`: no broken requirements; `pip-audit` reported no known vulnerabilities, with the CPU PyTorch wheel caveat below |

## Remaining limitations

1. History is administrator-owned and shared; the application does not implement end-user identities or per-user record ownership.
2. Prediction requests remain public, so untrusted callers can add entries to the administrator's history. Existing rate limits and record caps reduce abuse but do not provide per-user attribution.
3. In-memory rate limiting resets on restart and is per process.
4. Nominatim is called directly by the browser; users should not submit sensitive location details.
5. The installed CPU PyTorch wheel is not represented on standard PyPI, so `pip-audit` could not audit that wheel.
6. Chatbot provider behavior cannot be validated without provider credentials.
7. The Vite production build has a large-bundle advisory; npm reported no known vulnerabilities.

## Deployment requirements

- Set `CROPSENSE_ADMIN_PASSWORD` (at least 16 characters) and `CROPSENSE_SESSION_SECRET` (at least 32 characters) as Render secrets. Never put either in frontend variables.
- Keep `CORS_ORIGINS` restricted to exact HTTPS frontend origins.
- Verify the public login cookie works across the deployed Vercel/Render origins and test all history routes before storing real data.
- See [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) for the deployment sequence and [DEPLOYMENT_READINESS_REPORT.md](DEPLOYMENT_READINESS_REPORT.md) for the current verification state.
