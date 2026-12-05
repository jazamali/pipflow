import { json, sessionIsValid } from '../../_auth';
import type { Env } from '../../_auth';

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  if (!env.SESSION_SECRET) return json({ authenticated: false, error: 'Portal auth is not configured.' }, 503);
  const authenticated = await sessionIsValid(request, env.SESSION_SECRET);
  return json({ authenticated });
};
