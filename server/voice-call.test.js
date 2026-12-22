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

// --- Visualizer: agent voice only + manual quality ------------------

test('visualizer animation reads only the output (agent voice) analyser', () => {
  const anim = visualTsx.slice(visualTsx.indexOf('private animation()'));
  assert.ok(!anim.includes('this.inputAnalyser.update()'),
    'animation must not sample the microphone analyser');
  assert.ok(!anim.includes('isTTSActive ? outputSum : inputSum'));
  assert.ok(!anim.includes('Math.max(this.inputAnalyser'));
  assert.ok(anim.includes('this.outputAnalyser'));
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
  assert.ok(interfaceSettingsTs.includes('Visualizer particles'));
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
  assert.ok(body.includes("'/api/config'"), 'the config POST remains the sync');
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
// The machine is a self-contained TS module; Node imports it directly
// (type stripping), so these pin real behavior, not just wiring.

const { VoiceCallMachine } = await import('../src/services/voice-call-machine.ts');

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

test('dead LLM command template setting is removed', () => {
  // Nothing in the runtime ever read llmCommandTemplate — the input
  // claimed to drive the agent's execution pipeline and did not
  // persist. The audit removed the control and the state.
  assert.ok(!modelSettingsTs.includes('llm-cmd-input'));
  assert.ok(!modelSettingsTs.includes('llmCommandTemplate'));
  assert.ok(!mainTsx.includes('llmCommandTemplate'));
});
