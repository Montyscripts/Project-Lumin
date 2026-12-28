// Tests for the v1.2.1 context-notes transfer (Dec 27, 2026) — run
// with: node --test server/context-notes.test.js
// Covers the testable core (server/context-notes.js): filename
// routing (incl. the AGENTS.md -> RULES sync mapping), the import
// rules (backup, empty refusal, unknown-name skip, USER name-check
// warnings), the export read, and the wiring pins that keep the
// endpoints + panel controls from silently disappearing.

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import {
  CONTEXT_NOTES,
  contextNoteForKey,
  routeContextNoteFile,
  importBackupStamp,
  validateImportContent,
  importContextNotes,
  readContextNote,
} from './context-notes.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => fs.readFileSync(join(root, rel), 'utf8');

function tempContextDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'lumin-context-notes-'));
}

// --- Filename routing ------------------------------------------------

test('routing: the four canonical names land on their own notes', () => {
  assert.equal(routeContextNoteFile('USER.md'), 'user');
  assert.equal(routeContextNoteFile('IDENTITY.md'), 'identity');
  assert.equal(routeContextNoteFile('MEMORY.md'), 'memory');
  assert.equal(routeContextNoteFile('RULES.md'), 'rules');
});

test('routing: AGENTS.md maps to RULES (the Muse two-way sync)', () => {
  assert.equal(routeContextNoteFile('AGENTS.md'), 'rules');
  assert.equal(routeContextNoteFile('agents.markdown'), 'rules');
  assert.equal(routeContextNoteFile('Agents.MD'), 'rules');
});

test('routing: case and markdown/text extensions are tolerated', () => {
  assert.equal(routeContextNoteFile('user.MD'), 'user');
  assert.equal(routeContextNoteFile('Identity.txt'), 'identity');
  assert.equal(routeContextNoteFile('memory.markdown'), 'memory');
});

test('routing: unknown names and wrong types route nowhere', () => {
  assert.equal(routeContextNoteFile('notes.md'), null);
  assert.equal(routeContextNoteFile('random.txt'), null);
  assert.equal(routeContextNoteFile('USER.pdf'), null);
  assert.equal(routeContextNoteFile('USER'), null);
  assert.equal(routeContextNoteFile(''), null);
  assert.equal(routeContextNoteFile(undefined), null);
});

test('note table: keys and canonical filenames are the four notes', () => {
  assert.deepEqual(
    CONTEXT_NOTES.map((n) => `${n.key}:${n.file}`),
    ['user:USER.md', 'identity:IDENTITY.md', 'memory:MEMORY.md', 'rules:RULES.md'],
  );
  assert.equal(contextNoteForKey('RULES').file, 'RULES.md');
  assert.equal(contextNoteForKey('bogus'), null);
});

// --- Validation + backup stamp ----------------------------------------

test('validation: empty and non-text content is refused plainly', () => {
  assert.equal(validateImportContent('# hi').ok, true);
  assert.equal(validateImportContent('').ok, false);
  assert.equal(validateImportContent('   \n ').ok, false);
  assert.equal(validateImportContent(null).ok, false);
  assert.equal(validateImportContent(42).ok, false);
  assert.match(validateImportContent('').error, /empty/);
});

test('backup stamp: local YYYYMMDD-HHmmss', () => {
  assert.equal(importBackupStamp(new Date(2026, 11, 27, 20, 55, 16)), '20261227-205516');
  assert.equal(importBackupStamp(new Date(2027, 0, 2, 3, 4, 5)), '20270102-030405');
});

// --- Import behavior ----------------------------------------------------

test('import: a routed file is written byte-for-byte', async () => {
  const dir = tempContextDir();
  const content = '# USER.md\n- **Name**: Jordan Parker\n';
  const { results } = await importContextNotes({
    contextDir: dir,
    items: [{ filename: 'USER.md', content }],
  });
  assert.equal(results.length, 1);
  assert.equal(results[0].status, 'imported');
  assert.equal(results[0].file, 'USER.md');
  assert.equal(results[0].backup, null);
  assert.equal(fs.readFileSync(path.join(dir, 'USER.md'), 'utf8'), content);
});

test('import: AGENTS.md content lands in RULES.md', async () => {
  const dir = tempContextDir();
  const { results } = await importContextNotes({
    contextDir: dir,
    items: [{ filename: 'AGENTS.md', content: '# Rules from Claude\n1. Be kind.\n' }],
  });
  assert.equal(results[0].status, 'imported');
  assert.equal(results[0].note, 'rules');
  assert.equal(fs.readFileSync(path.join(dir, 'RULES.md'), 'utf8'), '# Rules from Claude\n1. Be kind.\n');
  assert.equal(fs.existsSync(path.join(dir, 'AGENTS.md')), false);
});

test('import: an explicit note target wins over the filename', async () => {
  const dir = tempContextDir();
  const { results } = await importContextNotes({
    contextDir: dir,
    items: [{ filename: 'profile-draft.txt', content: '# Me\n', note: 'memory' }],
  });
  assert.equal(results[0].status, 'imported');
  assert.equal(fs.readFileSync(path.join(dir, 'MEMORY.md'), 'utf8'), '# Me\n');
});

test('import: an unknown filename is skipped and named, never misfiled', async () => {
  const dir = tempContextDir();
  const { results } = await importContextNotes({
    contextDir: dir,
    items: [{ filename: 'shopping-list.md', content: 'eggs\n' }],
  });
  assert.equal(results[0].status, 'skipped');
  assert.match(results[0].message, /shopping-list\.md/);
  assert.deepEqual(fs.readdirSync(dir), []);
});

test('import: an explicitly named bogus note is skipped, not rerouted', async () => {
  const dir = tempContextDir();
  const { results } = await importContextNotes({
    contextDir: dir,
    items: [{ filename: 'USER.md', content: '# U\n', note: 'bogus' }],
  });
  assert.equal(results[0].status, 'skipped');
  assert.deepEqual(fs.readdirSync(dir), []);
});

test('import: an empty file is refused and the saved note is untouched', async () => {
  const dir = tempContextDir();
  fs.writeFileSync(path.join(dir, 'USER.md'), 'KEEP ME', 'utf8');
  const { results } = await importContextNotes({
    contextDir: dir,
    items: [{ filename: 'USER.md', content: '   \n' }],
  });
  assert.equal(results[0].status, 'refused');
  assert.match(results[0].message, /left as-is/);
  assert.equal(fs.readFileSync(path.join(dir, 'USER.md'), 'utf8'), 'KEEP ME');
});

test('import: replacing a note first keeps a timestamped backup', async () => {
  const dir = tempContextDir();
  fs.writeFileSync(path.join(dir, 'USER.md'), 'OLD CONTENT', 'utf8');
  const { results } = await importContextNotes({
    contextDir: dir,
    items: [{ filename: 'USER.md', content: 'NEW CONTENT' }],
    now: new Date(2026, 11, 27, 20, 55, 16),
  });
  assert.equal(results[0].status, 'imported');
  assert.equal(results[0].backup, 'USER.md.bak-import-20261227-205516');
  assert.equal(
    fs.readFileSync(path.join(dir, 'USER.md.bak-import-20261227-205516'), 'utf8'),
    'OLD CONTENT',
  );
  assert.equal(fs.readFileSync(path.join(dir, 'USER.md'), 'utf8'), 'NEW CONTENT');
});

test('import: identical content needs no backup', async () => {
  const dir = tempContextDir();
  fs.writeFileSync(path.join(dir, 'RULES.md'), 'SAME', 'utf8');
  const { results } = await importContextNotes({
    contextDir: dir,
    items: [{ filename: 'RULES.md', content: 'SAME' }],
  });
  assert.equal(results[0].status, 'imported');
  assert.equal(results[0].backup, null);
  assert.deepEqual(fs.readdirSync(dir), ['RULES.md']);
});

// --- The USER name check (anti-trap) ------------------------------------

test('name check: a USER import with no parseable name carries the heads-up', async () => {
  const dir = tempContextDir();
  const { results } = await importContextNotes({
    contextDir: dir,
    items: [{ filename: 'USER.md', content: '- **Name**: Jordan\n' }],
    checkUserName: async () => ({ name: null }),
  });
  assert.equal(results[0].status, 'imported');
  assert.match(results[0].warning, /full name \(first \+ last\)/);
  assert.match(results[0].warning, /what's my name/);
});

test('name check: a parseable full name imports without a warning', async () => {
  const dir = tempContextDir();
  const { results } = await importContextNotes({
    contextDir: dir,
    items: [{ filename: 'USER.md', content: '- **Name**: Jordan Parker\n' }],
    checkUserName: async () => ({ name: 'Jordan Parker' }),
  });
  assert.equal(results[0].warning, undefined);
});

test('name check: a checker failure is reported, never hidden', async () => {
  const dir = tempContextDir();
  const { results } = await importContextNotes({
    contextDir: dir,
    items: [{ filename: 'USER.md', content: '- **Name**: Jordan Parker\n' }],
    checkUserName: async () => { throw new Error('python missing'); },
  });
  assert.equal(results[0].status, 'imported');
  assert.match(results[0].warning, /could not run its name check/);
});

test('name check: only USER imports are checked', async () => {
  const dir = tempContextDir();
  let calls = 0;
  await importContextNotes({
    contextDir: dir,
    items: [
      { filename: 'RULES.md', content: '# R\n' },
      { filename: 'MEMORY.md', content: '# M\n' },
    ],
    checkUserName: async () => { calls += 1; return { name: null }; },
  });
  assert.equal(calls, 0);
});

// --- Export read ---------------------------------------------------------

test('export: readContextNote returns the saved bytes exactly', async () => {
  const dir = tempContextDir();
  const content = '# MEMORY\n- fact with trailing spaces  \n\n';
  await importContextNotes({
    contextDir: dir,
    items: [{ filename: 'MEMORY.md', content }],
  });
  const out = readContextNote(dir, 'memory');
  assert.equal(out.ok, true);
  assert.equal(out.file, 'MEMORY.md');
  assert.equal(out.content, content);
});

test('export: a bad key and a missing file are plain errors', () => {
  const dir = tempContextDir();
  assert.equal(readContextNote(dir, 'bogus').ok, false);
  const missing = readContextNote(dir, 'user');
  assert.equal(missing.ok, false);
  assert.match(missing.error, /nothing to export/);
});

// --- Wiring pins ----------------------------------------------------------

test('wiring: server exposes the import/export endpoints with the real parser', () => {
  const serverJs = read('server.js');
  assert.ok(serverJs.includes("app.post('/api/context/import'"), 'import endpoint exists');
  assert.ok(serverJs.includes("app.get('/api/context/export'"), 'export endpoint exists');
  assert.ok(serverJs.includes("from './server/context-notes.js'"), 'server uses the tested core');
  assert.ok(
    serverJs.includes("path.join(__dirname, 'tools', 'profile_name_check.py')"),
    'name check runs tools/profile_name_check.py (core/profile.py)',
  );
});

test('wiring: the panel has working Import/Export controls and a notice area', () => {
  const section = read('src/components/settings/context-skills-settings-section.ts');
  for (const id of [
    'btn-import-context-note',
    'btn-import-all-context-notes',
    'btn-export-context-note',
    'btn-export-all-context-notes',
    'context-note-import-input',
    'context-notes-import-all-input',
    'context-transfer-notice',
  ]) {
    assert.ok(section.includes(id), `panel carries #${id}`);
  }
  assert.ok(section.includes('Import .md'), 'per-note import is labeled');
  assert.ok(section.includes('Import all'), 'import-all is labeled');
  assert.ok(section.includes('Export all'), 'export-all is labeled');
  assert.ok(section.includes('importNoteFiles'), 'panel calls the import service');
  assert.ok(section.includes('exportAllNotes'), 'panel calls the export-all service');
});

test('wiring: the context manager speaks to the transfer endpoints', () => {
  const cm = read('src/services/context-manager.ts');
  assert.ok(cm.includes("fetch('/api/context/import'"), 'import POSTs to the server');
  assert.ok(cm.includes('/api/context/export?note='), 'export GETs the saved note');
  assert.ok(cm.includes('CONTEXT_NOTE_FILES'), 'canonical filenames are shared');
});

test('wiring: the version is 1.2.33 in the app and the installer', () => {
  const pkg = JSON.parse(read('package.json'));
  assert.equal(pkg.version, '1.2.33');
  assert.ok(read('installer/lumin.iss').includes('#define MyAppVersion "1.2.33"'));
});
