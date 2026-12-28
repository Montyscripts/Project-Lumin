// Compiles the pure TypeScript service modules that the Node test
// suites (server/*.test.js) exercise into plain JavaScript under
// .test-services/, so `npm test` runs on Node versions without
// native TypeScript type-stripping (e.g. Node 20) as well as on
// current Node. Uses the project's own TypeScript (devDependency).
// The modules are self-contained (no imports), so a per-file
// transpile is exact — no bundler or module resolution involved.
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const outDir = join(root, '.test-services');
const modules = [
  'assistant-name-sync',
  'dictation-bar',
  'speech-utils',
  'voice-call-machine',
];

mkdirSync(outDir, { recursive: true });
for (const name of modules) {
  const srcPath = join(root, 'src', 'services', `${name}.ts`);
  const source = readFileSync(srcPath, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.ESNext,
      target: ts.ScriptTarget.ES2022,
    },
    fileName: `${name}.ts`,
  });
  writeFileSync(join(outDir, `${name}.js`), outputText);
}
