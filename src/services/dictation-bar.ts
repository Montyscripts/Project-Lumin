/**
 * Chat dictation recording bar — pure logic (Dec 17, 2026).
 *
 * When the user taps the mic on the Agent/Chat tab, the input bar swaps
 * to a recording bar modeled on the Muse app's voice input: a trash
 * (discard) button, a live m:ss timer next to "Listening..." and a
 * pulsing dot, a stop button (transcribe into the input), and a send
 * button (transcribe and submit immediately). The DOM, the mic, the
 * recorders and the STT calls all live in the main component; the
 * small decisions that are easy to get wrong — how the timer reads,
 * how dictated text merges into whatever is already typed, and when
 * a finished dictation may auto-send — live here so they are unit
 * tested without a browser.
 *
 * Erasable-syntax TypeScript only (types + plain functions) so the
 * Node test runner can import this file directly, same as
 * voice-call-machine.ts.
 */

/** What the user asked to happen to a finished dictation. */
export type DictationFinishAction = 'input' | 'send' | 'discard';

/**
 * Format an elapsed recording time the way the Muse bar shows it:
 * minutes, a colon, zero-padded seconds — 0:00, 0:07, 1:05, 12:34.
 * Fractions floor down, negatives and NaN read as 0:00; the timer
 * must never show nonsense mid-recording.
 */
export function formatDictationElapsed(totalSeconds: number): string {
  const whole = Number.isFinite(totalSeconds)
    ? Math.max(0, Math.floor(totalSeconds))
    : 0;
  const minutes = Math.floor(whole / 60);
  const seconds = whole % 60;
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

/** Whole seconds between a recording start timestamp and now. */
export function dictationElapsedSeconds(startedAtMs: number, nowMs: number): number {
  if (!Number.isFinite(startedAtMs) || !Number.isFinite(nowMs)) return 0;
  return Math.max(0, Math.floor((nowMs - startedAtMs) / 1000));
}

/**
 * Merge a finished transcript into the input box: dictated words are
 * appended after whatever the user already typed, with exactly one
 * space between. An empty transcript leaves the input untouched; an
 * empty input takes the transcript as-is (no leading space).
 */
export function mergeDictatedText(existing: string, transcript: string): string {
  const text = (transcript || '').trim();
  if (!text) return existing;
  const base = (existing || '').trimEnd();
  return base ? `${base} ${text}` : text;
}

/**
 * A finished dictation auto-sends ONLY when the user pressed the
 * recording bar's send button AND something was actually heard.
 * Stop puts the words in the box for editing; discard never sends.
 */
export function dictationShouldAutoSend(
  action: DictationFinishAction,
  transcript: string,
): boolean {
  return action === 'send' && (transcript || '').trim().length > 0;
}
