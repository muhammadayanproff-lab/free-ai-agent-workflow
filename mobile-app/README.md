# Free AI Agent Workflow — Mobile App

This folder contains the first mobile-first Progressive Web App (PWA) dashboard for the existing repository.

## Current scope

- Responsive dashboard for mobile and desktop.
- Inventory of the repository's 16 Python agent modules and 9 GitHub Actions workflows.
- Searchable agent list and navigation.
- Installable PWA manifest, app icon, and basic offline shell caching.

## Important: preview only

The dashboard intentionally labels agents as **Not connected**. It does not yet start, cancel, or inspect workflows. Those controls require a secure backend. Do not put a GitHub personal access token, API keys, or other secrets in frontend files.

## Deploy as a separate Cloudflare Pages project

This keeps the existing Cloudflare Pages project and website untouched.

1. In Cloudflare Dashboard, open **Workers & Pages** and choose **Create application → Pages → Connect to Git**.
2. Select this GitHub repository: `muhammadayanproff-lab/free-ai-agent-workflow`.
3. Create a new Pages project with a distinct name, for example `free-ai-agent-mobile`.
4. In build settings choose:
   - Production branch: `main`
   - Root directory: `mobile-app`
   - Build command: leave empty
   - Build output directory: `.`
5. Save and deploy.

Cloudflare will provide a new `.pages.dev` address. This will be separate from the current `clickandcollect.pages.dev` project.

## Install on Android

1. Open the new Pages URL in Chrome.
2. Open the browser menu.
3. Choose **Install app** or **Add to Home screen**.

## Next engineering phase

Create a Cloudflare Worker API with protected authentication and server-side GitHub credentials. It will expose only allow-listed actions for the existing workflows, validate inputs, read run status/logs, and keep publishing behind explicit approval. Then connect this dashboard to that API and test each workflow individually.
