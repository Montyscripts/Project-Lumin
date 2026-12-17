// No-client shutdown lifecycle for the desktop server.
//
// Why this exists: browsers cannot tell a page refresh apart from a tab
// close in `beforeunload`, so the old code treated every unload as
// "the user left" and killed the server within 2.5s — a refresh killed
// the server (and the Python agent) before the reloaded page could
// reconnect its WebSocket, and the UI then reported "Could not establish
// WebSocket connection to the LUMIN Agent".
//
// This module gives a reconnecting client a generous grace period and
// cancels a pending shutdown as soon as any client (re)connects or a
// live tab heartbeats. The server still shuts itself down in desktop
// mode when it is genuinely idle — just not while a refresh is in flight.
//
// The live client set stays the single source of truth (owned by
// server.js); this module only owns the timer. `getClientCount` is
// consulted both when scheduling and when the timer fires, so a client
// that reconnected in the meantime always wins.

export const DEFAULT_NO_CLIENT_GRACE_MS = 30000;

export function createClientLifecycle({
  getClientCount,
  onShutdown,
  graceMs = DEFAULT_NO_CLIENT_GRACE_MS,
  setTimeoutFn = setTimeout,
  clearTimeoutFn = clearTimeout,
} = {}) {
  let shutdownTimer = null;

  const cancelShutdown = () => {
    if (shutdownTimer !== null) {
      clearTimeoutFn(shutdownTimer);
      shutdownTimer = null;
      return true;
    }
    return false;
  };

  const noteNoClients = () => {
    if (typeof getClientCount === 'function' && getClientCount() > 0) return;
    cancelShutdown();
    shutdownTimer = setTimeoutFn(() => {
      shutdownTimer = null;
      if (typeof getClientCount !== 'function' || getClientCount() === 0) {
        onShutdown?.();
      }
    }, graceMs);
  };

  return {
    get shutdownPending() {
      return shutdownTimer !== null;
    },
    // A (re)connected client proves the server is still wanted.
    clientConnected() {
      cancelShutdown();
    },
    // Called when the last client goes away (socket close, unload
    // message, disconnect beacon, missed heartbeat). Starts the grace
    // timer; a reconnect or heartbeat inside the window cancels it.
    noteNoClients,
    // A live tab's heartbeat proves the user is still here even while
    // its WebSocket is reconnecting (e.g. right after a page refresh).
    heartbeat() {
      cancelShutdown();
    },
    cancelShutdown,
  };
}
