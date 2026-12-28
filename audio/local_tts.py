"""
Local-First Single-Controller TTS Engine for LUMIN AI Agent.
Enforces strict single-engine speech playback lock, cancellation, queue management,
duplicate speech prevention, engine availability checks, and offline fallback.
"""

import json
import os
import sys
import logging
import asyncio
import tempfile
import subprocess
import threading
import time
import shutil
import hashlib
import socket
import urllib.request
import re
from typing import Optional, Dict, Any, List
from core.diagnostics import get_logger

logger = get_logger("audio.tts")

def sanitize_text_for_tts(text: str) -> str:
    """
    Intelligently sanitizes text before speech synthesis by stripping Markdown formatting,
    code blocks, HTML tags, links, emojis, and unwanted formatting symbols.
    Ensures spoken output reads cleanly, naturally, and conversationally without announcing
    symbols like 'hashtag', 'asterisk', 'bullet', 'backtick', or URLs.
    """
    if not text:
        return ""

    clean = str(text)

    # 1. Remove <thought>...</thought> tags and XML/HTML tags
    clean = re.sub(r'<thought>[\s\S]*?(?:</thought>|$)', '', clean, flags=re.IGNORECASE)
    clean = re.sub(r'<[^>]+>', ' ', clean)

    # 2. Handle fenced code blocks (```code```)
    def _replace_code_block(match):
        content = match.group(0)
        lines = [l.strip() for l in content.splitlines() if l.strip() and not l.strip().startswith('```')]
        if len(lines) > 3 or len(content) > 150:
            return " Code snippet omitted. "
        return " " + ". ".join(lines) + ". "

    clean = re.sub(r'```[\s\S]*?```', _replace_code_block, clean)

    # 3. Remove inline code backticks: `code` -> code
    clean = re.sub(r'`([^`]+)`', r'\1', clean)

    # 4. Convert markdown links: [text](url) -> text
    clean = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', clean)

    # 5. Remove standalone URLs (http://..., https://...)
    clean = re.sub(r'https?://\S+', '', clean, flags=re.IGNORECASE)

    # 6. Remove Markdown headings: # Heading, ## Heading -> Heading.
    clean = re.sub(r'^[ \t]*#{1,6}[ \t]+(.*)$', r'\1.', clean, flags=re.MULTILINE)

    # 7. Remove horizontal rules: ---, ***, ___
    clean = re.sub(r'^[ \t]*[-*_]{3,}[ \t]*$', '', clean, flags=re.MULTILINE)

    # 8. Remove blockquotes prefix: > quote -> quote
    clean = re.sub(r'^[ \t]*>[ \t]*', '', clean, flags=re.MULTILINE)

    # 9. Remove Markdown tables formatting: | col | col |
    def _replace_table_line(match):
        line = match.group(0)
        if '---' in line:
            return ''
        cells = [c.strip() for c in line.split('|') if c.strip()]
        return ", ".join(cells) + "." if cells else ''

    clean = re.sub(r'^[ \t]*\|.*?\|[ \t]*$', _replace_table_line, clean, flags=re.MULTILINE)

    # 10. Clean up bullet points & numbered lists
    clean = re.sub(r'^[ \t]*[*+\-•][ \t]+', '', clean, flags=re.MULTILINE)
    clean = re.sub(r'^[ \t]*(\d+)\.[ \t]+', r'\1, ', clean, flags=re.MULTILINE)

    # 11. Remove bold, italic, strikethrough markers: **text**, *text*, __text__, _text_, ~~text~~
    clean = re.sub(r'\~\~([^\~]+)\~\~', r'\1', clean)
    clean = re.sub(r'\*\*([^*]+)\*\*', r'\1', clean)
    clean = re.sub(r'\*([^*]+)\*', r'\1', clean)
    clean = re.sub(r'__([^_]+)__', r'\1', clean)
    clean = re.sub(r'_([^_]+)_', r'\1', clean)

    # 12. Replace symbols and arrows with readable words
    clean = re.sub(r'->|=>', ' to ', clean)
    clean = re.sub(r'<-|<=', ' from ', clean)
    clean = re.sub(r'&', ' and ', clean)

    # 13. Strip remaining raw formatting / markdown characters (# * _ ~ ` | \ ^ < > { } [ ])
    clean = re.sub(r'[#*_~`|\\^<>{}\[\]]', ' ', clean)

    # 14. Remove emojis / non-ASCII unicode symbols that TTS mispronounces
    clean = re.sub(r'[\U0001F300-\U0001F9FF\u2600-\u26FF\u2700-\u27BF]', '', clean)

    # 15. Normalize spaces, newlines, and punctuation
    clean = re.sub(r'[ \t]+', ' ', clean)
    clean = re.sub(r'(\s*[\r\n]\s*)+', '. ', clean)
    clean = re.sub(r'\.{2,}', '.', clean)
    clean = re.sub(r'\s+([.,!?])', r'\1', clean)

    return clean.strip()

class LocalTTSEngine:
    """Primary single-controller TTS engine manager."""

    def __init__(self, config: Optional[Dict[str, Any]] = None, tts_cache: Any = None):
        self.config = config or {}
        self.tts_cache = tts_cache
        self.engine_type = self.config.get("tts_engine", "auto") or "auto"
        self.voice = self.config.get("tts_voice", "en_US-lessac-medium")
        # Local-first by default (Dec 27, 2026 re-audit V2): cloud
        # speech is an OPT-IN fallback. The code default used to be
        # True — cloud allowed unless the user found the setting —
        # and the example config was flipped to match the code
        # instead of the other way around. Default is now False
        # everywhere: config example, this engine, the agent's
        # refresh, and the web server's /api/tts default.
        self.allow_cloud = self.config.get("tts_allow_cloud_fallback", False)
        self.auto_fallback = self.config.get("tts_auto_fallback", True)
        self.piper_path = self.config.get("piper_path", "piper")

        # Concurrency, state locking & process tracking
        self._playback_lock = threading.RLock()
        self._process_lock = threading.Lock()
        self._active_processes = set()
        self._is_playing = False
        self._cancelled = False

        # Duplicate detection tracking
        self._last_spoken_hash = None
        self._last_spoken_time = 0.0

        # Caller-visible speech status (Dec 27, 2026 deep audit): a
        # failed speak_text used to be debug-log only, so the shipped
        # config could make terminal speech silently dead. Every
        # speak_text call now records WHY here — see
        # get_last_speech_status() — in a form the caller can show
        # the user.
        self.last_failure_reason: Optional[str] = None
        self._last_speech_status: Dict[str, Any] = {
            "spoken": False,
            "engine": None,
            "reason": "No speech attempted yet.",
        }
        self._last_engine_error: Optional[str] = None

    # -- offline mode -----------------------------------------------------

    def _offline_mode_enabled(self) -> bool:
        """True when Offline Mode is on, re-read from agent_config.json
        at call time (the way the agent resolves it) in addition to
        the constructor config snapshot. Offline means NO network
        egress from the TTS path at all: no Edge-TTS synthesis and no
        connectivity probe."""
        if isinstance(self.config, dict) and self.config.get("offline_mode"):
            return True
        if getattr(self, "offline_mode", False):
            return True
        candidates = []
        cfg_path = self.config.get("config_path") if isinstance(self.config, dict) else None
        if cfg_path:
            candidates.append(cfg_path)
        candidates.append(os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "agent_config.json",
        ))
        candidates.append(os.path.join(os.getcwd(), "agent_config.json"))
        seen = set()
        for path in candidates:
            if path in seen:
                continue
            seen.add(path)
            try:
                if os.path.exists(path):
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict):
                        return bool(data.get("offline_mode", False))
            except Exception:
                continue
        return False

    def _set_speech_status(self, spoken: bool, engine: Optional[str], reason: str):
        """Records the outcome of the latest speak_text call where the
        caller can read it (attribute + get_last_speech_status())."""
        self._last_speech_status = {
            "spoken": bool(spoken),
            "engine": engine,
            "reason": reason,
        }
        self.last_failure_reason = None if spoken else reason

    def get_last_speech_status(self) -> Dict[str, Any]:
        """The last speak_text outcome: {"spoken", "engine", "reason"}.

        On failure, ``reason`` is a plain user-showable sentence
        naming why Lumin could not speak — never log-only."""
        return dict(self._last_speech_status)

    def check_internet_connection(self) -> bool:
        """Fast connectivity check to verify if cloud APIs (Edge-TTS) are reachable.

        Gated on Offline Mode (Dec 27, 2026 deep audit C8): the probe
        itself is network egress, so offline it answers False without
        touching the network."""
        if self._offline_mode_enabled():
            return False
        # Method 1: Fast socket connect to primary DNS servers (1.1.1.1, 8.8.8.8)
        for host in ("1.1.1.1", "8.8.8.8"):
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(1.0)
                s.connect((host, 53))
                s.close()
                return True
            except Exception:
                pass

        # Method 2: HTTP check fallback
        try:
            req = urllib.request.Request("https://www.google.com", headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=1.0) as response:
                if response.status == 200:
                    return True
        except Exception:
            pass

        return False

    def is_engine_available(self, engine: str) -> bool:
        """Verifies binary, library, or network availability for a given engine."""
        eng = engine.lower().strip()
        if eng in ("edge_tts", "cloud", "edge"):
            if self._offline_mode_enabled():
                # Edge-TTS is Microsoft's cloud — never available
                # under Offline Mode (deep audit C8).
                return False
            try:
                import edge_tts  # type: ignore # noqa: F401
                has_pkg = True
            except ImportError:
                has_pkg = shutil.which("edge-tts") is not None
            return has_pkg and self.check_internet_connection()

        if eng in ("local_piper", "piper"):
            piper_bin = shutil.which(self.piper_path) or (os.path.exists(self.piper_path) if os.path.isabs(self.piper_path) else None)
            return piper_bin is not None

        if eng in ("os_native", "native"):
            if sys.platform == "win32":
                return shutil.which("powershell") is not None or os.path.exists(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
            elif sys.platform == "darwin":
                return shutil.which("say") is not None
            else:
                return shutil.which("espeak") is not None or shutil.which("spd-say") is not None

        return False

    def get_candidate_engines(self) -> List[str]:
        """
        Determines ordered candidate engines according to user settings and fallback policy.

        CRITICAL RULES (Dec 16, 2026: the system-default robot voice must
        NEVER be the silent fallback — speaking in a voice the user never
        picked is exactly what happened to the user before, and it must never
        happen for chat replies):
        1. Default resolution order when tts_engine is "auto" or unset
           (local-first, Dec 27, 2026 re-audit V2):
           - local_piper (if piper binary/model available)
           - edge_tts ONLY when cloud fallback was explicitly opted
             into (tts_allow_cloud_fallback) AND internet is available
           - os_native is NOT in the chain anymore.
        2. If the user explicitly set tts_engine to local_piper -> Edge TTS
           is NEVER included in candidates.
        3. os_native (Windows SAPI / macOS say / Linux espeak) is used
           ONLY when the user explicitly chose it as tts_engine — because
           the user chose that voice. It is never a fallback for a
           configured Piper/Edge voice that failed: when the configured
           engines fail, speak_text returns False and logs
           clearly, instead of speaking in a voice the user never picked.
        """
        norm = str(self.engine_type or "auto").lower().strip()

        # Offline Mode (Dec 27, 2026 deep audit C8): Edge-TTS is a
        # Microsoft cloud service — under Offline Mode it is NEVER a
        # candidate, not even when it was explicitly picked or "auto"
        # would prefer it. Offline speech is Piper/local or silence.
        if self._offline_mode_enabled():
            if norm in ("os_native", "native", "windows native", "os native"):
                return ["os_native"]
            if norm in ("edge_tts", "cloud", "edge", "microsoft edge tts") and not self.auto_fallback:
                return []
            return ["local_piper"]

        # Local mode 1: Piper explicitly requested
        if norm in ("local_piper", "piper", "piper local"):
            return ["local_piper"]

        # Local mode 2: OS Native explicitly requested — the ONLY case
        # where the system-default voice speaks, because the user chose it.
        if norm in ("os_native", "native", "windows native", "os native"):
            return ["os_native"]

        # Cloud mode: Edge TTS explicitly requested
        if norm in ("edge_tts", "cloud", "edge", "microsoft edge tts"):
            candidates = ["edge_tts"]
            if self.auto_fallback:
                candidates.append("local_piper")
            return candidates

        # Auto mode / Unset / Default — LOCAL FIRST (V2):
        # 1. local_piper
        # 2. edge_tts, only as the explicitly opted-in cloud
        #    fallback, tried AFTER local.
        # (os_native is deliberately NOT a fallback here.)
        if self.allow_cloud and self.check_internet_connection():
            return ["local_piper", "edge_tts"]
        else:
            return ["local_piper"]

    def cancel_playback(self):
        """Cancels and immediately stops any ongoing synthesis or speech playback subprocesses."""
        self._cancelled = True
        with self._process_lock:
            for proc in list(self._active_processes):
                try:
                    proc.terminate()
                    proc.wait(timeout=0.3)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            self._active_processes.clear()
        with self._playback_lock:
            self._is_playing = False

    def _is_duplicate(self, text: str) -> bool:
        """Prevents duplicate speech requests from being executed repeatedly back-to-back."""
        text_hash = hashlib.md5(text.strip().encode("utf-8")).hexdigest()
        now = time.time()
        if text_hash == self._last_spoken_hash and (now - self._last_spoken_time) < 1.0:
            return True
        return False

    def speak_text(self, text: str, voice: Optional[str] = None, tts_cache: Any = None,
                   volume: Optional[str] = None, use_cache: bool = True) -> bool:
        """
        Synchronously speaks text using a SINGLE TTS engine per response.
        Enforces strict engine locking, queue management, cancellation, duplicate prevention,
        and priority fallback.

        ``volume`` is an edge-tts volume string such as "-50%" (quiet).
        ``use_cache`` False skips the audio cache — skipped when a cached file must not be reused.
        """
        if not text or not text.strip():
            self._set_speech_status(False, None, "Nothing to speak: the text was empty.")
            return False

        clean_text = sanitize_text_for_tts(text)
        if not clean_text:
            self._set_speech_status(False, None, "Nothing to speak: the text was only formatting or symbols.")
            return False

        # Prevent duplicate speech repetition
        if self._is_duplicate(clean_text):
            logger.info("Duplicate speech request within threshold ignored.")
            self._set_speech_status(True, None, "Duplicate speech request suppressed (already spoken).")
            return True

        # Stop any active playback prior to new speech
        self.cancel_playback()
        self._cancelled = False

        with self._playback_lock:
            self._is_playing = True
            try:
                # Update duplicate tracking
                self._last_spoken_hash = hashlib.md5(clean_text.encode("utf-8")).hexdigest()
                self._last_spoken_time = time.time()

                effective_voice = voice or self.voice or "en_US-lessac-medium"
                cache_mgr = tts_cache or self.tts_cache

                # Step 1: Check audio cache
                if use_cache and cache_mgr:
                    cached_file = cache_mgr.get_cached_audio(clean_text, voice=effective_voice)
                    if cached_file and os.path.exists(cached_file):
                        logger.info(f"TTS Cache HIT: '{clean_text[:30]}...' -> {cached_file}")
                        if self._play_audio_file(cached_file):
                            self._set_speech_status(True, "cache", "Spoke from the audio cache.")
                            return True

                # Step 2: Resolve candidate engine order
                candidates = self.get_candidate_engines()
                logger.info(f"TTS Candidate Engine Queue: {candidates}")
                offline = self._offline_mode_enabled()
                failure_reasons: List[str] = []
                if offline:
                    failure_reasons.append(
                        "Offline Mode is on, so the Edge-TTS cloud voice was not used"
                    )
                if not candidates:
                    failure_reasons.append(
                        "no speech engine is available under the current settings"
                    )

                # Step 3: Execute candidate engines sequentially until ONE succeeds
                for engine in candidates:
                    if self._cancelled:
                        logger.info("Speech playback cancelled prior to engine execution.")
                        self._set_speech_status(False, None, "Speech was cancelled before it could play.")
                        return False

                    if not self.is_engine_available(engine):
                        logger.debug(f"TTS Engine '{engine}' unavailable or offline. Skipping...")
                        if engine == "edge_tts":
                            failure_reasons.append(
                                "Edge-TTS was unavailable (not installed or no internet connection)"
                            )
                        elif engine == "local_piper":
                            failure_reasons.append(
                                "the Piper local voice is unavailable (Piper binary or voice model not found)"
                            )
                        else:
                            failure_reasons.append(f"the {engine} voice is unavailable")
                        continue

                    logger.info(f"Executing TTS Engine: '{engine}'")
                    success = False
                    self._last_engine_error = None

                    if engine == "edge_tts":
                        success = self._speak_with_edge_tts(clean_text, voice=effective_voice, cache_mgr=cache_mgr, volume=volume)
                    elif engine == "local_piper":
                        success = self._speak_with_piper(clean_text, voice=effective_voice, cache_mgr=cache_mgr)
                    elif engine == "os_native":
                        success = self._speak_with_os_native(clean_text)

                    if success:
                        # EXACTLY ONE engine executes and succeeds per response!
                        logger.info(f"TTS Speech completed successfully using engine: '{engine}'")
                        self._set_speech_status(True, engine, f"Spoke with the {engine} voice.")
                        return True
                    if self._last_engine_error:
                        failure_reasons.append(self._last_engine_error)
                    else:
                        failure_reasons.append(f"the {engine} voice failed to produce speech")

                reason = (
                    "Lumin couldn't speak: " + "; ".join(failure_reasons) + ". "
                    f"(Configured engine: {self.engine_type}, voice: {effective_voice}.) "
                    "No speech was played — the system-default robot voice is "
                    "never used as a silent fallback. Check Voice & Audio "
                    "settings: pick Edge-TTS (needs internet) or install a "
                    "Piper voice model for local speech."
                )
                logger.warning(reason)
                self._set_speech_status(False, None, reason)
                return False
            finally:
                self._is_playing = False

    def resolve_piper_model(self, voice: str) -> Optional[str]:
        """Resolve a configured voice name to a Piper .onnx model file.

        Piper's ``--model`` takes a FILE PATH, not a voice name — passing
        a name like "en-US-JennyNeural" (an Edge-TTS voice name) always
        fails, which is how the Dec 16, 2026 robot-voice bug happened:
        Piper failed silently and the code fell back to SAPI. Looks for
        ``<voice>.onnx`` in piper_voices/ (project root and working dir),
        in the user's Piper voice folder, and next to the piper binary.
        Returns None when no model file exists — the caller must NOT
        fall back to the system robot voice."""
        v = (voice or "").strip()
        if not v:
            return None
        if os.path.isfile(v):
            return v
        names = [v] if v.endswith(".onnx") else [v + ".onnx"]
        search_dirs = [
            os.path.join(os.getcwd(), "piper_voices"),
            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "piper_voices"),
            os.path.expanduser(os.path.join("~", ".local", "share", "piper")),
        ]
        piper_bin = shutil.which(self.piper_path) if self.piper_path else None
        if piper_bin:
            search_dirs.append(os.path.dirname(piper_bin))
        for d in search_dirs:
            for name in names:
                p = os.path.join(d, name)
                if os.path.isfile(p):
                    return p
        return None

    def _speak_with_edge_tts(self, text: str, voice: str, cache_mgr: Any = None,
                             volume: Optional[str] = None, store_cache: bool = True) -> bool:
        """Synthesizes speech using Microsoft Edge Neural TTS."""
        try:
            import edge_tts  # type: ignore

            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
                mp3_path = tf.name

            async def _async_edge():
                v = voice if ("-" in voice and "Neural" in voice) else "en-US-JennyNeural"
                if volume:
                    communicate = edge_tts.Communicate(text, v, volume=volume)
                else:
                    communicate = edge_tts.Communicate(text, v)
                await communicate.save(mp3_path)

            def _thread_worker():
                loop = asyncio.new_event_loop()
                try:
                    asyncio.set_event_loop(loop)
                    loop.run_until_complete(_async_edge())
                finally:
                    loop.close()

            t = threading.Thread(target=_thread_worker, daemon=True)
            t.start()
            t.join(timeout=15)

            if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 100:
                if cache_mgr and store_cache:
                    try:
                        with open(mp3_path, "rb") as f:
                            data = f.read()
                        cache_mgr.store_audio_cache(text, data, voice=voice)
                    except Exception as ce:
                        logger.debug(f"Failed storing Edge-TTS audio in cache: {ce}")

                if self._cancelled:
                    # Playback was cancelled during synthesis (the UI
                    # stop control): do not start playing audio that
                    # has already been cut off.
                    try:
                        os.remove(mp3_path)
                    except Exception:
                        pass
                    return False
                played = self._play_audio_file(mp3_path)
                try:
                    os.remove(mp3_path)
                except Exception:
                    pass
                return played
        except Exception as e:
            self._last_engine_error = f"Edge-TTS synthesis failed ({e})"
            logger.error(f"Edge-TTS synthesis failed: {e}")
        return False

    def _attenuate_wav(self, wav_path: str, scale: float) -> bool:
        """Scales a 16-bit WAV file's samples in place."""
        try:
            import wave
            import array
            with wave.open(wav_path, "rb") as wf:
                params = wf.getparams()
                frames = wf.readframes(wf.getnframes())
            samples = array.array("h")
            samples.frombytes(frames)
            if sys.byteorder == "big":
                samples.byteswap()
            for i in range(len(samples)):
                v = int(samples[i] * scale)
                samples[i] = max(-32768, min(32767, v))
            if sys.byteorder == "big":
                samples.byteswap()
            with wave.open(wav_path, "wb") as wf:
                wf.setparams(params)
                wf.writeframes(samples.tobytes())
            return True
        except Exception as e:
            logger.debug(f"Failed to attenuate WAV: {e}")
            return False


    def _speak_with_piper(self, text: str, voice: str, cache_mgr: Any = None,
                          volume_scale: float = 1.0) -> bool:
        """Synthesizes speech using local Piper ONNX binary.

        ``volume_scale`` < 1.0 attenuates the WAV before playback.

        The voice is resolved to a real .onnx model file first: Piper's
        --model takes a FILE PATH, and passing a voice name (e.g. the
        Edge-TTS name "en-US-JennyNeural") always fails. When no model
        file exists this returns False with a clear log — it never
        invokes piper with a bogus path, and the caller must not fall
        back to the system robot voice."""
        try:
            model_path = self.resolve_piper_model(voice)
            if model_path is None:
                self._last_engine_error = (
                    f"no Piper voice model file was found for '{voice}' — Piper needs "
                    "a .onnx voice file (e.g. piper_voices/en_US-lessac-medium.onnx), and "
                    "Edge-TTS voice names like en-US-JennyNeural are not Piper models"
                )
                logger.warning(
                    f"Piper voice model not found for '{voice}' — Piper needs "
                    "a .onnx voice file (e.g. piper_voices/en_US-lessac-medium.onnx). "
                    "Edge-TTS voice names like en-US-JennyNeural are not Piper "
                    "models. No Piper speech; pick Edge-TTS in Voice & Audio "
                    "settings or install a Piper voice."
                )
                return False
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                wav_path = tf.name

            cmd = [self.piper_path, "--model", model_path, "--output_file", wav_path]
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            
            with self._process_lock:
                self._active_processes.add(proc)
            try:
                proc.communicate(input=text.encode("utf-8"), timeout=12)
            finally:
                with self._process_lock:
                    self._active_processes.discard(proc)

            if os.path.exists(wav_path) and os.path.getsize(wav_path) > 100:
                if cache_mgr:
                    try:
                        with open(wav_path, "rb") as f:
                            data = f.read()
                        cache_mgr.store_audio_cache(text, data, voice=voice)
                    except Exception as ce:
                        logger.debug(f"Failed storing Piper audio in cache: {ce}")

                if volume_scale != 1.0:
                    self._attenuate_wav(wav_path, volume_scale)
                if self._cancelled:
                    # Playback was cancelled during synthesis (the UI
                    # stop control): do not start playing audio that
                    # has already been cut off.
                    try:
                        os.remove(wav_path)
                    except Exception:
                        pass
                    return False
                played = self._play_audio_file(wav_path)
                try:
                    os.remove(wav_path)
                except Exception:
                    pass
                return played
        except Exception as e:
            self._last_engine_error = f"Piper local synthesis failed ({e})"
            logger.debug(f"Piper local synthesis failed: {e}")
        return False

    def _speak_with_os_native(self, text: str, volume: Optional[int] = None) -> bool:
        """Synthesizes speech directly using OS-native TTS tools (Windows SAPI5, macOS say, Linux espeak).

        ``volume`` is a best-effort quiet level (SAPI 0-100, espeak amplitude
        0-200, macOS: rendered to a file and played back at low volume).
        """
        try:
            tmp_aiff = None
            if sys.platform == "win32":
                clean_text = text.replace('"', '""').replace("'", "''")
                vol = f"$synth.Volume = {int(volume)}; " if volume is not None else ""
                ps_script = (
                    f'Add-Type -AssemblyName System.Speech; '
                    f'$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer; '
                    f'{vol}$synth.Speak("{clean_text}")'
                )
                proc = subprocess.Popen(["powershell", "-NoProfile", "-Command", ps_script])
            elif sys.platform == "darwin":
                if volume is not None:
                    # `say` has no volume flag: render to a file, play quietly.
                    tmp_aiff = tempfile.NamedTemporaryFile(suffix=".aiff", delete=False).name
                    synth = subprocess.run(["say", "-o", tmp_aiff, text], timeout=30)
                    if synth.returncode != 0 or not os.path.exists(tmp_aiff):
                        return False
                    vol = max(0.05, min(1.0, volume / 100.0))
                    proc = subprocess.Popen(["afplay", "-v", str(vol), tmp_aiff])
                else:
                    proc = subprocess.Popen(["say", text])
            else:
                args = ["espeak"]
                if volume is not None:
                    args += ["-a", str(int(volume))]
                args.append(text)
                proc = subprocess.Popen(args)

            with self._process_lock:
                self._active_processes.add(proc)
            try:
                ret = proc.wait(timeout=30)
                return ret == 0
            finally:
                with self._process_lock:
                    self._active_processes.discard(proc)
                if tmp_aiff:
                    try:
                        os.remove(tmp_aiff)
                    except Exception:
                        pass
        except Exception as e:
            logger.debug(f"OS native TTS failed: {e}")
        return False

    def _play_audio_file(self, file_path: str) -> bool:
        """Plays an audio file (WAV/MP3) using system-native headless players with process tracking."""
        if not os.path.exists(file_path):
            return False

        try:
            played = False
            if sys.platform == "win32":
                clean_path = file_path.replace("'", "''")
                ps_cmd = (
                    f"Add-Type -AssemblyName PresentationCore; "
                    f"$player = New-Object System.Windows.Media.MediaPlayer; "
                    f"$player.Open('{clean_path}'); "
                    f"Start-Sleep -Milliseconds 200; "
                    f"$player.Play(); "
                    f"Start-Sleep -Milliseconds 200; "
                    # Long replies (a full story is minutes of audio)
                    # must play to the end: the old 45s cap cut speech
                    # off mid-answer and desynced the speaking state
                    # from the audio the room could still hear. The
                    # loop still exits the moment playback finishes.
                    f"$timeout = 900; "
                    f"while ($timeout -gt 0) {{ "
                    f"  if ($player.NaturalDuration.HasTimeSpan) {{ "
                    f"    if ($player.Position -ge $player.NaturalDuration.TimeSpan) {{ break; }} "
                    f"  }} "
                    f"  Start-Sleep -Milliseconds 150; "
                    f"  $timeout -= 0.15; "
                    f"}}; "
                    f"$player.Close();"
                )
                proc = subprocess.Popen(["powershell", "-NoProfile", "-Command", ps_cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                with self._process_lock:
                    self._active_processes.add(proc)
                try:
                    ret = proc.wait(timeout=900)
                    played = (ret == 0)
                finally:
                    with self._process_lock:
                        self._active_processes.discard(proc)

            elif sys.platform == "darwin":
                proc = subprocess.Popen(["afplay", file_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                with self._process_lock:
                    self._active_processes.add(proc)
                try:
                    ret = proc.wait(timeout=900)
                    played = (ret == 0)
                finally:
                    with self._process_lock:
                        self._active_processes.discard(proc)

            else:
                for player in ["mpv", "mpg123", "ffplay", "paplay", "aplay"]:
                    if shutil.which(player):
                        cmd = [player, file_path]
                        if player == "ffplay":
                            cmd = ["ffplay", "-nodisp", "-autoexit", file_path]
                        
                        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        with self._process_lock:
                            self._active_processes.add(proc)
                        try:
                            ret = proc.wait(timeout=900)
                            if ret == 0:
                                played = True
                                break
                        finally:
                            with self._process_lock:
                                self._active_processes.discard(proc)

            return played
        except Exception as e:
            logger.debug(f"Audio playback error: {e}")
            return False

