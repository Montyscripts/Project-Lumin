"""
LUMIN AI Agent - Intent Router & Command Execution Layer
Classifies user requests prior to LLM inference and intercepts application commands.
Ensures application-level control commands NEVER reach the LLM.
"""

from enum import Enum
import re
import os
import sys
import json
import urllib.request
from core.diagnostics import get_logger
from core.prompts import DEEP_CHAT_MODELS

logger = get_logger("router")


class ModalityType(str, Enum):
    TEXT = "text"
    CODE = "code"
    DOCUMENT = "document"
    IMAGE_VISION = "image_vision"
    SYSTEM = "system"


class TaskComplexity(str, Enum):
    TRIVIAL = "trivial"
    STANDARD = "standard"
    COMPLEX = "complex"


class IntentType(str, Enum):
    APPLICATION_COMMAND = "APPLICATION_COMMAND"
    WRITING_TASK = "WRITING_TASK"
    FILE_TASK = "FILE_TASK"
    BROWSER_TASK = "BROWSER_TASK"
    VOICE_TTS_TASK = "VOICE_TTS_TASK"
    NORMAL_CONVERSATION = "NORMAL_CONVERSATION"


# Greeting-style casual questions. These must always take the casual/chat
# path — never the "general reasoning" path that leads with dolphin3 for
# open-ended chat, because dolphin3 answers greetings with third-person
# meta essays instead of answering. The patterns are anchored phrases,
# NOT bare "how": real questions that merely start with "how" ("how do I
# fix X", "how can I...") must not match.
CASUAL_GREETING_PATTERNS = (
    r"^(hey|hi|hello|yo|sup|howdy|good\s+morning|good\s+afternoon|good\s+evening|good\s+day)\b",
    r"\bhow\s+(was|is)\s+your\s+day\b",
    r"\bhow\s+was\s+your\s+(week|weekend|morning|night)\b",
    r"\bdid\s+you\s+have\s+a\s+good\s+day\b",
    r"\bhow\s+are\s+you\b",
    r"\bhow\s+(r|are)\s+u\b",
    r"\bhow'?s\s+it\s+going\b",
    r"\bhow'?s\s+life\b",
    # "how do you feel" is a greeting ONLY as a bare check-in ("how do
    # you feel?", "how do you feel today?"). "How do you feel ABOUT
    # something" is an opinion question — that is deep, not casual, so
    # the pattern is anchored to the end of the query.
    r"\bhow\s+do\s+you\s+feel\b(\s+(today|right\s+now|tonight))?\s*[?.!]?$",
    r"\bwhat'?s\s+up\b",
    r"\bwhat\s+is\s+up\b",
    r"\bhow'?s\s+your\s+day\b",
)


def is_casual_greeting(query: str) -> bool:
    """True when the query is a greeting / casual check-in, not a task.

    Matches anchored greeting phrases only, so real questions that merely
    start with "how" ("how do I fix X", "how can I...") are NOT casual.
    """
    low = (query or "").strip().lower()
    if not low:
        return False
    return any(re.search(pat, low) for pat in CASUAL_GREETING_PATTERNS)


# Open-ended intellectual questions (Dec 15, 2026): philosophy, ideas,
# opinions, what-ifs, debates — the conversations the user wants Lumin
# to hold like a thinking partner, not an answer machine. These go to
# the 8B model with the deep-conversation prompt, and they never take
# the grounded web-search path (there is nothing to look up — the point
# is to think it through). Anchored phrases and topic signals, NOT bare
# question words: "what is the capital of France" is factual, not deep.
DEEP_CONVERSATION_PATTERNS = (
    # Asking the model's own view
    r"\bwhat\s+do\s+you\s+think\b",
    r"\bdo\s+you\s+think\b",
    r"\bdo\s+you\s+believe\b",
    r"\bwhat'?s\s+your\s+(take|opinion|view|stance)\b",
    r"\bwhat\s+is\s+your\s+opinion\b",
    r"\bhow\s+do\s+you\s+feel\s+about\b",
    r"\bdo\s+you\s+agree\b",
    r"\bwhat'?s\s+your\s+thoughts?\s+on\b",
    r"\byour\s+thoughts\s+on\b",
    r"\btell\s+me\s+what\s+you\s+think\b",
    # Speculation / what-ifs
    r"\bwhat\s+if\b",
    r"\bwhat\s+would\s+happen\s+if\b",
    r"\bimagine\s+if\b",
    r"\bsuppose\b",
    r"\bcould\s+it\s+be\s+that\b",
    r"\bis\s+it\s+possible\s+that\b",
    r"\bwhat\s+would\s+you\s+do\s+if\b",
    # Why / reasoning about people, the world, ideas
    r"\bwhy\s+do\s+you\s+think\b",
    r"\bwhy\s+do\s+(people|we|humans)\b",
    r"\bwhy\s+would\b",
    r"\bwhy\s+is\s+it\s+that\b",
    r"\bwhat\s+makes\s+(us|something|life|people)\b",
    # Philosophy topics
    r"\bconsciousness\b",
    r"\bfree\s+will\b",
    r"\bmeaning\s+of\s+life\b",
    r"\bwhat\s+(does\s+it\s+mean|it\s+means)\s+to\s+be\b",
    r"\bwhat\s+does\s+it\s+mean\b",
    r"\bdoes\s+god\s+exist\b",
    r"\bwhat\s+happens\s+after\s+we\s+die\b",
    r"\bare\s+we\s+alone\b",
    r"\bwhat\s+is\s+reality\b",
    r"\bwhat\s+is\s+love\b",
    r"\bwhat\s+makes\s+us\s+human\b",
    r"\bis\s+time\s+real\b",
    r"\bthe\s+nature\s+of\b",
    r"\bphilosophy\s+of\b",
    r"\bdo\s+you\s+think\s+ai\b",
    r"\bwill\s+ai\b",
    r"\bwhat\s+do\s+you\s+think\s+about\s+ai\b",
    r"\bis\s+it\s+(moral|ethical)\b",
    r"\bshould\s+we\b",
    # Ongoing thinking — the user is working through something
    r"\bi'?ve\s+been\s+thinking\b",
    r"\bbeen\s+thinking\s+about\b",
    r"\bi'?ve\s+been\s+wondering\b",
    r"\blet'?s\s+talk\s+about\b",
    r"\bcan\s+we\s+talk\s+about\b",
    r"\bi\s+want\s+to\s+talk\s+about\b",
    r"\blet'?s\s+discuss\b",
)

# Things that look open-ended but are NOT deep conversation: how-tos,
# factual lookups, and current-info questions. Checked before the deep
# patterns so "how do I fix my bike" or "what is the capital of France"
# never take the thinking-partner path.
_DEEP_EXCLUSION_PATTERNS = (
    # How-tos aimed at the user themselves ("how do I..."). "How do
    # you feel/think about..." is NOT excluded — that is a deep question.
    r"\bhow\s+(do|can|could)\s+i\b",
    r"\bhow\s+to\b",
    r"\bhow\s+do\s+you\s+(fix|install|make|build|use|set|change|do|get|run|create|write)\b",
    r"\bwhat\s+is\s+the\s+capital\b",
    r"\bwho\s+won\b",
    r"\bwhen\s+did\b",
    r"\bhow\s+many\b",
    r"\bhow\s+much\s+(does|is|does\s+it\s+cost)\b",
    r"\bwhat'?s\s+the\s+weather\b",
    r"\blatest\s+(news|score|update)\b",
    r"\bwhat\s+time\b",
    r"\bwhat\s+date\b",
    r"\bprice\s+of\b",
    r"\bsteps\s+to\b",
    r"\btutorial\b",
)


def is_deep_conversation(query: str) -> bool:
    """True when the query is an open-ended intellectual question — the
    kind of conversation the user wants the 8B thinking partner for.
    Greetings, how-tos, and factual lookups are never deep."""
    low = (query or "").strip().lower()
    if not low or len(low) < 12:
        return False
    if is_casual_greeting(low):
        return False
    if any(re.search(pat, low) for pat in _DEEP_EXCLUSION_PATTERNS):
        return False
    return any(re.search(pat, low) for pat in DEEP_CONVERSATION_PATTERNS)


class IntentRouter:
    """
    Router layer that classifies user prompts into high-level intent categories
    and executes application commands directly without invoking LLM inference.
    """

    def __init__(self, agent=None, provider=None):
        self.agent = agent
        self.provider = provider or (getattr(agent, "provider", None) if agent else None) or (getattr(agent, "ollama_client", None) if agent else None)
        self.ollama_host = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

    def get_loaded_models(self) -> list[str]:
        """Queries active in-memory resident models via provider or direct /api/ps fallback."""
        if self.provider and hasattr(self.provider, "get_loaded_models"):
            try:
                models = self.provider.get_loaded_models()
                if models:
                    return models
            except Exception:
                pass
        try:
            req = urllib.request.Request(
                f"{self.ollama_host}/api/ps",
                headers={"User-Agent": "LUMIN-Router"}
            )
            with urllib.request.urlopen(req, timeout=1.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    return [m.get("name") for m in data.get("models", []) if m.get("name")]
        except Exception:
            pass
        return []

    def get_model_capabilities(self, model_name: str = None):
        """Hook to query model capabilities from active provider or fallback logic."""
        if self.provider and hasattr(self.provider, "get_capabilities"):
            return self.provider.get_capabilities(model_name)
        if self.agent and hasattr(self.agent, "provider") and self.agent.provider:
            return self.agent.provider.get_capabilities(model_name)
        from llm.providers.ollama import OllamaProvider
        return OllamaProvider(base_url=self.ollama_host).get_capabilities(model_name)

    def classify_signals(self, query: str, has_image: bool = False, has_doc: bool = False) -> dict:
        """
        Lightweight multi-signal classifier determining modality, complexity,
        and residency preference for model routing.
        """
        clean = query.strip()
        low = clean.lower()

        # Coding signals (highest priority over generic text/writing)
        coding_indicators = (
            "def ", "class ", "import ", "from ", "function", "const ", "let ", "var ",
            "async ", "refactor", "bug", "traceback", "```", "pytest", "unit-test", "unittest",
            "write a python", "python function", "python script", "write code", "coding",
            "javascript", "typescript", "golang", "rust", "c++", "algorithm", "regex", "lambda "
        )

        # Modality detection
        if self._is_application_command(low, clean):
            modality = ModalityType.SYSTEM
        elif any(k in low for k in coding_indicators):
            modality = ModalityType.CODE
        elif has_image or any(k in low for k in ("screenshot", "image", "photo", "picture", "chart", "diagram")):
            modality = ModalityType.IMAGE_VISION
        elif has_doc or any(k in low for k in ("pdf", "document", "docx", "csv", "spreadsheet", "uploaded file", "archive", "zip", "rar", "7z", "documents", "files inside", "what's inside", "what is inside", "inside this", "what do the text documents say")):
            modality = ModalityType.DOCUMENT
        else:
            modality = ModalityType.TEXT

        # Casual greetings always take the casual path, even when they
        # contain "how"/"why" (which the length heuristic below excludes
        # from TRIVIAL). "how was your day" must never land on the
        # general-reasoning branch that picks dolphin3.
        is_casual = modality == ModalityType.TEXT and is_casual_greeting(clean)

        # Deep intellectual questions (philosophy, ideas, opinions,
        # what-ifs) take the thinking-partner path: the 8B model with
        # the deep-conversation prompt. Never a greeting, never a
        # how-to, never a factual lookup.
        is_deep = modality == ModalityType.TEXT and not is_casual and is_deep_conversation(clean)

        # Complexity detection
        words = clean.split()
        is_long = len(words) > 50
        has_multi_step = any(m in low for m in ("step 1", "first,", "then,", "compare and contrast", "detailed breakdown"))
        if is_casual:
            complexity = TaskComplexity.TRIVIAL
        elif (modality == ModalityType.CODE and (len(clean) > 200 or "refactor" in low)) or has_multi_step or (is_long and modality == ModalityType.DOCUMENT):
            complexity = TaskComplexity.COMPLEX
        elif len(words) <= 7 and modality == ModalityType.TEXT and not any(k in low for k in ("why", "explain", "how")):
            complexity = TaskComplexity.TRIVIAL
        else:
            complexity = TaskComplexity.STANDARD

        loaded_models = self.get_loaded_models()
        return {
            "modality": modality,
            "complexity": complexity,
            "casual": is_casual,
            "deep": is_deep,
            "loaded_models": loaded_models,
            "prefer_resident": len(loaded_models) > 0
        }

    def select_model_with_signals(
        self,
        signals: dict,
        installed_models: list[str],
        default_model: str = "llama3.2:3b"
    ) -> str:
        """
        Consumes modality, complexity, and loaded residency signals to select the best Ollama model.
        """
        if not installed_models:
            return default_model

        modality = signals.get("modality", ModalityType.TEXT)
        complexity = signals.get("complexity", TaskComplexity.STANDARD)
        loaded_models = signals.get("loaded_models", [])

        # Tier candidates by modality & complexity
        if modality == ModalityType.IMAGE_VISION:
            # Prefer MiniCPM-V first, then Gemma 4, then other vision fallbacks
            gemma4_installed = [m for m in installed_models if "gemma4" in m.lower()]
            candidates = [
                "minicpm-v:8b", "minicpm-v",
                "gemma4:e4b", "gemma4:12b", "gemma4"
            ] + gemma4_installed + [
                "qwen2.5vl:7b", "llava:7b", "qwen2.5vl", "llava"
            ]
        elif modality == ModalityType.CODE and complexity in (TaskComplexity.STANDARD, TaskComplexity.COMPLEX):
            candidates = ["qwen2.5-coder:7b", "codegemma:7b", "qwen2.5-coder", "qwen2.5:7b", "mistral:7b"]
        elif modality == ModalityType.DOCUMENT:
            candidates = ["phi4-mini", "qwen2.5:7b", "llama3.2:3b", "mistral:7b"]
        elif signals.get("deep"):
            # Deep intellectual conversation: the 8B thinking partner
            # ONLY. The fast 3B is too small to hold a real intellectual
            # conversation, so it sits last here — and the resident
            # shortcut in step 1 is skipped for deep turns, so a
            # resident 3B can never steal a deep question from an
            # installed 8B. Quality wins over a one-time model load.
            candidates = list(DEEP_CHAT_MODELS)
        elif signals.get("casual"):
            # Greeting / casual check-in: the 8B chat model leads
            # (Dec 16, 2026). The fast 3B proved too weak for casual
            # chat — it echoed the system-prompt rules verbatim, said
            # "I don't know" to a plain "hey", and recited its identity
            # instead of answering "tell me something new". llama3.1:8b
            # is a far better instruction follower; llama3.2:3b is the
            # fallback when 8B is not installed. dolphin3 is deliberately
            # excluded — it answers greetings with third-person meta
            # essays instead of answering.
            candidates = ["llama3.1:8b", "llama3.2:3b", "phi4-mini", "gemma3:4b"]
        elif complexity == TaskComplexity.TRIVIAL:
            # Quick chat: the 8B chat model leads (Dec 16, 2026) — same
            # reason as the casual branch. A code model must never be
            # picked for plain conversation. llama3.2:3b is the fallback
            # when 8B is not installed; dolphin3 stays only as a late
            # fallback for non-greeting trivial questions — greetings
            # never reach it (see the casual branch).
            candidates = ["llama3.1:8b", "llama3.2:3b", "dolphin3", "phi4-mini", "gemma3:4b", "qwen2.5:7b"]
        else:
            # Open-ended general chat / reasoning: the uncensored model
            # leads, like the Telegram bot — straight answers, no
            # refusals, grounded in web search when the question is
            # factual (see _handle_grounded_research_query). The
            # first-person and honesty rules still apply to dolphin3
            # (appended last in the assembled prompt). Fast 3B and 8B
            # chat models are the fallbacks when dolphin3 is not
            # installed. Casual questions never reach this branch — the
            # greeting classifier sends them to the fast casual branch.
            candidates = ["dolphin3", "llama3.2:3b", "llama3.1:8b", "qwen2.5:7b", "phi4-mini", "mistral:7b"]

        # 1. Prefer candidate already resident in VRAM — except on deep,
        # casual, and trivial turns, where quality wins: the resident
        # shortcut is skipped so a resident 3B can never steal a chat
        # question from an installed 8B (the 8B loads once and then holds
        # the thread). Same rule as deep turns, extended to chat.
        if signals.get("prefer_resident", False) and loaded_models and not signals.get("deep") and not signals.get("casual") and complexity != TaskComplexity.TRIVIAL:
            for cand in candidates:
                for loaded in loaded_models:
                    if cand in loaded and any(cand in inst for inst in installed_models):
                        for inst in installed_models:
                            if cand in inst:
                                return inst

        # 2. Match candidate against installed local models
        for cand in candidates:
            for inst in installed_models:
                if cand in inst or inst.startswith(cand):
                    return inst

        # 3. If a resident model is already loaded and no candidate matched, prefer resident
        if signals.get("prefer_resident", False) and loaded_models:
            for loaded in loaded_models:
                if loaded in installed_models:
                    return loaded

        # 4. Fallback to default baseline
        if default_model in installed_models:
            return default_model
        return installed_models[0]

    def select_model_with_reason(
        self,
        signals: dict,
        installed_models: list[str],
        default_model: str = "llama3.2:3b"
    ) -> tuple[str, str]:
        """
        Consumes modality, complexity, and loaded residency signals to select the best Ollama model
        and produces a human-readable explanation of why the model was chosen.
        """
        if not installed_models:
            return default_model, "default baseline (no local models installed)"

        modality = signals.get("modality", ModalityType.TEXT)
        complexity = signals.get("complexity", TaskComplexity.STANDARD)
        loaded_models = signals.get("loaded_models", [])

        # Tier candidates by modality & complexity
        if modality == ModalityType.IMAGE_VISION:
            gemma4_installed = [m for m in installed_models if "gemma4" in m.lower()]
            candidates = [
                "minicpm-v:8b", "minicpm-v",
                "gemma4:e4b", "gemma4:12b", "gemma4"
            ] + gemma4_installed + [
                "qwen2.5vl:7b", "llava:7b", "qwen2.5vl", "llava"
            ]
            primary_intent = "vision task"
        elif modality == ModalityType.CODE and complexity in (TaskComplexity.STANDARD, TaskComplexity.COMPLEX):
            candidates = ["qwen2.5-coder:7b", "codegemma:7b", "qwen2.5-coder", "qwen2.5:7b", "mistral:7b"]
            primary_intent = "coding task"
        elif modality == ModalityType.DOCUMENT:
            candidates = ["phi4-mini", "qwen2.5:7b", "llama3.2:3b", "mistral:7b"]
            primary_intent = "document processing"
        elif signals.get("deep"):
            # Deep intellectual conversation: the 8B thinking partner
            # only (see select_model_with_signals for why).
            candidates = list(DEEP_CHAT_MODELS)
            primary_intent = "deep conversation"
        elif signals.get("casual"):
            # Greeting / casual check-in: the 8B chat model leads
            # (Dec 16, 2026) — the fast 3B proved too weak for casual
            # chat (see select_model_with_signals for why). No dolphin3.
            candidates = ["llama3.1:8b", "llama3.2:3b", "phi4-mini", "gemma3:4b"]
            primary_intent = "casual chat"
        elif complexity == TaskComplexity.TRIVIAL:
            # Quick chat: the 8B chat model leads (see
            # select_model_with_signals).
            candidates = ["llama3.1:8b", "llama3.2:3b", "dolphin3", "phi4-mini", "gemma3:4b", "qwen2.5:7b"]
            primary_intent = "fast response"
        else:
            # Open-ended general chat / reasoning: the uncensored model
            # leads (see select_model_with_signals for why).
            candidates = ["dolphin3", "llama3.2:3b", "llama3.1:8b", "qwen2.5:7b", "phi4-mini", "mistral:7b"]
            primary_intent = "general reasoning"

        preferred_cand = candidates[0] if candidates else default_model

        # 1. Prefer candidate already resident in VRAM — except on deep,
        # casual, and trivial turns (see select_model_with_signals).
        if signals.get("prefer_resident", False) and loaded_models and not signals.get("deep") and not signals.get("casual") and complexity != TaskComplexity.TRIVIAL:
            for cand in candidates:
                for loaded in loaded_models:
                    if cand in loaded and any(cand in inst for inst in installed_models):
                        for inst in installed_models:
                            if cand in inst:
                                return inst, f"{primary_intent} → {inst} (resident in VRAM)"

        # 2. Match candidate against installed local models
        for cand in candidates:
            for inst in installed_models:
                if cand in inst or inst.startswith(cand):
                    if cand == preferred_cand:
                        return inst, f"{primary_intent} → {inst}"
                    else:
                        return inst, f"preferred {preferred_cand} missing → fallback {inst}"

        # 3. If a resident model is already loaded and no candidate matched, prefer resident
        if signals.get("prefer_resident", False) and loaded_models:
            for loaded in loaded_models:
                if loaded in installed_models:
                    return loaded, f"fallback to resident model {loaded}"

        # 4. Fallback to default baseline
        if default_model in installed_models:
            return default_model, f"fallback to default baseline {default_model}"
        return installed_models[0], f"fallback to installed model {installed_models[0]}"

    def clean_input(self, user_input: str) -> str:
        """Strip input artifacts like 'You:', '[User]:' etc and trailing punctuation."""
        if not user_input:
            return ""
        clean_input = user_input.strip()
        while True:
            new_input = re.sub(r'^(?:[Uu]?You|[Uu]ser|\[User\])\s*[:>]\s*', '', clean_input, flags=re.IGNORECASE).strip()
            if new_input == clean_input:
                break
            clean_input = new_input
        return clean_input.strip(" .!?,;:")

    def is_large_pasted_input(self, query: str) -> bool:
        """
        Detects when the user pastes large amounts of code, long raw documents, or structured data
        directly into the chat input field instead of uploading a file.
        Differentiates pasted technical assets from conversational user prompts.
        """
        if not query:
            return False
        clean = query.strip()
        if len(clean) < 350:
            return False

        # Exclude conversational prompt prefixes unless code block markers exist
        conv_prefixes = (
            "write ", "explain ", "describe ", "summarize ", "what is", "how do", "can you", "please "
        )
        is_conv_prompt = any(clean.lower().startswith(p) for p in conv_prefixes)

        # 1. Markdown code blocks (e.g. ```python ... ```)
        if "```" in clean:
            return True

        # 2. Code indicators (functions, imports, classes, types)
        code_indicators = (
            "def ", "class ", "import ", "from ", "function ", "const ", "let ", "var ",
            "return ", "public ", "private ", "void ", "async ", "select ", "where ",
            "<div", "<html", "<script", "package ", "#include", "using ", "namespace ",
            "interface ", "type ", "export ", "defun ", "struct ", "impl "
        )
        code_matches = sum(1 for marker in code_indicators if marker in clean)
        if code_matches >= 2:
            return True
        if code_matches >= 1 and not is_conv_prompt:
            return True

        # 3. High symbol density characteristic of source code / JSON / XML
        symbols = set("{}[]();=<>+*&|#")
        symbol_count = sum(1 for c in clean if c in symbols)
        if symbol_count > 20:
            return True

        # 4. Long raw document paste (>1500 chars or >25 lines without conversational question intent)
        lines = clean.splitlines()
        if len(lines) > 25 or len(clean) > 1500:
            if not is_conv_prompt:
                return True

        return False

    def classify(self, query: str) -> tuple[IntentType, dict]:
        """
        Classifies incoming user query into one of 6 core IntentTypes.
        Returns (IntentType, metadata_dict).
        """
        cleaned = self.clean_input(query)
        low = cleaned.lower()

        if not cleaned:
            signals = self.classify_signals(query)
            return (IntentType.NORMAL_CONVERSATION, {"raw_query": query, "signals": signals})

        signals = self.classify_signals(cleaned)
        base_meta = {"raw_query": cleaned, "signals": signals}

        # 0. Check for Large Pasted Code or Document Input FIRST
        if self.is_large_pasted_input(cleaned):
            base_meta["is_pasted_code_text"] = True
            return (IntentType.FILE_TASK, base_meta)

        # 1. Check for APPLICATION_COMMAND
        if self._is_application_command(low, cleaned):
            return (IntentType.APPLICATION_COMMAND, base_meta)

        # 2. Check for VOICE_TTS_TASK
        if self._is_voice_tts_task(low, cleaned):
            return (IntentType.VOICE_TTS_TASK, base_meta)

        # 3. Check for FILE_TASK
        if self._is_file_task(low, cleaned):
            return (IntentType.FILE_TASK, base_meta)

        # 4. Check for WRITING_TASK
        if self._is_writing_task(low, cleaned):
            return (IntentType.WRITING_TASK, base_meta)

        # 5. Check for BROWSER_TASK
        if self._is_browser_task(low, cleaned):
            return (IntentType.BROWSER_TASK, base_meta)

        # Default fallback to NORMAL_CONVERSATION
        return (IntentType.NORMAL_CONVERSATION, base_meta)

    def route(self, query: str) -> tuple[bool, str | None]:
        """
        Routes prompt queries and intercepts application control commands directly.
        Returns (is_intercepted: bool, result_output: str | None).
        """
        intent_type, metadata = self.classify(query)
        if intent_type == IntentType.APPLICATION_COMMAND:
            result = self.execute_application_command(query, metadata)
            return True, result
        return False, None

    def _is_workspace_listing_query(self, low: str, raw: str = "") -> bool:
        """Determines if query is asking to list workspace files or inspect local modules."""
        if not low:
            return False
        clean_low = low.strip().lower()

        # EXCLUDE any question that asks for importance ranking or reasons
        if any(phrase in clean_low for phrase in (
            "important", "most important", "key files", "main files",
            "critical", "central", "rank", "ranking", "why", "reason",
            "with a short reason", "short bullets only"
        )):
            return False

        # Exclude explicit uploaded document analysis
        if any(phrase in clean_low for phrase in (
            "summarize this document", "summarize the document", "summarize this file", "summarize the file",
            "analyze this file", "analyze the file", "analyze this document", "analyze the document",
            "uploaded document", "uploaded file", "this document", "these files", "these documents",
            "archive", "this archive", "the archive", "uploaded archive", "inside this", "inside the archive",
            "what's inside", "what is inside", "what files are inside", "what files are in this",
            "what do the text documents say", "what do the files say", "what do the documents say",
            "documents say", "files say", "what do the", "what are the files", "contents of", "list the contents"
        )):
            return False

        workspace_phrases = (
            "list the files", "list files", "list directory", "list workspace",
            "list project files", "list the project files",
            "show project files", "show the project files",
            "project files", "project file list", "project file listing",
            "files in this project", "files in the project",
            "what files are in this project", "what files are in the project",
            "which files are in this project", "which files are in the project",
            "show workspace", "what files are here", "what files exist",
            "show files in workspace", "list current directory", "show directory",
            "directory contents", "workspace contents", "files in current workspace",
            "files in the current workspace", "files in workspace", "workspace files",
            "list all files", "show all files", "what files are in"
        )
        if any(phrase in clean_low for phrase in workspace_phrases):
            return True

        if re.search(r'\b(?:list|show|display|get)\s+(?:all\s+)?(?:the\s+)?files\b', clean_low):
            return True
        if re.search(r'\b(?:list|show|display|get)\s+(?:the\s+)?(?:workspace|directory|folder)\b', clean_low):
            return True
        if re.search(r'\bwhat\s+files\b', clean_low) and any(w in clean_low for w in ("here", "workspace", "directory", "folder", "current", "exist")):
            return True

        return False

    # Tokens that can plausibly name a model target for the fuzzy
    # "set/switch/lock <target>" pattern: a real model name carries a
    # digit or name punctuation, or is a known brain/alias word.
    # Plain English objects ("a", "the", "reminder") never qualify —
    # "set a reminder" used to classify as a model command (Dec 17,
    # 2026 question-vs-command audit).
    _MODEL_TARGET_WORDS = frozenset({
        "cloud_brain", "cloud", "auto", "router", "gemini", "chatgpt",
        "openai", "claude", "anthropic", "llama", "qwen", "phi",
        "minicpm", "dolphin", "mistral", "gemma", "deepseek",
    })

    @classmethod
    def _plausible_model_target(cls, token: str) -> bool:
        t = (token or "").strip().lower()
        if not t:
            return False
        if t in cls._MODEL_TARGET_WORDS:
            return True
        return any(ch.isdigit() or ch in ":._-" for ch in t)

    def _is_application_command(self, low: str, raw: str) -> bool:
        """Determines if prompt is an administrative/application control command."""
        # Question-shaped turns (Dec 17, 2026): a how-to or wh-
        # question is ANSWERED, not executed. The fuzzy state-changing
        # patterns below (model switching, TTS toggles, theme
        # changes, mode toggles) are guarded with this flag; the
        # exact-match info commands (status, capabilities, hardware
        # profile, model info) intentionally still classify, because
        # their "execution" IS the answer — a report.
        _is_question = bool(re.match(
            r"^(?:how|what|what's|who|whom|whose|when|where|why|which)\b",
            low))
        # Help & System commands
        if low in ("help", "?", "exit", "quit", "status", "show status", "agent status", "system status", "diagnostics"):
            return True

        # Workspace File Listing & Module Inspection commands
        if self._is_workspace_listing_query(low, raw):
            return True

        # Capability reporting commands
        if self._is_capabilities_query(low):
            return True

        # Hardware & System Profile / Resource Governor commands
        if self.agent and hasattr(self.agent, "_is_hardware_diagnostic_scenario_query") and self.agent._is_hardware_diagnostic_scenario_query(low):
            return True
        if any(kw in low for kw in (
            "hardware profile", "system profile", "hardware status", "system class",
            "resource governor", "resource_governor", "hardware specs", "system specs",
            "hardware diagnostics", "resource governor matrix", "hardware matrix"
        )):
            return True
        if re.search(r'\b(hardware\s+profile|system\s+profile|hardware\s+status|hardware\s+specs|system\s+specs|system\s+class|resource\s+governor)\b', low):
            return True
        if re.search(r'\b(hardware|system|ram|vram|gpu)\b', low) and any(w in low for w in ("profile", "status", "class", "specs", "governor", "summarize", "current", "running", "instance", "vram", "ram", "gpu")):
            return True

        # Model commands
        if low in ("models", "list models", "show models", "available models", "get models", "list all models"):
            return True
        if low in ("show current model", "current model", "active model", "what model", "which model", "show model", "get model", "check model", "what model are you using"):
            return True
        if low in ("switch model", "change model", "switch to another model", "change to another model", "use another model", "next model", "swap model", "rotate model"):
            return True
        if low.startswith("model ") or low == "model" or low == "model auto":
            return True
        # Fuzzy switch patterns: never on a question form ("how do I
        # change the model?" used to classify as a command and the
        # executor ROTATED the locked model), and the bare-target
        # pattern only when the captured token plausibly names a
        # model ("set a reminder" captured "a").
        if not _is_question and re.search(r'\b(?:switch|change|set|toggle|rotate|swap|use)\b.*\bmodel\b', low):
            return True
        if not _is_question:
            _target_match = re.search(r'\b(?:switch|change|set|lock)\s+(?:model\s+)?(?:to\s+)?([a-z0-9_.:\-]+)\b', low)
            if _target_match and self._plausible_model_target(_target_match.group(1)):
                return True
        if not _is_question and re.search(r'\b(?:switch\s+to|change\s+to|use)\s+(?:the\s+)?([a-z0-9_.:\-]+)\s+model\b', low):
            return True

        # TTS & Voice Engine commands
        if low in ("tts on", "tts off", "tts full", "tts short", "tts confirmations", "enable tts", "disable tts", "turn on tts", "turn off tts", "toggle tts", "mute speech", "stop speaking replies", "short mode", "confirmation mode", "short confirmation", "brief replies"):
            return True
        if low.startswith("tts ") or low == "tts":
            return True
        # Phrase-based TTS/voice patterns: never on a question form
        # (Dec 17, 2026) — "how do I turn off TTS?" asks how; it must
        # not toggle speech. The exact-match list above is unaffected.
        if not _is_question and re.search(r'\b(?:enable|disable|turn\s+on|turn\s+off|toggle|mute|stop)\s+(?:tts|speech|voice)\b', low):
            return True
        if not _is_question and re.search(r'\b(?:short\s+confirmation|short\s+mode|confirmation\s+mode|tts\s+short|brief\s+replies|short\s+tts|short\s+action\s+confirmations|tts\s+confirmations)\b', low):
            return True
        if not _is_question and re.search(r'\b(?:full\s+tts|full\s+responses|tts\s+full|full\s+spoken\s+responses|full\s+tts\s+mode|full\s+mode)\b', low):
            return True
        if not _is_question and re.search(r'\b(?:tts\s+off|mute\s+speech|stop\s+speaking|stop\s+speaking\s+replies|mute\s+tts|disable\s+tts|turn\s+off\s+tts|disable\s+speech|mute\s+voice)\b', low):
            return True
        if not _is_question and "tts" in low and any(w in low for w in ("mode", "short", "full", "off", "on", "confirmation", "confirmations", "speak", "mute")):
            return True
        if not _is_question and ("speak" in low or "speech" in low or "voice" in low) and any(w in low for w in ("short confirmation", "brief replies", "mute speech", "stop speaking", "full responses", "confirmation mode")):
            return True
        if not _is_question and (re.search(r'\b(?:change|switch|set|use)\s+tts\s+engine\b', low) or re.search(r'\b(?:tts\s+engine|engine)\s+(?:to\s+)?(local_piper|piper|native|os_native|edge_tts|edge|cloud|auto|automatic)\b', low)):
            return True
        if low.startswith("voice ") or low in ("voice list", "list voices", "show voices", "supported voices"):
            return True
        if not _is_question and re.search(r'\b(?:change|switch|set)\s+(?:tts\s+)?voice\b', low):
            return True

        # Bare config assignments typed as chat (e.g. "auto_play_tts=true") must
        # never reach the LLM — a code model will hallucinate a video context
        # around them. Treat them as TTS config commands.
        if re.match(r'^(auto_play_tts|auto_tts|tts)\s*=\s*(true|false|on|off|1|0)$', low):
            return True

        # System Prompt & Memory meta commands
        if low in ("reset system prompt", "clear system prompt", "system prompt", "show system prompt", "get system prompt"):
            return True
        if re.match(r"^set\s+system[_\-\s]+prompt", low):
            return True
        if low in ("forget", "clear memory", "wipe memory", "reset memory"):
            return True

        # MCP Commands
        if low in ("mcp", "mcp status", "mcp info", "enable mcp", "disable mcp", "mcp on", "mcp off", "turn on mcp", "turn off mcp"):
            return True

        # Mode & Config toggles
        if low in ("/dev", "developer mode on", "developer mode", "dev mode"):
            return True
        if low in ("mode", "input mode", "change mode", "switch mode", "typing mode", "voice mode", "speak mode"):
            return True
        if low.startswith("dryrun ") or low.startswith("auto ") or (not _is_question and ("unrestricted" in low or "sandbox" in low)):
            return True
        if "auto_launch_wake" in low or "auto_stop_sleep" in low:
            return True

        # Theme & Visualizer commands. Question forms are answered,
        # not executed (Dec 17, 2026): "how do I change the theme?"
        # must not classify as a theme command.
        if not _is_question and any(kw in low for kw in ("change theme", "set theme", "switch theme", "toggle theme", "theme cyber", "theme matrix", "theme dark", "theme light", "visualizer shape", "set visualizer")):
            return True
        if not _is_question and re.search(r'\b(?:change|set|switch|toggle)\s+(?:the\s+)?(?:theme|visualizer|shape)\b', low):
            return True
        if not _is_question and re.search(r'\btheme\s+(?:to\s+)?(cyber|matrix|neon|dark|light|sunset|ocean|emerald|rose|monochrome)\b', low):
            return True

        # Pure desktop app launch or close commands (e.g. "open notepad", "close chrome")
        if re.search(r"^\s*(?:please\s+)?(?:launch|run|open|start|close|quit|stop|terminate|kill)\s+(chrome|firefox|edge|notepad|calculator|calc|cmd|powershell|word|excel|vscode|code|paint|spotify|explorer)\s*$", low):
            return True

        # Script and file execution commands (e.g. "Run lumin_test.py on my Desktop", "python script.py")
        if self._is_run_file_command(low, raw):
            return True

        return False

    def _is_run_file_command(self, low: str, raw: str) -> bool:
        """Determines if the query is an execution/run command for a script or program file."""
        if any(prefix in low for prefix in ("how do i run", "how to run", "how can i run", "explain how to run", "tutorial", "what is", "why")):
            return False
        if any(kw in low for kw in ("create a", "write a", "generate a", "make a")) and not any(v in low for v in ("then run", "and run", "and execute")):
            return False
        # Explicit run / execute keywords with script or file extension
        if re.search(r'\b(?:run|execute|exec|launch|start)\s+(?:the\s+)?(?:python\s+)?(?:file|script|program)?\s*[\'"]?([a-zA-Z0-9_\-\./\\]+\.(?:py|sh|bat|cmd|ps1|js|ts))\b', low):
            return True
        if re.search(r'\b(?:run|execute|exec)\s+(?:the\s+)?python\s+file\b', low):
            return True
        if re.search(r'\b(?:run|execute|exec)\s+.*?\b(?:script|program|\.py|\.sh|\.bat|\.ps1)\b', low):
            return True
        if re.match(r'^\s*(?:python|python3)\s+([a-zA-Z0-9_\-\./\\]+)', low):
            return True
        return False

    def _is_voice_tts_task(self, low: str, raw: str) -> bool:
        if self.agent and hasattr(self.agent, "_detect_voice_launch_intent") and self.agent._detect_voice_launch_intent(raw):
            return True
        if self.agent and hasattr(self.agent, "_detect_voice_shutdown_intent") and self.agent._detect_voice_shutdown_intent(raw):
            return True
        return False

    def _is_capabilities_query(self, low: str) -> bool:
        if hasattr(self.agent, "_is_capabilities_query"):
            return self.agent._is_capabilities_query(low)

        if any(prefix in low for prefix in ("how do i", "how to", "explain", "example", "tutorial", "implement", "write code")):
            return False

        low_clean = re.sub(r'\(.*?\)', '', low).strip()

        exact_phrases = (
            "capabilities", "capability", "show capabilities", "capability status",
            "capability report", "capabilities report", "list capabilities", "check capabilities",
            "current capabilities", "capability matrix", "capabilities matrix",
            "status report of current capabilities", "status report of capabilities",
            "status of current capabilities", "status of capabilities",
            "capabilities summary", "capability summary", "report of current capabilities",
            "status report on current capabilities", "status report on capabilities",
            "current capability status", "capabilities status report"
        )
        if low_clean in exact_phrases or low in exact_phrases:
            return True

        if re.search(r'\b(?:status\s+report|report|matrix|status|summary)\s+(?:of|on)?\s*(?:current\s+)?capabilit(?:ies|y)\b', low_clean):
            return True

        if re.search(r'\b(?:current\s+)?capabilit(?:ies|y)\s+(?:status|report|matrix|summary)\b', low_clean):
            return True

        if "capabilit" in low:
            if any(w in low for w in ("status", "report", "matrix", "summary", "list", "show", "check", "display", "current", "what are", "overview")):
                return True

        return False

    def _is_writing_task(self, low: str, raw: str) -> bool:
        # Local file analysis / document analysis / summarize / spreadsheet / presentation / video queries are FILE_TASK, not WRITING_TASK
        if self._is_file_task(low, raw):
            return False
        if any(kw in low for kw in ("summarize file", "summary of file", "analyze file", "analyze document", "what does this say", "what does it say", "compare files", "compare documents", "compare these", "spreadsheet", "excel", "sheet", "salaries", "salary", "employees", "presentation", "powerpoint", "slides", "slide", "pptx", "ppt", "video", "videos", "clip", "movie", "recording", "mp4", "webm", "mkv", "avi")):
            return False
        if self.agent and hasattr(self.agent, "_find_local_source_file_target") and self.agent._find_local_source_file_target(raw):
            return False
        if any(w in low for w in ("notepad", "word", "docx")) and any(w in low for w in ("write", "type", "draft", "compose", "paste", "note", "generate", "create", "save")):
            return True
        if re.search(r'^\s*(?:please\s+)?(?:write|draft|type|compose|generate|create)\s+.*(?:in|into|to|on|as)\s+(?:a\s+)?(?:notepad|word|document|text\s+file)\b', low):
            return True
        if re.search(r'\b(?:save\s+(?:it\s+)?as\s+(?:a\s+)?document|create\s+(?:a\s+)?document|save\s+(?:to\s+)?document)\b', low):
            return True
        if re.search(r'\b(?:generate|write|draft|compose|create|explain)\s+.*?\b(?:paragraphs?|words?|essay|report|chapter|story|article|document|paper|documentation|biography|novel|poem|screenplay|summary)\b', low):
            return True
        return False

    def _is_file_task(self, low: str, raw: str) -> bool:
        # Conversation-summary requests must never be classified as FILE_TASK
        if self.agent and hasattr(self.agent, "_is_conversation_summary_request"):
            if self.agent._is_conversation_summary_request(raw) or self.agent._is_conversation_summary_request(low):
                return False
	# Never treat "important / key / main files in this project" as a document task
        if any(phrase in low for phrase in (
            "important files", "most important files", "key files", "main files",
            "critical files", "central files", "rank the", "ranking",
            "short bullets only", "with a short reason"
        )) and any(w in low for w in ("project", "codebase", "repository", "repo", "workspace")):
            return False

        # Check for local source file analysis / explanation requests
        analysis_verbs = (
            "explain", "structure", "summarize", "summary", "describe", "description",
            "what does", "what's in", "what is in", "what is", "analyze", "analysis", "overview",
            "breakdown", "details", "show", "read", "parse", "inspect", "purpose of", "purpose",
            "understanding", "how does", "tell me about", "walkthrough", "walk through",
            "outline", "contents", "list"
        )

        if self.agent and hasattr(self.agent, "_find_local_source_file_target"):
            target_file = self.agent._find_local_source_file_target(raw)
            if target_file:
                return True

        # Check if session uploads are available (e.g. spreadsheet, PDF, docx, presentation in upload pipeline)
        has_session_uploads = False
        if self.agent and hasattr(self.agent, "upload_pipeline") and self.agent.upload_pipeline:
            has_session_uploads = bool(getattr(self.agent.upload_pipeline, "metadata_store", None) or getattr(self.agent, "last_analyzed_file", None))

        if has_session_uploads:
            spreadsheet_doc_terms = (
                "spreadsheet", "excel", "sheet", "sheets", "table", "data", "rows", "columns",
                "employee", "employees", "salary", "salaries", "department", "departments",
                "document", "documents", "file", "files", "pdf", "docx", "archive",
                "presentation", "presentations", "powerpoint", "slides", "slide", "deck", "pptx", "ppt", "topic", "topics",
                "video", "videos", "clip", "movie", "recording", "keyframes", "mp4", "webm", "mkv", "avi"
            )
            if any(term in low for term in spreadsheet_doc_terms):
                return True

        if any(v in low for v in analysis_verbs):
            if any(ext in low for ext in (
                ".py", ".js", ".ts", ".tsx", ".jsx", ".md", ".json", ".csv", ".txt",
                ".html", ".css", ".sh", ".bat", ".cpp", ".c", ".h", ".java", ".go",
                ".rs", ".yaml", ".yml", ".log", ".doc", ".docx", ".pdf", ".xlsx", ".xls", ".pptx", ".ppt",
                ".mp4", ".webm", ".mkv", ".avi", ".mov", ".flv", ".wmv"
            )):
                return True
            if self.agent and hasattr(self.agent, "tool_registry") and self.agent.tool_registry:
                for w in raw.split():
                    clean_w = w.strip("'\".,()!?:;")
                    if clean_w and os.path.isfile(self.agent.tool_registry._resolve_path(clean_w)):
                        return True
            else:
                for w in raw.split():
                    clean_w = w.strip("'\".,()!?:;")
                    if clean_w and os.path.isfile(clean_w):
                        return True

        # Document / File analysis & summarize intents
        simple_doc_phrases = (
            "like a baby", "like i'm a baby", "like i am a baby", "like i'm 5", "like i'm five",
            "like a 5 year old", "eli5", "important parts simply", "read the whole thing",
            "tell me the important parts", "summarize this", "summarize pdf", "read this pdf",
            "explain this pdf", "what does this pdf say", "explain this document"
        )
        if any(sp in low for sp in simple_doc_phrases) and any(w in low for w in ("summarize", "read", "explain", "tell", "pdf", "doc", "document", "file", "thing", "baby", "5", "parts")):
            return True

        if any(kw in low for kw in (
            "summarize file", "summarize document", "analyze file", "analyze document",
            "what does this file say", "what does this document say", "what does it say in the document",
            "what's in this file", "what is in this document", "compare these files", "compare files",
            "compare documents", "explain file", "explain document", "document analysis", "file analysis",
            "what does this say", "what does it say", "summarize this document", "analyze this file", "compare these",
            "summarize this", "read this", "explain this", "read the whole thing", "tell me what this says",
            "the spreadsheet", "the excel", "in the spreadsheet", "in the sheet", "from the spreadsheet"
        )):
            return True
        if ("summarize" in low or "analyze" in low or "read" in low or "explain" in low or "list" in low) and any(w in low for w in ("document", "documents", "file", "files", "pdf", "docx", "xlsx", "xls", "spreadsheet", "sheet", "uploaded", "attachment", "attached file", "this", "it", "whole thing")):
            return True
        if re.search(r"\b(?:remind\s+me|set\s+(?:a\s+)?reminder|schedule)\b", low):
            return True
        if ("process" in low or "processes" in low or "tasklist" in low) and ("list" in low or "show" in low or "running" in low or "top" in low or "ram" in low):
            return True
        if re.match(r"^(?:read|view|print)\s+(?:file\s+)?([^\s]+\.[a-zA-Z0-9]+)$", low):
            return True
        if "screenshot" in low or "capture screen" in low:
            return True
        return False

    def _is_temporal_historical_query(self, low: str, raw: str = "") -> bool:
        """
        Detects open-ended temporal, on-this-day, and historical research queries such as:
        - 'Go throughout time and find a historical event that’s significant to today’s date'
        - 'What important historical event happened on this day?'
        - 'Tell me something significant that happened on today’s date in history'
        - 'What happened on this day in history?'
        - 'Historical event significant to today'
        """
        if not low:
            return False
        clean = low.strip().lower()

        # Direct simple date/time requests are answered by runtime context, not research
        if re.search(r"^(?:what(?:'s|\s+is)\s+(?:today(?:'s)?\s+)?(?:the\s+)?date|current\s+date|today(?:'s)?\s+date|what\s+date\s+is\s+it)\b", clean):
            return False

        # 1. Direct explicit phrases
        explicit_phrases = (
            "this day in history", "today in history", "on this day in history",
            "happened on this day", "happened today in history", "happened on today's date",
            "happened on today", "occurred on this day", "occurred today in history",
            "occurred on today's date", "took place on this day", "took place today in history",
            "significant to today's date", "significant to today", "significant event on this day",
            "historical event on this day", "historical event that happened today",
            "moment in history today", "what happened on this day", "what happened today in history"
        )
        if any(p in clean for p in explicit_phrases):
            return True

        # 2. Combinations of historical/time cues + date/today anchor + event/fact request
        has_history_word = any(h in clean for h in ("historical", "history", "throughout time", "through time", "in history", "milestone in history", "moment in history"))
        has_temporal_anchor = any(t in clean for t in ("today", "this day", "current date", "today's date", "on this date", "significant to today", "throughout time"))
        has_event_word = any(e in clean for e in ("event", "events", "happened", "occurred", "took place", "significant", "significance", "famous", "milestone", "fact", "facts", "find", "tell me"))

        if has_history_word and has_temporal_anchor and has_event_word:
            return True

        # 3. "go throughout time and find" or similar exploratory history requests
        if ("throughout time" in clean or "through time" in clean or "back in time" in clean) and (has_event_word or "history" in clean or "event" in clean):
            return True

        # 4. Regex for queries like "what [important/significant] [historical] event ... today/this day"
        if re.search(r"\b(?:what|tell\s+me|find|give\s+me|show)\b.*\b(?:event|happened|occurred)\b.*\b(?:today|this\s+day|today's\s+date)\b", clean):
            return True

        return False

    def is_temporal_historical_query(self, query: str) -> bool:
        """Public helper to identify temporal/historical research queries."""
        return self._is_temporal_historical_query((query or "").lower(), query)

    def _is_browser_task(self, low: str, raw: str) -> bool:
        if self._is_temporal_historical_query(low, raw):
            return True
        if any(kw in low for kw in ("youtube", "amazon", "ebay", "bestbuy", "expedia", "walmart", "target", "github", "reddit", "tab", "tabs", "browser", "website", "web page", "scrape")):
            return True
        if re.search(r"(?:reddit\.com/r/|/r/|r/)([A-Za-z0-9_]+)", low):
            return True
        if re.search(r"^\s*(?:please\s+)?(?:search|google|look\s+up|find)\s+", low) and not ("file" in low or "process" in low):
            return True
        if "http://" in low or "https://" in low or "www." in low:
            return True
        return False

    def execute_application_command(self, query: str, intent_data: dict = None) -> str:
        """
        Executes an application command directly on the agent instance.
        RETURNS result string without invoking LLM inference.
        """
        if not self.agent:
            try:
                from core.agent import LuminAgent
                self.agent = LuminAgent()
            except Exception as e:
                return f"Error: Agent instance not bound to IntentRouter ({e})."

        cleaned = self.clean_input(query)
        low = cleaned.lower()

        # Workspace File Listing & Module Inspection
        if self._is_workspace_listing_query(low, cleaned) or (intent_data and intent_data.get("is_workspace_listing")):
            if hasattr(self.agent, "_handle_workspace_listing_command"):
                return self.agent._handle_workspace_listing_command(cleaned)

        # 1. Capabilities report
        if self._is_capabilities_query(low):
            if hasattr(self.agent, "_handle_capabilities_command"):
                return self.agent._handle_capabilities_command()
            elif hasattr(self.agent, "capabilities") and self.agent.capabilities:
                self.agent.capabilities.refresh()
                return self.agent.capabilities.get_summary_report()
            return "CapabilityRegistry is not initialized on LuminAgent."

        # 2. Hardware Profile & Resource Governor summary
        if hasattr(self.agent, "_is_hardware_diagnostic_scenario_query") and self.agent._is_hardware_diagnostic_scenario_query(low):
            return self.agent._diagnose_hardware_scenario(query)
        if hasattr(self.agent, "_is_hardware_profile_query") and self.agent._is_hardware_profile_query(low):
            return self.agent._handle_hardware_profile_command()

        # 3. Status reporting
        if low in ("status", "show status", "agent status", "system status", "diagnostics"):
            return self.agent._handle_meta_command("status")

        # 3. Model Management Commands
        if low in ("models", "list models", "show models", "available models", "get models", "list all models"):
            return _tool_result_to_display(self.agent.tool_registry.execute_tool("list_models"))

        if low in ("show current model", "current model", "active model", "what model", "which model", "show model", "get model", "check model", "what model are you using"):
            curr = self.agent.force_model or "Auto-Routing (Optimized)"
            local_mods = self.agent._fetch_local_models()
            avail_str = ", ".join(local_mods) if local_mods else "None detected. No Ollama models installed. Run: ollama pull llama3.2:3b"
            return f"Active locked model: {curr}\nAvailable local models: {avail_str}"

        if low in ("model auto", "unlock model", "reset model"):
            self.agent.force_model = None
            self.agent._save_config()
            return "AI routing model selection unlocked. LUMIN will automatically route queries again."

        # Model switching logic. Defense in depth (Dec 17, 2026): a
        # question form never switches or rotates the model, even if
        # it reaches this executor without classification — "how do I
        # change the model?" used to land here and ROTATE the lock.
        _is_question_form = bool(re.match(
            r"^(?:how|what|what's|who|whom|whose|when|where|why|which)\b",
            low))
        is_model_switch_req = (
            low in ("switch model", "change model", "switch to another model", "change to another model", "use another model", "next model", "swap model", "rotate model")
            or (bool(re.search(r'\b(?:switch|change|set|toggle|rotate|swap|use)\b.*\bmodel\b', low)) and not _is_question_form)
            or low.startswith("model ")
        )

        if is_model_switch_req:
            local_mods = self.agent._fetch_local_models()

            # Check if specific model target name was given in command
            target_model = None
            if low.startswith("model "):
                target_model = cleaned[6:].strip()
                if target_model.lower().startswith("switch "):
                    target_model = target_model[7:].strip()
                elif target_model.lower().startswith("to "):
                    target_model = target_model[3:].strip()
            else:
                # 1. Direct regex match for explicit model target (e.g. "switch model to qwen2.5-coder:7b")
                explicit_match = re.search(r'\b(?:switch|change|set|lock|use)\s+(?:model\s+)?(?:to\s+)?([a-z0-9_.:\-]+)', low)
                if explicit_match:
                    candidate = explicit_match.group(1).strip()
                    if candidate not in ("another", "different", "a", "the", "model", "next", "new"):
                        target_model = candidate

                # 2. Look for target model in prompt matching local_mods
                if not target_model:
                    for m in local_mods:
                        if m.lower() in low:
                            target_model = m
                            break
                # 3. Check common alias keywords like qwen, llama, phi
                if not target_model:
                    aliases = {
                        "qwen": "qwen2.5-coder:7b",
                        "coding": "qwen2.5-coder:7b",
                        "coder": "qwen2.5-coder:7b",
                        "code": "qwen2.5-coder:7b",
                        "llama": "llama3.2:3b",
                        "phi": "phi4-mini",
                        "minicpm": "minicpm-v:8b"
                    }
                    for alias_kw, real_mod in aliases.items():
                        if alias_kw in low:
                            target_model = real_mod
                            break

            if target_model:
                # Cloud Brain locks are NOT Ollama models (Dec 16, 2026):
                # "cloud_brain:gemini" once flowed into the auto-pull
                # below, so Ollama tried to download a model literally
                # named "cloud_brain:gemini" and failed with a manifest
                # error that was shown to the user. A cloud target only
                # ever routes to the cloud brain connector — it must
                # never reach local model handling or a pull.
                _tl = target_model.lower()
                _provider_aliases = {
                    "gemini": "gemini", "chatgpt": "openai",
                    "openai": "openai", "claude": "anthropic",
                    "anthropic": "anthropic",
                }
                _cloud_provider = None
                if _tl.startswith("cloud_brain:"):
                    _cloud_provider = _tl.split(":", 1)[1].strip()
                elif _tl in ("cloud_brain", "cloud brain", "cloudbrain", "cloud"):
                    _cloud_provider = ""  # bare lock: configured default provider
                elif _tl in _provider_aliases:
                    _cloud_provider = _provider_aliases[_tl]
                if _cloud_provider is not None:
                    if _cloud_provider and _cloud_provider not in ("gemini", "openai", "anthropic"):
                        return (f"'{target_model}' isn't a cloud provider I know — "
                                "pick Gemini, ChatGPT or Claude, or a local model name.")
                    self.agent.force_model = (
                        f"cloud_brain:{_cloud_provider}" if _cloud_provider else "cloud_brain"
                    )
                    if hasattr(self.agent, "_enable_cloud_brain_for_lock"):
                        self.agent._enable_cloud_brain_for_lock()
                    self.agent._save_config()
                    if hasattr(self.agent, "_cloud_target"):
                        _prov, _mdl = self.agent._cloud_target()
                    else:
                        _prov, _mdl = (_cloud_provider or "gemini"), ""
                    _disp = {"gemini": "Gemini", "openai": "ChatGPT",
                             "anthropic": "Claude"}.get(_prov, "Gemini")
                    return (f"Model locked to Cloud Brain ({_disp} {_mdl}). "
                            f"Conversational questions go to {_disp} when online; "
                            "tasks that need local tools stay local, and if the "
                            "cloud brain is unavailable, the local model answers "
                            "and says why.")
                if target_model.lower() in ("auto", "router", "auto-router", "smart router"):
                    self.agent.force_model = None
                    self.agent._save_config()
                    return "AI routing model selection unlocked. LUMIN will automatically route queries again."
                else:
                    if ("if available" in low or "if installed" in low or "if present" in low) and target_model not in local_mods:
                        curr_st = self.agent.force_model or "Auto-Routing (Optimized)"
                        reason = "0 local Ollama models are installed (Offline / Deterministic Tool Mode)" if not local_mods else f"installed local models are: {', '.join(local_mods)}"
                        return f"Coding model target '{target_model}' is not available because {reason}. Active router state: {curr_st}."

                    self.agent.force_model = target_model
                    self.agent._save_config()
                    resp = f"LUMIN model target locked to: {target_model}."

                    if target_model not in local_mods and not target_model.lower().startswith("cloud_brain"):
                        resp += f"\n[Ollama Auto-Pull] Target model '{target_model}' is not currently installed locally. Initiating background download..."
                        import threading
                        threading.Thread(target=self.agent.auto_pull_model, args=(target_model, False), daemon=True).start()

                    return resp

            # No specific target model specified -> Rotate to next available local model
            if local_mods:
                curr = self.agent.force_model
                if curr in local_mods:
                    curr_idx = local_mods.index(curr)
                    next_model = local_mods[(curr_idx + 1) % len(local_mods)]
                else:
                    next_model = local_mods[0]
                self.agent.force_model = next_model
                self.agent._save_config()
                return f"LUMIN model target switched to: {next_model}."
            else:
                curr_st = self.agent.force_model or "llama3.2:3b"
                return f"Active model target is '{curr_st}'. No additional local Ollama models detected to switch to."

        # 4. TTS Engine & Mode Commands
        if re.search(r'\b(?:change|switch|set|use)\s+tts\s+engine\b', low) or re.search(r'\b(?:tts\s+engine|engine)\s+(?:to\s+)?(local_piper|piper|native|os_native|edge_tts|edge|cloud|auto|automatic)\b', low):
            target_engine = "auto"
            if "auto" in low or "automatic" in low:
                target_engine = "auto"
            elif "native" in low or "os_native" in low:
                target_engine = "os_native"
            elif "edge" in low or "cloud" in low:
                target_engine = "edge_tts"
            elif "piper" in low:
                target_engine = "local_piper"

            cfg = self.agent.tool_registry._get_config()
            cfg["tts_engine"] = target_engine
            self.agent.tool_registry._save_config(cfg)
            if hasattr(self.agent, "local_tts") and self.agent.local_tts:
                self.agent.local_tts.engine_type = target_engine
                self.agent.local_tts.config = cfg
            return f"TTS synthesis engine updated to: {target_engine}."

        # Bare config assignment typed as chat (e.g. "auto_play_tts=true"):
        # apply it as a TTS setting instead of sending it to the LLM.
        cfg_assign = re.match(r'^(auto_play_tts|auto_tts|tts)\s*=\s*(true|false|on|off|1|0)$', low)
        if cfg_assign:
            val = cfg_assign.group(2) in ("true", "on", "1")
            self.agent.tts_enabled = val
            self.agent.tts_mode = "full" if val else "off"
            self.agent._save_config()
            return f"TTS speech output turned {'ON' if val else 'OFF'} (auto_play_tts={'true' if val else 'false'})."

        if low in ("tts on", "enable tts", "turn on tts", "toggle tts") or low == "tts 1" or low == "tts true":
            self.agent.tts_enabled = True
            self.agent.tts_mode = "full"
            self.agent._save_config()
            return "TTS speech output turned ON (Full responses mode)."

        if low in ("tts off", "disable tts", "turn off tts") or low == "tts 0" or low == "tts false":
            self.agent.tts_enabled = False
            self.agent.tts_mode = "off"
            self.agent._save_config()
            return "TTS speech output turned OFF."

        if low.startswith("tts ") or low == "tts":
            return self.agent._handle_meta_command(cleaned)

        if (
            low.startswith("voice ")
            or low.startswith("set voice ")
            or low.startswith("change voice ")
            or low.startswith("switch voice ")
            or low in ("voice list", "list voices", "show voices")
            or re.search(r'\b(?:change|switch|set)\s+(?:tts\s+)?voice\b', low)
        ):
            return self.agent._handle_meta_command(cleaned)

        # 5. System Prompt & Memory commands
        if low in ("reset system prompt", "clear system prompt", "system prompt", "show system prompt", "get system prompt") or re.match(r"^set\s+system[_\-\s]+prompt", low):
            return self.agent._handle_meta_command(cleaned)

        if low in ("forget", "clear memory", "wipe memory", "reset memory"):
            return self.agent._handle_meta_command("forget")

        # 6. MCP Commands
        if "mcp" in low:
            return self.agent._handle_meta_command(cleaned)

        # Developer Mode command trigger
        if low in ("/dev", "developer mode on", "developer mode", "dev mode"):
            return "DEVELOPER MODE ACTIVE. Full reasoning architecture, complete code output, and senior-engineer standards are now enforced."

        # 7. Other meta / config commands
        res = self.agent._handle_meta_command(cleaned)
        if res is not None:
            return res

        res_direct = self.agent._execute_direct_command(cleaned)
        if res_direct is not None:
            return res_direct

        return f"Application command executed for query: '{cleaned}'"