// Server-side speech-to-text helpers for POST /api/stt (Dec 16, 2026).
//
// The chat mic button records with MediaRecorder on browsers that have
// no Web Speech API (Safari, Firefox, older phones) and POSTs the audio
// here as base64. The endpoint writes it to a temp file, runs the
// one-shot tools/stt_transcribe.py (local faster-whisper, same engine
// the upload pipeline uses), and returns {"text": "..."}.
//
// This module holds only the pure, unit-testable pieces; the endpoint
// itself (temp files, child process, queueing) lives in server.js.

export const STT_MAX_AUDIO_BYTES = 5 * 1024 * 1024; // 5 MB decoded audio
export const STT_TIMEOUT_MS = 120_000; // 2 minutes for model load + transcribe

const BASE64_RE = /^[A-Za-z0-9+/]+={0,2}$/;

/**
 * Validate a POST /api/stt body. Returns { ok: true, data, mimeType }
 * or { ok: false, error } with a plain-language error for the UI.
 * `data` is the base64 audio; `mimeType` is optional.
 */
export function validateSttBody(body) {
  if (!body || typeof body !== 'object') {
    return { ok: false, error: 'No audio was sent. Try recording again.' };
  }
  const data = typeof body.data === 'string' ? body.data.trim() : '';
  if (!data) {
    return { ok: false, error: 'No audio was sent. Try recording again.' };
  }
  const compact = data.replace(/\s+/g, '');
  if (!BASE64_RE.test(compact)) {
    return { ok: false, error: 'The recording arrived damaged. Try recording again.' };
  }
  let decoded;
  try {
    decoded = Buffer.from(compact, 'base64');
  } catch {
    return { ok: false, error: 'The recording arrived damaged. Try recording again.' };
  }
  if (decoded.length === 0) {
    return { ok: false, error: 'No audio was sent. Try recording again.' };
  }
  if (decoded.length > STT_MAX_AUDIO_BYTES) {
    return { ok: false, error: 'That recording is too long — keep dictation under about a minute.' };
  }
  const mimeType = typeof body.mimeType === 'string' ? body.mimeType : '';
  return { ok: true, data: compact, mimeType };
}

/** Map a recorded mime type to a file extension faster-whisper can read. */
export function sttExtensionForMime(mimeType) {
  const m = (mimeType || '').toLowerCase();
  // Container first: 'audio/webm;codecs=opus' is a webm file, not ogg.
  if (m.includes('webm')) return '.webm';
  if (m.includes('mp4') || m.includes('aac') || m.includes('m4a')) return '.mp4';
  if (m.includes('wav') || m.includes('x-wav')) return '.wav';
  if (m.includes('ogg') || m.includes('opus')) return '.ogg';
  if (m.includes('mpeg') || m.includes('mp3')) return '.mp3';
  return '.webm';
}

/** argv for the one-shot transcription script. */
export function buildSttCommand(pythonBin, scriptPath, audioPath) {
  return [pythonBin, scriptPath, audioPath];
}

/**
 * Parse the script's stdout. Returns the transcript string.
 * Throws a plain-language Error when the output is unreadable, so the
 * endpoint can answer the user instead of crashing.
 */
export function parseSttOutput(stdout) {
  const text = String(stdout || '').trim();
  if (!text) {
    throw new Error('The speech service answered with nothing. Try again.');
  }
  let parsed;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new Error('The speech service returned an unreadable result. Try again.');
  }
  if (!parsed || typeof parsed.text !== 'string') {
    throw new Error('The speech service returned an unreadable result. Try again.');
  }
  return parsed.text;
}
