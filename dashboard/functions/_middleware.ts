import { json, sessionIsValid } from './_auth';
import type { Env } from './_auth';

export const onRequest: PagesFunction<Env> = async ({ request, env, next }) => {
  const url = new URL(request.url);
  if (['/api/auth/session', '/api/auth/login', '/api/auth/logout'].includes(url.pathname)) return next();
  if (url.pathname.startsWith('/api/auth/')) return json({ error: 'Not found.' }, 404);
  const validSession = Boolean(env.SESSION_SECRET && await sessionIsValid(request, env.SESSION_SECRET));
  if (url.pathname.startsWith('/api/') && !validSession) {
    return json({ error: 'Authentication required.' }, 401, { 'WWW-Authenticate': 'Session' });
  }
  if (!validSession && ['/scan-snapshot.json', '/journal-snapshot.json', '/workspace-snapshot.json'].includes(url.pathname)) {
    return json({ error: 'Authentication required.' }, 401);
  }
  return next();
};
