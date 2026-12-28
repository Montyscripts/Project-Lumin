import { html, TemplateResult } from 'lit';
import { soundFX } from '../../sound-effects';

function formatFolderSize(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 GB';
  const gb = bytes / (1024 * 1024 * 1024);
  if (gb >= 10) return `${gb.toFixed(1)} GB`;
  if (gb >= 1) return `${gb.toFixed(2)} GB`;
  const mb = bytes / (1024 * 1024);
  return `${mb.toFixed(0)} MB`;
}

export function renderModelSettingsSection(host: any): TemplateResult {
  const popularModels = [
    { id: 'llama3.2:3b', name: 'Llama 3.2 3B', tag: '⚡ Fastest', desc: 'Quick answers and fast talking' },
    { id: 'codellama:7b', name: 'CodeLlama 7B', tag: '💻 Coding', desc: 'Best for writing and fixing code' },
    { id: 'deepseek-r1:8b', name: 'DeepSeek R1 8B', tag: '🧠 Deep thinking', desc: 'Thinks step by step on hard problems' },
    { id: 'llama3.2-vision:11b', name: 'Llama 3.2 Vision 11B', tag: '👁️ Sees pictures', desc: 'Can look at pictures and your screen' },
    { id: 'mistral:7b', name: 'Mistral 7B', tag: '🎯 Balanced', desc: 'Good all-rounder for writing and questions' },
    { id: 'router', name: 'Smart Router', tag: '🤖 Auto', desc: 'Lumin picks the best brain for each question' },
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

  // Model Manager self-load (Dec 27, 2026): the grid below used to sit
  // empty until "Scan Status" was clicked — fetch on first open, the
  // same way the Cloud Brain section loads itself.
  if (!host.modelManagerLoaded && !host.modelManagerLoading && typeof host.loadModelManagerData === 'function') {
    host.loadModelManagerData();
  }

  // Model folder location self-load (Dec 27, 2026): same pattern —
  // the "Where Your Models Live" section fetches its state on first
  // open instead of waiting for a click.
  if (!host.modelLocationLoaded && !host.modelLocationLoading && typeof host.loadModelLocation === 'function') {
    host.loadModelLocation();
  }

  // Header badge + spotlight chip reflect the REAL mode (Dec 27,
  // 2026): agent state drives the dot, and the chip names the actual
  // route — cloud provider, Auto-Router, or local — instead of always
  // claiming "Local Zero-Latency".
  const isCloudMode = isCurrentAuto
    ? false
    : (typeof host.activePlatform === 'string' && host.activePlatform.startsWith('Cloud'))
      || (typeof host.activeModelName === 'string' && host.activeModelName.startsWith('Cloud Brain'));
  const modeChip = isCurrentAuto
    ? 'Automatic — Lumin picks'
    : isCloudMode
      ? (host.activePlatform || 'Cloud Brain')
      : 'On this computer';
  const badgeDotColor = host.isAgentRunning ? '#00e676' : host.isStartingAgent ? '#fbbf24' : '#64748b';

  // "Where Your Models Live" (Dec 27, 2026): the folder Ollama keeps
  // models in. Most of this is read straight off the host state the
  // /api/models/location fetch filled in.
  const loc = host.modelLocation;
  const locSourceLabel = !loc
    ? ''
    : loc.source === 'setting'
      ? 'Picked here in Lumin'
      : loc.source === 'environment'
        ? 'Set by a system setting (OLLAMA_MODELS)'
        : 'The usual Ollama folder';
  const locDirInput = (host.modelLocationDirInput || '').trim();
  const locChanged = !!loc && locDirInput.length > 0 && locDirInput.replace(/[\\/]+$/, '') !== String(loc.dir || '').replace(/[\\/]+$/, '');
  const locHasModels = !!loc && (loc.totalBytes || 0) > 0;
  const locMoveJob = host.modelMoveJob;
  const locMoveRunning = !!locMoveJob && locMoveJob.status === 'running';
  const locMovePercent = locMoveJob && locMoveJob.progress && locMoveJob.progress.bytesTotal > 0
    ? Math.min(100, Math.round((locMoveJob.progress.bytesDone / locMoveJob.progress.bytesTotal) * 100))
    : 0;
  const locBusy = !!host.modelLocationBusy || locMoveRunning;

  return html`
    <!-- Header Banner -->
    <div class="settings-tab-banner" id="model-settings-banner">
      <div class="settings-tab-banner-info">
        <h3>
          <span class="section-icon">🧠</span> Brains & Models
        </h3>
        <p>
          Pick which brain answers you, see the ones on this computer, and choose where they live on disk.
        </p>
      </div>
      <div class="settings-header-badge">
        <span style="display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: ${badgeDotColor}; box-shadow: 0 0 8px ${badgeDotColor};"></span>
        Model: ${activeModelId}
      </div>
    </div>

    <!-- Section 1: Active Neural Model Spotlight -->
    <div class="form-section" id="active-model-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">⚡</span> The brain answering you
        </h4>
        <button
          type="button"
          class="config-btn"
          id="btn-open-model-catalog"
          @click=${() => {
            // The selector only exists while the runtime drawer is
            // open, and Settings is a different surface — the old
            // handler looked for it here and the button was dead
            // (Dec 27, 2026). The host opens the drawer with the
            // selector expanded.
            if (typeof host.openModelCatalog === 'function') host.openModelCatalog();
          }}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <rect x="3" y="3" width="7" height="7"></rect>
            <rect x="14" y="3" width="7" height="7"></rect>
            <rect x="14" y="14" width="7" height="7"></rect>
            <rect x="3" y="14" width="7" height="7"></rect>
          </svg>
          See all brains
        </button>
      </div>

      <div class="model-spotlight-card" id="model-spotlight-card">
        <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;">
          <div>
            <span style="font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.8px; color: var(--glow-color, #00aaff); font-weight: 700;">Brain answering you right now</span>
            <div style="font-size: 1.25rem; font-weight: 700; color: #ffffff; margin-top: 2px;">
              ${activeModelId}
            </div>
          </div>
          <div style="display: flex; gap: 8px; flex-wrap: wrap;">
            <span style="background: rgba(255, 255, 255, 0.06); padding: 4px 10px; border-radius: 6px; font-size: 0.78rem; color: #ffffff; border: 1px solid rgba(255, 255, 255, 0.1);">Runs on: ${isCurrentAuto ? 'Automatic' : (host.activePlatform || 'This computer')}</span>
            <span style="background: rgba(0, 230, 118, 0.12); color: #00e676; padding: 4px 10px; border-radius: 6px; font-size: 0.78rem; border: 1px solid rgba(0, 230, 118, 0.3);">${modeChip}</span>
          </div>
        </div>

        ${host.modelSwitchNotice ? html`
          <p style="font-size: 0.8rem; color: #fde68a; margin: 8px 0 0;">${host.modelSwitchNotice}</p>
        ` : ''}

        <p class="setting-desc" style="margin: 2px 0 0 0;">
          Tap one to switch brains. "Smart Router" lets Lumin pick the right brain for each question by itself:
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
                  // Same checked switch path as the model selector
                  // (Dec 27, 2026): the pill used to set the UI active
                  // model optimistically, swallow failures, and send a
                  // different command string than the drawer. Now the
                  // host switches via /api/models/switch first and
                  // only updates the UI on success — on failure it
                  // keeps the old model and shows a plain notice.
                  if (typeof host.quickSwitchModel === 'function') {
                    void host.quickSwitchModel(target);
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
          <span class="section-icon">📦</span> Brains on this computer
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
                    host.modelManagerLoaded = true;
                    host.requestUpdate();
                  }
                })
                .catch(() => {});
            }}>
            ⟳ Check again
          </button>
        </div>
      </div>

      <p class="setting-desc" style="margin-top: 0;">
        See what's downloaded, what's loaded and ready to go, and load or unload brains yourself.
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
                        ⚡ Loaded & ready
                      </span>
                    ` : html`
                      <span style="background: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.1); color: #94a3b8; font-size: 0.65rem; font-weight: 600; padding: 2px 6px; border-radius: 4px;">
                        On disk
                      </span>
                    `}
                    ${isModelActive ? html`
                      <span style="background: rgba(0, 170, 255, 0.15); border: 1px solid rgba(0, 170, 255, 0.4); color: #38bdf8; font-size: 0.62rem; font-weight: 700; padding: 1px 5px; border-radius: 3px;">
                        ✓ IN USE
                      </span>
                    ` : ''}
                  </div>
                </div>

                <div style="display: flex; gap: 8px; font-size: 0.72rem; color: #cbd5e1; margin-top: 6px;">
                  <span><b>Size:</b> ${m.size || 'N/A'}</span>
                  <span>•</span>
                  <span><b>Brain size:</b> ${m.parameterSize || 'Standard'}</span>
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
                    title="Load it now so answers start instantly"
                    @click=${async () => {
                      soundFX.playClick();
                      // Show the REAL result (Dec 27, 2026): the
                      // server now verifies the model is actually
                      // loaded before saying so, and this button
                      // only marks it loaded when the server
                      // confirms — a failure lands as a plain notice.
                      try {
                        const res = await fetch('/api/models/load', {
                          method: 'POST',
                          headers: { 'Content-Type': 'application/json' },
                          body: JSON.stringify({ model: m.name })
                        });
                        const data = await res.json().catch(() => ({}));
                        if (res.ok && data.success && data.status === 'loaded') {
                          host.runningModels = [...(host.runningModels || []), m.name];
                          host.modelSwitchNotice = `${m.displayName || m.name} is loaded and ready.`;
                        } else {
                          host.modelSwitchNotice = data.error || `Could not load ${m.name}. Make sure Ollama is running, then try again.`;
                        }
                      } catch (err) {
                        host.modelSwitchNotice = `Could not load ${m.name} — the server did not answer.`;
                      }
                      host.requestUpdate();
                    }}>
                    ⚡ Load now
                  </button>
                ` : html`
                  <button
                    type="button"
                    class="config-btn"
                    style="padding: 2px 8px; font-size: 0.70rem; color: #fca5a5; border-color: rgba(239, 68, 68, 0.3);"
                    title="Unload it to free up memory"
                    @click=${async () => {
                      soundFX.playClick();
                      try {
                        const res = await fetch('/api/models/unload', {
                          method: 'POST',
                          headers: { 'Content-Type': 'application/json' },
                          body: JSON.stringify({ model: m.name })
                        });
                        const data = await res.json().catch(() => ({}));
                        if (res.ok && data.success) {
                          host.runningModels = (host.runningModels || []).filter((r: string) => r !== m.name);
                        } else {
                          host.modelSwitchNotice = data.error || `Could not unload ${m.name}.`;
                        }
                      } catch (err) {
                        host.modelSwitchNotice = `Could not unload ${m.name} — the server did not answer.`;
                      }
                      host.requestUpdate();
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
                      // Same checked switch path as the quick pills
                      // and the selector (Dec 27, 2026) — no optimistic
                      // UI, failures surface as a plain notice.
                      if (typeof host.quickSwitchModel === 'function') {
                        void host.quickSwitchModel(m.name);
                      }
                      soundFX.playCommandAcknowledge();
                      host.requestUpdate();
                    }}>
                    Use this one
                  </button>
                ` : ''}
              </div>
            </div>
          `;
        })}
      </div>
    </div>

    <!-- Section: Where Your Models Live (Dec 27, 2026) -->
    <div class="form-section" id="model-location-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">📁</span> Where Your Models Live
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Storage</span>
      </div>

      <p class="setting-desc" style="margin-top: 0;">
        Models are big — a few of them can fill a small drive. If your main drive is tight, point this at a folder on another drive and everything you download lands there.
      </p>

      ${loc ? html`
        <div style="background: rgba(255, 255, 255, 0.03); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 8px; padding: 10px 12px;">
          <div style="font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.8px; color: var(--glow-color, #00aaff); font-weight: 700;">Right now, your models live in</div>
          <div style="font-family: 'JetBrains Mono', monospace; font-size: 0.85rem; color: #ffffff; margin-top: 3px; word-break: break-all;">${loc.dir}</div>
          <div style="font-size: 0.78rem; color: #cbd5e1; margin-top: 4px;">
            ${locSourceLabel}
            ${loc.exists ? html` · <b>${formatFolderSize(loc.totalBytes)}</b> of models on disk${loc.visibleModels !== null && loc.visibleModels !== undefined ? html` · ${loc.visibleModels} model${loc.visibleModels === 1 ? '' : 's'} in the picker` : ''}` : html` · folder is empty right now`}
            ${loc.ollamaRunning ? '' : html` · The model engine (Ollama) isn't running right now`}
          </div>
        </div>
      ` : html`
        <p class="setting-desc">Loading your model folder…</p>
      `}

      <div class="form-field" style="margin-top: 12px;">
        <label for="model-location-input">Model folder</label>
        <span class="setting-desc">Type the full path of the folder you want your models stored in — for example a folder on your bigger drive.</span>
        <div style="display: flex; gap: 6px; flex-wrap: wrap;">
          <input
            id="model-location-input"
            type="text"
            style="flex: 1; min-width: 240px;"
            placeholder="D:\\LuminModels"
            .value=${host.modelLocationDirInput || ''}
            ?disabled=${locBusy}
            @input=${(e: Event) => {
              host.modelLocationDirInput = (e.target as HTMLInputElement).value;
              host.requestUpdate();
            }} />
          <button
            type="button"
            class="config-btn"
            id="btn-apply-model-location"
            ?disabled=${locBusy || !locChanged}
            @click=${() => {
              soundFX.playClick();
              if (typeof host.applyModelFolder === 'function') void host.applyModelFolder();
            }}>
            Use This Folder
          </button>
          <button
            type="button"
            class="config-btn"
            id="btn-move-model-location"
            style="background: var(--glow-color-faded, rgba(0, 170, 255, 0.2)); border-color: var(--glow-color, #00aaff); color: #ffffff;"
            ?disabled=${locBusy || !locChanged}
            @click=${() => {
              soundFX.playClick();
              if (typeof host.moveModelsToFolder === 'function') void host.moveModelsToFolder();
            }}>
            Move My Models There Too
          </button>
        </div>
      </div>

      ${locChanged && locHasModels && !locMoveRunning ? html`
        <p style="font-size: 0.8rem; color: #fde68a; margin: 8px 0 0;">
          Heads up: your models (${formatFolderSize(loc.totalBytes)}) live in the old folder. If you switch with "Use This Folder" only, they won't show in the picker — they're still safe on disk, just not where Ollama is looking. "Move My Models There Too" brings them along.
        </p>
      ` : ''}

      ${locMoveRunning ? html`
        <div style="margin-top: 10px;">
          <div style="font-size: 0.8rem; color: #e2e8f0;">${locMoveJob.message || 'Moving your models…'}</div>
          <div style="height: 8px; background: rgba(255, 255, 255, 0.08); border-radius: 4px; margin-top: 6px; overflow: hidden;">
            <div style="height: 100%; width: ${locMovePercent}%; background: var(--glow-color, #00aaff); border-radius: 4px; transition: width 0.4s ease;"></div>
          </div>
          <div style="font-size: 0.72rem; color: #94a3b8; margin-top: 4px;">${locMovePercent}% — don't close Lumin while this runs.</div>
        </div>
      ` : ''}

      ${host.modelLocationNotice ? html`
        <p style="font-size: 0.8rem; color: #fde68a; margin: 8px 0 0;">${host.modelLocationNotice}</p>
      ` : ''}

      <p class="setting-desc" style="margin-bottom: 0;">
        New brains you download land in the new folder on their own — nothing else to set up.
      </p>
    </div>

    <!-- Section 2 (removed Dec 16, 2026): the "LLM CLI Command &
         Execution Pipeline" template field was dead — nothing in the
         runtime ever read it (models run through the Ollama API, not
         a shell template), and it did not persist. A settings audit
         removed the control rather than leave a lying setting. -->

  `;
}

/**
 * "You" block — rendered under Settings → About You (moved out of
 * the Models tab in the plain-language settings pass; same controls,
 * same ids, same localStorage keys).
 */
export function renderUserProfileBlock(host: any): TemplateResult {
  return html`
    <!-- Section 3: User Identity & Profile -->
    <div class="form-section" id="user-profile-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">👤</span> You
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">How Lumin knows you</span>
      </div>

      <div class="form-grid-2">
        <div class="form-field">
          <label for="user-name-input">Your name</label>
          <span class="setting-desc">The name Lumin calls you.</span>
          <input
            id="user-name-input"
            type="text"
            placeholder="User"
            .value=${host.userName || 'User'}
            @input=${(e: Event) => {
              host.userName = (e.target as HTMLInputElement).value;
              localStorage.setItem('project_lumin_user_name', host.userName);
              // Bridge to the agent (Dec 27, 2026 re-audit): the
              // name also goes through /api/config, which syncs it
              // into the USER.md profile the agent reads — a
              // localStorage-only name never reached the agent.
              if (typeof (host as any).saveUserName === 'function') {
                (host as any).saveUserName(host.userName);
              }
            }} />
        </div>

        <div class="form-field">
          <label id="user-avatar-label">Your picture</label>
          <span class="setting-desc">Pick a picture or upload your own.</span>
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

  `;
}

/**
 * "Lumin's look" block — rendered under Settings → About You.
 */
export function renderAssistantPersonaBlock(host: any): TemplateResult {
  // The About You tab renders this block without going through the
  // Models tab, so make sure the saved name is loaded here too.
  if (!host.assistantSettingsLoaded && !host.assistantSettingsLoading && typeof host.loadAssistantSettings === 'function') {
    host.loadAssistantSettings();
  }

  return html`
    <!-- Section 4: Assistant Persona & Avatar -->
    <div class="form-section" id="assistant-persona-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">✨</span> Lumin's look
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">The AI's name & picture</span>
      </div>

      <div class="form-grid-2">
        <div class="form-field">
          <label for="system-name-input">Lumin's name</label>
          <span class="setting-desc">The same name as the one in About You — one name, everywhere. Renaming in chat updates it here too.</span>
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
          <label id="assistant-avatar-label">Lumin's picture</label>
          <span class="setting-desc">The picture on the AI's messages and next to the 3D shape.</span>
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
