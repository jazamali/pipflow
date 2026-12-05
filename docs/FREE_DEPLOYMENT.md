# Pipflow deployment guide · Cloudflare Pages Git integration

This setup connects the private `jazamali/pipflow` GitHub repository to Cloudflare Pages. Cloudflare builds the dashboard on pushes to `main` and creates previews for configured branches. The dashboard is a read-only interface; it does not place broker orders.

## What runs where

| Component | Host | Notes |
|---|---|---|
| Source and version history | Private GitHub repository | Keep credentials and local runtime data out of Git. |
| Dashboard build, login, API proxy, assistant | Cloudflare Pages | Git integration builds the dashboard and serves its authenticated Pages Functions. |
| AI explanations | Cloudflare Workers AI | The assistant uses a server-side `AI` binding. It is read-only and explains supplied dashboard data. |
| Python market-data and analysis API | A continuously available HTTPS Python host | Cloudflare Pages does not run the Python bot. The API must be reachable from Pages. |
| Candles, models, and journal | Python backend storage | Keep durable storage with the backend, not in GitHub Actions cache. |

The Pages login protects `/api/*` requests and static review snapshots. The Python API should not be directly exposed where it can be restricted to the Pages proxy. Do not enable live execution through the dashboard.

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

## 3. Configure portal authentication and the backend proxy

In **Workers & Pages → your Pages project → Settings → Variables and Secrets**, add these runtime values for Production. Add them to Preview only if you intend to expose preview deployments.

| Name | Type | Value |
|---|---|---|
| `PORTAL_USERNAME` | Secret | Your chosen sign-in name |
| `PORTAL_PASSWORD` | Secret | A strong, unique password |
| `SESSION_SECRET` | Secret | Random value of at least 32 characters; generate locally with `openssl rand -base64 48` |
| `API_ORIGIN` | Variable | Public HTTPS origin of the Python API, without an `/api` suffix |
| `API_PROXY_TOKEN` | Secret | Long random value shared only with the Python API process |

Set the same `API_PROXY_TOKEN` value in the backend environment as `PIPFLOW_API_PROXY_TOKEN`. The Pages Function adds the bearer token to its proxy requests; the browser never receives it. Do not use `VITE_*` variables for secrets.

Changing `SESSION_SECRET` invalidates existing 24-hour sessions. Never use the example password `admin` / `password` on an internet-facing site. Consider Cloudflare Access or another MFA layer for public access.

## 4. Enable Pipflow Guide with Workers AI

Follow [`CLOUDFLARE_AI_ASSISTANT.md`](CLOUDFLARE_AI_ASSISTANT.md). In short, add a **Workers AI binding** named `AI` under **Settings → Bindings** for Production, then redeploy. The Pages binding requires no AI token in the browser and no extra GitHub secret.

The assistant receives a small allowlisted dashboard context and recent chat turns to explain the selected page. Cloudflare states that standard Workers AI inference has zero data retention and customer content is not used to train its models. Review Cloudflare’s current free allocation and model availability before relying on a quota.

## 5. Keep the Python API reachable

Set `API_ORIGIN` to an HTTPS server that is running the project’s Python API and exposes routes such as `/api/config`, `/api/analysis`, `/api/candles`, and `/api/health`. A local `127.0.0.1` address is not reachable by Cloudflare. The host must remain online for live market data. Use a stable HTTPS hostname or tunnel and keep its data directory persistent.

GitHub Actions can still run the project’s scheduled scans, monitoring, and retraining workflows. Those short-lived workflows do not host the API and should not be treated as durable storage or real-time monitoring.

## 6. Verify the live deployment

1. In Cloudflare, wait for the `main` production deployment to show **Success**.
2. Open the `*.pages.dev` URL shown in **Deployments** and sign in with your configured portal credentials.
3. Confirm market data is loading from the backend and check **System Health** for data freshness.
4. Open the assistant icon and ask “What does this page show?” If the `AI` binding is missing, the assistant displays a setup message.
5. Check a logged-out browser session: `/api/*` should require sign-in.

If the Python backend is unavailable, the portal can load while live market data remains unavailable. If the deployment fails, open the Cloudflare build logs and check the configured root directory, build command, and output directory.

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
