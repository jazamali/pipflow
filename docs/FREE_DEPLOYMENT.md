# Pipflow hosted deployment

Pipflow is deployed as a Cloudflare Worker with static dashboard assets and authenticated snapshot API routes. GitHub Actions runs the Python engine on a schedule, writes JSON snapshots into the private repository, and that commit triggers the Worker build. This keeps the dashboard available continuously; it does not run the Python engine continuously.

## Live deployment map

| Component | Host | What it does |
|---|---|---|
| Dashboard and login | Cloudflare Worker: [pipflow.jazamali.workers.dev](https://pipflow.jazamali.workers.dev) | Serves the React application, login/session routes, and Pipflow Guide. |
| Snapshot API | Same Cloudflare Worker | Authenticated read-only routes serve the latest scan, system, automation, config, performance, and signal-review JSON. |
| Python scan | GitHub Actions | Runs `scripts/publish_dashboard_snapshot.py` every four hours and requires configured data-provider and alert secrets. |
| Snapshot publishing | Private GitHub repository `jazamali/pipflow` | Workflow commits only generated snapshots; the push starts a Cloudflare Worker deployment. |
| Practice position monitor | GitHub Actions | Checks OANDA practice positions hourly; this is scheduled monitoring, not continuous broker-side management. |
| Scan working files | GitHub Actions cache | Best-effort cache for candles, models, and journal data; not durable database storage. |
| AI explanations | Cloudflare Workers AI | Optional `AI` binding used by the signed-in, read-only Pipflow Guide. |

The dashboard labels the snapshot API as connected when the Worker is responding and separately identifies market data as scheduled. System Health includes the generated time and data freshness. The Worker applies a freshness guard: stale actionable scan rows are returned as HOLD. A healthy Worker deployment does not itself prove that a new scan succeeded.

The hosted Worker has no reachable Python API server. `/api/signals`, `/api/system`, `/api/automation`, `/api/config`, `/api/performance`, `/api/signal-review`, and `/api/health` are served from saved snapshots. Routes needing live Python computation, including per-market `/api/analysis` and `/api/candles`, are unavailable in this deployment. The hosted dashboard therefore does not have continuously refreshed candles or intraday analysis. Do not treat saved reference levels as current quotes, broker fills, or managed positions.

## Repository and deployment config

The source repository is private: [github.com/jazamali/pipflow](https://github.com/jazamali/pipflow), branch `main`. The root [`wrangler.jsonc`](../wrangler.jsonc) defines the Worker name, entry point, static asset directory, SPA fallback, and build command. Cloudflare Workers Builds is connected to `main`; pushes deploy the dashboard and Worker handlers together. No GitHub Actions workflow deploys the frontend separately.

Local deployment checks:

```bash
cd dashboard
pnpm install --frozen-lockfile
pnpm build
```

Deploy from an authenticated local Wrangler installation with `npx wrangler@4 deploy`, or push to `main` and confirm the Cloudflare Workers Builds check succeeds. The production URL is `https://pipflow.jazamali.workers.dev`.

## Worker authentication and AI binding

In Cloudflare, open **Workers & Pages → pipflow → Settings → Variables and Secrets** and configure the production Worker secrets:

| Secret | Purpose |
|---|---|
| `PORTAL_USERNAME` | Dashboard sign-in name |
| `PORTAL_PASSWORD` | Strong unique dashboard password |
| `SESSION_SECRET` | Random signing key, at least 32 characters; generate locally with `openssl rand -base64 48` |

Sessions expire after 24 hours. Rotating `SESSION_SECRET` invalidates current sessions. Never use example credentials on the hosted dashboard. The Worker serves only authenticated API and snapshot data.

To enable Pipflow Guide, configure a Workers AI binding named exactly `AI` for the `pipflow` Worker, then redeploy. Follow [`CLOUDFLARE_AI_ASSISTANT.md`](CLOUDFLARE_AI_ASSISTANT.md), which documents the binding and troubleshooting. No AI token belongs in the browser or GitHub repository.

## GitHub Actions secrets required for fresh scans

Open **GitHub → jazamali/pipflow → Settings → Secrets and variables → Actions** and add:

| Secret | Required by | Notes |
|---|---|---|
| `OANDA_API_KEY` | Scan and monitor | Use a newly rotated OANDA practice token. |
| `OANDA_ACCOUNT_ID` | Scan and monitor | Practice account ID. |
| `TWELVEDATA_API_KEY` | Scan | Required provider cross-check / market data. |
| `FINNHUB_API_KEY` | Scan | News and calendar integration. |
| `TELEGRAM_BOT_TOKEN` | Scan alerts | Use a newly rotated bot token. |
| `TELEGRAM_CHAT_ID` | Scan alerts | Destination chat/group ID. |
| `FRED_API_KEY` | Scan, optional | Macro data; optional by workflow design. |

The scan validates its required secrets before installing dependencies and refuses to publish unless at least one candidate has a fresh completed candle. The monitor stops early if either OANDA secret is absent. Keep credentials in GitHub Actions Secrets and Cloudflare Worker secrets only. Do not paste secrets into chat, commit them, or add them to snapshots. Previously exposed credentials must be rotated before use.

## Schedules, freshness, and runner budget

Workflow definitions are in [`.github/workflows/bot.yml`](../.github/workflows/bot.yml), [`.github/workflows/monitor.yml`](../.github/workflows/monitor.yml), and [`.github/workflows/retrain.yml`](../.github/workflows/retrain.yml).

- Python scan and snapshot publish: cron `7 */4 * * *` (minute 7, every four hours, UTC).
- OANDA practice position monitor: cron `20 * * * *` (minute 20, hourly, UTC).
- Retraining: manual dispatch only to control runner usage.
- GitHub commits the generated scan, journal, and workspace snapshots; Cloudflare then builds and serves that version.

GitHub may delay or skip scheduled jobs. The dashboard keeps serving the last published snapshot if a scan fails, while displaying its timestamp/freshness. The Worker downgrades stale actionable rows to HOLD; use the data freshness and latest scan time shown on the dashboard before reviewing any setup. These jobs do not provide real-time alerts, persistent position management, or guaranteed monitoring between runs. Actions cache can be evicted and is not a durable database. Check Actions usage after the first week because the private repository's minutes are shared across its workflows.

## Deployment and data verification

1. Confirm the Cloudflare Worker build for the latest `main` commit succeeds.
2. Confirm the GitHub Actions secrets above are configured; never put their values in a deployment log or report.
3. In Actions, run **SokoSweep scheduled signal snapshots** manually. It should complete the scan, report at least one fresh completed candle, and commit changed snapshots.
4. Confirm the snapshot commit triggers a successful Cloudflare Workers Builds deployment.
5. Sign in at the Worker URL. Check the snapshot timestamp, Signals, Journal, and System Health. Confirm data status is fresh/degraded as expected.
6. In a logged-out browser, check that API and snapshot endpoints require authentication (401).
7. If using the assistant, ask Pipflow Guide a page-context question; a missing Workers AI binding is reported as an assistant setup/service error and does not affect scan snapshots.

If Actions reports missing secrets or no fresh candles, the old snapshot remains visible with its timestamp and stale HOLD guard. Fix credentials/provider access and rerun the workflow. If the snapshot commit succeeds but Cloudflare build fails, inspect the Workers Builds logs. A Worker build success only verifies the web deployment, not the Python scan.

## Local Python API versus hosted snapshot mode

For a continuously running local engine, follow [`DASHBOARD_INTEGRATION.md`](DASHBOARD_INTEGRATION.md) and run `./scripts/start_all.sh start`. That serves the Python API and dashboard on `http://127.0.0.1:8000/` while the host remains online. This local server is not reachable from the public Worker. Hosting the same API remotely requires a separately reachable Python host, persistent storage, and secured origin/proxy credentials; `127.0.0.1` is the user's own machine and cannot serve as the Worker origin.

## Related docs

- [`DASHBOARD_INTEGRATION.md`](DASHBOARD_INTEGRATION.md) — local Python API and dashboard routes.
- [`CLOUDFLARE_AI_ASSISTANT.md`](CLOUDFLARE_AI_ASSISTANT.md) — Workers AI setup.
- [`SYSTEM_FLOW.md`](SYSTEM_FLOW.md) — scan and decision flow.
