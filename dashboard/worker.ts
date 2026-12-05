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
