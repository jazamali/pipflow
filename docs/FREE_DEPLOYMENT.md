# Pipflow free deployment guide

This setup publishes the React dashboard to Cloudflare Pages from GitHub Actions. It is designed to start without a payment card. Free-plan quotas and provider terms can change; check the linked provider pages before relying on a quota.

## What runs where

| Component | Host | Notes |
|---|---|---|
| Dashboard build and CI/CD | GitHub Actions | Pull requests build the frontend; pushes to `main` deploy it. |
| Dashboard, login, and API proxy | Cloudflare Pages | The Pages Functions authenticate users and forward the dashboard's read-only `/api/*` calls. |
| Python market-data / analysis API | Your existing machine or a separate HTTPS Python host | GitHub Actions is a short-lived job runner, not an always-on API server. Cloudflare Pages does not run this Python application. |
| Candles, models, and journal | Python backend storage | Keep durable storage with the backend. Do not treat a CI cache as a database or backup. |

The dashboard login protects Pages API requests and static review snapshots. The Python API should not also be exposed directly to the public internet: restrict it to the Pages proxy where practical, and never enable live execution through the dashboard. The dashboard is read-only.

The movable Pipflow Guide chat assistant is hosted in an authenticated Pages Function and calls Cloudflare Workers AI. Its production binding and first live check are documented in [`CLOUDFLARE_AI_ASSISTANT.md`](CLOUDFLARE_AI_ASSISTANT.md).

## 1. Put the project on GitHub

Create a repository and push this project, including `dashboard/pnpm-lock.yaml` and `.github/workflows/deploy-dashboard.yml`. Keep `.env`, API tokens, broker keys, account IDs, databases, and model files with secrets or backend storage; do not commit them. The frontend workflow does not need OANDA, Finnhub, Twelve Data, FRED, or Telegram secrets.

The workflow is configured for `main`. If your default branch has another name, change `main` in `.github/workflows/deploy-dashboard.yml` and use that branch below.

## 2. Create a Cloudflare Pages project

1. Create a Cloudflare account on its Free plan and open **Workers & Pages**.
2. Create a Pages project with **Direct Upload**. Choose a project name such as `pipflow` and complete the initial project setup. GitHub Actions will publish subsequent builds.
3. In the Cloudflare dashboard, copy the account ID.
4. Create an API token with the Cloudflare Pages edit permission for this account. Use an account-scoped token and do not use the Global API Key.

Cloudflare's documentation describes Git integration and Direct Upload. This repository uses Direct Upload from its own GitHub Actions workflow so the build and deploy steps stay in the repository.

## 3. Add GitHub deployment settings

In the GitHub repository, open **Settings → Secrets and variables → Actions**.

Add these repository secrets:

| Secret | Value |
|---|---|
| `CLOUDFLARE_API_TOKEN` | Scoped Pages API token |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare account ID |

Add this repository variable:

| Variable | Value |
|---|---|
| `CF_PAGES_PROJECT` | Exact Pages project name, for example `pipflow` |

Push a change to `main`, or run **Actions → Pipflow dashboard · build and deploy → Run workflow**. A pull request runs the build but does not deploy. GitHub's hosted runner allowances and Cloudflare's free Pages quotas are plan-dependent; review the official billing/limits pages before increasing deployment frequency.

## 4. Configure portal sign-in

In **Cloudflare → Workers & Pages → your Pages project → Settings → Variables and Secrets**, add these runtime bindings. Set them for Production, and for Preview only if you intend to make preview deployments accessible.

| Binding | Type | Initial value / use |
|---|---|---|
| `PORTAL_USERNAME` | Secret | `admin` |
| `PORTAL_PASSWORD` | Secret | `password` |
| `SESSION_SECRET` | Secret | A unique random value of at least 32 characters; generate with `openssl rand -base64 48` |
| `API_ORIGIN` | Variable | HTTPS origin of the Python API, e.g. `https://api.example.net` (no `/api` suffix) |
| `API_PROXY_TOKEN` | Secret | Long random token shared only with the Python API process |

The requested initial sign-in is username `admin`, password `password`. These are weak bootstrap credentials: replace `PORTAL_PASSWORD` with a unique password before making the URL public. Never place these values in React variables (`VITE_*`), source code, or a committed file. Pages Functions read them server-side and the password is not stored in the browser. Changing `SESSION_SECRET` invalidates current sessions.

Use a strong unique session secret, and consider setting up MFA or an additional Cloudflare Access policy for an internet-facing workspace. This login is single-account credential auth; it has no account recovery or password reset flow. Rotate the configured secret manually when access needs to change.

## 5. Connect the Python API

Set `API_ORIGIN` to a reachable HTTPS origin serving the existing Python API routes (`/api/config`, `/api/analysis`, `/api/candles`, etc.). Set the same long random value as `API_PROXY_TOKEN` in Pages and `PIPFLOW_API_PROXY_TOKEN` in the Python process environment. Once enabled, the Python bridge rejects direct API requests without that bearer token. Pages proxies only GET/HEAD requests, strips the browser session cookie, and adds the server-side token. Never use a `VITE_*` variable for this token. The Pages runtime must be able to reach the origin.

For a no-card start, keep running the API on a machine you control and use a secure HTTPS tunnel or an existing free HTTPS Python host. The machine must stay online for live analysis. GitHub Actions schedules can run scans or grading jobs, but cannot replace the persistent API service or its durable data directory. A tunnel URL that changes requires updating `API_ORIGIN`; a stable hostname is easier to operate. Do not forward the API with plain HTTP over the public internet.

After changing Pages runtime bindings, redeploy or restart the Pages deployment so Functions pick up the settings. Test `/api/auth/session` (should return unauthenticated before login), sign in, then confirm the dashboard API returns data. An unavailable Python origin should show backend unavailable while leaving the authenticated UI accessible.

## Local build and deployment checks

From the repository root:

```bash
cd dashboard
pnpm install --frozen-lockfile
pnpm build
```

The Pages Functions are in `dashboard/functions/`; Wrangler includes them when deploying from the dashboard project directory. Avoid putting login credentials or session values in build-time variables: Pages Function secrets are runtime bindings.

The regular Vite development server bypasses portal auth so existing local dashboard work remains usable. Add `?login=preview` to the local URL to inspect the login design; submitting credentials works only when the Pages Functions are running with bindings.

## Provider references

- [Cloudflare Pages Git integration](https://developers.cloudflare.com/pages/configuration/git-integration/)
- [Cloudflare Pages Direct Upload](https://developers.cloudflare.com/pages/get-started/direct-upload/)
- [Cloudflare Pages limits](https://developers.cloudflare.com/pages/platform/limits/)
- [Cloudflare API token permissions](https://developers.cloudflare.com/fundamentals/api/get-started/create-token/)
- [GitHub Actions billing and usage](https://docs.github.com/en/actions/concepts/billing-and-usage)
