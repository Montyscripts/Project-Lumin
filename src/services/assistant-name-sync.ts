/**
 * Assistant name live-sync (Dec 17, 2026).
 *
 * The assistant's name lives in agent_config.json (`assistant_name`)
 * and the UI keeps one synced copy of it in the host component's
 * state. A Settings save updates that state directly — but a CHAT
 * rename ("call yourself …") changes the name on the agent side,
 * where the already-open page cannot see it. The agent therefore
 * prints a marker line on its output stream whenever it applies a
 * new name:
 *
 *   >>> [NAME SHIFT]: Assistant name changing to 'Monty'
 *
 * — the same channel the [SYSTEM SHIFT] theme markers use, which
 * the host's output handler already parses live. The pure parser
 * lives here so it is unit tested without a browser; the host
 * applies the parsed name to its unified name state (title, chat
 * speaker labels, tab title all re-render from it).
 *
 * Erasable-syntax TypeScript only (types + plain functions) so the
 * Node test runner can import this file directly, same as
 * dictation-bar.ts.
 */

const NAME_SHIFT_RE =
  />>> \[NAME SHIFT\]:\s*Assistant name changing to '([^'\r\n]+)'/i;

/**
 * Extract the new assistant name from a chunk of agent output, or
 * null when the chunk carries no name-shift marker. The captured
 * name is returned trimmed but otherwise raw — the host runs it
 * through the same sanitizer as every other name source.
 */
export function parseAssistantNameShift(data: string): string | null {
  if (!data) return null;
  const m = data.match(NAME_SHIFT_RE);
  if (!m) return null;
  const name = m[1].trim();
  return name ? name : null;
}
