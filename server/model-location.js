// Model folder location helpers (Dec 27, 2026): where Ollama keeps
// its models is Ollama's OLLAMA_MODELS setting — Lumin never managed
// it, so users with a small C: drive had to move models by hand at
// the OS level. This module is the testable core of the in-app flow
// (Settings -> Models -> "Where Your Models Live"): detecting the
// current folder, validating a new one, measuring what's there, and
// moving it safely. server.js wires these to HTTP endpoints and owns
// the live Ollama stop/start; the only host-touching piece here is
// applyUserEnvVar, and it takes an injectable command runner so tests
// never set a real environment variable.

import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { spawn } from 'node:child_process';

export const MODELS_DIR_CONFIG_KEY = 'ollama_models_dir';

// ---------------------------------------------------------------------------
// Detection
// ---------------------------------------------------------------------------

// Ollama's own default models folder for a platform/home pair.
export function defaultModelsDir(platform = process.platform, homeDir = os.homedir()) {
  const p = platform === 'win32' ? path.win32 : path.posix;
  return p.join(homeDir, '.ollama', 'models');
}

// Which folder counts as "current", in the order Lumin honors it:
// the saved in-app setting, then the OLLAMA_MODELS environment
// variable Ollama itself reads, then Ollama's default.
export function resolveModelsDir({ savedDir = null, envDir = null, platform = process.platform, homeDir = os.homedir() } = {}) {
  const saved = typeof savedDir === 'string' ? savedDir.trim() : '';
  if (saved) return { dir: saved, source: 'setting' };
  const env = typeof envDir === 'string' ? envDir.trim() : '';
  if (env) return { dir: env, source: 'environment' };
  return { dir: defaultModelsDir(platform, homeDir), source: 'default' };
}

// ---------------------------------------------------------------------------
// Config persistence (agent_config.json -> ollama_models_dir)
// ---------------------------------------------------------------------------

export function readSavedModelsDir(configPath) {
  try {
    if (!fs.existsSync(configPath)) return null;
    const cfg = JSON.parse(fs.readFileSync(configPath, 'utf8'));
    const value = cfg ? cfg[MODELS_DIR_CONFIG_KEY] : null;
    return typeof value === 'string' && value.trim() ? value.trim() : null;
  } catch (e) {
    return null;
  }
}

// Mirrors saveActiveModelConfig's read pattern: existing config wins,
// then the shipped example, then an empty object.
export function saveModelsDir(configPath, examplePath, dir) {
  let config = {};
  try {
    if (fs.existsSync(configPath)) {
      config = JSON.parse(fs.readFileSync(configPath, 'utf8'));
    } else if (examplePath && fs.existsSync(examplePath)) {
      config = JSON.parse(fs.readFileSync(examplePath, 'utf8'));
    }
  } catch (e) {}
  if (!config || typeof config !== 'object') config = {};
  config[MODELS_DIR_CONFIG_KEY] = dir;
  try {
    fs.writeFileSync(configPath, JSON.stringify(config, null, 2), 'utf8');
    return true;
  } catch (e) {
    return false;
  }
}

// ---------------------------------------------------------------------------
// Validation — plain-language errors only, these strings reach the UI.
// ---------------------------------------------------------------------------

export function validateModelsDirInput(raw) {
  if (typeof raw !== 'string' || !raw.trim()) {
    return { ok: false, error: 'Type the folder where your models should live first.' };
  }
  const dir = raw.trim();
  if (!path.isAbsolute(dir)) {
    return { ok: false, error: 'That is not a full folder path. It should start with a drive letter or a slash — for example D:\\LuminModels.' };
  }
  return { ok: true, dir: path.resolve(dir) };
}

// Create the folder if needed, then prove it is a writable directory.
export async function ensureModelsDir(dir) {
  let stat = null;
  try {
    stat = await fs.promises.stat(dir);
  } catch (e) {}
  if (stat && !stat.isDirectory()) {
    return { ok: false, error: 'That path is a file, not a folder. Pick a folder for your models.' };
  }
  if (!stat) {
    try {
      await fs.promises.mkdir(dir, { recursive: true });
      stat = await fs.promises.stat(dir);
    } catch (e) {
      return { ok: false, error: 'Lumin could not create that folder. Check the path and pick a spot your account is allowed to write to.' };
    }
    if (!stat.isDirectory()) {
      return { ok: false, error: 'That path is a file, not a folder. Pick a folder for your models.' };
    }
  }
  const probe = path.join(dir, `.lumin-write-test-${process.pid}-${Date.now()}`);
  try {
    await fs.promises.writeFile(probe, 'ok', 'utf8');
    await fs.promises.unlink(probe);
  } catch (e) {
    return { ok: false, error: 'Lumin cannot write to that folder. Pick a different folder, or check its permissions.' };
  }
  return { ok: true, dir };
}

// ---------------------------------------------------------------------------
// Folder measurement + path relationships
// ---------------------------------------------------------------------------

// Recursive file count + total bytes. Symlinks are counted by their
// own size and never followed, so a stray link can't loop the walk.
export async function measureModelsFolder(dir) {
  const result = { exists: false, fileCount: 0, totalBytes: 0 };
  let rootStat;
  try {
    rootStat = await fs.promises.lstat(dir);
  } catch (e) {
    return result;
  }
  if (!rootStat.isDirectory()) return result;
  result.exists = true;
  const walk = async (current) => {
    let entries;
    try {
      entries = await fs.promises.readdir(current, { withFileTypes: true });
    } catch (e) {
      return;
    }
    for (const entry of entries) {
      const full = path.join(current, entry.name);
      if (entry.isDirectory()) {
        await walk(full);
      } else {
        try {
          const st = await fs.promises.lstat(full);
          result.fileCount += 1;
          result.totalBytes += st.size;
        } catch (e) {}
      }
    }
  };
  await walk(dir);
  return result;
}

function normalizeForCompare(p, platform) {
  const resolved = path.resolve(p);
  return platform === 'win32' ? resolved.toLowerCase() : resolved;
}

// 'same' | 'a-inside-b' | 'b-inside-a' | 'separate'
export function pathsRelated(a, b, platform = process.platform) {
  const na = normalizeForCompare(a, platform);
  const nb = normalizeForCompare(b, platform);
  if (na === nb) return 'same';
  const sep = path.sep;
  if (na.startsWith(nb + sep)) return 'a-inside-b';
  if (nb.startsWith(na + sep)) return 'b-inside-a';
  return 'separate';
}

// ---------------------------------------------------------------------------
// Move planning + execution
// ---------------------------------------------------------------------------

function deviceOfExistingPath(target, statSync) {
  let current = path.resolve(target);
  for (;;) {
    try {
      return statSync(current).dev;
    } catch (e) {
      const parent = path.dirname(current);
      if (parent === current) return null;
      current = parent;
    }
  }
}

// Decide how a move would run BEFORE doing it: same folder is a
// no-op; same volume can rename (fast); anything else — or anything
// we can't prove — takes the safe copy-verify-delete path.
export function planMove(oldDir, newDir, deps = {}) {
  const statSync = deps.statSync || fs.statSync;
  const platform = deps.platform || process.platform;
  if (pathsRelated(oldDir, newDir, platform) === 'same') {
    return { kind: 'noop', sameVolume: true };
  }
  let oldDev = null;
  let newDev = null;
  try { oldDev = statSync(path.resolve(oldDir)).dev; } catch (e) {}
  newDev = deviceOfExistingPath(newDir, statSync);
  if (oldDev !== null && newDev !== null && oldDev === newDev) {
    return { kind: 'rename', sameVolume: true };
  }
  return { kind: 'copy', sameVolume: false };
}

async function moveEntryWithRename(src, dst, ctx) {
  let dstStat = null;
  try { dstStat = await fs.promises.lstat(dst); } catch (e) {}
  if (!dstStat) {
    await ctx.renameFn(src, dst);
    return;
  }
  const srcStat = await fs.promises.lstat(src);
  if (srcStat.isDirectory() && dstStat.isDirectory()) {
    // Merge: move each child across, then remove the emptied source dir.
    const children = await fs.promises.readdir(src);
    for (const child of children) {
      await moveEntryWithRename(path.join(src, child), path.join(dst, child), ctx);
    }
    await fs.promises.rmdir(src);
    return;
  }
  // A file (or link) already sits at the destination — replace it.
  await ctx.rmFn(dst, { recursive: true, force: true });
  await ctx.renameFn(src, dst);
}

// Manifest of relPath -> size for a file or a whole folder tree, so
// a copy can be verified file-by-file even when the destination
// folder already holds other models of the user's.
async function buildManifest(root) {
  const manifest = new Map();
  const st = await fs.promises.lstat(root);
  if (!st.isDirectory()) {
    manifest.set('.', st.size);
    return manifest;
  }
  const walk = async (current, rel) => {
    const entries = await fs.promises.readdir(current, { withFileTypes: true });
    for (const entry of entries) {
      const full = path.join(current, entry.name);
      const childRel = rel ? `${rel}/${entry.name}` : entry.name;
      if (entry.isDirectory()) {
        await walk(full, childRel);
      } else {
        const s = await fs.promises.lstat(full);
        manifest.set(childRel, s.size);
      }
    }
  };
  await walk(root, '');
  return manifest;
}

async function copyEntryVerified(src, dst, ctx) {
  const manifest = await buildManifest(src);
  await ctx.cpFn(src, dst, { recursive: true });
  // Verify BEFORE deleting anything: every source file must exist at
  // the destination with the exact same size.
  for (const [rel, size] of manifest) {
    const target = rel === '.' ? dst : path.join(dst, ...rel.split('/'));
    let st = null;
    try { st = await fs.promises.lstat(target); } catch (e) {}
    if (!st || st.size !== size) {
      throw new Error(`The copy of "${path.basename(src)}" did not check out — your original models were left exactly where they were.`);
    }
  }
  await ctx.rmFn(src, { recursive: true, force: true });
}

// Move every entry of oldDir into newDir. Copy-path entries are
// verified (file count + bytes) BEFORE their originals are deleted,
// so a failed move never loses a model. Throws a plain-language
// Error on failure; err.movedAny tells the caller whether some
// entries already landed in the new folder (recovery hint).
export async function moveModelsFolder(oldDir, newDir, options = {}) {
  const ctx = {
    renameFn: options.renameFn || fs.promises.rename,
    cpFn: options.cpFn || fs.promises.cp,
    rmFn: options.rmFn || fs.promises.rm,
  };
  const onProgress = typeof options.onProgress === 'function' ? options.onProgress : () => {};
  const plan = options.kind ? { kind: options.kind, sameVolume: options.kind === 'rename' } : planMove(oldDir, newDir, options);
  if (plan.kind === 'noop') {
    return { kind: 'noop', movedFiles: 0, movedBytes: 0 };
  }
  const relation = pathsRelated(oldDir, newDir, options.platform || process.platform);
  if (relation === 'a-inside-b' || relation === 'b-inside-a') {
    throw new Error('The new folder is inside the old one (or the other way around) — pick two separate folders.');
  }
  const before = await measureModelsFolder(oldDir);
  if (!before.exists || before.fileCount === 0) {
    return { kind: plan.kind, movedFiles: 0, movedBytes: 0 };
  }
  await fs.promises.mkdir(newDir, { recursive: true });
  const entries = await fs.promises.readdir(oldDir);
  let movedBytes = 0;
  let movedFiles = 0;
  let movedAny = false;
  onProgress({ phase: 'moving', filesDone: 0, filesTotal: before.fileCount, bytesDone: 0, bytesTotal: before.totalBytes, currentItem: '' });
  try {
    for (const entry of entries) {
      const src = path.join(oldDir, entry);
      const dst = path.join(newDir, entry);
      const entryMeasure = await measureModelsFolder(src);
      let entryFiles = entryMeasure.fileCount;
      let entryBytes = entryMeasure.totalBytes;
      try {
        const st = await fs.promises.lstat(src);
        if (!st.isDirectory()) { entryFiles = 1; entryBytes = st.size; }
      } catch (e) {}
      onProgress({ phase: 'moving', filesDone: movedFiles, filesTotal: before.fileCount, bytesDone: movedBytes, bytesTotal: before.totalBytes, currentItem: entry });
      if (plan.kind === 'rename') {
        try {
          await moveEntryWithRename(src, dst, ctx);
        } catch (err) {
          if (err && err.code === 'EXDEV') {
            await copyEntryVerified(src, dst, ctx);
          } else {
            throw err;
          }
        }
      } else {
        await copyEntryVerified(src, dst, ctx);
      }
      movedAny = true;
      movedFiles += entryFiles;
      movedBytes += entryBytes;
      onProgress({ phase: 'moving', filesDone: movedFiles, filesTotal: before.fileCount, bytesDone: movedBytes, bytesTotal: before.totalBytes, currentItem: entry });
    }
  } catch (err) {
    if (err && typeof err === 'object') err.movedAny = movedAny;
    throw err;
  }
  onProgress({ phase: 'done', filesDone: movedFiles, filesTotal: before.fileCount, bytesDone: movedBytes, bytesTotal: before.totalBytes, currentItem: '' });
  return { kind: plan.kind, movedFiles, movedBytes };
}

// ---------------------------------------------------------------------------
// Applying the choice to the OS (thin wrapper — injectable for tests)
// ---------------------------------------------------------------------------

function runCommand(command, args) {
  return new Promise((resolve, reject) => {
    let child;
    try {
      child = spawn(command, args, { stdio: 'ignore', windowsHide: true });
    } catch (err) {
      reject(err);
      return;
    }
    child.on('error', reject);
    child.on('close', (code) => {
      if (code === 0) resolve();
      else reject(new Error(`${command} exited with code ${code}`));
    });
  });
}

// Windows: set the USER environment variable OLLAMA_MODELS via setx
// (argument-array spawn — no shell, so the path needs no quoting).
// Anywhere else there is no user-env store Lumin can write, so the
// choice persists in config only and is applied to any Ollama
// process Lumin itself spawns.
export async function applyUserEnvVar(name, value, deps = {}) {
  const platform = deps.platform || process.platform;
  if (platform !== 'win32') return { applied: 'config-only' };
  const run = deps.runCommand || runCommand;
  await run('setx', [name, value]);
  return { applied: 'user-environment' };
}
