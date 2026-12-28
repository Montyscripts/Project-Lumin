import os
import sys
import json
from typing import Any, Optional, List, Dict, Union
import time
import datetime
import shutil
import re
import csv
import io
import logging
import platform
import webbrowser
import html
import base64
import urllib.parse
import urllib.request
from tools.youtube_tool import youtube_search_and_play
from pathlib import Path
from core.diagnostics import get_logger

logger = get_logger("tools")

# Words that carry no meaning for a search engine. Used only to score
# result relevance — never to drop a query entirely.
_SEARCH_STOPWORDS = frozenset(
    "a an the and or of in on at to for from with by is are was were be been "
    "it its this that what whats what's how how's much when where who whom whose "
    "why which do does did can could would should will shall may might "
    "i me my you your he she they them we us our his her their "
    "please tell show give get bring look find search open up like right "
    "now today there here thing things stuff".split()
)


def clean_search_query(query: str) -> str:
    """Turn a conversational question into a keyword query a search engine
    can actually match.

    Bing/DuckDuckGo match on the literal words they are given. A raw
    question such as "What's the weather like in Denver, CO right now?"
    makes the engine match on "what's" / "what" — which is how a weather
    question came back with WhatsApp Web, a "WHAT" dictionary entry and a
    "What What (In the Butt)" video instead of any weather. Stripping the
    question scaffolding ("what's ... like", "open up", "right now",
    trailing "?") leaves the content words ("weather Denver CO") that the
    engine can match. Returns the cleaned query, or the original stripped
    query if cleaning would leave nothing.
    """
    q = str(query or "").strip().strip("\"'?: ")
    if not q:
        return q
    low = q.lower()
    # "open up / show me / tell me ..." — an instruction, not a search term.
    q = re.sub(
        r"^(?:please\s+)?(?:open\s+up|show\s+me|tell\s+me|give\s+me|look\s+up|"
        r"search\s+(?:the\s+web\s+)?for|find\s+(?:me\s+)?)\s+",
        "", q, flags=re.IGNORECASE,
    ).strip()
    # "What's the weather like in Denver?" -> "weather in Denver".
    q = re.sub(
        r"^(?:what(?:'s| is)|how(?:'s| is)|what(?:'s| is) it)\s+(?:the\s+)?",
        "", q, flags=re.IGNORECASE,
    ).strip()
    # Possessives add nothing for a search engine ("Denver's weather" ->
    # "Denver weather") and the stray apostrophe confuses matching.
    q = re.sub(r"'s\b", "", q)
    # A leftover "like" ("what's the weather like") is question scaffolding,
    # not a search term.
    q = re.sub(r"\blike\b", "", q, flags=re.IGNORECASE)
    q = re.sub(r"\s+", " ", q).strip()
    # Trailing time filler ("right now", "today") — the engine treats it
    # as a content word; "current/latest" already covers recency.
    q = re.sub(r"\s+(?:right\s+now|at\s+the\s+moment)\s*$", "", q, flags=re.IGNORECASE).strip()
    q = q.strip("\"'?:. ").strip()
    q = re.sub(r"\s+", " ", q).strip()
    return q or str(query or "").strip()


def _search_content_words(query: str) -> set:
    """Content words of a query (lowercased, stopwords removed)."""
    words = re.findall(r"[a-z0-9]+", str(query or "").lower())
    return {w for w in words if len(w) > 2 and w not in _SEARCH_STOPWORDS}


def filter_search_results(results: list, query: str) -> list:
    """Drop search results that share no content word with the query.

    A generic engine can return high-authority but totally unrelated hits
    (e.g. WhatsApp for a "what's the weather" question) when it matches
    on stopwords. A result whose title + snippet contains none of the
    query's content words is almost certainly one of those. If filtering
    would leave nothing, the unfiltered list is returned — filtering must
    never turn a working search into an empty one.
    """
    if not results:
        return results
    wanted = _search_content_words(query)
    if not wanted:
        return results
    kept = []
    for item in results:
        hay = re.findall(r"[a-z0-9]+", str(item).lower())
        if wanted & set(hay):
            kept.append(item)
    return kept or results


def relevant_search_results(results: list, query: str) -> list:
    """Strict relevance subset: only the results that share at least one
    content word with the query. Unlike filter_search_results this MAY
    return an empty list — that emptiness is information: it means the
    provider's page was entirely off-topic (matched on stopwords or a
    wrong topic altogether). web_search uses it to decide that a page of
    junk is not a success worth passing on. If the query has no content
    words, relevance cannot be judged and every result counts.
    """
    if not results:
        return []
    wanted = _search_content_words(query)
    if not wanted:
        return list(results)
    kept = []
    for item in results:
        hay = re.findall(r"[a-z0-9]+", str(item).lower())
        if wanted & set(hay):
            kept.append(item)
    return kept


# Optional imports with safe fallback handling
try:
    from PIL import Image, ImageGrab
    PIL_OK = True
except ImportError:
    PIL_OK = False

try:
    import pyperclip
    CLIP_OK = True
except ImportError:
    CLIP_OK = False

try:
    from core.web_automation import detect_web_blocker
except ImportError:
    def detect_web_blocker(**kwargs):
        return None

try:
    import psutil
    PSUTIL_OK = True
except ImportError:
    PSUTIL_OK = False

try:
    import requests
    REQUESTS_OK = True
except ImportError:
    REQUESTS_OK = False

try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    SELENIUM_OK = True
except ImportError:
    SELENIUM_OK = False

# Configuration and Security Constants
DANGEROUS_KEYWORDS = [
    # PowerShell / Windows CMD
    "remove-item", "rm -rf", "del /", "format ", "diskpart",
    "shutdown", "stop-computer", "restart-computer",
    "net user", "reg delete", "vssadmin", "bcdedit",
    "takeown", "icacls", "cipher /w", "fdisk", "rmdir /s",
    "invoke-expression", "iex ", "downloadstring", "set-executionpolicy",
    "start-process -verb runas",
    # Linux / Bash destructive / privileged commands
    "dd if=", "mkfs", "wipefs", "chmod 777", "chmod -r 777", "chown",
    "curl | sh", "curl | bash", "wget | sh", "wget | bash", "eval", ":(){ :|:& };:",
    "rm -rf /", "rm -rf /*", "mkfifo", "ncat", "nc -e"
]

DENYLIST_PATTERNS = [
    # Windows Protected System Directories & Files
    "system32", "syswow64", "windows/system32", "windows\\system32", "system32/config", "system32\\config",
    "c:/windows", "c:\\windows", "/windows", "\\windows", "program files", "program files (x86)",
    "programdata", "$recycle.bin", "system volume information", "ntds.dit", "pagefile.sys", "hiberfil.sys",
    # SSH Keys & Remote Credentials
    ".ssh", "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", "authorized_keys", "known_hosts",
    # Cloud Provider Credentials & Configs
    ".aws", ".azure", ".gcp", "google/credentials", "google\\credentials", "config/gcloud", "config\\gcloud", "credentials.json",
    # Crypto, GPG, Vaults & Secret Databases
    ".gnupg", ".gpg", "keychain", ".vault", "credentials.db", "secrets.json",
    "microsoft/credentials", "microsoft\\credentials",
    # Browser Profiles & Auth Tokens
    "chrome/user data", "chrome\\user data", "mozilla/firefox", "mozilla\\firefox",
    "brave-browser", "brave-browser\\",
    # Linux/Unix Critical System Paths & Containers
    "/etc", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/boot", "/sys", "/dev", "/proc",
    "/etc/shadow", "/etc/passwd", "/etc/sudoers", "/.dockerenv", "/proc/kcore",
    # Sensitive Application Environment & Token Files
    ".env", "id_token"
]

FOLDER_SHORTCUTS = {
    "videos":    str(Path.home() / "Videos"),
    "pictures":  str(Path.home() / "Pictures"),
    "music":     str(Path.home() / "Music"),
    "documents": str(Path.home() / "Documents"),
    "downloads": str(Path.home() / "Downloads"),
    "desktop":   str(Path.home() / "Desktop"),
    "home":      str(Path.home()),
}


class ToolResult(dict):
    """
    Standardized, structured return type for all tool executions.
    Schema matching specification:
    {
        "status": "success" | "partial" | "failed" | "needs_user",
        "completed": list[str],
        "failed": list[str],
        "remaining": list[str],
        "error": str | None,
        "next_action": str | None
    }
    """
    def __init__(
        self,
        status: str,
        tool: str,
        planned: str = "",
        attempted: str = "",
        succeeded: str = "",
        failed: str = "",
        remaining_work: str = "",
        details: str = "",
        completed: list = None,
        failed_list: list = None,
        remaining: list = None,
        error: str = None,
        next_action: str = None,
        **kwargs
    ):
        norm_status = str(status).lower()
        if norm_status in ("succeeded", "ok", "done", "true", "success"):
            norm_status = "success"
        elif norm_status in ("blocked", "requires_user", "needs_user"):
            norm_status = "needs_user"
        elif norm_status in ("cancelled", "failed", "error"):
            norm_status = "failed"
        elif norm_status in ("partial", "incomplete"):
            norm_status = "partial"
        else:
            norm_status = "failed"

        c_list = [str(x) for x in completed] if completed is not None else ([succeeded] if succeeded else [])
        f_list = [str(x) for x in failed_list] if failed_list is not None else ([failed] if failed else [])
        r_list = [str(x) for x in remaining] if remaining is not None else ([remaining_work] if remaining_work else [])
        err = error if error is not None else (failed if failed else None)

        super().__init__(
            status=norm_status,
            completed=c_list,
            failed=f_list,
            remaining=r_list,
            error=err,
            next_action=next_action,
            tool=tool,
            planned=planned,
            attempted=attempted,
            succeeded=succeeded,
            failed_str=failed,
            remaining_work=remaining_work,
            details=details or "",
            **kwargs
        )

    @property
    def status(self): return self["status"]
    @property
    def completed(self): return self["completed"]
    @property
    def failed(self): return self["failed"]
    @property
    def remaining(self): return self["remaining"]
    @property
    def error(self): return self["error"]
    @property
    def next_action(self): return self["next_action"]
    @property
    def tool(self): return self.get("tool", "")
    @property
    def planned(self): return self.get("planned", "")
    @property
    def attempted(self): return self.get("attempted", "")
    @property
    def succeeded(self): return self.get("succeeded", "")
    @property
    def details(self): return self.get("details", "")

    def __contains__(self, item):
        if super().__contains__(item):
            return True
        if isinstance(item, str):
            return item in str(self) or any(isinstance(v, str) and item in v for v in self.values())
        return False

    def __str__(self):
        status_tag = f"[{self['status'].upper()}]"
        lines = [f"{status_tag} Tool '{self.get('tool', '')}':"]
        if self['completed']:
            lines.append("  • Completed:")
            for item in self['completed']: lines.append(f"    - {item}")
        if self['failed']:
            lines.append("  • Failed:")
            for item in self['failed']: lines.append(f"    - {item}")
        if self['remaining']:
            lines.append("  • Remaining Work:")
            for item in self['remaining']: lines.append(f"    - {item}")
        if self['error']:
            lines.append(f"  • Error: {self['error']}")
        if self['next_action']:
            lines.append(f"  • Next Action: {self['next_action']}")
        if self.get('details'):
            lines.append(f"  • Details: {self['details']}")
        return "\n".join(lines)


def _tool_result_to_display(res: Any) -> str:
    """
    Safely converts a ToolResult, dict, or string tool output into a clean, human-readable string.
    Guaranteed to never raise an exception.
    """
    if res is None:
        return ""
    if isinstance(res, str):
        return res
    try:
        if isinstance(res, dict) or hasattr(res, "get"):
            status = str(res.get("status", "")).lower()

            parts = []

            # Succeeded / Completed / Output / Details
            succeeded = res.get("succeeded")
            completed = res.get("completed")
            output = res.get("output")
            details = res.get("details")

            if succeeded:
                if isinstance(succeeded, (list, tuple)):
                    parts.extend(str(x) for x in succeeded if x)
                else:
                    parts.append(str(succeeded))
            elif completed:
                if isinstance(completed, (list, tuple)):
                    parts.extend(str(x) for x in completed if x)
                else:
                    parts.append(str(completed))

            if output and str(output) not in parts:
                parts.append(str(output))

            if details and str(details) not in parts:
                parts.append(str(details))

            error_parts = []
            error = res.get("error")
            failed = res.get("failed")

            if error:
                error_parts.append(str(error))
            if failed:
                if isinstance(failed, (list, tuple)):
                    error_parts.extend(str(x) for x in failed if x and str(x) not in error_parts)
                elif str(failed) not in error_parts:
                    error_parts.append(str(failed))

            if parts:
                main_msg = "\n".join(parts)
                if error_parts:
                    return f"{main_msg}\nErrors: {', '.join(error_parts)}"
                return main_msg
            elif error_parts:
                return f"{', '.join(error_parts)}"
            elif status:
                tool_name = res.get("tool", "")
                return f"Tool '{tool_name}' status: {status}."
            else:
                return str(res)
        return str(res)
    except Exception:
        try:
            return str(res)
        except Exception:
            return f"Tool execution result: {type(res).__name__}"


class ConfirmGate:
    """
    Centralized security confirmation gate for high-risk and destructive actions.
    Ensures actions cannot be bypassed in non-interactive environments without explicit approval.
    """
    def __init__(self, registry):
        self.registry = registry

    def evaluate(self, action_label: str, details: str, high_risk: bool = False, required_confirmation_phrase: str = None) -> dict:
        cfg = self.registry._get_config()

        # 1. Check auto-approve configurations
        if high_risk:
            if cfg.get("auto_approve_destructive", False):
                reason = f"Auto-approved destructive action '{action_label}' via configuration setting (auto_approve_destructive=true)."
                self.registry._audit(action_label, details, approved=True, result=reason, high_risk=True)
                return {"allowed": True, "reason": reason, "requires_user": False}
        else:
            if cfg.get("auto_approve", False):
                reason = f"Auto-approved standard action '{action_label}' via configuration setting (auto_approve=true)."
                self.registry._audit(action_label, details, approved=True, result=reason, high_risk=False)
                return {"allowed": True, "reason": reason, "requires_user": False}

        # 2. Check interactive environment availability
        is_interactive = sys.stdin.isatty()
        if not is_interactive:
            reason = f"Non-interactive environment: User confirmation required for '{action_label}' (auto-approval is disabled)."
            self.registry._audit(action_label, details, approved=False, result=f"Blocked: {reason}", high_risk=high_risk)
            return {"allowed": False, "reason": reason, "requires_user": True}

        # 3. Interactive Terminal Prompt Execution
        print("\n" + "═" * 70)
        print(f"  [USER INPUT REQUIRED] - {action_label}")
        print("═" * 70)
        print(details)
        print("═" * 70)

        expected_phrase = required_confirmation_phrase
        if not expected_phrase:
            expected_phrase = "CONFIRM DESTRUCTIVE ACTION" if high_risk else "Y"

        if high_risk or required_confirmation_phrase:
            print("  !! WARNING: High-risk action requires explicit confirmation !!")
            print(f"  Type exactly: {expected_phrase} to proceed, or anything else to cancel.")
            print("  Waiting for input... > ")
            sys.stdout.flush()
            try:
                resp = sys.stdin.readline().strip()
            except Exception:
                resp = ""
            approved = (resp == expected_phrase)
        else:
            print("  Type Y/YES to approve this action, or press Enter to cancel.")
            print("  Waiting for input... > ")
            sys.stdout.flush()
            try:
                resp = sys.stdin.readline().strip().upper()
            except Exception:
                resp = ""
            approved = resp in ("Y", "YES")

        result_str = "Approved by user interactively" if approved else "User cancelled action"
        self.registry._audit(action_label, details, approved=approved, result=result_str, high_risk=high_risk)

        if not approved:
            print("\n>>> [SYSTEM]: Action cancelled or unapproved. Continuing...")
            sys.stdout.flush()
            return {
                "allowed": False,
                "reason": f"Action '{action_label}' was cancelled or unapproved by user.",
                "requires_user": True
            }

        return {
            "allowed": True,
            "reason": f"Action '{action_label}' confirmed interactively by user.",
            "requires_user": True
        }


# ── Vision honesty floor (Dec 27, 2026) ─────────────────────────────
# An image that no vision-capable model actually processed must NEVER
# receive an invented visual description. The old pixel-sampling
# fallback hardcoded a subject ("a cybernetic anthropomorphic subject
# in high-tech mechanical gear") and a color palette for every image,
# which is how the app described its own blue planet logo as an
# orange-and-lime robot person. When no vision model has seen the
# picture, the only honest outputs are (a) facts verifiable from the
# file itself (format, dimensions, size) and (b) a plain admission.
VISION_UNAVAILABLE_MARKER = "can't look at this image yet"


def vision_unavailable_text(filename: str, facts: str = "") -> str:
    """The plain admission served when no vision model has seen an
    image: no invented subject, no guessed colors — just the truth,
    plus any file facts the caller verified from the header."""
    text = (
        f"I can't look at this image yet — no vision-capable model is "
        f"installed on this machine, so I haven't actually seen what's "
        f"in {filename}, and I won't guess. Once a vision model is "
        f"available, ask me again and I'll describe it for real."
    )
    if facts:
        text += f"\n\nWhat I can verify from the file itself: {facts}."
    return text


def is_vision_unavailable(text) -> bool:
    """True when a describe_image result is the no-vision admission
    rather than a real visual description."""
    return VISION_UNAVAILABLE_MARKER in str(text or "").lower()


# The second admission: a vision model IS installed, but it could not
# read this particular file. The reason matters — telling the user
# "no vision-capable model is installed" when qwen2.5vl:7b is sitting
# right there is a false claim about their machine (Dec 27, 2026: an
# .ico logo hit exactly that lie, because Ollama's vision path cannot
# ingest ICO bytes and the generate error was swallowed). This variant
# deliberately carries VISION_UNAVAILABLE_MARKER too, so
# is_vision_unavailable() — and the agent heal seam built on it —
# recognize it as an admission; VISION_UNREADABLE_MARKER is what lets
# callers tell the two admissions apart.
VISION_UNREADABLE_MARKER = "couldn't read this file"


def vision_unreadable_text(filename: str, model_name: str = "", facts: str = "") -> str:
    """The plain admission served when a vision model is installed
    but couldn't read this file: no invented subject, no guessed
    colors — just the truth, plus any file facts the caller verified
    from the header."""
    who = f"{model_name} is installed" if model_name else "A vision model is installed"
    text = (
        f"I can't look at this image yet — {who}, but it "
        f"couldn't read this file, so I haven't actually seen what's "
        f"in {filename}, and I won't guess. The file may be in a "
        f"format it doesn't take. Ask me again with a PNG or JPEG "
        f"copy and I'll describe it for real."
    )
    if facts:
        text += f"\n\nWhat I can verify from the file itself: {facts}."
    return text


def is_vision_unreadable(text) -> bool:
    """True when a describe_image result is the 'vision model
    installed but couldn't read this file' admission (as opposed to
    the 'no vision model installed' one)."""
    return VISION_UNREADABLE_MARKER in str(text or "").lower()


# The third admission: a vision model IS installed, but the call to it
# failed or timed out — the model never answered. That is a different
# fact from "couldn't read this file" (the file may be perfectly fine)
# and from "no vision model installed" (one is sitting right there).
# Dec 27 deep audit: describe_image used to relabel EVERY failure as
# "couldn't read this file", blaming the user's file for dead servers
# and timeouts. This variant also carries VISION_UNAVAILABLE_MARKER so
# is_vision_unavailable() — and the agent heal seam built on it —
# recognize it as an admission, never a description.
VISION_MODEL_FAILED_MARKER = "the vision model didn't answer"


def vision_model_failed_text(filename: str, model_name: str = "", facts: str = "") -> str:
    """The plain admission served when a vision model is installed
    but the call to it failed or timed out: the model never answered,
    so the image was never seen — no invented description."""
    who = f"{model_name} is installed" if model_name else "A vision model is installed"
    text = (
        f"I can't look at this image yet — {who}, but the vision model didn't answer "
        f"when I asked it about {filename} (it may have timed out or hit an error), "
        f"so I haven't actually seen what's in it, and I won't guess. "
        f"Ask me again in a moment and I'll retry."
    )
    if facts:
        text += f"\n\nWhat I can verify from the file itself: {facts}."
    return text


def is_vision_model_failed(text) -> bool:
    """True when a describe_image result is the 'vision model
    installed but didn't answer' admission."""
    return VISION_MODEL_FAILED_MARKER in str(text or "").lower()


# The fourth admission: the file itself is empty. A zero-byte image
# used to be misdiagnosed as "no vision model installed" — a false
# claim about the user's machine when the real problem is the file.
VISION_EMPTY_MARKER = "is empty — 0 bytes"


def vision_empty_file_text(filename: str) -> str:
    """The plain admission served for a zero-byte image file: there
    is nothing in it for any model to look at."""
    return (
        f"That image file ({filename}) is empty — 0 bytes, so there's "
        f"nothing in it for anyone to look at. The file itself arrived "
        f"empty; nothing was lost on my side."
    )


def is_vision_empty_file(text) -> bool:
    """True when a describe_image result is the zero-byte admission."""
    return VISION_EMPTY_MARKER in str(text or "")


# The fifth admission: the resource governor has vision turned off on
# this machine. The agent's chat path honors that policy; the tool
# door must too — and must SAY that is the reason, not pretend no
# vision model exists.
VISION_GOVERNOR_MARKER = "vision is turned off"


def vision_governor_denied_text(filename: str, facts: str = "") -> str:
    """The plain admission served when the resource governor forbids
    vision on this machine: no vision model will be run, whatever is
    installed, and the picture has not been seen."""
    text = (
        f"I can't look at this image yet — vision is turned off on "
        f"this machine by its resource settings, so no vision model "
        f"will be run on {filename}, and I won't guess what's in it."
    )
    if facts:
        text += f"\n\nWhat I can verify from the file itself: {facts}."
    return text


def is_vision_governor_denied(text) -> bool:
    """True when a describe_image result is the governor-denial admission."""
    return VISION_GOVERNOR_MARKER in str(text or "").lower()


# ── The ONE vision-model seam (Dec 27 deep audit) ───────────────────
# Every vision door (the describe_image tool, the upload pipeline's
# scanned-PDF page transcription, the agent's chat path) must pick a
# vision model from the SAME strict candidate list. The tool door used
# to accept any installed model whose name merely contained "vl" —
# which is how a junk or text-only model could be handed a picture
# while the chat path used the real list. Bare "vl" is NOT a vision
# credential; the known vision families below are.
VISION_MODEL_PRIORITY = [
    "minicpm-v:8b", "minicpm-v",
    "gemma4:e4b", "gemma4:12b", "gemma4",
    "qwen2.5vl:7b", "llava:7b", "bakllava", "llava", "qwen2.5vl",
    "llama3.2-vision", "moondream", "mllama", "cogvlm",
]

VISION_MODEL_KEYWORDS = (
    "minicpm", "llava", "qwen2.5vl", "bakllava", "vision",
    "moondream", "mllama", "cogvlm",
)

# The ONE timeout every vision door enforces on a generate call
# (matches the Ollama provider's own internal request timeout, so no
# door can hang longer than another door would).
VISION_TIMEOUT_SEC = 120


def vision_model_candidates(models) -> list:
    """ALL installed vision models in strict priority order — the
    one ordered candidate list every vision door shares."""
    installed = [str(m) for m in (models or [])]
    ordered: list = []
    for cand in VISION_MODEL_PRIORITY:
        if cand in installed and cand not in ordered:
            ordered.append(cand)
    for m in installed:
        if "gemma4" in m.lower() and m not in ordered:
            ordered.append(m)
    for m in installed:
        low = m.lower()
        if any(kw in low for kw in VISION_MODEL_KEYWORDS) and m not in ordered:
            ordered.append(m)
    return ordered


def pick_vision_model(models, is_allowed=None) -> Optional[str]:
    """Pick the vision model from an installed-model list using the
    strict shared candidate list: exact priority names first, then
    any other gemma4 tag, then the known vision families. A model
    whose name merely contains "vl" is never picked. Returns None
    when no installed model is a known vision model.

    Size-awareness (Dec 27, 2026 re-audit M9/M10): when is_allowed
    (a model-name → bool predicate, e.g. the resource governor's
    size cap) is given, candidates the predicate rejects are SKIPPED
    and the next installed vision model is tried — the priority
    model being too big for the machine must fall through to a
    smaller seer (moondream), never straight to the no-vision
    admission while a usable vision model sits installed."""
    for cand in vision_model_candidates(models):
        if is_allowed is None:
            return cand
        try:
            if is_allowed(cand):
                return cand
        except Exception:
            return cand
    return None


def call_vision_generate(provider, prompt, model, image_path, timeout=VISION_TIMEOUT_SEC, **gen_kwargs):
    """Run one vision generate call under the shared VISION_TIMEOUT_SEC
    budget. Raises TimeoutError when the model doesn't answer in time
    (the worker thread is abandoned, never joined — the caller reports
    the timeout honestly instead of hanging)."""
    import concurrent.futures

    def _call():
        return provider.generate(
            prompt=prompt, model=model, image_path=image_path, **gen_kwargs
        )

    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    try:
        future = executor.submit(_call)
        return future.result(timeout=timeout)
    finally:
        executor.shutdown(wait=False)


def _looks_like_image_rejection(err) -> bool:
    """True when a vision generate exception blames the IMAGE (bad
    format, undecodable bytes) rather than the model/server — the
    distinction between the 'couldn't read this file' admission and
    the 'vision model didn't answer' one."""
    msg = str(err or "").lower()
    return any(k in msg for k in (
        "image", "invalid", "decode", "decoding", "format",
        "unsupported", "cannot process", "can't process", "http 400",
        "status 400", "bad request",
    ))


def animated_first_frame_note(image_path) -> str:
    """Disclosure for animated images: vision models are shown the
    FIRST frame only (normalize_image_for_vision converts frame 1),
    so a description of an animated GIF/WebP must say so instead of
    silently presenting frame 1 as the whole picture. Returns the
    note text, or "" for still images / unreadable headers."""
    try:
        from PIL import Image
        img = Image.open(image_path)
        frames = getattr(img, "n_frames", 1) or 1
        if getattr(img, "is_animated", False) and frames > 1:
            return (
                f"\n\n(Note: this is an animated image with {frames} frames — "
                f"this description is based on the first frame only.)"
            )
    except Exception:
        pass
    return ""


# ── Practice mode (dry-run) gate (Dec 27 deep audit, Critical 11) ──
# The agent writes config key "dryrun" (core/agent.py's "dryrun on/off"
# meta command, also driven by the Settings → Practice mode toggle).
# That key used to be decorative: no execution path read it, so file
# deletions and shell commands really happened while the UI said
# "Practice mode". Every disk-mutating / command-executing tool below
# is now gated on that same key, in execute_tool AND in the methods
# themselves, and refuses with this one plain message, touching
# nothing. The agent's own paths gate on the same key with the same
# message shape.
PRACTICE_MODE_MESSAGE = (
    "Practice mode is on — I didn't actually do that, and nothing was changed."
)

DRYRUN_GATED_TOOLS = frozenset({
    # File delete / write / move family
    "write_file", "delete_file", "write_csv", "write_report", "write_docx",
    # Shell / command execution family
    "run_file", "run_powershell",
    # Other disk- or system-mutating tools
    "kill_process", "close_application", "launch_application",
    "open_file_or_folder", "set_clipboard", "take_screenshot",
    "store_memory_fact", "set_reminder", "github_create_issue",
    "mcp_call_tool", "connector_call",
    # switch_model writes the force_model config key to disk.
    "switch_model",
    # Typing into other applications and browser interaction mutate
    # state outside the app (Dec 27, 2026 re-audit S-N1): the first
    # gate round covered only the registry's file/shell family, so
    # these bypassed Practice mode entirely.
    "write_text_to_active_window", "write_to_notepad",
    "browser_type", "browser_click",
    # Connecting / disconnecting an MCP server changes the agent's
    # live tool surface and the on-disk MCP config.
    "mcp_connect", "mcp_disconnect",
})

# Connector tools that change something (a saved note, a database
# write, a created sheet row, generated media). Practice mode gates
# these at the connector door (_try_connector_tool / connector_call)
# by their bare tool name, since connector calls arrive as
# "<connector>_<tool>" and never match DRYRUN_GATED_TOOLS directly.
CONNECTOR_MUTATING_TOOLS = frozenset({
    "save_note", "execute_query", "create_sheet_row",
    "generate_video", "extend_video",
    "synthesize_speech", "generate_sound_effect",
})


# ── Offline Mode gate (Dec 27, 2026 re-audit C9) ─────────────────
# ONE central gate for the whole tool layer. The first fix round
# gated the agent's own entry lanes (research, weather, cloud brain)
# but the tool layer itself — the ReAct loop's execute_tool calls,
# the connector door, remote MCP calls, web automation — had no
# offline check at all, so a multi-step request could still send
# data out while Offline Mode was on. Every network-capable tool
# now passes through ToolRegistry.execute_tool's offline gate (and
# the MCP manager's own transport-aware gate for direct callers).
# Local tools are NEVER gated: describe_image in particular is a
# local Ollama call and must keep working offline (re-audit M-N2).
OFFLINE_MODE_MESSAGE = (
    "Offline Mode is on — that needs the internet, so I didn't do it. "
    "Nothing was sent anywhere."
)

NETWORK_TOOLS = frozenset({
    "web_search", "open_url",
    "search_youtube", "play_first_youtube_video", "youtube_search_and_play",
    "browser_navigate", "browser_click", "browser_type",
    "browser_read_page", "browser_scroll",
    "fetch_reddit",
    "github_list_repos", "github_list_issues", "github_list_prs",
    "github_view_pr_diff", "github_create_issue",
})

# ── No-search directive gate (v1.2.11, gate #8, FIX A1) ─────────
# The per-turn sibling of the Offline gate. Offline Mode is a
# standing user setting; this gate is a single TURN's explicit
# instruction — "don't search this", "no web", "no looking it
# up" — and gate #8 caught the chat lane's tool path executing
# web_search + open_url on exactly such a turn ("don't search
# this — are you my friend?") because only the research
# PIPELINE honored the words while the tool layer never heard
# them. An explicit instruction binds every path that can
# search, so the search-backed tools are refused HERE, at the
# same central choke point, whenever the agent's per-turn
# checker says the current turn carries the directive. The
# refusal is the honest note the user is owed: it says the
# tool was NOT run because they asked for no search.
#
# v1.2.12 (gate #9, FIX A1): ONE definition of "no fetching".
# Gate #9 proved the v1.2.11 perimeter leaked around the two
# points it gated: the registry gate covered only the 8-name
# SEARCH_TOOLS subset while Offline Mode binds the full
# NETWORK_TOOLS set at the same choke point — so browser
# interaction and the GitHub tools executed under an active
# directive, the generic pass-throughs (connector_call,
# mcp_call_tool) reached any connector or remote MCP tool,
# and the connector door had no no-search check at all (the
# gate recorded a LIVE weather fetch under a directive). The
# rule is now identical to Offline's, at the same enforcement
# points: the registry gate binds NETWORK_TOOLS, the
# connector door and connector_call check the directive
# beside their Offline checks, and MCPClientManager's
# call_remote_tool checks it beside its transport-aware
# Offline gate. SEARCH_TOOLS is kept only as the historical
# record of the v1.2.11 subset; nothing gates on it anymore.
NO_SEARCH_MESSAGE = (
    "You asked me not to search, so I didn't — that tool was "
    "not run and nothing was looked up."
)

SEARCH_TOOLS = frozenset({
    "web_search", "open_url",
    "search_youtube", "play_first_youtube_video", "youtube_search_and_play",
    "browser_navigate", "browser_read_page",
    "fetch_reddit",
})

# Connectors that run entirely on this machine. Every other connector
# talks to a network service and is refused at the connector door
# while Offline Mode is on.
LOCAL_CONNECTORS = frozenset({"sqlite", "sqlite_database", "notes"})


_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8"


def normalize_image_for_vision(image_path):
    """Return (path_to_send, temp_path_or_None): the path a vision
    provider should be handed for this image.

    Ollama's vision path ingests PNG/JPEG-style images; handed an
    ICO, BMP, WebP, GIF or TIFF file it errors out — which is how an
    installed qwen2.5vl:7b 'couldn't see' the app's own .ico logo.
    PNG/JPEG inputs (detected by magic bytes, not by extension) pass
    through untouched. Anything else is converted to a temporary
    PNG with PIL — an ICO contributes its largest frame, other
    multi-frame formats their first — and the caller owns deleting
    temp_path when it is done. If PIL is unavailable or conversion
    fails, the original path comes back with temp None: the provider
    call then fails on its own and the caller serves the honest
    'couldn't read this file' admission instead of a wrong one.
    Shared by every vision door that hands a file to a provider."""
    import tempfile

    try:
        with open(image_path, "rb") as f:
            head = f.read(16)
    except Exception:
        return image_path, None
    if head.startswith(_PNG_MAGIC) or head.startswith(_JPEG_MAGIC):
        return image_path, None
    try:
        from PIL import Image
    except Exception:
        return image_path, None
    tmp_path = None
    try:
        img = Image.open(image_path)
        if getattr(img, "format", None) == "ICO":
            # An ICO is a set of frames; the largest is the real picture.
            try:
                sizes = img.ico.sizes()
                if sizes:
                    best = max(sizes, key=lambda s: s[0] * s[1])
                    if tuple(img.size) != tuple(best):
                        img = img.ico.getimage(best)
            except Exception:
                pass
        elif getattr(img, "is_animated", False):
            try:
                img.seek(0)
            except Exception:
                pass
        img = img.convert("RGBA")
        fd, tmp_path = tempfile.mkstemp(prefix="lumin_vision_", suffix=".png")
        os.close(fd)
        img.save(tmp_path, "PNG")
        return tmp_path, tmp_path
    except Exception:
        if tmp_path:
            try:
                os.remove(tmp_path)
            except Exception:
                pass
        return image_path, None


class ToolRegistry:
    """
    Registry of system and conversational tools that the LUMIN Python Agent can execute.
    Includes comprehensive security, interactive prompts, and full cross-platform compatibility.
    """
    def __init__(self, memory_manager=None, base_dir=None):
        self.memory_manager = memory_manager
        self.base_dir = base_dir or os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
        self.config_path = os.path.join(self.base_dir, "agent_config.json")
        self.audit_path = os.path.join(self.base_dir, "audit_log.jsonl")
        self.selenium_driver = None
        self.confirm_gate = ConfirmGate(self)
        
        # Self-initialize configuration with safe defaults
        self._init_config()

        # Build tool dictionary
        self.tools = {
            "web_search": self.web_search,
            "list_directory": self.list_directory,
            "directory_tree": self.directory_tree,
            "read_file": self.read_file,
            "write_file": self.write_file,
            "delete_file": self.delete_file,
            "write_csv": self.write_csv,
            "write_report": self.write_report,
            "write_docx": self.write_docx,
            "set_reminder": self.set_reminder,
            "run_file": self.run_file,
            "run_powershell": self.run_powershell,
            "launch_application": self.launch_application,
            "write_text_to_active_window": self.write_text_to_active_window,
            "write_to_notepad": self.write_text_to_active_window,
            "close_application": self.close_application,
            "take_screenshot": self.take_screenshot,
            "describe_image": self.describe_image,
            "list_processes": self.list_processes,
            "kill_process": self.kill_process,
            "get_clipboard": self.get_clipboard,
            "set_clipboard": self.set_clipboard,
            "open_url": self.open_url,
            "search_youtube": self.search_youtube,
            "play_first_youtube_video": self.play_first_youtube_video,
	    "youtube_search_and_play": youtube_search_and_play,
            "open_file_or_folder": self.open_file_or_folder,
            "browser_navigate": self.browser_navigate,
            "browser_click": self.browser_click,
            "browser_type": self.browser_type,
            "browser_read_page": self.browser_read_page,
            "browser_scroll": self.browser_scroll,
            "close_browser": self.close_browser,
            "fetch_reddit": self.fetch_reddit,
            "list_models": self.list_models,
            "switch_model": self.switch_model,
            "github_list_repos": self.github_list_repos,
            "github_list_issues": self.github_list_issues,
            "github_list_prs": self.github_list_prs,
            "github_view_pr_diff": self.github_view_pr_diff,
            "github_create_issue": self.github_create_issue,
            "get_system_time": self.get_system_time,
            "get_hardware_status": self.get_hardware_status,
            "change_theme": self.change_theme,
            "set_visualizer_shape": self.set_visualizer_shape,
            "store_memory_fact": self.store_memory_fact,
            "mcp_connect": self.mcp_connect,
            "mcp_disconnect": self.mcp_disconnect,
            "mcp_list_servers": self.mcp_list_servers,
            "mcp_call_tool": self.mcp_call_tool,
            "connector_list": self.connector_list,
            "connector_call": self.connector_call,
        }

        # Lazy initialize MCP Client Manager
        try:
            from tools.mcp_client import MCPClientManager
            self.mcp_client = MCPClientManager(self.base_dir)
            # The MCP manager's own offline gate reads the same truth
            # as this registry's central gate (re-audit C9).
            self.mcp_client.offline_checker = self._offline_mode_on
            # And its no-search gate reads this registry's per-turn
            # checker (v1.2.12, gate #9, FIX A1): mcp_call_tool is
            # the second generic pass-through, and its calls must
            # honor the directive for network targets exactly as
            # they honor Offline Mode.
            self.mcp_client.no_search_checker = self._no_search_on
        except Exception as e:
            logger.warning(f"Failed to load MCPClientManager: {e}")
            self.mcp_client = None

        # Lazy initialize Connector Registry (the plugin system)
        try:
            from connectors.registry import ConnectorRegistry
            self.connectors = ConnectorRegistry(self.base_dir)
        except Exception as e:
            logger.warning(f"Failed to load ConnectorRegistry: {e}")
            self.connectors = None

    def _init_config(self):
        """Initializes configuration file from agent_config.example.json or with safe defaults."""
        if not os.path.exists(self.config_path):
            example_path = os.path.join(self.base_dir, "agent_config.example.json")
            if os.path.exists(example_path):
                try:
                    shutil.copyfile(example_path, self.config_path)
                    return
                except Exception as e:
                    logger.error(f"Failed to copy agent_config.example.json: {e}")

            defaults = {
                "auto_approve": False,
                "auto_approve_destructive": False,
                "unrestricted_mode": False,
                "bypass_denylist": False,
                "enable_mcp": True,
                "allowed_folders": [
                    os.path.expanduser("~/Desktop"),
                    os.path.expanduser("~/Documents"),
                    os.path.expanduser("~/Downloads"),
                    self.base_dir
                ]
            }
            try:
                with open(self.config_path, "w", encoding="utf-8") as f:
                    json.dump(defaults, f, indent=2)
                # First run safety warning printout
                print("\n" + "="*80)
                print("  [SECURITY NOTICE]: First-run LUMIN Agent safeguards have been initialized.")
                print("  - auto_approve = false")
                print("  - auto_approve_destructive = false (confirmation required for high-risk actions)")
                print("  - unrestricted_mode = false (path sandboxing enforced)")
                print("  - bypass_denylist = false (system path denylist enforced)")
                print("  LUMIN will run with safe local automation capabilities.")
                print("="*80 + "\n")
                sys.stdout.flush()
            except Exception as e:
                logger.error(f"Failed to initialize configuration: {e}")

    def _get_config(self):
        """Retrieves config dict from disk."""
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def _save_config(self, cfg):
        """Saves configuration atomically."""
        tmp = self.config_path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2)
            os.replace(tmp, self.config_path)
        except Exception as e:
            logger.error(f"Failed to save configuration: {e}")

    def _audit(self, action, details, approved=True, result="", high_risk=False):
        """Logs action execution to the audit log trail and logger."""
        entry = {
            "ts": datetime.datetime.now().isoformat(),
            "action": action,
            "details": details,
            "high_risk": high_risk,
            "approved": approved,
            "result": result
        }
        logger.info(f"[AUDIT] {action} (High Risk: {high_risk}) -> Approved: {approved} | Result: {result}")
        try:
            with open(self.audit_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception as e:
            logger.error(f"Audit log write failure: {e}")

    def _confirm(self, action_label, details, high_risk=False):
        """Delegates interactive verification prompts directly to ConfirmGate for single-source enforcement."""
        res = self.confirm_gate.evaluate(action_label, details, high_risk=high_risk)
        return res["allowed"]

    def _resolve_path(self, path_str):
        """Converts friendly directory aliases, environment variables, and relative paths to canonical realpath."""
        if not path_str:
            return os.path.realpath(".")
        
        path_clean = str(path_str).strip().strip("'\"")
        
        # Handle user tilde expansion
        if path_clean.startswith("~"):
            path_clean = os.path.expanduser(path_clean)
            
        low_norm = path_clean.lower().replace("\\", "/")
        first_segment = low_norm.split("/")[0].strip()
        
        if first_segment in FOLDER_SHORTCUTS:
            resolved_root = FOLDER_SHORTCUTS[first_segment]
            remainder = path_clean[len(first_segment):].lstrip("/\\")
            if remainder:
                return os.path.realpath(os.path.join(resolved_root, remainder))
            return os.path.realpath(resolved_root)

        return os.path.realpath(os.path.expanduser(os.path.expandvars(path_clean)))

    def _is_denied(self, resolved_path):
        """Enforces a system-wide denylist of sensitive files and protected system paths."""
        cfg = self._get_config()
        if cfg.get("bypass_denylist", False):
            return False

        # Evaluate both canonical realpath and normalized path to prevent symlink bypasses
        norm_path = os.path.normpath(os.path.abspath(resolved_path)).lower().replace("\\", "/")
        real_path = os.path.normpath(os.path.realpath(resolved_path)).lower().replace("\\", "/")
        paths_to_check = {norm_path, real_path}

        for p_check in paths_to_check:
            filename = os.path.basename(p_check)
            # Exception for harmless environment file templates
            if filename in (".env.example", ".env.template", ".env.sample"):
                continue

            path_parts = [p for p in p_check.split("/") if p]
            for pat in DENYLIST_PATTERNS:
                clean_pat = pat.lower().replace("\\", "/")
                if "/" in clean_pat:
                    if clean_pat in p_check:
                        return True
                else:
                    if clean_pat == filename or clean_pat in path_parts or clean_pat in p_check:
                        return True

        return False

    def _check_file_access(self, resolved_path):
        """Enforces sandboxed directory limitations unless unrestricted mode is enabled."""
        abs_path = self._resolve_path(resolved_path)
        if self._is_denied(abs_path):
            return f"Security Guard: Access denied. Path '{abs_path}' is protected by safety denylist."

        cfg = self._get_config()
        if cfg.get("unrestricted_mode", False):
            return None

        import tempfile
        allowed_roots = list(cfg.get("allowed_folders", []))
        workspace_root = os.path.realpath(os.getcwd())
        temp_root = os.path.realpath(tempfile.gettempdir())

        default_roots = [
            str(Path.home() / "Desktop"),
            str(Path.home() / "Documents"),
            str(Path.home() / "Downloads"),
            workspace_root,
            temp_root,
            self.base_dir
        ]
        for dr in default_roots:
            if dr and dr not in allowed_roots:
                allowed_roots.append(dr)

        resolved_norm = os.path.realpath(abs_path).lower()
        for root in allowed_roots:
            if not root:
                continue
            normalized_root = os.path.realpath(root).lower()
            if resolved_norm == normalized_root or resolved_norm.startswith(normalized_root + os.sep) or resolved_norm.startswith(normalized_root + "/"):
                return None

        return (
            f"Security Exception: Path '{abs_path}' is outside your allowed folders list.\n"
            f"Allowed Folders: {allowed_roots}\n"
            f"Note: Unrestricted directory mode is disabled by default."
        )

    def _practice_mode_on(self) -> bool:
        """True when Practice mode (the agent's "dryrun" config key)
        is on. Read fresh from disk every call — the toggle must take
        effect immediately, not at restart."""
        try:
            return bool(self._get_config().get("dryrun", False))
        except Exception:
            return False

    # ── Offline Mode gate (Dec 27, 2026 re-audit C9) ─────────────
    def _offline_mode_on(self) -> bool:
        """True when Offline Mode is on. The agent injects its own
        checker (offline_checker) so the attribute the UI toggles and
        the config file can never disagree; standalone registries
        read the "offline_mode" config key fresh from disk, exactly
        like _practice_mode_on reads "dryrun"."""
        checker = getattr(self, "offline_checker", None)
        if callable(checker):
            try:
                return bool(checker())
            except Exception:
                pass
        try:
            return bool(self._get_config().get("offline_mode", False))
        except Exception:
            return False

    def _offline_refusal(self, tool_name: str) -> ToolResult:
        """The one Offline-mode refusal for the tool layer: a plain
        disclosure that the tool needs the internet and was NOT run."""
        self._audit(
            f"OFFLINE MODE REFUSAL: {tool_name}",
            "Offline Mode is on; the network tool was not executed.",
            approved=False,
            result=OFFLINE_MODE_MESSAGE,
            high_risk=True,
        )
        return ToolResult(
            status="needs_user",
            tool=tool_name,
            planned=f"Execute tool '{tool_name}'",
            attempted=f"Refused '{tool_name}' because Offline Mode is on",
            failed=OFFLINE_MODE_MESSAGE,
            error=OFFLINE_MODE_MESSAGE,
            remaining_work="Turn Offline Mode off to let me use the internet for this.",
            next_action="Turn Offline Mode off to let me use the internet for this.",
        )

    # ── No-search directive gate (v1.2.11, gate #8, FIX A1) ──
    def _no_search_on(self) -> bool:
        """True when the CURRENT TURN carries the user's
        explicit no-search instruction. The agent injects its
        per-turn checker (no_search_checker) — the flag is
        recomputed at the start of every turn, so the
        directive binds exactly one turn and never leaks into
        the turns around it. A standalone registry (no agent
        wiring) is never gated: there is no turn to bind."""
        checker = getattr(self, "no_search_checker", None)
        if callable(checker):
            try:
                return bool(checker())
            except Exception:
                return False
        return False

    def _no_search_refusal(self, tool_name: str) -> ToolResult:
        """The one no-search refusal for the tool layer: a
        plain disclosure that the user asked for no search
        this turn, so the search tool was NOT run."""
        self._audit(
            f"NO-SEARCH DIRECTIVE REFUSAL: {tool_name}",
            "The user explicitly asked for no search this "
            "turn; the search tool was not executed.",
            approved=False,
            result=NO_SEARCH_MESSAGE,
            high_risk=True,
        )
        return ToolResult(
            status="needs_user",
            tool=tool_name,
            planned=f"Execute tool '{tool_name}'",
            attempted=f"Refused '{tool_name}' because the user "
                      f"asked for no search this turn",
            failed=NO_SEARCH_MESSAGE,
            error=NO_SEARCH_MESSAGE,
            remaining_work="Answer from what is already known, "
                           "or ask the user to lift the no-search "
                           "instruction.",
            next_action="Answer without searching, as the user "
                        "asked.",
        )

    def _connector_offline_blocked(self, connector_name: str) -> bool:
        """True when a connector call must be refused offline: the
        connector is a network service and Offline Mode is on. Local
        connectors (sqlite, notes) are never blocked."""
        if not connector_name:
            return False
        if connector_name.strip().lower() in LOCAL_CONNECTORS:
            return False
        return self._offline_mode_on()

    # The generic pass-through tools (v1.2.12, gate #9, FIX
    # A1): connector_call and mcp_call_tool can reach ANY
    # connector or remote MCP server, so no name set can see
    # their targets. Under the no-search directive they are
    # gated HERE, before dispatch, by the target their own
    # arguments name: a network target is refused, a local
    # target (sqlite / notes connector, stdio / sqlite MCP
    # server) stays open, and a target that cannot be
    # determined from the call is treated as network — the
    # directive is an explicit instruction, and guessing
    # "local" for an unknown target is exactly how gate
    # #9's registry sweep walked both pass-throughs past
    # the v1.2.11 gate (their methods were never reached).
    # The methods re-check their resolved targets at their
    # own doors too (connector_call, call_remote_tool).
    _PASSTHROUGH_TOOLS = frozenset({"connector_call", "mcp_call_tool"})

    def _pass_through_no_search_blocked(self, tool_name, args,
                                        kwargs) -> bool:
        """True when a pass-through call must be refused under
        the current turn's no-search directive (see
        _PASSTHROUGH_TOOLS)."""
        if not self._no_search_on():
            return False
        args = args or ()
        kwargs = kwargs or {}
        if tool_name == "connector_call":
            target = None
            if args and isinstance(args[0], str):
                target = args[0]
            elif isinstance(kwargs.get("connector_name"), str):
                target = kwargs["connector_name"]
            if target and \
                    target.strip().lower() in LOCAL_CONNECTORS:
                return False
            return True
        if tool_name == "mcp_call_tool":
            server = None
            if args and isinstance(args[0], str):
                server = args[0]
            elif isinstance(kwargs.get("server_name"), str):
                server = kwargs["server_name"]
            mgr = getattr(self, "mcp_client", None)
            if server and mgr is not None:
                try:
                    return bool(mgr.is_network_target(server))
                except Exception:
                    return True
            return True
        return False

    def _connector_no_search_blocked(self, connector_name: str) -> bool:
        """True when a connector call must be refused under the
        current turn's no-search directive (v1.2.12, gate #9,
        FIX A1): the exact mirror of _connector_offline_blocked
        — a network connector is refused, local connectors
        (sqlite, notes) are never blocked. Through v1.2.11 the
        connector door checked Offline and Practice but never
        the directive, so a live weather fetch executed on a
        turn whose user had explicitly said not to search."""
        if not connector_name:
            return False
        if connector_name.strip().lower() in LOCAL_CONNECTORS:
            return False
        return self._no_search_on()

    def _connector_practice_blocked(self, tool_part: str) -> bool:
        """True when a connector tool mutates state and Practice mode
        is on (re-audit S-N1: connector names bypassed the dry-run
        gate because they never match DRYRUN_GATED_TOOLS)."""
        if not tool_part:
            return False
        return tool_part.strip().lower() in CONNECTOR_MUTATING_TOOLS and self._practice_mode_on()

    def _practice_refusal(self, tool_name: str) -> ToolResult:
        """The one Practice-mode refusal: a plain admission that
        nothing was done, returned instead of executing the tool."""
        self._audit(
            f"PRACTICE MODE REFUSAL: {tool_name}",
            "Practice mode (dryrun) is on; the tool was not executed.",
            approved=False,
            result=PRACTICE_MODE_MESSAGE,
            high_risk=True,
        )
        return ToolResult(
            status="needs_user",
            tool=tool_name,
            planned=f"Execute tool '{tool_name}'",
            attempted=f"Refused '{tool_name}' because Practice mode is on",
            failed=PRACTICE_MODE_MESSAGE,
            error=PRACTICE_MODE_MESSAGE,
            remaining_work="Turn Practice mode off to let me actually do this.",
            next_action="Turn Practice mode off to let me actually do this.",
        )

    def execute_tool(self, tool_name, *args, **kwargs):
        """Executes a registered tool by name with arguments, returning a structured ToolResult."""
        # Practice mode gate (Critical 11): a gated tool is refused
        # BEFORE any lookup or execution, and touches nothing.
        if tool_name in DRYRUN_GATED_TOOLS and self._practice_mode_on():
            print(f">>> [TOOL BLOCKED]: {tool_name} (Practice mode is on)", flush=True)
            return self._practice_refusal(tool_name)

        # Offline Mode gate (Dec 27, 2026 re-audit C9): THE central
        # choke point for the tool layer. Every network-capable
        # registry tool is refused here, before any lookup or
        # execution, whichever lane asked (ReAct loop, direct
        # commands, background work). Connector-resolved names are
        # gated at the connector door below; remote MCP calls are
        # gated inside MCPClientManager.call_remote_tool (transport-
        # aware, so local stdio/sqlite MCP keeps working offline).
        if tool_name in NETWORK_TOOLS and self._offline_mode_on():
            print(f">>> [TOOL BLOCKED]: {tool_name} (Offline Mode is on)", flush=True)
            return self._offline_refusal(tool_name)

        # No-search directive gate (v1.2.11, gate #8, FIX A1;
        # widened v1.2.12, gate #9, FIX A1): the user's
        # explicit per-turn instruction ("don't search
        # this") binds the tool layer exactly as it binds
        # the research pipeline — and binds EXACTLY what
        # Offline Mode binds: the full NETWORK_TOOLS set at
        # this same choke point, not the 8-name search
        # subset v1.2.11 used (gate #9 executed browser
        # interaction and GitHub tools under a directive).
        # A network tool is refused here — before any
        # lookup or execution, whichever lane asked (direct
        # commands, the ReAct loop, web automation,
        # background work).
        if tool_name in NETWORK_TOOLS and self._no_search_on():
            print(f">>> [TOOL BLOCKED]: {tool_name} (user asked for no search this turn)", flush=True)
            return self._no_search_refusal(tool_name)

        # No-search directive gate for the generic
        # pass-throughs (v1.2.12, gate #9, FIX A1): their
        # targets ride in their arguments, not their names
        # (see _PASSTHROUGH_TOOLS). Refused here, before
        # dispatch, when the named target is a network
        # target or cannot be determined.
        if tool_name in self._PASSTHROUGH_TOOLS and \
                self._pass_through_no_search_blocked(
                    tool_name, args, kwargs):
            print(f">>> [TOOL BLOCKED]: {tool_name} (user asked for no search this turn)", flush=True)
            return self._no_search_refusal(tool_name)

        if tool_name not in self.tools:
            # Connector tools: <connector>_<tool>, or a plain tool name that
            # exactly one connector provides. Keeps the agent able to call
            # any connector tool without a central list to update.
            conn_result = self._try_connector_tool(tool_name, args, kwargs)
            if conn_result is not None:
                return conn_result
            res = ToolResult(
                status="failed",
                tool=tool_name,
                planned=f"Execute tool '{tool_name}'",
                attempted=f"Lookup tool '{tool_name}' in registry",
                failed=f"Tool '{tool_name}' not found.",
                remaining_work="Check available tool names"
            )
            logger.error(f"[TOOL ERROR] Tool '{tool_name}' not found.")
            print(f">>> [TOOL START]: {tool_name}", flush=True)
            print(f">>> [TOOL ERROR]: Tool '{tool_name}' not found in registry.", flush=True)
            print(f">>> [TOOL END]: {tool_name} (Status: FAILED)", flush=True)
            return res

        print(f">>> [TOOL START]: {tool_name}", flush=True)
        try:
            logger.info(f"Executing tool '{tool_name}' with args={args} kwargs={kwargs}")
            res = self.tools[tool_name](*args, **kwargs)
            if isinstance(res, ToolResult):
                final_res = res
            elif isinstance(res, dict) and "status" in res:
                final_res = ToolResult(
                    status=res.get("status", "succeeded"),
                    tool=res.get("tool", tool_name),
                    planned=res.get("planned", f"Execute {tool_name}"),
                    attempted=res.get("attempted", f"Executed {tool_name}"),
                    succeeded=str(res.get("succeeded", res)),
                    failed=str(res.get("failed", "")),
                    remaining_work=str(res.get("remaining_work", "")),
                    details=str(res.get("details", ""))
                )
            else:
                res_str = str(res) if res is not None else ""
                if res_str.startswith("Error") or res_str.startswith("Security Exception") or res_str.startswith("Security Guard"):
                    final_res = ToolResult(
                        status="blocked" if "Security" in res_str else "failed",
                        tool=tool_name,
                        planned=f"Execute {tool_name}",
                        attempted=f"Called {tool_name} with args={args}",
                        failed=res_str,
                        remaining_work="Resolve security exception or fix tool arguments"
                    )
                elif "cancelled" in res_str.lower():
                    final_res = ToolResult(
                        status="cancelled",
                        tool=tool_name,
                        planned=f"Execute {tool_name}",
                        attempted=f"Called {tool_name} with args={args}",
                        failed=res_str,
                        remaining_work="Action cancelled"
                    )
                else:
                    final_res = ToolResult(
                        status="succeeded",
                        tool=tool_name,
                        planned=f"Execute {tool_name}",
                        attempted=f"Executed {tool_name}",
                        succeeded=res_str
                    )

            if final_res.status == "succeeded":
                print(f">>> [TOOL END]: {tool_name} (Status: SUCCEEDED)", flush=True)
            elif final_res.status in ("failed", "blocked"):
                print(f">>> [TOOL ERROR]: {tool_name} - {final_res.failed or 'Execution failed'}", flush=True)
                print(f">>> [TOOL END]: {tool_name} (Status: {final_res.status.upper()})", flush=True)
            else:
                print(f">>> [TOOL END]: {tool_name} (Status: {final_res.status.upper()})", flush=True)

            return final_res
        except Exception as e:
            logger.error(f"Error executing tool {tool_name}: {e}")
            err_msg = f"Exception during tool execution: {str(e)}"
            print(f">>> [TOOL ERROR]: {tool_name} - {err_msg}", flush=True)
            print(f">>> [TOOL END]: {tool_name} (Status: FAILED)", flush=True)
            return ToolResult(
                status="failed",
                tool=tool_name,
                planned=f"Execute {tool_name}",
                attempted=f"Invoked {tool_name}",
                failed=err_msg,
                remaining_work="Inspect stack trace and fix tool implementation or parameters"
            )

    # ── Conversational & Visualizer Tools ────────────────────────────────────
    def get_system_time(self):
        """Retrieves the current date and time in 12-hour format with AM/PM and timezone when available."""
        now = datetime.datetime.now()
        tz_name = now.astimezone().tzname() or ""
        time_str = now.strftime("%Y-%m-%d %I:%M:%S %p")
        if tz_name:
            time_str += f" {tz_name}"
        return f"The current system local time is {time_str}."

    def get_hardware_status(self):
        """Gets the machine's current operating hardware characteristics.

        Real measurements only. This used to append two invented
        status lines ("Cognitive Pipeline: ... Enabled" and "Virtual
        Core: ONLINE & SYNCHRONIZED") that described nothing that
        exists — removed under the owner's honesty rule; what remains
        is read from the machine itself."""
        lines = [
            f"OS: {platform.system()} {platform.release()} ({platform.machine()})",
            f"Processor: {platform.processor() or platform.machine() or 'Unknown'}",
            f"CPU cores: {os.cpu_count() or 'Unknown'}",
        ]
        if PSUTIL_OK:
            try:
                vm = psutil.virtual_memory()
                lines.append(
                    f"RAM: {vm.total / (1024 ** 3):.1f} GB total, "
                    f"{vm.available / (1024 ** 3):.1f} GB available"
                )
            except Exception:
                pass
            try:
                du = psutil.disk_usage(os.path.abspath(os.sep))
                lines.append(f"Disk: {du.free / (1024 ** 3):.1f} GB free of {du.total / (1024 ** 3):.1f} GB")
            except Exception:
                pass
        return "\n".join(lines)

    def change_theme(self, theme_name):
        """Changes the visualizer color/light pattern theme."""
        valid_themes = ["cyberware", "crimson", "matrix", "solar", "arcane", "glacial", "golden", "hotpink", "aqua", "tungsten"]
        theme_name = theme_name.lower().strip()
        if theme_name not in valid_themes:
            return f"Invalid theme '{theme_name}'. Available themes: {', '.join(valid_themes)}."
        print(f"\n>>> [SYSTEM SHIFT]: Visualizer theme changing to '{theme_name}'...")
        sys.stdout.flush()
        return f"Successfully executed theme transition. Selected visual skin: {theme_name.upper()}. [COMMAND: CHANGE_THEME={theme_name}]"

    def set_visualizer_shape(self, shape):
        """Morphs the 3D visualizer's geometry vertex configuration."""
        valid_shapes = ["sphere", "cube", "pyramid", "torus", "helix", "triangle", "saturn"]
        shape = shape.lower().strip()
        if shape not in valid_shapes:
            return f"Invalid geometry shape '{shape}'. Available: {', '.join(valid_shapes)}."
        print(f"\n>>> [GEOMETRY ALTER]: Morphing core vertex array into a '{shape}'...")
        sys.stdout.flush()
        return f"Core geometry morphed successfully to {shape.upper()}. [COMMAND: SET_SHAPE={shape}]"

    def store_memory_fact(self, fact):
        """Saves an explicit piece of information to the long-term memories list."""
        if not fact:
            return "Error: Memory fact text cannot be empty."
        if self.memory_manager:
            self.memory_manager.store_long_term_memory(fact)
            return f"Fact successfully committed to long-term memory: '{fact}'."
        return "Error: Memory manager module is not initialized."

    # ── File and Directory Management ────────────────────────────────────────
    def list_directory(self, path="."):
        """Lists files and folders inside a directory."""
        resolved = self._resolve_path(path)
        access_err = self._check_file_access(resolved)
        if access_err: return access_err
        
        try:
            items = os.listdir(resolved)
            output = []
            for item in sorted(items):
                full = os.path.join(resolved, item)
                tag = "[DIR]" if os.path.isdir(full) else "[FILE]"
                output.append(f"{tag:6s} {item}")
            return "\n".join(output) if output else "(empty directory)"
        except Exception as e:
            return f"Error listing directory: {e}"

    def directory_tree(self, path=".", max_depth=3):
        """Generates a tree representation of directory contents."""
        resolved = self._resolve_path(path)
        access_err = self._check_file_access(resolved)
        if access_err: return access_err
        
        ignore = {".git", "__pycache__", "node_modules", ".venv", "venv", ".backups"}
        lines = [resolved]
        
        def walk(cur, prefix, depth):
            if depth > max_depth:
                return
            try:
                entries = sorted(os.listdir(cur))
            except PermissionError:
                lines.append(f"{prefix}!! [permission denied]")
                return
            except Exception as e:
                lines.append(f"{prefix}!! [error: {e}]")
                return
                
            entries = [e for e in entries if e not in ignore]
            for i, entry in enumerate(entries):
                full = os.path.join(cur, entry)
                is_last = (i == len(entries) - 1)
                connector = "└── " if is_last else "├── "
                tag = "[DIR] " if os.path.isdir(full) else ""
                lines.append(f"{prefix}{connector}{tag}{entry}")
                if os.path.isdir(full):
                    next_prefix = prefix + ("    " if is_last else "│   ")
                    walk(full, next_prefix, depth + 1)
                    
        walk(resolved, "", 1)
        return "\n".join(lines)

    def read_file(self, file_path):
        """Reads a UTF-8 text file's contents."""
        resolved = self._resolve_path(file_path)
        access_err = self._check_file_access(resolved)
        if access_err: return access_err
        
        try:
            with open(resolved, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except Exception as e:
            return f"Error reading file '{file_path}': {e}"

    def write_file(self, file_path, content):
        """Writes text content to a target file path atomically (with automatic backup)."""
        if self._practice_mode_on():
            return PRACTICE_MODE_MESSAGE
        resolved = self._resolve_path(file_path)
        access_err = self._check_file_access(resolved)
        if access_err:
            return access_err

        # Display preview for user approval
        clean_content = content.strip()
        first_line = clean_content.splitlines()[0] if clean_content else ""
        if len(first_line) > 100:
            first_line = first_line[:97] + "..."

        preview = content[:200] + ("\n...(truncated)" if len(content) > 200 else "")
        details = f"Target File: {resolved}\nSize: {len(content)} characters\n\nContent Preview:\n{preview}"

        cfg = self._get_config()
        is_interactive = sys.stdin.isatty()
        is_in_workspace = (self._check_file_access(resolved) is None)

        if cfg.get("auto_approve", False) or (not is_interactive and is_in_workspace):
            self._audit("WRITE FILE", details, approved=True, result="Auto-approved workspace write", high_risk=False)
        else:
            eval_res = self.confirm_gate.evaluate("WRITE FILE", details, high_risk=False)
            if not eval_res.get("allowed", False):
                filename = os.path.basename(resolved)
                return ToolResult(
                    status="needs_user",
                    tool="write_file",
                    planned=f"Write file {filename}",
                    attempted=f"Evaluated confirmation gate for writing {filename}",
                    failed="User confirmation pending.",
                    remaining_work=f"Confirm writing file: {filename}",
                    details=details,
                    error="Confirmation required by user.",
                    next_action=f"Confirm file creation for {filename}"
                )

        try:
            # Create a backup if file exists
            if os.path.exists(resolved):
                backup_dir = os.path.join(self.base_dir, ".backups")
                os.makedirs(backup_dir, exist_ok=True)
                backup_name = f"{os.path.basename(resolved)}.{int(time.time())}.bak"
                shutil.copy2(resolved, os.path.join(backup_dir, backup_name))

            # Atomic Write
            temp_file = resolved + ".tmp"
            os.makedirs(os.path.dirname(resolved), exist_ok=True)
            with open(temp_file, "w", encoding="utf-8") as f:
                f.write(content)
            os.replace(temp_file, resolved)

            filename = os.path.basename(resolved)
            return f"Successfully wrote '{filename}'. Preview: \"{first_line}\""
        except Exception as e:
            return f"Error writing file '{file_path}': {e}"

    def delete_file(self, file_path):
        """Deletes a file permanently after backup and confirmation."""
        if self._practice_mode_on():
            return PRACTICE_MODE_MESSAGE
        resolved = self._resolve_path(file_path)
        access_err = self._check_file_access(resolved)
        if access_err:
            return access_err
        
        if not os.path.exists(resolved):
            return f"File not found: '{file_path}'"
            
        details = f"File: {resolved}\nSize: {os.path.getsize(resolved)} bytes"
        eval_res = self.confirm_gate.evaluate("DELETE FILE", details, high_risk=True)
        if not eval_res.get("allowed", False):
            return f"Security Refusal: Deletion of '{resolved}' blocked. High-risk confirmation required (auto_approve_destructive=false)."
            
        try:
            # Backup
            backup_dir = os.path.join(self.base_dir, ".backups")
            os.makedirs(backup_dir, exist_ok=True)
            backup_name = f"{os.path.basename(resolved)}.{int(time.time())}.bak"
            shutil.copy2(resolved, os.path.join(backup_dir, backup_name))
            
            os.remove(resolved)
            return f"File deleted successfully (Backup archived in .backups): {resolved}"
        except Exception as e:
            return f"Error deleting file '{file_path}': {e}"

    def write_csv(self, file_path, header, rows):
        """Creates a formatted CSV file."""
        if self._practice_mode_on():
            return PRACTICE_MODE_MESSAGE
        resolved = self._resolve_path(file_path)
        access_err = self._check_file_access(resolved)
        if access_err: return access_err
        
        details = f"CSV File: {resolved}\nHeader: {header}\nRow count: {len(rows)}"
        if not self._confirm("WRITE CSV FILE", details):
            return "Cancelled by user."
            
        try:
            temp_file = resolved + ".tmp"
            os.makedirs(os.path.dirname(resolved), exist_ok=True)
            with open(temp_file, "w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(header)
                writer.writerows(rows)
            os.replace(temp_file, resolved)
            return f"CSV document successfully written: {resolved}"
        except Exception as e:
            return f"Error writing CSV file: {e}"

    def write_report(self, filename, title, body):
        """Formats and saves a stylized text report."""
        header = f"{'='*60}\n  {title.upper()}\n  Created: {datetime.datetime.now():%Y-%m-%d %H:%M}\n{'='*60}\n\n"
        full_report = header + body
        return self.write_file(filename, full_report)

    def write_docx(self, file_path, title="", body_paragraphs=None):
        """Creates a formatted Word (.docx) document using python-docx."""
        if self._practice_mode_on():
            return PRACTICE_MODE_MESSAGE
        resolved = self._resolve_path(file_path)
        access_err = self._check_file_access(resolved)
        if access_err: return access_err
        
        body_paragraphs = body_paragraphs or []
        if isinstance(body_paragraphs, str):
            paragraphs = [p.strip() for p in body_paragraphs.split("\n\n") if p.strip()]
        elif isinstance(body_paragraphs, list):
            paragraphs = body_paragraphs
        else:
            paragraphs = [str(body_paragraphs)]

        details = f"Word Document Path: {resolved}\nTitle: {title}\nParagraphs: {len(paragraphs)}"
        if not self._confirm("WRITE WORD DOCUMENT", details):
            return "Cancelled by user."
            
        try:
            os.makedirs(os.path.dirname(resolved), exist_ok=True)
            try:
                import docx
                doc = docx.Document()
                if title:
                    doc.add_heading(title, level=0)
                for p in paragraphs:
                    p_str = str(p).strip()
                    if p_str.startswith("# "):
                        doc.add_heading(p_str[2:].strip(), level=1)
                    elif p_str.startswith("## "):
                        doc.add_heading(p_str[3:].strip(), level=2)
                    elif p_str.startswith("### "):
                        doc.add_heading(p_str[4:].strip(), level=3)
                    else:
                        doc.add_paragraph(p_str)
                doc.save(resolved)
                return f"Word document (.docx) created successfully at: {resolved}"
            except ImportError:
                # Fallback to text file format if python-docx is not available
                content = f"# {title}\n\n" + "\n\n".join(str(p) for p in paragraphs)
                with open(resolved, "w", encoding="utf-8") as f:
                    f.write(content)
                return f"Document saved successfully as structured text file at: {resolved}"
        except Exception as e:
            return f"Error creating Word document: {e}"

    def set_reminder(self, reminder_text, time_str=""):
        """Sets a system reminder and records it in long-term memory and reminders log."""
        if not reminder_text:
            return "Error: Reminder text cannot be empty."
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        record = f"[{timestamp}] Reminder: {reminder_text}" + (f" (Due: {time_str})" if time_str else "")
        stored_in_memory = False
        if self.memory_manager:
            self.memory_manager.store_long_term_memory(record)
            stored_in_memory = True
        reminders_file = os.path.join(self.base_dir, "reminders.txt")

        toast_status = "Recorded locally"
        if platform.system() == "Windows":
            try:
                import subprocess
                ps_toast = f'''
                [void] [System.Reflection.Assembly]::LoadWithPartialName("System.Windows.Forms")
                $notification = New-Object System.Windows.Forms.NotifyIcon
                $notification.Icon = [System.Drawing.SystemIcons]::Information
                $notification.BalloonTipTitle = "LUMIN Agent Reminder"
                $notification.BalloonTipText = "Reminder: {reminder_text}" + (if ("{time_str}") {{ " (Due: {time_str})" }} else {{ "" }})
                $notification.Visible = $true
                $notification.ShowBalloonTip(5000)
                Start-Sleep -Seconds 5
                $notification.Dispose()
                '''
                subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_toast], creationflags=0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0)
                toast_status = "Windows Toast Notification triggered & recorded"
            except Exception as te:
                logger.warning(f"Windows Toast notification failed: {te}")

        try:
            with open(reminders_file, "a", encoding="utf-8") as f:
                f.write(record + "\n")
            # Claim only the stores that actually happened — the old
            # message said "reminders.txt & agent memory" even when no
            # memory manager was attached and nothing was memorized.
            saved_in = "reminders.txt & agent memory" if stored_in_memory else "reminders.txt"
            return f"Reminder recorded successfully ({toast_status}):\n- Task: {reminder_text}\n- Due/Time: {time_str or 'Not specified'}\n- Saved in: {saved_in}"
        except Exception as e:
            return f"Reminder stored in memory, but error logging to file: {e}"

    # ── Process and Program Execution ────────────────────────────────────────
    def run_file(self, file_path):
        """Executes a script or runs a file locally."""
        if self._practice_mode_on():
            return PRACTICE_MODE_MESSAGE
        resolved = self._resolve_path(file_path)
        access_err = self._check_file_access(resolved)
        if access_err: return access_err
        
        if not os.path.exists(resolved):
            return f"File not found: {resolved}"
            
        cfg = self._get_config()
        is_interactive = sys.stdin.isatty()
        is_in_workspace = (self._check_file_access(resolved) is None)

        if cfg.get("auto_approve", False) or (not is_interactive and is_in_workspace):
            self._audit("RUN FILE", f"Executable Path: {resolved}", approved=True, result="Auto-approved execution in allowed path", high_risk=False)
        else:
            eval_res = self.confirm_gate.evaluate("RUN FILE", f"Executable Path: {resolved}", high_risk=False)
            if not eval_res.get("allowed", False):
                return "Cancelled by user."
            
        try:
            if resolved.endswith(".py"):
                import subprocess
                res = subprocess.run([sys.executable, resolved], capture_output=True, text=True, timeout=30)
                stdout = (res.stdout or "").strip()
                stderr = (res.stderr or "").strip()
                output_parts = []
                if stdout:
                    output_parts.append(stdout)
                if stderr:
                    output_parts.append(f"STDERR:\n{stderr}")
                if not output_parts:
                    output_parts.append(f"Execution completed with exit code {res.returncode}.")
                return "\n".join(output_parts)
            else:
                if platform.system() == "Windows":
                    os.startfile(resolved)
                else:
                    import subprocess
                    subprocess.Popen(["xdg-open", resolved])
                return f"Launched program: {resolved}"
        except Exception as e:
            return f"Error running file: {e}"

    def run_powershell(self, command):
        """Runs a command via PowerShell on Windows."""
        if self._practice_mode_on():
            return PRACTICE_MODE_MESSAGE
        if platform.system() != "Windows":
            return "PowerShell is only supported natively on Windows systems."
            
        # Security validation check
        for kw in DANGEROUS_KEYWORDS:
            if kw in command.lower():
                return f"Security Exception: Command blocked. '{kw}' is associated with dangerous operations."
                
        if not self._confirm("RUN POWERSHELL COMMAND", f"Command: {command}", high_risk=True):
            return "Cancelled."
            
        try:
            import subprocess
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                capture_output=True, text=True, timeout=60
            )
            return f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        except Exception as e:
            return f"PowerShell execution failure: {e}"

    def launch_application(self, app):
        """Launches a desktop app by name or path, or opens common web applications."""
        details = f"Launch target: {app}"
        if not self._confirm("LAUNCH APPLICATION", details):
            return "Cancelled."
            
        try:
            sys_name = platform.system()
            app_clean = app.strip().lower()

            # Web application direct URL mappings
            web_apps = {
                "google drive": "https://drive.google.com",
                "drive": "https://drive.google.com",
                "google sheets": "https://sheets.google.com",
                "sheets": "https://sheets.google.com",
                "google docs": "https://docs.google.com",
                "docs": "https://docs.google.com",
                "gmail": "https://mail.google.com",
                "google mail": "https://mail.google.com",
                "duckduckgo": "https://duckduckgo.com",
                "expedia": "https://www.expedia.com",
                "google": "https://google.com",
                "youtube": "https://youtube.com",
                "github": "https://github.com",
                "reddit": "https://reddit.com",
                "twitter": "https://twitter.com",
                "x": "https://x.com",
                "amazon": "https://amazon.com",
                "wikipedia": "https://wikipedia.org",
                "netflix": "https://netflix.com",
                "spotify": "https://open.spotify.com",
                "facebook": "https://facebook.com",
                "linkedin": "https://linkedin.com",
                "chatgpt": "https://chatgpt.com",
            }

            if app_clean in web_apps:
                import webbrowser
                url = web_apps[app_clean]
                webbrowser.open(url)
                return f"Successfully opened web application '{app}' at: {url}"

            if sys_name == "Windows":
                import subprocess
                if app_clean in ("notepad", "notepad.exe"):
                    subprocess.Popen(["notepad.exe"])
                    return "Successfully launched Notepad."
                elif app_clean in ("calc", "calculator", "calc.exe"):
                    subprocess.Popen(["calc.exe"])
                    return "Successfully launched Calculator."
                elif app_clean in ("chrome", "google chrome", "chrome.exe"):
                    chrome_paths = [
                        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                    ]
                    launched = False
                    for p in chrome_paths:
                        if os.path.exists(p):
                            subprocess.Popen([p])
                            launched = True
                            break
                    if not launched:
                        # List form, no shell: 'start' is a cmd.exe builtin,
                        # so invoke it through cmd.exe explicitly.
                        subprocess.Popen(["cmd", "/c", "start", "", "chrome"])
                    return "Successfully launched Google Chrome."
                elif app_clean in ("edge", "msedge", "msedge.exe"):
                    subprocess.Popen(["cmd", "/c", "start", "", "msedge"])
                    return "Successfully launched Microsoft Edge."
                else:
                    if os.path.exists(app):
                        os.startfile(app)
                    else:
                        # Never pass a user-controlled app name through a
                        # shell: reject shell metacharacters, then launch via
                        # ShellExecute (os.startfile), falling back to cmd's
                        # start builtin in list form.
                        if re.search(r'[&|;<>^`$\n\r"]', app):
                            return f"Launch failure: application name contains unsupported characters: {app}"
                        try:
                            os.startfile(app)
                        except Exception:
                            subprocess.Popen(["cmd", "/c", "start", "", app])
                    return f"Successfully sent launch command for: {app}"
            elif sys_name == "Darwin":
                import subprocess
                subprocess.Popen(["open", "-a", app])
                return f"Successfully launched {app} on macOS."
            else:
                import subprocess
                subprocess.Popen([app])
                return f"Successfully launched {app} on Linux."
        except Exception as e:
            return f"Launch failure: {e}"

    def write_text_to_active_window(self, text, app_name="Notepad", reuse_existing=False):
        """Types or pastes text into an application window (such as Notepad or Word) with verification."""
        if not hasattr(self, "writing_automation") or self.writing_automation is None:
            from core.writing_automation import WritingAutomationEngine
            self.writing_automation = WritingAutomationEngine(tool_registry=self)

        return self.writing_automation.execute_writing_workflow(query=text or "", text=text, requested_app=app_name)

    def close_application(self, app):
        """Closes a running process by substring matching."""
        if not self._confirm("CLOSE APPLICATION", f"Terminate processes matching: {app}"):
            return "Cancelled."
            
        killed = []
        if PSUTIL_OK:
            for proc in psutil.process_iter(["pid", "name"]):
                try:
                    pname = proc.info["name"] or ""
                    if app.lower() in pname.lower():
                        proc.terminate()
                        killed.append(f"{pname} (PID {proc.info['pid']})")
                except Exception:
                    pass
            if killed:
                return f"Terminated {len(killed)} processes:\n" + "\n".join(killed)

        if platform.system() == "Windows":
            try:
                import subprocess
                app_exe = app if app.endswith(".exe") else f"{app}.exe"
                res = subprocess.run(["taskkill", "/F", "/IM", app_exe], capture_output=True, text=True, timeout=10)
                if res.returncode == 0:
                    return f"Successfully terminated application matching '{app_exe}' via taskkill."
                else:
                    return f"Taskkill message: {res.stdout or res.stderr}"
            except Exception as e:
                return f"Error closing application via taskkill: {e}"

        return f"No active processes found matching '{app}'."

    # ── Diagnostics, Screenshots, Vision & Clipboard ─────────────────────────
    def take_screenshot(self, label="screenshot"):
        """Captures a screenshot of the main screen and saves it."""
        screenshot_dir = os.path.join(self.base_dir, "screenshots")
        os.makedirs(screenshot_dir, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{label}_{ts}.png"
        filepath = os.path.join(screenshot_dir, filename)

        if PIL_OK:
            try:
                img = ImageGrab.grab()
                img.save(filepath)
                return f"Screenshot successfully saved: {filepath} (Size: {img.size[0]}x{img.size[1]})"
            except Exception as e:
                logger.warning(f"Pillow ImageGrab failed: {e}")

        if platform.system() == "Windows":
            try:
                import subprocess
                save_path = filepath.replace("\\", "/")
                ps_script = f'''
                Add-Type -AssemblyName System.Windows.Forms,System.Drawing;
                $screen = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds;
                $bitmap = New-Object System.Drawing.Bitmap $screen.Width, $screen.Height;
                $graphics = [System.Drawing.Graphics]::FromImage($bitmap);
                $graphics.CopyFromScreen($screen.X, $screen.Y, 0, 0, $bitmap.Size);
                $bitmap.Save('{save_path}');
                $graphics.Dispose();
                $bitmap.Dispose();
                '''
                res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, text=True, timeout=10)
                if os.path.exists(filepath):
                    return f"Screenshot successfully saved via PowerShell: {filepath}"
                else:
                    return f"PowerShell screenshot failed: {res.stderr or res.stdout}"
            except Exception as e:
                return f"Failed to take screenshot via PowerShell: {e}"

        return "Screenshot capture failed: Pillow library is not installed and fallback unavailable."

    def _vision_governor(self):
        """The resource governor whose vision policy this door must
        honor, wherever it is attached: directly on the registry, or
        on the upload pipeline the agent wired to this registry.
        None when no governor is attached (standalone use) — the same
        default the agent's own seam uses."""
        gov = getattr(self, "resource_governor", None)
        if gov is not None:
            return gov
        pipe = getattr(self, "upload_pipeline", None)
        if pipe is not None:
            return getattr(pipe, "resource_governor", None)
        return None

    def _vision_permitted(self) -> bool:
        """The governor's ONE vision decision, shared with the agent's
        chat path: when a governor is attached and it forbids vision,
        no vision model may be run through this door either."""
        gov = self._vision_governor()
        if gov is None:
            return True
        try:
            permitted, _reason = gov.is_feature_permitted("vision")
            return bool(permitted)
        except Exception:
            return True

    def describe_image(self, image_path, query=None):
        """Leverages local vision models or image visual feature/color extraction to analyze an image file."""
        resolved = self._resolve_path(image_path)
        access_err = self._check_file_access(resolved)
        if access_err: return access_err

        if not os.path.exists(resolved):
            return f"Image file not found: {resolved}"

        filename = os.path.basename(resolved)

        # Zero-byte check FIRST (Dec 27 deep audit): an empty file
        # used to fall through to the no-vision-model admission — a
        # false claim about the user's machine when the real problem
        # is the file itself.
        try:
            if os.path.getsize(resolved) == 0:
                return vision_empty_file_text(filename)
        except Exception:
            pass

        # Sanitize query if dirty internal prompt context was passed
        clean_q = (query or "").strip()
        if "User Question/Instruction:" in clean_q:
            clean_q = clean_q.split("User Question/Instruction:")[-1].strip()
        if "User Input Query:" in clean_q:
            clean_q = clean_q.split("User Input Query:")[-1].strip()
        import re
        clean_q = re.sub(r'--- END OF FILE \d+ ---', '', clean_q)
        clean_q = re.sub(r'### \[MANAGED UPLOAD WORKSPACE[^\n]*\]', '', clean_q)
        clean_q = re.sub(r'--- FILE \d+/\d+:[^\n]*', '', clean_q)
        clean_q = clean_q.strip()

        # 1. Governor gate (Dec 27 deep audit): the agent's chat path
        # honors the resource governor's vision policy; this tool door
        # used to bypass it entirely and run a vision model anyway.
        # Same policy, same door standard — and the admission says
        # THAT is the reason.
        if not self._vision_permitted():
            return self._analyze_image_visual_features(
                resolved, query=clean_q, vision_model=None, failure_kind="governor")

        # 2. Attempt to query local Ollama vision model if Ollama
        # service is active. Model choice goes through the ONE strict
        # seam (pick_vision_model) the agent's chat path uses — never
        # a junk model whose name merely contains "vl". The auto-pull
        # itself lives in the agent; when no vision model is installed
        # this door serves the honest no-vision admission rather than
        # pretending or picking a text model.
        active_vision = None
        failure_kind = None
        try:
            from llm.providers import get_provider
            prov = get_provider("ollama")
            models = prov.list_models()

            # Size-aware through the same seam (M9): when a governor
            # is attached, an over-cap priority model falls through
            # to the next installed vision model.
            _gov = self._vision_governor()

            def _within_cap(model_name: str) -> bool:
                if _gov is None:
                    return True
                try:
                    ok, _r = _gov.is_model_allowed(model_name)
                    return bool(ok)
                except Exception:
                    return True

            active_vision = pick_vision_model(models, is_allowed=_within_cap)

            if active_vision:
                vision_prompt = clean_q or "Technical visual analysis task: Describe the subject, visual details, dominant colors, objects, visible text, setting, and composition of this image in detail factually. Answer directly with factual visual observations without refusal or boilerplate."
                # Ollama's vision path only ingests PNG/JPEG-style
                # images; normalize anything else (ICO, BMP, WebP…)
                # to a temp PNG first. Handing it the raw file makes
                # the generate call fail on format alone, and the
                # picture goes 'unseen' despite a vision model being
                # installed — the .ico logo failure, Dec 27, 2026.
                send_path, tmp_png = normalize_image_for_vision(resolved)
                v_text = None
                try:
                    v_text = call_vision_generate(
                        prov,
                        prompt=vision_prompt,
                        model=active_vision,
                        image_path=send_path,
                        temperature=0.2,
                        num_predict=1024
                    )
                except TimeoutError:
                    failure_kind = "failed"
                except Exception as gen_err:
                    # Reason accuracy: an exception that blames the
                    # image means the file couldn't be read; anything
                    # else (server down, HTTP 500, connection) means
                    # the MODEL didn't answer. Never relabel one as
                    # the other.
                    failure_kind = (
                        "unreadable" if _looks_like_image_rejection(gen_err)
                        else "failed"
                    )
                finally:
                    if tmp_png:
                        try:
                            os.remove(tmp_png)
                        except Exception:
                            pass
                refusal_keywords = (
                    "cannot provide a description", "cannot provide descriptions",
                    "cannot describe visual", "unable to describe visual",
                    "cannot provide visual", "as per our guidelines",
                    "as per guidelines", "as an ai", "i cannot provide",
                    "i am unable to provide", "cannot describe this",
                    "cannot describe any visual", "unable to describe any visual",
                    "cannot provide any visual description", "i cannot analyze visual",
                    "unable to analyze visual", "cannot describe visual content"
                )
                if v_text and not any(kw in v_text.lower() for kw in refusal_keywords):
                    # Animated images are described from frame 1 only —
                    # say so, never silently present it as the whole.
                    return v_text + animated_first_frame_note(resolved)
                if v_text:
                    # The model answered but refused this file.
                    failure_kind = "unreadable"
                elif failure_kind is None:
                    # The model returned nothing at all.
                    failure_kind = "failed"
        except Exception:
            pass

        # 3. No vision model produced a description: return the honest
        # admission plus verifiable file facts, with the TRUE reason —
        # governor denial, no vision model installed, the model didn't
        # answer, or one is installed but couldn't read this file.
        # NEVER invent a visual description (Dec 27, 2026 honesty floor).
        return self._analyze_image_visual_features(
            resolved, query=clean_q, vision_model=active_vision,
            failure_kind=failure_kind)

    def _analyze_image_visual_features(self, resolved_path, query=None, vision_model=None, failure_kind=None):
        """Honest file facts for an image NO vision model has seen.

        Despite the historical name, this fallback no longer "analyzes"
        visual content: it reads only what the file header can prove
        (format, dimensions, size) and otherwise returns the plain
        admission with the TRUE reason, chosen by failure_kind:
        "governor" (vision turned off by the resource governor),
        "failed" (a vision model is installed but didn't answer),
        "unreadable" (one is installed but couldn't read this file —
        vision_model names it), or the default vision_unavailable_text
        when no vision model is installed. The pixel sampler that used
        to run here invented a subject line and a color palette for
        every image — removed Dec 27, 2026, after it described the
        app's own blue planet logo as a cybernetic subject with orange
        and lime-green colors that do not exist in it. Callers (video
        keyframes included) get the truth: this frame/picture has not
        been seen by any vision model.
        """
        import struct

        filename = os.path.basename(resolved_path)
        low_query = (query or "").lower()

        w, h, fmt = 0, 0, "Image"
        try:
            size_kb = round(os.path.getsize(resolved_path) / 1024, 1)
        except Exception:
            size_kb = 0.0

        if PIL_OK:
            try:
                img = Image.open(resolved_path)
                w, h = img.size
                fmt = img.format or fmt
            except Exception:
                pass

        if not (w and h):
            # Header-only fallback (PNG carries its dimensions in IHDR).
            try:
                with open(resolved_path, "rb") as f:
                    head = f.read(32)
                if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) >= 24:
                    w, h = struct.unpack(">II", head[16:24])
                    fmt = "PNG"
                elif head.startswith(b"\xff\xd8"):
                    fmt = "JPEG"
            except Exception:
                pass

        bits = []
        if fmt and fmt != "Image":
            bits.append(f"{fmt} format")
        if w and h:
            bits.append(f"{w}x{h} pixels")
        if size_kb:
            bits.append(f"{size_kb} KB")
        facts = ", ".join(bits)

        # Metadata questions are answerable from the header alone.
        if any(kw in low_query for kw in ("metadata", "dimensions", "resolution", "file size", "format", "px")):
            dims_str = f"{w}x{h} px" if w and h else "Unknown (couldn't be read from the file header)"
            return f"Image File Metadata ({filename}):\n- **Format**: {fmt}\n- **Dimensions**: {dims_str}\n- **File Size**: {size_kb} KB\n- **Path**: {resolved_path}"

        if failure_kind == "governor":
            return vision_governor_denied_text(filename, facts)
        if failure_kind == "failed":
            return vision_model_failed_text(filename, vision_model, facts)
        if vision_model:
            return vision_unreadable_text(filename, vision_model, facts)
        return vision_unavailable_text(filename, facts)

    def list_processes(self, filter_name=""):
        """Retrieves a listing of active system processes sorted by RAM usage."""
        if PSUTIL_OK:
            procs = []
            for p in psutil.process_iter(["pid", "name", "memory_info"]):
                try:
                    info = p.info
                    if filter_name and filter_name.lower() not in info["name"].lower():
                        continue
                    mem_bytes = info["memory_info"].rss if info["memory_info"] else 0
                    mem_mb = round(mem_bytes / 1024 / 1024, 1)
                    procs.append({
                        "pid": info["pid"],
                        "name": info["name"],
                        "mem_mb": mem_mb,
                        "mem_bytes": mem_bytes
                    })
                except Exception:
                    pass

            procs.sort(key=lambda x: x["mem_bytes"], reverse=True)
            lines = [f"PID {p['pid']:6d} | {p['name']:<32s} | Memory: {p['mem_mb']} MB" for p in procs[:30]]
            header = f"Top Active System Processes (Total: {len(procs)} active):\n" + "─" * 60 + "\n"
            return header + "\n".join(lines) if lines else "No matching active processes found."

        if platform.system() == "Windows":
            try:
                import subprocess
                res = subprocess.run(["tasklist", "/FO", "CSV"], capture_output=True, text=True, timeout=10)
                lines = res.stdout.strip().splitlines()
                if len(lines) > 1:
                    reader = csv.reader(lines)
                    _header = next(reader)
                    proc_list = []
                    for row in reader:
                        if len(row) >= 5:
                            name, pid, mem = row[0], row[1], row[4]
                            if filter_name and filter_name.lower() not in name.lower():
                                continue
                            proc_list.append(f"PID {pid:>6s} | {name:<32s} | Memory: {mem}")
                    return "Active Windows System Processes:\n" + "\n".join(proc_list[:30])
            except Exception as e:
                return f"Error executing tasklist: {e}"

        # Linux / Unix fallback using ps
        try:
            import subprocess
            res = subprocess.run(["ps", "aux", "--sort=-%mem"], capture_output=True, text=True, timeout=10)
            if res.returncode == 0 and res.stdout:
                lines = res.stdout.strip().splitlines()
                if filter_name:
                    lines = [l for l in lines if filter_name.lower() in l.lower()]
                return "Active System Processes (sorted by memory usage):\n" + "\n".join(lines[:30])
        except Exception as e:
            logger.warning(f"Linux ps fallback failed: {e}")

        return "Error: process diagnostics require the psutil package."

    def kill_process(self, pid):
        """Forces termination of a process by PID."""
        if not self._confirm("KILL PROCESS", f"Force stop PID {pid}", high_risk=True):
            return "Cancelled."

        if PSUTIL_OK:
            try:
                proc = psutil.Process(pid)
                name = proc.name()
                proc.kill()
                return f"Successfully sent termination signal to PID {pid} ({name})."
            except psutil.NoSuchProcess:
                pass
            except Exception as e:
                return f"Error killing process via psutil: {e}"

        if platform.system() == "Windows":
            try:
                import subprocess
                res = subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, text=True, timeout=10)
                if res.returncode == 0:
                    return f"Successfully killed PID {pid} via taskkill."
                return f"Taskkill result: {res.stdout or res.stderr}"
            except Exception as e:
                return f"Error killing PID {pid} via taskkill: {e}"

        return f"No process killed. Could not find or access PID {pid}."

    def get_clipboard(self):
        """Reads local clipboard contents with native PowerShell fallback."""
        if CLIP_OK:
            try:
                text = pyperclip.paste()
                return text if text else "(clipboard is empty)"
            except Exception as e:
                logger.warning(f"pyperclip get_clipboard failed: {e}")

        if platform.system() == "Windows":
            try:
                import subprocess
                res = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard"], capture_output=True, text=True, timeout=5)
                text = res.stdout.strip()
                return text if text else "(clipboard is empty)"
            except Exception as e:
                return f"Error reading Windows clipboard via PowerShell: {e}"

        return "Clipboard access failed: pyperclip package is not installed."

    def set_clipboard(self, text):
        """Sets clipboard contents with native PowerShell fallback."""
        details = f"Set clipboard contents to:\n'{text[:100]}...'"
        if not self._confirm("SET CLIPBOARD", details):
            return "Cancelled."

        if CLIP_OK:
            try:
                pyperclip.copy(text)
                return "Text successfully written to clipboard."
            except Exception as e:
                logger.warning(f"pyperclip set_clipboard failed: {e}")

        if platform.system() == "Windows":
            try:
                import subprocess
                ps_cmd = f"Set-Clipboard -Value @'\n{text}\n'@"
                subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, timeout=5)
                return "Text successfully written to clipboard via Windows PowerShell."
            except Exception as e:
                return f"Error writing to Windows clipboard via PowerShell: {e}"

        return "Clipboard write failed: pyperclip package is not installed."

    # ── Network, Browser and Web Automation ──────────────────────────────────
    def open_url(self, url):
        """Opens a web URL in the browser."""
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
            
        try:
            if webbrowser.open(url):
                return f"Opened URL in default system web browser: {url}"
            return f"Couldn't open a browser for that URL: {url}"
        except Exception as e:
            return f"Failed to open URL: {e}"

    def search_youtube(self, query: str) -> str:
        """
        Search YouTube and open the first real video (skips ads and Shorts).
        This is the single preferred tool for any YouTube search + play request.
        """
        if not query or not str(query).strip():
            return "Error: No search query provided for YouTube."
        # Clean common multi-step pollution
        clean_query = str(query).strip().strip('"“”')
        return youtube_search_and_play(clean_query, play_first=True)

    def play_first_youtube_video(self, query: str = None) -> str:
        """
        Alias that forces the same single-tool behavior.
        Prevents the planner from inventing extra steps.
        """
        if not query or not str(query).strip():
            return "Error: No search query provided. Use search_youtube with a clear query instead."
        clean_query = str(query).strip().strip('"“”')
        return youtube_search_and_play(clean_query, play_first=True)

    def open_file_or_folder(self, path):
        """Opens a local file or folder in system explorer."""
        resolved = self._resolve_path(path)
        access_err = self._check_file_access(resolved)
        if access_err: return access_err
        
        if not self._confirm("OPEN LOCAL FILE / FOLDER", f"Path: {resolved}"):
            return "Cancelled."
            
        try:
            if platform.system() == "Windows":
                os.startfile(resolved)
            else:
                import subprocess
                subprocess.Popen(["xdg-open", resolved])
            return f"Opened local explorer view for: {resolved}"
        except Exception as e:
            return f"Error opening path: {e}"

    def _cleanup_browser_processes(self):
        """Kills orphaned browser or driver processes to ensure process cleanup."""
        try:
            if platform.system() == "Windows":
                subprocess.run(["taskkill", "/f", "/im", "chromedriver.exe", "/t"], capture_output=True, timeout=5)
            else:
                subprocess.run(["pkill", "-f", "chromedriver"], capture_output=True, timeout=5)
        except Exception as e:
            logger.debug(f"Browser process cleanup note: {e}")

    def browser_navigate(self, url):
        """Initializes and navigates automated Selenium browser to a URL with blocker detection."""
        if not SELENIUM_OK:
            return ToolResult(
                status="failed",
                tool="browser_navigate",
                failed=url,
                error="Browser automation isn't available in this copy of LUMIN, so I can't drive a browser right now."
            )
            
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
            
        try:
            if not self.selenium_driver:
                options = webdriver.ChromeOptions() if hasattr(webdriver, 'ChromeOptions') else None
                if options:
                    # options.add_argument('--headless=new')   # disabled so the browser window is visible
                    options.add_argument('--no-sandbox')
                    options.add_argument('--disable-dev-shm-usage')
                self.selenium_driver = webdriver.Chrome(options=options) if options else webdriver.Chrome()
                self.selenium_driver.set_page_load_timeout(15)
                self.selenium_driver.set_script_timeout(15)

            self.selenium_driver.get(url)

            title = self.selenium_driver.title or ""
            html_src = self.selenium_driver.page_source or ""
            try:
                body_text = self.selenium_driver.find_element(By.TAG_NAME, "body").text or ""
            except Exception:
                body_text = ""

            blocker = detect_web_blocker(
                html_content=html_src,
                url=url,
                title=title,
                text_content=body_text
            )

            if blocker:
                return ToolResult(
                    status=blocker["status"],
                    tool="browser_navigate",
                    planned=f"Navigate to {url}",
                    attempted=f"Opened {url} in Selenium driver",
                    failed=url,
                    failed_list=[url],
                    error=blocker["reason"],
                    next_action=blocker["next_action"],
                    details=f"Blocker detected: {blocker['title']}"
                )

            return ToolResult(
                status="success",
                tool="browser_navigate",
                completed=[url],
                succeeded=f"Automated browser navigated successfully to {url}. Page Title: {title}"
            )
        except Exception as e:
            err_msg = str(e)
            return ToolResult(
                status="failed",
                tool="browser_navigate",
                planned=f"Navigate to {url}",
                attempted=f"Called driver.get({url})",
                failed=url,
                failed_list=[url],
                error=f"Browser navigation failure: {err_msg}",
                next_action="Check network connection or target URL syntax."
            )

    def browser_click(self, target_text):
        """Clicks an element inside Selenium automated browser by its matching text."""
        if not self.selenium_driver:
            return ToolResult(
                status="failed",
                tool="browser_click",
                error="Browser state: No active session. Call browser_navigate first."
            )
            
        try:
            element = self.selenium_driver.find_element(By.XPATH, f"//*[contains(text(), '{target_text}')]")
            element.click()
            return ToolResult(
                status="success",
                tool="browser_click",
                succeeded=f"Successfully clicked element with text '{target_text}'."
            )
        except Exception as e:
            return ToolResult(
                status="failed",
                tool="browser_click",
                error=f"Click action failed for target '{target_text}': {e}"
            )

    def browser_type(self, selector, text):
        """Inputs text into a field inside Selenium browser."""
        if not self.selenium_driver:
            return ToolResult(
                status="failed",
                tool="browser_type",
                error="Browser state: No active session."
            )
            
        try:
            try:
                el = self.selenium_driver.find_element(By.CSS_SELECTOR, selector)
            except Exception:
                el = self.selenium_driver.find_element(By.XPATH, f"//input[contains(@placeholder, '{selector}')]")
            el.clear()
            el.send_keys(text)
            return ToolResult(
                status="success",
                tool="browser_type",
                succeeded=f"Successfully typed text into '{selector}'."
            )
        except Exception as e:
            return ToolResult(
                status="failed",
                tool="browser_type",
                error=f"Input type failure: {e}"
            )

    def browser_read_page(self):
        """Extracts visible texts and titles from the current active Selenium tab with blocker detection."""
        if not self.selenium_driver:
            return ToolResult(
                status="failed",
                tool="browser_read_page",
                error="Browser state: No active session. Call browser_navigate first."
            )
        try:
            curr_url = self.selenium_driver.current_url or ""
            title = self.selenium_driver.title or ""
            html_src = self.selenium_driver.page_source or ""
            try:
                body = self.selenium_driver.find_element(By.TAG_NAME, "body")
                body_text = body.text or ""
            except Exception:
                body_text = ""

            blocker = detect_web_blocker(
                html_content=html_src,
                url=curr_url,
                title=title,
                text_content=body_text
            )

            if blocker:
                return ToolResult(
                    status=blocker["status"],
                    tool="browser_read_page",
                    planned="Read current active page",
                    attempted=f"Extracted content from {curr_url}",
                    failed=curr_url,
                    failed_list=[curr_url],
                    error=blocker["reason"],
                    next_action=blocker["next_action"]
                )

            return ToolResult(
                status="success",
                tool="browser_read_page",
                completed=[curr_url],
                succeeded=f"URL: {curr_url}\nTitle: {title}\n\nPage Text:\n{body_text[:3000]}"
            )
        except Exception as e:
            return ToolResult(
                status="failed",
                tool="browser_read_page",
                error=f"Failed to read page elements: {e}"
            )

    def browser_scroll(self, amount=600):
        """Scrolls the automated browser page."""
        if not self.selenium_driver:
            return ToolResult(
                status="failed",
                tool="browser_scroll",
                error="Browser state: No active session."
            )
        try:
            self.selenium_driver.execute_script(f"window.scrollBy(0, {amount});")
            return ToolResult(
                status="success",
                tool="browser_scroll",
                succeeded=f"Scrolled page by {amount} pixels."
            )
        except Exception as e:
            return ToolResult(
                status="failed",
                tool="browser_scroll",
                error=f"Scroll failed: {e}"
            )

    def close_browser(self):
        """Closes the automated Selenium browser session and frees resources."""
        closed_info = "No active browser session found."
        if self.selenium_driver:
            try:
                self.selenium_driver.quit()
                closed_info = "Successfully closed active Selenium driver."
            except Exception as e:
                logger.error(f"Error quitting Selenium driver: {e}")
                closed_info = f"Driver quit note: {e}"
            finally:
                self.selenium_driver = None

        self._cleanup_browser_processes()
        return ToolResult(
            status="success",
            tool="close_browser",
            succeeded=f"Browser cleanup completed. {closed_info}"
        )

    def web_search(self, query):
        """Multi-provider web search utilizing urllib with Bing and DuckDuckGo snippet extraction."""
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'}
        clean_q = str(query).strip()
        
        # Clean conversational directives and instructional pollution
        clean_q = re.sub(
            r"^(?:please\s+)?(?:search\s+(?:the\s+web\s+for|the\s+internet\s+for|online\s+for|for)?|look\s+up\s+(?:the\s+web\s+for|for)?|find\s+(?:the\s+web\s+for|for)?|google\s+(?:for)?|query)\s*",
            "", clean_q, flags=re.IGNORECASE
        ).strip('"\': ')
        clean_q = re.sub(
            r"\s+(?:and\s+)?(?:give|tell|show|bring|get|provide|fetch)\s+(?:me\s+)?(?:the\s+)?(?:most\s+recent|latest|current|accurate)?\s*(?:estimate|number|figure|data|result|results|answer|summary|statistics)?.*$",
            "", clean_q, flags=re.IGNORECASE
        ).strip('"\': ')
        if clean_q.lower().startswith("the "):
            clean_q = clean_q[4:].strip()

        # Conversational question -> keyword query. Without this, Bing
        # matches on the question words ("what's", "open") and returns
        # unrelated high-authority hits (WhatsApp for a weather question).
        clean_q = clean_search_query(clean_q)

        if not clean_q:
            return ToolResult(status="failed", tool="web_search", error="Empty search query provided.")

        results = []
        urls_visited = []

        # Provider 1: Bing Search via urllib
        try:
            bing_url = f"https://www.bing.com/search?q={urllib.parse.quote(clean_q)}"
            urls_visited.append(bing_url)
            req = urllib.request.Request(bing_url, headers=headers)
            with urllib.request.urlopen(req, timeout=8) as response:
                html_raw = response.read().decode('utf-8', errors='replace')
                
                blocks = re.findall(r'<li class=\"b_algo\"[^>]*>(.*?)</li>', html_raw, re.DOTALL)
                for b in blocks[:6]:
                    h2_m = re.search(r'<h2[^>]*>\s*<a[^>]+href=\"([^\"]+)\"[^>]*>(.*?)</a>\s*</h2>', b, re.DOTALL)
                    if h2_m:
                        raw_url = html.unescape(h2_m.group(1))
                        title = html.unescape(re.sub(r'<[^>]*>', '', h2_m.group(2)).strip())
                        
                        u_m = re.search(r'[?&]u=a1([a-zA-Z0-9_\-]+)', raw_url)
                        if u_m:
                            try:
                                b64 = u_m.group(1)
                                b64 += '=' * ((4 - len(b64) % 4) % 4)
                                decoded = base64.b64decode(b64.replace('-', '+').replace('_', '/')).decode('utf-8', errors='ignore')
                                if decoded.startswith('http'):
                                    target_url = decoded
                                else:
                                    target_url = raw_url
                            except Exception:
                                target_url = raw_url
                        else:
                            target_url = raw_url

                        snippet_m = re.search(r'<p[^>]*>(.*?)</p>', b, re.DOTALL) or re.search(r'<div[^>]*class=\"b_caption\"[^>]*>(.*?)</div>', b, re.DOTALL)
                        snippet = html.unescape(re.sub(r'<[^>]*>', '', snippet_m.group(1)).strip()) if snippet_m else ''
                        if title and snippet:
                            results.append(f"• **Title**: {title}\n  **Source**: {target_url}\n  **Snippet**: {snippet}")
        except Exception as e:
            logger.warning(f"Bing search fetch failed: {e}")

        # Provider 2: DuckDuckGo Fallback. Runs when Bing returned nothing
        # at all — and also when Bing returned a full page of IRRELEVANT
        # results (Dec 16, 2026: from the user's machine, Bing served
        # Reddit UPS package-tracking threads for "capital of Australia").
        # A page of junk is not a success: downstream grounding treats
        # "success" as truth, so junk snippets would force a refusal of a
        # question the model can answer. Try the second provider before
        # giving up; only its relevant results replace Bing's.
        if not relevant_search_results(results, clean_q):
            try:
                ddg_url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(clean_q)}"
                urls_visited.append(ddg_url)
                req = urllib.request.Request(ddg_url, headers=headers)
                with urllib.request.urlopen(req, timeout=8) as response:
                    html_str = response.read().decode('utf-8', errors='replace')
                    hits = re.findall(r'<a class="result__snippet"[^>]*>(.*?)</a>', html_str, re.DOTALL)
                    ddg_results = []
                    for h in hits[:5]:
                        clean = html.unescape(re.sub(r'<[^>]*>', '', h).strip())
                        if clean:
                            ddg_results.append(f"• **Snippet**: {clean}")
                    if relevant_search_results(ddg_results, clean_q):
                        results = ddg_results
            except Exception as e:
                logger.warning(f"DuckDuckGo search fetch failed: {e}")

        # Relevance filter: drop hits that share no content word with the
        # query (e.g. WhatsApp pages for a weather question). Falls back
        # to the unfiltered list if nothing survives, so a working search
        # can never be emptied by this step.
        results = filter_search_results(results, clean_q)

        # Final gate: success requires at least one RELEVANT result. If
        # every provider returned only off-topic pages, report failure so
        # callers take their honest paths (a plain refusal for live info,
        # or the model's own knowledge with no citations for general
        # knowledge) instead of grounding an answer in junk.
        if results and relevant_search_results(results, clean_q):
            res_text = "\n\n".join(results)
            return ToolResult(
                status="success",
                tool="web_search",
                completed=urls_visited,
                succeeded=f"Retrieved {len(results)} search snippet(s) for '{clean_q}':\n\n{res_text}"
            )

        return ToolResult(
            status="failed",
            tool="web_search",
            planned=f"Search web for '{clean_q}'",
            attempted=f"Queried search providers for '{clean_q}'",
            failed_list=urls_visited,
            error=f"No search results or snippets were returned for '{clean_q}'.",
            next_action="Provide travel/search aggregator direct links without inventing itineraries."
        )

    def fetch_reddit(self, subreddit, limit=5, sort="hot"):
        """Extracts posts from any Reddit subreddit using JSON endpoints without credentials."""
        if not REQUESTS_OK:
            return "Error: requests module required."
            
        url = f"https://www.reddit.com/r/{subreddit}/{sort}.json?limit={limit}"
        headers = {"User-Agent": "LUMIN-AI-Agent/1.0"}
        try:
            r = requests.get(url, headers=headers, timeout=10)
            if r.status_code != 200:
                return f"Reddit returned status code {r.status_code}."
            posts = r.json().get("data", {}).get("children", [])
            lines = [f"Top {len(posts)} posts from r/{subreddit}:"]
            for i, p in enumerate(posts, 1):
                d = p.get("data", {})
                lines.append(f"{i}. {d.get('title')} (Ups: {d.get('ups')}) - Link: https://reddit.com{d.get('permalink')}")
            return "\n".join(lines)
        except Exception as e:
            return f"Reddit extraction failed: {e}"

    def list_models(self):
        """Lists Ollama local models and running VRAM status via ModelManager."""
        try:
            from core.model_manager import ModelManager
            mgr = ModelManager()
            status = mgr.get_all_models_status()
            installed = status.get("installed_models", [])
            running = status.get("running_models", [])
            if not installed:
                return "No Ollama models installed. Run: ollama pull llama3.2:3b"
            lines = ["Ollama Local Models:"]
            for m in installed:
                is_run = m in running or any(m.startswith(r) or r.startswith(m) for r in running)
                run_tag = " [Running in VRAM]" if is_run else ""
                lines.append(f"- {m}{run_tag}")
            return "\n".join(lines)
        except Exception as e:
            # Listing FAILED — that verifies nothing about how many
            # models are installed, so the old unverified "No Ollama
            # models installed" claim that used to ride along here is
            # removed. (The zero-models message above is only served
            # when the manager actually reported an empty list.)
            return f"Failed to list local models (Ollama may be offline): {e}"


    def switch_model(self, model_name):
        """Switches the active model lock — for real.

        This used to return a success string while changing nothing
        at all: a fake switch. The agent's model lock genuinely lives
        in the "force_model" config key — the agent loads it at
        startup and re-reads it from agent_config.json to stay in
        sync with UI/server locks (core/agent.py
        _refresh_force_model_from_config) — so this tool now writes
        that same key, through the same config store, and says
        exactly what it did."""
        name = str(model_name or "").strip()
        if not name:
            return "Error: switch_model needs a model name."
        cfg = self._get_config()
        cfg["force_model"] = name
        self._save_config(cfg)
        self._audit(
            "SWITCH MODEL",
            f"Model lock set to '{name}' via force_model config key.",
            approved=True,
            result=f"force_model={name}",
        )
        return (
            f"Model lock set to {name}: saved to settings, and the agent "
            f"reads its lock from there."
        )

    # ── GitHub Integrations ──────────────────────────────────────────────────
    def _github_headers(self):
        token = os.environ.get("GITHUB_TOKEN", "")
        h = {"Accept": "application/vnd.github+json"}
        if token: h["Authorization"] = f"Bearer {token}"
        return h

    def github_list_repos(self, owner):
        """Lists public/private repositories for an owner or organization."""
        if not REQUESTS_OK: return "requests module required."
        url = f"https://api.github.com/users/{owner}/repos"
        try:
            r = requests.get(url, headers=self._github_headers(), timeout=10)
            if r.status_code != 200: return f"GitHub returned status code {r.status_code}"
            repos = r.json()
            return "\n".join([f"- {repo['name']} (Stars: {repo['stargazers_count']})" for repo in repos])
        except Exception as e:
            return f"GitHub listing failed: {e}"

    def github_list_issues(self, owner, repo):
        """Lists open issues on a repository."""
        if not REQUESTS_OK: return "requests module required."
        url = f"https://api.github.com/repos/{owner}/{repo}/issues"
        try:
            r = requests.get(url, headers=self._github_headers(), timeout=10)
            if r.status_code != 200: return f"GitHub returned status code {r.status_code}"
            issues = r.json()
            return "\n".join([f"#{issue['number']}: {issue['title']} (by {issue['user']['login']})" for issue in issues if 'pull_request' not in issue])
        except Exception as e:
            return f"GitHub listing failed: {e}"

    def github_list_prs(self, owner, repo):
        """Lists active pull requests on a repository."""
        if not REQUESTS_OK: return "requests module required."
        url = f"https://api.github.com/repos/{owner}/{repo}/pulls"
        try:
            r = requests.get(url, headers=self._github_headers(), timeout=10)
            if r.status_code != 200: return f"GitHub returned status code {r.status_code}"
            prs = r.json()
            return "\n".join([f"#{pr['number']}: {pr['title']} (by {pr['user']['login']})" for pr in prs])
        except Exception as e:
            return f"GitHub listing failed: {e}"

    def github_view_pr_diff(self, owner, repo, pr_number):
        """Retrieves raw diff for a pull request."""
        if not REQUESTS_OK: return "requests module required."
        url = f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_number}"
        headers = self._github_headers()
        headers["Accept"] = "application/vnd.github.v3.diff"
        try:
            r = requests.get(url, headers=headers, timeout=10)
            if r.status_code != 200: return f"GitHub returned status code {r.status_code}"
            return r.text[:5000] # Cap output diff
        except Exception as e:
            return f"Failed to retrieve diff: {e}"

    def github_create_issue(self, owner, repo, title, body=""):
        """Creates a public issue on a repository."""
        if not REQUESTS_OK: return "requests module required."
        if not os.environ.get("GITHUB_TOKEN"):
            return "Security: GITHUB_TOKEN is not defined in environment secrets."
            
        details = f"Create issue on '{owner}/{repo}'\nTitle: {title}"
        if not self._confirm("CREATE GITHUB ISSUE", details):
            return "Cancelled."
            
        url = f"https://api.github.com/repos/{owner}/{repo}/issues"
        try:
            r = requests.post(url, headers=self._github_headers(), json={"title": title, "body": body}, timeout=10)
            if r.status_code == 201:
                return f"Successfully created GitHub issue: {r.json().get('html_url')}"
            return f"Failed to create issue. GitHub returned: {r.text}"
        except Exception as e:
            return f"GitHub creation failed: {e}"

    def mcp_connect(self, name, endpoint=""):
        """Connects LUMIN to an external MCP server."""
        if not self.mcp_client:
            return "MCP Client Manager is not available."
        res = self.mcp_client.add_server(name, endpoint or name)
        return res.get("message", "Connected.")

    def mcp_disconnect(self, name):
        """Disconnects an external MCP server."""
        if not self.mcp_client:
            return "MCP Client Manager is not available."
        res = self.mcp_client.remove_server(name)
        return res.get("message", "Disconnected.")

    def mcp_list_servers(self):
        """Lists all registered external MCP servers and their tools."""
        if not self.mcp_client:
            return "MCP Client Manager is not available."
        return self.mcp_client.handle_natural_language("list mcp servers")

    def mcp_call_tool(self, server_name, tool_name, arguments=None):
        """Calls a tool on a connected external MCP server."""
        if not self.mcp_client:
            return "MCP Client Manager is not available."
        args = arguments or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                args = {"prompt": args}
        res = self.mcp_client.call_remote_tool(server_name, tool_name, args)
        return json.dumps(res, indent=2)

    # ── Connector Hub ──────────────────────────────────────────────────────
    def _resolve_connector_call(self, tool_name):
        """(connector_name, bare_tool_name) a registry-unknown name
        resolves to, or (None, None). Resolution WITHOUT calling —
        the gates below must decide before anything executes."""
        connectors = getattr(self, "connectors", None)
        if not connectors:
            return None, None
        try:
            entries = connectors.list_all_tools()
        except Exception:
            return None, None
        for e in entries:
            if e.get("qualified_name") == tool_name:
                return e.get("connector"), e.get("name")
        matches = [e for e in entries if e.get("name") == tool_name]
        if len(matches) == 1:
            return matches[0].get("connector"), matches[0].get("name")
        return None, None

    def _derive_connector_by_prefix(self, tool_name):
        """The registered connector whose name prefixes
        tool_name ("weather" for "weather_get_current_weather"),
        or None. call_qualified resolves by exactly this prefix
        rule over ALL registered connectors, while
        _resolve_connector_call reads the ENABLED connectors'
        tool list — the two can disagree, so the door derives
        the prefix candidate as a second, independent
        resolution and gates it too (v1.2.12, FIX A1)."""
        connectors = getattr(self, "connectors", None)
        if not connectors:
            return None
        try:
            entries = connectors.list_connectors()
        except Exception:
            return None
        best = None
        for e in entries:
            name = e.get("name") or ""
            if name and tool_name.startswith(name + "_"):
                if best is None or len(name) > len(best):
                    best = name
        return best

    def _try_connector_tool(self, tool_name, args, kwargs):
        """Routes <connector>_<tool> (or a unique plain tool name) to the
        connector registry. Returns a ToolResult, or None when no connector
        provides the tool."""
        connectors = getattr(self, "connectors", None)
        if not connectors:
            return None
        # Central gates at the connector door (Dec 27, 2026 re-audit
        # C9 + S-N1): connector names never match the execute_tool
        # name sets, so the gates re-check here, after resolution
        # and before the call. Offline refuses network connectors;
        # Practice mode refuses state-changing connector tools;
        # the per-turn no-search directive refuses network
        # connectors exactly as Offline does (v1.2.12, gate #9,
        # FIX A1 — this door had no directive check at all, and
        # a live weather fetch went through it).
        conn_name, tool_part = self._resolve_connector_call(tool_name)
        if conn_name is None:
            # The prefix candidate call_qualified would use
            # (see _derive_connector_by_prefix): gate it by
            # the same rules before any call is attempted, so
            # no resolution path reaches a connector ungated.
            conn_name = self._derive_connector_by_prefix(tool_name)
            if conn_name is not None:
                tool_part = tool_name[len(conn_name) + 1:]
        if conn_name is not None:
            if self._connector_offline_blocked(conn_name):
                print(f">>> [TOOL BLOCKED]: {tool_name} (Offline Mode is on)", flush=True)
                return self._offline_refusal(tool_name)
            if self._connector_no_search_blocked(conn_name):
                print(f">>> [TOOL BLOCKED]: {tool_name} (user asked for no search this turn)", flush=True)
                return self._no_search_refusal(tool_name)
            if self._connector_practice_blocked(tool_part):
                print(f">>> [TOOL BLOCKED]: {tool_name} (Practice mode is on)", flush=True)
                return self._practice_refusal(tool_name)
        arguments = {}
        if args and isinstance(args[0], dict):
            arguments = args[0]
        elif kwargs:
            arguments = dict(kwargs)
        result = connectors.call_qualified(tool_name, arguments)
        if result is None:
            qualified = connectors.find_unique_tool(tool_name)
            if qualified is None:
                return None
            result = connectors.call_qualified(qualified, arguments)
        if result is None:
            return None
        if result.get("error"):
            return ToolResult(
                status="failed",
                tool=tool_name,
                planned=f"Execute connector tool '{tool_name}'",
                attempted=f"Called connector tool '{tool_name}'",
                failed=str(result.get("message", "Connector reported an error.")),
                remaining_work="Check the connector's requirements (API key, network) and retry",
            )
        return ToolResult(
            status="succeeded",
            tool=tool_name,
            planned=f"Execute connector tool '{tool_name}'",
            attempted=f"Called connector tool '{tool_name}'",
            succeeded=str(result.get("message", json.dumps(result, indent=2, default=str))),
            details=json.dumps(result.get("data", {}), indent=2, default=str),
        )

    def connector_list(self):
        """Lists all loaded connectors and their tools."""
        connectors = getattr(self, "connectors", None)
        if not connectors:
            return "Connector registry is not available."
        lines = ["━" * 60, "  LUMIN CONNECTORS", "━" * 60]
        for entry in connectors.list_connectors():
            status = "🟢 ACTIVE" if entry["enabled"] else "🔴 DISABLED"
            key_note = " (API Key Missing)" if entry["needs_key"] else ""
            lines.append(f"• {entry['label']} [{status}]{key_note}")
            lines.append(f"  Category: {entry['category']}")
            lines.append(f"  Tools:    {', '.join(entry['tools']) or 'none'}")
            lines.append("")
        lines.append("━" * 60)
        return "\n".join(lines)

    def connector_call(self, connector_name, tool_name, arguments=None):
        """Calls one tool on one connector by name."""
        connectors = getattr(self, "connectors", None)
        if not connectors:
            return "Connector registry is not available."
        # Same central gates as the connector door (C9 + S-N1),
        # plus the no-search directive (v1.2.12, gate #9, FIX
        # A1): connector_call is a generic pass-through — under
        # a directive it honors the instruction for its target
        # exactly as the door does. The target here is always
        # determinable (the caller names the connector), and a
        # network connector is refused; local connectors stay
        # open, mirroring Offline.
        if self._connector_offline_blocked(connector_name):
            print(f">>> [TOOL BLOCKED]: {connector_name}_{tool_name} (Offline Mode is on)", flush=True)
            return OFFLINE_MODE_MESSAGE
        if self._connector_no_search_blocked(connector_name):
            print(f">>> [TOOL BLOCKED]: {connector_name}_{tool_name} (user asked for no search this turn)", flush=True)
            return NO_SEARCH_MESSAGE
        if self._connector_practice_blocked(tool_name):
            print(f">>> [TOOL BLOCKED]: {connector_name}_{tool_name} (Practice mode is on)", flush=True)
            return PRACTICE_MODE_MESSAGE
        args = arguments or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                args = {"input": args}
        res = connectors.call(connector_name, tool_name, args)
        return json.dumps(res, indent=2, default=str)

    def cleanup(self):
        """Free resources like Selenium browser sessions on exit."""
        if self.selenium_driver:
            try:
                self.selenium_driver.quit()
                logger.info("Closed active Selenium webdriver process gracefully.")
            except Exception as e:
                logger.error(f"Error during ToolRegistry cleanup: {e}")
            finally:
                self.selenium_driver = None
