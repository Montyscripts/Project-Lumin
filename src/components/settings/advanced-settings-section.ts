import { html, TemplateResult } from 'lit';
import { soundFX } from '../../sound-effects';

export function renderAdvancedSettingsSection(host: any): TemplateResult {
  return html`
    <!-- Header Banner -->
    <div class="settings-tab-banner" id="advanced-settings-banner">
      <div class="settings-tab-banner-info">
        <h3>
          <span class="section-icon">⚙️</span> Advanced
        </h3>
        <p>
          Extra tools and under-the-hood controls. You don't need anything here day to day.
        </p>
      </div>
      <div class="settings-header-badge">
        Extra tools: ${host.isMcpEnabled ? 'On' : 'Off'}
      </div>
    </div>

    <!-- Section 1: Dual Model Context Protocol (MCP) Hub -->
    <div class="form-section" id="mcp-hub-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">🔌</span> Extra tools (MCP)
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Small print: this is the Model Context Protocol</span>
      </div>

      <div class="form-field-toggle">
        <div style="display: flex; flex-direction: column; gap: 3px; flex: 1;">
          <label for="enable-mcp-toggle">Let Lumin use extra tools</label>
          <span class="setting-desc">Lets Lumin use tools from this computer and from tool servers you connect.</span>
        </div>
        <input
          id="enable-mcp-toggle"
          type="checkbox"
          role="switch"
          .checked=${host.isMcpEnabled}
          ?disabled=${typeof host.isAgentConnected === 'function' && !host.isAgentConnected()}
          @change=${(e: Event) => {
            // Routes through the agent's own "mcp on/off" command —
            // the agent owns this state (see host.setMcpEnabled).
            host.setMcpEnabled((e.target as HTMLInputElement).checked);
            soundFX.playToggle();
            host.requestUpdate();
          }} />
      </div>

      ${host.isMcpEnabled ? html`
        <!-- Connect New MCP Server -->
        <div style="background: rgba(255, 255, 255, 0.02); border: 1px solid rgba(255, 255, 255, 0.08); padding: 18px; border-radius: 12px; margin-top: 8px;">
          <h5 style="margin: 0 0 14px 0; color: #ffffff; font-size: 0.88rem; font-weight: 700; display: flex; align-items: center; gap: 8px;">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="var(--glow-color, #00aaff)" stroke-width="2">
              <line x1="12" y1="5" x2="12" y2="19"></line>
              <line x1="5" y1="12" x2="19" y2="12"></line>
            </svg>
            Connect a tool server
          </h5>

          <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)) auto; gap: 12px; align-items: flex-end;">
            <div class="form-field">
              <label for="new-mcp-name">Name for it</label>
              <input
                id="new-mcp-name"
                type="text"
                placeholder="e.g. filesystem" />
            </div>

            <div class="form-field" style="grid-column: span 1;">
              <label for="new-mcp-url">Address or start command</label>
              <input
                id="new-mcp-url"
                type="text"
                placeholder="http://localhost:8000/sse or npx -y @modelcontextprotocol/..." />
            </div>

            <button
              type="button"
              id="btn-connect-mcp-server"
              class="config-btn"
              style="height: 42px; background: rgba(0, 170, 255, 0.15); border-color: var(--glow-color, #00aaff); color: var(--glow-color, #00aaff); font-weight: 600;"
              @click=${() => {
                const nameInput = host.shadowRoot?.querySelector('#new-mcp-name') as HTMLInputElement;
                const urlInput = host.shadowRoot?.querySelector('#new-mcp-url') as HTMLInputElement;
                if (nameInput && urlInput && nameInput.value && urlInput.value) {
                  const cmd = `connect mcp to ${nameInput.value} ${urlInput.value}`;
                  if (host.wsTerminal && host.wsTerminal.readyState === WebSocket.OPEN) {
                    host.wsTerminal.send(JSON.stringify({ type: 'input', data: cmd }));
                    host.mcpConnectNotice = '';
                    nameInput.value = '';
                    urlInput.value = '';
                    soundFX.playClick();
                  } else {
                    // Never fail silently (Dec 27, 2026): say plainly
                    // why nothing happened.
                    host.mcpConnectNotice = 'Not sent — the agent connection is closed right now. Start the agent first, then connect the server.';
                  }
                  host.requestUpdate();
                }
              }}>
              Connect
            </button>
          </div>
          ${host.mcpConnectNotice ? html`
            <p style="font-size: 0.8rem; color: #fde68a; margin: 10px 0 0;">${host.mcpConnectNotice}</p>
          ` : ''}
        </div>

        <!-- Built-in Native MCP Servers -->
        <div style="margin-top: 12px;">
          <span style="font-size: 0.78rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.8px; color: var(--glow-color, #00aaff);">Built in already</span>
          <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin-top: 8px;">
            <div style="background: rgba(0, 170, 255, 0.05); border: 1px solid rgba(0, 170, 255, 0.2); padding: 14px 16px; border-radius: 10px;">
              <strong style="color: #ffffff; font-size: 0.88rem; display: block; margin-bottom: 4px;">📁 Your files</strong>
              <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); line-height: 1.45;">Read, edit and search files in your folders</span>
            </div>

            <div style="background: rgba(0, 170, 255, 0.05); border: 1px solid rgba(0, 170, 255, 0.2); padding: 14px 16px; border-radius: 10px;">
              <strong style="color: #ffffff; font-size: 0.88rem; display: block; margin-bottom: 4px;">🧠 Memory</strong>
              <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); line-height: 1.45;">Remembers facts across chats</span>
            </div>

            <div style="background: rgba(0, 170, 255, 0.05); border: 1px solid rgba(0, 170, 255, 0.2); padding: 14px 16px; border-radius: 10px;">
              <strong style="color: #ffffff; font-size: 0.88rem; display: block; margin-bottom: 4px;">🌐 Web & documents</strong>
              <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); line-height: 1.45;">Reads web pages and puts documents together</span>
            </div>
          </div>
        </div>
      ` : ''}
    </div>

    ${typeof host.isAgentConnected === 'function' && !host.isAgentConnected() ? html`
      <p class="setting-desc" id="agent-toggle-not-connected" style="color: #fde68a;">
        Not connected: the extra-tools and practice-mode switches belong to the agent, so they stay as the agent last confirmed them until the agent is running.
      </p>
    ` : ''}
    ${host.agentToggleNotice ? html`
      <p class="setting-desc" id="agent-toggle-notice" style="color: #fde68a;">${host.agentToggleNotice}</p>
    ` : ''}

    <!-- Practice mode (dry-run) -->
    <div class="form-section" id="practice-mode-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">🧪</span> Practice mode
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Try it first, safely</span>
      </div>

      <div class="form-grid">
        <div class="form-field-toggle">
          <div style="display: flex; flex-direction: column; gap: 3px; flex: 1;">
            <label for="dryrun-toggle">Practice mode</label>
            <span class="setting-desc">Lumin pretends to make changes and shows you what would happen — nothing on disk is touched.</span>
          </div>
          <input
            id="dryrun-toggle"
            type="checkbox"
            role="switch"
            .checked=${host.dryRunEnabled}
            ?disabled=${typeof host.isAgentConnected === 'function' && !host.isAgentConnected()}
            @change=${(e: Event) => {
              // Routes through the agent's own "dryrun on/off"
              // command — the agent owns this state (see
              // host.setDryRunEnabled).
              host.setDryRunEnabled((e.target as HTMLInputElement).checked);
              soundFX.playToggle();
              host.requestUpdate();
            }} />
        </div>
      </div>
    </div>

    <!-- Terminal panel controls (moved here from Look & Sound in
         the plain-language pass — the terminal is an Advanced tool) -->
    <div class="form-section" id="terminal-controls-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">⌨️</span> Terminal
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Under the hood</span>
      </div>

      <div class="form-grid-2">
        <div class="form-field-toggle">
          <div style="display: flex; flex-direction: column; gap: 3px; flex: 1;">
            <label for="enable-term-toggle">Show the terminal panel</label>
            <span class="setting-desc">Watch what Lumin is doing under the hood, and type commands.</span>
          </div>
          <input
            id="enable-term-toggle"
            type="checkbox"
            role="switch"
            .checked=${host.isTerminalEnabled}
            @change=${(e: Event) => {
              host.toggleTerminal((e.target as HTMLInputElement).checked);
              soundFX.playToggle();
              host.requestUpdate();
            }} />
        </div>

        <div class="form-field">
          <label for="term-pos-select">Where the terminal sits</label>
          <span class="setting-desc">Pick which edge of the screen it sticks to.</span>
          <select
            id="term-pos-select"
            .value=${host.terminalPosition || 'bottom'}
            @change=${(e: Event) => {
              host.handleTerminalDockChange((e.target as HTMLSelectElement).value);
              host.requestUpdate();
            }}>
            <option value="right">Right side</option>
            <option value="left">Left side</option>
            <option value="bottom">Bottom</option>
          </select>
        </div>
      </div>
    </div>

    <!-- Section 3: System Diagnostics & Rotatable Logs -->
    <div class="form-section" id="diagnostics-logs-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">📋</span> Health & logs
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">For when something feels off</span>
      </div>

      <p class="setting-desc" style="margin-bottom: 8px;">
        Lumin keeps a diary of what it did (a log file — it starts fresh after 5 MB, keeping 3 old ones). No passwords or keys are ever written in it.
      </p>

      <div style="background: rgba(15, 23, 42, 0.6); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 8px; padding: 12px; margin-bottom: 12px;">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
          <span style="font-size: 0.8rem; color: #94a3b8; font-family: monospace;">
            Log file: <strong style="color: #38bdf8;">lumin.log</strong> (starts fresh on its own)
          </span>
          <button
            type="button"
            class="config-btn"
            style="padding: 3px 8px; font-size: 0.72rem; background: rgba(56, 189, 248, 0.1); border-color: rgba(56, 189, 248, 0.3); color: #38bdf8;"
            @click=${async () => {
              try {
                const res = await fetch('/api/diagnostics/logs');
                const data = await res.json();
                if (data.success) {
                  host.diagnosticsLogs = data.lines || [];
                  host.diagnosticsLogPath = data.logPath;
                  host.diagnosticsLogSize = data.sizeBytes;
                  soundFX.playClick();
                  host.requestUpdate();
                }
              } catch (e) {
                console.error('Failed to fetch diagnostics:', e);
              }
            }}>
            🔄 Reload logs
          </button>
        </div>

        <div style="max-height: 180px; overflow-y: auto; background: #020617; border: 1px solid rgba(255,255,255,0.05); border-radius: 6px; padding: 8px; font-family: monospace; font-size: 0.72rem; color: #cbd5e1; line-height: 1.4; white-space: pre-wrap; word-break: break-all;">
${host.diagnosticsLogs && host.diagnosticsLogs.length > 0
  ? host.diagnosticsLogs.join('\n')
  : '[Click "Reload logs" to see the latest entries]'}
        </div>
      </div>
    </div>

    <!-- Stop Lumin -->
    <div class="form-section" id="stop-server-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">⏻</span> Turn Lumin off
        </h4>
      </div>
      <div>
        <button
          type="button"
          id="btn-force-stop-server"
          class="config-btn"
          style="margin-left: auto; background: rgba(255, 40, 40, 0.15); border-color: rgba(255, 40, 40, 0.4); color: #ff6666;"
          @click=${() => host.forceStopServer && host.forceStopServer()}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <circle cx="12" cy="12" r="10"></circle>
            <rect x="9" y="9" width="6" height="6"></rect>
          </svg>
          Stop Lumin
        </button>
      </div>
    </div>
  `;
}

/**
 * Privacy & Safety tab — the full-access and offline switches plus
 * the settings backup controls. Split out of the old Advanced tab in
 * the plain-language settings pass; same controls, same ids, same
 * host methods and config keys.
 */
export function renderPrivacySafetySection(host: any): TemplateResult {
  return html`
    <!-- Header Banner -->
    <div class="settings-tab-banner" id="privacy-settings-banner">
      <div class="settings-tab-banner-info">
        <h3>
          <span class="section-icon">🛡️</span> Privacy & Safety
        </h3>
        <p>
          How far Lumin can reach — and a backup of all your settings.
        </p>
      </div>
      <div class="settings-header-badge">
        ${host.unrestrictedMode ? 'Full access is ON' : 'Safe mode'}
      </div>
    </div>

    <!-- The two big switches -->
    <div class="form-section" id="safety-switches-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">🛡️</span> The two big settings
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Read this first</span>
      </div>

      <div class="form-grid-2">
        <div class="form-field-toggle">
          <div style="display: flex; flex-direction: column; gap: 3px; flex: 1;">
            <span style="display: flex; align-items: center; gap: 6px;">
              <span>Full access to this computer</span>
            </span>
            <span class="setting-desc">⚠️ With this on, Lumin can read, change and delete ANY file on this computer — not just its own folders. This is a STATUS, not a switch: it always shows what the agent_config.json file next to the app really says, and full access can only be changed in that file, on this computer — never from this page. (Saved as unrestricted_mode.)</span>
          </div>
          <div style="display: flex; align-items: center; gap: 8px;">
            <span id="unrestricted-mode-status" style="font-size: 0.72rem; padding: 2px 8px; border-radius: 4px; background: rgba(148, 163, 184, 0.15); color: var(--text-secondary, #94a3b8); border: 1px solid rgba(148, 163, 184, 0.35); font-weight: 700;">${host.unrestrictedMode ? 'ON — set in agent_config.json' : 'OFF — set in agent_config.json'}</span>
            <button
              type="button"
              id="unrestricted-mode-recheck"
              @click=${() => {
                if (host.setUnrestrictedMode) host.setUnrestrictedMode(host.unrestrictedMode);
                host.requestUpdate();
              }}>
              Re-check the file
            </button>
          </div>
        </div>
        ${host.unrestrictedModeNotice ? html`
          <p class="setting-desc" id="unrestricted-mode-notice" style="grid-column: 1 / -1; color: #fde68a; margin: 0;">${host.unrestrictedModeNotice}</p>
        ` : ''}

        <div class="form-field-toggle">
          <div style="display: flex; flex-direction: column; gap: 3px; flex: 1;">
            <label for="offline-mode-toggle">Offline mode — no cloud brains, no web search</label>
            <span class="setting-desc">Lumin will not use online brains or web search, and the terminal app's voice stays on this machine. One honest catch: the voice in this web app is a cloud voice, so with offline mode on, the web app reads answers with your browser's built-in voice instead — it never sends them to the cloud voice. (Saved as offline_mode.)</span>
          </div>
          <input
            id="offline-mode-toggle"
            type="checkbox"
            role="switch"
            .checked=${host.offlineMode}
            @change=${(e: Event) => {
              const val = (e.target as HTMLInputElement).checked;
              // Routes through host.setOfflineMode (Dec 27, 2026):
              // persists the setting AND POSTs offline_mode to
              // /api/config so the agent actually honors it — the
              // toggle used to flip TTS only.
              host.setOfflineMode ? host.setOfflineMode(val) : (host.offlineMode = val);
              soundFX.playToggle();
              host.requestUpdate();
            }} />
        </div>
      </div>
    </div>

    <!-- Section 4: Configuration Backup, Import & System Control -->
    <div class="form-section" id="config-backup-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">💾</span> Your settings — save, bring back, or start over
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">A copy for safekeeping</span>
      </div>

      <p class="setting-desc" style="margin-bottom: 8px;">
        Save all your settings to one file, bring them back later, or wipe everything back to how Lumin came.
        One thing the file never holds: your API keys are NOT in the backup — it is settings only, so the file is safe to keep, and after bringing settings back you will need to enter your keys again.
      </p>

      <div class="config-actions" id="config-actions-bar">
        <button
          type="button"
          id="btn-export-config"
          class="config-btn"
          @click=${() => host.exportConfig && host.exportConfig()}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
            <polyline points="7 10 12 15 17 10"></polyline>
            <line x1="12" y1="15" x2="12" y2="3"></line>
          </svg>
          Save settings to a file
        </button>

        <label class="config-btn" id="btn-import-config" style="cursor: pointer;">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
            <polyline points="17 8 12 3 7 8"></polyline>
            <line x1="12" y1="3" x2="12" y2="15"></line>
          </svg>
          Bring back saved settings
          <input
            type="file"
            id="import-config-file-input"
            accept=".json"
            style="display: none;"
            @change=${(e: Event) => host.importConfig && host.importConfig(e)} />
        </label>

        <button
          type="button"
          id="btn-reset-defaults"
          class="config-btn"
          style="border-color: rgba(255, 80, 80, 0.4); color: #ff8080;"
          @click=${() => host.resetConfig && host.resetConfig()}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"></path>
            <path d="M21 3v5h-5"></path>
            <path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"></path>
            <path d="M3 21v-5h5"></path>
          </svg>
          Start over (reset everything)
        </button>


      </div>
    </div>
  `;
}
