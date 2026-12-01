# Free AI Agent backend (Cloudflare Worker)

This is a separate API for the Android app. It does not modify the existing Cloudflare Pages site.

## Required Cloudflare setup
1. Create a Worker named `free-ai-agent-backend` and deploy this directory with Wrangler.
2. In Cloudflare, create a separate API token with Account > Workers Scripts > Edit (and account read access if requested). Add it to GitHub repository Actions secrets as `CLOUDFLARE_WORKERS_API_TOKEN`. Keep the existing `CLOUDFLARE_API_TOKEN` for its current Cloudflare Images use. Confirm `CLOUDFLARE_ACCOUNT_ID` is the same account where you want the Worker deployed.\n3. Create a GitHub fine-grained token for `muhammadayanproff-lab/free-ai-agent-workflow` with Actions: Read and write; Metadata: Read. Do not put it in the Android APK.
4. Add Worker secrets:
   - `GITHUB_TOKEN`: the fine-grained GitHub token
   - `APP_API_TOKEN`: a long random secret used by the Android app
5. Deploy the Worker and set its URL and app token in the Android app configuration.

## API
- `GET /health`, `GET /agents`, `GET /runs`, `GET /runs/{id}/jobs`, `GET /jobs/{id}/logs`, `GET /artifacts`, `GET /artifacts/{id}/download`
- `POST /agents/{product_discovery|campaign_assets}/start`\n- `POST /commands` with an allow-listed agent and an instruction of up to 1,200 characters
- `POST /runs/{run_id}/cancel`
- `GET/POST /schedules`, `PUT/DELETE /schedules/{id}`

All API requests require `Authorization: Bearer <APP_API_TOKEN>`.

Schedules use Pakistan time (Asia/Karachi), weekdays 0=Sunday through 6=Saturday. Worker cron checks each minute. Note: schedule CRUD and scheduled dispatch must be tested after deployment; do not treat them as live until the Worker is deployed and connected to the app.

## Security
Never commit either token. Keep GitHub credentials only in Worker secrets. Restrict the GitHub token to this repository and the minimum Actions permissions.
