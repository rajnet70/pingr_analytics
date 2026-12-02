# pingr-journal-api

Read-only Binance Futures trade reader for the Pingr Trade Journal (Cloudflare Worker).
Secrets are set in Cloudflare, never in this repo: BINANCE_KEY, BINANCE_SECRET, ACCESS_TOKEN.
Endpoints: /ping, /positions, /trades?days=3 (all need the access token).
Test: `node test_worker.mjs`

Deployed from GitHub via Cloudflare Workers Builds.

