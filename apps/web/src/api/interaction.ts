export type VisibleEvent = {
  event_id: string; session_id: string; cursor: string; event: string;
  revision: number; message: string | null;
};
export type SessionView = {
  session_id: string; kind: 'transport_probe'; label: string;
  status: 'created' | 'running' | 'waiting_input' | 'paused' | 'completed' | 'cancelled' | 'failed';
  revision: number; generation: number;
  pending_questions: { id: string; prompt: string }[];
  submissions: { question_id: string; answer: string | null; cannot_answer: boolean }[];
  history: VisibleEvent[]; cursor: string; events_url: string;
};
export type Accepted = { session_id: string; status: SessionView['status']; revision: number; events_url: string };
const base = '/api/v1/dev/interaction-sessions';

export class ApiError extends Error {
  constructor(public code: string, message: string) { super(message); }
}

async function checked(response: Response) {
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new ApiError(error.code || 'CONNECTION_ERROR', error.message || '请求失败，请重试。');
  }
  return response;
}

export async function getSession(id: string, _user: string, signal?: AbortSignal): Promise<SessionView> {
  return (await checked(await fetch(`${base}/${id}`, {
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(10000)]) : AbortSignal.timeout(10000),
  }))).json();
}

export async function sendCommand(path: string, body: object, user: string): Promise<Accepted> {
  const bodyText = JSON.stringify(body);
  const storageKey = `interaction-command:${user}:${path}`;
  let pending: { body: string; key: string } | null = null;
  try { pending = JSON.parse(sessionStorage.getItem(storageKey) || 'null'); } catch { /* discard malformed local state */ }
  if (!pending || pending.body !== bodyText) pending = { body: bodyText, key: crypto.randomUUID() };
  sessionStorage.setItem(storageKey, JSON.stringify(pending));
  const response = await checked(await fetch(base + path, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': pending.key },
    body: bodyText, signal: AbortSignal.timeout(10000),
  }));
  const result: Accepted = await response.json();
  sessionStorage.removeItem(storageKey);
  return result;
}

/** Fetch supports the demo identity and Last-Event-ID headers; frames may cross UTF-8 chunks. */
export async function readEvents(url: string, _user: string, cursor: string, signal: AbortSignal,
  onEvent: (event: VisibleEvent) => Promise<void>): Promise<void> {
  const response = await checked(await fetch(url, {
    headers: { Accept: 'text/event-stream', ...(cursor ? { 'Last-Event-ID': cursor } : {}) }, signal,
  }));
  if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) throw new Error('事件流格式无效。');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '', event = '', data: string[] = [];
  try {
    while (true) {
      const chunk = await reader.read();
      buffer += decoder.decode(chunk.value, { stream: !chunk.done });
      let newline: number;
      while ((newline = buffer.indexOf('\n')) !== -1) {
        const line = buffer.slice(0, newline).replace(/\r$/, '');
        buffer = buffer.slice(newline + 1);
        if (!line) {
          if (data.length) {
            const payload = JSON.parse(data.join('\n'));
            if (event === 'stream.error') throw new ApiError(payload.code, payload.message);
            await onEvent(payload as VisibleEvent);
          }
          event = ''; data = [];
        } else if (line.startsWith('event:')) event = line.slice(6).trimStart();
        else if (line.startsWith('data:')) data.push(line.slice(5).trimStart());
      }
      if (chunk.done) break;
    }
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
