// Behavior + source-wiring tests for the Dec 17, 2026 assistant
// name live-sync and name unification — run with:
//   node --test server/assistant-name-sync.test.js
// No server, no network: the behavior tests import the pure
// assistant-name-sync module and exercise the [NAME SHIFT] marker
// parser directly; the wiring tests read the sources and pin the
// unification that only shows up live (one name state behind the
// title, the chat speaker labels, both Settings fields, and the
// legacy localStorage read-compat).

import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => readFileSync(join(root, rel), 'utf8');

const mainTsx = read('src/main.tsx');
const modelSection = read('src/components/settings/model-settings-section.ts');
const cloudSection = read('src/components/settings/cloud-brain-settings-section.ts');

const { parseAssistantNameShift } = await import(
  '../src/services/assistant-name-sync.ts'
);

// --- Marker parsing ---------------------------------------------------

test('parses a bare name-shift marker line', () => {
  assert.equal(
    parseAssistantNameShift(
      ">>> [NAME SHIFT]: Assistant name changing to 'Monty'"),
    'Monty');
});

test('parses a marker embedded in a larger output chunk', () => {
  const chunk = [
    '>>> [HYBRID ROUTER]: Task=\'other\' -> Platform=OLLAMA Model=dolphin3:latest',
    ">>> [NAME SHIFT]: Assistant name changing to 'Monty'",
    'Agent Response: Done — I\'ll go by Monty from now on.',
  ].join('\n');
  assert.equal(parseAssistantNameShift(chunk), 'Monty');
});

test('keeps multi-word names intact', () => {
  assert.equal(
    parseAssistantNameShift(
      ">>> [NAME SHIFT]: Assistant name changing to 'Sir Reginald'"),
    'Sir Reginald');
});

test('marker match is case-insensitive', () => {
  assert.equal(
    parseAssistantNameShift(
      ">>> [name shift]: assistant name changing to 'Nova'"),
    'Nova');
});

test('ignores other markers and plain output', () => {
  assert.equal(
    parseAssistantNameShift(
      ">>> [SYSTEM SHIFT]: Visualizer theme changing to 'matrix'"),
    null);
  assert.equal(parseAssistantNameShift('Agent Response: hello'), null);
  assert.equal(parseAssistantNameShift(''), null);
});

test('an empty quoted name is no marker', () => {
  assert.equal(
    parseAssistantNameShift(
      ">>> [NAME SHIFT]: Assistant name changing to ''"),
    null);
});

// --- Wiring: the host applies the marker to the one name state --------

test('host imports the parser and applies it in the output handler', () => {
  assert.ok(mainTsx.includes("from './services/assistant-name-sync'"));
  assert.ok(mainTsx.includes('parseAssistantNameShift(cleanData)'));
  assert.ok(mainTsx.includes('this.syncAssistantNameChrome()'));
});

test('display name is the synced name, legacy only before first load', () => {
  assert.ok(mainTsx.includes('legacySystemName'));
  assert.ok(
    mainTsx.includes('!this.assistantSettingsLoaded ? this.legacySystemName'));
});

test('legacy name is adopted and persisted on load, not snapped back', () => {
  assert.ok(mainTsx.includes('if (!this.assistantName && this.legacySystemName)'));
});

// --- Wiring: both Settings fields edit the one name -------------------

test('legacy field is bound to the unified name state and save flow', () => {
  assert.ok(modelSection.includes('host.assistantName'));
  assert.ok(modelSection.includes('previewAssistantName'));
  assert.ok(modelSection.includes('saveAssistantName'));
  // The legacy field no longer keeps its own localStorage copy.
  assert.ok(!modelSection.includes('project_lumin_system_name'));
});

test('cloud brain name field uses the same save flow', () => {
  assert.ok(cloudSection.includes('host.saveAssistantName'));
  assert.ok(cloudSection.includes('host.assistantDisplayName'));
});
