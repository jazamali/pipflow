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

const TF_LIMITS_MINUTES: Record<string, number> = { M5: 15, M15: 35, H1: 125, H4: 485, D1: 1445, W1: 10085 };

function snapshotAgeMinutes(generatedAt?: string): number {
  const publishedAt = generatedAt ? Date.parse(generatedAt) : Number.NaN;
  return Number.isFinite(publishedAt) ? Math.max(0, (Date.now() - publishedAt) / 60_000) : Number.POSITIVE_INFINITY;
}

function isValidRow(value: unknown): value is Record<string, any> {
  if (!value || typeof value !== 'object') return false;
  const row = value as Record<string, any>;
  return typeof row.pair === 'string' && typeof row.timeframe === 'string' && !row.error;
}

function holdStaleRow(row: Record<string, any>, ageMinutes: number): Record<string, any> {
  const final = row.final_decision && typeof row.final_decision === 'object' ? { ...(row.final_decision as Record<string, any>) } : {};
  const candleAge = Number(row.price_age_minutes);
  const limit = TF_LIMITS_MINUTES[String(row.timeframe)] ?? 15;
  const stale = !Number.isFinite(candleAge) || candleAge + ageMinutes > limit;
  const snapshotDataStatus = stale ? 'stale' : 'fresh';
  if (!final.actionable || !stale) return { ...row, snapshot_data_status: row.snapshot_data_status ?? snapshotDataStatus };
  const proposed = String(final.proposed_signal || final.signal || row.signal || 'HOLD');
  const reason = 'Saved candle is stale; wait for a fresh completed-candle scan.';
  return {
    ...row,
    signal: 'HOLD',
    should_trade: false,
    snapshot_data_status: 'stale',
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
}

function detailKey(pair: string, timeframe: string, biasTimeframe: string): string {
  return `${pair}:${timeframe}:${biasTimeframe}`;
}

function jsonResponse(payload: unknown, headers: Record<string, string>, status = 200): Response {
  return new Response(JSON.stringify(payload), { status, headers: { ...headers, 'Content-Type': 'application/json' } });
}

async function snapshotRoute(request: Request, env: WorkerEnv, pathname: string): Promise<Response> {
  if (request.method !== 'GET') return new Response('Method not allowed.', { status: 405, headers: { Allow: 'GET' } });
  const headers = { 'Cache-Control': 'no-store', 'X-Pipflow-Data-Mode': 'scheduled-snapshot' };

  if (pathname === '/api/signals') {
    const scan = await readAssetJson<{ generated_at?: string; scan_rows?: unknown[] }>(env, '/scan-snapshot.json');
    if (!scan) return jsonResponse({ error: 'No scheduled scan snapshot has been published yet.' }, headers, 503);
    const age = snapshotAgeMinutes(scan.generated_at);
    const rows = (scan.scan_rows ?? []).filter(isValidRow).map((row) => holdStaleRow(row, age));
    return jsonResponse({ rows, generated_at: scan.generated_at ?? null, data_mode: 'scheduled_snapshot' }, headers);
  }

  if (pathname === '/api/performance' || pathname === '/api/signal-review') {
    const journal = await readAssetJson<{ performance?: unknown; signal_review?: unknown }>(env, '/journal-snapshot.json');
    const payload = pathname.endsWith('/performance') ? journal?.performance : journal?.signal_review;
    if (!payload) return jsonResponse({ error: 'No scheduled journal snapshot has been published yet.' }, headers, 503);
    return jsonResponse(payload, headers);
  }

  const workspace = await readAssetJson<{ generated_at?: string; system?: Record<string, unknown>; automation?: Record<string, any>; config?: any; details?: Record<string, any> }>(env, '/workspace-snapshot.json');
  if (!workspace) return jsonResponse({ error: 'No scheduled workspace snapshot has been published yet.' }, headers, 503);

  if (pathname === '/api/config') return jsonResponse(workspace.config ?? {}, headers);
  if (pathname === '/api/health') return jsonResponse({ status: 'connected', service: 'Cloudflare Worker snapshot API', time: workspace.generated_at ?? '' }, headers);

  if (pathname === '/api/system') {
    const system = { ...(workspace.system ?? {}) } as Record<string, any>;
    const age = snapshotAgeMinutes(workspace.generated_at);
    const candleAge = Number(system.freshness_minutes);
    if (Number.isFinite(candleAge)) {
      system.freshness_minutes = candleAge + age;
      if (system.freshness_minutes > 15 && !system.market_closed) {
        system.freshness_status = 'stale';
        system.freshness_warning = `STALE DATA · latest saved completed candle is ${Math.round(system.freshness_minutes)}m old; wait for the next successful scan.`;
      }
    }
    system.services = Array.isArray(system.services) ? system.services.map((service: any) => {
      if (!service || typeof service !== 'object') return service;
      if (service.name === 'Market data' && system.freshness_status === 'stale') {
        return { ...service, status: 'stale', score: 45.0, detail: `${service.detail ?? 'saved snapshot'} · ${system.freshness_warning ?? 'stale snapshot'}` };
      }
      return service;
    }) : system.services;
    if (system.freshness_status === 'stale') system.status = 'degraded';
    return jsonResponse({ ...system, mode: 'scheduled_snapshot', time: workspace.generated_at ?? system.time }, headers);
  }

  if (pathname === '/api/automation') {
    const nextRun = new Date();
    nextRun.setUTCMinutes(7, 0, 0);
    if (nextRun.getTime() <= Date.now()) nextRun.setUTCHours(nextRun.getUTCHours() + 1);
    nextRun.setUTCHours(nextRun.getUTCHours() + ((-nextRun.getUTCHours()) % 4 + 4) % 4);
    const automation = { ...(workspace.automation ?? {}), mode: 'scheduled_snapshot', schedule: { ...((workspace.automation as any)?.schedule ?? {}), next_run: nextRun.toISOString() } };
    return jsonResponse(automation, headers);
  }

  if (pathname === '/api/analysis' || pathname === '/api/candles' || pathname === '/api/insights') {
    const url = new URL(request.url);
    const pair = String(url.searchParams.get('pair') || '').trim();
    const timeframe = String(url.searchParams.get('timeframe') || '').trim();
    const biasTimeframe = String(url.searchParams.get('bias_timeframe') || 'H1').trim();
    const details = workspace.details ?? {};
    let detail = details[detailKey(pair, timeframe, biasTimeframe)] as Record<string, any> | undefined;
    if (!detail) {
      // Fallback: any bias timeframe for same pair/timeframe.
      const foundKey = Object.keys(details).find((key) => key.startsWith(`${pair}:${timeframe}:`));
      detail = foundKey ? (details[foundKey] as Record<string, any>) : undefined;
    }
    if (!detail) return jsonResponse({ error: 'No scheduled snapshot detail is available for this pair/timeframe. Wait for the next scan snapshot.' }, headers, 503);
    const age = snapshotAgeMinutes(workspace.generated_at);
    const candleAge = Number(detail?.analysis?.price_age_minutes ?? detail?.price_age_minutes);
    const totalAge = Number.isFinite(candleAge) ? candleAge + age : Number.POSITIVE_INFINITY;
    const limit = TF_LIMITS_MINUTES[timeframe] ?? 15;
    const stale = totalAge > limit;

    if (pathname === '/api/candles') {
      const candles = Array.isArray(detail.candles) ? detail.candles : [];
      if (!candles.length) return jsonResponse({ error: 'No scheduled candles are available for this pair/timeframe.' }, headers, 503);
      return jsonResponse({ candles, generated_at: workspace.generated_at ?? null, data_mode: 'scheduled_snapshot', stale }, headers);
    }

    const analysis = { ...detail };
    const analysisInner = analysis.analysis && typeof analysis.analysis === 'object' ? { ...(analysis.analysis as Record<string, any>) } : null;
    if (analysisInner) {
      if (stale) {
        analysisInner.freshness_status = 'stale';
        analysisInner.freshness_warning = `STALE DATA · saved completed candle is ${Math.round(totalAge)}m old; wait for the next successful scan.`;
        // Do not present stale actionable setup as actionable.
        if (analysis.final_decision && typeof analysis.final_decision === 'object' && (analysis.final_decision as any).actionable) {
          const fd = { ...(analysis.final_decision as Record<string, any>) };
          const proposed = String(fd.proposed_signal || fd.signal || analysis.signal || 'HOLD');
          fd.proposed_signal = proposed;
          fd.signal = 'HOLD';
          fd.actionable = false;
          fd.hold_reason = 'Saved candle is stale; wait for a fresh completed-candle scan.';
          fd.summary = `HOLD · ${fd.hold_reason}`;
          fd.failed_gates = [...(Array.isArray(fd.failed_gates) ? fd.failed_gates : []), 'Fresh completed-candle data required'];
          analysis.final_decision = fd;
          analysis.signal = 'HOLD';
          analysis.should_trade = false;
        }
      }
      analysis.analysis = analysisInner;
    }
    analysis.data_mode = 'scheduled_snapshot';
    analysis.generated_at = workspace.generated_at ?? analysis.generated_at ?? null;
    analysis.snapshot_stale = stale;

    if (pathname === '/api/insights') {
      const insight = (workspace.insights as Record<string, any> | undefined)?.[detailKey(pair, timeframe, biasTimeframe)]
        ?? (workspace.insights as Record<string, any> | undefined)?.[Object.keys((workspace.insights as Record<string, any>) ?? {}).find((key) => key.startsWith(`${pair}:${timeframe}:`)) ?? ''];
      if (insight && typeof insight === 'object') return jsonResponse({ ...insight, data_mode: 'scheduled_snapshot', generated_at: workspace.generated_at ?? null, snapshot_stale: stale }, headers);
      // Fallback compact insight derived from analysis payload.
      const b = (analysisInner ?? {}) as Record<string, any>;
      const fd = (analysis.final_decision ?? {}) as Record<string, any>;
      return jsonResponse({
        pair, label: analysis.label ?? pair, timeframe,
        entry_timeframe: analysis.entry_timeframe ?? timeframe,
        analysis_timeframe: analysis.analysis_timeframe ?? 'H1',
        bias_timeframe: analysis.bias_timeframe ?? biasTimeframe,
        style: analysis.style ?? 'day', style_mode: 'agent', engine: analysis.engine ?? {},
        actionable: Boolean(fd.actionable), decision_signal: String(fd.signal || analysis.signal || 'HOLD'),
        failed_gates: Array.isArray(fd.failed_gates) ? fd.failed_gates : [],
        generated_at: workspace.generated_at ?? null, data_mode: 'scheduled_snapshot', snapshot_stale: stale,
        next_move: { title: fd.actionable ? 'Follow the saved setup' : 'Wait for a fresh setup', summary: String(fd.summary || b.liquidity_state || 'Snapshot insight unavailable.'), trigger: 'Use the latest completed-candle snapshot.', invalidation: String(b.invalidation ?? 'See analysis invalidation.'), target: String(b.target ?? 'See analysis targets.') },
        final_decision: analysis.final_decision ?? null,
        drivers: [],
        checks: Array.isArray(fd.checks) ? fd.checks : [],
        scenarios: [],
        indicators: analysis.indicators ?? {},
        pois: Array.isArray(b.pois) ? b.pois : [],
        model: analysis.model ?? null,
        model_feature_drivers: analysis.model_feature_drivers ?? [],
        model_decision: analysis.model_decision ?? null,
      }, headers);
    }

    return jsonResponse(analysis, headers);
  }

  return jsonResponse({ error: 'Snapshot endpoint unavailable.' }, headers, 503);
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

const LIVE_DATA_PATHS = [
  '/api/signals',
  '/api/config',
  '/api/health',
  '/api/system',
  '/api/automation',
  '/api/performance',
  '/api/signal-review',
  '/api/analysis',
  '/api/candles',
  '/api/insights',
];

/**
 * Try the live Python backend first. Returns null when the backend is not
 * configured, unreachable, or unwell so the caller can fall back to the last
 * published snapshot instead of showing an error page.
 */
async function liveRoute(request: Request, env: WorkerEnv): Promise<Response | null> {
  if (env.LIVE_API_MODE !== 'on' || !env.API_ORIGIN || !env.API_PROXY_TOKEN) return null;
  try {
    const response = await apiProxy({ request, env, next: async () => new Response('Not found.', { status: 404 }), params: {} });
    if (!response.ok) return null;
    const headers = new Headers(response.headers);
    headers.set('X-Pipflow-Data-Mode', 'live');
    return new Response(response.body, { status: response.status, statusText: response.statusText, headers });
  } catch {
    return null;
  }
}

async function dispatch(request: Request, env: WorkerEnv): Promise<Response> {
  const pathname = new URL(request.url).pathname.replace(/\/+$/, '') || '/';
  if (pathname.startsWith('/api/')) {
    if (LIVE_DATA_PATHS.includes(pathname)) {
      if (request.method === 'GET') {
        const live = await liveRoute(request, env);
        if (live) return live;
      }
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
