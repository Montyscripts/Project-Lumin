// Source-wiring tests for the Dec 17, 2026 avatar profile popup,
// the top-left brand avatar, and the PRESERVATION of the brand's
// multi-click unrestricted-mode unlock — run with:
//   node --test server/avatar-popup.test.js
// No server, no network: these read the sources and pin the wiring
// that only shows up live (clicking a chat avatar opens a centered
// large profile view; the brand shows the avatar left of the name;
// the brand's 5-click unlock pattern is untouched).

import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => readFileSync(join(root, rel), 'utf8');

const mainTsx = read('src/main.tsx');

// --- Popup state and handlers ---------------------------------------

test('popup state tracks which side is being viewed', () => {
  assert.ok(mainTsx.includes('avatarPopupSpeaker'));
  assert.ok(mainTsx.includes('openAvatarPopup(speaker'));
  assert.ok(mainTsx.includes('closeAvatarPopup()'));
});

test('chat avatars are clickable and open the popup for their side', () => {
  assert.ok(mainTsx.includes('this.openAvatarPopup(speaker)'));
  // The click must not bubble into surrounding click targets (the
  // brand handler, message actions) — it stops propagation first.
  assert.ok(mainTsx.includes('e.stopPropagation(); this.openAvatarPopup(speaker)'));
});

// --- Popup rendering -------------------------------------------------

test('popup renders a centered overlay that closes on backdrop click', () => {
  assert.ok(mainTsx.includes('renderAvatarPopup()'));
  assert.ok(mainTsx.includes('avatar-popup-overlay'));
  assert.ok(mainTsx.includes('@click=${this.closeAvatarPopup}'));
  assert.ok(mainTsx.includes('avatar-popup-card'));
});

test('popup shows the large avatar and the side display name', () => {
  assert.ok(mainTsx.includes('renderAvatarLarge(speaker)'));
  assert.ok(mainTsx.includes('avatar-popup-name'));
  // The assistant side shows the unified display name; the user
  // side shows the user's own display name.
  assert.ok(mainTsx.includes("speaker === 'user' ? (this.userName || 'You') : this.assistantDisplayName"));
});

test('large avatar reads the same state as the small chat avatars', () => {
  // renderAvatarLarge must draw from userAvatar / systemAvatar —
  // the exact values renderAvatarIcon renders — for both the
  // glyph icons and uploaded images (data: URLs).
  const largeStart = mainTsx.indexOf('renderAvatarLarge(speaker');
  const largeBody = mainTsx.slice(largeStart, largeStart + 1600);
  assert.ok(largeBody.includes('this.userAvatar'));
  assert.ok(largeBody.includes('this.systemAvatar'));
  assert.ok(largeBody.includes("avatar.startsWith('data:image/')"));
});

test('popup renders at the app root and Escape closes it', () => {
  assert.ok(mainTsx.includes('this.avatarPopupSpeaker ? this.renderAvatarPopup() :'));
  assert.ok(mainTsx.includes("e.key === 'Escape' && this.avatarPopupSpeaker"));
});

// --- Top-left brand avatar ------------------------------------------

test('brand shows the assistant avatar LEFT of the name', () => {
  const brandStart = mainTsx.indexOf('class="nav-brand-compact"');
  assert.ok(brandStart >= 0);
  const brandBlock = mainTsx.slice(brandStart, brandStart + 600);
  const avatarIdx = brandBlock.indexOf("renderAvatarIcon('ai')");
  const titleIdx = brandBlock.indexOf('brand-title-compact');
  assert.ok(avatarIdx >= 0, 'brand renders the assistant avatar');
  assert.ok(titleIdx >= 0, 'brand renders the title');
  assert.ok(avatarIdx < titleIdx, 'avatar comes before (left of) the name');
});

// --- Preservation: the brand unlock interaction is untouched --------

test('brand keeps its original click handler binding', () => {
  assert.ok(mainTsx.includes('@click=${this.handleLuminTitleClick}'));
});

test('unlock still needs 5 clicks inside 2.5 seconds', () => {
  assert.ok(mainTsx.includes('handleLuminTitleClick(e: MouseEvent)'));
  assert.ok(mainTsx.includes('now - t < 2500'));
  assert.ok(mainTsx.includes('this.luminClickTimestamps.length >= 5'));
  assert.ok(mainTsx.includes('this.triggerLuminEasterEgg()'));
});

test('unlock still toggles unrestricted mode with its effects', () => {
  assert.ok(mainTsx.includes('triggerLuminEasterEgg()'));
  assert.ok(mainTsx.includes('const isUnlocking = !this.unrestrictedMode'));
  assert.ok(mainTsx.includes('await this.setUnrestrictedMode(isUnlocking)'));
  // And a normal single click still just navigates to the Voice tab.
  assert.ok(mainTsx.includes("this.luminClickTimestamps.length === 1 && this.currentTab !== 'voice'"));
  assert.ok(mainTsx.includes("this.switchTab('voice')"));
});
