# Pipflow deployment guide · Cloudflare Pages Git integration

This setup connects the private `jazamali/pipflow` GitHub repository to Cloudflare Pages. Cloudflare builds the dashboard on pushes to `main` and creates previews for configured branches. The dashboard is a read-only interface; it does not place broker orders.

## What runs where

| Component | Host | Notes |
|---|---|---|
| Source and version history | Private GitHub repository | Keep credentials and local runtime data out of Git. |
| Dashboard, login, snapshot API, assistant | Cloudflare Worker | Git integration deploys the dashboard and its authenticated Worker routes. |
| AI explanations | Cloudflare Workers AI | The assistant uses a server-side `AI` binding. It is read-only and explains supplied dashboard data. |
| Python market-data scan | GitHub Actions | Runs every four hours and publishes completed-candle snapshots. It is not a continuously running Python API. |
| Snapshot API and saved results | Cloudflare Worker static assets | Authenticated routes serve the latest scan, journal, system-health and configuration snapshots. |
| Candles, models, and journal while scanning | GitHub Actions cache | Cache is best-effort working storage; the latest published review is retained in the private repository snapshots. |

The Worker login protects `/api/*` requests and static review snapshots. Snapshot routes return read-only saved data; requests requiring live Python computation remain unavailable without a separate backend. Do not enable live execution through the dashboard.

## 1. Confirm the GitHub repository

The project source is in the private GitHub repository `https://github.com/jazamali/pipflow`, on branch `main`. The root `.gitignore` excludes `.env`, virtual environments, local journal/cache/signal data, historical candles, generated models, and local exports. Do not add provider keys, broker credentials, Telegram tokens, or account IDs to the repository.

## 2. Create a Git-integrated Pages project

1. In Cloudflare, open **Workers & Pages → Create application → Pages → Import an existing Git repository**.
2. Connect GitHub. Install the **Cloudflare Workers & Pages** GitHub app and restrict its repository access to **Only select repositories → `pipflow`**.
3. Select `jazamali/pipflow` and configure:

   | Setting | Value |
   |---|---|
   | Production branch | `main` |
   | Framework preset | `Vite` |
   | Root directory | `dashboard` |
   | Build command | `pnpm run build` |
   | Build output directory | `dist` |
   | Environment variable | `NODE_VERSION=22` |

4. Save and let the first build finish. Cloudflare will show the deployed `*.pages.dev` URL in the project’s **Deployments** page.

Use Git integration when creating the Pages project. Cloudflare does not allow converting a Direct Upload project into a Git-integrated project later; the project must be recreated to change deployment method. This repository uses automatic Cloudflare builds, so it does not need a separate GitHub Actions workflow to deploy the dashboard.

## 3. Configure portal authentication

In **Workers & Pages → your Pages project → Settings → Variables and Secrets**, add these runtime values for Production. Add them to Preview only if you intend to expose preview deployments.

| Name | Type | Value |
|---|---|---|
| `PORTAL_USERNAME` | Secret | Your chosen sign-in name |
| `PORTAL_PASSWORD` | Secret | A strong, unique password |
| `SESSION_SECRET` | Secret | Random value of at least 32 characters; generate locally with `openssl rand -base64 48` |

Changing `SESSION_SECRET` invalidates existing 24-hour sessions. Never use the example password `admin` / `password` on an internet-facing site. Consider Cloudflare Access or another MFA layer for public access.

## 4. Enable Pipflow Guide with Workers AI

Follow [`CLOUDFLARE_AI_ASSISTANT.md`](CLOUDFLARE_AI_ASSISTANT.md). In short, add a **Workers AI binding** named `AI` under **Settings → Bindings** for Production, then redeploy. The Pages binding requires no AI token in the browser and no extra GitHub secret.

The assistant receives a small allowlisted dashboard context and recent chat turns to explain the selected page. Cloudflare states that standard Workers AI inference has zero data retention and customer content is not used to train its models. Review Cloudflare’s current free allocation and model availability before relying on a quota.

## 5. Free scheduled Python snapshots

The free deployment does not need a persistent Python server. The private repository's `SokoSweep scheduled signal snapshots` workflow runs `scripts/publish_dashboard_snapshot.py`, which scans completed candles, writes the scan, journal, system, automation and configuration snapshots, and commits only those generated JSON files. The Cloudflare Git integration then deploys the updated assets. The Worker serves the snapshot API routes after checking the 24-hour login session.

Add these GitHub Actions repository secrets before expecting live snapshots: `OANDA_API_KEY`, `OANDA_ACCOUNT_ID`, `TWELVEDATA_API_KEY`, `FINNHUB_API_KEY`, `TELEGRAM_BOT_TOKEN`, and `TELEGRAM_CHAT_ID`. `FRED_API_KEY` is optional. The scan now stops before installing dependencies if its required provider/Telegram secrets are missing; the position monitor similarly checks OANDA credentials. The first deployment run had these secrets empty, so it published stale cached candles. Use newly rotated credentials, since the previous local keys were exposed during troubleshooting. Add them under **Settings → Secrets and variables → Actions**; never commit them or include them in snapshots. The workflow uses `contents: write` to publish generated JSON snapshots.

Signals, system health, automation status, and journal views show the snapshot time and identify the data as scheduled. This is not a live Python API: prices can move between runs, and chart/analysis requests that need fresh per-candle computation are unavailable until the Python service is hosted separately. Do not treat saved levels as current quotes or live broker state. Scheduled GitHub Actions can start late or be skipped; they are not a real-time monitoring guarantee.

The bot scan runs every four hours at minute 7 UTC. The practice position monitor runs hourly at minute 20. The first cold scan took about 18 minutes; scheduled snapshots skip alternate-bias rescans, and retraining is manual-only to limit runner usage. Check Actions usage after the first week; the private repository’s free allowance is shared with other workflows.

## 6. Verify the live deployment

1. In Cloudflare, wait for the `main` production deployment to show **Success**.
2. In GitHub, run **SokoSweep scheduled signal snapshots → Run workflow** once and confirm it commits the generated snapshots.
3. Confirm that commit triggers a successful Cloudflare deployment.
4. Sign in and check **Signals**, **Journal**, and **System Health** for the scheduled snapshot timestamp.
5. Open the assistant icon and ask “What does this page show?” If the `AI` binding is missing, the assistant displays a setup message.
6. Check a logged-out browser session: `/api/*` and saved snapshots should require sign-in.

If a scheduled workflow fails, the dashboard continues showing the last snapshot and its timestamp; it does not silently promote that data to live. If the Cloudflare deployment fails after a snapshot commit, inspect the Worker build logs and repository integration settings.

## Local checks

From the project root:

```bash
cd dashboard
pnpm install --frozen-lockfile
pnpm build
```

The Pages Functions live in `dashboard/functions/`. The regular Vite development server bypasses portal auth so local UI work remains usable. Add `?login=preview` to inspect the login design; the real Pages sign-in and Workers AI function run in the Pages runtime.

## Provider references

- [Cloudflare Pages Git integration](https://developers.cloudflare.com/pages/configuration/git-integration/)
- [Cloudflare Pages Git integration setup](https://developers.cloudflare.com/pages/get-started/git-integration/)
- [Cloudflare Pages build configuration](https://developers.cloudflare.com/pages/configuration/build-configuration/)
- [Cloudflare Pages GitHub integration permissions](https://developers.cloudflare.com/pages/configuration/git-integration/github-integration/)
- [Workers AI assistant setup](CLOUDFLARE_AI_ASSISTANT.md)
- [GitHub Actions billing](https://docs.github.com/en/actions/concepts/billing-and-usage)
