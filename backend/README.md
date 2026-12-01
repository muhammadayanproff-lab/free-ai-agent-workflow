# Free AI Agent backend (Cloudflare Worker)

This is a separate API for the Android app. It does not modify the existing Cloudflare Pages site.

## Required account setup

The repository deployment workflow provisions Worker secrets automatically. Add these GitHub repository Actions secrets (Settings -> Secrets and variables -> Actions):

1. Create a separate Worker in Cloudflare Workers & Pages named `free-ai-agent-backend` (a Hello World placeholder is fine; this is not the existing Pages site). Then create `CLOUDFLARE_WORKERS_API_TOKEN` with the Workers Editor role scoped to that Worker, plus Account Settings: Read if requested. Creating the Worker first lets the token be scoped to one Worker instead of granting account-wide Worker Admin. Cloudflare documents that deploying an existing Worker needs Worker Editor, while creating a new Worker needs Workers Admin.
2. `CLOUDFLARE_ACCOUNT_ID`: Cloudflare account ID for the target account.
3. `AGENT_BACKEND_GITHUB_TOKEN`: GitHub fine-grained token scoped to this repository with Actions: Read and write, Metadata: Read.
4. `AGENT_APP_API_TOKEN`: a long random app-only bearer token (at least 32 random characters). Keep a copy; you must enter the same value into the Android app.

Do not reuse the existing `CLOUDFLARE_API_TOKEN` used by campaign image services. The deploy workflow uses the dedicated Workers token, deploys the Worker, and sets `GITHUB_TOKEN` and `APP_API_TOKEN` as Cloudflare Worker secrets. It does not modify the existing Cloudflare Pages site.

After the workflow succeeds, its deployment log shows the Worker HTTPS URL. Enter that URL and the exact `AGENT_APP_API_TOKEN` value in the Android app Setup page.

## API
- `GET /health`, `GET /agents`, `GET /runs`, `GET /runs/{id}/jobs`, `GET /jobs/{id}/logs`, `GET /artifacts`, `GET /artifacts/{id}/download`
- `POST /agents/{product_discovery|campaign_assets}/start`\n- `POST /commands` with an allow-listed agent and an instruction of up to 1,200 characters
- `POST /runs/{run_id}/cancel`
- `GET/POST /schedules`, `PUT/DELETE /schedules/{id}`

All API requests require `Authorization: Bearer <APP_API_TOKEN>`.

Schedules use Pakistan time (Asia/Karachi), weekdays 0=Sunday through 6=Saturday. Worker cron checks each minute. Note: schedule CRUD and scheduled dispatch must be tested after deployment; do not treat them as live until the Worker is deployed and connected to the app.

## Security
Never commit either token. Keep GitHub credentials only in Worker secrets. Restrict the GitHub token to this repository and the minimum Actions permissions.
