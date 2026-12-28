/**
 * Voice Call state machine — pure logic, no DOM and no audio, so the
 * turn-taking rules can be unit-tested outside the browser.
 *
 * The call on the Voice tab works like a phone call, half-duplex:
 *
 *   off ──start──▶ listening ──silence after speech──▶ thinking
 *   thinking ──reply speech starts──▶ speaking
 *   speaking ──speech fully stopped + settle tail──▶ listening
 *   any state ──hang up──▶ off
 *
 * While the agent is speaking, the user's microphone is CLOSED —
 * not gated, not filtered: closed. On room speakers the agent's own
 * voice would otherwise feed straight back into the mic and the
 * agent would transcribe and answer itself (audio loopback). So the
 * controller opens no mic stream and captures no transcript at all
 * while TTS plays, and this machine accepts no transcript in the
 * 'speaking' state: hearFinal / hearInterim / submitTurn are all
 * no-ops there, so nothing heard (or misheard) during speech can
 * become a user turn or enter the pipeline.
 *
 * The ONLY way to cut an answer short is the Skip BUTTON — a click,
 * never a spoken phrase. When the user clicks it, the controller
 * stops TTS completely (synthesis/playback killed, buffers flushed)
 * and only once playback has fully stopped, plus a short settle
 * tail so the room echo dies, does it call skip() here to hand the
 * turn back and reopen the mic. A natural speech end takes the same
 * road through finishSpeech(). There is deliberately no way to
 * interrupt by talking: with the mic closed during speech, there is
 * nothing to interrupt with.
 *
 * The controller in main.tsx owns the microphone, SpeechRecognition /
 * MediaRecorder, the agent pipeline and TTS playback; this machine
 * only tracks whose turn it is and what the user has said so far.
 */

export type VoiceCallState = 'off' | 'listening' | 'thinking' | 'speaking';

/** How long the user must pause before their turn is sent (~1s). */
export const CALL_SILENCE_MS = 1100;

/**
 * Dead-turn watchdog bound (Dec 27, 2026): if a call turn sits in
 * 'thinking' longer than this with no reply speech and no completed
 * reply, the turn is declared dead — the machine resets to
 * 'listening' and the controller surfaces a plain notice. Without a
 * sane bound a single dead turn wedged voice input for the rest of
 * the call, silently.
 */
export const CALL_TURN_TIMEOUT_MS = 60000;

/**
 * Longest single recorded segment on the server-STT path (Dec 27,
 * 2026): the VAD ends a segment when speech stops, but continuous
 * noise could keep "speech" going forever and the segment would
 * never be sent. Past this cap the segment is finished as-is.
 */
export const CALL_MAX_SEGMENT_MS = 30000;

/**
 * Settle tail after TTS has fully stopped before the mic reopens:
 * long enough for the last of the agent's voice to die out of the
 * room, short enough that the call still feels responsive.
 */
export const CALL_UNMUTE_SETTLE_MS = 600;

export class VoiceCallMachine {
  state: VoiceCallState = 'off';
  /** Final (committed) transcript accumulated for the current turn. */
  turnText = '';
  /** Latest interim (uncommitted) transcript for the current turn. */
  interimText = '';
  /** Timestamp (ms) of the most recent recognition activity. */
  lastSpeechAt = 0;

  start(now: number): boolean {
    if (this.state !== 'off') return false;
    this.state = 'listening';
    this.turnText = '';
    this.interimText = '';
    this.lastSpeechAt = now;
    return true;
  }

  /** A final transcript chunk arrived while listening. */
  hearFinal(text: string, now: number): void {
    if (this.state !== 'listening') return;
    const clean = text.trim();
    if (!clean) return;
    this.turnText = this.turnText ? `${this.turnText} ${clean}` : clean;
    this.interimText = '';
    this.lastSpeechAt = now;
  }

  /** An interim transcript chunk arrived while listening. */
  hearInterim(text: string, now: number): void {
    if (this.state !== 'listening') return;
    this.interimText = text.trim();
    if (this.interimText) this.lastSpeechAt = now;
  }

  /** True when the user has said something and then paused long enough. */
  silenceDue(now: number, silenceMs: number = CALL_SILENCE_MS): boolean {
    return (
      this.state === 'listening' &&
      this.turnText.trim().length > 0 &&
      now - this.lastSpeechAt >= silenceMs
    );
  }

  /**
   * Close the user's turn and return what they said, or null when
   * there is nothing worth sending. Only ever fires from
   * 'listening' — a turn can never be submitted from 'speaking'.
   */
  submitTurn(): string | null {
    if (this.state !== 'listening') return null;
    const text = this.turnText.trim();
    this.turnText = '';
    this.interimText = '';
    if (!text) return null;
    this.state = 'thinking';
    return text;
  }

  /** The agent's reply has started playing out loud. */
  responseReady(): void {
    if (this.state === 'thinking') {
      this.state = 'speaking';
    }
  }

  /**
   * The agent finished speaking on its own: playback fully stopped
   * and the settle tail elapsed (the controller owns that timing),
   * so the mic reopens and it is the user's turn.
   */
  finishSpeech(): void {
    if (this.state === 'speaking' || this.state === 'thinking') {
      this.state = 'listening';
      this.turnText = '';
      this.interimText = '';
    }
  }

  /**
   * Skip button click: the user cut the agent off mid-answer. The
   * controller calls this ONLY after TTS has been stopped
   * completely and the settle tail has elapsed — never at the
   * moment of the click — so the mic unmute this represents can
   * never overlap the agent's own voice.
   */
  skip(now: number): boolean {
    if (this.state !== 'speaking') return false;
    this.state = 'listening';
    this.turnText = '';
    this.interimText = '';
    this.lastSpeechAt = now;
    return true;
  }

  end(): void {
    this.state = 'off';
    this.turnText = '';
    this.interimText = '';
  }
}
