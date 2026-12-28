import { html, TemplateResult } from 'lit';
import { soundFX } from '../../sound-effects';

/**
 * Cloud Brain settings tab (Dec 16, 2026).
 *
 * Lumin is local/offline by design, but when the user is online the
 * hard questions (deep conversation, research, complex reasoning) can
 * go to a frontier cloud model instead of the local 8B — it can
 * actually teach, not just give okay answers.
 *
 * Four providers are wired, each with its OWN API key and model:
 * Google Gemini (free tier — the default), OpenAI (ChatGPT),
 * Anthropic (Claude) and DeepSeek. Keys live in agent_config.json ->
 * mcp_api_keys under per-provider slots (cloud_brain / cloud_openai /
 * cloud_anthropic / cloud_deepseek) and are saved with POST /api/connectors/set-key
 * ({provider} names the slot). A key is never rendered back — the UI
 * only ever shows "key saved" or "no key saved" per provider.
 *
 * The user can also lock the chat to one provider from the top-left
 * model selector; the "default provider" here is what unlocked deep
 * questions use. Casual chat stays local; code, files, documents and
 * images stay local (the cloud model cannot touch them). Offline, or
 * on any cloud failure, the local model answers and says so plainly.
 *
 * Settings come from GET /api/config (the `cloud_brain` object:
 * enabled / provider / model / models) and GET /api/models (the
 * `cloudBrain.providers` map: per-provider key-saved + model). Data is
 * cached on the host as `cloudBrainConfig` / `cloudBrainProviders`
 * and loaded via `host.loadCloudBrainSettings()`.
 */

const PROVIDERS: Array<{
  id: string;
  label: string;
  org: string;
  defaultModel: string;
  keyBlurb: TemplateResult | string;
}> = [
  {
    id: 'gemini',
    label: 'Gemini',
    org: 'Google',
    defaultModel: 'gemini-3.8-flash',
    keyBlurb: 'Free from Google AI Studio — no credit card, no payment.',
  },
  {
    id: 'openai',
    label: 'ChatGPT',
    org: 'OpenAI',
    defaultModel: 'gpt-6.2-sol',
    keyBlurb: 'From your OpenAI account — usage is billed by OpenAI.',
  },
  {
    id: 'anthropic',
    label: 'Claude',
    org: 'Anthropic',
    defaultModel: 'claude-sonnet-5-5',
    keyBlurb: 'From your Anthropic account — usage is billed by Anthropic.',
  },
  {
    id: 'deepseek',
    label: 'DeepSeek',
    org: 'DeepSeek',
    defaultModel: 'deepseek-chat',
    keyBlurb: 'From your DeepSeek account — usage is billed by DeepSeek.',
  },
];

const KEY_LINKS: { [id: string]: { url: string; text: string } } = {
  gemini: { url: 'https://aistudio.google.com/apikey', text: 'aistudio.google.com/apikey' },
  openai: { url: 'https://platform.openai.com/api-keys', text: 'platform.openai.com/api-keys' },
  anthropic: { url: 'https://console.anthropic.com/settings/keys', text: 'console.anthropic.com/settings/keys' },
  deepseek: { url: 'https://platform.deepseek.com/api_keys', text: 'platform.deepseek.com/api_keys' },
};

export function renderCloudBrainSettingsSection(host: any): TemplateResult {
  const cfg = host.cloudBrainConfig || { enabled: false, provider: 'gemini', model: 'gemini-3.8-flash', models: {} };
  if (!host.cloudBrainConfig && !host.cloudBrainLoading && typeof host.loadCloudBrainSettings === 'function') {
    host.loadCloudBrainSettings();
  }
  const providers: any = host.cloudBrainProviders || {};
  const keyStatus = host.cloudBrainKeyStatus || '';
  const saving = !!host.cloudBrainSaving;
  const anyKey = PROVIDERS.some((p) => providers[p.id]?.configured);

  const toggle = (e: Event, val: boolean) => {
    soundFX.playClick();
    if (typeof host.saveCloudBrainConfig === 'function') host.saveCloudBrainConfig({ enabled: val });
  };

  const setProvider = (e: Event) => {
    const sel = e.currentTarget as HTMLSelectElement;
    soundFX.playClick();
    if (typeof host.saveCloudBrainConfig === 'function') host.saveCloudBrainConfig({ provider: sel.value });
  };

  const setModel = (provider: string) => (e: Event) => {
    const input = e.currentTarget as HTMLInputElement;
    const val = input.value.trim();
    if (!val) return;
    soundFX.playClick();
    const models = { ...(cfg.models || {}), [provider]: val };
    if (typeof host.saveCloudBrainConfig === 'function') {
      host.saveCloudBrainConfig(provider === (cfg.provider || 'gemini')
        ? { models, model: val }
        : { models });
    }
  };

  const saveKey = (provider: string) => (e: Event) => {
    const btn = e.currentTarget as HTMLButtonElement;
    const input = btn.closest('div')?.parentElement?.querySelector('input[type="password"]') as HTMLInputElement | null
      || btn.closest('div')?.querySelector('input[type="password"]') as HTMLInputElement | null;
    const key = (input?.value || '').trim();
    if (!key) return;
    soundFX.playClick();
    if (typeof host.saveCloudBrainKey === 'function') {
      host.saveCloudBrainKey(key, provider);
      if (input) input.value = '';
    }
  };

  const badge = cfg.enabled
    ? (anyKey ? 'Online brains: ON' : 'ON — needs a key')
    : 'This computer only';

  const modelFor = (p: { id: string; defaultModel: string }): string => {
    const fromProviders = providers[p.id]?.model;
    const fromCfg = (cfg.models || {})[p.id];
    const legacy = p.id === (cfg.provider || 'gemini') ? cfg.model : '';
    return fromProviders || fromCfg || legacy || p.defaultModel;
  };

  return html`
    <!-- Header Banner -->
    <div class="settings-tab-banner" id="cloud-brain-settings-banner">
      <div class="settings-tab-banner-info">
        <h3>
          <span class="section-icon">☁️</span> Online brains
        </h3>
        <p>
          Lumin thinks on this computer by default. When you're online, the hardest questions can go to a big
          online brain instead — Gemini, ChatGPT, Claude or DeepSeek. Paste a key once and it's ready.
          Everyday chat stays on this computer, and offline the local brain answers and says so.
        </p>
      </div>
      <div class="settings-header-badge">${badge}</div>
    </div>

    <!-- Section 1: On / off -->
    <div class="form-section" id="cloud-brain-toggle-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">🔌</span> Use online brains when I'm online
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Off until you turn it on</span>
      </div>
      <label style="display: flex; align-items: center; gap: 10px; font-size: 0.9rem; cursor: pointer;">
        <input type="checkbox" .checked=${!!cfg.enabled} @change=${(e: Event) => toggle(e, (e.currentTarget as HTMLInputElement).checked)} />
        <span>Send hard questions to an online brain when this computer is online</span>
      </label>
      <p style="font-size: 0.82rem; color: var(--text-secondary, #94a3b8); margin: 8px 0 0;">
        When it's off, or when you're offline, or when the online brain doesn't answer, the brain on this
        computer answers instead — and tells you. Online answers are labelled in chat, so you always know
        who replied. Picking an online brain in the model list at the top turns this on for that brain by itself.
      </p>
      <div style="display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-top: 12px;">
        <label style="font-size: 0.85rem;">
          Usual online brain (for hard questions)
          <select
            style="margin-left: 6px; padding: 6px 8px; border-radius: 6px; background: var(--bg-secondary, #1e293b); color: inherit; border: 1px solid rgba(255,255,255,0.15);"
            .value=${cfg.provider || 'gemini'}
            @change=${setProvider}>
            <option value="gemini">Gemini (free tier)</option>
            <option value="openai">ChatGPT (OpenAI)</option>
            <option value="anthropic">Claude (Anthropic)</option>
            <option value="deepseek">DeepSeek</option>
          </select>
        </label>
      </div>
    </div>

    <!-- Section 2: One key + model per provider -->
    <div class="form-section" id="cloud-brain-provider-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">🧠</span> Your online brains
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Each one has its own key</span>
      </div>
      ${PROVIDERS.map((p) => {
        const info = providers[p.id];
        const configured = info?.configured;
        const link = KEY_LINKS[p.id];
        return html`
          <div style="border: 1px solid rgba(255,255,255,0.12); border-radius: 10px; padding: 12px 14px; margin-bottom: 12px;">
            <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
              <b style="font-size: 0.95rem;">${p.label}</b>
              <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8);">${p.org}</span>
              <span style="margin-left: auto; font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">
                ${configured === true ? 'Key saved ✓' : configured === false ? 'No key saved' : 'Checking…'}
              </span>
            </div>
            <p style="font-size: 0.82rem; color: var(--text-secondary, #94a3b8); margin: 8px 0;">
              ${p.keyBlurb} Get one at
              <a href="${link.url}" target="_blank" rel="noopener" style="color: #38bdf8;">${link.text}</a>,
              then paste it below. The key is stored only on this computer, never shown back, and only ever sent to ${p.org}.
            </p>
            <div style="display: flex; gap: 8px; flex-wrap: wrap; align-items: center;">
              <input
                type="password"
                placeholder="Paste your ${p.label} key here"
                autocomplete="off"
                style="flex: 1; min-width: 220px; padding: 8px 10px; border-radius: 6px; background: var(--bg-secondary, #1e293b); color: inherit; border: 1px solid rgba(255,255,255,0.15);" />
              <button
                type="button"
                class="config-btn"
                style="height: 34px; padding: 0 14px; font-size: 0.82rem;"
                ?disabled=${saving}
                @click=${saveKey(p.id)}>
                ${saving ? 'Saving…' : 'Save key'}
              </button>
              <label style="font-size: 0.85rem;">
                Model
                <input
                  type="text"
                  style="margin-left: 6px; padding: 6px 8px; border-radius: 6px; background: var(--bg-secondary, #1e293b); color: inherit; border: 1px solid rgba(255,255,255,0.15); width: 170px;"
                  .value=${modelFor(p)}
                  placeholder="${p.defaultModel}"
                  @change=${setModel(p.id)} />
              </label>
            </div>
          </div>
        `;
      })}
      ${keyStatus
        ? html`<p style="font-size: 0.82rem; margin: 4px 0 0; color: ${keyStatus.startsWith('Saved') ? '#4ade80' : '#fca5a5'};">${keyStatus}</p>`
        : ''}
      <p style="font-size: 0.82rem; color: var(--text-secondary, #94a3b8); margin: 8px 0 0;">
        Gemini's starter model, <b>gemini-3.8-flash</b>, is Google's current one (the older 2.x names
        stopped working Dec 1, 2026). The free tier has limits — a few questions a minute and a daily cap.
        If it ever says the limit is hit, wait a bit — the brain on this computer still works meanwhile.
      </p>
    </div>
  `;
}

/**
 * "The AI's name" block — rendered under Settings → About You (moved out
 * of the Cloud Brain tab in the plain-language settings pass; same
 * controls, same save flow).
 */
export function renderAssistantNameBlock(host: any): TemplateResult {
  // Assistant identity (Dec 17, 2026): the assistant's name + saved
  // profiles, stored in agent_config.json (assistant_name /
  // assistant_profiles) and loaded/saved via the host's
  // loadAssistantSettings / saveAssistantName / *AssistantProfile
  // methods. Rendered under Settings → About You since the
  // plain-language pass (the name lives with the other identity
  // controls, not with the cloud keys).
  if (!host.assistantSettingsLoaded && !host.assistantSettingsLoading && typeof host.loadAssistantSettings === 'function') {
    host.loadAssistantSettings();
  }
  const assistantName: string = host.assistantName || '';
  const displayName: string = host.assistantDisplayName || assistantName || 'LUMIN';
  const profiles: Record<string, any> = host.assistantProfiles || {};
  const profileNames = Object.keys(profiles).sort();
  const nameStatus: string = host.assistantNameStatus || '';

  const saveName = (e: Event) => {
    const input = e.currentTarget as HTMLInputElement;
    soundFX.playClick();
    if (typeof host.saveAssistantName === 'function') host.saveAssistantName(input.value);
  };

  const selectedProfile = (btn: HTMLElement): string => {
    const sel = btn.closest('.assistant-profile-row')?.querySelector('select') as HTMLSelectElement | null;
    return sel?.value || '';
  };

  const applyProfile = (e: Event) => {
    const name = selectedProfile(e.currentTarget as HTMLElement);
    if (!name) return;
    soundFX.playClick();
    if (typeof host.applyAssistantProfile === 'function') host.applyAssistantProfile(name);
  };

  const deleteProfile = (e: Event) => {
    const name = selectedProfile(e.currentTarget as HTMLElement);
    if (!name) return;
    soundFX.playClick();
    if (typeof host.deleteAssistantProfile === 'function') host.deleteAssistantProfile(name);
  };

  const saveProfile = () => {
    soundFX.playClick();
    if (typeof host.saveAssistantProfile === 'function') host.saveAssistantProfile();
  };

  return html`
    <!-- Section 0: Assistant identity — name + saved profiles -->
    <div class="form-section" id="assistant-identity-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">✨</span> The AI's name
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">You can call it anything</span>
      </div>
      <label style="display: flex; align-items: center; gap: 10px; font-size: 0.9rem; flex-wrap: wrap;">
        <span>AI's name</span>
        <input
          type="text"
          maxlength="40"
          placeholder="LUMIN"
          .value=${assistantName}
          @change=${saveName}
          style="padding: 6px 8px; border-radius: 6px; background: var(--bg-secondary, #1e293b); color: inherit; border: 1px solid rgba(255,255,255,0.15); min-width: 180px;"
        />
        <span style="font-size: 0.82rem; color: var(--text-secondary, #94a3b8);">currently: <b>${displayName}</b></span>
      </label>
      <p style="font-size: 0.82rem; color: var(--text-secondary, #94a3b8); margin: 8px 0 0;">
        This name shows at the top of the screen and on the AI's messages. You can also rename the AI by
        chatting — just say "call yourself …". Clear the box to go back to the starter name.
        Changes take effect on your next message.
      </p>
      <div class="assistant-profile-row" style="display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-top: 12px;">
        <button
          type="button"
          class="action-btn"
          @click=${saveProfile}
          style="padding: 6px 12px; border-radius: 8px; cursor: pointer;"
        >Save this name as a profile</button>
        ${profileNames.length
          ? html`
            <select
              style="padding: 6px 8px; border-radius: 6px; background: var(--bg-secondary, #1e293b); color: inherit; border: 1px solid rgba(255,255,255,0.15);"
            >
              ${profileNames.map((n) => html`<option value=${n}>${n}</option>`)}
            </select>
            <button type="button" class="action-btn" @click=${applyProfile} style="padding: 6px 12px; border-radius: 8px; cursor: pointer;">Apply</button>
            <button type="button" class="action-btn" @click=${deleteProfile} style="padding: 6px 12px; border-radius: 8px; cursor: pointer;">Delete</button>
          `
          : html`<span style="font-size: 0.82rem; color: var(--text-secondary, #94a3b8);">No saved profiles yet — a profile saves a name and a personality together, so you can swap between them.</span>`}
      </div>
      ${nameStatus
        ? html`<p style="font-size: 0.82rem; margin: 8px 0 0;">${nameStatus}</p>`
        : ''}
    </div>

  `;
}
