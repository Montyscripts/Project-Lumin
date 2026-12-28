import os
import json
import re
import time
import threading
import uuid
from core.diagnostics import get_logger

logger = get_logger("memory")


# Markers for memories that hold agent source code or file-analysis
# records (Dec 16, 2026): the upload pipeline chunks every analyzed
# file — including the agent's own source (router.py, agent.py,
# start_app.bat) — into long-term memory, so the store holds literal
# source chunks such as CASUAL_GREETING_PATTERNS. A casual "hey" used to
# recall those chunks and the weak 3B model analyzed them instead of
# greeting. Anything matching here is never recalled into a casual turn.
_CODE_LIKE_MARKERS = (
    "### Text/Code File Analysis",
    "### [Code/Text Structural Analysis Map]",
    "CASUAL_GREETING_PATTERNS",
    "_handle_meta_command",
    "```",
)

_CODE_LINE_RE = re.compile(
    r"^\s*(def |class |import |from \w+ import|@\w+|return |if __name__)",
    re.MULTILINE,
)
_CODE_FILE_TAG_RE = re.compile(
    r"\[[^\]\n]{1,80}\.(py|js|ts|tsx|jsx|bat|sh|json|html|css|java|c|cpp|h|go|rs)\]"
)


def is_code_like(text):
    """True when a memory holds source code or a file-analysis record.

    Covers the shapes the upload pipeline stores: the "File Analysis -"
    summary, per-file chunks tagged "[name.py]", and raw source lines.
    Conversational memories (facts about the user, past dialogue) do
    not match. Used to keep agent source out of casual-chat prompts.
    """
    if not text:
        return False
    if text.startswith(("File Analysis -", "Image Analysis -", "Audio Transcription -")):
        return True
    if any(marker in text for marker in _CODE_LIKE_MARKERS):
        return True
    if _CODE_FILE_TAG_RE.search(text):
        return True
    code_lines = _CODE_LINE_RE.findall(text)
    return len(code_lines) >= 2


def _is_excluded_memory(memory, exclude_code):
    """True when a stored memory must not be recalled on this turn."""
    if not exclude_code:
        return False
    if memory.get("kind") == "file_analysis":
        return True
    return is_code_like(memory.get("text", ""))


# Words that mean the question is about code, files, or this project —
# the only questions for which file-analysis memories are relevant
# background. Everything else (greetings, opinions, weather, facts,
# "how are my cats") must never recall agent source.
_CODE_REFERENCE_WORDS = frozenset({
    "code", "coding", "file", "files", "script", "function", "class",
    "method", "bug", "error", "traceback", "exception", "debug",
    "refactor", "router", "agent", "server", "config", "prompt",
    "python", "javascript", "typescript", "java", "variable", "loop",
    "array", "dict", "string", "import", "def", "return", "api",
    "endpoint", "database", "sql", "git", "github", "repo",
    "repository", "project", "source", "workspace", "upload",
    "uploaded", "document", "pdf", "doc", "image", "photo", "picture",
    "video", "transcribe", "transcription", "analyze", "analysis",
    "summarize", "summary", "line", "lines", "compile", "build",
    "install", "test", "tests", "model", "models", "ollama", "llama",
    "dolphin", "qwen", "memory", "thread", "token", "key", "apikey",
})

_CODE_FILE_EXT_RE = re.compile(
    r"\.(py|js|ts|tsx|jsx|bat|sh|json|md|html|css|java|c|cpp|h|go|rs|pdf|docx?|xlsx?|pptx?)\b"
)


def query_references_code_or_files(query):
    """True when the question is about code, a file, or this project.

    Same principle as the upload-hijack guard (Dec 16, 2026): a file
    only counts when the question actually references it. Greetings,
    opinions, and everyday questions return False, so their turns
    never recall file-analysis records or agent source.
    """
    low = (query or "").lower()
    if not low.strip():
        return False
    if _CODE_FILE_EXT_RE.search(low):
        return True
    words = set(re.findall(r"[a-z0-9_]+", low))
    if words & _CODE_REFERENCE_WORDS:
        return True
    # Code identifiers (``_handle_meta_command``, ``agent_config``) are
    # references to source even without a code keyword.
    if any("_" in w for w in words):
        return True
    return False


def _new_message_id() -> str:
    """Stable id for one chat message, so the UI and chat commands can
    delete / keep exactly that message. 10 hex chars is enough to be
    unique inside a thread and short enough to type."""
    return uuid.uuid4().hex[:10]


def _thread_title_from_messages(messages) -> str:
    """Title for a thread: the first user message, truncated to a
    readable length. Falls back to 'Conversation'."""
    for m in messages or []:
        if m.get("speaker") == "user" and (m.get("text") or "").strip():
            text = " ".join(str(m["text"]).split())
            return text[:60] + ("…" if len(text) > 60 else "")
    return "Conversation"


class MemoryManager:
    """
    Manages long-term agent memory and short-term conversation context.
    Features:
    - Persistent memory storage in 'agent_memory.json'
    - Sliding window for short-term chat context
    - Automatic conversation summarization to compress older context
    - Vector search (semantic retrieval) using local Ollama embeddings and pure-Python cosine similarity
    - Whole-word keyword backup search when embeddings are unavailable
      (substring matching used to recall code on greetings — "hey"
      matched "they" — so it matches whole words only now)
    - Persistent conversation THREADS (Dec 15, 2026): the full text of
      every thread is saved to disk in agent_memory.json — not just the
      10-turn short-term window and not just semantic snippets — so a
      long intellectual conversation survives restarts and can be
      resumed exactly where it left off. Text is tiny: a lifetime of
      conversations is a few GB at most. The real limit is the model's
      4096-token context window, so long threads are carried as a
      running summary + pinned messages + recent turns.
    - Thread keep/pin: messages the user keeps are never summarized
      away and are always loaded verbatim. Deleted messages are
      removed from disk for good.
    """
    def __init__(self, memory_file="agent_memory.json", max_context_turns=10, client=None, filepath=None, **kwargs):
        self.memory_file = filepath or memory_file
        self.max_context_turns = max_context_turns
        self.client = client  # OllamaClient reference (optional, for embeddings)
        # Summarization model resolution (Dec 27, 2026 deep audit):
        # background summarization used to call the client with no
        # model, silently landing on the provider default 3B even
        # when the user had locked a bigger model. Resolution mirrors
        # the writing path: explicit kwarg/attribute → the client's
        # active model → force_model re-read from agent_config.json.
        self.summary_model = kwargs.get("model") or kwargs.get("summary_model")
        self.model_resolver = kwargs.get("model_resolver")
        self.config_path = kwargs.get("config_path")
        self.last_compression_error = None
        self.lock = threading.Lock()

        # Load long-term memory and history
        self.memories = []          # List of dicts: {"text": str, "timestamp": float, "embedding": list}
        self.short_term_context = [] # List of {"speaker": "user"|"ai", "text": str}
        self.summary = ""           # Running summary of older messages

        # Persistent threads: id -> {"id", "title", "created_at",
        # "updated_at", "seq", "messages": [{id, speaker, text,
        # timestamp, pinned}], "summary": ""}. The active thread is
        # the live conversation; every turn is appended to it, so
        # the FULL thread survives even after short_term_context
        # compresses. "seq" is a monotonic creation sequence
        # (v1.2.6): thread summaries sort by updated_at, and two
        # threads created in the same clock tick used to swap
        # places between calls — the seq is the stable tie-break.
        self.threads = {}
        self.active_thread_id = None
        self._threads_file_mtime = None
        self._thread_seq_counter = 0

        self.load_memories()

    def add_memory(self, text, kind=None):
        """Alias for store_long_term_memory."""
        return self.store_long_term_memory(text, kind=kind)

    def get_relevant_memories(self, query, limit=3, exclude_code=False):
        """Alias for search_memories returning formatted text."""
        mem_dicts = self.search_memories(query, limit=limit, exclude_code=exclude_code)
        return "\n".join([m.get("text", "") for m in mem_dicts]) if isinstance(mem_dicts, list) else str(mem_dicts)


    def load_memories(self):
        """Loads memories from agent_memory.json if it exists."""
        with self.lock:
            if os.path.exists(self.memory_file):
                try:
                    with open(self.memory_file, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        self.memories = data.get("memories", [])
                        self.short_term_context = data.get("short_term_context", [])
                        self.summary = data.get("summary", "")
                        # Threads are optional in older files (backward
                        # compatible): a file written before threads
                        # existed simply has none, and one is created
                        # from the current short-term context on demand.
                        self.threads = data.get("threads", {}) or {}
                        self.active_thread_id = data.get("active_thread_id")
                        try:
                            self._threads_file_mtime = os.path.getmtime(self.memory_file)
                        except OSError:
                            self._threads_file_mtime = None
                    logger.info(f"Loaded {len(self.memories)} long-term memories and {len(self.short_term_context)} context items.")
                except Exception as e:
                    logger.error(f"Failed to load memory file: {e}")
                    self.memories = []
                    self.short_term_context = []
                    self.summary = ""
                    self.threads = {}
                    self.active_thread_id = None
            else:
                logger.info("No memory file found. Initializing empty memory.")
            self._ensure_thread_seqs()

    def _next_thread_seq(self):
        """The next thread creation-sequence number (v1.2.6)."""
        self._thread_seq_counter += 1
        return self._thread_seq_counter

    def _ensure_thread_seqs(self):
        """Give every thread a creation sequence (v1.2.6).

        Threads saved before seq existed (or written by another
        writer without one) are backfilled deterministically:
        oldest created_at first, ties in the order the threads
        already sit in the dict — so the backfill itself can
        never reshuffle the list it stabilizes. The counter is
        raised past every existing seq first, so a backfilled
        number never collides with a live one."""
        existing = [t.get("seq") for t in self.threads.values()
                    if isinstance(t.get("seq"), int)]
        if existing:
            self._thread_seq_counter = max(
                self._thread_seq_counter, max(existing))
        missing = [(idx, t) for idx, t in
                   enumerate(self.threads.values())
                   if not isinstance(t.get("seq"), int)]
        if not missing:
            return
        missing.sort(
            key=lambda p: (p[1].get("created_at", 0) or 0, p[0]))
        for _idx, t in missing:
            t["seq"] = self._next_thread_seq()

    def _read_threads_from_disk(self):
        """Fresh read of just the threads section of agent_memory.json.
        Returns (threads_dict, active_thread_id) or (None, None) when the
        file is missing or unreadable. Used to merge in edits made by
        another writer (the web UI's /api/threads endpoints) without
        clobbering them on the next save."""
        try:
            if not os.path.exists(self.memory_file):
                return None, None
            with open(self.memory_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data.get("threads", {}) or {}, data.get("active_thread_id")
        except Exception as e:
            logger.warning(f"Could not re-read threads from disk: {e}")
            return None, None

    def refresh_threads_from_disk(self, only_if_changed=False) -> bool:
        """Pick up thread edits made by another writer (the web UI) since
        our last read. If the active thread changed on disk, swap the
        live short-term context to that thread so the next turn continues
        it. When only_if_changed is True, only re-read when the file's
        mtime moved since our last save (a cheap stat — used inside
        add_context, where a full parse every turn would add latency);
        the query-start refresh always re-reads, so a UI delete landing
        in the same mtime tick as our own save is still caught at the
        next turn boundary. All appends are saved immediately, so
        re-reading at a query boundary can never lose an in-memory turn.
        Returns True when anything changed."""
        if only_if_changed:
            try:
                mtime = os.path.getmtime(self.memory_file)
            except OSError:
                return False
            if self._threads_file_mtime is not None and mtime <= self._threads_file_mtime:
                return False
        disk_threads, disk_active = self._read_threads_from_disk()
        if disk_threads is None:
            return False
        changed = disk_threads != self.threads or disk_active != self.active_thread_id
        self.threads = disk_threads
        self._ensure_thread_seqs()
        try:
            self._threads_file_mtime = os.path.getmtime(self.memory_file)
        except OSError:
            pass
        if disk_active != self.active_thread_id:
            self.active_thread_id = disk_active
            self._load_active_thread_into_context()
            changed = True
        else:
            # Same active thread, but the UI may have deleted messages
            # from it since our last save. Prune the live context too,
            # so a deleted message stops showing up in the model's
            # context — not just in the thread list. Entries with no id
            # are legacy (pre-thread) and stay.
            active = self.threads.get(self.active_thread_id) if self.active_thread_id else None
            if active is not None:
                live_ids = {m.get("id") for m in active.get("messages", [])}
                before = len(self.short_term_context)
                self.short_term_context = [
                    m for m in self.short_term_context
                    if not m.get("id") or m.get("id") in live_ids
                ]
                if len(self.short_term_context) != before:
                    changed = True
        return changed

    def save_memories(self):
        """Saves memories to agent_memory.json atomically."""
        with self.lock:
            try:
                # Merge thread edits made by another writer (the web UI)
                # before writing, so a delete/pin done in the UI is never
                # resurrected by our next save. Disk threads are the
                # base; our own in-memory appends (messages with ids the
                # disk version does not have yet) are re-applied on top,
                # because only this process appends new turns.
                try:
                    mtime = os.path.getmtime(self.memory_file)
                except OSError:
                    mtime = None
                if mtime is not None and self._threads_file_mtime is not None and mtime > self._threads_file_mtime:
                    disk_threads, disk_active = self._read_threads_from_disk()
                    if disk_threads is not None:
                        merged = dict(disk_threads)
                        for tid, thread in (self.threads or {}).items():
                            disk_thread = merged.get(tid)
                            if disk_thread is None:
                                merged[tid] = thread
                                continue
                            disk_ids = {m.get("id") for m in disk_thread.get("messages", [])}
                            for m in thread.get("messages", []):
                                if m.get("id") not in disk_ids:
                                    disk_thread.setdefault("messages", []).append(m)
                            # Our in-memory summary is the freshest for
                            # the active thread; keep the disk one for
                            # threads we have not touched.
                            if tid == self.active_thread_id and thread.get("summary"):
                                disk_thread["summary"] = thread["summary"]
                            disk_thread["updated_at"] = max(
                                disk_thread.get("updated_at", 0),
                                thread.get("updated_at", 0),
                            )
                        self.threads = merged
                        if disk_active is not None:
                            self.active_thread_id = disk_active
                data = {
                    "memories": self.memories,
                    "short_term_context": self.short_term_context,
                    "summary": self.summary,
                    "threads": self.threads,
                    "active_thread_id": self.active_thread_id,
                    "updated_at": time.time()
                }
                temp_file = self.memory_file + ".tmp"
                with open(temp_file, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                os.replace(temp_file, self.memory_file)
                try:
                    self._threads_file_mtime = os.path.getmtime(self.memory_file)
                except OSError:
                    pass
                logger.debug("Memory successfully written atomically to disk.")
            except Exception as e:
                logger.error(f"Failed to save memory file atomically: {e}")

    def add_context(self, speaker, text):
        """Adds a message to the short-term context, and checks for summarization.
        The turn is also appended to the active persistent thread, so the
        FULL thread survives on disk even after the short-term window
        compresses — that is what makes a long conversation resumable."""
        entry = {
            "speaker": speaker,
            "text": text,
            "timestamp": time.time(),
            "id": _new_message_id(),
            "pinned": False,
        }
        # Sync with the disk first: the UI may have deleted a message
        # while the model was generating (seconds between our last save
        # and this append), and appending before syncing would make the
        # merge in save_memories re-apply the deleted message. The
        # mtime gate keeps this free when nothing changed.
        try:
            self.refresh_threads_from_disk(only_if_changed=True)
        except Exception as e:
            logger.debug(f"Thread refresh skipped: {e}")
        # Ensure the thread FIRST (it migrates the existing
        # short-term context when threads are used for the first
        # time), then append the new turn to both — otherwise the
        # migration would seed the thread with this very turn and it
        # would be counted twice.
        try:
            thread = self.ensure_active_thread()
        except Exception as e:
            logger.debug(f"Thread append skipped: {e}")
            thread = None
        self.short_term_context.append(entry)
        if thread is not None:
            thread.setdefault("messages", []).append(dict(entry, pinned=False))
            thread["updated_at"] = time.time()
            if not thread.get("title") or thread["title"] == "Conversation":
                title = _thread_title_from_messages(thread["messages"])
                if title != "Conversation":
                    thread["title"] = title

        # Auto-persist after each turn
        self.save_memories()

        # If short term context exceeds limit, trigger summarization of older entries
        if len(self.short_term_context) > self.max_context_turns * 2:
            self.compress_context()

    def _resolve_summary_model(self):
        """The model background summarization must use: the one the
        user selected/locked, resolved the same way the agent resolves
        its turn model. Returns None when nothing resolves (provider
        default applies, and that fact is the caller's to record)."""
        if callable(getattr(self, "model_resolver", None)):
            try:
                value = self.model_resolver()
                if isinstance(value, str) and value.strip() and not value.startswith("cloud_brain"):
                    return value.strip()
            except Exception:
                pass
        value = getattr(self, "summary_model", None)
        if isinstance(value, str) and value.strip() and not value.startswith("cloud_brain"):
            return value.strip()
        client = getattr(self, "client", None)
        for attr in ("active_model", "current_model"):
            value = getattr(client, attr, None) if client is not None else None
            if isinstance(value, str) and value.strip() and not value.startswith("cloud_brain"):
                return value.strip()
        # force_model re-read from agent_config.json at call time:
        # next to the memory file, at the repo root, and in the cwd.
        candidates = []
        if getattr(self, "config_path", None):
            candidates.append(self.config_path)
        if getattr(self, "memory_file", None):
            candidates.append(os.path.join(os.path.dirname(os.path.abspath(self.memory_file)), "agent_config.json"))
        candidates.append(os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agent_config.json"))
        candidates.append(os.path.join(os.getcwd(), "agent_config.json"))
        seen = set()
        for path in candidates:
            if not path or path in seen:
                continue
            seen.add(path)
            try:
                if os.path.exists(path):
                    with open(path, "r", encoding="utf-8") as f:
                        cfg = json.load(f)
                    value = cfg.get("force_model") if isinstance(cfg, dict) else None
                    if isinstance(value, str) and value.strip() and not value.startswith("cloud_brain"):
                        return value.strip()
                    break
            except Exception:
                continue
        return None

    def _call_summary_model(self, prompt, system_instruction, model):
        """One summarization call on the resolved model. Narrow test
        doubles that accept no model kwarg are retried without it."""
        if model:
            try:
                return self.client.generate_content(prompt, system_instruction=system_instruction, model=model)
            except TypeError:
                return self.client.generate_content(prompt, system_instruction=system_instruction)
        return self.client.generate_content(prompt, system_instruction=system_instruction)

    def compress_context(self):
        """Compresses the oldest turns of the conversation context into a running summary.
        KEPT (pinned) messages are never summarized away: they stay in the
        short-term context verbatim, and the summary is built only from
        the unpinned turns. The summary itself is written to preserve the
        THREAD of a long discussion — positions taken, open questions,
        claims and counterclaims — not just facts and preferences, so the
        model can pick up an intellectual conversation exactly where it
        left off."""
        pinned = [m for m in self.short_term_context if m.get("pinned")]
        unpinned = [m for m in self.short_term_context if not m.get("pinned")]
        if not self.client:
            # Fallback without client: keep all pinned turns plus the
            # latest N unpinned turns, sliding the window.
            self.short_term_context = pinned + unpinned[-self.max_context_turns:]
            return

        # Keep the latest N unpinned turns intact, summarize everything before that
        keep_count = self.max_context_turns
        to_summarize = unpinned[:-keep_count] if len(unpinned) > keep_count else []
        kept_unpinned = unpinned[-keep_count:] if len(unpinned) > keep_count else unpinned
        if not to_summarize:
            return

        # Create summary prompt
        turns_text = "\n".join([f"{m['speaker']}: {m['text']}" for m in to_summarize])
        prompt = (
            f"Please update the running summary of the conversation with these new dialogue turns.\n"
            f"Existing Summary: {self.summary or 'None'}\n\n"
            f"New Dialogue:\n{turns_text}\n\n"
            f"Write a concise, high-level summary that captures the key user details, preferences, "
            f"and decisions made so far. Keep it under 200 words. "
            f"Also preserve the THREAD of the discussion so the conversation can be resumed exactly "
            f"where it left off: the positions each side has taken, the open questions that are still "
            f"unanswered, the key claims and counterclaims, and what the user is trying to figure out."
        )

        # Summarize FIRST, trim only on success (Dec 27, 2026 deep
        # audit): the old order trimmed the live context before the
        # call, so a summarization error silently swallowed the older
        # turns. On any failure the older context is KEPT verbatim —
        # the window simply stays longer until a later compression
        # succeeds — and the error is recorded on
        # self.last_compression_error instead of vanishing.
        summary_model = self._resolve_summary_model()
        try:
            logger.info("Triggering automatic context summarization...")
            updated_summary = self._call_summary_model(
                prompt, "You are a helpful memory summary assistant.", summary_model
            )
            if not updated_summary or (isinstance(updated_summary, str) and updated_summary.startswith("Error")):
                raise RuntimeError(
                    f"Summarization returned no usable summary: {str(updated_summary)[:120]}"
                )
            self.summary = updated_summary.strip()
            self.last_compression_error = None
            self.short_term_context = pinned + kept_unpinned
            logger.info("Successfully updated running summary.")
        except Exception as e:
            self.last_compression_error = str(e)
            logger.warning(
                f"Memory context summarization failed ({e}); keeping the "
                f"{len(to_summarize)} older turns in context instead of dropping them."
            )
            return

        # The running summary belongs to the active thread too, so a
        # resumed thread carries it.
        try:
            thread = self.threads.get(self.active_thread_id) if self.active_thread_id else None
            if thread is not None:
                thread["summary"] = self.summary
                thread["updated_at"] = time.time()
        except Exception:
            pass

        self.save_memories()

    def store_long_term_memory(self, text, kind=None):
        """Stores a chunk of text into long-term memory with an optional vector embedding.

        ``kind`` tags the record's origin (e.g. "file_analysis" for
        upload-pipeline chunks). It is stored on the item so retrieval
        can exclude whole classes of records — file-analysis chunks
        must never be recalled into a casual turn.
        """
        embedding = None
        if self.client:
            try:
                embedding = self.client.get_embedding(text)
            except Exception as e:
                logger.warning(f"Failed to generate embedding for long-term memory: {e}")

        memory_item = {
            "text": text,
            "timestamp": time.time(),
            "embedding": embedding
        }
        if kind is not None:
            memory_item["kind"] = kind
        self.memories.append(memory_item)
        self.save_memories()
        logger.info(f"Stored long-term memory: '{text[:50]}...' (Embedded: {embedding is not None})")

    def search_memories(self, query, limit=3, exclude_code=False):
        """
        Retrieves relevant long-term memories using semantic vector search.
        Falls back to keyword matching if embeddings are missing or search fails.

        ``exclude_code`` drops code / file-analysis records from the
        results, in BOTH paths: the long-term store holds chunks of the
        agent's own source (uploaded file analyses), and a casual turn
        must never have agent source in its prompt (Dec 16, 2026 — a
        "hey" recalled the greeting regex from router.py and the 3B
        model analyzed it instead of greeting).
        """
        if not self.memories:
            return []

        # Try semantic search if query embedding is available
        if self.client:
            try:
                query_emb = self.client.get_embedding(query)
            except Exception as e:
                logger.warning(f"Semantic search embedding failed (likely model 'nomic-embed-text' not found or pulled): {e}")
                query_emb = None
            if query_emb:
                scored_memories = []
                for m in self.memories:
                    m_emb = m.get("embedding")
                    if m_emb:
                        sim = self._cosine_similarity(query_emb, m_emb)
                        scored_memories.append((sim, m))

                if scored_memories:
                    # Filter code out BEFORE slicing, so clean memories
                    # can fill the slots instead of leaving them empty.
                    scored_memories = [
                        (s, m) for s, m in scored_memories
                        if not _is_excluded_memory(m, exclude_code)
                    ]
                    scored_memories.sort(key=lambda x: x[0], reverse=True)
                    # Filter for memories with a high-enough match threshold (e.g., > 0.4)
                    results = [m for score, m in scored_memories[:limit] if score > 0.45]
                    if results:
                        logger.info(f"Retrieved {len(results)} memories using semantic vector search.")
                        return results

        # Fallback: whole-word keyword matching.
        # This used to be SUBSTRING matching (``word in text``), so "hey"
        # matched any memory containing "they", and "me" matched
        # "memory"/"name" — which is how a greeting recalled router.py
        # source. Whole words only now.
        scored_memories = []
        query_words = set(re.findall(r"[a-z0-9_]+", query.lower()))
        for m in self.memories:
            if _is_excluded_memory(m, exclude_code):
                continue
            words = set(re.findall(r"[a-z0-9_]+", m["text"].lower()))
            overlap = len(query_words & words)
            if overlap > 0:
                scored_memories.append((overlap, m))

        if scored_memories:
            scored_memories.sort(key=lambda x: x[0], reverse=True)
            results = [m for score, m in scored_memories[:limit]]
            logger.info(f"Retrieved {len(results)} memories using keyword fallback.")
            return results

        return []

    def _cosine_similarity(self, vec1, vec2):
        """Computes cosine similarity between two numeric vectors in pure Python."""
        if len(vec1) != len(vec2) or not vec1 or not vec2:
            return 0.0
        
        dot_product = sum(a * b for a, b in zip(vec1, vec2))
        norm_a = sum(a * a for a in vec1) ** 0.5
        norm_b = sum(b * b for b in vec2) ** 0.5
        
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
            
        return dot_product / (norm_a * norm_b)

    def get_formatted_context(self):
        """Constructs a prompt friendly string representing conversation context & memory.
        Kept (pinned) messages come first, verbatim — they are the parts
        the user is still working on, so the model always sees them in
        full. Then the running thread summary, then the recent dialogue
        (pinned messages are not repeated there)."""
        context_str = ""
        pinned = [m for m in self.short_term_context if m.get("pinned")]
        if pinned:
            context_str += "[KEPT BY USER — DO NOT LOSE THESE]:\n"
            for m in pinned:
                context_str += f"- {m['speaker'].upper()}: {m['text']}\n"
            context_str += "\n"
        if self.summary:
            context_str += f"[COMPRESSED HISTORY SUMMARY]: {self.summary}\n\n"

        if self.short_term_context:
            context_str += "[RECENT DIALOGUE]:\n"
            for m in self.short_term_context:
                if m.get("pinned"):
                    continue
                context_str += f"- {m['speaker'].upper()}: {m['text']}\n"

        return context_str

    # ------------------------------------------------------------------
    # Persistent conversation threads (Dec 15, 2026)
    #
    # A thread is the FULL conversation, saved to disk in
    # agent_memory.json — every turn, not just the 10-turn short-term
    # window and not just semantic snippets. Text is tiny, so a lifetime
    # of conversations fits on any drive. The model still cannot hold a
    # whole long thread in its 4096-token head at once, so what goes
    # into the prompt is: kept (pinned) messages verbatim + the running
    # thread summary + the recent turns (see get_formatted_context).
    # Deleting a message removes it from disk for good; keeping (pinning)
    # a message guarantees it survives trimming and summarization.
    # ------------------------------------------------------------------

    def ensure_active_thread(self):
        """Return the active thread, creating one when there is none.
        Migrates the current short-term context into a thread the first
        time threads are used, so nothing the user already said is lost."""
        if self.active_thread_id and self.active_thread_id in self.threads:
            return self.threads[self.active_thread_id]
        now = time.time()
        messages = []
        for m in self.short_term_context:
            # Write the id back into the live entry too, so the thread
            # copy and the live copy stay the same message — delete and
            # keep match by id on both.
            if not m.get("id"):
                m["id"] = _new_message_id()
            messages.append({
                "id": m["id"],
                "speaker": m.get("speaker", "user"),
                "text": m.get("text", ""),
                "timestamp": m.get("timestamp", now),
                "pinned": bool(m.get("pinned", False)),
            })
        thread = {
            "id": uuid.uuid4().hex[:12],
            "title": _thread_title_from_messages(messages),
            "created_at": now,
            "updated_at": now,
            "seq": self._next_thread_seq(),
            "messages": messages,
            "summary": self.summary or "",
        }
        self.threads[thread["id"]] = thread
        self.active_thread_id = thread["id"]
        return thread

    def _load_active_thread_into_context(self):
        """Load the active thread's messages/summary into the live
        short-term context (used when the active thread changes, e.g.
        the user opened another thread in the UI)."""
        thread = self.threads.get(self.active_thread_id) if self.active_thread_id else None
        if thread is None:
            return
        messages = thread.get("messages", [])
        keep = self.max_context_turns * 2
        pinned = [m for m in messages if m.get("pinned")]
        recent = [m for m in messages if not m.get("pinned")][-keep:]
        self.short_term_context = [
            {
                "speaker": m.get("speaker", "user"),
                "text": m.get("text", ""),
                "timestamp": m.get("timestamp", 0),
                "id": m.get("id") or _new_message_id(),
                "pinned": bool(m.get("pinned", False)),
            }
            for m in pinned + recent
        ]
        self.summary = thread.get("summary", "") or ""

    def list_threads(self):
        """Summaries of all saved threads, newest first — what the user
        sees when picking a thread to resume. Sort: updated_at
        descending, ties broken by creation sequence descending
        (v1.2.6) — two threads stamped in the same clock tick keep
        a stable newest-created-first order instead of swapping
        between calls (the flaky thread race)."""
        self._ensure_thread_seqs()
        out = []
        for t in self.threads.values():
            messages = t.get("messages", [])
            out.append({
                "id": t["id"],
                "title": t.get("title") or "Conversation",
                "created_at": t.get("created_at", 0),
                "updated_at": t.get("updated_at", 0),
                "seq": t.get("seq", 0),
                "message_count": len(messages),
                "pinned_count": sum(1 for m in messages if m.get("pinned")),
                "active": t["id"] == self.active_thread_id,
            })
        out.sort(key=lambda d: (d["updated_at"], d["seq"]), reverse=True)
        return out

    def get_thread(self, thread_id):
        """Full thread dict (a copy) or None."""
        thread = self.threads.get(thread_id)
        if thread is None:
            return None
        return json.loads(json.dumps(thread))

    def new_thread(self, title=None):
        """Start a fresh thread. The current thread is already saved on
        disk, so nothing is lost — the user just starts a new one."""
        self.ensure_active_thread()
        now = time.time()
        thread = {
            "id": uuid.uuid4().hex[:12],
            "title": (title or "").strip() or "Conversation",
            "created_at": now,
            "updated_at": now,
            "seq": self._next_thread_seq(),
            "messages": [],
            "summary": "",
        }
        self.threads[thread["id"]] = thread
        self.active_thread_id = thread["id"]
        self.short_term_context = []
        self.summary = ""
        self.save_memories()
        return thread

    def open_thread(self, thread_id):
        """Make a saved thread the active one and load it into the live
        context, so the next turn continues it where it left off."""
        if thread_id not in self.threads:
            return None
        self.active_thread_id = thread_id
        self._load_active_thread_into_context()
        self.save_memories()
        return self.get_thread(thread_id)

    def delete_thread(self, thread_id):
        """Delete a whole thread from disk for good. If it was the
        active thread, a fresh empty thread takes its place."""
        if thread_id not in self.threads:
            return False
        del self.threads[thread_id]
        if self.active_thread_id == thread_id:
            self.active_thread_id = None
            self.short_term_context = []
            self.summary = ""
            self.ensure_active_thread()
        self.save_memories()
        return True

    def _find_thread_message(self, thread, message_id):
        """Locate a message inside a thread by its id, or by its
        1-based position number (as shown in the thread view)."""
        messages = thread.get("messages", [])
        for m in messages:
            if m.get("id") == message_id:
                return m
        try:
            n = int(str(message_id).strip())
            if 1 <= n <= len(messages):
                return messages[n - 1]
        except (TypeError, ValueError):
            pass
        return None

    def delete_thread_message(self, thread_id, message_id):
        """Delete one message from a thread — removed from disk, not
        hidden. Also removed from the live short-term context so the
        model never sees it again. Returns True when something was
        actually removed."""
        thread = self.threads.get(thread_id)
        if thread is None:
            return False
        target = self._find_thread_message(thread, message_id)
        if target is None:
            return False
        thread["messages"] = [m for m in thread["messages"] if m is not target]
        thread["updated_at"] = time.time()
        self.short_term_context = [
            m for m in self.short_term_context if m.get("id") != target.get("id")
        ]
        self.save_memories()
        return True

    def delete_thread_section(self, thread_id, start, end):
        """Delete a run of messages by 1-based positions (inclusive),
        e.g. messages 3-5. The deleted range is removed from disk for
        good. Returns how many messages were removed."""
        thread = self.threads.get(thread_id)
        if thread is None:
            return 0
        messages = thread.get("messages", [])
        try:
            start = int(start)
            end = int(end)
        except (TypeError, ValueError):
            return 0
        start = max(1, start)
        end = min(len(messages), end)
        if start > end:
            return 0
        removed = messages[start - 1:end]
        removed_ids = {m.get("id") for m in removed}
        thread["messages"] = messages[:start - 1] + messages[end:]
        thread["updated_at"] = time.time()
        self.short_term_context = [
            m for m in self.short_term_context if m.get("id") not in removed_ids
        ]
        self.save_memories()
        return len(removed)

    def pin_thread_message(self, thread_id, message_id, pinned=True):
        """Keep (pin) or un-keep a message. A kept message is loaded
        verbatim into every turn's context and is never summarized away
        or trimmed — it survives as long as the thread does. Returns
        True when the message was found."""
        thread = self.threads.get(thread_id)
        if thread is None:
            return False
        target = self._find_thread_message(thread, message_id)
        if target is None:
            return False
        target["pinned"] = bool(pinned)
        thread["updated_at"] = time.time()
        found_live = False
        for m in self.short_term_context:
            if m.get("id") == target.get("id"):
                m["pinned"] = bool(pinned)
                found_live = True
        if pinned and not found_live and thread["id"] == self.active_thread_id:
            # The message was already trimmed out of the live window
            # before the user kept it. Keeping it means bringing it
            # back: a kept message is part of the conversation the
            # model must still see, not an archive entry.
            self.short_term_context.append({
                "speaker": target.get("speaker", "user"),
                "text": target.get("text", ""),
                "timestamp": target.get("timestamp", time.time()),
                "id": target.get("id"),
                "pinned": True,
            })
        self.save_memories()
        return True

    def get_thread_context(self, thread_id=None):
        """Full prompt context for resuming a thread: kept messages
        verbatim, the running thread summary, then the recent turns.
        Used when a saved thread is reopened, so the model picks up
        right where the conversation left off."""
        thread = self.threads.get(thread_id or self.active_thread_id)
        if thread is None:
            return self.get_formatted_context()
        pinned = [m for m in thread.get("messages", []) if m.get("pinned")]
        recent = [m for m in thread.get("messages", []) if not m.get("pinned")]
        keep = self.max_context_turns * 2
        recent = recent[-keep:]
        out = ""
        if pinned:
            out += "[KEPT BY USER — DO NOT LOSE THESE]:\n"
            for m in pinned:
                out += f"- {m.get('speaker', 'user').upper()}: {m.get('text', '')}\n"
            out += "\n"
        if thread.get("summary"):
            out += f"[THREAD SUMMARY]: {thread['summary']}\n\n"
        elif self.summary:
            out += f"[COMPRESSED HISTORY SUMMARY]: {self.summary}\n\n"
        if recent:
            out += "[RECENT DIALOGUE]:\n"
            for m in recent:
                out += f"- {m.get('speaker', 'user').upper()}: {m.get('text', '')}\n"
        return out
