// Behavior + source-wiring tests for the Dec 17, 2026 chat dictation
// recording bar — run with:
//   node --test server/dictation-bar.test.js
// No server, no network: the behavior tests import the pure
// dictation-bar module and exercise the timer / merge / auto-send
// rules directly; the wiring tests read src/main.tsx and pin the
// recording-bar markup and end-of-take paths that only show up live
// (trash discards without transcribing, stop types into the box,
// send submits, failures restore the bar quietly with no red text).

import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => readFileSync(join(root, rel), 'utf8');

const mainTsx = read('src/main.tsx');

const {
  formatDictationElapsed,
  dictationElapsedSeconds,
  mergeDictatedText,
  dictationShouldAutoSend,
} = await import('../.test-services/dictation-bar.js');

// --- Timer formatting ------------------------------------------------

test('timer reads m:ss like the Muse bar', () => {
  assert.equal(formatDictationElapsed(0), '0:00');
  assert.equal(formatDictationElapsed(7), '0:07');
  assert.equal(formatDictationElapsed(59), '0:59');
  assert.equal(formatDictationElapsed(60), '1:00');
  assert.equal(formatDictationElapsed(65), '1:05');
  assert.equal(formatDictationElapsed(754), '12:34');
});

test('timer never shows nonsense', () => {
  assert.equal(formatDictationElapsed(65.9), '1:05');
  assert.equal(formatDictationElapsed(-5), '0:00');
  assert.equal(formatDictationElapsed(NaN), '0:00');
});

test('elapsed seconds come from the start timestamp', () => {
  assert.equal(dictationElapsedSeconds(1000, 1000), 0);
  assert.equal(dictationElapsedSeconds(1000, 2500), 1);
  assert.equal(dictationElapsedSeconds(1000, 61999), 60);
  assert.equal(dictationElapsedSeconds(5000, 1000), 0);
  assert.equal(dictationElapsedSeconds(NaN, 1000), 0);
});

// --- Transcript merge --------------------------------------------------

test('dictated words append after typed text with one space', () => {
  assert.equal(mergeDictatedText('', 'hello world'), 'hello world');
  assert.equal(mergeDictatedText('typed', 'spoken'), 'typed spoken');
  assert.equal(mergeDictatedText('typed ', '  spoken  '), 'typed spoken');
});

test('an empty transcript leaves the input untouched', () => {
  assert.equal(mergeDictatedText('typed', ''), 'typed');
  assert.equal(mergeDictatedText('typed', '   '), 'typed');
  assert.equal(mergeDictatedText('', ''), '');
});

// --- Auto-send rule ------------------------------------------------------

test('only the send button auto-sends, and only with real words', () => {
  assert.equal(dictationShouldAutoSend('send', 'hello'), true);
  assert.equal(dictationShouldAutoSend('send', '   '), false);
  assert.equal(dictationShouldAutoSend('send', ''), false);
  assert.equal(dictationShouldAutoSend('input', 'hello'), false);
  assert.equal(dictationShouldAutoSend('discard', 'hello'), false);
});

// --- Recording bar wiring in src/main.tsx --------------------------------

test('the recording bar replaces the input row while capturing', () => {
  assert.match(mainTsx, /this\.dictationRecording\s*\?/);
  assert.match(mainTsx, /input-wrapper dictation-bar/);
  assert.match(mainTsx, /dictation-discard-btn/);
  assert.match(mainTsx, /dictation-stop-btn/);
  assert.match(mainTsx, /dictation-send-btn/);
  assert.match(mainTsx, /dictation-rec-dot/);
  assert.match(mainTsx, /formatDictationElapsed\(this\.dictationElapsed\)/);
  assert.match(mainTsx, /Listening\.\.\./);
});

test('the bar buttons call the three finish actions', () => {
  assert.match(mainTsx, /this\.discardDictation\(\)/);
  assert.match(mainTsx, /void this\.stopDictation\(\)/);
  assert.match(mainTsx, /this\.sendDictation\(\)/);
  assert.match(mainTsx, /finishDictation\('discard'\)/);
  assert.match(mainTsx, /finishDictation\('send'\)/);
  assert.match(mainTsx, /finishDictation\('input'\)/);
});

test('discard restores the pre-take input and swallows late web-speech results', () => {
  assert.match(mainTsx, /this\.chatInputText = this\.dictationInputSnapshot/);
  assert.match(mainTsx, /this\.dictationSwallowResults = true/);
  assert.match(mainTsx, /if \(this\.dictationSwallowResults\) \{\s*return;/);
});

test('server discard drops the audio before any upload happens', () => {
  const discardAt = mainTsx.indexOf('Take discarded by user');
  const uploadAt = mainTsx.indexOf("fetch('/api/stt'");
  assert.ok(discardAt > -1, 'discard branch exists in sendDictationAudio');
  assert.ok(uploadAt > -1, 'STT upload exists');
  assert.ok(discardAt < uploadAt, 'discard returns before the STT fetch');
});

test('server send submits through the normal message path', () => {
  assert.match(mainTsx, /dictationShouldAutoSend\(finishAction, text\)/);
  assert.match(mainTsx, /void this\.handleSendMessage\(\)/);
});

test('no red status line under the bar and no old tap-the-mic copy', () => {
  assert.ok(!mainTsx.includes("'#ff3b30' : '#fbbf24'"), 'old red/amber dictation status span is gone');
  assert.ok(!mainTsx.includes('Listening… tap the mic to stop'), 'old status copy is gone');
  assert.ok(!mainTsx.includes('Did not catch that'), 'empty-take error copy is gone');
});

test('transcription failure restores quietly and logs only', () => {
  assert.match(mainTsx, /console\.error\('\[Dictation\] Transcription failed:'/);
  assert.match(mainTsx, /console\.log\('\[Dictation\] Transcription came back empty/);
});
