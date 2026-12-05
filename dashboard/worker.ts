import { onRequest as authMiddleware } from './functions/_middleware';
import type { Env as PortalEnv } from './functions/_auth';
import { onRequest as apiProxy } from './functions/api/[[path]]';
import { onRequestPost as assistantChat } from './functions/api/assistant/chat';
import { onRequestPost as login } from './functions/api/auth/login';
import { onRequestPost as logout } from './functions/api/auth/logout';
import { onRequestGet as session } from './functions/api/auth/session';

interface WorkerEnv extends PortalEnv {
  ASSETS: { fetch(request: Request): Promise<Response> };
}

async function readAssetJson<T>(env: WorkerEnv, pathname: string): Promise<T | null> {
  const response = await env.ASSETS.fetch(new Request(`https://pipflow-assets${pathname}`));
  if (!response.ok) return null;
  try { return await response.json() as T; } catch { return null; }
}

async function snapshotRoute(request: Request, env: WorkerEnv, pathname: string): Promise<Response> {
  if (request.method !== 'GET') return new Response('Method not allowed.', { status: 405, headers: { Allow: 'GET' } });
  const headers = { 'Cache-Control': 'no-store', 'X-Pipflow-Data-Mode': 'scheduled-snapshot' };
  if (pathname === '/api/signals') {
    const scan = await readAssetJson<{ generated_at?: string; scan_rows?: unknown[] }>(env, '/scan-snapshot.json');
    if (!scan) return new Response(JSON.stringify({ error: 'No scheduled scan snapshot has been published yet.' }), { status: 503, headers: { ...headers, 'Content-Type': 'application/json' } });
    const publishedAt = scan.generated_at ? Date.parse(scan.generated_at) : Number.NaN;
    const snapshotAgeMinutes = Number.isFinite(publishedAt) ? Math.max(0, (Date.now() - publishedAt) / 60_000) : Number.POSITIVE_INFINITY;
    const limits: Record<string, number> = { M5: 15, M15: 35, H1: 125, H4: 485, D1: 1445, W1: 10085 };
    const rows = (scan.scan_rows ?? []).map((value) => {
      if (!value || typeof value !== 'object') return value;
      const row = value as Record<string, any>;
      const final = row.final_decision && typeof row.final_decision === 'object' ? row.final_decision as Record<string, any> : {};
      const candleAge = Number(row.price_age_minutes);
      const isStale = !Number.isFinite(candleAge) || candleAge + snapshotAgeMinutes > (limits[String(row.timeframe)] ?? 15);
      if (!final.actionable || !isStale) return row;
      const proposed = String(final.proposed_signal || final.signal || row.signal || 'HOLD');
      const reason = 'Saved candle is stale; wait for a fresh completed-candle scan.';
      return {
        ...row,
        signal: 'HOLD',
        should_trade: false,
        final_decision: {
          ...final,
          signal: 'HOLD',
          proposed_signal: proposed,
          actionable: false,
          hold_reason: reason,
          summary: `HOLD · ${reason}`,
          failed_gates: [...(Array.isArray(final.failed_gates) ? final.failed_gates : []), 'Fresh completed-candle data required'],
        },
      };
    });
    return new Response(JSON.stringify({ rows, generated_at: scan.generated_at ?? null, data_mode: 'scheduled_snapshot' }), { headers: { ...headers, 'Content-Type': 'application/json' } });
  }
  if (pathname === '/api/performance' || pathname === '/api/signal-review') {
    const journal = await readAssetJson<{ performance?: unknown; signal_review?: unknown }>(env, '/journal-snapshot.json');
    const payload = pathname.endsWith('/performance') ? journal?.performance : journal?.signal_review;
    if (!payload) return new Response(JSON.stringify({ error: 'No scheduled journal snapshot has been published yet.' }), { status: 503, headers: { ...headers, 'Content-Type': 'application/json' } });
    return new Response(JSON.stringify(payload), { headers: { ...headers, 'Content-Type': 'application/json' } });
  }
  const workspace = await readAssetJson<{ generated_at?: string; system?: Record<string, unknown>; automation?: Record<string, any>; config?: unknown }>(env, '/workspace-snapshot.json');
  if (!workspace) return new Response(JSON.stringify({ error: 'No scheduled workspace snapshot has been published yet.' }), { status: 503, headers: { ...headers, 'Content-Type': 'application/json' } });
  if (pathname === '/api/config') return new Response(JSON.stringify(workspace.config ?? {}), { headers: { ...headers, 'Content-Type': 'application/json' } });
  if (pathname === '/api/health') return new Response(JSON.stringify({ status: 'snapshot', service: 'scheduled scan', time: workspace.generated_at ?? '' }), { headers: { ...headers, 'Content-Type': 'application/json' } });
  if (pathname === '/api/system') {
    const system = { ...workspace.system };
    const publishedAt = workspace.generated_at ? Date.parse(workspace.generated_at) : Number.NaN;
    const snapshotAge = Number.isFinite(publishedAt) ? Math.max(0, (Date.now() - publishedAt) / 60_000) : 0;
    const candleAge = Number(system.freshness_minutes);
    if (Number.isFinite(candleAge)) {
      system.freshness_minutes = candleAge + snapshotAge;
      if (system.freshness_minutes > 15 && !system.market_closed) {
        system.freshness_status = 'stale';
        system.status = 'degraded';
        system.freshness_warning = `STALE DATA · latest saved completed candle is ${Math.round(system.freshness_minutes)}m old; wait for the next successful scan.`;
      }
    }
    return new Response(JSON.stringify({ ...system, mode: 'scheduled_snapshot', time: workspace.generated_at ?? system.time }), { headers: { ...headers, 'Content-Type': 'application/json' } });
  }
  if (pathname === '/api/automation') {
    const nextRun = new Date();
    nextRun.setUTCMinutes(7, 0, 0);
    if (nextRun.getTime() <= Date.now()) nextRun.setUTCHours(nextRun.getUTCHours() + 1);
    nextRun.setUTCHours(nextRun.getUTCHours() + ((-nextRun.getUTCHours()) % 4 + 4) % 4);
    const automation = { ...workspace.automation, mode: 'scheduled_snapshot', schedule: { ...workspace.automation?.schedule, next_run: nextRun.toISOString() } };
    return new Response(JSON.stringify(automation), { headers: { ...headers, 'Content-Type': 'application/json' } });
  }
  return new Response(JSON.stringify({ error: 'Snapshot endpoint unavailable.' }), { status: 503, headers: { ...headers, 'Content-Type': 'application/json' } });
}

type PagesHandler = (context: {
  request: Request;
  env: WorkerEnv;
  next: () => Promise<Response>;
  params: Record<string, string>;
}) => Response | Promise<Response>;

const handlers: Record<string, { method: string; handler: PagesHandler }> = {
  '/api/auth/login': { method: 'POST', handler: login },
  '/api/auth/logout': { method: 'POST', handler: logout },
  '/api/auth/session': { method: 'GET', handler: session },
  '/api/assistant/chat': { method: 'POST', handler: assistantChat },
};

async function dispatch(request: Request, env: WorkerEnv): Promise<Response> {
  const pathname = new URL(request.url).pathname.replace(/\/+$/, '') || '/';
  if (pathname.startsWith('/api/')) {
    if (['/api/signals', '/api/config', '/api/health', '/api/system', '/api/automation', '/api/performance', '/api/signal-review'].includes(pathname)) {
      return snapshotRoute(request, env, pathname);
    }
    const route = handlers[pathname];
    if (route) {
      if (request.method !== route.method) {
        return new Response('Method not allowed.', { status: 405, headers: { Allow: route.method } });
      }
      return route.handler({ request, env, next: async () => new Response('Not found.', { status: 404 }), params: {} });
    }
    return apiProxy({ request, env, next: async () => new Response('Not found.', { status: 404 }), params: {} });
  }
  return env.ASSETS.fetch(request);
}

export default {
  async fetch(request: Request, env: WorkerEnv): Promise<Response> {
    return authMiddleware({
      request,
      env,
      params: {},
      next: () => dispatch(request, env),
    });
  },
};
