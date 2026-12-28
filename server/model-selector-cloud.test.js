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

test('model selector offers all four cloud providers as locks', () => {
  for (const lock of ['cloud_brain:gemini', 'cloud_brain:openai', 'cloud_brain:anthropic', 'cloud_brain:deepseek']) {
    assert.ok(selectorTs.includes(lock), `selector is missing ${lock}`);
  }
  for (const label of ['Gemini', 'ChatGPT', 'Claude', 'DeepSeek']) {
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
  for (const slot of ['cloud_brain', 'cloud_openai', 'cloud_anthropic', 'cloud_deepseek']) {
    assert.ok(serverJs.includes(slot), `server is missing the ${slot} key slot`);
  }
});

test('DeepSeek is wired like the other providers (Dec 27, 2026)', () => {
  assert.ok(serverJs.includes("deepseek: 'cloud_deepseek'"), 'server is missing the DeepSeek key slot');
  assert.ok(serverJs.includes("deepseek: 'deepseek-chat'"), 'server is missing the DeepSeek default model');
  assert.ok(serverJs.includes("deepseek: 'DeepSeek'"), 'server is missing the DeepSeek label');
  assert.ok(serverJs.includes("'deepseek'"), 'set-key must forward the deepseek provider');
  assert.ok(cloudSettingsTs.includes("id: 'deepseek'"), 'settings section is missing DeepSeek');
  assert.ok(cloudSettingsTs.includes('value="deepseek"'), 'settings provider dropdown is missing DeepSeek');
  assert.ok(mainTsx.includes('Cloud Brain (DeepSeek)'), 'main.tsx cannot display a DeepSeek lock');
});

test('offline mode is a real config key, not a TTS-only flag (Dec 27, 2026)', () => {
  assert.ok(serverJs.includes("'offline_mode'"), 'server config allowlist is missing offline_mode');
  assert.ok(mainTsx.includes('public async setOfflineMode'), 'main.tsx is missing setOfflineMode');
  assert.ok(mainTsx.includes("JSON.stringify({ offline_mode: val })"), 'setOfflineMode must POST offline_mode to /api/config');
});

test('catalog models never claim to be installed (Dec 27, 2026)', () => {
  assert.ok(!serverJs.includes('isRunning ? false : true'),
    'server still claims catalog models are installed when Ollama is offline');
  const catalog = selectorTs.slice(0, selectorTs.indexOf('const CLOUD_PROVIDERS'));
  assert.ok(!catalog.includes('isInstalled: true'),
    'the fallback catalog in the selector still claims models are installed');
});

test('set-key forwards the provider so keys land in their own slot', () => {
  assert.ok(serverJs.includes('payload.provider = provider'));
});

test('cloud brain settings saves one key per provider', () => {
  assert.ok(cloudSettingsTs.includes('host.saveCloudBrainKey(key, provider)'));
  for (const id of ["id: 'gemini'", "id: 'openai'", "id: 'anthropic'", "id: 'deepseek'"]) {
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

test('per-message model attribution + real clear chat are wired (Dec 27, 2026)', () => {
  const threadsManagerTs = read('src/services/threads-manager.ts');
  const threadsJs = read('server/threads.js');
  const statusBarTs = read('src/components/status-bar.ts');
  // Attribution: captured live, stamped on the message, persisted on
  // the thread, restored with history, rendered as a quiet tag.
  assert.ok(mainTsx.includes('this.turnModel = structuredStatus.model'), 'agent_thinking must capture the answering model');
  assert.ok(mainTsx.includes('model: answeredBy'), 'completed messages must carry the answering model');
  assert.ok(mainTsx.includes('setLastAssistantMessageModel(threadId, answeredBy)'), 'the model must persist to the thread store');
  assert.ok(mainTsx.includes('msg-model-tag'), 'restored/live messages must render the model tag');
  assert.ok(threadsManagerTs.includes('model?: string'), 'thread messages must carry the model field');
  assert.ok(threadsJs.includes('export function setLastAssistantMessageModel'), 'server threads must stamp the model');
  assert.ok(serverJs.includes('/api/threads/:id/messages/last-assistant-model'), 'server must expose the stamp endpoint');
  // Clear chat: server-side clear + agent /forget, not a local-only wipe.
  assert.ok(mainTsx.includes('private async clearCurrentChat'), 'main.tsx is missing clearCurrentChat');
  assert.ok(mainTsx.includes('await clearThreadMessages(threadId)'), 'clear chat must clear the server thread');
  assert.ok(serverJs.includes('/api/threads/:id/messages/clear'), 'server must expose the clear endpoint');
  // Raw agent errors never render in the status ribbon.
  assert.ok(!statusBarTs.includes('${this.agentErrorMessage}\n'), 'status bar still renders the raw error text');
  assert.ok(statusBarTs.includes('Something hiccuped on my end'), 'status bar must show the plain-language error line');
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
