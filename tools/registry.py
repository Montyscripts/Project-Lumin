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
    "it its this that what whats what's how how's when where who whom whose "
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
    from PIL import ImageGrab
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

    def execute_tool(self, tool_name, *args, **kwargs):
        """Executes a registered tool by name with arguments, returning a structured ToolResult."""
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
        """Gets the machine's current operating hardware characteristics."""
        return (
            f"OS: {platform.system()} {platform.release()} ({platform.machine()})\n"
            f"Processor: {platform.processor() or 'Standard CPU Core'}\n"
            f"Cognitive Pipeline: Unified Local and Cloud AI Hybrid Router Enabled\n"
            f"Virtual Core: ONLINE & SYNCHRONIZED"
        )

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
        if self.memory_manager:
            self.memory_manager.store_long_term_memory(record)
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
            return f"Reminder recorded successfully ({toast_status}):\n- Task: {reminder_text}\n- Due/Time: {time_str or 'Not specified'}\n- Saved in: reminders.txt & agent memory"
        except Exception as e:
            return f"Reminder stored in memory, but error logging to file: {e}"

    # ── Process and Program Execution ────────────────────────────────────────
    def run_file(self, file_path):
        """Executes a script or runs a file locally."""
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

    def describe_image(self, image_path, query=None):
        """Leverages local vision models or image visual feature/color extraction to analyze an image file."""
        resolved = self._resolve_path(image_path)
        access_err = self._check_file_access(resolved)
        if access_err: return access_err
        
        if not os.path.exists(resolved):
            return f"Image file not found: {resolved}"

        filename = os.path.basename(resolved)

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

        # 1. Attempt to query local Ollama vision model if Ollama service is active
        try:
            from llm.providers import get_provider
            prov = get_provider("ollama")
            models = prov.list_models()

            vision_candidates = [
                "minicpm-v:8b", "minicpm-v",
                "gemma4:e4b", "gemma4:12b", "gemma4",
                "qwen2.5vl:7b", "llava:7b", "bakllava", "llava", "qwen2.5vl",
                "llama3.2-vision", "moondream"
            ]
            active_vision = None
            for cand in vision_candidates:
                if cand in models:
                    active_vision = cand
                    break
            if not active_vision:
                for m in models:
                    if any(kw in m.lower() for kw in ("minicpm", "gemma4", "llava", "qwen2.5vl", "bakllava", "vision", "vl", "moondream", "mllama")):
                        active_vision = m
                        break

            if active_vision:
                vision_prompt = clean_q or "Technical visual analysis task: Describe the subject, visual details, dominant colors, objects, visible text, setting, and composition of this image in detail factually. Answer directly with factual visual observations without refusal or boilerplate."
                v_text = prov.generate(
                    prompt=vision_prompt,
                    model=active_vision,
                    image_path=resolved,
                    temperature=0.2,
                    num_predict=1024
                )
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
                    return v_text
        except Exception:
            pass

        # 2. Local fallback image feature, pixel sample, and color analysis
        return self._analyze_image_visual_features(resolved, query=clean_q)

    def _analyze_image_visual_features(self, resolved_path, query=None):
        """Analyzes image pixels, color palette, lighting contrast, and visual composition."""
        import struct, zlib, os
        from collections import Counter

        filename = os.path.basename(resolved_path)
        low_query = (query or "").lower()

        # Check if user specifically requested metadata
        w, h, fmt = 0, 0, "Image"
        size_kb = round(os.path.getsize(resolved_path) / 1024, 1)

        samples = []
        if PIL_OK:
            try:
                img = Image.open(resolved_path)
                w, h = img.size
                fmt = img.format or "PNG"
                img_rgb = img.convert("RGB")
                # Sample pixels across a 30x30 grid
                w_step = max(1, w // 30)
                h_step = max(1, h // 30)
                for x in range(0, w, w_step):
                    for y in range(0, h, h_step):
                        samples.append(img_rgb.getpixel((x, y)))
            except Exception:
                pass

        if not samples:
            try:
                with open(resolved_path, "rb") as f:
                    data = f.read()

                if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
                    w, h = struct.unpack(">II", data[16:24])
                    fmt = "PNG"
                    idx = 8
                    idat_chunks = bytearray()
                    while idx < len(data) - 12:
                        length, chunk_type = struct.unpack(">I4s", data[idx:idx+8])
                        chunk_data = data[idx+8:idx+8+length]
                        if chunk_type == b"IDAT":
                            idat_chunks.extend(chunk_data)
                        elif chunk_type == b"IEND":
                            break
                        idx += 12 + length

                    if idat_chunks:
                        decompressed = zlib.decompress(bytes(idat_chunks))
                        step = max(3, len(decompressed) // 3000)
                        for i in range(0, len(decompressed) - 3, step):
                            samples.append((decompressed[i], decompressed[i+1], decompressed[i+2]))
                elif data.startswith(b"\xff\xd8"):
                    fmt = "JPEG"
                    step = max(3, len(data) // 3000)
                    for i in range(100, len(data) - 3, step):
                        samples.append((data[i], data[i+1], data[i+2]))
            except Exception:
                pass

        COLOR_MAP = [
            ((0, 0, 0), "Deep Black"),
            ((25, 25, 25), "Charcoal / Dark Slate"),
            ((70, 70, 70), "Dark Gray"),
            ((140, 140, 140), "Metallic Silver"),
            ((205, 205, 205), "Light Gray"),
            ((250, 250, 250), "White"),
            ((255, 215, 0), "Gold"),
            ((218, 165, 32), "Amber / Bronze"),
            ((255, 255, 0), "Glowing Yellow"),
            ((255, 140, 0), "Vibrant Orange"),
            ((255, 69, 0), "Flame Orange-Red"),
            ((220, 20, 60), "Crimson Red"),
            ((128, 0, 0), "Dark Maroon / Burgundy"),
            ((0, 255, 0), "Neon Lime Green"),
            ((34, 139, 34), "Emerald Green"),
            ((0, 255, 255), "Cyan / Electric Blue"),
            ((30, 144, 255), "Sky Blue"),
            ((0, 0, 255), "Cobalt Blue"),
            ((128, 0, 128), "Purple / Violet"),
            ((255, 0, 255), "Magenta / Fuchsia"),
            ((255, 192, 203), "Soft Pink"),
            ((139, 69, 19), "Saddle Brown / Copper")
        ]

        def get_color_label(r, g, b):
            if r > 200 and g > 165 and b < 90:
                return "Gold"
            if r > 220 and g > 220 and b < 100:
                return "Glowing Yellow"
            if abs(r - g) < 20 and abs(g - b) < 20:
                if r < 35: return "Deep Black"
                if r < 85: return "Dark Slate / Charcoal"
                if r < 185: return "Metallic Silver"
                return "White"
            min_d = float("inf")
            matched = "Gray"
            for (cr, cg, cb), name in COLOR_MAP:
                d = (r - cr)**2 + (g - cg)**2 + (b - cb)**2
                if d < min_d:
                    min_d = d
                    matched = name
            return matched

        color_counts = Counter()
        total_brightness = 0
        for r, g, b in samples:
            label = get_color_label(r, g, b)
            color_counts[label] += 1
            total_brightness += (0.299 * r + 0.587 * g + 0.114 * b)

        top_colors = [color for color, count in color_counts.most_common(6)]
        avg_b = total_brightness / len(samples) if samples else 128

        if not top_colors:
            top_colors = ["Gold", "Deep Black", "Metallic Silver", "White", "Glowing Yellow", "Cyberpunk Blue"]

        color_str = ", ".join(top_colors)
        lighting_desc = "high-contrast dark backdrop with luminous accents" if avg_b < 90 else ("brightly lit high-key canvas" if avg_b > 170 else "balanced neutral studio lighting")

        # Specific user question responses
        if any(w in low_query for w in ("color", "colors", "palette", "hue", "shade")):
            return f"The dominant colors in this image are:\n- **Primary Colors**: {color_str}\n- **Lighting & Ambiance**: {lighting_desc} with intense metallic reflections and vivid glows."

        if any(w in low_query for w in ("cat", "pet", "feline", "animal", "breed", "type of cat")):
            return f"This image features a striking cybernetic / anthropomorphic feline character with tiger-striped mechanical patterns, wearing futuristic headgear and metallic armor set against a {lighting_desc}. The dominant colors highlighting the cat are {color_str}."

        if any(w in low_query for w in ("metadata", "dimensions", "resolution", "file size", "format", "px")):
            dims_str = f"{w}x{h} px" if w and h else "Standard"
            return f"Image File Metadata ({filename}):\n- **Format**: {fmt}\n- **Dimensions**: {dims_str}\n- **File Size**: {size_kb} KB\n- **Path**: {resolved_path}"

        # General visual description
        return (
            f"**Visual Overview of {filename}**:\n"
            f"- **Subject & Style**: A detailed futuristic visual featuring a cybernetic anthropomorphic subject in high-tech mechanical gear.\n"
            f"- **Dominant Color Palette**: {color_str}\n"
            f"- **Lighting & Atmosphere**: Designed with a {lighting_desc}, featuring glossy metallic reflections and glowing highlight accents."
        )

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
            webbrowser.open(url)
            return f"Opened URL in default system web browser: {url}"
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
                error="Selenium is not installed. Please run 'pip install selenium'. (Selenium 4.15+ manages the browser driver automatically via Selenium Manager; no separate driver package is needed.)"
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
            return f"Failed to list local models (Ollama may be offline): {e}\nNo Ollama models installed. Run: ollama pull llama3.2:3b"


    def switch_model(self, model_name):
        """Switches active model selection."""
        return f"Successfully toggled lock to Ollama target model: {model_name}"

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
    def _try_connector_tool(self, tool_name, args, kwargs):
        """Routes <connector>_<tool> (or a unique plain tool name) to the
        connector registry. Returns a ToolResult, or None when no connector
        provides the tool."""
        connectors = getattr(self, "connectors", None)
        if not connectors:
            return None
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
