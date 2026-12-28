// Context-notes transfer helpers (Dec 27, 2026, v1.2.1): the testable
// core of the Memory & Skills Import / Export flow.
//
// The four notes Lumin reads in every chat live as files in
// lumin_context/ (USER.md, IDENTITY.md, MEMORY.md, RULES.md). Until
// now the only way to fill them from another AI's files (e.g. the
// USER.md / IDENTITY.md / MEMORY.md / AGENTS.md a Muse setup hands
// over) was copy-paste — and a paste can silently land wrong (the
// owner's own USER.md said "Name: Jordan", one word, and the profile
// parser in core/profile.py only accepts a 2–5-word full name, so
// "what is my name?" answered "I don't know"). This module is the
// file-routing, validation, backup and write logic behind
// POST /api/context/import; server.js owns the HTTP layer and the
// Python name check, which is injected here as `checkUserName` so
// tests never spawn a process.
//
// Honesty rules, same as everywhere else in this app:
// - An import either lands and is reported, or is refused / skipped
//   with a plain reason. Never a silent no-op.
// - An empty file imports nothing and overwrites nothing.
// - A replaced note is first copied to a timestamped
//   <FILE>.bak-import-<stamp> sibling, so an import is recoverable.

import fs from 'node:fs';
import path from 'node:path';

export const CONTEXT_NOTES = [
  { key: 'user', file: 'USER.md' },
  { key: 'identity', file: 'IDENTITY.md' },
  { key: 'memory', file: 'MEMORY.md' },
  { key: 'rules', file: 'RULES.md' },
];

const NOTE_BY_KEY = new Map(CONTEXT_NOTES.map((n) => [n.key, n]));

// Filename stems (lowercase, extension stripped) that route to each
// note. 'agents' is Muse's rules file (AGENTS.md) — it maps to
// Lumin's RULES.md so a two-way sync with a Muse setup just works.
const ROUTE_BY_STEM = new Map([
  ['user', 'user'],
  ['identity', 'identity'],
  ['memory', 'memory'],
  ['rules', 'rules'],
  ['agents', 'rules'],
]);

const ROUTABLE_EXTENSIONS = new Set(['md', 'markdown', 'txt']);

/** The note descriptor for a key ('user' | 'identity' | ...), or null. */
export function contextNoteForKey(key) {
  return NOTE_BY_KEY.get(String(key || '').toLowerCase()) || null;
}

/**
 * Route an imported file's name to a note key, or null when the name
 * matches none of the four notes. Case-insensitive; the extension
 * must be a markdown/text one. AGENTS.md routes to 'rules'.
 */
export function routeContextNoteFile(filename) {
  const base = path.basename(String(filename || '')).trim().toLowerCase();
  if (!base) return null;
  const dot = base.lastIndexOf('.');
  if (dot <= 0) return null;
  const stem = base.slice(0, dot);
  const ext = base.slice(dot + 1);
  if (!ROUTABLE_EXTENSIONS.has(ext)) return null;
  return ROUTE_BY_STEM.get(stem) || null;
}

/** 'YYYYMMDD-HHmmss' in local time — the stamp used in backup names. */
export function importBackupStamp(date = new Date()) {
  const pad = (n) => String(n).padStart(2, '0');
  return (
    `${date.getFullYear()}${pad(date.getMonth() + 1)}${pad(date.getDate())}` +
    `-${pad(date.getHours())}${pad(date.getMinutes())}${pad(date.getSeconds())}`
  );
}

/**
 * Validate one import payload's content. Returns { ok: true } or
 * { ok: false, error } with a plain-language reason for the UI.
 */
export function validateImportContent(content) {
  if (typeof content !== 'string') {
    return { ok: false, error: 'That file could not be read as text, so nothing was imported.' };
  }
  if (!content.trim()) {
    return { ok: false, error: 'That file is empty, so nothing was imported.' };
  }
  return { ok: true };
}

// Copy `filePath` to `<name>.bak-import-<stamp>` next to it, adding
// -2, -3… when a same-second backup already exists. Returns the
// backup's basename, or null when there was nothing to back up.
function backupExistingNote(contextDir, fileName, stamp) {
  const target = path.join(contextDir, fileName);
  if (!fs.existsSync(target)) return null;
  let candidate = `${fileName}.bak-import-${stamp}`;
  let counter = 2;
  while (fs.existsSync(path.join(contextDir, candidate))) {
    candidate = `${fileName}.bak-import-${stamp}-${counter}`;
    counter += 1;
  }
  fs.copyFileSync(target, path.join(contextDir, candidate));
  return candidate;
}

/**
 * Import a batch of note files into `contextDir`.
 *
 * items: [{ filename, content, note? }] — `note` (a note key) pins
 * the target explicitly (the per-note Import button); without it the
 * target is routed from `filename`.
 *
 * deps.checkUserName: optional async (content) => ({ name }) — the
 * server injects the real core/profile.py parse; when it reports no
 * name, the USER result carries the plain heads-up instead of letting
 * the import fail silently the way the one-word paste did. A checker
 * that throws is reported as "couldn't check", never hidden.
 *
 * Returns { results: [...] } with one entry per item:
 * { filename, status: 'imported' | 'skipped' | 'refused', note?,
 *   file?, backup?, warning?, message }.
 */
export async function importContextNotes({ contextDir, items, checkUserName = null, now = new Date() } = {}) {
  const results = [];
  if (!Array.isArray(items)) return { results };
  fs.mkdirSync(contextDir, { recursive: true });
  const stamp = importBackupStamp(now);

  for (const item of items) {
    const filename = String((item && item.filename) || '').trim() || 'unnamed file';
    const namedNote = item && typeof item.note === 'string' && item.note.trim() !== '';
    const explicit = namedNote ? contextNoteForKey(item.note) : null;
    // An explicitly named target wins — and an explicit name that is
    // not one of the four notes is a skip, never a silent reroute.
    const note = namedNote ? explicit : (() => {
      const key = routeContextNoteFile(filename);
      return key ? NOTE_BY_KEY.get(key) : null;
    })();

    if (!note) {
      results.push({
        filename,
        status: 'skipped',
        message: namedNote
          ? `"${filename}" was not imported — the target note it named is not one of the four notes (USER, IDENTITY, MEMORY, RULES).`
          : `"${filename}" doesn't match one of the four notes (USER, IDENTITY, MEMORY, RULES), so it was skipped.`,
      });
      continue;
    }

    const check = validateImportContent(item && item.content);
    if (!check.ok) {
      results.push({
        filename,
        status: 'refused',
        note: note.key,
        file: note.file,
        message: `"${filename}" — ${check.error} Your current ${note.file} was left as-is.`,
      });
      continue;
    }

    const content = item.content;
    const targetPath = path.join(contextDir, note.file);
    let backup = null;
    try {
      const previous = fs.existsSync(targetPath) ? fs.readFileSync(targetPath, 'utf8') : null;
      if (previous !== null && previous !== content) {
        backup = backupExistingNote(contextDir, note.file, stamp);
      }
      fs.writeFileSync(targetPath, content, 'utf8');
    } catch (err) {
      results.push({
        filename,
        status: 'refused',
        note: note.key,
        file: note.file,
        message: `"${filename}" could not be saved (${err.message}). Your current ${note.file} was left as-is.`,
      });
      continue;
    }

    const result = {
      filename,
      status: 'imported',
      note: note.key,
      file: note.file,
      backup,
      message: `Imported into ${note.file}.`,
    };

    if (note.key === 'user' && typeof checkUserName === 'function') {
      try {
        const parsed = await checkUserName(content);
        if (!parsed || !parsed.name) {
          result.warning =
            'Imported — heads-up: the Name line needs a full name (first + last) ' +
            "or Lumin can't answer 'what's my name?' yet.";
        }
      } catch (e) {
        result.warning =
          'Imported — but Lumin could not run its name check just now, so double-check ' +
          'the Name line in USER.md shows a full name (first + last).';
      }
    }

    results.push(result);
  }

  return { results };
}

/**
 * Read one note exactly as saved on disk (the Export source).
 * Returns { ok: true, file, content } or { ok: false, error }.
 */
export function readContextNote(contextDir, key) {
  const note = contextNoteForKey(key);
  if (!note) {
    return { ok: false, error: 'That is not one of the four notes (USER, IDENTITY, MEMORY, RULES).' };
  }
  const target = path.join(contextDir, note.file);
  if (!fs.existsSync(target)) {
    return { ok: false, error: `${note.file} has not been saved yet, so there is nothing to export.` };
  }
  return { ok: true, file: note.file, content: fs.readFileSync(target, 'utf8') };
}
