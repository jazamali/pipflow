import { createSession, json, safeEqual, sameOriginPost, sessionCookie } from '../../_auth';
import type { Env } from '../../_auth';

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  if (!sameOriginPost(request)) return json({ error: 'Invalid request origin.' }, 403);
  if (!env.PORTAL_USERNAME || !env.PORTAL_PASSWORD || !env.SESSION_SECRET || env.SESSION_SECRET.length < 32) {
    return json({ error: 'Portal credentials are not configured.' }, 503);
  }
  const length = Number(request.headers.get('Content-Length') ?? '0');
  if (length > 4096) return json({ error: 'Invalid request.' }, 413);
  let credentials: { username?: unknown; password?: unknown };
  try { credentials = await request.json(); } catch { return json({ error: 'Invalid request.' }, 400); }
  if (typeof credentials.username !== 'string' || typeof credentials.password !== 'string' || credentials.username.length > 128 || credentials.password.length > 1024) {
    return json({ error: 'Username or password is incorrect.' }, 401);
  }
  const [usernameMatches, passwordMatches] = await Promise.all([
    safeEqual(credentials.username, env.PORTAL_USERNAME), safeEqual(credentials.password, env.PORTAL_PASSWORD),
  ]);
  if (!usernameMatches || !passwordMatches) return json({ error: 'Username or password is incorrect.' }, 401);
  const token = await createSession(env.PORTAL_USERNAME, env.SESSION_SECRET);
  return json({ authenticated: true }, 200, { 'Set-Cookie': sessionCookie(token), 'X-Frame-Options': 'DENY' });
};
