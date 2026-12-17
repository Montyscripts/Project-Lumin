import { html, TemplateResult } from 'lit';
import { soundFX } from '../../sound-effects';

/**
 * Threads settings tab (Dec 15, 2026).
 *
 * Persistent conversation threads, saved on disk in agent_memory.json
 * — the full thread, not just the 10-turn short-term window. Text is
 * tiny, so a lifetime of conversations fits on any drive. The model
 * still cannot hold a whole long thread in its 4096-token head at
 * once, so what goes into the prompt is: kept messages verbatim + the
 * running thread summary + the recent turns.
 *
 * Two actions, nothing fancier: delete (removes the message from disk
 * for good) and keep (the message survives trimming and summarization
 * and is loaded verbatim into every turn). Data comes from
 * GET/POST/DELETE /api/threads, cached on the host as `threadsList` /
 * `openThread` and loaded via `host.loadThreads()` /
 * `host.openThreadById()`.
 */
export function renderThreadsSettingsSection(host: any): TemplateResult {
  const threads = host.threadsList || null;
  if (!threads && !host.threadsLoading && typeof host.loadThreads === 'function') {
    host.loadThreads();
  }
  const openThread = host.openThread || null;
  const activeId = host.activeThreadId || null;

  const fmtDate = (ts: number) => {
    try {
      return new Date(ts * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
    } catch {
      return '';
    }
  };

  const shortText = (text: string, max = 220) => {
    const flat = String(text || '').replace(/\s+/g, ' ').trim();
    return flat.length > max ? flat.slice(0, max) + '…' : flat;
  };

  const actionBtn = (label: string, onClick: () => void, danger = false) => html`
    <button
      type="button"
      class="config-btn"
      style="height: 30px; padding: 0 10px; font-size: 0.78rem; ${danger ? 'border-color: rgba(239,68,68,0.5); color: #fca5a5;' : ''}"
      @click=${() => {
        soundFX.playClick();
        onClick();
      }}>
      ${label}
    </button>
  `;

  const messageRow = (msg: any, index: number) => html`
    <div
      style="display: flex; gap: 10px; padding: 10px 12px; background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; margin-bottom: 8px; flex-wrap: wrap; ${msg.pinned ? 'border-color: rgba(250,204,21,0.45);' : ''}">
      <div style="flex: 1; min-width: 200px;">
        <div style="font-size: 0.75rem; color: var(--text-secondary, #94a3b8); font-weight: 600;">
          ${index + 1}. ${String(msg.speaker || 'user').toUpperCase()} ${msg.pinned ? '· 📌 kept' : ''}
        </div>
        <div style="font-size: 0.85rem; line-height: 1.45; word-break: break-word; white-space: pre-wrap;">${shortText(msg.text, 600)}</div>
      </div>
      <div style="display: flex; gap: 6px; align-items: flex-start;">
        ${actionBtn(msg.pinned ? 'Kept ✓' : 'Keep', () => host.toggleKeepMessage?.(msg.id, !msg.pinned))}
        ${actionBtn('Delete', () => host.deleteThreadMessage?.(msg.id), true)}
      </div>
    </div>
  `;

  const threadRow = (t: any, index: number) => html`
    <div
      style="display: flex; align-items: center; gap: 10px; padding: 10px 12px; background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; margin-bottom: 8px; flex-wrap: wrap; ${t.active ? 'border-color: rgba(56,189,248,0.5);' : ''}">
      <div style="flex: 1; min-width: 180px;">
        <div style="font-size: 0.9rem; font-weight: 600;">${t.title} ${t.active ? html`<span style="font-size: 0.72rem; color: #38bdf8;">· active</span>` : ''}</div>
        <div style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8);">
          ${t.message_count} message${t.message_count === 1 ? '' : 's'}${t.pinned_count ? ` · ${t.pinned_count} kept` : ''} · ${fmtDate(t.updated_at)}
        </div>
      </div>
      <div style="display: flex; gap: 6px;">
        ${actionBtn('Open', () => host.openThreadById?.(t.id))}
        ${actionBtn('Delete', () => host.deleteThreadById?.(t.id), true)}
      </div>
    </div>
  `;

  return html`
    <!-- Header Banner -->
    <div class="settings-tab-banner" id="threads-settings-banner">
      <div class="settings-tab-banner-info">
        <h3>
          <span class="section-icon">💬</span> Threads
        </h3>
        <p>
          Long conversations, saved on disk. Pick up right where you left off — even after a restart.
        </p>
      </div>
      <div class="settings-header-badge">
        ${threads ? `${threads.length} thread${threads.length === 1 ? '' : 's'}` : 'Loading…'}
      </div>
    </div>

    <div class="form-section" id="threads-about-section">
      <div style="font-size: 0.82rem; color: var(--text-secondary, #94a3b8); line-height: 1.5;">
        Threads live in <code>agent_memory.json</code> on this computer — they survive restarts.
        Delete removes a message from disk for good. Kept messages are never summarized away
        and are loaded word-for-word into every turn.
      </div>
      <div style="margin-top: 10px; display: flex; gap: 8px; flex-wrap: wrap;">
        <button type="button" class="config-btn" style="height: 32px; padding: 0 14px;" @click=${() => { soundFX.playClick(); host.newThread?.(); }}>
          + New thread
        </button>
        <button type="button" class="config-btn" style="height: 32px; padding: 0 14px;" @click=${() => { soundFX.playClick(); host.refreshThreads?.(); }}>
          Refresh
        </button>
      </div>
    </div>

    ${openThread
      ? html`
        <div class="form-section" id="threads-open-section">
          <div class="form-section-header">
            <h4 class="form-section-title">
              <span class="section-icon">📖</span> ${openThread.title || 'Conversation'}
            </h4>
            <button type="button" class="config-btn" style="height: 30px; padding: 0 12px; font-size: 0.78rem;" @click=${() => { soundFX.playClick(); host.closeThreadView?.(); }}>
              ← All threads
            </button>
          </div>
          ${openThread.summary
            ? html`<div style="font-size: 0.82rem; color: var(--text-secondary, #94a3b8); line-height: 1.5; margin-bottom: 10px;">
                <strong>Summary:</strong> ${openThread.summary}
              </div>`
            : ''}
          ${openThread.messages && openThread.messages.length
            ? openThread.messages.map((m: any, i: number) => messageRow(m, i))
            : html`<div style="font-size: 0.85rem; color: #64748b;">No messages in this thread yet.</div>`}
          <div style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); margin-top: 4px;">
            ${openThread.id === activeId
              ? 'This is the active thread — the next thing you say continues it.'
              : 'Open this thread to make it active, and the next thing you say continues it.'}
            ${openThread.id !== activeId
              ? html` <button type="button" class="config-btn" style="height: 28px; padding: 0 10px; font-size: 0.78rem; margin-left: 6px;" @click=${() => { soundFX.playClick(); host.openThreadById?.(openThread.id); }}>Make active</button>`
              : ''}
          </div>
        </div>
      `
      : html`
        <div class="form-section" id="threads-list-section">
          <div class="form-section-header">
            <h4 class="form-section-title">
              <span class="section-icon">📚</span> Saved threads
            </h4>
            <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Open one to resume it</span>
          </div>
          ${host.threadsLoading
            ? html`<div style="font-size: 0.85rem; color: #64748b;">Loading threads…</div>`
            : threads && threads.length
              ? threads.map((t: any, i: number) => threadRow(t, i))
              : html`<div style="font-size: 0.85rem; color: #64748b;">No saved threads yet. Just keep talking — every conversation is saved automatically.</div>`}
        </div>
      `}
  `;
}
