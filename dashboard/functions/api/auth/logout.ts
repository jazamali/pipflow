import { COOKIE_NAME, json, sameOriginPost, sessionCookie } from '../../_auth';
import type { Env } from '../../_auth';

export const onRequestPost: PagesFunction<Env> = async ({ request }) => {
  if (!sameOriginPost(request)) return json({ error: 'Invalid request origin.' }, 403);
  return json({ authenticated: false }, 200, { 'Set-Cookie': sessionCookie('', 0), 'Clear-Site-Data': 'cache' });
};
