import { html, TemplateResult } from 'lit';
import { soundFX } from '../../sound-effects';

export function renderVoiceSettingsSection(host: any): TemplateResult {
  const audioInputDevices = (host.audioDevices || []).filter(
    (d: MediaDeviceInfo) => d.kind === 'audioinput'
  );

  const hasNamedDevices = audioInputDevices.some((d: MediaDeviceInfo) => !!d.label);
  const loopbackDevices = audioInputDevices.filter((d: MediaDeviceInfo) => {
    const label = (d.label || '').toLowerCase();
    return (
      label.includes('stereo mix') ||
      label.includes('what u hear') ||
      label.includes('cable') ||
      label.includes('loopback') ||
      label.includes('vb-audio') ||
      label.includes('blackhole') ||
      label.includes('soundflower') ||
      label.includes('virtual') ||
      label.includes('line in') ||
      label.includes('wave out')
    );
  });

  return html`
    <!-- Header Banner -->
    <div class="settings-tab-banner" id="voice-settings-banner">
      <div class="settings-tab-banner-info">
        <h3>
          <span class="section-icon">🎙️</span> Voice & Talking
        </h3>
        <p>
          Your microphone, the words that wake Lumin up, and the voice it talks back with.
        </p>
      </div>
      <div class="settings-header-badge">
        <span style="display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: ${host.isContinuousActive ? '#00e676' : 'var(--glow-color, #00aaff)'}; box-shadow: 0 0 8px ${host.isContinuousActive ? '#00e676' : 'var(--glow-color, #00aaff)'};"></span>
        ${host.isContinuousActive ? 'Listening now' : 'Ready when you are'}
      </div>
    </div>

    <!-- Section 1: Audio Input & Hardware Capture -->
    <div class="form-section" id="audio-hardware-section">
      <div class="form-section-header" style="display: flex; justify-content: space-between; align-items: center;">
        <h4 class="form-section-title" style="margin: 0;">
          <span class="section-icon">🎧</span> Your microphone
        </h4>
        <div style="display: flex; align-items: center; gap: 10px;">
          <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">
            ${audioInputDevices.length} microphone(s) found
          </span>
          <button
            type="button"
            class="config-btn"
            id="btn-refresh-audio-devices"
            @click=${() => host.requestMicrophonePermissionAndEnumerate(true)}
            title="Look for microphones again"
            style="display: flex; align-items: center; gap: 4px; padding: 4px 10px; font-size: 0.75rem;">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M23 4v6h-6"></path>
              <path d="M1 20v-6h6"></path>
              <path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path>
            </svg>
            Look again
          </button>
        </div>
      </div>

      <!-- Permission Guidance Notice (if no devices labeled or permission not yet active) -->
      ${(!hasNamedDevices || host.micPermissionState === 'denied' || audioInputDevices.length === 0) ? html`
        <div style="margin-bottom: 12px; padding: 12px 16px; background: rgba(255, 170, 0, 0.08); border: 1px solid rgba(255, 170, 0, 0.25); border-radius: 8px; display: flex; flex-direction: column; gap: 8px;">
          <div style="display: flex; align-items: center; gap: 8px; font-size: 0.82rem; color: #ffb84d; font-weight: 600;">
            <span>⚠️</span>
            <span>
              ${host.micPermissionState === 'denied'
                ? 'Your browser is blocking the microphone.'
                : 'Lumin needs your OK before it can see your microphones.'}
            </span>
          </div>
          <p style="margin: 0; font-size: 0.76rem; color: var(--text-secondary, #cbd5e1); line-height: 1.45;">
            ${host.micPermissionState === 'denied'
              ? 'Click the lock icon in your browser address bar, allow the microphone, then click the button below.'
              : 'Browsers hide microphone names until you say OK once. Click below and your microphones will show up.'}
          </p>
          <button
            type="button"
            id="btn-request-microphone-permission"
            @click=${() => host.requestMicrophonePermissionAndEnumerate(true)}
            style="align-self: flex-start; margin-top: 2px; padding: 6px 14px; font-size: 0.78rem; font-weight: 600; background: var(--glow-color, #00aaff); color: #050b14; border: none; border-radius: 6px; cursor: pointer; display: flex; align-items: center; gap: 6px; transition: all 0.2s;">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"></path>
              <path d="M19 10v2a7 7 0 0 1-14 0v-2"></path>
              <line x1="12" y1="19" x2="12" y2="23"></line>
              <line x1="8" y1="23" x2="16" y2="23"></line>
            </svg>
            ${host.isRequestingMicPermission ? 'Looking…' : 'Allow microphone & find devices'}
          </button>
        </div>
      ` : ''}

      <div class="form-grid">
        <div class="form-field-toggle">
          <div style="display: flex; flex-direction: column; gap: 3px; flex: 1;">
            <label for="enable-mic-toggle">Use my microphone</label>
            <span class="setting-desc">Lets Lumin hear you, so you can talk instead of type.</span>
          </div>
          <input
            id="enable-mic-toggle"
            type="checkbox"
            role="switch"
            .checked=${host.enableMicrophone}
            @change=${(e: Event) => {
              host.enableMicrophone = (e.target as HTMLInputElement).checked;
              soundFX.playToggle();
              if (host.enableMicrophone) {
                host.requestMicrophonePermissionAndEnumerate(false);
              }
              host.requestUpdate();
            }} />
        </div>

        ${host.enableMicrophone ? html`
          <div class="form-field" style="margin: 0 0 4px 8px; padding: 14px 18px; background: rgba(0, 170, 255, 0.04); border-radius: 10px; border-left: 3px solid var(--glow-color, #00aaff); border-top: 1px solid rgba(255, 255, 255, 0.06); border-right: 1px solid rgba(255, 255, 255, 0.06); border-bottom: 1px solid rgba(255, 255, 255, 0.06);">
            <label for="mic-device-select" style="margin-bottom: 2px;">Which microphone</label>
            <span class="setting-desc">Pick the mic you want Lumin to listen to.</span>
            <select
              id="mic-device-select"
              .value=${host.selectedMicAudioDeviceId}
              @change=${(e: Event) => {
                const val = (e.target as HTMLSelectElement).value;
                host.selectedMicAudioDeviceId = val;
                localStorage.setItem('project_lumin_selected_mic_device', val);
                soundFX.playClick();
                // If microphone stream is actively running, restart it to switch hardware seamlessly
                if (host.mediaStream) {
                  host.initMicrophoneAndListeners();
                }
                host.requestUpdate();
              }}>
              <option value="" ?selected=${!host.selectedMicAudioDeviceId || host.selectedMicAudioDeviceId === 'default'}>Computer's default microphone</option>
              ${audioInputDevices.map((d: MediaDeviceInfo, idx: number) => html`
                <option value=${d.deviceId} ?selected=${host.selectedMicAudioDeviceId === d.deviceId}>
                  ${d.label || `Microphone ${idx + 1}`}
                </option>
              `)}
            </select>
          </div>
        ` : ''}

        <div class="form-field-toggle">
          <div style="display: flex; flex-direction: column; gap: 3px; flex: 1;">
            <label for="enable-desktop-audio-toggle">Let the 3D shape dance to my computer's sounds</label>
            <span class="setting-desc">Uses music and videos playing on this computer to move the 3D shape — no talking needed.</span>
          </div>
          <input
            id="enable-desktop-audio-toggle"
            type="checkbox"
            role="switch"
            .checked=${host.enableDesktopAudio}
            @change=${(e: Event) => {
              host.enableDesktopAudio = (e.target as HTMLInputElement).checked;
              soundFX.playToggle();
              if (host.enableDesktopAudio && host.selectedDesktopAudioDeviceId && host.selectedDesktopAudioDeviceId !== 'screen-share') {
                host.startDesktopDeviceAudio();
              } else if (!host.enableDesktopAudio) {
                host.stopDesktopDeviceAudio();
              }
              host.requestUpdate();
            }} />
        </div>

        ${host.enableDesktopAudio ? html`
          <div class="form-field" style="margin: 0 0 4px 8px; padding: 14px 18px; background: rgba(0, 170, 255, 0.04); border-radius: 10px; border-left: 3px solid var(--glow-color, #00aaff); border-top: 1px solid rgba(255, 255, 255, 0.06); border-right: 1px solid rgba(255, 255, 255, 0.06); border-bottom: 1px solid rgba(255, 255, 255, 0.06); display: flex; flex-direction: column; gap: 10px;">
            <div>
              <label for="desktop-audio-device-select" style="margin-bottom: 2px;">Where the sound comes from</label>
              <span class="setting-desc">Pick a loopback device if you have one, or share a browser tab's sound — browsers won't let Lumin listen to the whole computer on its own.</span>
            </div>

            <div style="display: grid; grid-template-columns: 1fr; gap: 8px;">
              <select
                id="desktop-audio-device-select"
                .value=${host.selectedDesktopAudioDeviceId}
                @change=${(e: Event) => {
                  const val = (e.target as HTMLSelectElement).value;
                  host.selectedDesktopAudioDeviceId = val;
                  localStorage.setItem('project_lumin_selected_desktop_device', val);
                  soundFX.playClick();
                  if (val && val !== 'screen-share') {
                    host.stopDesktopDeviceAudio();
                    host.startDesktopDeviceAudio();
                  } else {
                    host.stopDesktopDeviceAudio();
                  }
                  host.requestUpdate();
                }}>
                <option value="" ?selected=${!host.selectedDesktopAudioDeviceId}>Pick a sound source…</option>
                <option value="screen-share" ?selected=${host.selectedDesktopAudioDeviceId === 'screen-share'}>Share a tab or screen's sound (easiest)</option>
                ${loopbackDevices.length > 0 ? html`
                  <optgroup label="Loopback devices found">
                    ${loopbackDevices.map((d: MediaDeviceInfo) => html`
                      <option value=${d.deviceId} ?selected=${host.selectedDesktopAudioDeviceId === d.deviceId}>
                        ${d.label || 'Loopback device'}
                      </option>
                    `)}
                  </optgroup>
                ` : ''}
                ${audioInputDevices.length > 0 ? html`
                  <optgroup label="All microphones">
                    ${audioInputDevices.map((d: MediaDeviceInfo, idx: number) => html`
                      <option value=${d.deviceId} ?selected=${host.selectedDesktopAudioDeviceId === d.deviceId}>
                        ${d.label || `Microphone ${idx + 1}`}
                      </option>
                    `)}
                  </optgroup>
                ` : ''}
              </select>

              <!-- Option A: Direct Tab / Screen Audio Share Button -->
              <div style="display: flex; align-items: center; justify-content: space-between; padding: 10px 12px; background: rgba(0, 0, 0, 0.2); border-radius: 6px; border: 1px solid rgba(255, 255, 255, 0.05);">
                <div style="display: flex; flex-direction: column; gap: 2px;">
                  <strong style="font-size: 0.8rem; color: var(--text-primary, #f1f5f9);">Share a tab's sound</strong>
                  <span style="font-size: 0.74rem; color: var(--text-secondary, #94a3b8);">Share a tab (like Spotify or YouTube) and tick "Also share tab audio".</span>
                </div>
                ${host.isScreenSharingEnabled ? html`
                  <button
                    type="button"
                    id="btn-stop-screen-audio"
                    @click=${() => host.stopScreenShare()}
                    style="padding: 5px 12px; font-size: 0.76rem; font-weight: 600; background: rgba(239, 68, 68, 0.15); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.3); border-radius: 6px; cursor: pointer;">
                    ⏹️ Stop
                  </button>
                ` : html`
                  <button
                    type="button"
                    id="btn-start-screen-audio"
                    @click=${() => host.startScreenShare()}
                    style="padding: 5px 12px; font-size: 0.76rem; font-weight: 600; background: rgba(0, 170, 255, 0.15); color: var(--glow-color, #00aaff); border: 1px solid rgba(0, 170, 255, 0.3); border-radius: 6px; cursor: pointer;">
                    🖥️ Share tab sound
                  </button>
                `}
              </div>

              ${loopbackDevices.length === 0 ? html`
                <div style="font-size: 0.74rem; color: var(--text-secondary, #94a3b8); line-height: 1.4; padding: 6px 8px; background: rgba(255, 255, 255, 0.02); border-radius: 6px;">
                  💡 <strong>On Windows:</strong> to use all computer sound without sharing a tab, turn on <em>"Stereo Mix"</em> in Sound settings → Recording, then click Look again above.
                </div>
              ` : ''}
            </div>
          </div>
        ` : ''}
      </div>
    </div>

    <!-- Section 2: Hands-Free Voice Activation & Wake Words -->
    <div class="form-section" id="voice-wake-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">🗣️</span> Wake word & sleep word
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Hands-free</span>
      </div>

      <div class="form-grid-2">
        <div class="form-field">
          <label for="activate-word-input">Name you say to wake it</label>
          <span class="setting-desc">Say this word and Lumin starts listening, hands-free. The starter word is <code>"computer"</code> — change it to anything.</span>
          <input
            id="activate-word-input"
            type="text"
            placeholder="computer"
            .value=${host.activateWord || ''}
            @input=${(e: Event) => {
              host.activateWord = (e.target as HTMLInputElement).value;
            }}
            @change=${(e: Event) => {
              host.activateWord = (e.target as HTMLInputElement).value;
              localStorage.setItem('project_lumin_activate_word', host.activateWord);
              host.requestUpdate();
            }} />
        </div>

        <div class="form-field">
          <label for="sleep-word-input">Word that puts it to sleep</label>
          <span class="setting-desc">Say this and Lumin stops listening and goes quiet. The starter word is <code>"standby"</code>.</span>
          <input
            id="sleep-word-input"
            type="text"
            placeholder="standby"
            .value=${host.sleepCommandWord || ''}
            @input=${(e: Event) => {
              host.sleepCommandWord = (e.target as HTMLInputElement).value;
            }}
            @change=${(e: Event) => {
              host.sleepCommandWord = (e.target as HTMLInputElement).value;
              localStorage.setItem('project_lumin_sleep_word', host.sleepCommandWord);
              host.requestUpdate();
            }} />
        </div>
      </div>

      <div class="form-grid" style="margin-top: 4px;">
        <div class="form-field-toggle">
          <div style="display: flex; flex-direction: column; gap: 3px; flex: 1;">
            <label for="auto-launch-wake-toggle">Start working as soon as I say the wake word</label>
            <span class="setting-desc">On: the wake word also opens the workspace and gets going. Off: the wake word just starts hands-free listening.</span>
          </div>
          <input
            id="auto-launch-wake-toggle"
            type="checkbox"
            role="switch"
            .checked=${host.isAutoLaunchOnWakeWord}
            @change=${(e: Event) => host.handleAutoLaunchWakeToggle((e.target as HTMLInputElement).checked)} />
        </div>

        <div class="form-field-toggle">
          <div style="display: flex; flex-direction: column; gap: 3px; flex: 1;">
            <label for="auto-stop-sleep-toggle">Stop working when I say a sleep word</label>
            <span class="setting-desc">On: saying <code>"goodbye agent"</code>, <code>"end session"</code> or <code>"I'm done"</code> stops whatever Lumin is working on.</span>
          </div>
          <input
            id="auto-stop-sleep-toggle"
            type="checkbox"
            role="switch"
            .checked=${host.isAutoStopOnSleepWord}
            @change=${(e: Event) => host.handleAutoStopSleepToggle((e.target as HTMLInputElement).checked)} />
        </div>
      </div>
    </div>

    <!-- Section 3: Speech Synthesis (TTS) & Spoken Playback -->
    <div class="form-section" id="tts-settings-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">🔊</span> The voice that talks back
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Speaking</span>
      </div>

      <div class="form-grid">
        <div class="form-field-toggle">
          <div style="display: flex; flex-direction: column; gap: 3px; flex: 1;">
            <label for="auto-play-tts-toggle">Read answers out loud</label>
            <span class="setting-desc">
              On: Lumin reads every answer out loud. Off: answers stay as text — tap the speaker on any message to hear just that one.
            </span>
          </div>
          <input
            id="auto-play-tts-toggle"
            type="checkbox"
            role="switch"
            .checked=${host.autoPlayTTS}
            @change=${(e: Event) => host.handleAutoPlayTTSToggle((e.target as HTMLInputElement).checked)} />
        </div>

        <div class="form-grid-2" style="margin-top: 4px;">
          <div class="form-field">
            <label for="tts-mode-select">How much it says out loud</label>
            <span class="setting-desc">Pick how much of each answer gets spoken.</span>
            <select
              id="tts-mode-select"
              .value=${host.ttsMode}
              @change=${(e: Event) => {
                // Routes through host.setTtsMode (Dec 27, 2026):
                // persists locally AND through /api/config as
                // tts_mode so the agent actually gets it and it
                // survives restart — the old handler only sent a
                // chat command when the socket was already open.
                if (typeof host.setTtsMode === 'function') {
                  host.setTtsMode((e.target as HTMLSelectElement).value);
                } else {
                  host.ttsMode = (e.target as HTMLSelectElement).value as any;
                  localStorage.setItem('project_lumin_tts_mode', host.ttsMode);
                }
                host.requestUpdate();
              }}>
              <option value="full">Everything — read the whole answer</option>
              <option value="short">Just the short version — "Done."</option>
              <option value="off">Nothing — stay silent</option>
            </select>
          </div>

          <div class="form-field">
            <label for="piper-voice-select">Voice</label>
            <span class="setting-desc">The voice Lumin speaks with in this web app. Honest version: every voice here is a Microsoft cloud voice and needs the internet — the Piper-named ones too, which play as matching cloud voices in the browser. (The terminal app can use real Piper on this computer; the web app cannot.)</span>
            <select
              id="piper-voice-select"
              .value=${host.piperVoice || 'en-US-JennyNeural'}
              @change=${(e: Event) => {
                let selected = (e.target as HTMLSelectElement).value;
                if (selected.toLowerCase().startsWith('set ')) selected = selected.substring(4).trim();
                if (selected.toLowerCase() === 'set') selected = 'en-US-JennyNeural';
                soundFX.playClick();
                if (typeof (host as any).setTtsVoice === 'function') {
                  (host as any).setTtsVoice(selected);
                } else {
                  host.piperVoice = selected;
                  localStorage.setItem('project_lumin_piper_voice', selected);
                  host.requestUpdate();
                }
              }}>
              <optgroup label="🇺🇸 English (US)">
                <option value="en-US-JennyNeural">Jenny (en-US) — Warm & Conversational (Default)</option>
                <option value="en-US-GuyNeural">Guy (en-US) — Clear, Natural & Energetic</option>
                <option value="en-US-AriaNeural">Aria (en-US) — Expressive & Professional</option>
                <option value="en-US-DavisNeural">Davis (en-US) — Calm, Confident & Deep</option>
                <option value="en-US-AmberNeural">Amber (en-US) — Bright & Cheerful</option>
                <option value="en-US-AnaNeural">Ana (en-US) — Soft, Gentle & Friendly</option>
                <option value="en-US-AndrewNeural">Andrew (en-US) — Warm & Dynamic</option>
                <option value="en-US-ChristopherNeural">Christopher (en-US) — Authoritative & Narrative</option>
                <option value="en-US-EricNeural">Eric (en-US) — Casual & Relaxed</option>
                <option value="en-US-MichelleNeural">Michelle (en-US) — Polished & Engaging</option>
                <option value="en-US-RogerNeural">Roger (en-US) — News & Narrative</option>
                <option value="en-US-SteffanNeural">Steffan (en-US) — Articulate & Precise</option>
              </optgroup>
              
              <optgroup label="🇬🇧 English (United Kingdom)">
                <option value="en-GB-SoniaNeural">Sonia (en-GB) — Warm & Refined British</option>
                <option value="en-GB-RyanNeural">Ryan (en-GB) — Clear & Casual British</option>
                <option value="en-GB-LibbyNeural">Libby (en-GB) — Crisp & Expressive British</option>
                <option value="en-GB-ThomasNeural">Thomas (en-GB) — Formal & Narrative British</option>
              </optgroup>

              <optgroup label="🇦🇺 🇨🇦 🇮🇪 🇮🇳 English (Other accents)">
                <option value="en-AU-NatashaNeural">Natasha (en-AU) — Melodic & Friendly Australian</option>
                <option value="en-AU-WilliamNeural">William (en-AU) — Natural & Crisp Australian</option>
                <option value="en-CA-ClaraNeural">Clara (en-CA) — Smooth & Clear Canadian</option>
                <option value="en-CA-LiamNeural">Liam (en-CA) — Energetic Canadian</option>
                <option value="en-IE-EmilyNeural">Emily (en-IE) — Expressive Irish Accent</option>
                <option value="en-IN-NeerjaNeural">Neerja (en-IN) — Melodic Indian English</option>
                <option value="en-IN-PrabhatNeural">Prabhat (en-IN) — Professional Indian English</option>
              </optgroup>

              <optgroup label="🌍 Other languages">
                <option value="es-ES-ElviraNeural">Elvira (es-ES) — Spanish (Spain)</option>
                <option value="es-MX-DaliaNeural">Dalia (es-MX) — Spanish (Mexico)</option>
                <option value="fr-FR-DeniseNeural">Denise (fr-FR) — French (France)</option>
                <option value="fr-FR-HenriNeural">Henri (fr-FR) — French (France)</option>
                <option value="de-DE-KatjaNeural">Katja (de-DE) — German (Germany)</option>
                <option value="de-DE-KillianNeural">Killian (de-DE) — German (Germany)</option>
                <option value="it-IT-ElsaNeural">Elsa (it-IT) — Italian (Italy)</option>
                <option value="ja-JP-NanamiNeural">Nanami (ja-JP) — Japanese (Japan)</option>
                <option value="zh-CN-XiaoxiaoNeural">Xiaoxiao (zh-CN) — Chinese (Mandarin)</option>
              </optgroup>

              <optgroup label="Piper names — cloud voices in this web app">
                <option value="en_US-lessac-medium">Lessac (Piper name) — plays as a Microsoft cloud voice here</option>
                <option value="en_US-amy-medium">Amy (Piper name) — plays as a Microsoft cloud voice here</option>
              </optgroup>
            </select>
          </div>
        </div>
      </div>
    </div>

    <!-- Section 4: Real-time Audio DSP FX Engine -->
    <div class="form-section" id="audio-dsp-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">🎛️</span> Sound effects on the voice
        </h4>
        <span style="font-size: 0.78rem; color: var(--text-secondary, #94a3b8); font-weight: 500;">Make it sound fancy</span>
      </div>

      <div class="form-field-toggle">
        <div style="display: flex; flex-direction: column; gap: 3px; flex: 1;">
          <label for="master-fx-toggle">Sound effects</label>
          <span class="setting-desc">Adds echo and space effects to the sounds Lumin makes.</span>
        </div>
        <input
          id="master-fx-toggle"
          type="checkbox"
          role="switch"
          .checked=${host.masterEffectsEnabled}
          @change=${(e: Event) => {
            host.masterEffectsEnabled = (e.target as HTMLInputElement).checked;
            host.updateAudioEffects();
            soundFX.playToggle();
            host.requestUpdate();
          }} />
      </div>

      ${host.masterEffectsEnabled ? html`
        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin-top: 4px;">
          <div class="form-field-toggle" style="background: rgba(0, 170, 255, 0.04); border-color: rgba(0, 170, 255, 0.18);">
            <div style="display: flex; flex-direction: column; gap: 2px;">
              <label for="reverb-toggle" style="font-size: 0.85rem;">Echoey room</label>
              <span class="setting-desc" style="font-size: 0.74rem; margin-bottom: 0;">Sounds like a big room</span>
            </div>
            <input
              id="reverb-toggle"
              type="checkbox"
              role="switch"
              .checked=${host.isReverbEnabled}
              @change=${(e: Event) => {
                host.isReverbEnabled = (e.target as HTMLInputElement).checked;
                host.updateAudioEffects();
                soundFX.playToggle();
                host.requestUpdate();
              }} />
          </div>

          <div class="form-field-toggle" style="background: rgba(0, 170, 255, 0.04); border-color: rgba(0, 170, 255, 0.18);">
            <div style="display: flex; flex-direction: column; gap: 2px;">
              <label for="delay-toggle" style="font-size: 0.85rem;">Echo</label>
              <span class="setting-desc" style="font-size: 0.74rem; margin-bottom: 0;">Repeats that bounce left and right</span>
            </div>
            <input
              id="delay-toggle"
              type="checkbox"
              role="switch"
              .checked=${host.isDelayEnabled}
              @change=${(e: Event) => {
                host.isDelayEnabled = (e.target as HTMLInputElement).checked;
                host.updateAudioEffects();
                soundFX.playToggle();
                host.requestUpdate();
              }} />
          </div>

          <div class="form-field-toggle" style="background: rgba(0, 170, 255, 0.04); border-color: rgba(0, 170, 255, 0.18);">
            <div style="display: flex; flex-direction: column; gap: 2px;">
              <label for="flanger-toggle" style="font-size: 0.85rem;">Swirly chorus</label>
              <span class="setting-desc" style="font-size: 0.74rem; margin-bottom: 0;">A wavy, underwater shimmer</span>
            </div>
            <input
              id="flanger-toggle"
              type="checkbox"
              role="switch"
              .checked=${host.isFlangerEnabled}
              @change=${(e: Event) => {
                host.isFlangerEnabled = (e.target as HTMLInputElement).checked;
                host.updateAudioEffects();
                soundFX.playToggle();
                host.requestUpdate();
              }} />
          </div>
        </div>
      ` : ''}
    </div>

    <!-- Section 5: Voice Commands Cheat Sheet -->
    <div class="form-section" id="voice-cheatsheet-section">
      <div class="form-section-header">
        <h4 class="form-section-title">
          <span class="section-icon">📖</span> Things you can say
        </h4>
        <button
          type="button"
          class="config-btn"
          id="btn-download-commands-txt"
          @click=${() => host.downloadVoiceCommandsTxt()}
          title="Download the full list as a text file">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
            <polyline points="7 10 12 15 17 10"></polyline>
            <line x1="12" y1="15" x2="12" y2="3"></line>
          </svg>
          Download list
        </button>
      </div>

      <p class="setting-desc" style="margin-bottom: 12px;">
        Just talk — start with words like <strong>make</strong>, <strong>switch</strong> or <strong>turn</strong>:
      </p>

      <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 12px;">
        <div style="background: rgba(255, 255, 255, 0.02); border: 1px solid rgba(255, 255, 255, 0.07); padding: 14px 16px; border-radius: 10px;">
          <strong style="color: var(--glow-color, #00aaff); font-size: 0.84rem; display: block; margin-bottom: 6px;">🎨 Colors</strong>
          <span style="font-size: 0.8rem; color: var(--text-secondary, #94a3b8); line-height: 1.45;"><code>"switch to cyberware"</code>, <code>"make background emerald"</code>, <code>"turn color pink"</code></span>
        </div>

        <div style="background: rgba(255, 255, 255, 0.02); border: 1px solid rgba(255, 255, 255, 0.07); padding: 14px 16px; border-radius: 10px;">
          <strong style="color: var(--glow-color, #00aaff); font-size: 0.84rem; display: block; margin-bottom: 6px;">🪐 Shape</strong>
          <span style="font-size: 0.8rem; color: var(--text-secondary, #94a3b8); line-height: 1.45;"><code>"make shape a cube"</code>, <code>"set visualizer to pyramid"</code>, <code>"shape like infinity"</code></span>
        </div>

        <div style="background: rgba(255, 255, 255, 0.02); border: 1px solid rgba(255, 255, 255, 0.07); padding: 14px 16px; border-radius: 10px;">
          <strong style="color: var(--glow-color, #00aaff); font-size: 0.84rem; display: block; margin-bottom: 6px;">✨ Effects</strong>
          <span style="font-size: 0.8rem; color: var(--text-secondary, #94a3b8); line-height: 1.45;"><code>"turn on morphing"</code>, <code>"enable motion blur"</code>, <code>"add chromatic aberration"</code></span>
        </div>

        <div style="background: rgba(255, 255, 255, 0.02); border: 1px solid rgba(255, 255, 255, 0.07); padding: 14px 16px; border-radius: 10px;">
          <strong style="color: var(--glow-color, #00aaff); font-size: 0.84rem; display: block; margin-bottom: 6px;">👁️ Show & hide</strong>
          <span style="font-size: 0.8rem; color: var(--text-secondary, #94a3b8); line-height: 1.45;"><code>"hide visualizer"</code>, <code>"turn off particles"</code>, <code>"bring them back"</code></span>
        </div>
      </div>
    </div>
  `;
}

