// Thread manager service (Dec 15, 2026).
//
// Persistent conversation threads, saved on disk in agent_memory.json
// — the full thread, not just the 10-turn short-term window. The
// backend is GET/POST/DELETE /api/threads (server.js); these calls go
// through window.fetch on localhost — the server only ever answers on
// this machine, so there is no token to carry.
//
// Two actions, nothing fancier: delete (removes the message from disk
// for good) and keep/pin (the message survives trimming and
// summarization and is loaded verbatim into every turn).

export interface ThreadSummary {
  id: string;
  title: string;
  created_at: number;
  updated_at: number;
  message_count: number;
  pinned_count: number;
  active: boolean;
}

export interface ThreadMessage {
  id: string;
  speaker: string;
  text: string;
  timestamp: number;
  pinned?: boolean;
  // Which model/provider actually answered (assistant messages only,
  // Dec 27, 2026) — stamped by the UI after each turn from the
  // agent's live status stream, so restored history keeps the tag.
  model?: string;
}

export interface Thread {
  id: string;
  title: string;
  created_at: number;
  updated_at: number;
  messages: ThreadMessage[];
  summary: string;
}

async function apiJson(url: string, init?: RequestInit): Promise<any> {
  const res = await fetch(url, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.success === false) {
    throw new Error(data.error || `Request failed: ${res.status}`);
  }
  return data;
}

export async function listThreads(): Promise<{ active_thread_id: string | null; threads: ThreadSummary[] }> {
  const data = await apiJson('/api/threads');
  return { active_thread_id: data.active_thread_id ?? null, threads: data.threads ?? [] };
}

export async function getThread(id: string): Promise<Thread> {
  const data = await apiJson(`/api/threads/${encodeURIComponent(id)}`);
  return data.thread as Thread;
}

export async function createThread(title?: string): Promise<Thread> {
  const data = await apiJson('/api/threads', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title: title || '' }),
  });
  return data.thread as Thread;
}

export async function openThread(id: string): Promise<Thread> {
  const data = await apiJson(`/api/threads/${encodeURIComponent(id)}/open`, { method: 'POST' });
  return data.thread as Thread;
}

export async function deleteThread(id: string): Promise<void> {
  await apiJson(`/api/threads/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export async function deleteThreadMessage(threadId: string, messageId: string): Promise<void> {
  await apiJson(`/api/threads/${encodeURIComponent(threadId)}/messages/${encodeURIComponent(messageId)}/delete`, {
    method: 'POST',
  });
}

export async function deleteThreadSection(threadId: string, start: number, end: number): Promise<number> {
  const data = await apiJson(`/api/threads/${encodeURIComponent(threadId)}/messages/delete-range`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ start, end }),
  });
  return data.removed ?? 0;
}

export async function setLastAssistantMessageModel(threadId: string, model: string): Promise<void> {
  await apiJson(`/api/threads/${encodeURIComponent(threadId)}/messages/last-assistant-model`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model }),
  });
}

export async function clearThreadMessages(threadId: string): Promise<number> {
  const data = await apiJson(`/api/threads/${encodeURIComponent(threadId)}/messages/clear`, {
    method: 'POST',
  });
  return data.removed ?? 0;
}

export async function pinThreadMessage(threadId: string, messageId: string, pinned: boolean): Promise<boolean> {
  const data = await apiJson(`/api/threads/${encodeURIComponent(threadId)}/messages/${encodeURIComponent(messageId)}/pin`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ pinned }),
  });
  return data.pinned === true;
}
