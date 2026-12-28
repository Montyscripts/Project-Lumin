// Wiring pins for the Dec 27, 2026 verification re-audit MOP-UP round
// — run with: node --test server/mopup-wiring.test.js
// No server, no network: these read the sources and pin the fixes
// that only show up live (server gates, config defaults, the shared
// turn-completion path in the client).

import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => readFileSync(join(root, rel), 'utf8');

const serverJs = read('server.js');
const mainTsx = read('src/main.tsx');
const modelSection = read('src/components/settings/model-settings-section.ts');
const privacySection = read('src/components/settings/advanced-settings-section.ts');
const exampleCfg = JSON.parse(read('agent_config.example.json'));
// The shipped defaults ARE the example config. The live
// agent_config.json is personal state (gitignored, absent from a
// fresh clone) and must never be read by a test.

// --- F10: the stated 100MB upload limit must be the real limit ------

test('F10: upload routes get a body parser sized for the 100MB claim', () => {
  const bigParser = serverJs.indexOf("express.json({ limit: '150mb' })");
  const globalParser = serverJs.indexOf("express.json({ limit: '10mb' })");
  assert.ok(bigParser >= 0, 'a 150mb JSON parser exists');
  assert.ok(serverJs.includes("app.use('/api/upload', uploadJsonParser)"));
  assert.ok(serverJs.includes("app.use('/api/upload-batch', uploadJsonParser)"));
  assert.ok(bigParser < globalParser, 'upload parser mounts before the global 10mb cap');
});

// --- V1: /api/tts honors tts_engine and offline_mode ----------------

test('V1: /api/tts refuses under Offline Mode', () => {
  const ttsRoute = serverJs.slice(serverJs.indexOf("app.post('/api/tts'"));
  assert.ok(ttsRoute.includes('cfg.offline_mode === true'));
});

test('V1: /api/tts refuses when the local Piper engine is picked', () => {
  const ttsRoute = serverJs.slice(serverJs.indexOf("app.post('/api/tts'"));
  assert.ok(ttsRoute.includes("'local_piper'"));
  assert.ok(ttsRoute.includes('local Piper voice is picked'));
});

// --- V2: local-first defaults everywhere ----------------------------

test('V2: example config reverted to cloud-fallback opt-in (false)', () => {
  assert.equal(exampleCfg.tts_allow_cloud_fallback, false);
});

test('V2: server TTS default is local-first (false)', () => {
  assert.ok(serverJs.includes('const TTS_DEFAULT_ALLOW_CLOUD_FALLBACK = false;'));
});

test('V2: reset defaults restore cloud fallback to false', () => {
  assert.ok(serverJs.includes('tts_allow_cloud_fallback: false,'));
});

// --- V3: shipped config pairing is coherent --------------------------

test('V3: shipped local_piper engine is paired with a Piper voice name', () => {
  if (exampleCfg.tts_engine === 'local_piper') {
    assert.ok(
      !/Neural$/i.test(String(exampleCfg.tts_voice || '')),
      'an Edge "Neural" voice name can never resolve as a Piper model');
    assert.ok(String(exampleCfg.tts_voice).includes('_'),
      'Piper voice names look like en_US-lessac-medium');
  }
  // Whatever engine the shipped defaults name, the shipped default
  // voice must be a Piper-resolvable model name — the V3 bug was a
  // shipped config pairing the local engine with an Edge voice.
  assert.ok(String(exampleCfg.tts_voice).includes('_'),
    'Piper voice names look like en_US-lessac-medium');
  assert.ok(
    !/Neural$/i.test(String(exampleCfg.tts_voice || '')),
    'the shipped default voice can never be an Edge "Neural" name');
});

// --- M5: model downloads are offline-gated on both doors -------------

test('M5: /api/models/pull refuses while Offline Mode is on', () => {
  const pullRoute = serverJs.slice(
    serverJs.indexOf("app.post('/api/models/pull'"),
    serverJs.indexOf("app.post('/api/models/pull'") + 3000);
  assert.ok(pullRoute.includes('offline_mode'));
  assert.ok(pullRoute.includes('Offline Mode is on'));
});

test('M5: the download confirm handler checks offlineMode first', () => {
  const handler = mainTsx.slice(mainTsx.indexOf('handleConfirmModelDownload'));
  assert.ok(handler.slice(0, 1500).includes('this.offlineMode'));
});

// --- V4/V5: one shared turn-completion path --------------------------

test('V5: a shared completeChatTurn path exists and clears generation state', () => {
  const fn = mainTsx.slice(mainTsx.indexOf('private completeChatTurn()'));
  const body = fn.slice(0, 900);
  assert.ok(body.includes('this.isGeneratingResponse = false'));
  assert.ok(body.includes('this.drainQueuedChatSend()'));
});

test('V5: the empty/[META]-only reply branch completes the turn', () => {
  // The else branch paired with the display-text branch must call
  // the shared completion path — previously it did nothing and the
  // spinner never cleared.
  const occurrences = mainTsx.split('this.completeChatTurn()').length - 1;
  assert.ok(occurrences >= 2, 'reply branch + empty branch both complete');
});

test('V4: ws.onclose clears generation state and restores a held message', () => {
  const onclose = mainTsx.slice(mainTsx.indexOf('ws.onclose = () =>'));
  const body = onclose.slice(0, 2600);
  assert.ok(body.includes('this.isGeneratingResponse = false'));
  assert.ok(body.includes('isLoading'));
  assert.ok(body.includes('restoreQueuedChatSend'));
});

// --- "Your name" reaches the agent -----------------------------------

test('user_name is writable through the config API allowlist', () => {
  assert.ok(serverJs.includes("'user_name',"));
});

test('the server syncs user_name into the USER.md profile', () => {
  assert.ok(serverJs.includes('function syncUserNameToProfile'));
  assert.ok(serverJs.includes("syncUserNameToProfile(updates.user_name)"));
  assert.ok(serverJs.includes("lumin_context', 'USER.md'"));
});

test('the Settings name field saves through the host bridge', () => {
  assert.ok(modelSection.includes('saveUserName'));
  assert.ok(mainTsx.includes('public saveUserName('));
  assert.ok(mainTsx.includes("body: JSON.stringify({ user_name: name })"));
});

test('reset clears the dryrun key too (reset honesty)', () => {
  assert.ok(serverJs.includes('dryrun: false,'));
});

// --- Low: backup copy discloses that keys are excluded ---------------

test('backup copy states API keys are not in the backup file', () => {
  assert.ok(privacySection.includes('API keys are NOT in the backup'));
});
