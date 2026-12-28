// Thread file helpers (Dec 15, 2026): pure functions over the
// agent_memory.json data shape, so they are unit-testable without a
// server (see threads.test.js). The Python agent owns the same file
// and appends every turn to the active thread; these helpers only ever
// touch the "threads" / "active_thread_id" keys, so a delete or keep
// done here is never confused with the agent's own data.
//
// Two actions, nothing fancier: delete (removes from disk for good)
// and keep/pin (survives trimming and summarization).

export function emptyMemoryData() {
  return { threads: {}, active_thread_id: null };
}

export function normalizeMemoryData(data) {
  if (!data || typeof data !== 'object') return emptyMemoryData();
  return {
    ...data,
    threads: data.threads && typeof data.threads === 'object' ? data.threads : {},
    active_thread_id: data.active_thread_id || null,
  };
}

export function newThreadId() {
  return Math.random().toString(16).slice(2, 10) + Date.now().toString(16).slice(-4);
}

export function threadSummary(thread, activeId) {
  const messages = thread.messages || [];
  return {
    id: thread.id,
    title: thread.title || 'Conversation',
    created_at: thread.created_at || 0,
    updated_at: thread.updated_at || 0,
    message_count: messages.length,
    pinned_count: messages.filter((m) => m.pinned).length,
    active: thread.id === activeId,
  };
}

export function listThreadSummaries(data) {
  return Object.values(data.threads || {})
    .map((t) => threadSummary(t, data.active_thread_id))
    .sort((a, b) => b.updated_at - a.updated_at);
}

export function findThreadMessage(thread, messageId) {
  const messages = thread.messages || [];
  const byId = messages.find((m) => m.id === messageId);
  if (byId) return byId;
  const n = parseInt(String(messageId), 10);
  if (!Number.isNaN(n) && n >= 1 && n <= messages.length) return messages[n - 1];
  return null;
}

export function createThread(data, title) {
  const now = Date.now() / 1000;
  const thread = {
    id: newThreadId(),
    title: (typeof title === 'string' ? title.trim() : '') || 'Conversation',
    created_at: now,
    updated_at: now,
    messages: [],
    summary: '',
  };
  data.threads[thread.id] = thread;
  data.active_thread_id = thread.id;
  return thread;
}

export function openThread(data, id) {
  const thread = data.threads[id];
  if (!thread) return null;
  data.active_thread_id = thread.id;
  return thread;
}

export function deleteThread(data, id) {
  if (!data.threads[id]) return false;
  delete data.threads[id];
  if (data.active_thread_id === id) {
    const remaining = Object.values(data.threads).sort(
      (a, b) => (b.updated_at || 0) - (a.updated_at || 0),
    );
    data.active_thread_id = remaining.length ? remaining[0].id : null;
  }
  return true;
}

export function deleteThreadMessage(data, threadId, messageId) {
  const thread = data.threads[threadId];
  if (!thread) return false;
  const target = findThreadMessage(thread, messageId);
  if (!target) return false;
  thread.messages = (thread.messages || []).filter((m) => m !== target);
  thread.updated_at = Date.now() / 1000;
  return true;
}

export function deleteThreadSection(data, threadId, start, end) {
  const thread = data.threads[threadId];
  if (!thread) return -1;
  const messages = thread.messages || [];
  const s = Math.max(1, parseInt(start, 10));
  const e = Math.min(messages.length, parseInt(end, 10));
  if (Number.isNaN(s) || Number.isNaN(e) || s > e) return 0;
  thread.messages = messages.slice(0, s - 1).concat(messages.slice(e));
  thread.updated_at = Date.now() / 1000;
  return e - s + 1;
}

// Per-message model attribution (Dec 27, 2026): after a turn the UI
// knows which model/provider actually answered (it saw it live in the
// agent's status stream) and stamps it onto the last assistant message
// the agent saved, so "which brain said that?" stays answerable after
// a refresh. Returns false when there is nothing to stamp.
export function setLastAssistantMessageModel(data, threadId, model) {
  const thread = data.threads[threadId];
  if (!thread) return false;
  const clean = typeof model === 'string' ? model.trim().slice(0, 120) : '';
  if (!clean) return false;
  const messages = thread.messages || [];
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i] && messages[i].speaker === 'ai') {
      messages[i].model = clean;
      thread.updated_at = Date.now() / 1000;
      return true;
    }
  }
  return false;
}

// Clear chat (Dec 27, 2026): empties a thread's messages AND its
// compressed summary — clearing the visible messages but keeping the
// summary would let the "cleared" conversation leak back into the
// agent's context. Returns the number of messages removed, or -1
// when the thread does not exist.
export function clearThreadMessages(data, threadId) {
  const thread = data.threads[threadId];
  if (!thread) return -1;
  const removed = (thread.messages || []).length;
  thread.messages = [];
  thread.summary = '';
  thread.updated_at = Date.now() / 1000;
  return removed;
}

export function pinThreadMessage(data, threadId, messageId, pinned) {
  const thread = data.threads[threadId];
  if (!thread) return null;
  const target = findThreadMessage(thread, messageId);
  if (!target) return null;
  target.pinned = pinned !== false;
  thread.updated_at = Date.now() / 1000;
  return target.pinned;
}
