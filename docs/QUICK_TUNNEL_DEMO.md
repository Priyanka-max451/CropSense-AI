# Temporary Quick Tunnel demo

This is a temporary public demo, not an always-on deployment. FastAPI runs on this computer and listens only on `127.0.0.1:8000`; the official Cloudflare `cloudflared` process creates an HTTPS Quick Tunnel. No router port-forwarding is needed. Anyone with the temporary URL can call public API routes, so stop the tunnel when finished.

## Host requirements and current state

- Use the repository virtualenv at `.venv`; do not upgrade TensorFlow, scikit-learn, PyTorch, or other ML dependencies for this setup.
- The backend loads the existing Random Forest, MobileNetV2 model, and offline chatbot index. The checked-in SQLite database is `data/cropsense.db`; the scripts refuse to start if the configured existing DB is missing. They do not reset or delete history.
- The host has 7.70 GiB total RAM and 120.41 GiB free on `C:`. Available RAM readings ranged from 0.49 to 0.94 GiB; startup correctly refused because `start-demo.ps1` requires at least 2.0 GiB. The already-loaded backend and RAG index used 1,517.5 MiB working set (1,552.5 MiB peak). Close memory-heavy apps and retry; the script does not kill other applications.
- The existing environment is Python 3.13.9 with TensorFlow 2.21.0, Keras 3.15.1, scikit-learn 1.9.1, PyTorch 2.15.0+cpu, sentence-transformers 6.3.0, and FastAPI 0.165.0. The production Random Forest is 12.99 MiB and MobileNetV2 is 26.04 MiB. The real models, SQLite health, and offline chatbot index passed local readiness checks; five focused backend tests passed, including real-model prediction, production authentication, and SQLite restart persistence. These checks do not prove public-tunnel behavior.
- The local database exists and currently contains 5 records. Keep backups of `data/cropsense.db`; the tunnel does not provide backups.
- The existing Vercel site returned HTTP 200 during the latest check. No tunnel URL or public backend has been verified, and Vercel's API URL has not been changed.

## Start

`cloudflared` v2026.12.0 is installed per-user at `%LOCALAPPDATA%\Programs\cloudflared\cloudflared.exe` from Cloudflare's official Windows release. The downloaded binary's SHA-256 was checked against the GitHub release metadata.

Open PowerShell in the repository root and run:

```powershell
.\start-demo.ps1
```

The script uses `.venv\Scripts\python.exe`, starts `backend.main:app` with one worker on loopback, configures production mode, restricts CORS to the existing Vercel origin, keeps API docs disabled, and forces the chatbot to its offline RAG provider. It asks for the admin password using a hidden prompt (minimum 16 characters) and generates a new session-signing secret in memory. Neither secret is written to a file or passed to `cloudflared`.

The script waits for `/health` to show both models and SQLite ready, checks the Vercel CORS preflight, starts the Quick Tunnel, then repeats health and CORS checks through the public HTTPS URL. It prints and stores the real tunnel URL at `%LOCALAPPDATA%\CropSenseAI\quick-tunnel-demo\tunnel-url.txt` only after those checks pass. Logs and PID records are in that same per-user directory; they do not contain the entered admin password or signing secret.

Before changing Vercel, make one real prediction through the public tunnel. This uses a real held-out soil photo and saves one smoke-test prediction in the existing SQLite history:

```powershell
$apiUrl = (Get-Content "$env:LOCALAPPDATA\CropSenseAI\quick-tunnel-demo\tunnel-url.txt" -Raw).Trim()
$json = & curl.exe --silent --show-error --max-time 180 `
  --form "image=@cnn\dataset\test\black\black_0001.jpg;type=image/jpeg" `
  --form "latitude=15.50" --form "longitude=75.10" `
  --form "soil_n=100" --form "soil_p=50" --form "soil_k=50" --form "soil_ph=6.5" `
  "$apiUrl/predict"
if ($LASTEXITCODE -ne 0) { throw "Public prediction request failed (curl exit $LASTEXITCODE)." }
$prediction = ($json -join "`n") | ConvertFrom-Json
if ($prediction.success -ne $true -or $prediction.crops.Count -lt 1) {
  throw "Public prediction did not succeed: $($json -join "`n")"
}
$prediction | Select-Object success, soil_type, soil_confidence, crops | ConvertTo-Json -Depth 6
```

Only after public health, CORS, and prediction all pass, configure Vercel Production and redeploy from the repository root:

```powershell
$apiUrl = (Get-Content "$env:LOCALAPPDATA\CropSenseAI\quick-tunnel-demo\tunnel-url.txt" -Raw).Trim()
Push-Location .\frontend
vercel env add VITE_API_URL --environment production --value $apiUrl --no-sensitive --yes
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "Could not set Vercel Production VITE_API_URL." }
vercel deploy --prod --yes
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "Vercel production deployment failed." }
Pop-Location
```

Do not put either admin/session secret in Vercel. When the Quick Tunnel restarts, its URL changes; repeat the health/CORS/prediction checks, update the Vercel variable, and redeploy.

## Stop

From the repository root:

```powershell
.\stop-demo.ps1
```

The stop script verifies each PID against its expected executable and command before stopping it. It stops only the managed backend and tunnel processes; it does not touch the SQLite database. A new session-signing secret is generated next time, so existing admin sessions are invalidated.

## Limitations

- The computer must remain powered on and connected to the internet. Cloudflare documents Quick Tunnels as for testing/development, with no uptime guarantee; the random hostname stops working when `cloudflared` exits and changes after restarting.
- The Vercel and Quick Tunnel hosts are different sites. The API uses secure cross-site cookies for admin history, but browser third-party-cookie restrictions can prevent History login from persisting. Verify login/logout in the actual browser.
- History routes require the admin session. Prediction and chatbot endpoints remain publicly callable; rate limits and input validation remain enabled.
- The script uses offline RAG mode because no chatbot provider credential is configured. No paid API is needed.
- A network outage, VPN/firewall policy, insufficient RAM, or a stale Quick Tunnel URL can interrupt the demo. This setup is not suitable for real user data or production availability.
