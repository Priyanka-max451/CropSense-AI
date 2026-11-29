# Environment Variables

The backend reads `backend/.env` (development) or the platform's environment / `backend/.env.production` (production). Templates are in `.env.example` (development) and `.env.production.example`. **Never commit real `.env` files**; `.gitignore` excludes them. Integration keys are optional; non-development deployments require the administrator password and session-signing secret.

## Core server

| Variable | Default | Production recommendation | Purpose |
|---|---|---|---|
| `ENVIRONMENT` | `development` | `production` | Production mode hides internal error details, turns API docs off by default and disables auto-reload |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Your public frontend origin(s) | Browser origins allowed to call the API with the admin session cookie. `*` is rejected at startup. |
| `ENABLE_DOCS` | `true` (dev), `false` (prod) | `false` | Serve `/docs`, `/redoc` and `/openapi.json` |
| `TRUST_PROXY` | `false` | `true` only behind a proxy that sets `X-Forwarded-For` | Use the forwarded client IP for rate limiting |
| `LOG_LEVEL` | `INFO` | `INFO` | Python logging level |
| `CROPSENSE_ADMIN_PASSWORD` | unset | Required outside development; at least 16 characters | Single administrator login for prediction history. Store only in the backend secret manager. |
| `CROPSENSE_SESSION_SECRET` | unset | Required outside development; at least 32 characters | Signs short-lived HttpOnly history-session cookies. Rotate it to invalidate all sessions. |

## Limits and safety

| Variable | Default | Purpose |
|---|---|---|
| `MAX_UPLOAD_MB` | `8` | Maximum soil photo size |
| `RATE_LIMIT_PREDICT_PER_MIN` | `10` | POST `/predict` per client IP per minute (0 = off) |
| `RATE_LIMIT_CHAT_PER_MIN` | `30` | POST `/chat*` per client IP per minute (0 = off) |
| `RATE_LIMIT_LOGIN_PER_MIN` | `5` | POST `/auth/login` per client IP per minute (0 = off) |
| `MAX_CONCURRENT_INFERENCES` | `2` | Simultaneous CNN inferences per process |
| `NPK_MAX_DISTANCE_KM` | `75` | Farthest Karnataka reference place used for N, P, K |
| `OOD_MODERATE_RATIO` | `0.25` | Out-of-range distance (in training-range widths) above which a deviation is "severe" |
| `OOD_BLOCK_RATIO` | `1.0` | Above this a deviation is "extreme" and the ranking is withheld |
| `OOD_SEVERE_COUNT_BLOCK` | `3` | This many severe deviations also withhold the ranking |

## Persistence

| Variable | Default | Purpose |
|---|---|---|
| `CROPSENSE_DB_PATH` | `data/cropsense.db` | SQLite history database. **Must be on a persistent volume in production.** |
| `CROPSENSE_LEGACY_HISTORY` | `data/predictions_history.json` | Old JSON history, imported once and then renamed `.migrated-*.json` |
| `CROPSENSE_HISTORY_MAX` | `5000` | Newest records kept |
| `SOILGRIDS_CACHE_PATH` | `backend/data/soilgrids_cache.json` | Chatbot SoilGrids cache file |
| `SOIL_CACHE_TTL_S` | `2592000` (30 days) | In-memory SoilGrids pH cache for predictions (soil data is static) |

## External services

| Variable | Required | Purpose / if missing |
|---|---|---|
| `OPENWEATHER_API_KEY` (alias `OPENWEATHER_KEY`) | No | Current temperature, humidity and last-hour rain. If missing or invalid, Open-Meteo (no key) is used for temperature and humidity, and last-hour rain is not shown. |
| `WEATHER_TIMEOUT_S` | No (8) | Weather request timeout |
| `PREDICT_SOILGRIDS_TIMEOUT_S` | No (12) | SoilGrids timeout for predictions (one retry) |
| `SOILGRIDS_*` | No | Chatbot SoilGrids client tuning (base URL, timeouts, retries, batch size, rate limit, access order) |

## Chatbot (Krishi Mitra)

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `auto` | `auto`, `gemini`, `anthropic` or `offline`. `auto` uses whichever key is set; with none, the chatbot is offline (retrieved facts only). |
| `GEMINI_API_KEY` (alias `GOOGLE_API_KEY`) / `GEMINI_MODEL` | — / `gemini-flash-latest` | Google Gemini |
| `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` | — / `claude-opus-5-5` | Anthropic Claude |
| `LLM_TIMEOUT_S` | `60` | LLM call timeout |
| `CHAT_MAX_HISTORY_TURNS`, `CHAT_MAX_SESSIONS`, `CHAT_SESSION_TTL_S` | 8, 500, 10800 | In-memory conversation limits |
| `RAG_*` | see `backend/rag/config.py` | Retrieval tuning (embedding model, chunking, top-k, similarity threshold, index and knowledge-base directories) |

## Frontend (build time)

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_URL` | empty (Vite dev proxy to `localhost:8000`) | **Public** URL of the backend, compiled into the JavaScript bundle. Rebuild the frontend when it changes. |
| `PORT` | `3000` | Dev server port |
| `GENERATE_SOURCEMAP` | `false` | Don't publish source maps |

## Production checklist
- [ ] `ENVIRONMENT=production`
- [ ] `CORS_ORIGINS` = exact frontend origin(s), HTTPS
- [ ] Set independent `CROPSENSE_ADMIN_PASSWORD` and `CROPSENSE_SESSION_SECRET` secrets (never frontend variables)
- [ ] Understand that the app has one shared administrator history, not separate farmer accounts or per-user history
- [ ] `CROPSENSE_DB_PATH` on a persistent volume
- [ ] `TRUST_PROXY=true` only if behind a proxy or load balancer
- [ ] `ENABLE_DOCS=false` (or protect `/docs` at the proxy)
- [ ] Optional keys set in the platform's secret store, not in files in the image
- [ ] Frontend built with `VITE_API_URL` = public backend URL
