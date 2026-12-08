export interface Env {
  PORTAL_USERNAME: string;
  PORTAL_PASSWORD: string;
  SESSION_SECRET: string;
  API_ORIGIN: string;
  API_PROXY_TOKEN: string;
  LIVE_API_MODE?: string;
  AI?: {
    run(model: string, input: { messages: Array<{ role: 'system' | 'user' | 'assistant'; content: string }>; max_tokens: number; temperature: number }): Promise<unknown>;
  };
}

const COOKIE_NAME = '__Host-pipflow_session';
const SESSION_SECONDS = 24 * 60 * 60;
const encoder = new TextEncoder();

function toBase64Url(bytes: Uint8Array): string {
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/=/g, '').replace(/\+/g, '-').replace(/\//g, '_');
}

function fromBase64Url(value: string): Uint8Array {
  const base64 = value.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - value.length % 4) % 4);
  const binary = atob(base64);
  return Uint8Array.from(binary, character => character.charCodeAt(0));
}

async function signingKey(secret: string, usage: KeyUsage[]): Promise<CryptoKey> {
  return crypto.subtle.importKey('raw', encoder.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, usage);
}

export function cookieValue(request: Request): string | null {
  const cookie = request.headers.get('Cookie') ?? '';
  const prefix = `${COOKIE_NAME}=`;
  return cookie.split(';').map(part => part.trim()).find(part => part.startsWith(prefix))?.slice(prefix.length) ?? null;
}

export async function createSession(username: string, secret: string): Promise<string> {
  const payload = toBase64Url(encoder.encode(`${username}\n${Math.floor(Date.now() / 1000) + SESSION_SECONDS}`));
  const signature = await crypto.subtle.sign('HMAC', await signingKey(secret, ['sign']), encoder.encode(payload));
  return `${payload}.${toBase64Url(new Uint8Array(signature))}`;
}

export async function sessionIsValid(request: Request, secret: string): Promise<boolean> {
  if (!secret || secret.length < 32) return false;
  const token = cookieValue(request);
  if (!token) return false;
  const [payload, signature, extra] = token.split('.');
  if (!payload || !signature || extra) return false;
  try {
    const signatureBytes = fromBase64Url(signature);
    const signatureBuffer = signatureBytes.buffer.slice(signatureBytes.byteOffset, signatureBytes.byteOffset + signatureBytes.byteLength) as ArrayBuffer;
    const valid = await crypto.subtle.verify('HMAC', await signingKey(secret, ['verify']), signatureBuffer, encoder.encode(payload));
    if (!valid) return false;
    const [username, expiryText] = new TextDecoder().decode(fromBase64Url(payload)).split('\n');
    const expiry = Number(expiryText);
    return Boolean(username) && Number.isFinite(expiry) && expiry > Date.now() / 1000;
  } catch { return false; }
}

export function sessionCookie(value: string, maxAge = SESSION_SECONDS): string {
  return `${COOKIE_NAME}=${value}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=${maxAge}`;
}

export function json(body: unknown, status = 200, headers: HeadersInit = {}): Response {
  const responseHeaders = new Headers(headers);
  responseHeaders.set('Content-Type', 'application/json; charset=utf-8');
  responseHeaders.set('Cache-Control', 'no-store');
  responseHeaders.set('X-Content-Type-Options', 'nosniff');
  return new Response(JSON.stringify(body), { status, headers: responseHeaders });
}

export function sameOriginPost(request: Request): boolean {
  const origin = request.headers.get('Origin');
  return !origin || new URL(origin).host === new URL(request.url).host;
}

export async function safeEqual(left: string, right: string): Promise<boolean> {
  const a = await crypto.subtle.digest('SHA-256', encoder.encode(left));
  const b = await crypto.subtle.digest('SHA-256', encoder.encode(right));
  const x = new Uint8Array(a), y = new Uint8Array(b);
  let mismatch = 0;
  for (let index = 0; index < x.length; index += 1) mismatch |= x[index] ^ y[index];
  return mismatch === 0;
}

export { COOKIE_NAME, SESSION_SECONDS };
