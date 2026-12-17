// Source-wiring tests for the Dec 16, 2026 fix round — run with:
//   node --test server/model-selector-cloud.test.js
// No server, no network: these read the built sources and pin the
// wiring that only shows up live (the selector's cloud rows, the
// per-provider key slots, the chat-history restore, and the complete
// removal of Whisper Mode).

import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => readFileSync(join(root, rel), 'utf8');

const serverJs = read('server.js');
const mainTsx = read('src/main.tsx');
const selectorTs = read('src/components/model-selector.ts');
const cloudSettingsTs = read('src/components/settings/cloud-brain-settings-section.ts');
const voiceSettingsTs = read('src/components/settings/voice-settings-section.ts');
const wsTs = read('src/services/agent-websocket.ts');

test('model selector offers all three cloud providers as locks', () => {
  for (const lock of ['cloud_brain:gemini', 'cloud_brain:openai', 'cloud_brain:anthropic']) {
    assert.ok(selectorTs.includes(lock), `selector is missing ${lock}`);
  }
  for (const label of ['Gemini', 'ChatGPT', 'Claude']) {
    assert.ok(selectorTs.includes(`label: '${label}'`), `selector is missing the ${label} row`);
  }
});

test('switchModel special-cases cloud locks (no Ollama lookup, no pull)', () => {
  assert.ok(selectorTs.includes("raw.startsWith('cloud_brain')"));
  const switchFn = selectorTs.slice(selectorTs.indexOf('public async switchModel'));
  const cloudBranch = switchFn.indexOf("raw.startsWith('cloud_brain')");
  const installedLookup = switchFn.indexOf('this.models.find');
  assert.ok(cloudBranch !== -1 && installedLookup !== -1 && cloudBranch < installedLookup,
    'the cloud branch must run before the installed-model lookup');
});

test('/api/models reports per-provider cloud brain state', () => {
  assert.ok(serverJs.includes('cloudBrain: cloudBrainInfo'));
  assert.ok(serverJs.includes('function getCloudBrainInfo()'));
  for (const slot of ['cloud_brain', 'cloud_openai', 'cloud_anthropic']) {
    assert.ok(serverJs.includes(slot), `server is missing the ${slot} key slot`);
  }
});

test('set-key forwards the provider so keys land in their own slot', () => {
  assert.ok(serverJs.includes('payload.provider = provider'));
});

test('cloud brain settings saves one key per provider', () => {
  assert.ok(cloudSettingsTs.includes('host.saveCloudBrainKey(key, provider)'));
  for (const id of ["id: 'gemini'", "id: 'openai'", "id: 'anthropic'"]) {
    assert.ok(cloudSettingsTs.includes(id), `settings section is missing ${id}`);
  }
});

test('main.tsx maps cloud locks to display names', () => {
  assert.ok(mainTsx.includes('function cloudLockDisplay'));
  assert.ok(mainTsx.includes('Cloud Brain (ChatGPT)'));
  assert.ok(mainTsx.includes('Cloud Brain (Claude)'));
});

test('chat history is restored on load and on thread switch', () => {
  assert.ok(mainTsx.includes('private async restoreChatHistory'));
  assert.ok(mainTsx.includes('void this.restoreChatHistory();'), 'firstUpdated must restore on load');
  const openFn = mainTsx.slice(mainTsx.indexOf('private async openThreadById'));
  assert.ok(openFn.slice(0, 800).includes('restoreChatHistory'),
    'openThreadById must load the opened thread into the chat');
  assert.ok(mainTsx.includes('syncThreadAfterTurn'), 'chat-command thread switches must sync after a turn');
  assert.ok(mainTsx.includes('mergeRestoredHistory'), 'restore must merge, not clobber in-flight turns');
});

test('Whisper Mode is gone from the server and UI', () => {
  assert.ok(!serverJs.includes('/api/whisper'), 'server still exposes /api/whisper');
  assert.ok(!serverJs.includes('LUMIN_WHISPER'), 'server still parses whisper markers');
  assert.ok(!serverJs.includes('whisper_mode_enabled'), 'server still allowlists whisper config');
  for (const [name, src] of [['main.tsx', mainTsx], ['voice settings', voiceSettingsTs], ['agent-websocket', wsTs]]) {
    const stripped = src.toLowerCase().replaceAll('faster-whisper', '').replaceAll('faster_whisper', '');
    assert.ok(!stripped.includes('whisper'), `${name} still references whisper`);
  }
});
