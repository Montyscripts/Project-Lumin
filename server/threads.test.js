// Unit tests for server/threads.js — run with:
//   node --test server/threads.test.js
// No server, no Python agent, no disk needed: the helpers are pure
// functions over the agent_memory.json data shape.

import test from 'node:test';
import assert from 'node:assert/strict';

import {
  clearThreadMessages,
  createThread,
  deleteThread,
  deleteThreadMessage,
  deleteThreadSection,
  emptyMemoryData,
  findThreadMessage,
  listThreadSummaries,
  normalizeMemoryData,
  openThread,
  pinThreadMessage,
  setLastAssistantMessageModel,
} from './threads.js';

function sampleData() {
  const data = emptyMemoryData();
  const t1 = createThread(data, 'Free will');
  t1.messages = [
    { id: 'aaaa000001', speaker: 'user', text: 'what do you think about free will', timestamp: 1, pinned: false },
    { id: 'aaaa000002', speaker: 'ai', text: 'a long thoughtful reply', timestamp: 2, pinned: false },
    { id: 'aaaa000003', speaker: 'user', text: 'but what about determinism', timestamp: 3, pinned: false },
    { id: 'aaaa000004', speaker: 'ai', text: 'determinism and free will can coexist', timestamp: 4, pinned: false },
  ];
  t1.updated_at = 10;
  const t2 = createThread(data, 'Weather');
  t2.messages = [
    { id: 'bbbb000001', speaker: 'user', text: 'what is the weather', timestamp: 5, pinned: false },
  ];
  t2.updated_at = 20;
  return { data, t1, t2 };
}

test('createThread: new thread becomes active with an empty message list', () => {
  const data = emptyMemoryData();
  const t = createThread(data, '  My thread  ');
  assert.equal(t.title, 'My thread');
  assert.deepEqual(t.messages, []);
  assert.equal(data.active_thread_id, t.id);
  assert.equal(createThread(data, '').title, 'Conversation');
});

test('listThreadSummaries: newest first, with counts and the active flag', () => {
  const { data, t1, t2 } = sampleData();
  const listed = listThreadSummaries(data);
  assert.equal(listed.length, 2);
  assert.equal(listed[0].id, t2.id); // updated later
  assert.equal(listed[0].active, true); // t2 was created last, so active
  assert.equal(listed[0].message_count, 1);
  assert.equal(listed[1].id, t1.id);
  assert.equal(listed[1].message_count, 4);
  assert.equal(listed[1].pinned_count, 0);
});

test('openThread: switches the active thread, null when missing', () => {
  const { data, t1 } = sampleData();
  assert.equal(openThread(data, t1.id).id, t1.id);
  assert.equal(data.active_thread_id, t1.id);
  assert.equal(openThread(data, 'nope'), null);
});

test('deleteThreadMessage: removes by id, and by 1-based position', () => {
  const { data, t1 } = sampleData();
  assert.equal(deleteThreadMessage(data, t1.id, 'aaaa000002'), true);
  assert.equal(t1.messages.length, 3);
  assert.equal(t1.messages.find((m) => m.id === 'aaaa000002'), undefined);
  // Position 2 is now the determinism question.
  assert.equal(deleteThreadMessage(data, t1.id, '2'), true);
  assert.equal(t1.messages.length, 2);
  assert.equal(deleteThreadMessage(data, t1.id, 'zzz'), false);
  assert.equal(deleteThreadMessage(data, 'nope', 'aaaa000001'), false);
});

test('deleteThreadSection: removes an inclusive range', () => {
  const { data, t1 } = sampleData();
  assert.equal(deleteThreadSection(data, t1.id, 2, 3), 2);
  assert.equal(t1.messages.length, 2);
  assert.equal(t1.messages[0].id, 'aaaa000001');
  assert.equal(t1.messages[1].id, 'aaaa000004');
  assert.equal(deleteThreadSection(data, t1.id, 5, 9), 0);
  assert.equal(deleteThreadSection(data, 'nope', 1, 2), -1);
});

test('pinThreadMessage: keep survives, unpin releases', () => {
  const { data, t1 } = sampleData();
  assert.equal(pinThreadMessage(data, t1.id, 'aaaa000001', true), true);
  assert.equal(t1.messages[0].pinned, true);
  assert.equal(pinThreadMessage(data, t1.id, 'aaaa000001', false), false);
  assert.equal(t1.messages[0].pinned, false);
  assert.equal(pinThreadMessage(data, t1.id, 'zzz', true), null);
  assert.equal(pinThreadMessage(data, 'nope', 'aaaa000001', true), null);
});

test('deleteThread: removes the thread; active falls back to the newest remaining', () => {
  const { data, t1, t2 } = sampleData();
  assert.equal(deleteThread(data, t2.id), true);
  assert.equal(data.active_thread_id, t1.id);
  assert.equal(deleteThread(data, t1.id), true);
  assert.equal(data.active_thread_id, null);
  assert.equal(deleteThread(data, 'nope'), false);
});

test('findThreadMessage: by id, then by position', () => {
  const { t1 } = sampleData();
  assert.equal(findThreadMessage(t1, 'aaaa000003').text, 'but what about determinism');
  assert.equal(findThreadMessage(t1, '1').id, 'aaaa000001');
  assert.equal(findThreadMessage(t1, '99'), null);
});

test('setLastAssistantMessageModel: stamps the LAST ai message only', () => {
  const { data, t1 } = sampleData();
  assert.equal(setLastAssistantMessageModel(data, t1.id, 'llama3.2:3b'), true);
  assert.equal(t1.messages[3].model, 'llama3.2:3b'); // last ai reply
  assert.equal(t1.messages[1].model, undefined); // earlier ai reply untouched
  assert.equal(t1.messages[0].model, undefined); // user messages never stamped
  // A later turn re-stamps the (new) last ai message.
  t1.messages.push({ id: 'aaaa000005', speaker: 'ai', text: 'cloud reply', timestamp: 5, pinned: false });
  assert.equal(setLastAssistantMessageModel(data, t1.id, 'Cloud Brain (Claude)'), true);
  assert.equal(t1.messages[4].model, 'Cloud Brain (Claude)');
  assert.equal(t1.messages[3].model, 'llama3.2:3b');
});

test('setLastAssistantMessageModel: refuses empty models and missing threads', () => {
  const { data, t1, t2 } = sampleData();
  assert.equal(setLastAssistantMessageModel(data, t1.id, '   '), false);
  assert.equal(setLastAssistantMessageModel(data, t1.id, ''), false);
  assert.equal(setLastAssistantMessageModel(data, 'nope', 'llama3.2:3b'), false);
  // t2 has no ai message at all.
  assert.equal(setLastAssistantMessageModel(data, t2.id, 'llama3.2:3b'), false);
});

test('clearThreadMessages: empties messages AND summary, keeps the thread', () => {
  const { data, t1 } = sampleData();
  t1.summary = 'a compressed summary of everything';
  assert.equal(clearThreadMessages(data, t1.id), 4);
  assert.deepEqual(t1.messages, []);
  assert.equal(t1.summary, '');
  assert.ok(data.threads[t1.id], 'the thread itself survives a clear');
  assert.equal(clearThreadMessages(data, t1.id), 0); // already empty
  assert.equal(clearThreadMessages(data, 'nope'), -1);
});

test('normalizeMemoryData: tolerates old files without threads', () => {
  assert.deepEqual(normalizeMemoryData(null), { threads: {}, active_thread_id: null });
  assert.deepEqual(normalizeMemoryData({ memories: [] }), {
    memories: [],
    threads: {},
    active_thread_id: null,
  });
});
