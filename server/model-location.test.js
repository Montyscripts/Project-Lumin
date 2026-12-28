// Model folder location tests (Dec 27, 2026) — run with:
//   node --test server/model-location.test.js
// The pure logic runs against real temp directories; the only
// host-touching operation (setx) is injected, so no test ever sets
// a real environment variable or touches the host's Ollama.

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import {
  applyUserEnvVar,
  defaultModelsDir,
  ensureModelsDir,
  measureModelsFolder,
  moveModelsFolder,
  pathsRelated,
  planMove,
  readSavedModelsDir,
  resolveModelsDir,
  saveModelsDir,
  validateModelsDirInput,
} from './model-location.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => readFileSync(join(root, rel), 'utf8');

function tempDir(t, label) {
  const dir = fs.mkdtempSync(join(os.tmpdir(), `lumin-${label}-`));
  t.after(() => { try { fs.rmSync(dir, { recursive: true, force: true }); } catch (e) {} });
  return dir;
}

// A miniature of Ollama's on-disk layout: blobs + manifests.
function seedModelsFolder(base) {
  fs.mkdirSync(join(base, 'blobs'), { recursive: true });
  fs.mkdirSync(join(base, 'manifests', 'registry.ollama.ai', 'library', 'llama3.2'), { recursive: true });
  fs.writeFileSync(join(base, 'blobs', 'sha256-aaa'), Buffer.alloc(1000, 1));
  fs.writeFileSync(join(base, 'blobs', 'sha256-bbb'), Buffer.alloc(2000, 2));
  fs.writeFileSync(join(base, 'manifests', 'registry.ollama.ai', 'library', 'llama3.2', 'latest'), '{"schemaVersion":2}');
}

test('default models dir matches Ollama per platform', () => {
  assert.equal(
    defaultModelsDir('win32', 'C:\\Users\\Test'),
    'C:\\Users\\Test\\.ollama\\models',
  );
  assert.equal(
    defaultModelsDir('linux', '/home/test'),
    '/home/test/.ollama/models',
  );
});

test('resolveModelsDir precedence: saved setting, then env, then default', () => {
  const base = { platform: 'linux', homeDir: '/home/test' };
  assert.deepEqual(
    resolveModelsDir({ ...base, savedDir: '/mnt/d/models', envDir: '/env/models' }),
    { dir: '/mnt/d/models', source: 'setting' },
  );
  assert.deepEqual(
    resolveModelsDir({ ...base, savedDir: '  ', envDir: '/env/models' }),
    { dir: '/env/models', source: 'environment' },
  );
  assert.deepEqual(
    resolveModelsDir({ ...base }),
    { dir: '/home/test/.ollama/models', source: 'default' },
  );
});

test('config persistence round-trips the saved folder', (t) => {
  const dir = tempDir(t, 'cfg');
  const configPath = join(dir, 'agent_config.json');
  const examplePath = join(dir, 'agent_config.example.json');
  fs.writeFileSync(examplePath, JSON.stringify({ tts_voice: 'x' }));

  assert.equal(readSavedModelsDir(configPath), null);
  assert.equal(saveModelsDir(configPath, examplePath, '/mnt/d/models'), true);
  assert.equal(readSavedModelsDir(configPath), '/mnt/d/models');
  // Existing keys survive the write (the example was the seed).
  const written = JSON.parse(fs.readFileSync(configPath, 'utf8'));
  assert.equal(written.tts_voice, 'x');
  assert.equal(written.ollama_models_dir, '/mnt/d/models');
  // Overwrite wins.
  assert.equal(saveModelsDir(configPath, examplePath, '/mnt/e/models'), true);
  assert.equal(readSavedModelsDir(configPath), '/mnt/e/models');
});

test('validateModelsDirInput rejects empty and relative paths plainly', () => {
  assert.equal(validateModelsDirInput('').ok, false);
  assert.equal(validateModelsDirInput('   ').ok, false);
  assert.equal(validateModelsDirInput(null).ok, false);
  const rel = validateModelsDirInput('models/sub');
  assert.equal(rel.ok, false);
  assert.match(rel.error, /full folder path/);
  const abs = validateModelsDirInput('/mnt/d/models');
  assert.equal(abs.ok, true);
  assert.equal(abs.dir, '/mnt/d/models');
});

test('ensureModelsDir creates, accepts a writable dir, rejects a file', async (t) => {
  const dir = tempDir(t, 'ensure');
  const nested = join(dir, 'a', 'b', 'models');
  const created = await ensureModelsDir(nested);
  assert.equal(created.ok, true);
  assert.ok(fs.statSync(nested).isDirectory());

  const filePath = join(dir, 'a-file');
  fs.writeFileSync(filePath, 'x');
  const asFile = await ensureModelsDir(filePath);
  assert.equal(asFile.ok, false);
  assert.match(asFile.error, /file, not a folder/);
});

test('measureModelsFolder counts files and bytes, and reports a missing folder', async (t) => {
  const dir = tempDir(t, 'measure');
  seedModelsFolder(dir);
  const stats = await measureModelsFolder(dir);
  assert.equal(stats.exists, true);
  assert.equal(stats.fileCount, 3);
  assert.equal(stats.totalBytes, 3000 + '{"schemaVersion":2}'.length);

  const missing = await measureModelsFolder(join(dir, 'nope'));
  assert.deepEqual(missing, { exists: false, fileCount: 0, totalBytes: 0 });
});

test('pathsRelated spots same, separate, and nested folders', () => {
  assert.equal(pathsRelated('/a/models', '/a/models'), 'same');
  assert.equal(pathsRelated('/a/models', '/b/models'), 'separate');
  assert.equal(pathsRelated('/a/models/sub', '/a/models'), 'a-inside-b');
  assert.equal(pathsRelated('/a/models', '/a/models/sub'), 'b-inside-a');
  assert.equal(pathsRelated('/a/models', '/a/models2'), 'separate');
});

test('planMove: same folder no-ops, same volume renames, unknown or cross volume copies', (t) => {
  const dir = tempDir(t, 'plan');
  const a = join(dir, 'a');
  const b = join(dir, 'b');
  fs.mkdirSync(a); fs.mkdirSync(b);

  assert.equal(planMove(a, a).kind, 'noop');
  assert.deepEqual(planMove(a, b), { kind: 'rename', sameVolume: true });

  const fakeStat = (devs) => (p) => ({ dev: devs[p] ?? devs.default });
  const cross = planMove('/old', '/new', {
    statSync: fakeStat({ '/old': 1, '/new': 2 }),
  });
  assert.deepEqual(cross, { kind: 'copy', sameVolume: false });

  const unknown = planMove('/old', '/new', {
    statSync: () => { throw new Error('missing'); },
  });
  assert.equal(unknown.kind, 'copy');
});

test('moveModelsFolder renames a seeded models folder on the same volume', async (t) => {
  const dir = tempDir(t, 'move-rename');
  const oldDir = join(dir, 'old');
  const newDir = join(dir, 'new');
  seedModelsFolder(oldDir);

  const progress = [];
  const result = await moveModelsFolder(oldDir, newDir, { onProgress: (p) => progress.push(p) });
  assert.equal(result.kind, 'rename');
  assert.equal(result.movedFiles, 3);
  assert.ok(result.movedBytes > 3000);
  // Everything landed; the source entries are gone.
  assert.ok(fs.existsSync(join(newDir, 'blobs', 'sha256-aaa')));
  assert.ok(fs.existsSync(join(newDir, 'manifests', 'registry.ollama.ai', 'library', 'llama3.2', 'latest')));
  assert.equal(fs.readdirSync(oldDir).length, 0);
  assert.ok(progress.length >= 2);
  assert.equal(progress[progress.length - 1].phase, 'done');
});

test('moveModelsFolder copy path moves and verifies across volumes', async (t) => {
  const dir = tempDir(t, 'move-copy');
  const oldDir = join(dir, 'old');
  const newDir = join(dir, 'new');
  seedModelsFolder(oldDir);

  const result = await moveModelsFolder(oldDir, newDir, { kind: 'copy' });
  assert.equal(result.kind, 'copy');
  assert.equal(result.movedFiles, 3);
  assert.ok(fs.existsSync(join(newDir, 'blobs', 'sha256-bbb')));
  assert.equal(fs.readdirSync(oldDir).length, 0);
});

test('a copy that does not check out leaves the originals untouched', async (t) => {
  const dir = tempDir(t, 'move-badcopy');
  const oldDir = join(dir, 'old');
  const newDir = join(dir, 'new');
  seedModelsFolder(oldDir);

  // Sabotage: the "copy" writes a wrong-sized file for one blob.
  const badCp = async (src, dst) => {
    fs.mkdirSync(dst, { recursive: true });
    fs.writeFileSync(join(dst, 'sha256-aaa'), Buffer.alloc(5));
  };
  await assert.rejects(
    moveModelsFolder(oldDir, newDir, { kind: 'copy', cpFn: badCp }),
    /did not check out/,
  );
  // Originals are exactly where they were.
  assert.ok(fs.existsSync(join(oldDir, 'blobs', 'sha256-aaa')));
  assert.equal(fs.statSync(join(oldDir, 'blobs', 'sha256-aaa')).size, 1000);
});

test('a copy that throws leaves the originals untouched', async (t) => {
  const dir = tempDir(t, 'move-throw');
  const oldDir = join(dir, 'old');
  const newDir = join(dir, 'new');
  seedModelsFolder(oldDir);

  await assert.rejects(
    moveModelsFolder(oldDir, newDir, {
      kind: 'copy',
      cpFn: async () => { throw new Error('disk went away'); },
    }),
    /disk went away/,
  );
  assert.ok(fs.existsSync(join(oldDir, 'blobs', 'sha256-bbb')));
});

test('moveModelsFolder no-ops on the same folder and refuses nested folders', async (t) => {
  const dir = tempDir(t, 'move-guards');
  const oldDir = join(dir, 'models');
  seedModelsFolder(oldDir);

  const noop = await moveModelsFolder(oldDir, oldDir);
  assert.equal(noop.kind, 'noop');
  assert.ok(fs.existsSync(join(oldDir, 'blobs', 'sha256-aaa')));

  await assert.rejects(
    moveModelsFolder(oldDir, join(oldDir, 'sub')),
    /separate folders/,
  );
  assert.ok(fs.existsSync(join(oldDir, 'blobs', 'sha256-aaa')));
});

test('applyUserEnvVar: Windows uses setx, other platforms persist config-only', async () => {
  const calls = [];
  const fakeRun = async (cmd, args) => { calls.push([cmd, args]); };

  const win = await applyUserEnvVar('OLLAMA_MODELS', 'D:\\LuminModels', {
    platform: 'win32',
    runCommand: fakeRun,
  });
  assert.deepEqual(win, { applied: 'user-environment' });
  assert.deepEqual(calls, [['setx', ['OLLAMA_MODELS', 'D:\\LuminModels']]]);

  calls.length = 0;
  const linux = await applyUserEnvVar('OLLAMA_MODELS', '/mnt/models', {
    platform: 'linux',
    runCommand: fakeRun,
  });
  assert.deepEqual(linux, { applied: 'config-only' });
  assert.equal(calls.length, 0);
});

test('server + UI wiring for the model folder feature is in place', () => {
  const serverJs = read('server.js');
  const mainTsx = read('src/main.tsx');
  const sectionTs = read('src/components/settings/model-settings-section.ts');

  assert.ok(serverJs.includes("'ollama_models_dir'"), 'config allowlist is missing ollama_models_dir');
  assert.ok(serverJs.includes("app.get('/api/models/location'"), 'server is missing GET /api/models/location');
  assert.ok(serverJs.includes("app.post('/api/models/location'"), 'server is missing POST /api/models/location');
  assert.ok(serverJs.includes("app.post('/api/models/location/move'"), 'server is missing the move endpoint');
  assert.ok(serverJs.includes("app.get('/api/models/location/move/status'"), 'server is missing the move status endpoint');
  assert.ok(serverJs.includes("spawn('ollama', ['serve']"), 'server never starts Ollama with the chosen folder');
  assert.ok(serverJs.includes('OLLAMA_MODELS: modelsDir'), 'the Ollama restart must carry the folder in its env');

  assert.ok(mainTsx.includes('public async loadModelLocation'), 'main.tsx is missing loadModelLocation');
  assert.ok(mainTsx.includes('public async applyModelFolder'), 'main.tsx is missing applyModelFolder');
  assert.ok(mainTsx.includes('public async moveModelsToFolder'), 'main.tsx is missing moveModelsToFolder');
  assert.ok(mainTsx.includes("fetch('/api/models/location/move/status')"), 'main.tsx must poll the move job');

  assert.ok(sectionTs.includes('Where Your Models Live'), 'settings section is missing the model folder UI');
  assert.ok(sectionTs.includes('Move My Models There Too'), 'settings section is missing the move action');
  assert.ok(sectionTs.includes("won't show in the picker"), 'settings section must warn about the unmoved-models trap');
});
