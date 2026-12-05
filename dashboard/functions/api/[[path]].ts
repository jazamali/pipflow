import { json } from '../_auth';
import type { Env } from '../_auth';

export const onRequest: PagesFunction<Env> = async ({ request, env }) => {
  if (!env.API_ORIGIN) return json({ error: 'Market data API is not configured.' }, 503);
  if (!env.API_PROXY_TOKEN) return json({ error: 'Market data API proxy token is not configured.' }, 503);
  if (request.method !== 'GET' && request.method !== 'HEAD') return json({ error: 'Read-only API.' }, 405, { Allow: 'GET, HEAD' });
  let upstream: URL;
  try {
    upstream = new URL(request.url);
    const origin = new URL(env.API_ORIGIN);
    if (origin.protocol !== 'https:' && origin.hostname !== 'localhost' && origin.hostname !== '127.0.0.1') return json({ error: 'API origin must use HTTPS.' }, 500);
    upstream.protocol = origin.protocol;
    upstream.host = origin.host;
  } catch { return json({ error: 'Market data API origin is invalid.' }, 500); }
  const headers = new Headers({ Accept: request.headers.get('Accept') ?? 'application/json', Authorization: `Bearer ${env.API_PROXY_TOKEN}` });
  const response = await fetch(upstream, { method: request.method, headers, redirect: 'manual' });
  const responseHeaders = new Headers(response.headers);
  responseHeaders.set('Cache-Control', 'no-store');
  responseHeaders.delete('set-cookie');
  return new Response(response.body, { status: response.status, statusText: response.statusText, headers: responseHeaders });
};
