// Unit tests for server/client-lifecycle.js — run with:
//   node --test server/client-lifecycle.test.js
// No server, no network: the timer functions are injected as fakes so the
// 30s grace period runs in milliseconds.
//
// The case that matters is the page-refresh one: the last client goes
// away and a new one connects inside the grace window, and the server
// must NOT shut down.

import test from 'node:test';
import assert from 'node:assert/strict';

import {
  DEFAULT_NO_CLIENT_GRACE_MS,
  createClientLifecycle,
} from './client-lifecycle.js';

function createFakeTimers() {
  let now = 0;
  let nextId = 1;
  const timers = new Map();
  return {
    setTimeout: (fn, ms) => {
      const id = nextId++;
      timers.set(id, { fn, at: now + ms });
      return id;
    },
    clearTimeout: (id) => timers.delete(id),
    advance(ms) {
      now += ms;
      const due = [...timers.entries()]
        .filter(([, t]) => t.at <= now)
        .sort((a, b) => a[1].at - b[1].at);
      for (const [id, t] of due) {
        timers.delete(id);
        t.fn();
      }
    },
    get pendingCount() {
      return timers.size;
    },
  };
}

function createLifecycle({ clientCount = 0, onShutdownCalls } = {}) {
  const timers = createFakeTimers();
  let count = clientCount;
  const lifecycle = createClientLifecycle({
    getClientCount: () => count,
    onShutdown: () => onShutdownCalls.push('shutdown'),
    setTimeoutFn: timers.setTimeout,
    clearTimeoutFn: timers.clearTimeout,
  });
  return {
    lifecycle,
    timers,
    setClientCount: (n) => {
      count = n;
    },
  };
}

test('refresh: disconnect then reconnect inside the grace window does not shut down', () => {
  const onShutdownCalls = [];
  const { lifecycle, timers } = createLifecycle({ onShutdownCalls });
  lifecycle.noteNoClients();
  assert.equal(lifecycle.shutdownPending, true);
  // The reloaded page reconnects 5s later — well inside the 30s grace.
  timers.advance(5000);
  lifecycle.clientConnected();
  assert.equal(lifecycle.shutdownPending, false);
  // Advancing past the original grace deadline must not fire anything.
  timers.advance(DEFAULT_NO_CLIENT_GRACE_MS);
  assert.deepEqual(onShutdownCalls, []);
  assert.equal(timers.pendingCount, 0);
});

test('genuine close: no reconnect inside the grace window shuts down once', () => {
  const onShutdownCalls = [];
  const { lifecycle, timers } = createLifecycle({ onShutdownCalls });
  lifecycle.noteNoClients();
  timers.advance(DEFAULT_NO_CLIENT_GRACE_MS - 1);
  assert.deepEqual(onShutdownCalls, []);
  timers.advance(1);
  assert.deepEqual(onShutdownCalls, ['shutdown']);
  timers.advance(DEFAULT_NO_CLIENT_GRACE_MS);
  assert.deepEqual(onShutdownCalls, ['shutdown']);
});

test('heartbeat from a live tab cancels a pending shutdown', () => {
  const onShutdownCalls = [];
  const { lifecycle, timers } = createLifecycle({ onShutdownCalls });
  lifecycle.noteNoClients();
  assert.equal(lifecycle.shutdownPending, true);
  lifecycle.heartbeat();
  assert.equal(lifecycle.shutdownPending, false);
  timers.advance(DEFAULT_NO_CLIENT_GRACE_MS * 2);
  assert.deepEqual(onShutdownCalls, []);
});

test('disconnect, reconnect, disconnect again: the timer restarts from the second disconnect', () => {
  const onShutdownCalls = [];
  const { lifecycle, timers } = createLifecycle({ onShutdownCalls });
  lifecycle.noteNoClients();
  timers.advance(10000);
  lifecycle.clientConnected();
  lifecycle.noteNoClients();
  timers.advance(DEFAULT_NO_CLIENT_GRACE_MS - 1);
  assert.deepEqual(onShutdownCalls, []);
  timers.advance(1);
  assert.deepEqual(onShutdownCalls, ['shutdown']);
});

test('noteNoClients does nothing while a client is still connected', () => {
  const onShutdownCalls = [];
  const { lifecycle, timers } = createLifecycle({ clientCount: 1, onShutdownCalls });
  lifecycle.noteNoClients();
  assert.equal(lifecycle.shutdownPending, false);
  timers.advance(DEFAULT_NO_CLIENT_GRACE_MS * 2);
  assert.deepEqual(onShutdownCalls, []);
});

test('grace period is 30 seconds by default', () => {
  assert.equal(DEFAULT_NO_CLIENT_GRACE_MS, 30000);
});
