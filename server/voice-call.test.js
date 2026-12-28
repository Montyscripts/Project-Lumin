// Source-wiring + behavior tests for the Dec 16, 2026 voice-call
// rounds — run with:
//   node --test server/voice-call.test.js
// No server, no network: the wiring tests read the sources and pin
// the wiring that only shows up live (the Voice-tab call, the
// half-duplex closed-mic gate + click-only Skip, the agent-voice-only
// visualizer, the manual quality tiers, and the error-surfacing
// rules the user set: no raw errors, no failed-pull output, no sandbox
// chatter, cloud locks never reach a pull). The behavior tests at
// the bottom import the pure VoiceCallMachine and exercise its
// turn-taking rules directly.

import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => readFileSync(join(root, rel), 'utf8');

const serverJs = read('server.js');
const mainTsx = read('src/main.tsx');
const visualTsx = read('src/visual-3d.tsx');
const selectorTs = read('src/components/model-selector.ts');
const interfaceSettingsTs = read('src/components/settings/interface-settings-section.ts');
const qualityTs = read('src/quality-tiers.ts');
const machineTs = read('src/services/voice-call-machine.ts');

// --- Voice call on the Voice tab ------------------------------------

test('voice tab mic button toggles the voice call, not dictation', () => {
  const overlay = mainTsx.slice(mainTsx.indexOf('renderVoiceModeOverlay'));
  assert.ok(overlay.includes('@click=${this.handleVoiceCallToggle}'));
  assert.ok(mainTsx.includes('voice-call-bar'));
  assert.ok(mainTsx.includes('voiceCallStatus'));
  assert.ok(mainTsx.includes('End call'));
});

test('call turns go through the same chat pipeline as typed chat', () => {
  assert.ok(mainTsx.includes('private submitCallTurn()'));
  const submit = mainTsx.slice(mainTsx.indexOf('private submitCallTurn()'));
  assert.ok(submit.includes('this.chatInputText = text'));
  assert.ok(submit.includes('this.handleSendMessage()'));
});

test('call has endpointing and a tap-to-talk fallback', () => {
  assert.ok(mainTsx.includes('CALL_SILENCE_MS'));
  assert.ok(mainTsx.includes('voiceCallTapToTalk'));
});

test('call is half-duplex: mic fully closed during speech, Skip is click-only', () => {
  // No voice barge-in anywhere: talking over the agent can no longer
  // cut it off, because on room speakers that is the agent hearing
  // itself (loopback).
  assert.ok(!mainTsx.includes('doCallBargeIn'), 'barge-in handler is gone');
  assert.ok(!machineTs.includes('looksLikeSpeech'), 'barge-in speech heuristic is gone');
  // No spoken skip anywhere: the phrase machinery is gone from the
  // machine and the controller. While the agent talks there is
  // nothing open to hear a phrase with — no transcript is captured,
  // checked, or queued during speech.
  assert.ok(!machineTs.includes('hearWhileSpeaking'), 'machine has no during-speech hearing');
  assert.ok(!machineTs.includes('SKIP_PHRASES'), 'skip phrase list is gone');
  assert.ok(!machineTs.includes('findSkipPhrase'), 'skip phrase matcher is gone');
  assert.ok(!mainTsx.includes('hearWhileSpeaking'), 'controller never feeds transcripts during speech');
  assert.ok(!mainTsx.includes('say "skip"'), 'call bar never invites a spoken skip');
  // The mic closes for the whole answer: suspend on speech start,
  // and the ONLY roads back are through settleThenListen — playback
  // fully stopped, then the settle tail, then unmute.
  assert.ok(mainTsx.includes('private suspendCallMic()'), 'mic closes when speech starts');
  assert.ok(mainTsx.includes('private resumeCallMic()'), 'mic reopen is a single guarded path');
  assert.ok(mainTsx.includes('private settleThenListen('), 'unmute waits for full stop + settle tail');
  assert.ok(mainTsx.includes('CALL_UNMUTE_SETTLE_MS'), 'settle tail constant is wired in');
  assert.ok(machineTs.includes('CALL_UNMUTE_SETTLE_MS'), 'settle tail lives with the machine');
  assert.ok(mainTsx.includes('callMicSuspended'), 'suspended flag guards recognition results and restarts');
  assert.ok(mainTsx.includes('if (this.callMicSuspended) return;'), 'stray recognition results during speech are discarded unread');
  // Skip: button + handler + machine transition, honest call-bar text.
  assert.ok(mainTsx.includes('voice-call-skip'));
  assert.ok(mainTsx.includes('private handleCallSkip()'));
  assert.ok(mainTsx.includes('private doCallSkip()'));
  assert.ok(machineTs.includes('skip(now'));
  assert.ok(mainTsx.includes('Speaking… tap Skip to cut in'));
  // Echo-friendly mic constraints on the call recorder path.
  assert.ok(mainTsx.includes('echoCancellation: true'));
  assert.ok(mainTsx.includes('noiseSuppression: true'));
  assert.ok(mainTsx.includes('autoGainControl: true'));
});

test('call falls back to server STT when the browser has no SpeechRecognition', () => {
  assert.ok(mainTsx.includes('startCallRecorder'));
  assert.ok(mainTsx.includes("fetch('/api/stt'"));
});

test('ambient listener and stopTTS stand down while a call is live', () => {
  assert.ok(mainTsx.includes("if (this.voiceCallState !== 'off') return;"));
  assert.ok(mainTsx.includes("this.voiceCallState === 'off'"));
});

test('chat-input dictation is untouched by the call work', () => {
  assert.ok(mainTsx.includes('private async startDictation()'));
  assert.ok(mainTsx.includes('private async stopDictation()'));
  assert.ok(mainTsx.includes('@click=${this.handleMicClick}'),
    'the chat panel mic still uses the dictation handler');
});

// --- One Call button, one code path (Dec 27, 2026) -------------------
// The top-bar Call pill used to be a bare tab switch: it showed the
// Voice view but never started a call, so the app had "two different
// buttons" for calling. Now it routes through handleNavCallToggle,
// which calls the very same toggle the Voice tab mic button uses —
// and it does so IN PLACE: the call starts and ends on whatever tab
// is showing, because the call engine is component state and the
// tab surfaces are keep-alive, so nothing about a call depends on
// the Voice view being visible. (An intermediate round switched to
// the Voice view first; the owner rejected being yanked out of the
// chat, so the switch is pinned OUT below.)

test('top-bar Call button drives the same call toggle as the Voice tab mic', () => {
  const btnAt = mainTsx.indexOf('class="nav-call-btn');
  assert.ok(btnAt !== -1, 'top-bar Call button exists');
  const btn = mainTsx.slice(btnAt, btnAt + 900);
  assert.ok(btn.includes('@click=${() => void this.handleNavCallToggle()}'),
    'top-bar Call uses the shared call handler');
  assert.ok(!btn.includes("switchTab('voice')"),
    'top-bar Call is not a bare tab switch anymore');
  assert.ok(btn.includes("this.voiceCallState !== 'off' ? 'active' : ''"),
    'the pill active state comes from the call state, not the tab');
  const navHandler = mainTsx.slice(
    mainTsx.indexOf('private async handleNavCallToggle()'),
    mainTsx.indexOf('private callStateLabel()'),
  );
  assert.ok(!navHandler.includes('switchTab'),
    'nav handler starts the call in place — no forced tab switch');
  assert.ok(navHandler.includes('await this.handleVoiceCallToggle()'),
    'nav handler converges on the Voice tab call toggle');
  const topNav = mainTsx.slice(
    mainTsx.indexOf('private renderTopNav()'),
    mainTsx.indexOf('private renderTopNav()') + 1200,
  );
  assert.ok(topNav.includes("const isVoiceLive = this.voiceCallState !== 'off'"),
    'the live-voice pulse covers a live call');
});

test('top-bar Call pill reads like a phone call: green live, red hover to hang up', () => {
  // The pill's live class is wired to the call state, and the button
  // is disabled while reconnecting — that disabled state is what
  // gates the red hover below, so pin both ends of the wiring.
  const btnAt = mainTsx.indexOf('class="nav-call-btn');
  const btn = mainTsx.slice(btnAt, btnAt + 900);
  assert.ok(btn.includes("this.voiceCallState !== 'off' ? 'active' : ''"),
    'the green state is driven by the live call state, not the idle pill');
  assert.ok(btn.includes('?disabled=${this.isReconnecting}'),
    'the pill is disabled while reconnecting (the hover gate)');

  // The live rule fills the pill call-green.
  const activeAt = mainTsx.indexOf('.nav-call-btn.active {');
  assert.ok(activeAt !== -1, 'live Call pill rule exists');
  const activeRule = mainTsx.slice(activeAt, mainTsx.indexOf('}', activeAt));
  assert.ok(activeRule.includes('background: #22c55e'),
    'live Call pill is filled call-green');
  assert.ok(!activeRule.includes('#7dd3fc'),
    'the old blue-tint live style is gone');

  // The hang-up hover exists, is red, and is gated on :not(:disabled)
  // so it can never show while reconnecting (clicks guarded off).
  const hoverAt = mainTsx.indexOf('.nav-call-btn.active:hover:not(:disabled) {');
  assert.ok(hoverAt !== -1, 'hang-up hover rule exists and is reconnect-gated');
  const hoverRule = mainTsx.slice(hoverAt, mainTsx.indexOf('}', hoverAt));
  assert.ok(hoverRule.includes('background: #dc2626'),
    'hovering the live pill turns it hang-up red');

  // The idle pill keeps its plain styling — no call colors leak in.
  const idleAt = mainTsx.indexOf('.nav-call-btn {');
  const idleRule = mainTsx.slice(idleAt, mainTsx.indexOf('}', idleAt));
  assert.ok(!idleRule.includes('#22c55e') && !idleRule.includes('#dc2626'),
    'idle Call pill styling is unchanged');

  // The WORDS swap with the color (owner, Dec 27, 2026): the pill
  // renders both labels, and the "End call" label shows under the
  // exact same :hover:not(:disabled) gate as the red fill — never
  // while reconnecting, when a click would not hang up.
  const pill = mainTsx.slice(btnAt, btnAt + 1800);
  assert.ok(pill.includes('nav-call-label-idle'), 'the pill renders the idle label span');
  assert.ok(pill.includes('nav-call-label-end'), 'the pill renders the End call label span');
  assert.ok(pill.includes('>End call</span>'), 'the hover label reads "End call"');
  const endDefaultAt = mainTsx.indexOf('.nav-call-btn .nav-call-label-end {');
  assert.ok(endDefaultAt !== -1, 'the End call label is hidden by default');
  assert.ok(mainTsx.slice(endDefaultAt, mainTsx.indexOf('}', endDefaultAt)).includes('display: none'),
    'the End call label starts hidden');
  const endHoverAt = mainTsx.indexOf('.nav-call-btn.active:hover:not(:disabled) .nav-call-label-end {');
  assert.ok(endHoverAt !== -1, 'the label swap uses the same reconnect gate as the red hover');
  assert.ok(mainTsx.slice(endHoverAt, mainTsx.indexOf('}', endHoverAt)).includes('display: inline'),
    'hovering the live pill shows "End call"');
  const idleHoverAt = mainTsx.indexOf('.nav-call-btn.active:hover:not(:disabled) .nav-call-label-idle {');
  assert.ok(idleHoverAt !== -1, 'the idle label hides under the same gate');
});

test('isReconnecting is wired truthfully: set on close, cleared on open', () => {
  // The gate above only works if the flag actually moves (Dec 27,
  // 2026: it was never set true, so the protection was dead code).
  const onclose = mainTsx.slice(mainTsx.indexOf('ws.onclose = () =>'));
  assert.ok(onclose.slice(0, 1600).includes('this.isReconnecting = true'),
    'a dropped socket with a retry scheduled marks reconnecting');
  const onopen = mainTsx.slice(mainTsx.indexOf('ws.onopen = () =>'));
  assert.ok(onopen.slice(0, 1200).includes('this.isReconnecting = false'),
    'a successful connect clears reconnecting');
});

test('composer send button is the smaller Muse-style round button', () => {
  // Owner (Dec 27, 2026): the paper-plane button was a 40px block
  // like every other composer control; it is now 32px and round,
  // with an 18px icon — click/disabled behavior untouched.
  const ruleAt = mainTsx.lastIndexOf('.chat-input-area .input-wrapper button.send-btn {');
  assert.ok(ruleAt !== -1, 'the send-button size rule exists');
  const rule = mainTsx.slice(ruleAt, mainTsx.indexOf('}', ruleAt));
  assert.ok(rule.includes('width: 32px') && rule.includes('height: 32px'),
    'the send button is 32px, down from the shared 40px');
  assert.ok(rule.includes('border-radius: 50%'), 'the send button is round');
  const svgAt = mainTsx.indexOf('.chat-input-area .input-wrapper button.send-btn svg {');
  assert.ok(svgAt !== -1 && mainTsx.slice(svgAt, mainTsx.indexOf('}', svgAt)).includes('width: 18px'),
    'the paper-plane icon shrinks with the button');
});

test('top bar carries a minimal always-visible Chat / Voice / Settings switcher (owner item 6)', () => {
  // The switcher lives in renderTopNav, which render() mounts
  // outside the sidebar — so it is reachable with the sidebar
  // collapsed or off-canvas, in one click, even mid-call.
  assert.ok(mainTsx.includes("this.isVisualizerOnlyMode ? '' : this.renderTopNav()"),
    'the top bar (and its switcher) renders independently of the sidebar');
  const topNav = mainTsx.slice(
    mainTsx.indexOf('private renderTopNav()'),
    mainTsx.indexOf('private renderVisualizerStage('),
  );
  // All three tabs, same switchTab path as the sidebar nav, active
  // state marked from currentTab exactly like the sidebar items.
  for (const [tab, label] of [['agent', 'Chat'], ['voice', 'Voice'], ['settings', 'Settings']]) {
    assert.ok(topNav.includes(`nav-tab-btn \${this.currentTab === '${tab}' ? 'active' : ''}`),
      `the top-bar ${label} button marks the active tab`);
    assert.ok(topNav.includes(`@click=\${() => this.switchTab('${tab}')}`),
      `the top-bar ${label} button uses the sidebar's switchTab path`);
    assert.ok(topNav.includes(`aria-label="${label}"`), `the top-bar ${label} button is labeled`);
  }
  // Minimal, in the existing visual language: the buttons ride the
  // pre-existing nav-icon-btn styles — no new CSS rule gives the
  // switcher any visual weight of its own.
  assert.ok(topNav.includes('nav-icon-btn nav-tab-btn'),
    'the switcher buttons reuse the quiet top-bar icon-button style');
  assert.ok(!mainTsx.includes('.nav-tab-btn {'),
    'no new toolbar/rail styling was added for the switcher');
  // One click, no hamburger: the buttons are direct click targets,
  // not inside the overflow menu or the sidebar.
  const switcherAt = topNav.indexOf('nav-tab-btn');
  assert.ok(switcherAt < topNav.indexOf('nav-overflow-wrap'),
    'the switcher sits outside the overflow menu');
  assert.ok(!topNav.slice(switcherAt, switcherAt + 2600).includes('endVoiceCall'),
    'tab buttons never touch the call — a mid-call switch is safe');
  // The sidebar nav is untouched: same items, same path (a door was
  // added, none removed).
  assert.ok(mainTsx.includes('class="sidebar-nav"'), 'the sidebar nav still exists');
  assert.ok(mainTsx.includes('sidebar-nav-item ${this.currentTab === \'agent\' ? \'active\' : \'\'}"'),
    'the sidebar Chat item is unchanged');
  assert.ok(mainTsx.includes('sidebar-nav-item ${this.currentTab === \'voice\' ? \'active\' : \'\'}"'),
    'the sidebar Voice item is unchanged');
});

test('starting a call from the chat tab leaves the active tab unchanged', () => {
  // The whole nav handler is the convergence call and nothing else:
  // no tab state is read for a switch decision and none is written.
  const navHandler = mainTsx.slice(
    mainTsx.indexOf('private async handleNavCallToggle()'),
    mainTsx.indexOf('private callStateLabel()'),
  );
  assert.ok(!navHandler.includes('currentTab'),
    'the nav handler does not even consult the active tab');
  // And the tab switcher itself never touches the call: switching
  // tabs mid-call is a pure CSS hide/show of keep-alive surfaces.
  const switcher = mainTsx.slice(
    mainTsx.indexOf('private switchTab('),
    mainTsx.indexOf('private setAgentVisMode('),
  );
  assert.ok(!switcher.includes('endVoiceCall') && !switcher.includes('voiceCallMachine'),
    'switchTab never ends, pauses, or restarts the call');
  assert.ok(mainTsx.includes('tab-keepalive'),
    'tab surfaces stay mounted (keep-alive) while hidden');
});

test('composer is never locked by a live call or by speech: type, attach, send', () => {
  // Slice the whole composer row: + button, textarea, mic, send.
  const composerAt = mainTsx.indexOf('class="composer-plus-btn');
  assert.ok(composerAt !== -1, 'composer plus button exists');
  const composer = mainTsx.slice(composerAt, composerAt + 7000);
  assert.ok(composer.includes("?disabled=${this.isGeneratingResponse && this.voiceCallState === 'off'}"),
    'the + (attach) button is generation-locked only when no call is live');
  assert.ok(composer.includes("(this.isGeneratingResponse && this.voiceCallState === 'off')}"),
    'the send button carries the same call carve-out');
  assert.ok(composer.includes("if (this.isGeneratingResponse && this.voiceCallState === 'off') return;"),
    'Enter-to-send carries the same call carve-out');
  // The textarea itself is never disabled by anything.
  const textarea = composer.slice(composer.indexOf('<textarea'), composer.indexOf('</textarea>'));
  assert.ok(!textarea.includes('?disabled'), 'the textarea is never disabled');
  // The attach flow behind the + menu has no state gate of its own.
  assert.ok(mainTsx.includes('private async handleAttachmentChange('),
    'the file input change handler exists and is ungated');
});

test('a typed send mid-call is held and dispatched when the running turn finishes', () => {
  const send = mainTsx.slice(
    mainTsx.indexOf('private async handleSendMessage()'),
    mainTsx.indexOf('private cancelActiveTask()'),
  );
  assert.ok(send.includes("if (this.voiceCallState === 'off' || this.queuedChatSend)"),
    'the hold only applies during a call, one message deep');
  assert.ok(send.includes('this.queuedChatSend = {'),
    'a mid-call send is held with its text and attachments, not dropped');
  assert.ok(send.includes('private drainQueuedChatSend()'),
    'the drain lives with the send path');
  assert.ok(send.includes('private async dispatchChatTurn('),
    'fresh sends and the drain share the wire half of the pipeline');
  assert.ok(send.includes('await this.dispatchChatTurn(prompt, currentAttachments);'),
    'a normal send dispatches through the same shared tail');
  // Turn completion (the agent-response handler) and a cancel both
  // drain the held message — it can never be stranded.
  assert.ok(mainTsx.split('this.drainQueuedChatSend();').length - 1 >= 2,
    'the drain fires from turn completion and from cancel');
});

test('starting a call asks for the mic in-flow and syncs the Settings toggle', () => {
  const start = mainTsx.slice(
    mainTsx.indexOf('private async startVoiceCall()'),
    mainTsx.indexOf('private endVoiceCall('),
  );
  const gate = start.indexOf('requestMicrophonePermissionAndEnumerate(true)');
  assert.ok(gate !== -1, 'call start runs the permission request when not granted');
  assert.ok(start.includes("this.micPermissionState !== 'granted'"),
    'the gate only asks when permission is not already granted');
  assert.ok(gate < start.indexOf('voiceCallMachine.start'),
    'permission is settled before the call machine starts');
  assert.ok(start.includes("this.micPermissionState === 'denied'"),
    'a denial aborts the start instead of listening deaf');
  assert.ok(start.includes('this.enableMicrophone = true'),
    'a grant turns the Settings capture toggle on');
  assert.ok(start.includes("localStorage.setItem('project_lumin_enable_microphone', 'true')"),
    'the toggle sync persists');
});

test('mic denial leaves a plain notice in the Voice view, never a raw error', () => {
  const overlay = mainTsx.slice(mainTsx.indexOf('renderVoiceModeOverlay'));
  assert.ok(overlay.includes('voice-call-notice'),
    'the notice renders in the Voice view overlay');
  assert.ok(overlay.includes('this.voiceCallNotice'),
    'the overlay renders the notice state');
  assert.ok(mainTsx.includes('click the mic icon in your browser'),
    'the blocked-mic copy tells the user the address-bar fix');
  assert.ok(mainTsx.includes("note.startsWith('Microphone blocked')"),
    'a mic failure ending a start also surfaces the notice');
});

// --- Visualizer: agent voice only + manual quality ------------------

test('visualizer animation reads only the output (agent voice) analyser', () => {
  const anim = visualTsx.slice(visualTsx.indexOf('private animation()'));
  assert.ok(!anim.includes('this.inputAnalyser.update()'),
    'animation must not sample the microphone analyser');
  assert.ok(!anim.includes('isTTSActive ? outputSum : inputSum'));
  assert.ok(!anim.includes('Math.max(this.inputAnalyser'));
  assert.ok(anim.includes('this.outputAnalyser'));
});

test('settings preview renders at the user-selected quality, live (owner item 5)', () => {
  // Root cause of the old mismatch: the main visualizer binds
  // .qualityMode from the persisted setting, but the Settings
  // preview element bound every look property EXCEPT qualityMode —
  // so it fell back to the element's built-in 'low' default and the
  // user tuned against a preview that did not match their choice.
  assert.ok(mainTsx.includes('.qualityMode=${this.visualizerQuality}'),
    'the main visualizer binds the persisted quality setting');
  assert.ok(visualTsx.includes("qualityMode: VisualizerQualityMode = 'low'"),
    'the element default the preview used to fall back to is low');
  const stageAt = interfaceSettingsTs.indexOf('Interactive 3D Canvas Stage');
  assert.ok(stageAt !== -1, 'the settings preview stage exists');
  const previewEl = interfaceSettingsTs.slice(stageAt, stageAt + 2500);
  assert.ok(previewEl.includes('<gdm-live-audio-visuals-3d'),
    'the preview is the same visualizer element');
  assert.ok(previewEl.includes('.qualityMode=${host.visualizerQuality}'),
    'the preview binds the SAME persisted quality value as the main visualizer');
  // Live updates: the quality select writes host state through
  // setVisualizerQuality (which re-renders this section), and the
  // element applies a changed qualityMode tier at runtime.
  assert.ok(interfaceSettingsTs.includes('host.setVisualizerQuality'),
    'the quality select routes through the persisting setter');
  assert.ok(visualTsx.includes("changedProperties.has('qualityMode')"),
    'the element watches qualityMode changes');
  assert.ok(visualTsx.includes('this.applyQualityTier(this.qualityMode)'),
    'a changed qualityMode applies the new tier live');
});

test('visualizer quality is manual: starts on low, never switches itself', () => {
  // Dec 22, 2026 (the user's call): the adaptive Auto system — FPS
  // governor + hardware-detection start tier — is gone. The
  // visualizer starts on the lowest tier and the tier changes only
  // when the user picks one in Settings.
  assert.ok(!visualTsx.includes('FpsQualityGovernor'));
  assert.ok(!visualTsx.includes('detectCapabilityTier'));
  assert.ok(!qualityTs.includes('FpsQualityGovernor'));
  assert.ok(!qualityTs.includes('detectCapabilityTier'));
  assert.ok(visualTsx.includes('qualityMode'));
  assert.ok(visualTsx.includes("qualityMode: VisualizerQualityMode = 'low'"));
  assert.ok(mainTsx.includes('.qualityMode=${this.visualizerQuality}'));
  assert.ok(mainTsx.includes('setVisualizerQuality'));
  // A stored 'auto' from older versions (or anything unrecognized)
  // lands on the lowest tier; a stored manual tier is kept.
  assert.ok(mainTsx.includes("saved === 'high' || saved === 'medium' || saved === 'low' ? saved : 'low'"));
  assert.ok(interfaceSettingsTs.includes('vis-quality-select'));
  assert.ok(!interfaceSettingsTs.includes('Auto (recommended)'));
  assert.ok(!interfaceSettingsTs.includes('value="auto"'));
});

test('visualizer input is locked while the agent is speaking', () => {
  // Dec 22, 2026 (the user's rule): while TTS is active the user
  // cannot play with the visualizer — it belongs to the voice. The
  // animation loop mirrors its speech detection into a gate field
  // and releases any in-flight drag; the handlers consult the gate.
  assert.ok(visualTsx.includes('private speechActive = false'));
  assert.ok(visualTsx.includes('this.speechActive = isTTSActive'));
  assert.ok(visualTsx.includes('if (isTTSActive && this.isPointerDown)'));
  const dragStart = visualTsx.slice(visualTsx.indexOf("addEventListener('pointerdown'"));
  assert.ok(dragStart.slice(0, 900).includes('if (this.speechActive) return;'),
    'pointerdown must refuse to start a drag during speech');
  const wheel = visualTsx.slice(visualTsx.indexOf("addEventListener('wheel'"));
  assert.ok(wheel.slice(0, 400).includes('if (this.speechActive) return;'),
    'wheel must not zoom during speech');
});

test('high tier reproduces the pre-adaptive parameters exactly', () => {
  assert.ok(qualityTs.includes("case 'high':"));
  const high = qualityTs.slice(qualityTs.indexOf("case 'high':"), qualityTs.indexOf("case 'medium':"));
  assert.ok(high.includes('shadows: width > 768'));
  assert.ok(high.includes('sphereSegments: phone ? 64 : 128'));
  assert.ok(high.includes('fpsCap: phone ? 30 : 60'));
  assert.ok(high.includes('postProcessing: true'));
  // Density of the field WHEN particles are on — the layer itself is
  // off by default on every tier (see the next test).
  assert.ok(high.includes('particleFraction: 1'));
});

test('particle layer is off by default on every tier, with a settings toggle', () => {
  // One shared default, off, consumed by both the app state and the
  // visualizer element — a fresh install (Auto included) shows the
  // orb and rings with no particles.
  assert.ok(qualityTs.includes('PARTICLES_ON_BY_DEFAULT = false'));
  assert.ok(mainTsx.includes('showParticles = PARTICLES_ON_BY_DEFAULT'));
  assert.ok(visualTsx.includes('showParticles = PARTICLES_ON_BY_DEFAULT'));
  // Settings → Interface carries the opt-in toggle, bound to the same
  // state the config save/load round-trips (so the choice persists).
  assert.ok(interfaceSettingsTs.includes('Floating specks'));
  assert.ok(interfaceSettingsTs.includes('show-particles-toggle'));
  assert.ok(interfaceSettingsTs.includes('.checked=${host.showParticles}'));
  assert.ok(mainTsx.includes('showParticles: this.showParticles'));
  // The choice and the custom presets persist across restarts.
  assert.ok(mainTsx.includes('project_lumin_show_particles'));
  assert.ok(mainTsx.includes('project_lumin_custom_visualizer_presets'));
});

test('signature presets keep particles off and customs share the list', () => {  // The built-in applier's shared baseline leaves particles OFF, so
  // every built-in signature preset applies with no particle layer.
  assert.ok(interfaceSettingsTs.includes('host.showParticles = PARTICLES_ON_BY_DEFAULT'));
  // Custom preset lifecycle: save / apply / delete over a snapshot
  // that includes the particle-layer state.
  assert.ok(interfaceSettingsTs.includes('saveCustomVisualizerPreset'));
  assert.ok(interfaceSettingsTs.includes('applyCustomVisualizerPreset'));
  assert.ok(interfaceSettingsTs.includes('deleteCustomVisualizerPreset'));
  assert.ok(interfaceSettingsTs.includes('VISUALIZER_PRESET_FIELDS'));
  assert.ok(interfaceSettingsTs.includes("'showParticles'"));
  // UI: customs render in the same Signature Presets list, each with
  // a delete control, plus a name input and a save-current control.
  assert.ok(interfaceSettingsTs.includes('preset-chip-custom'));
  assert.ok(interfaceSettingsTs.includes('preset-chip-delete'));
  assert.ok(interfaceSettingsTs.includes('save-custom-preset-btn'));
  assert.ok(interfaceSettingsTs.includes('custom-preset-name-input'));
});

// --- No user-visible errors ------------------------------------------

test('server pull endpoint rejects cloud locks before any pull', () => {
  const pull = serverJs.slice(serverJs.indexOf("app.post('/api/models/pull'"));
  assert.ok(pull.includes('cloud_brain'));
  assert.ok(pull.indexOf('cloud_brain') < pull.indexOf('api/pull'),
    'the cloud guard must run before the Ollama pull request');
});

test('server pull never fakes success on an Ollama error chunk', () => {
  assert.ok(serverJs.includes('pullError'));
  assert.ok(serverJs.includes("status: 'error'"));
});

test('model selector never shows a raw pull error to the user', () => {
  assert.ok(!selectorTs.includes('error: err.message'));
  assert.ok(!selectorTs.includes('error: data.error'));
  assert.ok(selectorTs.includes("check the model name and your connection"));
});

test('unrestricted mode sync no longer sends a chat command', () => {
  const setter = mainTsx.slice(mainTsx.indexOf('public async setUnrestrictedMode'));
  const nextMethod = setter.indexOf('public async', 10);
  const body = setter.slice(0, nextMethod === -1 ? undefined : nextMethod);
  assert.ok(!body.includes("type: 'input'"), 'no chat-input sandbox sync');
  assert.ok(!body.includes('unrestricted on\\n'), 'no chat-input sandbox sync');
});

// --- Critical 10: the Full Access toggle cannot lie (Dec 27, 2026) --
// Design: the web UI can NEVER grant or revoke full access. The
// server reads agent_config.json fresh from disk on every config
// read; a POST that tries to change unrestricted_mode gets a 403
// with code LOCAL_ONLY; the UI never optimistic-flips. Under the
// owner's honesty rule (a switch that switches nothing is not
// allowed), the Settings control is not a switch at all: it is a
// read-only STATUS showing the file's real value, plus a Re-check
// button that re-polls and shows the local steps.

test('critical 10: server config reads are fresh from disk, never cached', () => {
  assert.ok(serverJs.includes('function readAgentConfigFresh()'),
    'a single fresh-read helper exists');
  const get = serverJs.slice(serverJs.indexOf("app.get('/api/config'"));
  assert.ok(get.slice(0, 400).includes('readAgentConfigFresh()'),
    'GET /api/config reads the file fresh at request time');
});

test('critical 10: changing unrestricted_mode via the API is a 403 LOCAL_ONLY', () => {
  const post = serverJs.slice(serverJs.indexOf("app.post('/api/config'"));
  assert.ok(post.includes("code: 'LOCAL_ONLY'"),
    'the refusal carries the machine-readable LOCAL_ONLY code');
  assert.ok(post.includes('status(403)'), 'the refusal is a 403');
});

test('critical 10: the UI toggle never optimistic-flips and never POSTs the key', () => {
  const setter = mainTsx.slice(mainTsx.indexOf('public async setUnrestrictedMode'));
  const nextMethod = setter.indexOf('public async', 10);
  const body = setter.slice(0, nextMethod === -1 ? undefined : nextMethod);
  assert.ok(!body.includes('this.unrestrictedMode = val'),
    'the toggle does not assign the requested value');
  assert.ok(!body.includes('unrestricted_mode: val'),
    'the toggle never POSTs unrestricted_mode');
  assert.ok(!body.includes("method: 'POST'"),
    'the toggle makes no config POST at all');
  assert.ok(body.includes('refreshUnrestrictedMode()'),
    'a click re-polls the server fresh read');
  assert.ok(body.includes('agent_config.json'),
    'a click shows the local steps naming the file');
  // The fresh-read path itself assigns ONLY from the server response.
  const refresh = mainTsx.slice(mainTsx.indexOf('public async refreshUnrestrictedMode()'));
  const refreshBody = refresh.slice(0, refresh.indexOf('public async', 10));
  assert.ok(refreshBody.includes('this.unrestrictedMode = data.config.unrestricted_mode'),
    'the displayed value comes from the server response, nowhere else');
  // Opening Settings re-polls too, so the badge cannot sit stale.
  const switcher = mainTsx.slice(mainTsx.indexOf('private switchTab('), mainTsx.indexOf('private setAgentVisMode('));
  assert.ok(switcher.includes('refreshUnrestrictedMode()'),
    'opening Settings re-polls the real full-access value');
});

test('critical 10: full access renders as a read-only status, not a switch', () => {
  const section = read('src/components/settings/advanced-settings-section.ts');
  assert.ok(!section.includes('unrestricted-mode-toggle'),
    'no switch/checkbox for full access exists in Settings anymore');
  const safety = section.slice(section.indexOf('renderPrivacySafetySection'));
  assert.ok(safety.indexOf('role="switch"') > safety.indexOf('offline-mode-toggle'),
    'the only switch in the safety section is the real offline one');
  assert.ok(section.includes('id="unrestricted-mode-status"'),
    'a status element shows the file\'s real value');
  assert.ok(section.includes('set in agent_config.json'),
    'the status names where the value really lives');
  assert.ok(section.includes('id="unrestricted-mode-recheck"'),
    'a Re-check button re-polls the file');
  assert.ok(section.includes('This is a STATUS, not a switch'),
    'the copy says plainly that it is a status, not a switch');
});

test('upload size limits in the UI state the true 100MB server cap', () => {
  assert.ok(!mainTsx.includes('1024MB (1GB)'), 'no 1GB upload claim remains');
  assert.ok(!mainTsx.includes('1024 * 1024 * 1024'), 'no 1GB byte limit remains');
  const occurrences = mainTsx.split('100 * 1024 * 1024').length - 1;
  assert.ok(occurrences >= 2, 'both upload paths cap at the true 100MB');
});

test('router_suggestions is gone from the web surfaces (dead key removed)', () => {
  assert.ok(!serverJs.includes('router_suggestions'),
    'server no longer syncs or resets a key nothing honors');
  assert.ok(!mainTsx.includes('router_suggestions'),
    'the UI no longer carries the dead key in backups or sync lists');
});

test('lock confirmations are never spoken', () => {
  assert.ok(mainTsx.includes("includes('model target locked to')"));
  assert.ok(mainTsx.includes("includes('model locked to cloud brain')"));
});

test('selector cloud picks no longer send a chat-input lock command', () => {
  const handler = mainTsx.slice(mainTsx.indexOf('@model-selected'));
  assert.ok(handler.includes('if (!cloud && this.wsTerminal'));
});

test('chat send failure is a plain note, not a raw error dump', () => {
  assert.ok(mainTsx.includes('Something went wrong sending that — please try again.'));
  assert.ok(!mainTsx.includes('**System Error**'));
});

// --- Voice call machine behavior: closed mic + click-only skip -------
// The machine is a self-contained TS module; the test build compiles
// it to plain JS (.test-services/), so these pin real behavior, not
// just wiring, on any Node version.

const { VoiceCallMachine } = await import('../.test-services/voice-call-machine.js');

function speakingMachine() {
  const m = new VoiceCallMachine();
  m.start(0);
  m.hearFinal('tell me a long story', 0);
  assert.equal(m.submitTurn(), 'tell me a long story');
  m.responseReady();
  assert.equal(m.state, 'speaking');
  return m;
}

test('machine: mic input during speech never accumulates a turn', () => {
  const m = speakingMachine();
  m.hearFinal('the history of denver colorado', 100);
  m.hearInterim('the history of', 150);
  assert.equal(m.turnText, '', 'nothing heard during speech becomes a turn');
  assert.equal(m.state, 'speaking');
});

test('machine: Skip transitions speaking → listening and unmutes', () => {
  const m = speakingMachine();
  assert.equal(m.skip(200), true);
  assert.equal(m.state, 'listening');
  assert.equal(m.skip(300), false, 'skip outside speech is a no-op');
  // And the mic really is open again: the next user turn accumulates.
  m.hearFinal('what about the weather', 400);
  assert.equal(m.turnText, 'what about the weather');
});

test('machine: natural speech end transitions speaking → listening', () => {
  const m = speakingMachine();
  m.finishSpeech();
  assert.equal(m.state, 'listening');
});

test('machine: there is no spoken-skip path at all', () => {
  const m = speakingMachine();
  // The machine exposes no during-speech hearing entry point: with
  // the mic closed, a spoken "skip" is room noise that is never
  // captured, so there is nothing for it to call.
  assert.equal(typeof m.hearWhileSpeaking, 'undefined');
  assert.equal(m.state, 'speaking');
});

test('machine: no turn can be submitted from the speaking state', () => {
  const m = speakingMachine();
  m.hearFinal('skip this question', 100);
  m.hearInterim('skip this', 150);
  assert.equal(m.turnText, '', 'nothing heard during speech accumulates');
  assert.equal(m.submitTurn(), null, 'no turn can be submitted mid-speech');
  assert.equal(m.state, 'speaking', 'only finishSpeech/skip (after a confirmed stop) move on');
});

test('machine: after a click-skip lands, the next real turn works', () => {
  const m = speakingMachine();
  assert.equal(m.skip(500), true);
  m.hearFinal('new question please', 600);
  assert.equal(m.submitTurn(), 'new question please');
  assert.equal(m.state, 'thinking');
});

// --- Settings audit fixes (Dec 16, 2026) -----------------------------

const advancedSettingsTs = read('src/components/settings/advanced-settings-section.ts');
const modelSettingsTs = read('src/components/settings/model-settings-section.ts');

test('advanced toggles route through the agent meta commands they control', () => {
  // Dry-run and MCP state live in the agent; the toggles must send
  // the agent's own commands instead of flipping local state only.
  assert.ok(advancedSettingsTs.includes('host.setDryRunEnabled'));
  assert.ok(advancedSettingsTs.includes('host.setMcpEnabled'));
  assert.ok(mainTsx.includes('public setDryRunEnabled'));
  assert.ok(mainTsx.includes('public setMcpEnabled'));
  assert.ok(mainTsx.includes("'dryrun on'"));
  assert.ok(mainTsx.includes("'mcp on'"));
  // And the agent's replies sync the UI state back (chip included).
  assert.ok(mainTsx.includes('Dry-run execution simulation: ENABLED'));
  assert.ok(mainTsx.includes('Dry-run execution simulation: DISABLED'));
});

// --- Deep-audit fix round (Dec 27, 2026) ----------------------------

const speechUtilsTs = read('src/services/speech-utils.ts');
const voiceSettingsTs = read('src/components/settings/voice-settings-section.ts');
const statusBarTs = read('src/components/status-bar.ts');
const advancedTs = advancedSettingsTs;
const modelSettingsTs2 = modelSettingsTs;
const cloudBrainSettingsTs = read('src/components/settings/cloud-brain-settings-section.ts');
const contextSkillsTs = read('src/components/settings/context-skills-settings-section.ts');

test('dead turn watchdog resets the call to listening with a plain notice', () => {
  assert.ok(machineTs.includes('CALL_TURN_TIMEOUT_MS'),
    'the watchdog bound lives with the machine constants');
  const tick = mainTsx.slice(mainTsx.indexOf('private callMonitorTick()'));
  assert.ok(tick.includes('CALL_TURN_TIMEOUT_MS'), 'the monitor enforces the bound');
  assert.ok(tick.includes("That reply died — I'm listening again"),
    'the user is told the turn died and the mic is back');
  assert.ok(tick.includes('m.finishSpeech()'), 'the machine resets to listening');
});

test('first utterance of a call is kept on the server-STT path', () => {
  // endVoiceCall sets callDiscardRecording (hang-up discards the
  // in-flight segment); a fresh start must clear it or the first
  // segment of every later call is thrown away unread.
  const start = mainTsx.slice(
    mainTsx.indexOf('private async startVoiceCallInner()'),
    mainTsx.indexOf('private endVoiceCall('),
  );
  assert.ok(start.includes('this.callDiscardRecording = false'),
    'call start clears the discard flag');
});

test('server-STT failures surface the real error, not "Didn\'t catch that"', () => {
  const transcribe = mainTsx.slice(mainTsx.indexOf('private async transcribeCallAudio'));
  assert.ok(transcribe.includes('this.callSttLastError = String(json?.error'),
    'the server error is kept, not swallowed');
  const stopped = mainTsx.slice(mainTsx.indexOf('private async handleCallRecordingStopped'));
  assert.ok(stopped.includes('this.flashCallStatus(this.callSttLastError)'),
    'the kept error is what the user sees');
});

test('a recorded segment cannot wait forever for speech to stop', () => {
  assert.ok(machineTs.includes('CALL_MAX_SEGMENT_MS'), 'the segment cap exists');
  const vad = mainTsx.slice(mainTsx.indexOf('private startCallVad()'));
  assert.ok(vad.includes('CALL_MAX_SEGMENT_MS'), 'the VAD enforces the cap');
  assert.ok(vad.includes('this.finishCallRecordingSegment()'), 'hitting the cap finishes the segment');
});

test('speech starting while listening closes the call mic until it ends', () => {
  const tick = mainTsx.slice(mainTsx.indexOf('private callMonitorTick()'));
  const listening = tick.slice(tick.indexOf("if (m.state === 'listening')"), tick.indexOf("if (m.state === 'thinking')"));
  assert.ok(listening.includes('this.suspendCallMic()'),
    'audible speech during listening suspends the mic');
  assert.ok(listening.includes('this.resumeCallMic()'),
    'the mic reopens when the speech ends');
});

test('double-tap Call cannot race two starts or leak a mic stream', () => {
  const start = mainTsx.slice(mainTsx.indexOf('private async startVoiceCall()'));
  assert.ok(start.includes('if (this.callStartInFlight) return;'),
    'a start in flight makes later taps no-ops');
  assert.ok(start.includes('this.callStartInFlight = true'));
  const recorder = mainTsx.slice(mainTsx.indexOf('private async startCallRecorder()'));
  assert.ok(recorder.includes('this.callStream.getTracks().forEach((t) => t.stop())'),
    'opening a new stream stops the old one first');
});

test('hanging up stops playback AND tells the agent to stop generating', () => {
  const end = mainTsx.slice(
    mainTsx.indexOf('private endVoiceCall('),
    mainTsx.indexOf('private startCallRecognition()'),
  );
  assert.ok(end.includes("JSON.stringify({ type: 'stop' })"),
    'hang-up sends the stop signal');
  assert.ok(end.includes("data: '\\x03'"), 'hang-up sends the interrupt');
  assert.ok(end.indexOf("type: 'stop'") < end.indexOf('this.stopTTS(true)'),
    'the stop signal goes out with the hang-up, not after playback teardown');
});

test('queued mid-call send is restored to the composer on dispatch failure', () => {
  const drain = mainTsx.slice(mainTsx.indexOf('private drainQueuedChatSend()'));
  assert.ok(drain.includes('this.dispatchChatTurn(queued.text, queued.attachments).then((sent)'),
    'the drain checks the dispatch result');
  assert.ok(drain.includes('this.chatInputText = queued.text'),
    'a failed dispatch puts the words back in the box');
  assert.ok(drain.includes('back in the box, ready to send again'),
    'the restore comes with a plain notice');
  const dispatch = mainTsx.slice(mainTsx.indexOf('private async dispatchChatTurn('));
  assert.ok(dispatch.includes('Promise<boolean>'), 'dispatch reports success/failure');
  assert.ok(dispatch.includes('return false'), 'dispatch reports failure');
});

test('dictation cannot start while a call owns the mic', () => {
  const tap = mainTsx.slice(mainTsx.indexOf('private async handleMicSingleTap()'));
  assert.ok(tap.includes("if (this.voiceCallState !== 'off')"),
    'the tap handler refuses mid-call');
  assert.ok(tap.includes('hang up first if you want to dictate'),
    'the refusal is plain and visible');
  const start = mainTsx.slice(mainTsx.indexOf('private async startDictation()'));
  assert.ok(start.includes("if (this.voiceCallState !== 'off')"),
    'the dictation door itself is guarded');
});

test('the Settings mic picker is wired into call capture', () => {
  assert.ok(mainTsx.includes('private callAudioConstraints()'),
    'a shared constraints builder exists');
  assert.ok(mainTsx.includes('constraints.deviceId = { exact: deviceId }'),
    'the chosen deviceId is passed to getUserMedia');
  const recorder = mainTsx.slice(mainTsx.indexOf('private async startCallRecorder()'));
  assert.ok(recorder.includes('audio: this.callAudioConstraints()'),
    'the call recorder uses the chosen device');
});

test('tts mode persists through the config path and reaches the agent', () => {
  assert.ok(serverJs.includes("'tts_mode'"), 'tts_mode is an allowlisted config key');
  const setter = mainTsx.slice(mainTsx.indexOf('public setTtsMode('));
  assert.ok(setter.includes('tts_mode: mode'), 'the mode is POSTed to /api/config');
  assert.ok(setter.includes("localStorage.setItem('project_lumin_tts_mode', mode)"),
    'the mode persists locally too');
  assert.ok(voiceSettingsTs.includes('host.setTtsMode'),
    'the picker routes through the host setter');
});

test('"just the short version" actually shortens what is spoken on web', async () => {
  const { shortenForSpeech } = await import('../.test-services/speech-utils.js');
  assert.equal(
    shortenForSpeech('First sentence here. Second one follows with more detail.'),
    'First sentence here.',
  );
  assert.equal(shortenForSpeech(''), '');
  assert.ok(shortenForSpeech('word '.repeat(100)).length <= 160,
    'a run-on sentence is still capped');
  assert.ok(mainTsx.includes("this.ttsMode === 'short' ? shortenForSpeech(text) : text"),
    'whole-reply playback applies the short form');
  assert.ok(mainTsx.includes('shortSpeechSpokenThisTurn'),
    'streamed speech speaks only the first sentence in short mode');
});

test('wake/sleep matching is word-boundary based (behavior)', async () => {
  const { containsPhrase, containsSleepCommand } = await import('../.test-services/speech-utils.js');
  assert.equal(containsPhrase('illumination is pretty', 'lumin'), false,
    '"illumination" does not wake the assistant');
  assert.equal(containsPhrase('hey lumin, what time is it', 'lumin'), true);
  assert.equal(containsPhrase('lumin, wake up', 'wake up'), true);
  assert.equal(containsSleepCommand("i'll sleep on it", 'standby'), false,
    '"I\'ll sleep on it" is not a sleep command');
  assert.equal(containsSleepCommand('computer, go to sleep', 'standby'), true);
  assert.equal(containsSleepCommand('standby', 'standby'), true);
  // The controller uses the helpers, not raw substring includes.
  assert.ok(mainTsx.includes('containsSleepCommand(lowerFinal, this.sleepCommandWord)'));
  assert.ok(mainTsx.includes('containsPhrase(lowerFinal, w)'));
  assert.ok(!mainTsx.includes("lowerFinal.includes(w) || lowerInterim.includes(w)"),
    'the substring matcher is gone');
});

test('web TTS picker tells the truth: the web voice is a cloud voice', () => {
  assert.ok(voiceSettingsTs.includes('every voice here is a Microsoft cloud voice'),
    'the Settings picker discloses the cloud voice');
  assert.ok(!voiceSettingsTs.includes('On this computer (Piper, works offline)'),
    'the false "on this computer" optgroup is gone');
  assert.ok(!statusBarTs.includes("label: 'On this computer (Piper)'"),
    'the status-bar picker drops the local claim too');
  assert.ok(statusBarTs.includes('cloud voices in the web app'),
    'the status-bar group is labeled as cloud');
  // And the server honors the cloud-fallback setting instead of
  // silently serving cloud audio when the user turned it off.
  assert.ok(serverJs.includes('TTS_DEFAULT_ALLOW_CLOUD_FALLBACK = false'),
    'the server default matches the agent runtime default (False — local-first, cloud only as an opted-in fallback; Dec 27, 2026 re-audit V2)');
  assert.ok(serverJs.includes("res.set('X-Lumin-Tts-Engine', 'microsoft-edge-cloud')"),
    'the TTS endpoint discloses its engine on every response');
});

test('offline mode label claims only what offline mode guarantees', () => {
  assert.ok(!advancedTs.includes('even the speaking voice stays on this machine'),
    'the overclaim is gone');
  assert.ok(advancedTs.includes('no cloud brains, no web search'),
    'the label names the real guarantees');
  assert.ok(advancedTs.includes('the voice in this web app is a cloud voice'),
    'the web-voice catch is stated honestly');
});

test('models: timeouts are sane and a busy Ollama is not called offline', () => {
  assert.ok(serverJs.includes('OLLAMA_TAGS_TIMEOUT_MS = 8000'),
    'the tags timeout is no longer 1.2s');
  assert.ok(!serverJs.includes('controller.abort(), 1200'),
    'the old 1.2s abort is gone');
  assert.ok(serverJs.includes("status = err && (err.name === 'AbortError'"),
    'a timeout is classified as busy, not offline');
  assert.ok(serverJs.includes('Ollama is busy or slow to answer'),
    'the /api/models reason is honest about a timeout');
});

test('models: "Load now" verifies the model is loaded before claiming success', () => {
  const load = serverJs.slice(serverJs.indexOf("app.post('/api/models/load'"));
  assert.ok(load.includes("fetch(`${ollamaHost}/api/ps`)"),
    'the load endpoint checks /api/ps after the generate call');
  assert.ok(load.includes("status: 'not-loaded'"),
    'an unverified load reports failure');
  assert.ok(!load.includes("status: 'requested'"),
    'the old fake-success status is gone');
  assert.ok(modelSettingsTs2.includes("data.status === 'loaded'"),
    'the UI only marks the model loaded on a verified success');
});

test('models: switch validates the lock against the installed list', () => {
  const sw = serverJs.slice(serverJs.indexOf("app.post('/api/models/switch'"));
  assert.ok(sw.includes('installedTags.some'),
    'the switch checks the installed models');
  assert.ok(sw.includes('is not an installed model on this computer'),
    'an unknown name is rejected with a clear error');
  assert.ok(sw.indexOf('installedTags.some') < sw.indexOf('saveActiveModelConfig'),
    'validation runs before the lock is saved');
});

test('settings backup carries every managed setting, not just the visualizer', () => {
  assert.ok(mainTsx.includes('collectSettingsBackup()'), 'a real backup builder exists');
  assert.ok(mainTsx.includes("key.startsWith('project_lumin_')"),
    'every browser-managed setting rides along');
  assert.ok(mainTsx.includes('serverConfig'), 'the server config part is included');
  assert.ok(mainTsx.includes('lookSound: this.collectLookSoundSettings()'),
    'the Look & Sound set is included');
  assert.ok(!mainTsx.includes('mcp_api_keys'),
    'API keys are never written into a backup');
});

test('settings import validates shape and persists through the save paths', () => {
  assert.ok(mainTsx.includes('isValidSettingsBackup'),
    'import validates the file shape');
  assert.ok(mainTsx.includes('That file is not a Lumin settings backup — nothing was changed.'),
    'a wrong-shaped file gets a plain error and changes nothing');
  const apply = mainTsx.slice(mainTsx.indexOf('private async applySettingsBackup'));
  assert.ok(apply.includes('this.persistLookSoundSettings()'),
    'imported Look & Sound values are persisted');
  assert.ok(apply.includes("await fetch('/api/config'"),
    'imported server config goes through the config save path');
  assert.ok(apply.includes('BACKUP_SERVER_CONFIG_KEYS'),
    'only allowlisted server keys can ride an import');
});

test('reset everything clears cloud keys server-side and states the full-access limit', () => {
  assert.ok(serverJs.includes("app.post('/api/config/reset-managed'"),
    'a real reset endpoint exists');
  assert.ok(serverJs.includes('config.mcp_api_keys = {}'),
    'reset clears the saved cloud/API keys');
  assert.ok(serverJs.includes('untouchedBlockedKeys'),
    'the reset response names what it cannot touch');
  const reset = mainTsx.slice(mainTsx.indexOf('private resetConfig()'));
  assert.ok(reset.includes("fetch('/api/config/reset-managed'"),
    'the reset button calls the server reset');
  assert.ok(reset.includes('this.persistLookSoundSettings()'),
    'the browser side re-saves defaults after clearing');
});

test('look & sound settings persist across restart', () => {
  assert.ok(mainTsx.includes('LOOK_SOUND_FIELDS'), 'the persisted field set exists');
  assert.ok(mainTsx.includes('private restoreLookSoundSettings()'),
    'the set is restored on load');
  assert.ok(mainTsx.includes('private persistLookSoundSettings()'),
    'the set is saved on change');
  const updated = mainTsx.slice(mainTsx.indexOf('protected updated(changedProperties'));
  assert.ok(updated.includes('this.persistLookSoundSettings()'),
    'any Look & Sound change persists immediately');
  assert.ok(mainTsx.includes('this.restoreLookSoundSettings()'),
    'firstUpdated restores the saved look');
});

test('mcp and dry-run toggles never fake-flip while the agent is disconnected', () => {
  const mcp = mainTsx.slice(mainTsx.indexOf('public setMcpEnabled('));
  assert.ok(mcp.includes('if (!this.agentConnectionOpen())'),
    'the MCP setter checks the connection first');
  assert.ok(!mcp.slice(0, 700).includes('this.isMcpEnabled = on'),
    'the MCP setter no longer flips local state optimistically');
  const dry = mainTsx.slice(mainTsx.indexOf('public setDryRunEnabled('));
  assert.ok(dry.includes('if (!this.agentConnectionOpen())'),
    'the dry-run setter checks the connection first');
  assert.ok(advancedTs.includes('isAgentConnected'),
    'the toggles disable with a not-connected note in the UI');
});

test('no settings copy calls the assistant "its" anymore', () => {
  for (const [name, src] of Object.entries({
    mainTsx, advancedTs, voiceSettingsTs, cloudBrainSettingsTs, contextSkillsTs,
    modelSettings: modelSettingsTs2,
  })) {
    assert.ok(!src.includes('Its name'), `${name} has no "Its name" label`);
    assert.ok(!src.includes('its name'), `${name} has no "its name" label`);
  }
  assert.ok(cloudBrainSettingsTs.includes("The AI's name"),
    'the About You name block uses "The AI\'s name"');
  assert.ok(cloudBrainSettingsTs.includes("<span>AI's name</span>"),
    'the name field label uses "AI\'s name"');
  assert.ok(modelSettingsTs2.includes("The AI's name & picture"));
});

test('dead LLM command template setting is removed', () => {
  // Nothing in the runtime ever read llmCommandTemplate — the input
  // claimed to drive the agent's execution pipeline and did not
  // persist. The audit removed the control and the state.
  assert.ok(!modelSettingsTs.includes('llm-cmd-input'));
  assert.ok(!modelSettingsTs.includes('llmCommandTemplate'));
  assert.ok(!mainTsx.includes('llmCommandTemplate'));
});
