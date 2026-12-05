# Pipflow Guide · Cloudflare Workers AI setup

Pipflow Guide is a movable, resizable chat widget available on every signed-in dashboard page. Its `/api/assistant/chat` Pages Function calls Workers AI using a server-side binding. The browser never receives an AI credential. The assistant receives a small allowlisted snapshot of the selected page, pair, timeframes, final decision, prices and risk levels, then explains that context. It is read-only: backend decisions remain authoritative and it cannot place or manage orders.

## Configure the live Pages project

1. Deploy the current `main` branch using the existing **Pipflow dashboard · build and deploy** GitHub Actions workflow.
2. In Cloudflare, open **Workers & Pages → pipflow → Settings → Bindings**. Select the **Production** environment and choose **Add → Workers AI**.
3. Set the binding name to exactly `AI`, select Workers AI, and save it. The function reads this as `env.AI`.
4. Repeat for **Preview** only if preview deployments should have the assistant. Keep the Preview environment private or disable its AI binding.
5. Redeploy the Pages project after adding or changing the binding. Pages Functions pick up bindings on deployment.
6. Sign in to Pipflow, open any dashboard page and click the floating guide icon. Ask “What does this page show?” or “Why is this setup HOLD?”. Drag the icon or panel header to move it; drag the resize grip in the panel’s top-left corner to resize it. Its position and size are saved in this browser.

No Workers AI API token, Cloudflare account ID, or extra GitHub secret is needed for the Pages binding. Keep the existing portal secrets (`PORTAL_USERNAME`, `PORTAL_PASSWORD`, and `SESSION_SECRET`) configured. The chat route is protected by the same 24-hour signed-in session as other `/api/*` routes. Requests without a valid session receive `401`; if the AI binding is missing, the function returns a setup message with `503`.

## Local live preview

The ordinary Vite dev server does not run Pages Functions. To exercise the chat endpoint locally, build the dashboard and run it through Wrangler with a remote Workers AI binding:

```bash
cd dashboard
pnpm install --frozen-lockfile
pnpm build
npx wrangler@4 pages dev dist --ai=AI
```

Wrangler will ask you to authenticate with Cloudflare if needed. Local inference uses your Cloudflare account and counts against its Workers AI usage. Do not put a Cloudflare token in Vite variables or browser code.

## Usage, privacy, and limits

- The current default model is `@cf/meta/llama-3.1-8b-instruct-fast`, selected for short guide answers. The model can be changed in `dashboard/functions/api/assistant/chat.ts` if Cloudflare updates its catalog.
- Workers AI’s Free plan currently includes 10,000 Neurons per day; actual message volume depends on model and prompt size. Watch the Workers AI usage page. If the free allocation is exhausted, chat requests may fail until usage resets or the plan changes.
- Cloudflare states that standard Workers AI inference has zero data retention after processing and customer content is not used to train models. The assistant still sends the selected dashboard context and the last few chat messages to Cloudflare to produce each answer. Do not type passwords, API keys, account numbers, or other secrets into the chat.
- Keep answers explanatory. The model is not a signal engine and cannot make stale data current. It is instructed to use only supplied dashboard facts, state when values are missing, and never promise outcomes or override the backend. Review its explanations like any other AI output.
- A conversation stays in browser memory only and is not saved to a server-side chat history. The panel placement and size are stored in local browser storage.

## Troubleshooting

| Result | Check |
|---|---|
| `401 Authentication required` | Sign in again; the portal session expires after 24 hours. |
| `503` saying the binding is not enabled | Add the `AI` Workers AI binding to the right Pages environment, then redeploy. |
| `502` assistant unavailable | Check Workers AI availability and daily usage in the Cloudflare dashboard. |
| Works in production but not Vite | Expected: Vite bypasses Pages Functions. Use the Wrangler local preview command above. |
| Assistant cites missing or old market details | Refresh the dashboard. It only receives the API data currently shown to the page and must not infer missing prices. |

## Cloudflare references

- [Workers AI pricing and daily free allocation](https://developers.cloudflare.com/workers-ai/platform/pricing/)
- [Workers AI data use and retention](https://developers.cloudflare.com/workers-ai/platform/data-usage/)
- [Configure bindings in Pages Functions](https://developers.cloudflare.com/pages/functions/bindings/#workers-ai)
- [Workers AI model catalog](https://developers.cloudflare.com/workers-ai/models/)
