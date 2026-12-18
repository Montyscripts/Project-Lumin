// Tab-switch keep-alive wiring tests (Dec 16, 2026).
//
// The user: switching between tab 1 (Voice), tab 2 (Agent Workspace),
// and tab 3 (Settings) must have NO visual glitching — no flicker,
// no white flash, no layout jump — and the 3D visualizer must not
// reset/remount/reinitialize when leaving the Voice tab and coming
// back.
//
// Root causes found in src/main.tsx:
//   1. render() ternary-rendered exactly one tab surface and dropped
//      the others, so every switch unmounted the old surface and
//      mounted the new one from scratch (state rebuilt, chat and
//      terminal scroll positions lost).
//   2. All three surface root classes carried
//      `animation: surfaceFadeIn 0.14s`, which replayed on every
//      remount — the visible flicker.
//   3. renderVisualizerStage() returned `nothing` in the Agent tab's
//      'hidden' visualizer mode and swapped the
//      <gdm-live-audio-visuals-3d> element out in 'minimal' mode;
//      disconnecting that component runs its full WebGL teardown
//      (renderer.dispose + forceContextLoss), so returning to the
//      Voice tab reinitialized the orb from scratch.
//
// Fix: surfaces are mounted the first time their tab is visited and
// then only hidden/shown via a .tab-keepalive wrapper ([hidden] ->
// display:none), the surfaceFadeIn animation is off the surface
// classes, and the visualizer stage + element are always rendered —
// the pre-existing .vis-hidden / .vis-minimal CSS rules do the
// hiding. These tests pin that wiring in the source, in the style of
// server/voice-call.test.js.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const SRC = readFileSync(join(here, '..', 'src', 'main.tsx'), 'utf8');

test('tab surfaces are keep-alive: mounted once visited, hidden with [hidden], never ternary-unmounted', () => {
  assert.match(SRC, /visitedTabs = new Set<string>/);
  assert.match(SRC, /this\.visitedTabs\.add\(tab\)/);
  for (const tab of ['voice', 'agent', 'settings']) {
    assert.match(
      SRC,
      new RegExp(`visitedTabs\\.has\\('${tab}'\\) \\? html\`<div class="tab-keepalive" \\?hidden=\\$\\{this\\.currentTab !== '${tab}'\\}>`),
      `surface for ${tab} must render inside a keep-alive wrapper`,
    );
  }
  // The old unmount-on-switch ternaries are gone.
  assert.doesNotMatch(SRC, /currentTab === 'voice' \? this\.renderVoiceModeOverlay\(\) : ''/);
  assert.doesNotMatch(SRC, /currentTab === 'agent' \? this\.renderAgentModeSurface\(\) : ''/);
  assert.doesNotMatch(SRC, /currentTab === 'settings' \? this\.renderSettingsModeSurface\(\) : ''/);
});

test('keep-alive CSS hides with display:none and stays layout-transparent when shown', () => {
  assert.match(SRC, /\.tab-keepalive \{\s*display: contents;/);
  assert.match(SRC, /\.tab-keepalive\[hidden\] \{\s*display: none !important;/);
});

test('tab surfaces no longer replay the surfaceFadeIn entry animation', () => {
  for (const cls of ['voice-mode-overlay', 'agent-workspace-surface', 'settings-workspace-surface']) {
    const ruleStart = SRC.indexOf(`.${cls} {`);
    assert.notEqual(ruleStart, -1, `${cls} rule exists`);
    const rule = SRC.slice(ruleStart, SRC.indexOf('}', ruleStart));
    assert.doesNotMatch(rule, /animation: surfaceFadeIn/, `${cls} must not animate on mount`);
  }
});

test('visualizer stage never unmounts: no `return nothing` for the hidden mode', () => {
  const stageStart = SRC.indexOf('private renderVisualizerStage');
  assert.notEqual(stageStart, -1);
  const stage = SRC.slice(stageStart, SRC.indexOf('private render', stageStart + 10) > stageStart
    ? SRC.indexOf('private render', stageStart + 10)
    : stageStart + 20000);
  assert.doesNotMatch(stage, /return nothing;/);
  assert.doesNotMatch(SRC, /agentVisMode === 'minimal'\) \? '' : html`/);
});

test('the 3D visualizer element is rendered exactly once in main.tsx', () => {
  const opens = SRC.match(/<gdm-live-audio-visuals-3d/g) || [];
  assert.equal(opens.length, 1);
  // The CSS rules that hide it (instead of removing it) still exist.
  assert.match(SRC, /\.visualizer-stage\.mode-agent\.vis-hidden \{\s*display: none !important;/);
  assert.match(SRC, /\.visualizer-stage\.mode-agent\.vis-minimal gdm-live-audio-visuals-3d \{\s*display: none !important;/);
});
