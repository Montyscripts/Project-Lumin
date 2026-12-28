/**
 * Speech text helpers — pure logic, no DOM (Dec 27, 2026).
 *
 * Two jobs that used to be substring hacks in the controller:
 *
 * 1. Wake / sleep phrase matching on WHOLE WORDS. The ambient
 *    listener used to test `transcript.includes(word)`, so
 *    "illumination" woke the assistant (it contains "lumin") and any
 *    sentence with the word "sleep" in it — "I'll sleep on it" —
 *    triggered the sleep command and wiped the composer draft.
 *    Matching is now word-boundary based, and the bare word "sleep"
 *    is not a sleep command at all: a sleep command must be one of
 *    the real command phrases (the user's sleep word, "standby",
 *    "go to sleep", …).
 *
 * 2. The "Just the short version" spoken-reply setting (ttsMode
 *    'short'), which used to do nothing on the web: shortenForSpeech
 *    reduces a reply to its first sentence so only that is spoken.
 *
 * Erasable-syntax TypeScript only, so the Node test runner can
 * import this file directly, same as voice-call-machine.ts.
 */

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/**
 * Index of the first whole-word/phrase occurrence of `phrase` in
 * `text` (case-insensitive), or -1. "Whole" means the characters on
 * both sides are not letters/digits — so "lumin" matches "hey lumin"
 * and "lumin," but never "illumination".
 */
export function findPhraseIndex(text: string, phrase: string): number {
  const clean = (phrase || '').trim();
  if (!clean) return -1;
  const re = new RegExp(`(?<![A-Za-z0-9])${escapeRegExp(clean)}(?![A-Za-z0-9])`, 'i');
  const m = re.exec(text || '');
  return m ? m.index : -1;
}

/** True when `phrase` occurs in `text` as whole words. */
export function containsPhrase(text: string, phrase: string): boolean {
  return findPhraseIndex(text, phrase) !== -1;
}

/**
 * The sleep-command phrases. Deliberately NO bare "sleep": a command
 * is the user's own sleep word or a real command phrase. ("I'll
 * sleep on it" is a sentence about sleeping, not an order to sleep.)
 */
export function buildSleepPhrases(customSleepWord: string): string[] {
  const custom = (customSleepWord || '').trim().toLowerCase();
  return Array.from(new Set([
    custom,
    'standby',
    'computer standby',
    'computer, standby',
    'go to sleep',
    'goodbye agent',
    'end session',
    "i'm done",
  ].filter(Boolean)));
}

/** True when the transcript contains a real sleep command. */
export function containsSleepCommand(text: string, customSleepWord: string): boolean {
  return buildSleepPhrases(customSleepWord).some((p) => containsPhrase(text, p));
}

/** True when the transcript contains one of the wake phrases. */
export function containsWakePhrase(text: string, phrases: string[]): boolean {
  return phrases.some((p) => containsPhrase(text, p));
}

/**
 * Reduce a reply to its short spoken form: the first sentence, hard
 * capped so a single run-on sentence still stays short. Used when
 * the "Just the short version" speech setting is on.
 */
export function shortenForSpeech(text: string, maxChars: number = 160): string {
  const clean = (text || '').replace(/\s+/g, ' ').trim();
  if (!clean) return '';
  const sentence = clean.match(/^[^.!?]+[.!?]+/);
  let short = sentence ? sentence[0].trim() : clean;
  if (short.length > maxChars) {
    const cut = short.slice(0, maxChars);
    const lastSpace = cut.lastIndexOf(' ');
    short = (lastSpace > 40 ? cut.slice(0, lastSpace) : cut).trim();
  }
  return short;
}
