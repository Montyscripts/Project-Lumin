import { html, TemplateResult } from 'lit';
import { soundFX } from '../../sound-effects';

export function renderModelSettingsSection(host: any): TemplateResult {
  const popularModels = [
    { id: 'llama3.2:3b', name: 'Llama 3.2 3B', tag: '⚡ Ultra Fast', desc: 'Optimized for instant conversational voice and rapid tool execution' },
    { id: 'codellama:7b', name: 'CodeLlama 7B', tag: '💻 Coding', desc: 'Specialized for writing, reviewing, and executing code' },
    { id: 'deepseek-r1:8b', name: 'DeepSeek R1 8B', tag: '🧠 Reasoning', desc: 'Chain-of-thought logic and multi-step reasoning algorithms' },
    { id: 'llama3.2-vision:11b', name: 'Llama 3.2 Vision 11B', tag: '👁️ Vision', desc: 'Multimodal vision and screen analysis' },
    { id: 'mistral:7b', name: 'Mistral 7B', tag: '🎯 Balanced', desc: 'High-quality general reasoning and writing assistant' },
    { id: 'router', name: 'Smart Router', tag: '🤖 Auto', desc: 'Automatically selects best model per prompt workload' },
  ];

  const isCurrentAuto = !host.activeModelName || host.activeModelName === 'auto' || host.activeModelName === 'Auto-Router' || host.activeModelName === 'router' || host.activeModelName === 'Smart Router';
  const activeModelId = isCurrentAuto ? 'Auto-Router (Dynamic)' : (host.activeModelName || host.ollamaModel || 'llama3.2:3b');

  // Assistant identity (Dec 17, 2026): the "Assistant / System Name"
  // field below edits the ONE assistant name (agent_config.json ->
  // assistant_name) — the same state and save flow as the name field
  // in Settings -> Cloud Brain. Make sure the config-backed name is
  // loaded before the field renders its value.
  if (!host.assistantSettingsLoaded && !host.assistantSettingsLoading && typeof host.loadAssistantSettings === 'function') {
    host.loadAssistantSettings();
  }

  return html`
    <!-- Header Banner -->
    <div class="settings-tab-banner" id="model-settings-banner">
      <div class="settings-tab-banner-info">
        <h3>
          <span class="section-icon">🧠</span> Neural Models & Persona Architecture
        </h3>
        <p>
          Configure local LLM inference engines, quick-switch neural models, set CLI templates, and customize user & agent identities.
        </p>
      </div>
      <div class="settings-header-badge">
        <span style="display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: #00e676; box-shadow: 0 0 8px #00e676;"></span>
        Model: ${activeModelId}
      </div>
    </div>

    <!-- Section 1: Active Neural Model Spotlight -->
    <div class="form-section" id="active-model-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">⚡</span> Active Inference Engine & Quick Switch
        </h4>
        <button
          type="button"
          class="config-btn"
          id="btn-open-model-catalog"
          @click=${() => {
            const selector = host.shadowRoot?.querySelector('lumin-model-selector') as any;
            if (selector && typeof selector.openModal === 'function') {
              selector.openModal();
            } else {
              const trigger = host.shadowRoot?.querySelector('.model-nav-trigger') as HTMLElement;
              if (trigger) trigger.click();
            }
          }}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <rect x="3" y="3" width="7" height="7"></rect>
            <rect x="14" y="3" width="7" height="7"></rect>
            <rect x="14" y="14" width="7" height="7"></rect>
            <rect x="3" y="14" width="7" height="7"></rect>
          </svg>
          Open Full Model Catalog
        </button>
      </div>

      <div class="model-spotlight-card" id="model-spotlight-card">
        <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;">
          <div>
            <span style="font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.8px; color: var(--glow-color, #00aaff); font-weight: 700;">Currently Active Model</span>
            <div style="font-size: 1.25rem; font-weight: 700; color: #ffffff; margin-top: 2px;">
              ${activeModelId}
            </div>
          </div>
          <div style="display: flex; gap: 8px; flex-wrap: wrap;">
            <span style="background: rgba(255, 255, 255, 0.06); padding: 4px 10px; border-radius: 6px; font-size: 0.78rem; color: #ffffff; border: 1px solid rgba(255, 255, 255, 0.1);">Platform: ${isCurrentAuto ? 'Auto-Router' : (host.activePlatform || 'Ollama')}</span>
            <span style="background: rgba(0, 230, 118, 0.12); color: #00e676; padding: 4px 10px; border-radius: 6px; font-size: 0.78rem; border: 1px solid rgba(0, 230, 118, 0.3);">Local Zero-Latency</span>
          </div>
        </div>

        <p class="setting-desc" style="margin: 2px 0 0 0;">
          Select a recommended local model optimized for specific workloads or switch dynamically per task:
        </p>

        <div class="model-quick-pills">
          ${popularModels.map(m => {
            const isPillAuto = m.id === 'router' || m.id === 'auto';
            const isPillActive = isPillAuto ? isCurrentAuto : (!isCurrentAuto && (host.activeModelName === m.id || host.ollamaModel === m.id));
            return html`
              <button
                type="button"
                id="model-pill-${m.id.replace(/[^a-zA-Z0-9]/g, '-')}"
                class="model-quick-pill ${isPillActive ? 'active' : ''}"
                @click=${() => {
                  const target = isPillAuto ? 'auto' : m.id;
                  host.activeModelName = isPillAuto ? 'Auto-Router' : target;
                  host.ollamaModel = isPillAuto ? 'Auto-Router' : target;
                  host.activePlatform = isPillAuto ? 'Auto-Router' : 'Ollama';
                  localStorage.setItem('project_lumin_active_model', target);
                  localStorage.setItem('project_lumin_ollama_model', target);
                  fetch('/api/models/switch', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ model: target })
                  }).catch(() => {});
                  if (host.wsTerminal && host.wsTerminal.readyState === WebSocket.OPEN) {
                    host.wsTerminal.send(JSON.stringify({
                      type: 'input',
                      data: isPillAuto ? 'model auto' : `model ${target}`
                    }));
                  }
                  soundFX.playClick();
                  host.requestUpdate();
                }}
                title="${m.desc}">
                <span>${m.name}</span>
                <span style="font-size: 0.72rem; opacity: 0.75; font-weight: 500;">${m.tag}</span>
              </button>
            `;
          })}
        </div>
      </div>
    </div>

    <!-- Section 2: Model Manager & VRAM Lifecycle Status -->
    <div class="form-section" id="model-manager-lifecycle-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">📦</span> Model Manager & VRAM Lifecycle
        </h4>
        <div style="display: flex; gap: 6px; align-items: center;">
          <button
            type="button"
            class="config-btn"
            id="btn-refresh-model-manager"
            style="padding: 3px 8px; font-size: 0.74rem;"
            @click=${() => {
              soundFX.playClick();
              fetch('/api/models')
                .then(r => r.json())
                .then(data => {
                  if (data && data.models) {
                    host.models = data.models;
                    host.runningModels = data.runningModels || [];
                    host.requestUpdate();
                  }
                })
                .catch(() => {});
            }}>
            ⟳ Scan Status
          </button>
        </div>
      </div>

      <p class="setting-desc" style="margin-top: 0;">
        Track locally installed neural weights, monitor active VRAM memory residency, and preload/unload models for zero-latency execution.
      </p>

      <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; margin-top: 10px;">
        ${(host.models || []).filter((m: any) => m.isInstalled !== false).map((m: any) => {
          const isModelActive = !isCurrentAuto && (host.activeModelName === m.name || host.ollamaModel === m.name);
          const isLoaded = (host.runningModels || []).some((r: string) => r === m.name || m.name.startsWith(r) || r.startsWith(m.name)) || m.isLoadedInVram;

          return html`
            <div
              id="model-manager-card-${m.name.replace(/[^a-zA-Z0-9]/g, '-')}"
              style="background: rgba(255, 255, 255, 0.03); border: 1px solid ${isModelActive ? 'var(--glow-color, #00aaff)' : isLoaded ? 'rgba(34, 197, 94, 0.3)' : 'rgba(255, 255, 255, 0.08)'}; border-radius: 8px; padding: 10px 12px; display: flex; flex-direction: column; justify-content: space-between; gap: 8px;">
              <div>
                <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 6px;">
                  <div>
                    <div style="font-weight: 700; color: #ffffff; font-size: 0.88rem;">${m.displayName || m.name}</div>
                    <div style="font-family: 'JetBrains Mono', monospace; font-size: 0.70rem; color: #94a3b8; margin-top: 1px;">${m.name}</div>
                  </div>
                  <div style="display: flex; flex-direction: column; align-items: flex-end; gap: 3px;">
                    ${isLoaded ? html`
                      <span style="background: rgba(34, 197, 94, 0.15); border: 1px solid rgba(34, 197, 94, 0.4); color: #4ade80; font-size: 0.65rem; font-weight: 700; padding: 2px 6px; border-radius: 4px; text-transform: uppercase;">
                        ⚡ In VRAM
                      </span>
                    ` : html`
                      <span style="background: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.1); color: #94a3b8; font-size: 0.65rem; font-weight: 600; padding: 2px 6px; border-radius: 4px;">
                        Disk Only
                      </span>
                    `}
                    ${isModelActive ? html`
                      <span style="background: rgba(0, 170, 255, 0.15); border: 1px solid rgba(0, 170, 255, 0.4); color: #38bdf8; font-size: 0.62rem; font-weight: 700; padding: 1px 5px; border-radius: 3px;">
                        ✓ ACTIVE
                      </span>
                    ` : ''}
                  </div>
                </div>

                <div style="display: flex; gap: 8px; font-size: 0.72rem; color: #cbd5e1; margin-top: 6px;">
                  <span><b>Size:</b> ${m.size || 'N/A'}</span>
                  <span>•</span>
                  <span><b>Params:</b> ${m.parameterSize || 'Standard'}</span>
                  <span>•</span>
                  <span><b>Speed:</b> ${m.speedRating || 'Fast'}</span>
                </div>
              </div>

              <!-- Action Controls -->
              <div style="display: flex; gap: 6px; justify-content: flex-end; margin-top: 4px; padding-top: 6px; border-top: 1px solid rgba(255, 255, 255, 0.05);">
                ${!isLoaded ? html`
                  <button
                    type="button"
                    class="config-btn"
                    style="padding: 2px 8px; font-size: 0.70rem;"
                    title="Preload into VRAM for immediate zero-latency inference"
                    @click=${() => {
                      soundFX.playClick();
                      fetch('/api/models/load', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ model: m.name })
                      }).then(() => {
                        host.runningModels = [...(host.runningModels || []), m.name];
                        host.requestUpdate();
                      }).catch(() => {});
                    }}>
                    ⚡ Preload VRAM
                  </button>
                ` : html`
                  <button
                    type="button"
                    class="config-btn"
                    style="padding: 2px 8px; font-size: 0.70rem; color: #fca5a5; border-color: rgba(239, 68, 68, 0.3);"
                    title="Evict model from GPU memory to free VRAM"
                    @click=${() => {
                      soundFX.playClick();
                      fetch('/api/models/unload', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ model: m.name })
                      }).then(() => {
                        host.runningModels = (host.runningModels || []).filter((r: string) => r !== m.name);
                        host.requestUpdate();
                      }).catch(() => {});
                    }}>
                    ⏏ Unload
                  </button>
                `}

                ${!isModelActive ? html`
                  <button
                    type="button"
                    class="config-btn"
                    style="padding: 2px 8px; font-size: 0.70rem; background: var(--glow-color-faded, rgba(0, 170, 255, 0.2)); border-color: var(--glow-color, #00aaff); color: #ffffff;"
                    @click=${() => {
                      host.activeModelName = m.name;
                      host.ollamaModel = m.name;
                      host.activePlatform = 'Ollama';
                      localStorage.setItem('project_lumin_active_model', m.name);
                      localStorage.setItem('project_lumin_ollama_model', m.name);
                      fetch('/api/models/switch', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ model: m.name })
                      }).catch(() => {});
                      soundFX.playCommandAcknowledge();
                      host.requestUpdate();
                    }}>
                    Activate
                  </button>
                ` : ''}
              </div>
            </div>
          `;
        })}
      </div>
    </div>

    <!-- Section 2 (removed Dec 16, 2026): the "LLM CLI Command &
         Execution Pipeline" template field was dead — nothing in the
         runtime ever read it (models run through the Ollama API, not
         a shell template), and it did not persist. A settings audit
         removed the control rather than leave a lying setting. -->

    <!-- Section 3: User Identity & Profile -->
    <div class="form-section" id="user-profile-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">👤</span> User Identity & Profile
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Personalization</span>
      </div>

      <div class="form-grid-2">
        <div class="form-field">
          <label for="user-name-input">User Display Name</label>
          <span class="setting-desc">The name LUMIN will use to address you in conversation and workspace logs.</span>
          <input
            id="user-name-input"
            type="text"
            placeholder="User"
            .value=${host.userName || 'User'}
            @input=${(e: Event) => {
              host.userName = (e.target as HTMLInputElement).value;
              localStorage.setItem('project_lumin_user_name', host.userName);
            }} />
        </div>

        <div class="form-field">
          <label id="user-avatar-label">User Avatar Signature</label>
          <span class="setting-desc">Choose a personal icon or upload your custom avatar image.</span>
          <div style="display: flex; gap: 10px; align-items: center; min-height: 42px;">
            <div style="width: 42px; height: 42px; border-radius: 50%; background: rgba(255, 255, 255, 0.08); border: 2px solid var(--glow-color, #00aaff); display: flex; align-items: center; justify-content: center; overflow: hidden; flex-shrink: 0; box-shadow: 0 0 10px var(--glow-color-faded, rgba(0, 170, 255, 0.25));">
              ${host.renderAvatarIcon ? host.renderAvatarIcon('user') : html`👤`}
            </div>

            <div style="display: flex; gap: 6px; flex-wrap: wrap; flex: 1;">
              ${['👤', '🧑‍💻', '🚀', '⚡', '🦊', '🦉'].map(emoji => html`
                <button
                  type="button"
                  style="width: 36px; height: 36px; border-radius: 8px; background: ${host.userAvatar === emoji ? 'var(--glow-color-faded, rgba(0, 170, 255, 0.25))' : 'rgba(255, 255, 255, 0.05)'}; border: 1px solid ${host.userAvatar === emoji ? 'var(--glow-color, #00aaff)' : 'rgba(255, 255, 255, 0.1)'}; font-size: 1.15rem; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; transition: transform 0.15s ease;"
                  @click=${() => {
                    host.userAvatar = emoji;
                    localStorage.setItem('project_lumin_user_avatar', emoji);
                    soundFX.playClick();
                    host.requestUpdate();
                  }}>
                  ${emoji}
                </button>
              `)}
            </div>

            <label class="config-btn" style="cursor: pointer; flex-shrink: 0;">
              Upload
              <input
                type="file"
                id="user-avatar-file-input"
                accept="image/*"
                style="display: none;"
                @change=${(e: Event) => host.handleUserAvatarUpload && host.handleUserAvatarUpload(e)} />
            </label>
          </div>
        </div>
      </div>
    </div>

    <!-- Section 4: Assistant Persona & Avatar -->
    <div class="form-section" id="assistant-persona-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">✨</span> Assistant Persona & Visual Signature
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Agent Identity</span>
      </div>

      <div class="form-grid-2">
        <div class="form-field">
          <label for="system-name-input">Assistant / System Name</label>
          <span class="setting-desc">Display title for the AI Agent in headers, notification toasts, and transcripts. This is the one assistant name — the same name as in Settings → Cloud Brain, saved to the agent; renaming in chat updates it here too.</span>
          <input
            id="system-name-input"
            type="text"
            maxlength="40"
            placeholder="LUMIN"
            .value=${host.assistantName || ''}
            @input=${(e: Event) => {
              if (typeof host.previewAssistantName === 'function') host.previewAssistantName((e.target as HTMLInputElement).value);
            }}
            @change=${(e: Event) => {
              if (typeof host.saveAssistantName === 'function') host.saveAssistantName((e.target as HTMLInputElement).value);
            }} />
        </div>

        <div class="form-field">
          <label id="assistant-avatar-label">Assistant Avatar Signature</label>
          <span class="setting-desc">Visual avatar for AI response bubbles and 3D visualizer.</span>
          <div style="display: flex; gap: 10px; align-items: center; min-height: 42px;">
            <div style="width: 42px; height: 42px; border-radius: 50%; background: rgba(0, 170, 255, 0.15); border: 2px solid var(--glow-color, #00aaff); display: flex; align-items: center; justify-content: center; overflow: hidden; flex-shrink: 0; box-shadow: 0 0 10px var(--glow-color-faded, rgba(0, 170, 255, 0.25));">
              ${host.renderAvatarIcon ? host.renderAvatarIcon('ai') : html`✨`}
            </div>

            <div style="display: flex; gap: 6px; flex-wrap: wrap; flex: 1;">
              ${['✨', '🤖', '🪐', '🔮', '💠', '🌌'].map(emoji => html`
                <button
                  type="button"
                  style="width: 36px; height: 36px; border-radius: 8px; background: ${host.systemAvatar === emoji ? 'var(--glow-color-faded, rgba(0, 170, 255, 0.25))' : 'rgba(255, 255, 255, 0.05)'}; border: 1px solid ${host.systemAvatar === emoji ? 'var(--glow-color, #00aaff)' : 'rgba(255, 255, 255, 0.1)'}; font-size: 1.15rem; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; transition: transform 0.15s ease;"
                  @click=${() => {
                    host.systemAvatar = emoji;
                    localStorage.setItem('project_lumin_system_avatar', emoji);
                    soundFX.playClick();
                    host.requestUpdate();
                  }}>
                  ${emoji}
                </button>
              `)}
            </div>

            <label class="config-btn" style="cursor: pointer; flex-shrink: 0;">
              Upload
              <input
                type="file"
                id="assistant-avatar-file-input"
                accept="image/*"
                style="display: none;"
                @change=${(e: Event) => host.handleSystemAvatarUpload && host.handleSystemAvatarUpload(e)} />
            </label>
          </div>
        </div>
      </div>
    </div>
  `;
}

