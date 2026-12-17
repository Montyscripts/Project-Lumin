// Tests for server/stt.js — POST /api/stt helpers (Dec 16, 2026).
//   node --test server/stt.test.js
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import {
  STT_MAX_AUDIO_BYTES,
  buildSttCommand,
  parseSttOutput,
  sttExtensionForMime,
  validateSttBody,
} from './stt.js';

describe('validateSttBody', () => {
  it('accepts a small base64 payload', () => {
    const data = Buffer.from('fake-audio-bytes').toString('base64');
    const r = validateSttBody({ data, mimeType: 'audio/webm' });
    assert.equal(r.ok, true);
    assert.equal(r.data, data);
    assert.equal(r.mimeType, 'audio/webm');
  });

  it('rejects a missing body and empty data', () => {
    assert.equal(validateSttBody(null).ok, false);
    assert.equal(validateSttBody({}).ok, false);
    assert.equal(validateSttBody({ data: '   ' }).ok, false);
  });

  it('rejects non-base64 data with a plain error', () => {
    const r = validateSttBody({ data: '!!!not-base64!!!' });
    assert.equal(r.ok, false);
    assert.match(r.error, /damaged/);
  });

  it('rejects audio over the size cap', () => {
    const data = Buffer.alloc(STT_MAX_AUDIO_BYTES + 1).toString('base64');
    const r = validateSttBody({ data });
    assert.equal(r.ok, false);
    assert.match(r.error, /too long/);
  });
});

describe('sttExtensionForMime', () => {
  it('maps common recorder mime types', () => {
    assert.equal(sttExtensionForMime('audio/webm;codecs=opus'), '.webm');
    assert.equal(sttExtensionForMime('audio/mp4'), '.mp4');
    assert.equal(sttExtensionForMime('audio/wav'), '.wav');
    assert.equal(sttExtensionForMime('audio/ogg'), '.ogg');
    assert.equal(sttExtensionForMime('audio/mpeg'), '.mp3');
    assert.equal(sttExtensionForMime(''), '.webm');
    assert.equal(sttExtensionForMime(undefined), '.webm');
  });
});

describe('buildSttCommand', () => {
  it('builds the one-shot script argv in order', () => {
    assert.deepEqual(
      buildSttCommand('python', '/app/tools/stt_transcribe.py', '/tmp/x.webm'),
      ['python', '/app/tools/stt_transcribe.py', '/tmp/x.webm'],
    );
  });
});

describe('parseSttOutput', () => {
  it('returns the transcript from the script JSON', () => {
    assert.equal(parseSttOutput('{"text": "hello world"}\n'), 'hello world');
    assert.equal(parseSttOutput('{"text": ""}'), '');
  });

  it('throws a plain error on empty or unreadable output', () => {
    assert.throws(() => parseSttOutput(''), /nothing/);
    assert.throws(() => parseSttOutput('not json'), /unreadable/);
    assert.throws(() => parseSttOutput('{"nope": 1}'), /unreadable/);
  });
});
