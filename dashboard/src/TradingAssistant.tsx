import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';

export type AssistantContext = {
  page: string;
  pair: string;
  pairLabel: string;
  timeframe: string;
  biasTimeframe: string;
  signal: string;
  actionable: boolean;
  setupGrade: string;
  decisionSummary: string;
  holdReason: string;
  price: number | null;
  entry: number | null;
  stopLoss: number | null;
  target: number | null;
  technical: number | null;
  fundamental: number | null;
  sentiment: number | null;
  adx: number | null;
  topProbability: string;
  newsLockout: boolean | null;
  dataMode: string;
  candleTimestamp: string;
};

type Message = { role: 'user' | 'assistant'; content: string };
type Position = { right: number; bottom: number };
type Size = { width: number; height: number };
type PointerOperation =
  | { kind: 'move'; x: number; y: number; right: number; bottom: number }
  | { kind: 'resize'; x: number; y: number; width: number; height: number };

const POSITION_KEY = 'pipflow-assistant-position-v1';
const SIZE_KEY = 'pipflow-assistant-size-v1';
const SUGGESTIONS = ['Why is this setup HOLD?', 'How do I read this page?', 'What confirms an actionable signal?'];

function readStored<T>(key: string, fallback: T): T {
  try {
    const value = localStorage.getItem(key);
    return value ? { ...fallback, ...JSON.parse(value) } : fallback;
  } catch { return fallback; }
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), Math.max(min, max));
}

function AssistantMascot({ className = '' }: { className?: string }) {
  return <svg viewBox="0 0 64 64" className={className} aria-hidden="true">
    <defs>
      <linearGradient id="guide-bg" x1="7" y1="4" x2="57" y2="62" gradientUnits="userSpaceOnUse"><stop stopColor="#123a48"/><stop offset=".55" stopColor="#102a3a"/><stop offset="1" stopColor="#101827"/></linearGradient>
      <linearGradient id="guide-shell" x1="17" y1="13" x2="48" y2="49" gradientUnits="userSpaceOnUse"><stop stopColor="#f2fbff"/><stop offset=".52" stopColor="#b9d4df"/><stop offset="1" stopColor="#668d9e"/></linearGradient>
      <linearGradient id="guide-body" x1="20" y1="43" x2="47" y2="65" gradientUnits="userSpaceOnUse"><stop stopColor="#27c5c0"/><stop offset="1" stopColor="#167d91"/></linearGradient>
      <clipPath id="guide-clip"><circle cx="32" cy="32" r="30"/></clipPath>
    </defs>
    <circle cx="32" cy="32" r="31" fill="url(#guide-bg)"/>
    <circle cx="32" cy="32" r="29.5" fill="none" stroke="#a5f3fc" strokeOpacity=".3"/>
    <g clipPath="url(#guide-clip)">
      <g className="pipflow-ai-mascot">
        <path d="M15 59c1-10 7-16 17-16s16 6 17 16v9H15v-9Z" fill="url(#guide-body)"/>
        <path d="m25 43 7 7 7-7 4 3-6 9H27l-6-9 4-3Z" fill="#e9faff"/>
        <rect x="27" y="38" width="10" height="9" rx="4" fill="#92b8c6"/>
        <rect x="16" y="15" width="32" height="31" rx="12" fill="url(#guide-shell)" stroke="#e4faff" strokeWidth="1.2"/>
        <path d="M19 23c0-8 5-12 13-12s13 4 13 12v3H19v-3Z" fill="#f8fdff" opacity=".78"/>
        <path d="M18 23h28" stroke="#789ba9" strokeOpacity=".55"/>
        <rect x="13" y="25" width="6" height="12" rx="3" fill="#38bfc1" stroke="#a5f3fc" strokeWidth="1"/>
        <rect x="45" y="25" width="6" height="12" rx="3" fill="#38bfc1" stroke="#a5f3fc" strokeWidth="1"/>
        <rect x="22" y="27" width="20" height="11" rx="5.5" fill="#102633" stroke="#517887" strokeWidth=".8"/>
        <g className="pipflow-ai-eyes"><ellipse cx="28" cy="32.5" rx="2.2" ry="2.5" fill="#48e0d0"/><ellipse cx="36" cy="32.5" rx="2.2" ry="2.5" fill="#48e0d0"/><circle cx="28.7" cy="31.6" r=".65" fill="white"/><circle cx="36.7" cy="31.6" r=".65" fill="white"/></g>
        <path d="M28 41h8" stroke="#4ce2d5" strokeWidth="1.7" strokeLinecap="round"/>
        <circle cx="32" cy="19.5" r="1.7" fill="#40d8cb" className="pipflow-ai-sparkle"/>
        <path d="M23 55h18" stroke="#b8fff5" strokeOpacity=".6" strokeWidth="1.4" strokeLinecap="round"/>
        <path d="m26 58 6-3 6 3" fill="none" stroke="#d8fffb" strokeOpacity=".85" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round"/>
      </g>
      <path d="m50 43 .7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7L50 43Z" fill="#a5f3fc" className="pipflow-ai-sparkle"/>
    </g>
  </svg>;
}

export default function TradingAssistant({ context }: { context: AssistantContext }) {
  const [position, setPosition] = useState<Position>(() => readStored(POSITION_KEY, { right: 22, bottom: 88 }));
  const [size, setSize] = useState<Size>(() => readStored(SIZE_KEY, { width: 390, height: 540 }));
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([{ role: 'assistant', content: 'Hi, I’m Pipflow Guide. Ask about this page, the selected market, or what the backend decision means.' }]);
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const transcriptEnd = useRef<HTMLDivElement | null>(null);
  const operation = useRef<PointerOperation | null>(null);
  const moved = useRef(false);

  useEffect(() => {
    try { localStorage.setItem(POSITION_KEY, JSON.stringify(position)); } catch { /* preference storage can be unavailable */ }
  }, [position]);
  useEffect(() => {
    try { localStorage.setItem(SIZE_KEY, JSON.stringify(size)); } catch { /* preference storage can be unavailable */ }
  }, [size]);
  useEffect(() => {
    const onMove = (event: PointerEvent) => {
      const active = operation.current;
      if (!active) return;
      if (Math.abs(event.clientX - active.x) + Math.abs(event.clientY - active.y) > 4) moved.current = true;
      if (active.kind === 'move') {
        setPosition({
          right: clamp(active.right - (event.clientX - active.x), 0, window.innerWidth - 64),
          bottom: clamp(active.bottom - (event.clientY - active.y), 0, window.innerHeight - 64),
        });
      } else {
        setSize({
          width: clamp(active.width + active.x - event.clientX, 300, Math.min(560, window.innerWidth - 24)),
          height: clamp(active.height + active.y - event.clientY, 340, Math.min(760, window.innerHeight - 24)),
        });
      }
    };
    const onUp = () => { operation.current = null; };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    return () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
  }, []);
  useEffect(() => {
    if (open) transcriptEnd.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages, sending, error, open]);

  const beginMove = (event: ReactPointerEvent<HTMLElement>, allowButton = false) => {
    if (event.button !== 0) return;
    if (!allowButton && event.target instanceof HTMLElement && event.target.closest('button')) return;
    operation.current = { kind: 'move', x: event.clientX, y: event.clientY, right: position.right, bottom: position.bottom };
    moved.current = false;
  };

  const beginResize = (event: ReactPointerEvent<HTMLButtonElement>) => {
    event.preventDefault();
    event.stopPropagation();
    operation.current = { kind: 'resize', x: event.clientX, y: event.clientY, width: size.width, height: size.height };
    moved.current = false;
  };

  const send = async (value = draft) => {
    const question = value.trim();
    if (!question || sending) return;
    const previous = messages.slice(-8);
    setMessages(current => [...current, { role: 'user', content: question }]);
    setDraft('');
    setError('');
    setSending(true);
    try {
      const response = await fetch('/api/assistant/chat', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ message: question, history: previous, context }),
      });
      const payload = await response.json().catch(() => ({})) as { answer?: string; error?: string };
      if (!response.ok) throw new Error(payload.error || `Assistant request failed (${response.status}).`);
      if (!payload.answer) throw new Error('The assistant returned an empty response. Try again.');
      setMessages(current => [...current, { role: 'assistant', content: payload.answer! }]);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The assistant is unavailable. Try again shortly.');
    } finally { setSending(false); }
  };

  const clearConversation = () => {
    setMessages([{ role: 'assistant', content: 'Conversation cleared. Ask me about the current page or selected market.' }]);
    setError('');
  };

  const panelWidth = Math.min(size.width, window.innerWidth - 24);
  const panelHeight = Math.min(size.height, window.innerHeight - 24);
  const panelRight = clamp(position.right, 12, window.innerWidth - panelWidth - 12);
  const panelBottom = clamp(position.bottom, 12, window.innerHeight - panelHeight - 12);

  return <>
    {open && <section
      aria-label="Pipflow trading assistant"
      className="fixed z-[55] flex flex-col overflow-hidden rounded-2xl border border-[var(--line)] bg-[var(--panel)] text-[var(--text)] shadow-[0_20px_70px_-18px_rgba(0,0,0,.72)] ring-1 ring-white/5"
      style={{ right: panelRight, bottom: panelBottom, width: panelWidth, height: panelHeight }}
    >
      <div onPointerDown={beginMove} className="relative flex min-h-14 cursor-move touch-none items-center gap-3 border-b border-[var(--line)] bg-[var(--bg)] px-3.5 py-2.5 select-none">
        <button type="button" aria-label="Resize assistant" title="Drag to resize" onPointerDown={beginResize} className="absolute left-1 top-1 z-10 flex h-7 w-7 cursor-nwse-resize items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--hover)]"><svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.5"><path d="M3 13 13 3M8 13l5-5M3 8l5-5"/></svg></button>
        <span className="ml-5 flex h-10 w-10 shrink-0 items-center justify-center overflow-hidden rounded-xl border border-teal-300/25 shadow-[0_4px_14px_-8px_rgba(45,212,191,.7)]"><AssistantMascot className="h-full w-full" /></span>
        <div className="min-w-0 flex-1"><div className="text-sm font-semibold">Pipflow Guide</div><div className="truncate text-[11px] text-[var(--muted)]">{context.pairLabel} · {context.page} · read-only</div></div>
        <button type="button" aria-label="Clear chat" title="Clear conversation" onClick={clearConversation} className="flex h-9 w-9 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--hover)]"><svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"><path d="M4 7h16M10 11v6m4-6v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg></button>
        <button type="button" aria-label="Minimize assistant" title="Minimize" onClick={() => setOpen(false)} className="flex h-9 w-9 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--hover)]"><svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"><path d="M5 12h14"/></svg></button>
      </div>

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3 py-4 sm:px-4" aria-live="polite">
        <div className="flex justify-center"><span className="rounded-full border border-[var(--line)] bg-[var(--bg)] px-2.5 py-1 text-[10px] text-[var(--muted)]">Context follows the current page and market</span></div>
        {messages.map((message, index) => <div key={`${index}-${message.role}`} className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}><p className={`max-w-[88%] whitespace-pre-wrap break-words rounded-2xl px-3.5 py-2.5 text-[13px] leading-relaxed ${message.role === 'user' ? 'rounded-br-md bg-teal-600 text-white' : 'rounded-bl-md border border-[var(--line)] bg-[var(--bg)] text-[var(--text)]'}`}>{message.content}</p></div>)}
        {sending && <div className="flex items-center gap-2 text-xs text-[var(--muted)]"><span className="h-2 w-2 animate-pulse rounded-full bg-teal-300"/>Checking the supplied dashboard context…</div>}
        {error && <div role="alert" className="rounded-xl border border-amber-300/20 bg-amber-300/5 px-3 py-2.5 text-xs leading-relaxed text-amber-200">{error}</div>}
        {messages.length === 1 && <div className="flex flex-wrap gap-2">{SUGGESTIONS.map(suggestion => <button type="button" key={suggestion} disabled={sending} onClick={() => void send(suggestion)} className="rounded-full border border-[var(--line)] bg-[var(--bg)] px-3 py-2 text-left text-[11px] text-[var(--muted)] transition-colors hover:border-teal-300/30 hover:text-teal-200 disabled:opacity-50">{suggestion}</button>)}</div>}
        <div ref={transcriptEnd} />
      </div>

      <form onSubmit={event => { event.preventDefault(); void send(); }} className="border-t border-[var(--line)] bg-[var(--bg)] p-3">
        <div className="flex items-end gap-2 rounded-xl border border-[var(--line)] bg-[var(--panel)] p-1.5 focus-within:border-teal-300/50 focus-within:ring-2 focus-within:ring-teal-300/10">
          <textarea aria-label="Ask Pipflow Guide" rows={1} maxLength={1200} value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void send(); } }} placeholder="Ask about this dashboard…" className="max-h-24 min-h-10 flex-1 resize-y bg-transparent px-2 py-2 text-sm leading-5 outline-none placeholder:text-[var(--muted)]" />
          <button type="submit" disabled={sending || !draft.trim()} aria-label="Send message" className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-teal-600 text-white transition hover:bg-teal-500 disabled:cursor-not-allowed disabled:opacity-40"><svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="m21 3-7.2 18-3.3-7.5L3 10.2 21 3Z"/><path d="M10.5 13.5 21 3"/></svg></button>
        </div>
        <div className="mt-2 flex items-center justify-between gap-2 px-1 text-[10px] text-[var(--muted)]"><span>Read-only guide · backend decides signals</span><span>{draft.length}/1200</span></div>
      </form>
    </section>}

    {!open && <button
      type="button"
      aria-label={open ? 'Assistant open' : 'Open Pipflow AI trading guide'}
      aria-expanded={open}
      title="Drag to move · click to chat"
      onPointerDown={event => beginMove(event, true)}
      onClick={() => { if (moved.current) { moved.current = false; return; } setOpen(value => !value); }}
      className="fixed z-[55] flex h-14 w-14 touch-none items-center justify-center rounded-full border border-teal-200/35 bg-gradient-to-br from-slate-700 to-slate-950 text-white shadow-[0_8px_28px_-8px_rgba(45,212,191,.7)] ring-4 ring-teal-300/10 transition duration-200 hover:scale-105 hover:shadow-[0_12px_34px_-8px_rgba(45,212,191,.8)] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-teal-200/40 active:scale-95"
      style={{ right: position.right, bottom: position.bottom }}
    ><AssistantMascot className="h-full w-full rounded-full p-0.5"/><span className="absolute -right-0.5 -top-0.5 h-3 w-3 rounded-full border-2 border-[var(--bg)] bg-emerald-300"/></button>}
  </>;
}
