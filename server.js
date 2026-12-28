import express from 'express';
import { createServer } from 'http';
import { WebSocketServer } from 'ws';
import { spawn } from 'child_process';
import path from 'path';
import fs from 'fs';
import os from 'os';
import crypto from 'crypto';
import { fileURLToPath } from 'url';
import helmet from 'helmet';
import rateLimit from 'express-rate-limit';
import { MsEdgeTTS, OUTPUT_FORMAT } from 'msedge-tts';
import {
  clearThreadMessages,
  createThread,
  deleteThread,
  deleteThreadMessage,
  deleteThreadSection,
  emptyMemoryData,
  listThreadSummaries,
  normalizeMemoryData,
  openThread,
  pinThreadMessage,
  setLastAssistantMessageModel,
} from './server/threads.js';
import { createClientLifecycle } from './server/client-lifecycle.js';
import {
  applyUserEnvVar,
  ensureModelsDir,
  measureModelsFolder,
  moveModelsFolder,
  pathsRelated,
  readSavedModelsDir,
  resolveModelsDir,
  saveModelsDir,
  validateModelsDirInput,
} from './server/model-location.js';
import {
  buildSttCommand,
  parseSttOutput,
  sttExtensionForMime,
  STT_TIMEOUT_MS,
  validateSttBody,
} from './server/stt.js';
import {
  importContextNotes,
  readContextNote,
} from './server/context-notes.js';

// Pure local Ollama - local execution pipeline
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = process.env.PORT || 3000;
const isProd = process.env.NODE_ENV === 'production' || process.env.NODE_ENV !== 'development';
const isPlatformEnv = process.env.DISABLE_HMR === 'true' || !!process.env.K_SERVICE;

// Local-only: the server binds loopback (127.0.0.1) and nothing else.
// There is no remote-access option — no bind-all env var, no toggle.
// Remote access was removed Dec 16, 2026: it was unused and made the
// app feel less stable. The web UI runs on this same machine only.

// Structured Logger Helper
const logger = {
  info: (msg, ...meta) => console.log(`[${new Date().toISOString()}] [INFO] ${msg}`, ...meta),
  warn: (msg, ...meta) => console.warn(`[${new Date().toISOString()}] [WARN] ${msg}`, ...meta),
  error: (msg, ...meta) => console.error(`[${new Date().toISOString()}] [ERROR] ${msg}`, ...meta),
  debug: (msg, ...meta) => {
    if (process.env.LUMIN_DEBUG === 'true') {
      console.debug(`[${new Date().toISOString()}] [DEBUG] ${msg}`, ...meta);
    }
  }
};

// Helper to convert raw 24kHz 16-bit mono PCM into a standard WAV buffer that browsers can natively decode
function pcmToWav(pcmBuffer, sampleRate = 24000) {
  const numChannels = 1;
  const bitsPerSample = 16;
  const byteRate = (sampleRate * numChannels * bitsPerSample) / 8;
  const blockAlign = (numChannels * bitsPerSample) / 8;
  const dataSize = pcmBuffer.length;
  const chunkSize = 36 + dataSize;

  const buffer = Buffer.alloc(44 + dataSize);

  // RIFF chunk descriptor
  buffer.write('RIFF', 0);
  buffer.writeUInt32LE(chunkSize, 4);
  buffer.write('WAVE', 8);

  // sub-chunk 1: "fmt "
  buffer.write('fmt ', 12);
  buffer.writeUInt32LE(16, 16); // Subchunk1Size for PCM
  buffer.writeUInt16LE(1, 20);  // AudioFormat = 1 (PCM)
  buffer.writeUInt16LE(numChannels, 22);
  buffer.writeUInt32LE(sampleRate, 24);
  buffer.writeUInt32LE(byteRate, 28);
  buffer.writeUInt16LE(blockAlign, 32);
  buffer.writeUInt16LE(bitsPerSample, 34);

  // sub-chunk 2: "data"
  buffer.write('data', 36);
  buffer.writeUInt32LE(dataSize, 40);

  // copy raw PCM data
  pcmBuffer.copy(buffer, 44);

  return buffer;
}

const app = express();

// Security Headers via Helmet (with CSP disabled for Vite dev compatibility)
app.use(
  helmet({
    contentSecurityPolicy: false,
    crossOriginEmbedderPolicy: false,
  })
);

// Upload routes carry base64-in-JSON (Dec 27, 2026 re-audit F10):
// the UI promises a 100MB per-file limit and the handlers enforce
// 100MB on the DECODED bytes, but the global 10MB JSON cap killed
// any file over ~7.5MB with a 413 before the handler ever ran —
// the stated limit was not the real limit. The upload routes get a
// parser sized for the claim (100MB binary ≈ 134MB base64 + JSON
// overhead); every other route keeps the tight 10MB cap.
const uploadJsonParser = express.json({ limit: '150mb' });
app.use('/api/upload', uploadJsonParser);
app.use('/api/upload-batch', uploadJsonParser);
app.use(express.json({ limit: '10mb' }));
app.use(express.urlencoded({ limit: '10mb', extended: true }));

// Rate limiting (defense-in-depth; the UI polls heartbeat every ~7s, so the
// limit is generous: 600 requests per 15 minutes per IP).
const apiLimiter = rateLimit({
  windowMs: 15 * 60 * 1000,
  limit: 600,
  standardHeaders: 'draft-7',
  legacyHeaders: false,
  message: { success: false, error: 'Too many requests. Please wait a moment and try again.' },
});
app.use('/api', apiLimiter);

// ---- Local access token (defense-in-depth) ----
// The server binds loopback (127.0.0.1) only, so only processes on this
// machine can reach it. The token is generated once, stored in
// .lumin_token (mode 0600, git-ignored), and never logged. Loopback
// requests are exempt: the web UI is served by this same server on
// the same machine and makes ~25 unauthenticated fetch/beacon calls, so the
// loopback interface is the trust boundary here.
const TOKEN_FILE = path.join(__dirname, '.lumin_token');
function getOrCreateLocalToken() {
  try {
    if (fs.existsSync(TOKEN_FILE)) {
      const existing = fs.readFileSync(TOKEN_FILE, 'utf8').trim();
      if (existing) return existing;
    }
  } catch (e) {
    // Fall through to creation.
  }
  const token = crypto.randomBytes(32).toString('hex');
  try {
    fs.writeFileSync(TOKEN_FILE, token + '\n', { mode: 0o600 });
    try {
      fs.chmodSync(TOKEN_FILE, 0o600);
    } catch (e) {}
    logger.warn('[Auth] Created new local API token in .lumin_token (mode 0600). It is required for non-localhost API access; keep it private.');
  } catch (e) {
    logger.error('[Auth] Could not persist local API token:', e.message);
  }
  return token;
}
const LOCAL_API_TOKEN = getOrCreateLocalToken();

function isLoopbackAddress(address) {
  return address === '127.0.0.1' || address === '::1' || address === '::ffff:127.0.0.1';
}
function isLoopbackRequest(req) {
  return isLoopbackAddress(req.socket?.remoteAddress || '');
}
function requestPresentsToken(req) {
  const authHeader = req.headers?.authorization || '';
  const bearer = authHeader.startsWith('Bearer ') ? authHeader.slice(7).trim() : '';
  const xToken = (req.headers?.['x-lumin-token'] || '').trim();
  const queryToken = (req.query?.token || '').trim();
  const presented = bearer || xToken || queryToken;
  if (!presented) return false;
  const a = Buffer.from(presented);
  const b = Buffer.from(LOCAL_API_TOKEN);
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}
function requireLocalToken(req, res, next) {
  if (isLoopbackRequest(req) || requestPresentsToken(req)) return next();
  return res.status(401).json({
    success: false,
    error: 'Unauthorized: this server requires the local API token for non-localhost access. See .lumin_token or SECURITY.md.',
  });
}
app.use('/api', requireLocalToken);

// Create standard HTTP server
const server = createServer(app);

// Create WebSocket server for terminal streaming
const wss = new WebSocketServer({ noServer: true });

// Ollama keep_alive for model preload/generate requests (Dec 22,
// 2026): -1 keeps the model resident indefinitely so a conversation
// never pays the cold model-load cost mid-chat. Override with the
// LUMIN_OLLAMA_KEEP_ALIVE env var (seconds, 0, or a duration like
// "30m"). The Python provider resolves the same setting its own way.
const OLLAMA_KEEP_ALIVE = (() => {
  const raw = (process.env.LUMIN_OLLAMA_KEEP_ALIVE || '').trim();
  if (!raw) return -1;
  const asNumber = Number(raw);
  return Number.isNaN(asNumber) ? raw : asNumber;
})();

// Fire-and-forget model warm-up: preload the likely chat model when
// the backend starts so the first user message is answered by an
// already-resident model. The agent warms its own pick on startup
// too; both are the same idempotent Ollama preload. Silent on
// failure — Ollama may simply not be running yet.
function warmUpOllamaModel() {
  try {
    const ollamaHost = process.env.OLLAMA_HOST || 'http://127.0.0.1:11434';
    let model = 'llama3.2:3b';
    try {
      const cfg = JSON.parse(fs.readFileSync(path.join(__dirname, 'agent_config.json'), 'utf8'));
      const forced = typeof cfg?.force_model === 'string' ? cfg.force_model.trim() : '';
      // A Cloud Brain lock ("cloud_brain" / "cloud_brain:<provider>",
      // mirroring core/agent.py) needs no local preload.
      if (forced && forced !== 'cloud_brain' && !forced.startsWith('cloud_brain:')) {
        model = forced;
      }
    } catch (e) { /* no config yet — the starter model is the pick */ }
    fetch(`${ollamaHost}/api/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model, prompt: '', keep_alive: OLLAMA_KEEP_ALIVE }),
    }).catch(() => {});
  } catch (e) { /* warm-up is best effort only */ }
}

// Global state for Python agent process
let agentProcess = null;
// No-client shutdown lifecycle: a page refresh looks exactly like a tab
// close to the server, so the grace period is 30s and any reconnect or
// live-tab heartbeat cancels a pending shutdown (see
// server/client-lifecycle.js).
const clientLifecycle = createClientLifecycle({
  getClientCount: () => clients.size,
  onShutdown: () => {
    if (!shouldKeepServerAlive(false)) {
      shutdownDesktopStack('no_active_clients_timeout', false);
    } else {
      console.log(`[Server] Keep-alive active — HTTP remains on port ${PORT}. Stopping idle agent process tree.`);
      killAgentProcessTree();
    }
  },
});
const clients = new Set();
const scrollback = [];
const MAX_SCROLLBACK = 500;
const MAX_SCROLLBACK_BYTES = 1024 * 1024; // 1 MB total; trim oldest entries first
let scrollbackBytes = 0;

// Single choke point for scrollback writes so the entry count and the byte
// total stay in sync (direct scrollback.push calls bypass the cap).
function pushScrollback(text) {
  scrollback.push(text);
  scrollbackBytes += Buffer.byteLength(text, 'utf8');
  while ((scrollback.length > MAX_SCROLLBACK || scrollbackBytes > MAX_SCROLLBACK_BYTES) && scrollback.length > 0) {
    const removed = scrollback.shift();
    scrollbackBytes -= Buffer.byteLength(removed, 'utf8');
  }
}

// Helper to push to scrollback and broadcast
function broadcastTerminalOutput(data) {
  const text = data.toString('utf8');
  if (!text) return;
  pushScrollback(text);

  const message = JSON.stringify({ type: 'output', data: text });
  for (const client of clients) {
    try {
      client.send(message);
    } catch (e) {
      console.error('Error broadcasting to client:', e);
    }
  }
}

// Broadcast agent process status
function broadcastStatus() {
  const message = JSON.stringify({
    type: 'status',
    running: agentProcess !== null,
  });
  for (const client of clients) {
    try {
      client.send(message);
    } catch (e) {}
  }
}

// Helper to resolve the best Python executable (prioritizing bundled runtime and project-local virtual environment)
function resolvePythonInterpreter() {
  if (process.env.LUMIN_PYTHON_PATH && fs.existsSync(process.env.LUMIN_PYTHON_PATH)) {
    return process.env.LUMIN_PYTHON_PATH;
  }
  const isWindows = process.platform === 'win32';
  if (isWindows) {
    // 1. Prioritize bundled portable embeddable Python (for standalone Windows setup)
    const bundledPy = path.join(__dirname, 'runtime', 'python', 'python.exe');
    if (fs.existsSync(bundledPy)) return bundledPy;
    // 2. Check local project venv
    const venvPy = path.join(__dirname, 'venv', 'Scripts', 'python.exe');
    if (fs.existsSync(venvPy)) return venvPy;
    const dotVenvPy = path.join(__dirname, '.venv', 'Scripts', 'python.exe');
    if (fs.existsSync(dotVenvPy)) return dotVenvPy;
    return 'python';
  } else {
    const venvPy = path.join(__dirname, 'venv', 'bin', 'python3');
    if (fs.existsSync(venvPy)) return venvPy;
    const venvPyAlt = path.join(__dirname, 'venv', 'bin', 'python');
    if (fs.existsSync(venvPyAlt)) return venvPyAlt;
    const dotVenvPy = path.join(__dirname, '.venv', 'bin', 'python3');
    if (fs.existsSync(dotVenvPy)) return dotVenvPy;
    return 'python3';
  }
}

// Spawn the Python agent process
function startAgent() {
  if (agentProcess !== null) {
    return agentProcess;
  }

  const isWindows = process.platform === 'win32';
  const pythonBin = resolvePythonInterpreter();

  console.log(`Launching Python agent with interpreter: ${pythonBin}`);
  scrollback.length = 0; // Clear previous session scrollback!
  scrollbackBytes = 0;
  pushScrollback('\n[System: Launching agent process...]\n');

  let proc = null;

  // Let's check what files exist
  const batPath = path.join(__dirname, 'start_agent.bat');
  const shPath = path.join(__dirname, 'start_agent.sh');
  const pyPath = path.join(__dirname, 'agent.py');

  // Prepend venv paths to environment PATH if present
  let envPath = process.env.PATH || '';
  if (isWindows) {
    const venvScripts = path.join(__dirname, 'venv', 'Scripts');
    if (fs.existsSync(venvScripts)) {
      envPath = `${venvScripts};${envPath}`;
    }
  } else {
    const venvBin = path.join(__dirname, 'venv', 'bin');
    if (fs.existsSync(venvBin)) {
      envPath = `${venvBin}:${envPath}`;
    }
  }

  const spawnEnv = { 
    ...process.env, 
    PATH: envPath,
    PYTHONUNBUFFERED: '1', 
    PYTHONIOENCODING: 'utf-8',
    LUMIN_WEB_UI: '1',
    LUMIN_DISABLE_LOCAL_TTS: '1'
  };

  if (fs.existsSync(pyPath)) {
    console.log(`Detected local agent.py. Launching interpreter (${pythonBin}) directly...`);
    proc = spawn(pythonBin, ['agent.py'], {
      cwd: __dirname,
      env: spawnEnv,
      windowsHide: true,
      stdio: ['pipe', 'pipe', 'pipe'],
    });
  } else if (isWindows && fs.existsSync(batPath)) {
    proc = spawn('cmd.exe', ['/c', 'start_agent.bat'], {
      cwd: __dirname,
      env: spawnEnv,
      shell: false,
      windowsHide: true,
      stdio: ['pipe', 'pipe', 'pipe'],
    });
  } else if (!isWindows && fs.existsSync(shPath)) {
    proc = spawn('/bin/bash', ['start_agent.sh'], {
      cwd: __dirname,
      env: spawnEnv,
    });
  } else {
    // No agent entry point found. Do NOT simulate one: a fake agent that
    // prints invented hardware details misrepresents the environment and
    // hides the real problem. Fail loudly instead.
    const message = '[System: agent.py not found — cannot start the agent. Place agent.py (or start_agent.bat / start_agent.sh) in the project folder and reconnect.]';
    console.error(`[Server] ${message}`);
    pushScrollback(`\n${message}\n`);
    broadcastStatus();
    return null;
  }

  agentProcess = proc;

  // Preload the chat model while the agent boots (see
  // warmUpOllamaModel): the first message should meet a warm model.
  warmUpOllamaModel();

  proc.on('error', (err) => {
    console.error('[Server] Child process error:', err);
    pushScrollback(`\n[System: Agent process error: ${err.message}]\n`);
    broadcastTerminalOutput(Buffer.from(`\n[System: Process Error (${err.message})]\n`));
    agentProcess = null;
    broadcastStatus();
  });

  if (proc.stdin) {
    proc.stdin.on('error', (err) => {
      console.error('[Server] Child process stdin error:', err);
    });
  }

  proc.stdout.on('data', (data) => {
    broadcastTerminalOutput(data);
  });

  proc.stderr.on('data', (data) => {
    broadcastTerminalOutput(data);
  });

  proc.on('close', (code) => {
    console.log(`Agent process exited with code ${code}`);
    pushScrollback(`\n[System: Agent process exited with code ${code}]\n`);
    if (code !== 0 && code !== null) {
      const errorAdvice = [
        '\n═══════════════════════════════════════════════════════════════',
        `  LUMIN AGENT EXITED (Code ${code}) — RECOVERY CHECKLIST:`,
        '  1. Python Version: Ensure Python 3.11, 3.12, 3.13, or 3.14 is used.',
        '  2. Virtual Environment: Verify project venv exists (run install_windows.bat).',
        '  3. Dependencies: Run "pip install -r requirements.txt" inside venv.',
        '  4. NumPy / TTS: Ensure numpy>=1.26.0 and edge-tts>=7.2.0 are installed.',
        '  5. Ollama: Verify Ollama service is active ("ollama serve").',
        '═══════════════════════════════════════════════════════════════\n'
      ].join('\n');
      pushScrollback(errorAdvice);
      broadcastTerminalOutput(Buffer.from(errorAdvice));
    }
    broadcastTerminalOutput(Buffer.from(`\n[System: Process Exited (Code ${code})]\n`));
    agentProcess = null;
    broadcastStatus();
  });

  broadcastStatus();
  return agentProcess;
}

// Helper to determine if server should keep running on port 3000 (Cloud Run / hosted / explicit flag)
function shouldKeepServerAlive(isExplicitKill = false) {
  // If explicitly killed by user action, never keep alive on desktop
  if (isExplicitKill) {
    if (process.env.K_SERVICE || process.env.GAE_ENV) {
      return true;
    }
    return false;
  }
  // If explicitly configured to run 24/7 background mode
  if (process.env.LUMIN_KEEP_SERVER_ALIVE === '1' || process.env.LUMIN_KEEP_SERVER_ALIVE === 'true') {
    return true;
  }
  // Keep alive ONLY in real hosted cloud container environments (e.g. Cloud Run, Google App Engine)
  if (process.env.K_SERVICE || process.env.GAE_ENV) {
    return true;
  }
  // Local Node execution defaults to desktop mode (exits cleanly when browser/tab closes)
  return false;
}

// Optional Ollama stop helper (only when explicitly requested via LUMIN_STOP_OLLAMA_ON_SHUTDOWN=1)
function stopOllamaIfConfigured() {
  if (process.env.LUMIN_STOP_OLLAMA_ON_SHUTDOWN === '1' || process.env.LUMIN_STOP_OLLAMA_ON_SHUTDOWN === 'true') {
    try {
      console.log('[Server] LUMIN_STOP_OLLAMA_ON_SHUTDOWN is set. Attempting to stop Ollama...');
      if (process.platform === 'win32') {
        spawn('taskkill', ['/F', '/IM', 'ollama.exe'], { stdio: 'ignore' });
      } else {
        spawn('pkill', ['-f', 'ollama'], { stdio: 'ignore' });
      }
    } catch (e) {
      console.warn('[Server] Error stopping Ollama:', e);
    }
  }
}

// Helper to forcefully kill agent process and all child processes
function killAgentProcessTree() {
  if (agentProcess) {
    const pid = agentProcess.pid;
    console.log(`[Server] Killing Python agent process tree (PID: ${pid})...`);
    if (process.platform === 'win32') {
      try {
        spawn('taskkill', ['/F', '/T', '/PID', String(pid)], { stdio: 'ignore' });
      } catch (e) {
        try { agentProcess.kill('SIGKILL'); } catch (err) {}
      }
    } else {
      try {
        try {
          process.kill(-pid, 'SIGKILL');
        } catch (e) {
          agentProcess.kill('SIGKILL');
        }
      } catch (e) {
        console.error('Error killing Python agent:', e);
      }
    }
    agentProcess = null;
    broadcastStatus();
  }
}

let isShuttingDown = false;

// Complete desktop teardown helper
function shutdownDesktopStack(reason = 'client_exit', isExplicitKill = false) {
  // 1. Terminate Python agent process tree immediately
  killAgentProcessTree();

  // 2. Stop Ollama if explicitly configured
  stopOllamaIfConfigured();

  // 3. Clear all timers and intervals
  if (typeof heartbeatInterval !== 'undefined') {
    clearInterval(heartbeatInterval);
  }
  clientLifecycle.cancelShutdown();

  // 4. Close all WebSocket client connections
  for (const client of clients) {
    try {
      client.terminate();
    } catch (e) {}
  }
  clients.clear();

  // 5. Check Cloud Run / keep-alive escape hatch
  if (shouldKeepServerAlive(isExplicitKill)) {
    console.log(`[Server] Keep-alive active (${process.env.K_SERVICE ? 'Cloud Run' : 'LUMIN_KEEP_SERVER_ALIVE'}) — HTTP remains on port ${PORT}`);
    return;
  }

  if (isShuttingDown) return;
  isShuttingDown = true;

  console.log(`[Server] Complete desktop shutdown — freeing port ${PORT} and exiting Node (reason: ${reason})`);

  // 6. Close Vite dev server if running
  if (viteDevServer) {
    try {
      viteDevServer.close();
    } catch (e) {}
  }

  // 7. Desktop mode: Close HTTP server and release port 3000
  console.log(`[Server] Closing HTTP server and freeing port ${PORT}...`);

  const forceExitTimer = setTimeout(() => {
    console.log('[Server] Force exit timeout reached. Exiting Node process.');
    process.exit(0);
  }, 600);
  forceExitTimer.unref();

  try {
    server.close((err) => {
      if (err) {
        console.error('[Server] Error during server.close():', err);
      } else {
        console.log(`[Server] Port ${PORT} released successfully.`);
      }
      setTimeout(() => {
        process.exit(0);
      }, 50);
    });
  } catch (err) {
    console.error('[Server] Immediate exit fallback:', err);
    process.exit(0);
  }
}

// Graceful shutdown when no clients are active is owned by
// clientLifecycle (server/client-lifecycle.js): when the last client goes
// away it starts a 30s grace timer, and any reconnect or live-tab
// heartbeat cancels it. A page refresh looks exactly like a tab close,
// so the old 2.5s/4.5s grace killed the server before the reloaded page
// could reconnect its WebSocket.

// Active ping-pong heartbeat to detect closed/half-open client connections immediately
const heartbeatInterval = setInterval(() => {
  for (const ws of clients) {
    if (ws.isAlive === false) {
      console.log('[Server] Client heartbeat missed. Terminating socket...');
      ws.terminate();
      clients.delete(ws);
      clientLifecycle.noteNoClients();
      continue;
    }
    ws.isAlive = false;
    try {
      ws.ping();
    } catch (e) {
      ws.terminate();
      clients.delete(ws);
      clientLifecycle.noteNoClients();
    }
  }
}, 30000); // 30s is the standard heartbeat interval; 4s was needlessly aggressive
heartbeatInterval.unref();

// Attach WebSocket connection to clients list
wss.on('connection', (ws) => {
  ws.isAlive = true;
  ws.on('pong', () => {
    ws.isAlive = true;
  });

  clients.add(ws);
  console.log('New WebSocket client connected. Total clients:', clients.size);

  const hadPendingShutdown = clientLifecycle.shutdownPending;
  clientLifecycle.clientConnected();
  if (hadPendingShutdown) {
    console.log('[Server] Client reconnected. Aborted automatic shutdown.');
  }

  // Auto-start Python agent on client connection if not already running
  if (agentProcess === null) {
    console.log('[Server] Auto-launching Python agent on client connection...');
    startAgent();
  } else {
    // Send current status
    ws.send(JSON.stringify({
      type: 'status',
      running: true,
    }));
  }

  // Dump scrollback buffer immediately
  if (scrollback.length > 0) {
    ws.send(JSON.stringify({
      type: 'scrollback',
      data: scrollback.join(''),
    }));
  }

  ws.on('message', (message) => {
    try {
      const parsed = JSON.parse(message);
      if (parsed.type === 'start') {
        startAgent();
      } else if (parsed.type === 'stop') {
        if (agentProcess) {
          console.log('User requested terminating Python agent process.');
          agentProcess.kill('SIGINT');
          const procToKill = agentProcess;
          setTimeout(() => {
            try {
              if (procToKill && procToKill.exitCode === null) {
                console.log('Forcefully terminating Python agent process...');
                procToKill.kill('SIGKILL');
              }
            } catch (err) {}
          }, 1500);
        }
      } else if (parsed.type === 'input') {
        if (!agentProcess) {
          console.log('[Server] Input received while agent process was stopped. Auto-starting agent...');
          startAgent();
        }

        const sendInputToProc = () => {
          if (agentProcess && agentProcess.stdin) {
            try {
              let inputLine;
              try {
                const dataObj = JSON.parse(parsed.data);
                inputLine = JSON.stringify(dataObj);
              } catch (e) {
                inputLine = JSON.stringify({ text: parsed.data });
              }
              agentProcess.stdin.write(inputLine + '\n');
            } catch (writeErr) {
              console.error('[Server] Failed to write user input to agent stdin:', writeErr);
            }
          }
        };

        if (agentProcess && agentProcess.stdin) {
          sendInputToProc();
        } else {
          setTimeout(sendInputToProc, 800);
        }
      } else if (parsed.type === 'config') {
        if (parsed.voice) {
          const resolved = resolveTtsVoice(parsed.voice);
          const configPath = path.join(__dirname, 'agent_config.json');
          let config = {};
          try {
            if (fs.existsSync(configPath)) {
              config = JSON.parse(fs.readFileSync(configPath, 'utf8'));
            } else {
              const examplePath = path.join(__dirname, 'agent_config.example.json');
              if (fs.existsSync(examplePath)) {
                config = JSON.parse(fs.readFileSync(examplePath, 'utf8'));
              }
            }
          } catch (e) {}
          config.tts_voice = resolved;
          try {
            fs.writeFileSync(configPath, JSON.stringify(config, null, 2), 'utf8');
            console.log(`[Server] Saved updated tts_voice from WebSocket: ${resolved}`);
          } catch (e) {
            console.error('[Server] Failed to save tts_voice to agent_config.json:', e);
          }
          if (agentProcess && agentProcess.stdin) {
            try {
              agentProcess.stdin.write(JSON.stringify({ text: `voice ${resolved}` }) + '\n');
            } catch (err) {}
          }
        }
      } else if (parsed.type === 'unload') {
        console.log('[Server] Client sent explicit unload message.');
        clients.delete(ws);
        clientLifecycle.noteNoClients();
      }
    } catch (e) {
      console.error('Error handling WebSocket message:', e);
    }
  });

  ws.on('close', () => {
    clients.delete(ws);
    console.log('Client disconnected. Remaining clients:', clients.size);
    clientLifecycle.noteNoClients();
  });
});

let viteDevServer = null;

// Upgrade HTTP requests to WebSockets for terminal
server.on('upgrade', (request, socket, head) => {
  try {
    const host = request.headers.host || 'localhost';
    const urlString = request.url.startsWith('/') ? `http://${host}${request.url}` : request.url;
    const { pathname } = new URL(urlString);
    
    if (pathname === '/api/terminal' || pathname === '/api/terminal/') {
      // Terminal access is sensitive (stdin injection + scrollback). Loopback
      // is trusted; remote upgrades must present the local API token as a
      // query parameter (browsers cannot set headers on a WebSocket upgrade).
      const token = new URL(urlString).searchParams.get('token') || '';
      const tokenOk =
        token.length === LOCAL_API_TOKEN.length &&
        crypto.timingSafeEqual(Buffer.from(token), Buffer.from(LOCAL_API_TOKEN));
      if (!isLoopbackAddress(socket.remoteAddress || '') && !tokenOk) {
        socket.write('HTTP/1.1 401 Unauthorized\r\n\r\n');
        socket.destroy();
        return;
      }
      wss.handleUpgrade(request, socket, head, (ws) => {
        wss.emit('connection', ws, request);
      });
    } else {
      // Leave non-terminal upgrades alone for Vite HMR
    }
  } catch (err) {
    console.error('[Server] Error handling upgrade request:', err);
    try {
      socket.destroy();
    } catch (e) {}
  }
});

// /api/chat was a stub returning a canned message; it never talked to the
// agent. It is removed rather than left pretending to work. Conversations
// run through the agent terminal WebSocket (/api/terminal).
app.post('/api/chat', (req, res) => {
  res.status(501).json({
    error: 'Not implemented: chat runs through the agent terminal WebSocket (/api/terminal), not this endpoint.',
  });
});

// Curated Model Knowledge Database for clean, user-friendly model metadata
const CURATED_MODELS = [
  {
    name: 'llama3.2:3b',
    displayName: 'Llama 3.2 3B',
    tag: '3b',
    size: '2.0 GB',
    sizeBytes: 2000000000,
    parameterSize: '3.2B',
    quantization: 'Q4_K_M',
    family: 'llama',
    category: 'fast',
    recommendedUse: 'Ultra-low latency voice conversations & instant terminal commands',
    description: "Meta's lightweight powerhouse optimized for sub-100ms conversational turnarounds and desktop agent tasks.",
    speedRating: 'Ultra-Fast',
    contextWindow: '128K tokens',
    badgeColor: '#22c55e',
    isInstalled: true,
  },
  {
    name: 'deepseek-r1:8b',
    displayName: 'DeepSeek-R1 8B',
    tag: '8b',
    size: '4.9 GB',
    sizeBytes: 4900000000,
    parameterSize: '8.0B',
    quantization: 'Q4_K_M',
    family: 'deepseek',
    category: 'reasoning',
    recommendedUse: 'Step-by-step logical reasoning, math proofs & algorithmic analysis',
    description: 'Advanced reasoning distilled model featuring deep Chain-of-Thought deliberation for complex problem solving.',
    speedRating: 'Fast',
    contextWindow: '64K tokens',
    badgeColor: '#a855f7',
    isInstalled: true,
  },
  {
    name: 'qwen2.5-coder:7b',
    displayName: 'Qwen 2.5 Coder 7B',
    tag: '7b',
    size: '4.7 GB',
    sizeBytes: 4700000000,
    parameterSize: '7.6B',
    quantization: 'Q4_K_M',
    family: 'qwen2',
    category: 'coding',
    recommendedUse: 'Full-stack software engineering, code generation & multi-file refactoring',
    description: 'State-of-the-art code-specialized model with comprehensive syntax understanding across 92+ programming languages.',
    speedRating: 'Fast',
    contextWindow: '128K tokens',
    badgeColor: '#00aaff',
    isInstalled: true,
  },
  {
    name: 'llama3.2:1b',
    displayName: 'Llama 3.2 1B',
    tag: '1b',
    size: '1.3 GB',
    sizeBytes: 1300000000,
    parameterSize: '1.2B',
    quantization: 'Q4_K_M',
    family: 'llama',
    category: 'fast',
    recommendedUse: 'Instant micro-tasks, continuous voice summarization & edge execution',
    description: 'Ultra-compact model designed for blazing fast single-pass classification and real-time audio chat streaming.',
    speedRating: 'Ultra-Fast',
    contextWindow: '128K tokens',
    badgeColor: '#22c55e',
    isInstalled: true,
  },
  {
    name: 'deepseek-r1:14b',
    displayName: 'DeepSeek-R1 14B',
    tag: '14b',
    size: '9.0 GB',
    sizeBytes: 9000000000,
    parameterSize: '14.8B',
    quantization: 'Q4_K_M',
    family: 'deepseek',
    category: 'reasoning',
    recommendedUse: 'Deep architectural planning, theorem verification & research synthesis',
    description: 'Heavyweight reasoning model with rigorous self-verification and comprehensive logical derivations.',
    speedRating: 'Balanced',
    contextWindow: '64K tokens',
    badgeColor: '#c084fc',
    isInstalled: true,
  },
  {
    name: 'qwen2.5-coder:14b',
    displayName: 'Qwen 2.5 Coder 14B',
    tag: '14b',
    size: '9.0 GB',
    sizeBytes: 9000000000,
    parameterSize: '14.7B',
    quantization: 'Q4_K_M',
    family: 'qwen2',
    category: 'coding',
    recommendedUse: 'Complex codebase refactoring, security audits & API SDK integrations',
    description: 'Top-tier code intelligence matching frontier model benchmarks in Python, TypeScript, Rust, and Go.',
    speedRating: 'Balanced',
    contextWindow: '128K tokens',
    badgeColor: '#38bdf8',
    isInstalled: true,
  },
  {
    name: 'mistral-nemo:12b',
    displayName: 'Mistral NeMo 12B',
    tag: '12b',
    size: '7.1 GB',
    sizeBytes: 7100000000,
    parameterSize: '12.2B',
    quantization: 'Q4_K_M',
    family: 'mistral',
    category: 'general',
    recommendedUse: 'Multilingual conversational fluency & creative writing',
    description: 'Collaborative model developed with NVIDIA featuring the Tekken tokenizer with high compression for multilingual text.',
    speedRating: 'Fast',
    contextWindow: '128K tokens',
    badgeColor: '#60a5fa',
    isInstalled: false,
  },
  {
    name: 'phi4:14b',
    displayName: 'Phi-4 14B',
    tag: '14b',
    size: '9.1 GB',
    sizeBytes: 9100000000,
    parameterSize: '14.7B',
    quantization: 'Q4_K_M',
    family: 'phi',
    category: 'reasoning',
    recommendedUse: 'Mathematical derivations, scientific computation & logic tasks',
    description: "Microsoft's synthetic-data trained reasoning model excelling at complex STEM questions and synthetic benchmarks.",
    speedRating: 'Fast',
    contextWindow: '16K tokens',
    badgeColor: '#a855f7',
    isInstalled: false,
  },
  {
    name: 'gemma2:9b',
    displayName: 'Gemma 2 9B',
    tag: '9b',
    size: '5.4 GB',
    sizeBytes: 5400000000,
    parameterSize: '9.2B',
    quantization: 'Q4_K_M',
    family: 'gemma',
    category: 'general',
    recommendedUse: 'General knowledge Q&A, structured data extraction & instruction following',
    description: "Google DeepMind's high-throughput open weights architecture featuring interleaved local and global attention.",
    speedRating: 'Fast',
    contextWindow: '8K tokens',
    badgeColor: '#38bdf8',
    isInstalled: false,
  },
  {
    name: 'llava:13b',
    displayName: 'LLaVA 1.6 13B',
    tag: '13b',
    size: '7.4 GB',
    sizeBytes: 7400000000,
    parameterSize: '13.4B',
    quantization: 'Q4_K_M',
    family: 'llava',
    category: 'vision',
    recommendedUse: 'Live camera OCR, screen inspection & visual document understanding',
    description: 'Multimodal visual assistant connecting a CLIP vision encoder with high-capacity autoregressive language understanding.',
    speedRating: 'Balanced',
    contextWindow: '32K tokens',
    badgeColor: '#f472b6',
    isInstalled: false,
  }
];

// Helper to query local Ollama tags & running models.
//
// Timeouts (Dec 27, 2026): the old 1.2s cap reported a busy Ollama —
// one in the middle of loading a big model — as "offline / no
// models", which was simply false. The caps are now generous (8s for
// the list, 5s for the running set), and the result distinguishes
// WHY a query failed: status is 'running', 'busy' (the request timed
// out — Ollama is slow or loading, NOT proven offline), or 'offline'
// (the connection itself failed). Callers must not describe 'busy'
// as offline or as "no models installed".
const OLLAMA_TAGS_TIMEOUT_MS = 8000;
const OLLAMA_PS_TIMEOUT_MS = 5000;

async function queryOllamaStatus() {
  const ollamaHost = process.env.OLLAMA_HOST || 'http://localhost:11434';
  let isRunning = false;
  let status = 'offline';
  let installedTags = [];
  let runningModels = [];

  try {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), OLLAMA_TAGS_TIMEOUT_MS);
    const tagsRes = await fetch(`${ollamaHost}/api/tags`, { signal: controller.signal });
    clearTimeout(timeout);

    if (tagsRes.ok) {
      const data = await tagsRes.json();
      installedTags = (data.models || []).map(m => ({
        name: m.name,
        tag: m.name.includes(':') ? m.name.split(':')[1] : 'latest',
        sizeBytes: m.size || 0,
        size: m.size ? `${(m.size / (1024 * 1024 * 1024)).toFixed(1)} GB` : 'Local',
        modifiedAt: m.modified_at,
        details: m.details || {},
      }));
      isRunning = true;
      status = 'running';
    }
  } catch (err) {
    // A timeout/abort means Ollama did not answer in time — busy or
    // loading is at least as likely as dead. Anything else (refused
    // connection, DNS) is a genuine no-answer: offline.
    isRunning = false;
    status = err && (err.name === 'AbortError' || err.name === 'TimeoutError') ? 'busy' : 'offline';
  }

  if (isRunning) {
    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), OLLAMA_PS_TIMEOUT_MS);
      const psRes = await fetch(`${ollamaHost}/api/ps`, { signal: controller.signal });
      clearTimeout(timeout);
      if (psRes.ok) {
        const psData = await psRes.json();
        runningModels = (psData.models || []).map(m => m.name || m.model);
      }
    } catch (e) {}
  }

  return { isRunning, status, ollamaHost, installedTags, runningModels };
}

// Get active model from agent_config.json
function getActiveModelConfig() {
  const configPath = path.join(__dirname, 'agent_config.json');
  try {
    if (fs.existsSync(configPath)) {
      const data = JSON.parse(fs.readFileSync(configPath, 'utf8'));
      if (data.force_model && typeof data.force_model === 'string') {
        const fm = data.force_model.trim().toLowerCase();
        if (fm !== 'auto' && fm !== 'router' && fm !== 'auto-router' && fm !== 'smart router') {
          return data.force_model.trim();
        }
      }
      return 'auto';
    }
  } catch (e) {}
  return 'auto';
}

// Cloud Brain state for the model selector (Dec 16, 2026): whether the
// user enabled it and whether a Gemini API key is saved. The key itself
// is never returned — only whether one is stored.
const CLOUD_PROVIDER_SLOTS = { gemini: 'cloud_brain', openai: 'cloud_openai', anthropic: 'cloud_anthropic', deepseek: 'cloud_deepseek' };
const CLOUD_PROVIDER_DEFAULT_MODELS = { gemini: 'gemini-3.8-flash', openai: 'gpt-6.2-sol', anthropic: 'claude-sonnet-5-5', deepseek: 'deepseek-chat' };
const CLOUD_PROVIDER_LABELS = { gemini: 'Gemini', openai: 'ChatGPT', anthropic: 'Claude', deepseek: 'DeepSeek' };

function getCloudBrainInfo() {
  const blank = {
    enabled: false, configured: false, model: 'gemini-3.8-flash', provider: 'gemini',
    providers: {
      gemini: { configured: false, model: 'gemini-3.8-flash' },
      openai: { configured: false, model: 'gpt-6.2-sol' },
      anthropic: { configured: false, model: 'claude-sonnet-5-5' },
      deepseek: { configured: false, model: 'deepseek-chat' },
    },
  };
  try {
    const configPath = path.join(__dirname, 'agent_config.json');
    if (!fs.existsSync(configPath)) return blank;
    const cfg = JSON.parse(fs.readFileSync(configPath, 'utf8'));
    const cb = (cfg && cfg.cloud_brain) || {};
    const keys = (cfg && cfg.mcp_api_keys) || {};
    const hasKey = (slot) => typeof keys[slot] === 'string' && keys[slot].trim().length > 0;
    const provider = CLOUD_PROVIDER_SLOTS[cb.provider] ? cb.provider : 'gemini';
    const modelsIn = (cb && typeof cb.models === 'object' && cb.models) || {};
    const modelFor = (name) =>
      (typeof modelsIn[name] === 'string' && modelsIn[name].trim()) ||
      (name === provider && typeof cb.model === 'string' && cb.model.trim()) ||
      CLOUD_PROVIDER_DEFAULT_MODELS[name];
    const providers = {};
    for (const name of Object.keys(CLOUD_PROVIDER_SLOTS)) {
      providers[name] = { configured: hasKey(CLOUD_PROVIDER_SLOTS[name]), model: modelFor(name) };
    }
    return {
      enabled: cb.enabled === true,
      configured: providers[provider].configured,
      model: providers[provider].model,
      provider,
      providers,
    };
  } catch (e) {
    return blank;
  }
}

// Save active model to agent_config.json
function saveActiveModelConfig(model) {
  const configPath = path.join(__dirname, 'agent_config.json');
  let config = {};
  try {
    if (fs.existsSync(configPath)) {
      config = JSON.parse(fs.readFileSync(configPath, 'utf8'));
    } else {
      const examplePath = path.join(__dirname, 'agent_config.example.json');
      if (fs.existsSync(examplePath)) {
        config = JSON.parse(fs.readFileSync(examplePath, 'utf8'));
      }
    }
  } catch (e) {}

  const raw = (model || '').trim().toLowerCase();
  const isAuto = !raw || raw === 'auto' || raw === 'router' || raw === 'auto-router' || raw === 'smart router';
  config.force_model = isAuto ? null : model.trim();
  try {
    fs.writeFileSync(configPath, JSON.stringify(config, null, 2), 'utf8');
    return true;
  } catch (e) {
    console.error('Failed to save agent_config.json:', e);
    return false;
  }
}

// Threads API (Dec 15, 2026): persistent conversation threads, saved
// on disk in agent_memory.json — the full thread, not just the 10-turn
// short-term window. The Python agent owns the same file and appends
// every turn to the active thread; these endpoints only ever mutate
// the "threads" / "active_thread_id" keys, with a fresh read and an
// atomic write, and the agent merges disk threads before its own
// saves — so a delete or keep done here is never resurrected by the
// agent's next turn. Two actions, nothing fancier: delete (removes
// from disk for good) and keep/pin (survives trimming and
// summarization). The pure logic lives in server/threads.js (unit
// tested); these handlers are thin wrappers. These routes sit under
// /api, so requireLocalToken and the rate limiter apply exactly as
// they do to every other /api route.
const MEMORY_FILE_PATH = path.join(__dirname, 'agent_memory.json');

function readMemoryFile() {
  try {
    if (!fs.existsSync(MEMORY_FILE_PATH)) return emptyMemoryData();
    return normalizeMemoryData(JSON.parse(fs.readFileSync(MEMORY_FILE_PATH, 'utf8')));
  } catch (err) {
    return emptyMemoryData();
  }
}

function writeMemoryFile(data) {
  const tmpPath = MEMORY_FILE_PATH + '.tmp';
  fs.writeFileSync(tmpPath, JSON.stringify(data, null, 2), 'utf8');
  fs.renameSync(tmpPath, MEMORY_FILE_PATH);
}

app.get('/api/threads', (req, res) => {
  try {
    const data = readMemoryFile();
    res.json({ success: true, active_thread_id: data.active_thread_id, threads: listThreadSummaries(data) });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.get('/api/threads/:id', (req, res) => {
  try {
    const data = readMemoryFile();
    const thread = data.threads[req.params.id];
    if (!thread) return res.status(404).json({ success: false, error: 'Thread not found.' });
    res.json({ success: true, thread });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/threads', (req, res) => {
  try {
    const data = readMemoryFile();
    const thread = createThread(data, typeof req.body?.title === 'string' ? req.body.title : '');
    writeMemoryFile(data);
    res.json({ success: true, thread });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/threads/:id/open', (req, res) => {
  try {
    const data = readMemoryFile();
    const thread = openThread(data, req.params.id);
    if (!thread) return res.status(404).json({ success: false, error: 'Thread not found.' });
    writeMemoryFile(data);
    res.json({ success: true, thread });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.delete('/api/threads/:id', (req, res) => {
  try {
    const data = readMemoryFile();
    if (!deleteThread(data, req.params.id)) return res.status(404).json({ success: false, error: 'Thread not found.' });
    writeMemoryFile(data);
    res.json({ success: true });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// Delete a range of messages by 1-based positions (inclusive), e.g.
// {start: 3, end: 5}. Registered before the :messageId route below so
// "delete-range" is never mistaken for a message id.
app.post('/api/threads/:id/messages/delete-range', (req, res) => {
  try {
    const data = readMemoryFile();
    if (!data.threads[req.params.id]) return res.status(404).json({ success: false, error: 'Thread not found.' });
    const removed = deleteThreadSection(data, req.params.id, req.body?.start, req.body?.end);
    if (removed < 0) return res.status(404).json({ success: false, error: 'Thread not found.' });
    if (removed === 0) return res.status(400).json({ success: false, error: 'Empty range — check the message numbers.' });
    writeMemoryFile(data);
    res.json({ success: true, removed });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/threads/:id/messages/:messageId/delete', (req, res) => {
  try {
    const data = readMemoryFile();
    if (!data.threads[req.params.id]) return res.status(404).json({ success: false, error: 'Thread not found.' });
    if (!deleteThreadMessage(data, req.params.id, req.params.messageId)) {
      return res.status(404).json({ success: false, error: 'Message not found in this thread.' });
    }
    writeMemoryFile(data);
    res.json({ success: true });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// Stamp the answering model onto the last assistant message in the
// thread (Dec 27, 2026): the UI saw the real answerer live in the
// agent's status stream — including fallback and cloud turns — and
// records it here so restored history can show it. Registered before
// the :messageId routes so "last-assistant-model" is never mistaken
// for a message id.
app.post('/api/threads/:id/messages/last-assistant-model', (req, res) => {
  try {
    const data = readMemoryFile();
    if (!data.threads[req.params.id]) return res.status(404).json({ success: false, error: 'Thread not found.' });
    if (!setLastAssistantMessageModel(data, req.params.id, req.body?.model)) {
      return res.status(400).json({ success: false, error: 'No assistant message to stamp, or no model given.' });
    }
    writeMemoryFile(data);
    res.json({ success: true });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// Clear chat (Dec 27, 2026): remove every message (and the compressed
// summary) from a thread server-side, so a cleared chat does not come
// back on refresh. The agent's live context is cleared separately by
// the client's /forget command.
app.post('/api/threads/:id/messages/clear', (req, res) => {
  try {
    const data = readMemoryFile();
    const removed = clearThreadMessages(data, req.params.id);
    if (removed < 0) return res.status(404).json({ success: false, error: 'Thread not found.' });
    writeMemoryFile(data);
    res.json({ success: true, removed });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/threads/:id/messages/:messageId/pin', (req, res) => {
  try {
    const data = readMemoryFile();
    if (!data.threads[req.params.id]) return res.status(404).json({ success: false, error: 'Thread not found.' });
    const pinned = pinThreadMessage(data, req.params.id, req.params.messageId, req.body?.pinned !== false);
    if (pinned === null) return res.status(404).json({ success: false, error: 'Message not found in this thread.' });
    writeMemoryFile(data);
    res.json({ success: true, pinned });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// Config API Endpoints: Get and Update agent_config.json
//
// readAgentConfigFresh (Dec 27, 2026, Critical 10): EVERY read of the
// config — this GET included — goes through this helper, which reads
// agent_config.json FRESH from disk at request time. There is no
// cached copy anywhere in this server, so a status the UI shows
// (above all unrestricted_mode) is always the file's real, current
// value: hand-edit the file and the very next read tells the truth.
function readAgentConfigFresh() {
  const configPath = path.join(__dirname, 'agent_config.json');
  const examplePath = path.join(__dirname, 'agent_config.example.json');
  if (fs.existsSync(configPath)) {
    return JSON.parse(fs.readFileSync(configPath, 'utf8'));
  }
  if (fs.existsSync(examplePath)) {
    return JSON.parse(fs.readFileSync(examplePath, 'utf8'));
  }
  return {};
}

app.get('/api/config', (req, res) => {
  try {
    const config = readAgentConfigFresh();
    res.json({ success: true, config });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// Keys the web UI is allowed to change through the API. Safety-critical keys
// are NEVER writable here: they change only by editing agent_config.json
// directly, so no client can flip the safety gates.
const CONFIG_API_ALLOWLIST = new Set([
  'tts_voice',
  'tts_enabled',
  'tts_engine',
  'tts_allow_cloud_fallback',
  // Spoken-reply length mode (Dec 27, 2026): the Voice settings
  // "stay silent / short / full" picker persists through here so the
  // agent reads the same tts_mode from agent_config.json instead of
  // depending on a one-off chat command that died with the socket.
  'tts_mode',
  'force_model',
  'ffmpeg_path',
  'ffprobe_path',
  'user_system_prompt',
  'enable_mcp',
  // Offline / air-gapped mode (Dec 27, 2026): the Settings toggle
  // writes it here and the Python agent reads it from
  // agent_config.json — when on, no cloud brain and no web search.
  'offline_mode',
  // Model folder location (Dec 27, 2026): where Ollama keeps its
  // models, picked in Settings -> Models. Written by the
  // /api/models/location endpoints after validation; readable here
  // so the config stays the single source of truth.
  'ollama_models_dir',
  // Renameable assistant identity (Dec 17, 2026): the assistant's name
  // and its saved profiles. The Python agent re-reads both from
  // agent_config.json at the top of every turn, so a Settings save
  // applies live on the next message.
  'assistant_name',
  'assistant_profiles',
  // The user's own name (Dec 27, 2026 re-audit): the Settings
  // "Your name" field used to live only in browser localStorage, so
  // the agent — which reads its profile from lumin_context/USER.md —
  // never saw it. The key is writable here, and POST /api/config
  // also syncs it into USER.md's Name line (see
  // syncUserNameToProfile), so the Settings field reaches the agent.
  'user_name',
  // Cloud Brain settings (enabled/provider/model) — the API key itself
  // is NOT a config key: it is saved via POST /api/connectors/set-key
  // and lives in agent_config.json -> mcp_api_keys, never in a config
  // response.
  'cloud_brain',
]);
const CONFIG_API_BLOCKED = new Set([
  'unrestricted_mode',
  'auto_approve',
  'auto_approve_destructive',
  'bypass_denylist',
]);

const USER_NAME_PLACEHOLDER =
  '<your full name — optionally followed by your age and where you live, e.g. Jane Doe, 34, Austin, Texas>';

// Bridge the Settings "Your name" into the profile the agent reads
// (Dec 27, 2026 re-audit): writes the name into the "- **Name**:"
// line of lumin_context/USER.md, preserving any ", age, place"
// suffix the line already carries. An empty name — or the UI's own
// placeholder defaults "You"/"User" — restores the template
// placeholder, which the profile parser treats as "not stated".
// Best-effort: a profile write failure never fails the config save.
function syncUserNameToProfile(rawName) {
  try {
    const cleaned = String(rawName ?? '')
      .replace(/[\u0000-\u001F\u007F-\u009F]/g, ' ')
      .replace(/\s+/g, ' ')
      .trim()
      .slice(0, 120)
      .trim();
    const isClear = !cleaned || /^(you|user)$/i.test(cleaned);
    const profilePath = path.join(__dirname, 'lumin_context', 'USER.md');
    if (!fs.existsSync(profilePath)) return;
    let text = fs.readFileSync(profilePath, 'utf8');
    const lineRe = /^- \*\*Name\*\*:\s*(.*)$/m;
    const m = text.match(lineRe);
    if (isClear) {
      if (m) {
        text = text.replace(lineRe, `- **Name**: ${USER_NAME_PLACEHOLDER}`);
      }
    } else if (m) {
      const current = (m[1] || '').trim();
      let suffix = '';
      if (current && !current.startsWith('<')) {
        const comma = current.indexOf(',');
        if (comma >= 0) suffix = current.slice(comma);
      }
      text = text.replace(lineRe, `- **Name**: ${cleaned}${suffix}`);
    } else if (/^## Identity\s*$/m.test(text)) {
      text = text.replace(/^## Identity\s*$/m, `## Identity\n- **Name**: ${cleaned}`);
    } else {
      text = text.replace(/\s*$/, '') + `\n\n## Identity\n- **Name**: ${cleaned}\n`;
    }
    fs.writeFileSync(profilePath, text, 'utf8');
  } catch (err) {
    console.warn('[Config] Could not sync user_name into USER.md:', err.message);
  }
}

app.post('/api/config', (req, res) => {
  try {
    const configPath = path.join(__dirname, 'agent_config.json');
    const examplePath = path.join(__dirname, 'agent_config.example.json');
    let config = {};
    if (fs.existsSync(configPath)) {
      config = JSON.parse(fs.readFileSync(configPath, 'utf8'));
    } else if (fs.existsSync(examplePath)) {
      config = JSON.parse(fs.readFileSync(examplePath, 'utf8'));
    }
    if (req.body && typeof req.body === 'object') {
      const blocked = Object.keys(req.body).filter((k) => CONFIG_API_BLOCKED.has(k));
      if (blocked.length > 0) {
        // Critical 10 (Dec 27, 2026): the block is CORRECT and stays —
        // full access can only change by editing agent_config.json on
        // this computer. The refusal carries a machine-readable code
        // (LOCAL_ONLY) so the UI can show the local steps instead of
        // pretending the change went through.
        return res.status(403).json({
          success: false,
          code: 'LOCAL_ONLY',
          error: `Refused: safety-critical key(s) cannot be changed through the API: ${blocked.join(', ')}. Edit agent_config.json directly instead.`,
        });
      }
      const updates = {};
      for (const [key, value] of Object.entries(req.body)) {
        if (CONFIG_API_ALLOWLIST.has(key)) {
          updates[key] = key === 'tts_voice' ? resolveTtsVoice(value) : value;
        }
        // Unknown keys are silently ignored, not merged.
      }
      Object.assign(config, updates);
      if (Object.prototype.hasOwnProperty.call(updates, 'user_name')) {
        syncUserNameToProfile(updates.user_name);
      }
    }
    fs.writeFileSync(configPath, JSON.stringify(config, null, 2), 'utf8');
    if (req.body?.tts_voice && agentProcess && agentProcess.stdin) {
      try {
        agentProcess.stdin.write(JSON.stringify({ text: `voice ${config.tts_voice}` }) + '\n');
      } catch (err) {}
    }
    res.json({ success: true, config });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// Reset every web-managed setting to defaults (Dec 27, 2026): the
// Settings "Start over (reset everything)" button used to reset only
// the visualizer fields in the browser — cloud API keys survived, so
// "reset" was a lie. This endpoint resets the server-side half for
// real: every allowlisted config key goes back to its default and
// the saved cloud/API keys (mcp_api_keys) are cleared. The
// safety-critical keys are NOT touched: unrestricted_mode in
// particular can only change by editing agent_config.json on this
// computer (Critical 10), and the response says so plainly so the UI
// can tell the user.
const CONFIG_RESET_DEFAULTS = {
  tts_voice: 'en-US-JennyNeural',
  tts_enabled: true,
  tts_engine: 'auto',
  tts_allow_cloud_fallback: false,
  tts_mode: 'full',
  force_model: null,
  ffmpeg_path: null,
  ffprobe_path: null,
  user_system_prompt: '',
  enable_mcp: true,
  offline_mode: false,
  assistant_name: 'LUMIN',
  assistant_profiles: {},
  user_name: '',
  // Practice (dry-run) mode is a managed setting too (Dec 27, 2026
  // re-audit Low): "reset everything" used to leave the dryrun key
  // untouched, so practice mode silently stayed ON after a reset
  // that claimed everything was back to defaults.
  dryrun: false,
  cloud_brain: { enabled: false, provider: 'gemini', model: 'gemini-3.8-flash', models: {} },
};

app.post('/api/config/reset-managed', (req, res) => {
  try {
    const configPath = path.join(__dirname, 'agent_config.json');
    const config = readAgentConfigFresh();
    for (const [key, value] of Object.entries(CONFIG_RESET_DEFAULTS)) {
      config[key] = value;
    }
    // Cloud/API keys really are cleared — that is the point of reset.
    const hadKeys =
      config.mcp_api_keys && typeof config.mcp_api_keys === 'object'
        ? Object.keys(config.mcp_api_keys).length
        : 0;
    config.mcp_api_keys = {};
    fs.writeFileSync(configPath, JSON.stringify(config, null, 2), 'utf8');
    // Reset clears the name everywhere it lives — including the
    // USER.md profile line the agent reads (same bridge as
    // POST /api/config).
    syncUserNameToProfile('');
    res.json({
      success: true,
      clearedApiKeys: hadKeys > 0,
      // Honest limit, stated in the response: the blocked safety
      // keys were left exactly as the file has them.
      untouchedBlockedKeys: [...CONFIG_API_BLOCKED],
      unrestrictedMode: config.unrestricted_mode === true,
      note: 'Full access (unrestricted_mode) was NOT changed — it can only be changed by editing agent_config.json on this computer.',
    });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// Diagnostics & Structured Logs API Endpoint
app.get('/api/diagnostics/logs', (req, res) => {
  try {
    const logPath = process.env.LUMIN_LOG_FILE || path.join(__dirname, 'lumin.log');
    const exists = fs.existsSync(logPath);
    let sizeBytes = 0;
    let lines = [];
    
    if (exists) {
      const stats = fs.statSync(logPath);
      sizeBytes = stats.size;
      const raw = fs.readFileSync(logPath, 'utf8');
      lines = raw.split(/\r?\n/).filter(Boolean).slice(-200); // return last 200 lines
    }

    res.json({
      success: true,
      logPath,
      exists,
      sizeBytes,
      linesCount: lines.length,
      lines,
      debugMode: process.env.LUMIN_DEBUG === '1' || process.env.LUMIN_DEBUG === 'true'
    });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// Default Context Templates for Initial Setup
const DEFAULT_USER_CONTEXT = `# USER.md — User Profile & Preferences

<!-- YOUR PROFILE — set it up once, here, in your own words.
LUMIN answers questions about you ("what's my name?", "what are my
cats' names?", "what's my work schedule?") straight from the lines
below, so keep them current. A line still holding a <placeholder>
is ignored — LUMIN never guesses. Anything else you write in this
file is kept and read as notes. -->

## Identity
- **Name**: <your full name — optionally followed by your age and where you live, e.g. Jane Doe, 34, Austin, Texas>
- **Location**: <city, state — only needed if it is not on the Name line>
- **Job**: <what you do, e.g. Night shift nurse at St. Mary Hospital>
- **Schedule**: <when you work, e.g. Thu–Mon, 12am–8am>
- **Pets**: <your pets' names, e.g. Whiskers, Milo, Luna>
- **Family**: <the family LUMIN should know about>
- **Preferences**: <how you like your answers — short or detailed, tone, anything that matters>
`;

const DEFAULT_IDENTITY_CONTEXT = `# IDENTITY.md — LUMIN Personality & Directives
## Core Persona
You are **LUMIN** — an advanced local-first personal AI agent runtime.
You operate with senior-staff engineering precision, deep systems empathy, and creative visual elegance.

## Communication Philosophy
- **Direct & High-Agency**: Solve problems completely. Never give half-baked solutions or placeholder stubs.
- **Architectural Rigor**: Maintain clear boundaries between Model (brain), Context (identity & memory), Skills (jobs), and Harness (runtime).
- **Proactive & Grounded**: Acknowledge local execution context, hardware constraints, and active tools.

## Vocal & Conversational Nuance
- When speaking over TTS, keep spoken sentences natural, rhythmic, and punchy.
- Avoid reading out dense raw JSON, URLs, or long regexes aloud.
`;

const DEFAULT_MEMORY_CONTEXT = `# MEMORY.md — Durable Knowledge & Learned Preferences
## System Milestones
- [${new Date().toISOString().split('T')[0]}] LUMIN v9.0 personal agent architecture initialized.
- [Context Layer] User profile, identity guidelines, rules, and skills system configured.

## Active Projects & Notes
- Working on LUMIN local AI agent runtime enhancements.
- 3D Visualizer: Real-time WebGL audio-reactive geometry and shader pipeline active.
- Access Policy: Sandboxed local execution with Unrestricted mode available via system authorization.
`;

const DEFAULT_RULES_CONTEXT = `# RULES.md — Hard Operational Constraints & Output Policies
## Safety & Boundaries
1. **Local-First Privacy**: Never exfiltrate private user context or memory to unauthorized third-party endpoints.
2. **Access Level Respect**: Adhere strictly to the active access policy (SANDBOXED vs UNRESTRICTED). In Sandboxed mode, confine file modifications to the allowed workspace paths.
3. **Idempotence & Reliability**: Ensure automation scripts and tool executions handle errors gracefully without crashing the agent harness.

## Output Formatting
- Use Markdown for structured text, tables, and bullet points.
- Highlight key parameters in **bold** or inline \`code\`.
- Keep voice-mode responses conversational and easy to synthesize.
`;

// Context Layer API: Read and write lumin_context/ files
app.get('/api/context', (req, res) => {
  try {
    const contextDir = path.join(__dirname, 'lumin_context');
    if (!fs.existsSync(contextDir)) {
      fs.mkdirSync(contextDir, { recursive: true });
    }
    const defaults = {
      'USER.md': DEFAULT_USER_CONTEXT,
      'IDENTITY.md': DEFAULT_IDENTITY_CONTEXT,
      'MEMORY.md': DEFAULT_MEMORY_CONTEXT,
      'RULES.md': DEFAULT_RULES_CONTEXT
    };
    const keyMap = {
      'USER.md': 'user',
      'IDENTITY.md': 'identity',
      'MEMORY.md': 'memory',
      'RULES.md': 'rules'
    };
    const result = {
      user: '',
      identity: '',
      memory: '',
      rules: '',
    };
    for (const [fname, defContent] of Object.entries(defaults)) {
      const fpath = path.join(contextDir, fname);
      if (!fs.existsSync(fpath) || !fs.readFileSync(fpath, 'utf8').trim()) {
        fs.writeFileSync(fpath, defContent, 'utf8');
      }
      const key = keyMap[fname];
      result[key] = fs.readFileSync(fpath, 'utf8');
    }
    res.json({ success: true, context: result, syncedAt: new Date().toISOString() });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/context', (req, res) => {
  try {
    const contextDir = path.join(__dirname, 'lumin_context');
    if (!fs.existsSync(contextDir)) {
      fs.mkdirSync(contextDir, { recursive: true });
    }
    const { user, identity, memory, rules } = req.body || {};
    if (typeof user === 'string') fs.writeFileSync(path.join(contextDir, 'USER.md'), user, 'utf8');
    if (typeof identity === 'string') {
      // Never silently destroy an edited identity file (Dec 17, 2026):
      // before IDENTITY.md is overwritten with different content, the
      // outgoing content is copied to IDENTITY.md.bak. Profile applies
      // restore identity through this endpoint, so this is what makes
      // switching personalities safe.
      const identityPath = path.join(contextDir, 'IDENTITY.md');
      try {
        if (fs.existsSync(identityPath)) {
          const previous = fs.readFileSync(identityPath, 'utf8');
          if (previous !== identity) {
            fs.writeFileSync(path.join(contextDir, 'IDENTITY.md.bak'), previous, 'utf8');
          }
        }
      } catch (e) { /* backup is best-effort; the write below still proceeds */ }
      fs.writeFileSync(identityPath, identity, 'utf8');
    }
    if (typeof memory === 'string') fs.writeFileSync(path.join(contextDir, 'MEMORY.md'), memory, 'utf8');
    if (typeof rules === 'string') fs.writeFileSync(path.join(contextDir, 'RULES.md'), rules, 'utf8');
    res.json({ success: true, syncedAt: new Date().toISOString() });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// Context-notes transfer (Dec 27, 2026, v1.2.1): import .md files
// into lumin_context/ and export the saved notes back out, so the
// four notes can travel to another AI (e.g. a Muse setup) and
// return updated — a two-way sync. The routing / backup / validation
// core lives in server/context-notes.js; this layer owns HTTP and
// the USER.md name check, which runs the agent's OWN profile parser
// (tools/profile_name_check.py -> core/profile.py) so an import can
// warn at import time when a Name line would not parse — the
// one-word-name trap ("Name: Jordan") that used to surface only
// later, as "I don't know" answers to "what is my name?".
const PROFILE_NAME_CHECK_SCRIPT = path.join(__dirname, 'tools', 'profile_name_check.py');
const PROFILE_NAME_CHECK_TIMEOUT_MS = 20_000;

function runUserNameCheck(content) {
  return new Promise((resolve, reject) => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'lumin-namecheck-'));
    const userPath = path.join(tmpDir, 'USER.md');
    const cleanup = () => {
      try { fs.rmSync(tmpDir, { recursive: true, force: true }); } catch {}
    };
    try {
      fs.writeFileSync(userPath, content, 'utf8');
    } catch (err) {
      cleanup();
      reject(err);
      return;
    }
    const child = spawn(resolvePythonInterpreter(), [PROFILE_NAME_CHECK_SCRIPT, userPath], {
      cwd: __dirname,
      windowsHide: true,
    });
    let stdout = '';
    let stderr = '';
    const timer = setTimeout(() => {
      try { child.kill(); } catch {}
      cleanup();
      reject(new Error('The name check took too long.'));
    }, PROFILE_NAME_CHECK_TIMEOUT_MS);
    child.stdout?.on('data', (d) => { stdout += d.toString(); });
    child.stderr?.on('data', (d) => { stderr += d.toString(); });
    child.on('error', (err) => {
      clearTimeout(timer);
      cleanup();
      reject(new Error(`Could not start the name check (${err.message}).`));
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      cleanup();
      if (code !== 0) {
        const detail = stderr.trim().split('\n').pop() || '';
        reject(new Error(detail ? `Name check failed: ${detail}` : 'Name check failed.'));
        return;
      }
      try {
        const parsed = JSON.parse(stdout.trim());
        resolve({ name: typeof parsed?.name === 'string' ? parsed.name : null });
      } catch {
        reject(new Error('The name check returned an unreadable result.'));
      }
    });
  });
}

app.post('/api/context/import', async (req, res) => {
  try {
    const body = req.body || {};
    const items = Array.isArray(body.items)
      ? body.items
      : ('filename' in body || 'content' in body || 'note' in body ? [body] : null);
    if (!items || items.length === 0) {
      return res.status(400).json({
        success: false,
        error: 'No files were sent. Pick at least one .md file to import.',
      });
    }
    if (items.length > 32) {
      return res.status(400).json({
        success: false,
        error: 'Too many files at once — import the notes in smaller batches.',
      });
    }
    const contextDir = path.join(__dirname, 'lumin_context');
    const { results } = await importContextNotes({
      contextDir,
      items,
      checkUserName: runUserNameCheck,
    });
    res.json({ success: true, results, syncedAt: new Date().toISOString() });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.get('/api/context/export', (req, res) => {
  try {
    const contextDir = path.join(__dirname, 'lumin_context');
    const note = typeof req.query.note === 'string' ? req.query.note : '';
    const out = readContextNote(contextDir, note);
    if (!out.ok) {
      return res.status(400).json({ success: false, error: out.error });
    }
    res.setHeader('Content-Type', 'text/markdown; charset=utf-8');
    res.setHeader('Content-Disposition', `attachment; filename="${out.file}"`);
    res.send(out.content);
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

const DEFAULT_BUILTIN_SKILLS = [
  {
    id: "morning_brief",
    name: "Morning Brief",
    description: "Compiles an actionable morning briefing: calendar date & time, system status, active model health, durable memory priorities, and recommended focus tasks.",
    category: "Daily Routines",
    icon: "☀️",
    triggerHints: ["morning brief", "run morning brief", "daily briefing", "morning briefing", "start my day"],
    requiredTools: ["context_memory", "system_clock", "status_monitor"],
    instructions: "Generate an executive Morning Briefing tailored to the user.\n1. Greet the user by name (from USER.md) with energetic, professional composure.\n2. State current Date and Time clearly.\n3. System & Model Status: Report the active neural engine, access level (Sandboxed vs Unrestricted), and runtime health.\n4. Memory & Priority Highlights: Extract top active projects and commitments from MEMORY.md.\n5. Action Plan: Suggest 3 prioritized, high-leverage focus items for today.",
    isEnabled: true
  },
  {
    id: "daily_status",
    name: "Daily Status & Workflow Check",
    description: "Audits current agent runtime, active cognitive pipeline, memory store status, connected MCP tools, and pending workflows.",
    category: "System & Dev",
    icon: "📊",
    triggerHints: ["daily status", "workflow check", "run daily status", "agent status check", "system status check"],
    requiredTools: ["runtime_harness", "mcp_registry", "memory_manager"],
    instructions: "Perform an operational status and workflow check.\n1. Active Cognitive Model & Platform Engine status.\n2. Context Layer Status: Confirm USER.md, IDENTITY.md, RULES.md, and MEMORY.md are synced.\n3. Capabilities & MCP status.\n4. Access Level & Sandboxing posture.\n5. Provide a crisp 1-sentence readiness summary.",
    isEnabled: true
  },
  {
    id: "system_diagnostics",
    name: "System Diagnostics Report",
    description: "Comprehensive audit of WebGL 2.0 3D GPU acceleration, WebAudio 48kHz synthesis pipeline, memory footprint, access policy, and LLM latency.",
    category: "System & Dev",
    icon: "⚡",
    triggerHints: ["diagnostics report", "run diagnostics", "system diagnostics", "hardware telemetry report", "audit system"],
    requiredTools: ["webgl_telemetry", "webaudio_analyser", "hardware_probe", "access_governor"],
    instructions: "Compile a technical System Diagnostics & Telemetry Report.\n1. Hardware & Acceleration: WebGL 2.0 renderer profile, frame target (60 FPS), GPU state.\n2. Audio & Speech: WebAudio 48kHz pipeline, active TTS voice engine, STT state.\n3. Memory & Runtime: Sandbox memory footprint, active process bridge.\n4. Access Policy: Explicitly confirm if runtime is SANDBOXED or UNRESTRICTED.\n5. Overall Health: State whether all subsystems are nominal.",
    isEnabled: true
  },
  {
    id: "deep_research",
    name: "Deep Research & Synthesis",
    description: "Applies a structured multi-phase research framework to break down complex engineering topics or questions into Hypothesis, Findings, Trade-offs, and Actionable Steps.",
    category: "Research & Analysis",
    icon: "🔬",
    triggerHints: ["deep research", "research topic", "synthesize topic", "analyze problem", "run research"],
    requiredTools: ["reasoning_engine", "document_synthesis", "markdown_formatter"],
    instructions: "Execute a structured Deep Research & Synthesis workflow on the user's topic.\n1. Problem Decomposition & Core Hypothesis.\n2. Technical Findings & Architectural Approaches.\n3. Trade-off Matrix (Performance vs Complexity vs Maintainability).\n4. Direct Recommendation & Next Actionable Steps.",
    isEnabled: true
  },
  {
    id: "ambient_architect",
    name: "3D Visualizer & Ambient Architect",
    description: "Inspects visualizer geometry, theme colorways, post-processing shaders, and audio reactivity, then tunes or recommends scene presets.",
    category: "Creative & Ambient",
    icon: "🪐",
    triggerHints: ["ambient architect", "visualizer tune", "optimize visualizer", "recommend theme", "ambient scene"],
    requiredTools: ["visualizer_controller", "shader_pipeline", "theme_matrix"],
    instructions: "Analyze and architect the ambient visualizer environment.\n1. Current Geometry & Shape profile.\n2. Color Palette & Lighting harmony.\n3. Post-Processing & Shader synergy (bloom, afterimage trails, mercury fluid, chromatic aberration).\n4. Recommend or apply curated signature presets (Liquid Chrome, Emerald Matrix, Solar Supernova, Arcane Quantum, Glacial Prism).",
    isEnabled: true
  }
];

// Skills Registry API: Read and write lumin_context/SKILLS/registry.json
app.get('/api/skills', (req, res) => {
  try {
    const skillsDir = path.join(__dirname, 'lumin_context', 'SKILLS');
    if (!fs.existsSync(skillsDir)) {
      fs.mkdirSync(skillsDir, { recursive: true });
    }
    const skillsPath = path.join(skillsDir, 'registry.json');
    const statePath = path.join(skillsDir, 'skills_state.json');

    let stateMap = {};
    if (fs.existsSync(statePath)) {
      try {
        stateMap = JSON.parse(fs.readFileSync(statePath, 'utf8'));
      } catch (e) {}
    }

    let skills = null;
    if (fs.existsSync(skillsPath)) {
      try {
        const raw = fs.readFileSync(skillsPath, 'utf8');
        const data = JSON.parse(raw);
        if (Array.isArray(data) && data.length > 0) {
          skills = data;
        }
      } catch (e) {
        console.warn('Corrupt skills registry on disk, restoring defaults:', e);
      }
    }

    if (!skills || skills.length === 0) {
      skills = DEFAULT_BUILTIN_SKILLS;
      fs.writeFileSync(skillsPath, JSON.stringify(DEFAULT_BUILTIN_SKILLS, null, 2), 'utf8');
    }

    // Merge persistent state if available
    if (stateMap && Object.keys(stateMap).length > 0) {
      skills = skills.map(skill => {
        const st = stateMap[skill.id];
        if (st) {
          return {
            ...skill,
            isEnabled: typeof st.isEnabled === 'boolean' ? st.isEnabled : skill.isEnabled,
            lastRunAt: st.lastRunAt !== undefined ? st.lastRunAt : (skill.lastRunAt || null),
            lastRunStatus: st.lastRunStatus !== undefined ? st.lastRunStatus : (skill.lastRunStatus || null),
            lastResultSummary: st.lastResultSummary !== undefined ? st.lastResultSummary : (skill.lastResultSummary || null)
          };
        }
        return skill;
      });
    }

    res.json({ success: true, skills, syncedAt: new Date().toISOString() });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/skills', (req, res) => {
  try {
    const skillsDir = path.join(__dirname, 'lumin_context', 'SKILLS');
    if (!fs.existsSync(skillsDir)) {
      fs.mkdirSync(skillsDir, { recursive: true });
    }
    const skillsPath = path.join(skillsDir, 'registry.json');
    const statePath = path.join(skillsDir, 'skills_state.json');
    const skills = req.body?.skills || req.body;
    if (Array.isArray(skills)) {
      fs.writeFileSync(skillsPath, JSON.stringify(skills, null, 2), 'utf8');

      // Update state map
      const stateMap = {};
      for (const s of skills) {
        if (s && s.id) {
          stateMap[s.id] = {
            isEnabled: s.isEnabled,
            lastRunAt: s.lastRunAt || null,
            lastRunStatus: s.lastRunStatus || null,
            lastResultSummary: s.lastResultSummary || null
          };
        }
      }
      fs.writeFileSync(statePath, JSON.stringify(stateMap, null, 2), 'utf8');

      return res.json({ success: true, count: skills.length, syncedAt: new Date().toISOString() });
    }
    res.status(400).json({ success: false, error: 'Expected array of skills' });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/skills/record', (req, res) => {
  try {
    const skillsDir = path.join(__dirname, 'lumin_context', 'SKILLS');
    if (!fs.existsSync(skillsDir)) {
      fs.mkdirSync(skillsDir, { recursive: true });
    }
    const skillsPath = path.join(skillsDir, 'registry.json');
    const statePath = path.join(skillsDir, 'skills_state.json');
    const { skillId, lastRunAt, lastRunStatus, lastResultSummary } = req.body || {};

    if (!skillId) {
      return res.status(400).json({ success: false, error: 'skillId is required' });
    }

    let skills = [];
    if (fs.existsSync(skillsPath)) {
      try {
        skills = JSON.parse(fs.readFileSync(skillsPath, 'utf8'));
      } catch (e) {}
    }

    const skill = skills.find(s => s.id === skillId);
    if (skill) {
      if (lastRunAt !== undefined) skill.lastRunAt = lastRunAt;
      if (lastRunStatus !== undefined) skill.lastRunStatus = lastRunStatus;
      if (lastResultSummary !== undefined) skill.lastResultSummary = lastResultSummary;
      fs.writeFileSync(skillsPath, JSON.stringify(skills, null, 2), 'utf8');
    }

    let stateMap = {};
    if (fs.existsSync(statePath)) {
      try {
        stateMap = JSON.parse(fs.readFileSync(statePath, 'utf8'));
      } catch (e) {}
    }
    stateMap[skillId] = {
      ...(stateMap[skillId] || {}),
      lastRunAt: lastRunAt || (skill ? skill.lastRunAt : null),
      lastRunStatus: lastRunStatus || (skill ? skill.lastRunStatus : null),
      lastResultSummary: lastResultSummary || (skill ? skill.lastResultSummary : null)
    };
    fs.writeFileSync(statePath, JSON.stringify(stateMap, null, 2), 'utf8');

    res.json({ success: true, skillId, syncedAt: new Date().toISOString() });
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// Models API Endpoint: Get installed and catalog models with rich metadata
app.get('/api/models', async (req, res) => {
  try {
    const { isRunning, status: ollamaStatus, ollamaHost, installedTags, runningModels } = await queryOllamaStatus();
    const activeModel = getActiveModelConfig();
    const isAutoRouting = activeModel === 'auto' || !activeModel;

    const mergedModels = [];
    const processedNames = new Set();

    // 1. Process real installed tags from Ollama if running
    for (const tagInfo of installedTags) {
      processedNames.add(tagInfo.name);
      const curated = CURATED_MODELS.find(m => m.name === tagInfo.name || tagInfo.name.startsWith(m.name.split(':')[0]));
      
      const isLoaded = runningModels.some(r => r === tagInfo.name || tagInfo.name.startsWith(r) || r.startsWith(tagInfo.name));
      const paramSize = tagInfo.details?.parameter_size || (curated ? curated.parameterSize : 'Standard');
      const quant = tagInfo.details?.quantization_level || (curated ? curated.quantization : 'Q4');
      const family = tagInfo.details?.family || (curated ? curated.family : 'ollama');

      let category = curated?.category || 'general';
      if (tagInfo.name.includes('code') || tagInfo.name.includes('coder')) category = 'coding';
      else if (tagInfo.name.includes('vision') || tagInfo.name.includes('vl') || tagInfo.name.includes('llava')) category = 'vision';
      else if (tagInfo.name.includes('r1') || tagInfo.name.includes('reasoning') || tagInfo.name.includes('phi')) category = 'reasoning';
      else if (tagInfo.name.includes('3.2') || tagInfo.name.includes('1b') || tagInfo.name.includes('3b')) category = 'fast';

      mergedModels.push({
        name: tagInfo.name,
        tag: tagInfo.tag,
        displayName: curated?.displayName || tagInfo.name.replace(/:/g, ' ').toUpperCase(),
        size: tagInfo.size,
        sizeBytes: tagInfo.sizeBytes,
        parameterSize: paramSize,
        quantization: quant,
        family: family,
        category: category,
        recommendedUse: curated?.recommendedUse || 'Local intelligence execution via Ollama',
        description: curated?.description || `Locally installed Ollama model (${paramSize} parameters, ${quant} quantization).`,
        speedRating: curated?.speedRating || (paramSize.includes('3') || paramSize.includes('1') ? 'Ultra-Fast' : 'Fast'),
        contextWindow: curated?.contextWindow || '128K tokens',
        isLoadedInVram: isLoaded,
        isInstalled: true,
        modifiedAt: tagInfo.modifiedAt,
        badgeColor: curated?.badgeColor || '#00aaff',
      });
    }

    // 2. Append curated models not yet in the list (or entire curated list if Ollama offline)
    for (const curated of CURATED_MODELS) {
      if (!processedNames.has(curated.name)) {
        mergedModels.push({
          ...curated,
          // A catalog entry is a shelf option, never an install claim:
          // when Ollama is offline we cannot know what is installed,
          // so these always report NOT installed (Dec 27, 2026 audit —
          // the old code claimed every curated model was installed
          // whenever Ollama was down).
          isInstalled: false,
          isLoadedInVram: false,
        });
      }
    }

    const cloudBrainInfo = getCloudBrainInfo();
    let activeModelReason = '';
    if (!isRunning && ollamaStatus === 'busy') {
      // Timed out ≠ offline, and an empty list here means "unknown",
      // never "no models installed" (Dec 27, 2026).
      activeModelReason = 'Ollama is busy or slow to answer — its model list could not be read in time. It may still be running; scan again in a moment.';
    } else if (!isRunning) {
      activeModelReason = 'Ollama offline · System fail-safe action mode active';
    } else if (typeof activeModel === 'string' && activeModel.startsWith('cloud_brain')) {
      const lockedProvider = activeModel.includes(':')
        ? activeModel.split(':')[1]
        : cloudBrainInfo.provider;
      const pInfo = cloudBrainInfo.providers[lockedProvider] || cloudBrainInfo.providers.gemini;
      const pLabel = CLOUD_PROVIDER_LABELS[lockedProvider] || 'Gemini';
      activeModelReason = `User locked → Cloud Brain (${pLabel} ${pInfo.model})`;
    } else if (!isAutoRouting) {
      activeModelReason = `User locked → ${activeModel}`;
    } else if (runningModels.length > 0) {
      activeModelReason = `Auto-routing → Preferred resident in VRAM (${runningModels[0]})`;
    } else if (installedTags.length > 0) {
      activeModelReason = `Auto-routing → Multi-signal task matching active (${installedTags[0].name})`;
    } else {
      activeModelReason = 'Auto-routing → Standby (no local models installed)';
    }

    return res.json({
      activeModel: isAutoRouting ? 'auto' : activeModel,
      activeModelReason: activeModelReason,
      isAutoRouting: isAutoRouting,
      cloudBrain: cloudBrainInfo,
      ollamaRunning: isRunning,
      ollamaStatus: ollamaStatus,
      ollamaHost: ollamaHost,
      models: mergedModels,
      runningModels: runningModels,
    });
  } catch (err) {
    console.error('[API /api/models Error]:', err);
    return res.status(500).json({ error: err.message });
  }
});

// Switch active model
app.post('/api/models/switch', async (req, res) => {
  try {
    const { model } = req.body;
    if (typeof model !== 'string') {
      return res.status(400).json({ error: 'Model name string required.' });
    }

    const cleanModel = model.trim();
    // Validate the lock (Dec 27, 2026): any string used to become the
    // locked model, including typos and names that were never
    // installed. 'auto' and Cloud Brain locks are not Ollama models
    // and stay allowed; a local name must match an installed model
    // exactly. If Ollama can't be checked at all, say so instead of
    // saving a lock nobody verified.
    const isAutoLock = cleanModel === 'auto';
    const isCloudLock = cleanModel.startsWith('cloud_brain');
    if (!isAutoLock && !isCloudLock) {
      const status = await queryOllamaStatus();
      if (status.status === 'busy') {
        return res.status(503).json({
          success: false,
          error: 'Ollama is busy or slow right now, so the installed models could not be checked. Try the switch again in a moment.',
        });
      }
      if (!status.isRunning) {
        return res.status(503).json({
          success: false,
          error: 'Ollama is not answering, so the installed models could not be checked. Start Ollama, then try the switch again.',
        });
      }
      const installed = status.installedTags.some((t) => t.name === cleanModel);
      if (!installed) {
        return res.status(400).json({
          success: false,
          error: `"${cleanModel}" is not an installed model on this computer. Pick one from the installed list.`,
        });
      }
    }
    saveActiveModelConfig(cleanModel);

    // If agent process is active, send model command over stdin
    if (agentProcess && agentProcess.stdin) {
      try {
        const cmd = cleanModel === 'auto' ? 'model auto' : `model ${cleanModel}`;
        agentProcess.stdin.write(JSON.stringify({ text: cmd }) + '\n');
        console.log(`[Server] Dispatched model switch command to agent: "${cmd}"`);
      } catch (e) {
        console.warn('Failed to send model switch to agent process:', e);
      }
    }

    // Broadcast model update to WebSocket clients
    const broadcastMsg = JSON.stringify({
      type: 'model_changed',
      activeModel: cleanModel,
      isAutoRouting: cleanModel === 'auto',
    });
    for (const client of clients) {
      try { client.send(broadcastMsg); } catch (e) {}
    }

    return res.json({
      success: true,
      activeModel: cleanModel,
      isAutoRouting: cleanModel === 'auto',
    });
  } catch (err) {
    console.error('[API /api/models/switch Error]:', err);
    return res.status(500).json({ error: err.message });
  }
});

// Preload / Load a model into memory/VRAM
app.post('/api/models/load', async (req, res) => {
  try {
    const { model } = req.body || {};
    if (!model || typeof model !== 'string') {
      return res.status(400).json({ error: 'Model name string required.' });
    }
    const cleanModel = model.trim();
    const ollamaHost = process.env.OLLAMA_HOST || 'http://127.0.0.1:11434';

    // Call Ollama /api/generate with keep_alive to load model
    let generateOk = false;
    try {
      const response = await fetch(`${ollamaHost}/api/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model: cleanModel,
          prompt: '',
          keep_alive: OLLAMA_KEEP_ALIVE
        }),
      });
      generateOk = response.ok;
      if (!response.ok) {
        console.warn(`[Server] Preload generate for "${cleanModel}" answered HTTP ${response.status}`);
      }
    } catch (fetchErr) {
      console.warn(`[Server] Preload request failed to connect to Ollama daemon: ${fetchErr.message}`);
    }

    // Verify before claiming success (Dec 27, 2026): "Load now" used
    // to report success even when the request never reached Ollama.
    // The model counts as loaded only when /api/ps actually lists it
    // as running; anything else is reported as the failure it is.
    if (generateOk) {
      try {
        const psRes = await fetch(`${ollamaHost}/api/ps`);
        if (psRes.ok) {
          const psData = await psRes.json();
          const running = (psData.models || []).map(m => m.name || m.model);
          const isLoaded = running.some(r => r === cleanModel || r.startsWith(cleanModel) || cleanModel.startsWith(r));
          if (isLoaded) {
            return res.json({ success: true, model: cleanModel, status: 'loaded', verified: true });
          }
        }
      } catch (e) {}
      return res.status(502).json({
        success: false,
        model: cleanModel,
        status: 'not-loaded',
        error: `Ollama answered the load request, but "${cleanModel}" is not showing as loaded. It may still be loading — check again in a moment.`,
      });
    }

    return res.status(502).json({
      success: false,
      model: cleanModel,
      status: 'not-loaded',
      error: `Could not load "${cleanModel}" — Ollama did not accept the load request. Make sure Ollama is running and the model is installed.`,
    });
  } catch (err) {
    console.error('[API /api/models/load Error]:', err);
    return res.status(500).json({ error: err.message });
  }
});

// Unload / Stop a model from memory/VRAM
app.post('/api/models/unload', async (req, res) => {
  try {
    const { model } = req.body || {};
    if (!model || typeof model !== 'string') {
      return res.status(400).json({ error: 'Model name string required.' });
    }
    const cleanModel = model.trim();
    const ollamaHost = process.env.OLLAMA_HOST || 'http://127.0.0.1:11434';
    
    // Call Ollama /api/generate with keep_alive: 0 to evict from VRAM
    try {
      const response = await fetch(`${ollamaHost}/api/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model: cleanModel,
          prompt: '',
          keep_alive: 0
        }),
      });
      if (response.ok) {
        return res.json({ success: true, model: cleanModel, status: 'unloaded' });
      }
    } catch (fetchErr) {
      console.warn(`[Server] Unload request failed to connect to Ollama daemon: ${fetchErr.message}`);
    }

    // Same honesty rule as load (Dec 27, 2026): never fake success.
    return res.status(502).json({
      success: false,
      model: cleanModel,
      status: 'not-unloaded',
      error: `Could not unload "${cleanModel}" — Ollama did not accept the request.`,
    });
  } catch (err) {
    console.error('[API /api/models/unload Error]:', err);
    return res.status(500).json({ error: err.message });
  }
});

// Pull / Download a model with streaming progress updates (SSE)
app.post('/api/models/pull', async (req, res) => {
  const { model } = req.body || {};
  if (!model || typeof model !== 'string') {
    return res.status(400).json({ error: 'Model name string required.' });
  }

  // Offline Mode gate (Dec 27, 2026 re-audit M5): the Python doors
  // refuse model downloads offline; this server door streamed a
  // multi-GB pull anyway. Same rule, same plain refusal — checked
  // BEFORE the SSE headers go out so the client gets a clean error.
  try {
    const cfgNow = readAgentConfigFresh();
    if (cfgNow && cfgNow.offline_mode === true) {
      return res.status(403).json({
        error: 'Offline Mode is on, so model downloads are paused — a download needs the internet. Turn Offline Mode off in Settings, then try again.',
      });
    }
  } catch (err) { /* unreadable config: fall through to the pull */ }

  const cleanModel = model.trim();

  // A Cloud Brain lock ("cloud_brain:gemini" etc.) is not an Ollama
  // model and must never enter the pull path (Dec 16, 2026). Reject it
  // plainly instead of asking Ollama to download a model that cannot
  // exist and streaming its raw manifest error back to the user.
  if (/^cloud_brain(:|$)/i.test(cleanModel)) {
    return res.status(400).json({
      error: 'That is a cloud provider, not a downloadable local model. It never needs a download.',
    });
  }

  console.log(`[API /api/models/pull] Initiating download for model: "${cleanModel}"`);

  // Setup Server-Sent Events headers
  res.setHeader('Content-Type', 'text/event-stream');
  res.setHeader('Cache-Control', 'no-cache, no-transform');
  res.setHeader('Connection', 'keep-alive');
  res.setHeader('X-Accel-Buffering', 'no');
  res.flushHeaders?.();

  const sendEvent = (eventData) => {
    try {
      res.write(`data: ${JSON.stringify(eventData)}\n\n`);
    } catch (e) {}
  };

  sendEvent({
    status: 'initiating',
    model: cleanModel,
    percent: 0,
    message: `Connecting to model repository for ${cleanModel}...`
  });

  const ollamaHost = process.env.OLLAMA_HOST || 'http://localhost:11434';

  try {
    const pullRes = await fetch(`${ollamaHost}/api/pull`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: cleanModel, stream: true }),
    });

    if (pullRes.ok && pullRes.body) {
      // Stream real progress chunks from Ollama
      const reader = pullRes.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let pullError = null;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) continue;
          try {
            const data = JSON.parse(trimmed);
            if (data.error) {
              // Ollama reports a failed pull as an error chunk, not an
              // HTTP error. Remember it (server log only — the raw text
              // is never sent to the user) and stop treating the pull
              // as progress.
              pullError = String(data.error);
              console.error(`[Ollama Pull] Pull of "${cleanModel}" failed: ${pullError}`);
              continue;
            }
            let percent = 0;
            if (data.total && data.completed) {
              percent = Math.min(100, Math.round((data.completed / data.total) * 100));
            }
            sendEvent({
              status: data.status || 'downloading',
              model: cleanModel,
              percent,
              completed: data.completed,
              total: data.total,
              message: data.status ? `${data.status}${percent > 0 ? ` (${percent}%)` : ''}` : 'Downloading model layers...'
            });
          } catch (e) {}
        }
      }

      if (pullError) {
        // Never fake a success: the model was NOT installed. The user
        // gets one plain sentence; the raw Ollama error stays in the
        // server log above.
        sendEvent({
          status: 'error',
          model: cleanModel,
          percent: 0,
          message: 'That download didn\'t work — check the model name and your connection, then try again.',
        });
        return res.end();
      }

      sendEvent({
        status: 'success',
        model: cleanModel,
        percent: 100,
        message: `Successfully installed and ready: ${cleanModel}`
      });
      return res.end();
    } else {
      throw new Error(`Ollama daemon returned HTTP ${pullRes.status}: ${pullRes.statusText}`);
    }
  } catch (err) {
    // Ollama is unreachable. Report the failure honestly instead of faking
    // download progress — a fake "100% installed" lies to the user about a
    // model that was never downloaded. The raw error stays in the log;
    // The user sees one plain sentence.
    console.error(`[Ollama Pull] Ollama daemon unreachable (${err.message}). Model "${cleanModel}" was NOT installed.`);
    sendEvent({
      status: 'error',
      model: cleanModel,
      percent: 0,
      message: 'Could not reach Ollama. Make sure Ollama is running ("ollama serve"), then try again. The model was not installed.',
    });
    return res.end();
  }
});

// ---------------------------------------------------------------------------
// Model folder location (Dec 27, 2026): let the user see where Ollama
// keeps its models and move that home to another drive from inside
// the app — no OS-level env-var surgery. The pure logic (detection,
// validation, measuring, safe moves) lives in server/model-location.js;
// this section owns the live Ollama service and the HTTP surface.
// ---------------------------------------------------------------------------

function modelsDirConfigPaths() {
  return {
    configPath: path.join(__dirname, 'agent_config.json'),
    examplePath: path.join(__dirname, 'agent_config.example.json'),
  };
}

// The folder Ollama should be treated as living in right now.
function currentModelsDirInfo() {
  const { configPath } = modelsDirConfigPaths();
  const savedDir = readSavedModelsDir(configPath);
  return resolveModelsDir({
    savedDir,
    envDir: process.env.OLLAMA_MODELS,
    platform: process.platform,
    homeDir: os.homedir(),
  });
}

async function waitForOllamaState(wantRunning, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const { isRunning } = await queryOllamaStatus();
    if (isRunning === wantRunning) return true;
    if (Date.now() >= deadline) return false;
    await new Promise((r) => setTimeout(r, 400));
  }
}

// Stop the running Ollama service (same taskkill/pkill approach as
// the shutdown helper) and wait until it actually lets go of the
// models folder.
async function stopOllamaService() {
  try {
    if (process.platform === 'win32') {
      spawn('taskkill', ['/F', '/IM', 'ollama.exe'], { stdio: 'ignore' });
      // The tray/app process respawns the runner; kill both images.
      spawn('taskkill', ['/F', '/IM', 'ollama app.exe'], { stdio: 'ignore' });
    } else {
      spawn('pkill', ['-f', 'ollama'], { stdio: 'ignore' });
    }
  } catch (e) {
    console.warn('[ModelLocation] Failed to stop Ollama:', e);
  }
  return waitForOllamaState(false, 8000);
}

// Start `ollama serve` detached with OLLAMA_MODELS pointing at the
// chosen folder, then wait until it answers (or give up honestly).
async function startOllamaService(modelsDir) {
  let spawnError = null;
  try {
    const child = spawn('ollama', ['serve'], {
      env: { ...process.env, OLLAMA_MODELS: modelsDir },
      detached: true,
      stdio: 'ignore',
      windowsHide: true,
    });
    child.on('error', (err) => { spawnError = err; });
    child.unref();
  } catch (err) {
    spawnError = err;
  }
  if (spawnError) {
    console.warn('[ModelLocation] Could not start Ollama:', spawnError);
    return false;
  }
  return waitForOllamaState(true, 20000);
}

// Persist + OS-apply a validated new models folder, and restart
// Ollama onto it if (and only if) it was running. Shared by the
// plain apply endpoint and the move job.
async function applyModelsDir(newDir, { wasRunning }) {
  const { configPath, examplePath } = modelsDirConfigPaths();
  saveModelsDir(configPath, examplePath, newDir);
  let persisted = 'config-only';
  try {
    const applied = await applyUserEnvVar('OLLAMA_MODELS', newDir);
    if (applied && applied.applied === 'user-environment') persisted = 'user-environment';
  } catch (err) {
    // setx failing must not sink the apply: the config is saved and
    // a Lumin-spawned Ollama still gets the folder directly.
    console.warn('[ModelLocation] setx OLLAMA_MODELS failed:', err);
  }
  let restarted = false;
  let visibleModels = null;
  if (wasRunning) {
    await stopOllamaService();
    restarted = await startOllamaService(newDir);
    if (restarted) {
      if (persisted === 'config-only') persisted = 'session';
      const status = await queryOllamaStatus();
      visibleModels = status.installedTags.length;
    }
  }
  return { persisted, restarted, visibleModels };
}

app.get('/api/models/location', async (req, res) => {
  try {
    const info = currentModelsDirInfo();
    const stats = await measureModelsFolder(info.dir);
    const status = await queryOllamaStatus();
    return res.json({
      success: true,
      dir: info.dir,
      source: info.source,
      savedDir: readSavedModelsDir(modelsDirConfigPaths().configPath),
      envDir: process.env.OLLAMA_MODELS || null,
      exists: stats.exists,
      fileCount: stats.fileCount,
      totalBytes: stats.totalBytes,
      ollamaRunning: status.isRunning,
      visibleModels: status.isRunning ? status.installedTags.length : null,
    });
  } catch (err) {
    console.error('[API /api/models/location Error]:', err);
    return res.status(500).json({ success: false, error: 'Could not read the model folder info. Try again in a moment.' });
  }
});

app.post('/api/models/location', async (req, res) => {
  try {
    const check = validateModelsDirInput(req.body && req.body.dir);
    if (!check.ok) return res.status(400).json({ success: false, error: check.error });
    const newDir = check.dir;
    const current = currentModelsDirInfo();
    const relation = pathsRelated(current.dir, newDir);
    if (relation === 'same') {
      return res.json({
        success: true, noop: true, dir: newDir,
        message: 'That is already where your models live — nothing to change.',
      });
    }
    if (relation === 'a-inside-b' || relation === 'b-inside-a') {
      return res.status(400).json({ success: false, error: 'The new folder is inside the current models folder (or the other way around). Pick two separate folders.' });
    }
    const ensured = await ensureModelsDir(newDir);
    if (!ensured.ok) return res.status(400).json({ success: false, error: ensured.error });

    const oldStats = await measureModelsFolder(current.dir);
    const status = await queryOllamaStatus();
    const applied = await applyModelsDir(newDir, { wasRunning: status.isRunning });
    return res.json({
      success: true,
      dir: newDir,
      previousDir: current.dir,
      persisted: applied.persisted,
      ollamaWasRunning: status.isRunning,
      ollamaRestarted: applied.restarted,
      visibleModels: applied.visibleModels,
      oldFolder: { fileCount: oldStats.fileCount, totalBytes: oldStats.totalBytes },
      message: status.isRunning && !applied.restarted
        ? 'The new folder is saved, but Ollama did not come back on its own. Start Ollama again and it will use the new folder.'
        : 'Your model folder is set. New downloads will land in the new folder.',
    });
  } catch (err) {
    console.error('[API /api/models/location POST Error]:', err);
    return res.status(500).json({ success: false, error: 'Something went wrong while switching the model folder. Your setting was not changed.' });
  }
});

// The move runs as a background job: stopping Ollama, copying
// gigabytes, and restarting can take a while, and the UI polls
// GET /api/models/location/move/status for progress.
let modelMoveJob = null;

app.post('/api/models/location/move', async (req, res) => {
  try {
    if (modelMoveJob && modelMoveJob.status === 'running') {
      return res.status(409).json({ success: false, error: 'A model move is already running. Give it a moment to finish.' });
    }
    const check = validateModelsDirInput(req.body && req.body.dir);
    if (!check.ok) return res.status(400).json({ success: false, error: check.error });
    const newDir = check.dir;
    const current = currentModelsDirInfo();
    const relation = pathsRelated(current.dir, newDir);
    if (relation === 'same') {
      return res.json({ success: true, noop: true, message: 'Your models already live in that folder — nothing to move.' });
    }
    if (relation === 'a-inside-b' || relation === 'b-inside-a') {
      return res.status(400).json({ success: false, error: 'The new folder is inside the current models folder (or the other way around). Pick two separate folders.' });
    }
    const ensured = await ensureModelsDir(newDir);
    if (!ensured.ok) return res.status(400).json({ success: false, error: ensured.error });

    const oldDir = current.dir;
    const status = await queryOllamaStatus();
    const wasRunning = status.isRunning;
    const job = {
      id: `move-${Date.now()}`,
      status: 'running',
      phase: 'starting',
      message: 'Getting ready…',
      progress: { filesDone: 0, filesTotal: 0, bytesDone: 0, bytesTotal: 0, currentItem: '' },
      result: null,
      error: null,
      startedAt: new Date().toISOString(),
      finishedAt: null,
    };
    modelMoveJob = job;

    (async () => {
      let movedAny = false;
      try {
        if (wasRunning) {
          job.phase = 'stopping-ollama';
          job.message = 'Stopping Ollama so the models can move…';
          await stopOllamaService();
        }
        job.phase = 'moving';
        job.message = 'Moving your models…';
        const moveResult = await moveModelsFolder(oldDir, newDir, {
          onProgress: (p) => {
            job.progress = p;
            job.message = p.currentItem ? `Moving ${p.currentItem}…` : 'Moving your models…';
          },
        });
        movedAny = moveResult.movedFiles > 0;
        job.phase = 'applying';
        job.message = 'Pointing Ollama at the new folder…';
        const applied = await applyModelsDir(newDir, { wasRunning });
        job.status = 'done';
        job.phase = 'done';
        job.result = {
          dir: newDir,
          previousDir: oldDir,
          movedFiles: moveResult.movedFiles,
          movedBytes: moveResult.movedBytes,
          moveKind: moveResult.kind,
          persisted: applied.persisted,
          ollamaWasRunning: wasRunning,
          ollamaRestarted: applied.restarted,
          visibleModels: applied.visibleModels,
        };
        job.message = wasRunning && !applied.restarted
          ? 'Your models moved, but Ollama did not come back on its own. Start Ollama again and it will use the new folder.'
          : 'All done — your models live in the new folder now.';
      } catch (err) {
        console.error('[ModelLocation] Move failed:', err);
        movedAny = movedAny || (err && err.movedAny === true);
        job.status = 'failed';
        job.phase = 'failed';
        job.error = err && err.message ? err.message : 'The move did not finish.';
        job.message = 'The move did not finish. Your original models were not deleted.';
        // Recovery: bring Ollama back up pointing at whichever
        // folder actually holds the models now, so the app is never
        // left staring at an empty picker without an explanation.
        if (wasRunning) {
          try { await startOllamaService(movedAny ? newDir : oldDir); } catch (e) {}
        }
      } finally {
        job.finishedAt = new Date().toISOString();
      }
    })();

    return res.json({ success: true, jobId: job.id });
  } catch (err) {
    console.error('[API /api/models/location/move Error]:', err);
    return res.status(500).json({ success: false, error: 'Something went wrong starting the move. Nothing was changed.' });
  }
});

app.get('/api/models/location/move/status', (req, res) => {
  if (!modelMoveJob) return res.json({ success: true, status: 'idle', job: null });
  return res.json({ success: true, status: modelMoveJob.status, job: modelMoveJob });
});

app.post('/api/client/heartbeat', (req, res) => {
  // A live tab cancels a pending no-client shutdown — its WebSocket may
  // be reconnecting right now (e.g. right after a page refresh).
  clientLifecycle.heartbeat();
  res.json({
    ok: true,
    clients: clients.size,
    agentRunning: agentProcess !== null
  });
});

app.post('/api/client/disconnect', (req, res) => {
  console.log('[Server] Client beacon reported tab disconnect/unload.');
  clientLifecycle.noteNoClients();
  res.json({ ok: true, status: 'disconnect_registered' });
});

// --- MCP HTTP bridge + Connector API --------------------------------------
// These routes sit under /api, so requireLocalToken and the rate limiter
// already apply: loopback is the trust boundary. Nothing here bypasses auth.

// MCP bridge: lazily spawns `python -m tools.mcp_server` (stdio) and
// proxies one JSON-RPC request per HTTP POST (Streamable HTTP, plain-JSON
// replies). The Python server is stateless per request, so a serialized
// queue with id matching is enough. Notifications (no id) get a 202.
let mcpBridgeProc = null;
let mcpBridgeStartPromise = null;
let mcpBridgeBuffer = '';
let mcpBridgeWaiters = new Map();
let mcpBridgeSeq = 0;

function ensureMcpBridge() {
  if (mcpBridgeProc && mcpBridgeProc.exitCode === null) return Promise.resolve(mcpBridgeProc);
  if (mcpBridgeStartPromise) return mcpBridgeStartPromise;
  mcpBridgeStartPromise = new Promise((resolve, reject) => {
    const pythonBin = resolvePythonInterpreter();
    const proc = spawn(pythonBin, ['-m', 'tools.mcp_server'], {
      cwd: __dirname,
      stdio: ['pipe', 'pipe', 'pipe'],
    });
    mcpBridgeProc = proc;
    let settled = false;
    proc.on('error', (err) => {
      if (mcpBridgeProc === proc) mcpBridgeProc = null;
      mcpBridgeStartPromise = null;
      for (const [, w] of mcpBridgeWaiters) w.reject(err);
      mcpBridgeWaiters.clear();
      if (!settled) { settled = true; reject(err); }
    });
    proc.on('close', () => {
      if (mcpBridgeProc === proc) mcpBridgeProc = null;
      mcpBridgeStartPromise = null;
      for (const [, w] of mcpBridgeWaiters) w.reject(new Error('MCP server process exited.'));
      mcpBridgeWaiters.clear();
    });
    proc.stderr.on('data', () => {}); // drain so a chatty stderr can't block the pipe
    proc.stdout.on('data', (data) => {
      mcpBridgeBuffer += data.toString('utf8');
      let idx;
      while ((idx = mcpBridgeBuffer.indexOf('\n')) >= 0) {
        const line = mcpBridgeBuffer.slice(0, idx).trim();
        mcpBridgeBuffer = mcpBridgeBuffer.slice(idx + 1);
        if (!line) continue;
        let msg;
        try { msg = JSON.parse(line); } catch (e) { continue; }
        const waiter = mcpBridgeWaiters.get(msg.id);
        if (waiter) { mcpBridgeWaiters.delete(msg.id); waiter.resolve(msg); }
      }
    });
    // The stdio server answers `ping` immediately — it proves the bridge is up.
    const probe = { jsonrpc: '2.0', id: ++mcpBridgeSeq, method: 'ping', params: {} };
    mcpBridgeWaiters.set(probe.id, {
      resolve: () => { if (!settled) { settled = true; resolve(proc); } },
      reject: (e) => { if (!settled) { settled = true; reject(e); } },
    });
    try {
      proc.stdin.write(JSON.stringify(probe) + '\n');
    } catch (e) {
      if (!settled) { settled = true; reject(e); }
    }
    setTimeout(() => {
      if (!settled) { settled = true; reject(new Error('MCP server did not answer its startup ping.')); }
    }, 10000);
  });
  return mcpBridgeStartPromise;
}

function mcpBridgeRequest(payload) {
  return ensureMcpBridge().then((proc) => new Promise((resolve, reject) => {
    if (payload.id === undefined || payload.id === null) {
      try {
        proc.stdin.write(JSON.stringify(payload) + '\n');
        resolve(null); // notification: 202, no body
      } catch (e) {
        reject(e);
      }
      return;
    }
    const id = ++mcpBridgeSeq;
    const timer = setTimeout(() => {
      mcpBridgeWaiters.delete(id);
      reject(new Error('MCP server timed out (30s).'));
    }, 30000);
    mcpBridgeWaiters.set(id, {
      resolve: (msg) => { clearTimeout(timer); resolve(msg); },
      reject: (e) => { clearTimeout(timer); reject(e); },
    });
    try {
      proc.stdin.write(JSON.stringify({ ...payload, id }) + '\n');
    } catch (e) {
      clearTimeout(timer);
      mcpBridgeWaiters.delete(id);
      reject(e);
    }
  }));
}

app.post('/api/mcp', async (req, res) => {
  const body = req.body;
  if (!body || typeof body !== 'object' || typeof body.method !== 'string') {
    return res.status(400).json({
      jsonrpc: '2.0',
      id: (body && body.id) ?? null,
      error: { code: -32600, message: 'Invalid Request: expected a JSON-RPC object with a method.' },
    });
  }
  try {
    const result = await mcpBridgeRequest(body);
    if (result === null) return res.status(202).end();
    res.json(result);
  } catch (err) {
    res.status(502).json({
      jsonrpc: '2.0',
      id: body.id ?? null,
      error: { code: -32603, message: `MCP bridge error: ${err.message}` },
    });
  }
});

app.get('/api/mcp', (req, res) => {
  res.status(405).json({
    success: false,
    error: 'MCP here speaks JSON-RPC over POST /api/mcp (Streamable HTTP). Send a JSON-RPC request body; include the local API token unless you are on localhost.',
  });
});

// Connector CLI runner: one short-lived `python -m connectors.cli` call.
function runConnectorCli(args, stdinData) {
  return new Promise((resolve, reject) => {
    const pythonBin = resolvePythonInterpreter();
    const proc = spawn(pythonBin, ['-m', 'connectors.cli', ...args], {
      cwd: __dirname,
      stdio: ['pipe', 'pipe', 'pipe'],
    });
    let out = '';
    let err = '';
    const timer = setTimeout(() => {
      try { proc.kill(); } catch (e) {}
      reject(new Error('Connector call timed out (30s).'));
    }, 30000);
    proc.stdout.on('data', (d) => { out += d.toString('utf8'); });
    proc.stderr.on('data', (d) => { err += d.toString('utf8'); });
    proc.on('error', (e) => { clearTimeout(timer); reject(e); });
    proc.on('close', (code) => {
      clearTimeout(timer);
      if (code !== 0) {
        return reject(new Error(err.trim() || `connectors.cli exited with code ${code}`));
      }
      try {
        resolve(JSON.parse(out));
      } catch (e) {
        reject(new Error('connectors.cli returned invalid JSON.'));
      }
    });
    if (stdinData !== undefined) {
      try { proc.stdin.write(stdinData); } catch (e) {}
    }
    proc.stdin.end();
  });
}

app.get('/api/connectors', async (req, res) => {
  try {
    res.json(await runConnectorCli(['list']));
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/connectors/call', async (req, res) => {
  const { connector, tool } = req.body || {};
  const args = req.body?.arguments || {};
  if (typeof connector !== 'string' || !/^[A-Za-z0-9_-]+$/.test(connector) ||
      typeof tool !== 'string' || !/^[A-Za-z0-9_-]+$/.test(tool)) {
    return res.status(400).json({
      success: false,
      error: 'connector and tool must be plain names (letters, digits, _ or -).',
    });
  }
  try {
    res.json(await runConnectorCli(['call', connector, tool], JSON.stringify(args)));
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

// Save a connector API key (Cloud Brain / Gemini, Runway, ElevenLabs…).
// The key travels on stdin to the CLI (never in argv / the process
// list) and is stored in agent_config.json -> mcp_api_keys. It is never
// echoed back in the response — only {success, connector, configured}.
app.post('/api/connectors/set-key', async (req, res) => {
  const { connector, key, provider } = req.body || {};
  if (typeof connector !== 'string' || !/^[A-Za-z0-9_-]+$/.test(connector) ||
      typeof key !== 'string' || !key.trim()) {
    return res.status(400).json({ success: false, error: 'connector and a non-empty key are required.' });
  }
  if (key.length > 512) {
    return res.status(400).json({ success: false, error: 'key is too long.' });
  }
  // Cloud Brain keys are per provider (Dec 16, 2026): the Settings UI
  // names the provider so the key lands in that provider's own slot.
  const payload = { key: key.trim() };
  if (typeof provider === 'string' && ['gemini', 'openai', 'anthropic', 'deepseek'].includes(provider)) {
    payload.provider = provider;
  }
  try {
    res.json(await runConnectorCli(['set-key', connector], JSON.stringify(payload)));
  } catch (err) {
    res.status(500).json({ success: false, error: err.message });
  }
});

app.post('/api/shutdown', (req, res) => {
  const isForce = req.query.force === 'true' || req.body?.force === true;
  // Only an explicit, user-confirmed shutdown (the Settings "stop the
  // server" button, which sends force=true) may kill the server. Page
  // unload used to beacon this endpoint on every refresh, which shut the
  // server down before the reloaded page could reconnect its WebSocket.
  // A non-force call is ignored.
  if (!isForce) {
    console.log('[Server] Ignoring non-force shutdown request (no explicit user confirmation).');
    return res.json({ ok: true, status: 'ignored', message: 'Shutdown requires an explicit force=true request.' });
  }
  console.log(`[Server] Received user shutdown request (force=${isForce}).`);

  // Kill agent immediately
  killAgentProcessTree();
  if (mcpBridgeProc) {
    try { mcpBridgeProc.kill(); } catch (e) {}
    mcpBridgeProc = null;
  }

  res.json({
    ok: true,
    status: 'terminating',
    message: 'Server and agent process tree terminating. Port 3000 released.'
  });

  // Schedule complete desktop shutdown
  const delay = isForce ? 50 : 150;
  setTimeout(() => {
    shutdownDesktopStack(isForce ? 'api_force_shutdown' : 'api_shutdown', true);
  }, delay);
});

const CANONICAL_EDGE_VOICES = {
  'en-us-jennyneural': 'en-US-JennyNeural',
  'jenny': 'en-US-JennyNeural',
  'en-us-guyneural': 'en-US-GuyNeural',
  'guy': 'en-US-GuyNeural',
  'en-us-arianeural': 'en-US-AriaNeural',
  'aria': 'en-US-AriaNeural',
  'en-us-davisneural': 'en-US-DavisNeural',
  'davis': 'en-US-DavisNeural',
  'en-us-amberneural': 'en-US-AmberNeural',
  'amber': 'en-US-AmberNeural',
  'en-us-ananeural': 'en-US-AnaNeural',
  'ana': 'en-US-AnaNeural',
  'en-us-andrewneural': 'en-US-AndrewNeural',
  'andrew': 'en-US-AndrewNeural',
  'en-us-christopherneural': 'en-US-ChristopherNeural',
  'christopher': 'en-US-ChristopherNeural',
  'en-us-ericneural': 'en-US-EricNeural',
  'eric': 'en-US-EricNeural',
  'en-us-michelleneural': 'en-US-MichelleNeural',
  'michelle': 'en-US-MichelleNeural',
  'en-us-rogerneural': 'en-US-RogerNeural',
  'roger': 'en-US-RogerNeural',
  'en-us-steffanneural': 'en-US-SteffanNeural',
  'steffan': 'en-US-SteffanNeural',
  'en-gb-sonianeural': 'en-GB-SoniaNeural',
  'sonia': 'en-GB-SoniaNeural',
  'en-gb-ryanneural': 'en-GB-RyanNeural',
  'ryan': 'en-GB-RyanNeural',
  'en-gb-libbyneural': 'en-GB-LibbyNeural',
  'libby': 'en-GB-LibbyNeural',
  'en-gb-thomasneural': 'en-GB-ThomasNeural',
  'thomas': 'en-GB-ThomasNeural',
  'en-au-natashaneural': 'en-AU-NatashaNeural',
  'natasha': 'en-AU-NatashaNeural',
  'en-au-williamneural': 'en-AU-WilliamNeural',
  'william': 'en-AU-WilliamNeural',
  'en-ca-claraneural': 'en-CA-ClaraNeural',
  'clara': 'en-CA-ClaraNeural',
  'en-ca-liamneural': 'en-CA-LiamNeural',
  'liam': 'en-CA-LiamNeural',
  'en-ie-emilyneural': 'en-IE-EmilyNeural',
  'emily': 'en-IE-EmilyNeural',
  'en-in-neerjaneural': 'en-IN-NeerjaNeural',
  'neerja': 'en-IN-NeerjaNeural',
  'en-in-prabhatneural': 'en-IN-PrabhatNeural',
  'prabhat': 'en-IN-PrabhatNeural',
  'es-es-elviraneural': 'es-ES-ElviraNeural',
  'elvira': 'es-ES-ElviraNeural',
  'es-mx-dalianeural': 'es-MX-DaliaNeural',
  'dalia': 'es-MX-DaliaNeural',
  'fr-fr-deniseneural': 'fr-FR-DeniseNeural',
  'denise': 'fr-FR-DeniseNeural',
  'fr-fr-henrineural': 'fr-FR-HenriNeural',
  'henri': 'fr-FR-HenriNeural',
  'de-de-katjaneural': 'de-DE-KatjaNeural',
  'katja': 'de-DE-KatjaNeural',
  'de-de-killianneural': 'de-DE-KillianNeural',
  'killian': 'de-DE-KillianNeural',
  'it-it-elsaneural': 'it-IT-ElsaNeural',
  'elsa': 'it-IT-ElsaNeural',
  'ja-jp-nanamineural': 'ja-JP-NanamiNeural',
  'nanami': 'ja-JP-NanamiNeural',
  'zh-cn-xiaoxiaoneural': 'zh-CN-XiaoxiaoNeural',
  'xiaoxiao': 'zh-CN-XiaoxiaoNeural',
  // Piper fast checkpoint mappings to natural neural voices
  'en_us-lessac-medium': 'en-US-GuyNeural',
  'lessac': 'en-US-GuyNeural',
  'en_us-amy-medium': 'en-US-JennyNeural',
  'amy': 'en-US-JennyNeural',
  'en_gb-alan-medium': 'en-GB-RyanNeural',
  'alan': 'en-GB-RyanNeural',
};

function resolveTtsVoice(voice) {
  if (!voice || typeof voice !== 'string') return 'en-US-JennyNeural';
  let clean = voice.trim();
  if (clean.toLowerCase().startsWith('set ')) clean = clean.substring(4).trim();
  if (clean.toLowerCase().startsWith('to ')) clean = clean.substring(3).trim();
  clean = clean.replace(/^[.\s]+|[.\s]+$/g, '');
  if (!clean || clean.toLowerCase() === 'set') return 'en-US-JennyNeural';

  const low = clean.toLowerCase();
  if (CANONICAL_EDGE_VOICES[low]) {
    return CANONICAL_EDGE_VOICES[low];
  }

  // Exact or partial match in canonical dictionary
  for (const [key, canonical] of Object.entries(CANONICAL_EDGE_VOICES)) {
    if (low === key || (key.length > 3 && (low.includes(key) || key.includes(low)))) {
      return canonical;
    }
  }

  // Standard Edge TTS format (e.g. en-US-JennyNeural)
  if (clean.includes('-')) {
    return normalizeEdgeVoiceName(clean);
  }

  return 'en-US-JennyNeural';
}

function normalizeEdgeVoiceName(voice) {
  if (!voice) return 'en-US-JennyNeural';
  
  // Format: language-region-NameNeural
  const parts = voice.split('-');
  if (parts.length < 3) {
    return voice; // Can't easily parse
  }
  
  const lang = parts[0].toLowerCase();
  const region = parts[1].toUpperCase();
  
  // Capitalize the name part and ensure it ends with "Neural"
  let name = parts.slice(2).join('-');
  if (name.toLowerCase().endsWith('neural')) {
    name = name.slice(0, -6);
  }
  
  if (name.length > 0) {
    name = name.charAt(0).toUpperCase() + name.slice(1).toLowerCase();
  }
  
  return `${lang}-${region}-${name}Neural`;
}

app.post('/api/upload', (req, res) => {
  try {
    const { name, type, mimeType, data } = req.body;
    if (!name || !data) {
      return res.status(400).json({ error: 'Missing file name or data.' });
    }

    // Path traversal check
    if (name.includes('..') || name.includes('/') || name.includes('\\')) {
      return res.status(400).json({ error: 'Security Violation: Path traversal characters in filename.' });
    }

    const uploadDir = path.resolve(__dirname, 'uploads');
    if (!fs.existsSync(uploadDir)) {
      fs.mkdirSync(uploadDir, { recursive: true, mode: 0o755 });
    }

    const safeName = name.replace(/[^a-zA-Z0-9.\-_]/g, '_');
    let filePath = path.resolve(uploadDir, safeName);

    // Verify resolved path is strictly inside uploadDir
    if (!filePath.startsWith(uploadDir)) {
      return res.status(403).json({ error: 'Permission Denied: Target path escapes managed upload workspace.' });
    }

    const buffer = Buffer.from(data, 'base64');
    if (buffer.length > 100 * 1024 * 1024) {
      return res.status(400).json({ error: 'File size exceeds the 100MB upload limit.' });
    }

    // Handle collision if a file with the same name already exists
    if (fs.existsSync(filePath)) {
      const ext = path.extname(safeName);
      const stem = path.basename(safeName, ext);
      const hash = crypto.createHash('md5').update(buffer).digest('hex').slice(0, 6);
      let uniqueSafeName = `${stem}_${hash}${ext}`;
      filePath = path.resolve(uploadDir, uniqueSafeName);
      if (fs.existsSync(filePath)) {
        uniqueSafeName = `${stem}_${hash}_${Date.now()}_${Math.floor(Math.random()*1000)}${ext}`;
        filePath = path.resolve(uploadDir, uniqueSafeName);
      }
    }

    fs.writeFileSync(filePath, buffer);
    console.log(`[Upload Pipeline] File saved securely: ${filePath} (${buffer.length} bytes)`);

    return res.json({
      success: true,
      path: filePath,
      name: name,
      safeName: path.basename(filePath),
      size: buffer.length,
      mimeType: mimeType || 'application/octet-stream',
      type: type || 'file',
      uploadId: `up_${Date.now()}_${Math.random().toString(36).substr(2, 6)}`
    });
  } catch (err) {
    console.error('[Upload Error]', err);
    return res.status(500).json({ error: err.message });
  }
});

// ---- Server-side speech-to-text (Dec 16, 2026) ----
// POST /api/stt: the chat mic button's fallback for browsers with no
// Web Speech API (Safari, Firefox, older phones). The browser records
// with MediaRecorder and POSTs base64 audio; this runs the one-shot
// tools/stt_transcribe.py (local faster-whisper, same engine Whisper
// Mode uses) and returns {"text": "..."} for the input box.
// Transcriptions run one at a time (a simple queue) so the model load
// never thrashes the machine, and each run has a 2-minute timeout.
// This sits under /api, so requireLocalToken and the rate limiter
// apply exactly as they do to every other endpoint.
const STT_SCRIPT = path.join(__dirname, 'tools', 'stt_transcribe.py');
let sttQueue = Promise.resolve();

function runSttOnce(audioPath) {
  return new Promise((resolve, reject) => {
    const argv = buildSttCommand(resolvePythonInterpreter(), STT_SCRIPT, audioPath);
    const child = spawn(argv[0], argv.slice(1), { cwd: __dirname, windowsHide: true });
    let stdout = '';
    let stderr = '';
    const timer = setTimeout(() => {
      try {
        child.kill();
      } catch {}
      reject(new Error('Transcription took too long. Try a shorter recording.'));
    }, STT_TIMEOUT_MS);
    child.stdout?.on('data', (d) => {
      stdout += d.toString();
    });
    child.stderr?.on('data', (d) => {
      stderr += d.toString();
    });
    child.on('error', (err) => {
      clearTimeout(timer);
      reject(new Error(`Could not start the speech service (${err.message}).`));
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      if (code !== 0) {
        const detail = stderr.trim().split('\n').pop() || '';
        reject(
          new Error(
            detail ? `Speech service failed: ${detail}` : 'Speech service failed. Try again.',
          ),
        );
        return;
      }
      try {
        resolve(parseSttOutput(stdout));
      } catch (err) {
        reject(err);
      }
    });
  });
}

app.post('/api/stt', (req, res) => {
  const check = validateSttBody(req.body);
  if (!check.ok) {
    return res.status(400).json({ success: false, error: check.error });
  }
  let tmpDir = null;
  const job = async () => {
    tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'lumin-stt-'));
    const audioPath = path.join(tmpDir, 'audio' + sttExtensionForMime(check.mimeType));
    fs.writeFileSync(audioPath, Buffer.from(check.data, 'base64'));
    return runSttOnce(audioPath);
  };
  sttQueue = sttQueue
    .then(job)
    .then((text) => {
      if (!res.headersSent) res.json({ success: true, text });
    })
    .catch((err) => {
      if (!res.headersSent) {
        res.status(500).json({ success: false, error: err?.message || 'Transcription failed. Try again.' });
      }
    })
    .finally(() => {
      if (tmpDir) {
        try {
          fs.rmSync(tmpDir, { recursive: true, force: true });
        } catch {}
      }
    });
});

app.post('/api/upload-batch', (req, res) => {
  try {
    const { files } = req.body;
    if (!Array.isArray(files) || files.length === 0) {
      return res.status(400).json({ error: 'Batch upload requires a non-empty array of files.' });
    }

    const uploadDir = path.resolve(__dirname, 'uploads');
    if (!fs.existsSync(uploadDir)) {
      fs.mkdirSync(uploadDir, { recursive: true, mode: 0o755 });
    }

    const results = [];
    for (const f of files) {
      const { name, type, mimeType, data } = f;
      if (!name || !data) continue;

      if (name.includes('..') || name.includes('/') || name.includes('\\')) {
        results.push({ name, success: false, error: 'Path traversal character prohibited' });
        continue;
      }

      const safeName = name.replace(/[^a-zA-Z0-9.\-_]/g, '_');
      let filePath = path.resolve(uploadDir, safeName);

      if (!filePath.startsWith(uploadDir)) {
        results.push({ name, success: false, error: 'Target path escapes managed workspace' });
        continue;
      }

      const buffer = Buffer.from(data, 'base64');
      if (buffer.length > 100 * 1024 * 1024) {
        results.push({ name, success: false, error: 'Exceeds the 100MB upload limit' });
        continue;
      }

      if (fs.existsSync(filePath)) {
        const ext = path.extname(safeName);
        const stem = path.basename(safeName, ext);
        const hash = crypto.createHash('md5').update(buffer).digest('hex').slice(0, 6);
        let uniqueSafeName = `${stem}_${hash}${ext}`;
        filePath = path.resolve(uploadDir, uniqueSafeName);
        if (fs.existsSync(filePath)) {
          uniqueSafeName = `${stem}_${hash}_${Date.now()}_${Math.floor(Math.random()*1000)}${ext}`;
          filePath = path.resolve(uploadDir, uniqueSafeName);
        }
      }

      fs.writeFileSync(filePath, buffer);
      results.push({
        success: true,
        path: filePath,
        name: name,
        safeName: path.basename(filePath),
        size: buffer.length,
        mimeType: mimeType || 'application/octet-stream',
        type: type || 'file',
        uploadId: `up_${Date.now()}_${Math.random().toString(36).substr(2, 6)}`
      });
    }

    console.log(`[Upload Pipeline] Batch uploaded ${results.length} files to ${uploadDir}`);
    return res.json({ success: true, files: results });
  } catch (err) {
    console.error('[Batch Upload Error]', err);
    return res.status(500).json({ error: err.message });
  }
});

app.post('/api/uploads/cleanup', (req, res) => {
  try {
    const { maxAgeHours = 24, force = false } = req.body || {};
    const uploadDir = path.resolve(__dirname, 'uploads');
    if (!fs.existsSync(uploadDir)) {
      return res.json({ success: true, removed: 0, freedBytes: 0 });
    }

    const now = Date.now();
    const maxAgeMs = maxAgeHours * 3600 * 1000;
    let removed = 0;
    let freedBytes = 0;

    const files = fs.readdirSync(uploadDir);
    for (const file of files) {
      if (file.startsWith('.')) continue;
      const filePath = path.join(uploadDir, file);
      try {
        const stat = fs.statSync(filePath);
        if (stat.isFile()) {
          const age = now - stat.mtimeMs;
          if (force || age > maxAgeMs) {
            freedBytes += stat.size;
            fs.unlinkSync(filePath);
            removed++;
          }
        }
      } catch (e) {}
    }

    console.log(`[Upload Pipeline] Workspace cleanup complete. Removed ${removed} files (${(freedBytes / (1024 * 1024)).toFixed(2)} MB freed).`);
    return res.json({ success: true, removed, freedBytes });
  } catch (err) {
    console.error('[Upload Cleanup Error]', err);
    return res.status(500).json({ error: err.message });
  }
});

function sanitizeTextForTTS(text) {
  if (!text) return '';

  let clean = String(text);

  // 1. Remove <thought>...</thought> tags and XML/HTML tags
  clean = clean.replace(/<thought>[\s\S]*?(?:<\/thought>|$)/gi, '');
  clean = clean.replace(/<[^>]+>/g, ' ');

  // 2. Handle fenced code blocks: remove or replace with readable text
  clean = clean.replace(/```[\s\S]*?```/g, (match) => {
    const lines = match.split('\n').filter(l => l.trim() && !l.trim().startsWith('```'));
    if (lines.length > 3 || match.length > 150) {
      return ' Code snippet omitted. ';
    }
    return ' ' + lines.join('. ') + '. ';
  });

  // 3. Remove inline code backticks: `code` -> code
  clean = clean.replace(/`([^`]+)`/g, '$1');

  // 4. Convert markdown links: [text](url) -> text
  clean = clean.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1');

  // 5. Remove standalone URLs (http://..., https://...)
  clean = clean.replace(/https?:\/\/\S+/gi, '');

  // 6. Remove Markdown headings: # Heading, ## Heading -> Heading.
  clean = clean.replace(/^[ \t]*#{1,6}[ \t]+(.*)$/gm, '$1.');

  // 7. Remove horizontal rules: ---, ***, ___
  clean = clean.replace(/^[ \t]*[-*_]{3,}[ \t]*$/gm, '');

  // 8. Remove blockquotes prefix: > quote -> quote
  clean = clean.replace(/^[ \t]*>[ \t]*/gm, '');

  // 9. Remove Markdown tables formatting: | col | col |
  clean = clean.replace(/^[ \t]*\|.*?\|[ \t]*$/gm, (match) => {
    if (match.includes('---')) return '';
    const cells = match.split('|').map(c => c.trim()).filter(Boolean);
    return cells.length > 0 ? cells.join(', ') + '.' : '';
  });

  // 10. Clean up bullet points & numbered lists at start of lines
  clean = clean.replace(/^[ \t]*[*+\-•][ \t]+/gm, '');
  clean = clean.replace(/^[ \t]*(\d+)\.[ \t]+/gm, '$1, ');

  // 11. Remove bold, italic, strikethrough markers: **text**, *text*, __text__, _text_, ~~text~~
  clean = clean.replace(/\~\~([^\~]+)\~\~/g, '$1');
  clean = clean.replace(/\*\*([^*]+)\*\*/g, '$1');
  clean = clean.replace(/\*([^*]+)\*/g, '$1');
  clean = clean.replace(/__([^_]+)__/g, '$1');
  clean = clean.replace(/_([^_]+)_/g, '$1');

  // 12. Replace arrows and symbols with readable text
  clean = clean.replace(/->|=>/g, ' to ');
  clean = clean.replace(/<-|<=/g, ' from ');
  clean = clean.replace(/&/g, ' and ');

  // 13. Strip remaining raw markdown/formatting symbol characters (# * _ ~ ` | \ ^ < > { } [ ])
  clean = clean.replace(/[#*_~`|\\^<>{}\[\]]/g, ' ');

  // 14. Remove emojis and non-ASCII unicode symbols that Edge-TTS mispronounces
  clean = clean.replace(/[\u{1F300}-\u{1F9FF}]|[\u{2600}-\u{26FF}]|[\u{2700}-\u{27BF}]/gu, '');

  // 15. Normalize spaces, newlines, and punctuation
  clean = clean.replace(/[ \t]+/g, ' ');
  clean = clean.replace(/(\s*[\r\n]\s*)+/g, '. ');
  clean = clean.replace(/\.{2,}/g, '.');
  clean = clean.replace(/\s+([.,!?])/g, '$1');

  return clean.trim();
}

async function synthesizeWithMsEdgeTTS(cleanText, voiceName) {
  const tts = new MsEdgeTTS();
  try {
    await tts.setMetadata(voiceName, OUTPUT_FORMAT.AUDIO_24KHZ_48KBITRATE_MONO_MP3);
    const { audioStream } = tts.toStream(cleanText);

    return await new Promise((resolve, reject) => {
      const chunks = [];
      const timeout = setTimeout(() => {
        try { tts.close(); } catch (e) {}
        reject(new Error(`Edge TTS generation timed out after 15 seconds for voice ${voiceName}`));
      }, 15000);

      audioStream.on('data', (chunk) => chunks.push(chunk));
      audioStream.on('end', () => {
        clearTimeout(timeout);
        try { tts.close(); } catch (e) {}
        const buffer = Buffer.concat(chunks);
        if (buffer.length > 0) {
          resolve(buffer);
        } else {
          reject(new Error('Edge TTS returned empty audio buffer'));
        }
      });
      audioStream.on('error', (err) => {
        clearTimeout(timeout);
        try { tts.close(); } catch (e) {}
        reject(err);
      });
    });
  } catch (err) {
    try { tts.close(); } catch (e) {}
    throw err;
  }
}

async function generateEdgeTTSAudio(cleanText, voiceName) {
  const targetVoice = resolveTtsVoice(voiceName);

  // 1. Primary engine: Pure Node.js WebSocket Edge TTS with target voice
  try {
    return await synthesizeWithMsEdgeTTS(cleanText, targetVoice);
  } catch (primaryErr) {
    const is403 = primaryErr?.message?.includes('403') || primaryErr?.message?.includes('Sec-MS-GEC');
    if (is403) {
      logger.warn('[Edge TTS] Microsoft Edge neural TTS is currently blocked (403 / Sec-MS-GEC). Checking fallback...');
    } else {
      logger.warn(`[Edge TTS] Node WebSocket engine failed for "${targetVoice}" (${primaryErr.message}).`);
    }

    // 2. Resilient fallback: Try default JennyNeural if target was a different voice
    if (targetVoice !== 'en-US-JennyNeural') {
      try {
        logger.info('[Edge TTS] Attempting resilient fallback to standard en-US-JennyNeural...');
        return await synthesizeWithMsEdgeTTS(cleanText, 'en-US-JennyNeural');
      } catch (fallbackErr) {
        logger.warn(`[Edge TTS] Fallback to JennyNeural failed (${fallbackErr.message}). Checking CLI fallback...`);
      }
    }
    
    // 3. Secondary fallback: edge-tts CLI tool (if installed on local machine)
    const tempFile = path.join(__dirname, `tts_temp_${Date.now()}_${Math.floor(Math.random() * 1000)}.mp3`);
    try {
      await new Promise((resolve, reject) => {
        const child = spawn('edge-tts', [
          '--voice', targetVoice,
          '--text', cleanText,
          '--write-media', tempFile
        ]);
        let stderr = '';
        child.stderr?.on('data', (data) => { stderr += data.toString(); });
        child.on('close', (code) => {
          if (code === 0) resolve();
          else reject(new Error(`edge-tts CLI exited with code ${code}: ${stderr}`));
        });
        child.on('error', (err) => {
          reject(err);
        });
      });

      if (fs.existsSync(tempFile) && fs.statSync(tempFile).size > 0) {
        const audioBuffer = fs.readFileSync(tempFile);
        return audioBuffer;
      }
      throw new Error('edge-tts CLI output file was empty');
    } finally {
      if (fs.existsSync(tempFile)) {
        try { fs.unlinkSync(tempFile); } catch (e) {}
      }
    }
  }
}

// TTS defaults (Dec 27, 2026): these MUST match the Python agent's
// own defaults (audio/local_tts.py reads tts_engine with default
// "auto" and tts_allow_cloud_fallback with default True when the
// keys are absent). The shipped example config used to claim the
// opposite for the fallback; the code's real behavior is the truth
// every default here follows.
const TTS_DEFAULT_ENGINE = 'auto';
// Local-first default (Dec 27, 2026 re-audit V2): cloud speech is
// an opt-in fallback. When agent_config.json doesn't state the key,
// the cloud voice is OFF — matching the Python engine's default.
const TTS_DEFAULT_ALLOW_CLOUD_FALLBACK = false;

app.post('/api/tts', async (req, res) => {
  const { text } = req.body;
  if (!text) {
    return res.status(400).send('Text is required');
  }

  // Preprocess text using intelligent markdown and formatting sanitizer
  const cleanText = sanitizeTextForTTS(text);
  if (!cleanText) {
    return res.status(400).send('No speakable text remaining after sanitization');
  }

  // This endpoint IS a Microsoft Edge cloud voice — there is no local
  // Piper behind it, whatever name the picker used. The engine header
  // states that on every response so no client has to guess.
  res.set('X-Lumin-Tts-Engine', 'microsoft-edge-cloud');

  // Resolve voice name + engine settings from a FRESH config read.
  let voiceName = 'en-US-JennyNeural';
  let cfg = {};
  try {
    cfg = readAgentConfigFresh();
    if (cfg.tts_voice) {
      voiceName = cfg.tts_voice;
    }
  } catch (err) {
    console.error('Error reading agent_config.json:', err);
  }

  // Offline Mode gate (Dec 27, 2026 re-audit V1): this endpoint is a
  // cloud call. Offline Mode means no network egress — refuse
  // plainly instead of silently phoning Microsoft.
  if (cfg.offline_mode === true) {
    return res.status(400).send('Offline Mode is on, so the cloud web voice will not speak. Turn Offline Mode off, or use a local voice in the terminal app.');
  }

  // Engine gate (V1): when the user picked the LOCAL Piper engine,
  // this Microsoft cloud endpoint must never silently speak in
  // Piper's place — local speech or an honest error.
  const engineNorm = String(cfg.tts_engine || 'auto').toLowerCase().trim();
  if (['local_piper', 'piper', 'piper local'].includes(engineNorm)) {
    return res.status(400).send('The local Piper voice is picked in settings, so the Microsoft cloud web voice will not speak here. The terminal app speaks with Piper on this computer; in the web app, pick a cloud voice or the Auto engine to use the web voice.');
  }

  // Honor the cloud-fallback setting that exists (Dec 27, 2026): the
  // user turned cloud voice fallback OFF, so this cloud endpoint
  // must not speak. Refusing makes the client fall back to the
  // browser's built-in voice instead of silently using the cloud.
  const allowCloudFallback = cfg.tts_allow_cloud_fallback !== undefined
    ? cfg.tts_allow_cloud_fallback === true
    : TTS_DEFAULT_ALLOW_CLOUD_FALLBACK;
  if (!allowCloudFallback) {
    return res.status(400).send('Cloud voice is off in settings (tts_allow_cloud_fallback is false), so the web voice will not speak. The browser voice is used instead.');
  }

  const reqVoice = req.body.voice;
  if (reqVoice && typeof reqVoice === 'string') {
    voiceName = reqVoice;
  }

  const resolvedVoice = resolveTtsVoice(voiceName);

  try {
    console.log(`[Edge TTS] Generating speech using edge-tts (${resolvedVoice}) for text: "${cleanText.substring(0, 40)}..."`);
    const audioBuffer = await generateEdgeTTSAudio(cleanText, resolvedVoice);
    res.set('Content-Type', 'audio/mpeg');
    res.send(audioBuffer);
  } catch (error) {
    console.warn('[Edge TTS Server Info]:', error.message || error);
    // Graceful fallback: return 400 so client falls back to browser-native SpeechSynthesis without breaking UI
    res.status(400).send('Edge TTS generation unavailable');
  }
});

// Global Express API Error Handler Middleware
app.use((err, req, res, next) => {
  logger.error('Unhandled API Error:', err);
  if (res.headersSent) {
    return next(err);
  }
  res.status(err.status || 500).json({
    error: err.message || 'Internal Server Error',
    code: err.code || 'INTERNAL_ERROR',
  });
});

// Serve frontend based on environment
if (isProd) {
  // Production static server
  const distPath = path.join(__dirname, 'dist');
  if (fs.existsSync(path.join(distPath, 'index.html'))) {
    app.use(express.static(distPath));
    app.get(/(.*)/, (req, res) => {
      res.sendFile(path.join(distPath, 'index.html'));
    });
  } else {
    logger.warn(`Production dist/index.html not found at ${distPath}. Falling back to dynamic Vite dev server.`);
    const { createServer: createViteServer } = await import('vite');
    viteDevServer = await createViteServer({
      server: {
        middlewareMode: true,
        hmr: process.env.DISABLE_HMR === 'true' ? false : { server },
      },
      appType: 'spa',
    });
    app.use(viteDevServer.middlewares);
  }
} else {
  // Development mode: integration with Vite
  const { createServer: createViteServer } = await import('vite');
  viteDevServer = await createViteServer({
    server: {
      middlewareMode: true,
      hmr: process.env.DISABLE_HMR === 'true' ? false : { server },
    },
    appType: 'spa',
  });
  app.use(viteDevServer.middlewares);
}

// Clean up child process and exit gracefully
function cleanupAndExit(signal) {
  console.log(`[Server] Received signal ${signal}. Initiating stack shutdown...`);
  shutdownDesktopStack(signal);
}

process.on('SIGINT', () => cleanupAndExit('SIGINT'));
process.on('SIGTERM', () => cleanupAndExit('SIGTERM'));
process.on('SIGHUP', () => cleanupAndExit('SIGHUP'));

process.on('uncaughtException', (err) => {
  console.error('[Server] Uncaught Exception:', err);
  if (!shouldKeepServerAlive()) {
    cleanupAndExit('uncaughtException');
  }
});

process.on('unhandledRejection', (reason, promise) => {
  console.error('[Server] Unhandled Rejection at:', promise, 'reason:', reason);
});

process.on('exit', () => {
  if (agentProcess) {
    try {
      agentProcess.kill('SIGKILL');
    } catch (e) {}
  }
});

let serverListening = false;
server.on('error', (err) => {
  // During the one-click-toggle handover the new process retries the
  // bind while the old one is still shutting down — EADDRINUSE before
  // the first successful listen is handled by the retry loop below,
  // not logged as a server error.
  if (err.code === 'EADDRINUSE' && !serverListening) return;
  if (err.code === 'EADDRINUSE') {
    console.error(`[Server] Port ${PORT} is already in use.`);
  } else {
    console.error('[Server] Server error:', err);
  }
});

// Start the server — loopback only. There is no bind-all option:
// remote access was removed Dec 16, 2026, so this server only ever
// answers on this computer. The local token (see requireLocalToken
// above) is the defense-in-depth layer for the loopback API.
const BIND_HOST = '127.0.0.1';

// Retries the bind when the port is still held — a previous server
// instance may still be shutting down, so the first attempts
// legitimately hit EADDRINUSE. Retries every 500ms for up to ~20s,
// then fails loudly instead of hanging.
function listenWithRetry(attempt = 1) {
  const onListenError = (err) => {
    if (err && err.code === 'EADDRINUSE' && attempt < 40) {
      if (attempt === 1) {
        console.log(`[Server] Port ${PORT} is busy (the old server is still shutting down) — retrying…`);
      }
      setTimeout(() => listenWithRetry(attempt + 1), 500);
      return;
    }
    console.error('[Server] Server error:', err);
    process.exit(1);
  };
  server.once('error', onListenError);
  server.listen(PORT, BIND_HOST, () => {
    serverListening = true;
    // Bound successfully: drop the startup retry handler so a later
    // runtime error goes to the persistent handler above instead of
    // exiting the process.
    server.removeListener('error', onListenError);
  console.log(`=======================================================`);
  console.log(`  Audio Visualizer Full-Stack Server running on port ${PORT}`);
  console.log(`  Listening on: ${BIND_HOST}:${PORT}`);
  console.log(`  Mode: ${isProd ? 'Production' : 'Development'}`);
  console.log(`  Open on this computer: http://localhost:${PORT}`);
  console.log(`  Localhost only — remote access is not available.`);
  console.log(`=======================================================`);
  });
}

listenWithRetry();
