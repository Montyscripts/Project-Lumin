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
 * Three providers are wired, each with its OWN API key and model:
 * Google Gemini (free tier — the default), OpenAI (ChatGPT) and
 * Anthropic (Claude). Keys live in agent_config.json -> mcp_api_keys
 * under per-provider slots (cloud_brain / cloud_openai /
 * cloud_anthropic) and are saved with POST /api/connectors/set-key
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
];

const KEY_LINKS: { [id: string]: { url: string; text: string } } = {
  gemini: { url: 'https://aistudio.google.com/apikey', text: 'aistudio.google.com/apikey' },
  openai: { url: 'https://platform.openai.com/api-keys', text: 'platform.openai.com/api-keys' },
  anthropic: { url: 'https://console.anthropic.com/settings/keys', text: 'console.anthropic.com/settings/keys' },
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
    ? (anyKey ? 'Cloud Brain: ON' : 'ON — needs a key')
    : 'Local only';

  const modelFor = (p: { id: string; defaultModel: string }): string => {
    const fromProviders = providers[p.id]?.model;
    const fromCfg = (cfg.models || {})[p.id];
    const legacy = p.id === (cfg.provider || 'gemini') ? cfg.model : '';
    return fromProviders || fromCfg || legacy || p.defaultModel;
  };

  // Assistant identity (Dec 17, 2026): the assistant's name + saved
  // profiles, stored in agent_config.json (assistant_name /
  // assistant_profiles) and loaded/saved via the host's
  // loadAssistantSettings / saveAssistantName / *AssistantProfile
  // methods — the same /api/config save pattern as the cloud brain
  // settings below. The agent re-reads the name every turn, so a save
  // applies live; the title and chat labels update immediately.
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
    <!-- Header Banner -->
    <div class="settings-tab-banner" id="cloud-brain-settings-banner">
      <div class="settings-tab-banner-info">
        <h3>
          <span class="section-icon">☁️</span> Cloud Brain
        </h3>
        <p>
          Local by default, frontier when you're online. Pick your AI — Gemini, ChatGPT or Claude — paste that
          provider's key once, and Lumin uses it for the hard questions (or lock the chat to it in the top-left
          model selector). Casual chat stays local, and offline the local model answers and says so.
        </p>
      </div>
      <div class="settings-header-badge">${badge}</div>
    </div>

    <!-- Section 0: Assistant identity — name + saved profiles -->
    <div class="form-section" id="assistant-identity-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">✨</span> Assistant name &amp; profiles
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">The project stays Lumin — the assistant's name is yours</span>
      </div>
      <label style="display: flex; align-items: center; gap: 10px; font-size: 0.9rem; flex-wrap: wrap;">
        <span>Assistant name</span>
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
        The name shows up in the top-left title, on the assistant's chat messages, in its answers and its
        prompts — and you can also rename it from chat ("call yourself …"). Clear the field and save to go
        back to the default. Changes apply on the next message, no restart needed.
      </p>
      <div class="assistant-profile-row" style="display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-top: 12px;">
        <button
          type="button"
          class="action-btn"
          @click=${saveProfile}
          style="padding: 6px 12px; border-radius: 8px; cursor: pointer;"
        >Save current as profile</button>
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
          : html`<span style="font-size: 0.82rem; color: var(--text-secondary, #94a3b8);">No saved profiles yet — a profile remembers the name and personality (IDENTITY.md) together.</span>`}
      </div>
      ${nameStatus
        ? html`<p style="font-size: 0.82rem; margin: 8px 0 0;">${nameStatus}</p>`
        : ''}
    </div>

    <!-- Section 1: On / off -->
    <div class="form-section" id="cloud-brain-toggle-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">🔌</span> Use the cloud brain when online
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Off by default — you turn it on deliberately</span>
      </div>
      <label style="display: flex; align-items: center; gap: 10px; font-size: 0.9rem; cursor: pointer;">
        <input type="checkbox" .checked=${!!cfg.enabled} @change=${(e: Event) => toggle(e, (e.currentTarget as HTMLInputElement).checked)} />
        <span>Route hard questions to the cloud brain when the machine is online</span>
      </label>
      <p style="font-size: 0.82rem; color: var(--text-secondary, #94a3b8); margin: 8px 0 0;">
        When it's off, or when you're offline, or when the cloud call fails, the local model answers — and says so
        plainly. Answers from the cloud brain are labelled in chat, so you can always tell which brain replied.
        Locking a provider in the top-left model selector turns the cloud brain on for that provider automatically.
      </p>
      <div style="display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-top: 12px;">
        <label style="font-size: 0.85rem;">
          Default provider (for unlocked hard questions)
          <select
            style="margin-left: 6px; padding: 6px 8px; border-radius: 6px; background: var(--bg-secondary, #1e293b); color: inherit; border: 1px solid rgba(255,255,255,0.15);"
            .value=${cfg.provider || 'gemini'}
            @change=${setProvider}>
            <option value="gemini">Gemini (free tier)</option>
            <option value="openai">ChatGPT (OpenAI)</option>
            <option value="anthropic">Claude (Anthropic)</option>
          </select>
        </label>
      </div>
    </div>

    <!-- Section 2: One key + model per provider -->
    <div class="form-section" id="cloud-brain-provider-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">🧠</span> Your AI providers
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Each provider has its own key and model</span>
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
                placeholder="Paste your ${p.label} API key here"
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
        Gemini's default model <b>gemini-3.8-flash</b> is Google's named model for new projects (the 2.5 models were
        deprecated Dec 1, 2026 — don't switch back to a 2.x name). Gemini's free tier is rate-limited (a few requests
        a minute, a daily cap — your exact limits show in AI Studio); if it ever says the limit is hit, wait a bit —
        the local model still works meanwhile.
      </p>
    </div>
  `;
}
