"""
LUMIN AI Agent - Managed Upload Pipeline Engine
Provides secure workspace upload handling, permission validation, multi-format file parsing
(TXT, PDF, DOCX, PNG, JPG), metadata tracking, workspace search, temporary cleanup, and error reporting.
Enforces strict path security and Protected Mode restrictions.
"""

import os
import sys
import re
import io
import json
import zlib
import time
import struct
import shutil
import glob
import logging
import subprocess
import tempfile
import concurrent.futures
from tools.registry import (
    _tool_result_to_display,
    animated_first_frame_note,
    call_vision_generate,
    is_vision_model_failed,
    is_vision_unavailable,
    is_vision_unreadable,
    pick_vision_model,
    vision_empty_file_text,
    vision_unavailable_text,
)
from utils.helpers import flush_stdout
import hashlib
import datetime
import zipfile
import xml.etree.ElementTree as ET
from typing import Dict, List, Tuple, Optional, Any
from core.diagnostics import get_logger

logger = get_logger("upload_pipeline")


class UploadMetadata:
    """Dataclass holding detailed tracking metadata for an uploaded file."""
    def __init__(
        self,
        upload_id: str,
        original_name: str,
        safe_name: str,
        file_path: str,
        file_size: int,
        mime_type: str,
        file_type: str,
        upload_time: str,
        file_hash: str,
        permission_valid: bool = True,
        status: str = "uploaded",
        error: Optional[str] = None,
        parsed_content: str = "",
        parsed_summary: str = ""
    ):
        self.upload_id = upload_id
        self.original_name = original_name
        self.safe_name = safe_name
        self.file_path = file_path
        self.file_size = file_size
        self.mime_type = mime_type
        self.file_type = file_type
        self.upload_time = upload_time
        self.file_hash = file_hash
        self.permission_valid = permission_valid
        self.status = status
        self.error = error
        self.parsed_content = parsed_content
        self.parsed_summary = parsed_summary

    @property
    def human_size(self) -> str:
        if self.file_size < 1024:
            return f"{self.file_size} B"
        elif self.file_size < 1024 * 1024:
            return f"{self.file_size / 1024:.1f} KB"
        else:
            return f"{self.file_size / (1024 * 1024):.2f} MB"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "upload_id": self.upload_id,
            "original_name": self.original_name,
            "safe_name": self.safe_name,
            "file_path": self.file_path,
            "file_size": self.file_size,
            "human_size": self.human_size,
            "mime_type": self.mime_type,
            "file_type": self.file_type,
            "upload_time": self.upload_time,
            "file_hash": self.file_hash,
            "permission_valid": self.permission_valid,
            "status": self.status,
            "error": self.error,
            "parsed_summary": self.parsed_summary
        }


class UploadPipeline:
    """
    Core Upload Pipeline for LUMIN.
    Manages the workspace directory, security checks, format parsers,
    metadata registry, and multi-file AI context generation.
    """

    AUDIO_EXTENSIONS = {
        ".mp3", ".wav", ".ogg", ".flac", ".m4a", ".m4b", ".aac", ".wma",
        ".aiff", ".aif", ".opus", ".amr", ".mp2", ".ac3"
    }

    ALLOWED_EXTENSIONS = {
        # NOTE: ".sh" / ".bat" are deliberately NOT here. They used to be
        # allowlisted as "text" while also sitting on the executable
        # deny-list in validate_permissions — a contradiction that meant
        # the deny-list never fired for them. Scripts are not read as
        # text (nobody asked for that); they now get the plain
        # Protected Mode admission from the deny-list like other scripts.
        ".txt", ".md", ".json", ".csv", ".xml", ".html", ".css", ".js", ".ts", ".py", ".sql",
        ".log", ".yaml", ".yml",
        ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt",
        ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".tif", ".svg", ".heic", ".heif", ".avif",
        ".mp3", ".wav", ".ogg", ".flac", ".m4a", ".m4b", ".aac", ".wma", ".aiff", ".aif", ".opus", ".amr", ".mp2", ".ac3",
        ".mp4", ".webm", ".mkv", ".avi", ".mov", ".flv", ".wmv",
        ".zip", ".tar", ".gz", ".tgz", ".rar", ".7z"
    }

    MEDIA_EXTENSIONS = {
        ".mp4", ".webm", ".mkv", ".avi", ".mov", ".flv", ".wmv",
        ".mp3", ".wav", ".ogg", ".flac", ".m4a", ".m4b", ".aac", ".wma", ".aiff", ".aif", ".opus", ".amr", ".mp2", ".ac3"
    }

    MAX_FILE_SIZE = 100 * 1024 * 1024  # 100MB per document / general file — aligned with the server.js upload cap (100MB), so a file the server accepts is never rejected here for size
    # Media files get the SAME 100MB cap, because that is the server's real
    # upload limit for every file (server.js rejects anything over 100MB).
    # This used to claim 1GB — a limit no upload could ever reach, since
    # the server turned the file away long before the pipeline saw it.
    # The constant and every user-facing message now state the true cap.
    MAX_MEDIA_FILE_SIZE = 100 * 1024 * 1024  # 100MB — the server's real upload cap for media files too

    def __init__(self, workspace_dir: Optional[str] = None, config: Optional[dict] = None, tool_registry: Any = None, resource_governor: Any = None):
        if workspace_dir:
            self.workspace_dir = os.path.abspath(workspace_dir)
        else:
            self.workspace_dir = os.path.abspath("uploads")

        self.config = config or {}
        self.tool_registry = tool_registry
        self.resource_governor = resource_governor
        self.registry_file = os.path.join(self.workspace_dir, ".upload_registry.json")
        self.metadata_store: Dict[str, UploadMetadata] = {}
        self.project_index: Dict[str, Any] = {}
        self.session_chunks: List[Dict[str, Any]] = []
        self._faster_whisper_models: Dict[str, Any] = {}

        self._init_workspace()
        self._load_registry()

    def cleanup(self):
        """Safely releases cached STT models and clears references to prevent native resource leaks."""
        if hasattr(self, "_faster_whisper_models") and self._faster_whisper_models:
            for k in list(self._faster_whisper_models.keys()):
                m = self._faster_whisper_models.pop(k, None)
                del m
            self._faster_whisper_models.clear()

    def __del__(self):
        try:
            self.cleanup()
        except Exception:
            pass

    def _init_workspace(self):
        """Ensures the managed upload workspace directory exists with safe permissions."""
        try:
            os.makedirs(self.workspace_dir, exist_ok=True)
            if hasattr(os, "chmod") and os.name != "nt":
                os.chmod(self.workspace_dir, 0o755)
        except Exception as e:
            logger.error(f"Failed to initialize upload workspace at '{self.workspace_dir}': {e}")

    def _load_registry(self):
        """Loads upload registry metadata from workspace storage."""
        if os.path.exists(self.registry_file):
            try:
                with open(self.registry_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for item in data.get("uploads", []):
                        meta = UploadMetadata(
                            upload_id=item.get("upload_id", ""),
                            original_name=item.get("original_name", ""),
                            safe_name=item.get("safe_name", ""),
                            file_path=item.get("file_path", ""),
                            file_size=item.get("file_size", 0),
                            mime_type=item.get("mime_type", ""),
                            file_type=item.get("file_type", "file"),
                            upload_time=item.get("upload_time", ""),
                            file_hash=item.get("file_hash", ""),
                            permission_valid=item.get("permission_valid", True),
                            status=item.get("status", "uploaded"),
                            error=item.get("error"),
                            parsed_summary=item.get("parsed_summary", "")
                        )
                        if os.path.exists(meta.file_path):
                            self.metadata_store[meta.file_path] = meta
            except Exception as e:
                logger.warning(f"Could not load upload registry: {e}")

    def _save_registry(self):
        """Persists current upload metadata store to JSON file."""
        try:
            records = [meta.to_dict() for meta in self.metadata_store.values()]
            with open(self.registry_file, "w", encoding="utf-8") as f:
                json.dump({"uploads": records, "updated_at": datetime.datetime.now().isoformat()}, f, indent=2)
        except Exception as e:
            logger.warning(f"Could not save upload registry: {e}")

    def validate_permissions(self, file_path: str, file_name: str, file_size: int) -> Tuple[bool, Optional[str]]:
        """
        Validates permission and security rules for an uploaded file.
        Checks workspace confinement, path traversal, file size limits, and format security.
        """
        try:
            resolved = os.path.abspath(file_path)

            # 1. Path Sandboxing Check
            if not resolved.startswith(self.workspace_dir) and not resolved.startswith(os.path.abspath(".")):
                return False, f"Permission Denied: Path '{file_path}' is outside managed workspace '{self.workspace_dir}'."

            # 2. Path Traversal Check — only a real ".." path SEGMENT is
            # traversal. The old substring check also rejected innocent
            # names that merely contain two dots ("my..notes.txt",
            # "report..final.pdf"), which are not traversal at all.
            if self._has_traversal_segment(file_path) or self._has_traversal_segment(file_name):
                return False, "Security Violation: Path traversal characters ('..') detected."

            # 3. Type-Aware Size Limit Check
            ext = os.path.splitext(file_name)[1].lower()
            is_media = ext in self.MEDIA_EXTENSIONS
            max_limit = self.MAX_MEDIA_FILE_SIZE if is_media else self.MAX_FILE_SIZE
            max_limit_mb = int(max_limit / (1024 * 1024))

            if file_size > max_limit:
                category = "video/media" if is_media else "document"
                return False, f"File Size Exceeded: File size ({file_size / (1024*1024):.1f}MB) exceeds {max_limit_mb}MB limit for {category} files."

            # 4. Extension / Protected Mode Check
            ext = os.path.splitext(file_name)[1].lower()
            if ext and ext not in self.ALLOWED_EXTENSIONS:
                # Deny dangerous executable scripts
                if ext in (".exe", ".dll", ".so", ".sh", ".bat", ".vbs", ".cmd", ".msi", ".ps1"):
                    return False, f"Protected Mode Security Block: Executable / script format '{ext}' is prohibited."
                return False, f"Unsupported Format: Format '{ext}' is not supported by the upload pipeline. File rejected."

            # 5. Tool Registry security check if present
            if self.tool_registry and hasattr(self.tool_registry, "_check_file_access"):
                access_err = self.tool_registry._check_file_access(resolved)
                if access_err and "Security Guard" in access_err:
                    return False, f"Protected Mode Violation: {access_err}"

            return True, None
        except Exception as ex:
            return False, f"Permission Validation Exception: {ex}"

    @staticmethod
    def _has_traversal_segment(path_str: str) -> bool:
        """True only when a path contains a real ".." segment (a whole
        path component), not merely two consecutive dots inside a name."""
        if not path_str:
            return False
        parts = re.split(r"[\\/]+", str(path_str))
        return ".." in parts

    def sanitize_filename(self, filename: str) -> str:
        """Sanitizes filename for cross-platform filesystem safety."""
        base = os.path.basename(filename)
        cleaned = re.sub(r'[^a-zA-Z0-9.\-_]', '_', base)
        if not cleaned:
            cleaned = f"upload_{int(time.time())}.dat"
        return cleaned

    def compute_file_hash(self, file_path: str) -> str:
        """Calculates SHA-256 hash of a file for integrity verification."""
        hasher = hashlib.sha256()
        try:
            with open(file_path, "rb") as f:
                while chunk := f.read(65536):
                    hasher.update(chunk)
            return hasher.hexdigest()
        except Exception:
            return ""

    # ── Structural Mapping & Intelligent Retrieval ───────────────────────────

    def generate_structural_map(self, file_path: str, content: Optional[str] = None) -> str:
        """
        Generates a high-speed structural map for files > 12KB or source code modules.
        Extracts imports, classes, function signatures, constants, and logical sections.
        Respects ResourceGovernor limits to prevent high CPU / RAM usage during heavy load.
        """
        file_name = os.path.basename(file_path)
        ext = os.path.splitext(file_name)[1].lower()
        file_size = os.path.getsize(file_path) if os.path.exists(file_path) else 0
        size_kb = file_size / 1024.0

        # Check ResourceGovernor permissions
        res_gov = getattr(self, "resource_governor", None)
        if not res_gov and self.tool_registry and hasattr(self.tool_registry, "resource_governor"):
            res_gov = self.tool_registry.resource_governor

        if res_gov:
            permitted, reason = res_gov.is_feature_permitted("large_structural_mapping")
            if not permitted:
                return (
                    f"=== STRUCTURAL MAP: {file_name} ({size_kb:.1f} KB) ===\n"
                    f"• File Path: {file_path}\n"
                    f"[RESOURCE GOVERNANCE NOTICE]: Deep structural mapping disabled due to system memory/CPU constraints ({reason}).\n"
                    f"=============================================================="
                )

        if content is None and os.path.exists(file_path):
            content = self.parse_txt(file_path)
        elif content is None:
            content = ""

        # Limit parsing to first 2000 lines or 150KB to bound memory usage
        all_lines = content.splitlines()
        num_lines = len(all_lines)
        lines = all_lines[:2000]

        sections = []
        imports = []
        classes = []
        functions = []

        # Python AST parsing for .py files
        if ext == ".py":
            try:
                import ast
                tree = ast.parse(content)
                for node in ast.iter_child_nodes(tree):
                    if isinstance(node, (ast.Import, ast.ImportFrom)):
                        if isinstance(node, ast.Import):
                            for alias in node.names:
                                imports.append(alias.name)
                        else:
                            mod = node.module or ""
                            names = ", ".join(a.name for a in node.names)
                            imports.append(f"from {mod} import {names}")
                    elif isinstance(node, ast.ClassDef):
                        methods = [m.name for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
                        doc = ast.get_docstring(node) or ""
                        doc_first = doc.split("\n")[0] if doc else ""
                        classes.append(f"class {node.name}(line {node.lineno}): {doc_first} [Methods: {', '.join(methods[:8])}]")
                    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        args = [a.arg for a in node.args.args]
                        functions.append(f"def {node.name}({', '.join(args[:5])}) (line {node.lineno})")
            except Exception:
                # Regex fallback if AST fails due to syntax error
                for idx, line in enumerate(lines, 1):
                    line_s = line.strip()
                    if line_s.startswith("class "):
                        classes.append(f"{line_s} (line {idx})")
                    elif line_s.startswith("def ") or line_s.startswith("async def "):
                        functions.append(f"{line_s} (line {idx})")
                    elif line_s.startswith("import ") or line_s.startswith("from "):
                        imports.append(line_s)

        # JS / TS / JSX / TSX regex parsing
        elif ext in (".js", ".ts", ".jsx", ".tsx"):
            for idx, line in enumerate(lines, 1):
                line_s = line.strip()
                if line_s.startswith("import ") or line_s.startswith("export *") or line_s.startswith("export {"):
                    imports.append(line_s[:80])
                elif re.match(r'^(?:export\s+)?class\s+\w+', line_s):
                    classes.append(f"{line_s[:80]} (line {idx})")
                elif re.match(r'^(?:export\s+)?(?:async\s+)?function\s+\w+', line_s) or re.match(r'^(?:const|let|var)\s+\w+\s*=\s*(?:async\s*)?\(', line_s):
                    functions.append(f"{line_s[:80]} (line {idx})")
                elif line_s.startswith("interface ") or line_s.startswith("type "):
                    classes.append(f"{line_s[:80]} (line {idx})")

        # Generic markdown or text heading sections
        else:
            for idx, line in enumerate(lines, 1):
                if line.startswith("#") or line.startswith("===") or line.startswith("---"):
                    sections.append(f"Line {idx}: {line.strip()[:80]}")

        # Assemble structural map output
        map_parts = [
            f"=== STRUCTURAL MAP: {file_name} ({size_kb:.1f} KB | {num_lines} lines) ===",
            f"• File Path: {file_path}",
        ]

        if imports:
            map_parts.append("\n[IMPORTS & DEPENDENCIES]:\n" + "\n".join(f"  - {imp}" for imp in imports[:15]))
        if classes:
            map_parts.append("\n[CLASSES & DATA MODELS]:\n" + "\n".join(f"  • {c}" for c in classes[:25]))
        if functions:
            map_parts.append("\n[FUNCTIONS & ENTRY POINTS]:\n" + "\n".join(f"  • {f}" for f in functions[:35]))
        if sections:
            map_parts.append("\n[DOCUMENT SECTIONS]:\n" + "\n".join(f"  - {s}" for s in sections[:20]))

        map_parts.append("==============================================================")
        result_map = "\n".join(map_parts)
        
        print(f">>> [STRUCTURAL MAPPER]: Generated map for '{file_name}' ({size_kb:.1f} KB) across {len(classes) + len(functions) + len(sections)} structural elements.")
        sys.stdout.flush()
        return result_map

    def get_relevant_chunks(self, file_path: str, query: str = "", max_chars: int = 4000) -> str:
        """
        Retrieves top relevant chunks from a large file using structural mapping + query term matching.
        Ensures context window is never overloaded with raw monolithic dumps.
        """
        if not os.path.exists(file_path):
            return f"File '{file_path}' not found."

        content = self.parse_txt(file_path)
        if len(content) <= max_chars:
            return content

        # Generate structural map first
        structural_map = self.generate_structural_map(file_path, content=content)

        # Split content into paragraphs or code blocks
        blocks = [b.strip() for b in re.split(r'\n\s*\n', content) if b.strip()]
        if not blocks:
            return content[:max_chars]

        # Rank blocks by keyword relevance
        keywords = [kw.lower() for kw in query.split() if len(kw) > 2]
        scored_blocks = []
        for b in blocks:
            score = sum(b.lower().count(kw) for kw in keywords) if keywords else 1
            scored_blocks.append((score, b))

        # Sort blocks descending by score
        scored_blocks.sort(key=lambda x: x[0], reverse=True)

        selected_text = [structural_map, "\n### [RELEVANT EXTRACTS & CODE BLOCKS]:\n"]
        current_len = len(structural_map)

        for score, block in scored_blocks:
            if current_len + len(block) > max_chars:
                break
            selected_text.append(block)
            current_len += len(block)

        return "\n\n".join(selected_text)

    def index_project_directory(self, dir_path: str = ".") -> Dict[str, Any]:
        """
        Indexes all source files in a project directory, building structural maps and summaries.
        Stores index in self.project_index for session continuity.
        """
        print(f">>> [PROJECT INDEXER]: Scanning and indexing directory '{dir_path}'...")
        sys.stdout.flush()

        abs_dir = os.path.abspath(dir_path)
        ignore_dirs = {".git", "node_modules", "__pycache__", "venv", ".venv", "dist", "build", ".next", "tts_cache"}
        
        index_records = {}
        file_count = 0

        for root, dirs, files in os.walk(abs_dir):
            dirs[:] = [d for d in dirs if d not in ignore_dirs]
            for file_name in files:
                if file_name.startswith("."):
                    continue
                file_path = os.path.join(root, file_name)
                ext = os.path.splitext(file_name)[1].lower()

                if ext in self.ALLOWED_EXTENSIONS:
                    try:
                        size = os.path.getsize(file_path)
                        rel_path = os.path.relpath(file_path, abs_dir)
                        
                        s_map = ""
                        if size > 12 * 1024 or ext in (".py", ".ts", ".js", ".tsx", ".jsx"):
                            s_map = self.generate_structural_map(file_path)

                        index_records[rel_path] = {
                            "abs_path": file_path,
                            "rel_path": rel_path,
                            "size_bytes": size,
                            "extension": ext,
                            "structural_map": s_map
                        }
                        file_count += 1
                    except Exception as ex:
                        logger.debug(f"Could not index file '{file_path}': {ex}")

        self.project_index = {
            "root_dir": abs_dir,
            "file_count": file_count,
            "indexed_at": datetime.datetime.now().isoformat(),
            "files": index_records
        }

        print(f">>> [PROJECT INDEXER]: Successfully indexed {file_count} project files in '{dir_path}'.")
        sys.stdout.flush()
        return self.project_index

    # ── Specialized Parsers ──────────────────────────────────────────────────

    @staticmethod
    def _raw_looks_binary(raw: bytes) -> bool:
        """True when raw bytes carry a heavy load of control bytes
        (excluding NUL, tab, LF, CR) that no text encoding produces —
        catches binary data that a lenient decoder (UTF-16, latin-1)
        would otherwise 'successfully' turn into garbage text."""
        if not raw:
            return False
        ctrl = sum(1 for b in raw if 0 < b < 32 and b not in (9, 10, 13))
        return (ctrl / float(len(raw))) > 0.05

    @staticmethod
    def _looks_like_binary_text(content: str) -> bool:
        """True when decoded text is really binary garbage: a heavy
        load of NUL bytes or control characters no text file carries.
        Used so binary bytes are never raw-decoded into 'content' that
        follow-up answers then quote as if it were the file's text."""
        if not content:
            return False
        n = float(len(content))
        if content.count("\x00") / n > 0.02:
            return True
        ctrl = sum(1 for ch in content if ord(ch) < 32 and ch not in "\n\r\t")
        return (ctrl / n) > 0.30

    def parse_txt(self, file_path: str) -> str:
        """Parses plain text / Markdown / code file with multi-encoding fallback.

        UTF-16 is decoded properly, with or without a BOM. The old
        reader tried UTF-8 first — and UTF-16LE text "decodes" as
        UTF-8 without error (every ASCII byte is followed by a NUL),
        producing NUL-riddled content that then tripped the binary
        check and got the file called corrupted. It isn't corrupted;
        it's UTF-16.
        """
        with open(file_path, "rb") as f:
            raw = f.read()
        if not raw:
            return ""

        if self._raw_looks_binary(raw):
            raise ValueError(f"Corrupted File: File '{os.path.basename(file_path)}' contains raw binary data and cannot be parsed as text.")

        content: Optional[str] = None
        # BOM-marked encodings first — the BOM is the file saying
        # exactly what it is.
        if raw.startswith(b"\xff\xfe\x00\x00") or raw.startswith(b"\x00\x00\xfe\xff"):
            content = raw.decode("utf-32", errors="replace")
        elif raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
            content = raw.decode("utf-16", errors="replace")
        elif raw.startswith(b"\xef\xbb\xbf"):
            content = raw.decode("utf-8-sig", errors="replace")
        else:
            # BOM-less UTF-16: for Latin text every other byte is NUL.
            # Detect that pattern BEFORE accepting a UTF-8 decode,
            # because UTF-8 happily "decodes" it into NUL garbage.
            sample = raw[:4096]
            if len(sample) >= 4:
                even_nulls = sample[0::2].count(0)
                odd_nulls = sample[1::2].count(0)
                half = max(1, len(sample) // 2)
                try:
                    if odd_nulls > half * 0.5 and even_nulls < half * 0.05:
                        content = raw.decode("utf-16-le")
                    elif even_nulls > half * 0.5 and odd_nulls < half * 0.05:
                        content = raw.decode("utf-16-be")
                except Exception:
                    content = None
            if content is None:
                for enc in ("utf-8", "utf-16", "cp1252", "latin-1"):
                    try:
                        content = raw.decode(enc)
                        break
                    except Exception:
                        continue
            if content is None:
                content = raw.decode("utf-8", errors="ignore")

        # Binary data wearing a text name: say so honestly instead of
        # storing raw-decoded garbage as the file's content.
        if self._looks_like_binary_text(content):
            raise ValueError(f"Corrupted File: File '{os.path.basename(file_path)}' contains raw binary data / null bytes and cannot be parsed as text.")

        return content

    def is_image_heavy_pdf(self, text_by_page: List[str], min_avg_chars: int = 15) -> bool:
        """
        Computes text-density score (meaningful characters per page) to detect scanned
        or image-heavy PDFs where native text extraction is insufficient.
        """
        if not text_by_page:
            return True

        total_meaningful_chars = 0
        valid_pages = 0
        for page_text in text_by_page:
            if not page_text or "(No extractable text)" in page_text:
                continue
            # Strip extra whitespace and non-alphanumeric/punctuation
            cleaned = re.sub(r'[\s\n\r\t]+', ' ', page_text).strip()
            meaningful = re.sub(r'[^a-zA-Z0-9\u00C0-\u024F\u0400-\u04FF]', '', cleaned)
            char_count = len(meaningful)
            total_meaningful_chars += char_count
            if char_count > 5:
                valid_pages += 1

        # If native extraction yielded >= 20 total meaningful characters, or valid text pages exist, it is a Text PDF
        if total_meaningful_chars >= 20 or valid_pages >= max(1, len(text_by_page) // 2):
            return False

        avg_density = total_meaningful_chars / max(1, len(text_by_page))
        logger.debug(f"[Upload Pipeline] PDF text density: {avg_density:.1f} chars/page across {len(text_by_page)} pages.")
        return avg_density < min_avg_chars

    def _convert_pdf_to_images(self, file_path: str, max_pages: int = 10) -> List[Tuple[int, str, Any]]:
        """
        Converts first N pages of a PDF to images and persists them as temp files
        for vision model feeding or OCR processing.
        Supports PyMuPDF (fitz) first, then pdf2image as fallback.
        Returns list of tuples: (page_number, image_file_path, PIL_Image_or_None).
        """
        rendered_pages = []
        pdf_stem = os.path.splitext(os.path.basename(file_path))[0]
        pdf_stem_clean = self.sanitize_filename(pdf_stem)
        img_dir = os.path.join(self.workspace_dir, "pdf_renders", pdf_stem_clean)
        os.makedirs(img_dir, exist_ok=True)

        # Method A: PyMuPDF - fast, zero external C library dependencies
        try:
            import pymupdf
            from PIL import Image
            doc = pymupdf.open(file_path)
            num_pages = min(len(doc), max_pages)
            for i in range(num_pages):
                page = doc[i]
                pix = page.get_pixmap(dpi=150)
                img_path = os.path.join(img_dir, f"page_{i + 1}.png")
                pix.save(img_path)
                pil_img = Image.open(img_path)
                rendered_pages.append((i + 1, img_path, pil_img))
            if rendered_pages:
                logger.info(f"[Upload Pipeline] Rendered {len(rendered_pages)} PDF pages via PyMuPDF.")
                return rendered_pages
        except ImportError:
            pass
        except Exception as e:
            logger.warning(f"[Upload Pipeline] PyMuPDF rendering failed for '{file_path}': {e}")

        # Method B: pdf2image (requires poppler)
        try:
            from pdf2image import convert_from_path
            images = convert_from_path(file_path, first_page=1, last_page=max_pages, dpi=150)
            for i, img in enumerate(images):
                img_path = os.path.join(img_dir, f"page_{i + 1}.png")
                img.save(img_path, "PNG")
                rendered_pages.append((i + 1, img_path, img))
            if rendered_pages:
                logger.info(f"[Upload Pipeline] Rendered {len(rendered_pages)} PDF pages via pdf2image.")
                return rendered_pages
        except ImportError:
            pass
        except Exception as e:
            logger.warning(f"[Upload Pipeline] pdf2image rendering failed for '{file_path}': {e}")

        return []

    # Plain admission surfaced in parse results when the OCR engine itself
    # (pytesseract library or the Tesseract binary it shells out to) is not
    # on this machine. OCR used to skip silently in that case — the user
    # just got less text with no idea a whole reading path never ran.
    OCR_ENGINE_MISSING_NOTE = (
        "[OCR NOTICE]: The page-scan reader isn't available on this machine yet, "
        "so scanned pages couldn't be read that way."
    )

    def _ocr_page_images(self, page_tuples: List[Tuple[int, str, Any]]) -> Dict[int, str]:
        """
        Runs pytesseract OCR on page images if pytesseract is available.
        Returns dict mapping page_number -> extracted_ocr_text.
        Sets self._ocr_engine_missing when the OCR engine itself is absent
        (library or binary) so callers can surface the plain admission.
        """
        ocr_results = {}
        self._ocr_engine_missing = False
        try:
            import pytesseract
        except ImportError:
            self._ocr_engine_missing = True
            logger.debug("[Upload Pipeline] pytesseract library not installed; skipping OCR path.")
            return ocr_results
        except Exception as ex:
            logger.warning(f"[Upload Pipeline] OCR execution error: {ex}")
            return ocr_results

        # pytesseract is only a wrapper — without the tesseract binary on
        # PATH every page call fails. Detect that once, up front.
        if shutil.which("tesseract") is None:
            self._ocr_engine_missing = True
            logger.debug("[Upload Pipeline] tesseract binary not found on PATH; skipping OCR path.")
            return ocr_results

        for page_num, img_path, pil_img in page_tuples:
            try:
                img_to_process = pil_img if pil_img is not None else img_path
                text = pytesseract.image_to_string(img_to_process)
                if text and text.strip():
                    ocr_results[page_num] = text.strip()
            except Exception as ocr_err:
                if type(ocr_err).__name__ == "TesseractNotFoundError":
                    self._ocr_engine_missing = True
                logger.warning(f"[Upload Pipeline] OCR failed for page {page_num}: {ocr_err}")

        return ocr_results

    def _vision_transcribe_page_images(self, page_tuples: List[Tuple[int, str, Any]]) -> Dict[int, str]:
        """
        Transcribes text and key document elements from page images using local Ollama vision model (minicpm-v / qwen2.5vl / llava).
        Returns dict mapping page_number -> extracted_vision_text.
        """
        ocr_results = {}

        # Governor gate (Dec 27 deep audit): this scanned-PDF vision
        # door used to bypass the resource governor's vision policy —
        # and the model auto-pull seam — exactly like the describe_image
        # tool door did. Same rules as every other vision door now:
        # governor denial means no vision model runs here either.
        gov = getattr(self, "resource_governor", None)
        if gov is not None:
            try:
                permitted, _reason = gov.is_feature_permitted("vision")
            except Exception:
                permitted = True
            if not permitted:
                logger.info("[Upload Pipeline] Resource governor forbids vision; skipping PDF page vision transcription.")
                return {}

        try:
            from llm.providers import get_provider
            prov = get_provider("ollama")
            installed = prov.list_models()

            # The ONE strict vision-candidate seam, shared with the
            # describe_image tool door and the agent's chat path —
            # never a model whose name merely contains "vl". The
            # governor predicate makes it size-aware here too (M9):
            # an over-cap priority model falls through to the next
            # installed vision model instead of being picked anyway.
            def _within_cap(model_name: str) -> bool:
                if gov is None:
                    return True
                try:
                    ok, _r = gov.is_model_allowed(model_name)
                    return bool(ok)
                except Exception:
                    return True

            active_vision = pick_vision_model(installed, is_allowed=_within_cap)

            if not active_vision:
                logger.info("[Upload Pipeline] No local vision model found for PDF page image transcription.")
                return {}

            logger.info(f"[Upload Pipeline] Transcribing PDF page images using local vision model '{active_vision}'...")

            for page_num, img_path, _ in page_tuples:
                if not os.path.exists(img_path):
                    continue
                try:
                    v_prompt = (
                        "Transcribe and describe ALL visible text, document titles, form names, headings, resident/owner names, addresses, "
                        "dates, checkboxes, numbers, section titles, and details visible on this page image accurately. "
                        "Provide a clean, comprehensive text transcription of this document page."
                    )
                    page_text = call_vision_generate(
                        prov,
                        prompt=v_prompt,
                        model=active_vision,
                        image_path=img_path,
                        temperature=0.1,
                        num_predict=1024
                    )
                    if page_text:
                        ocr_results[page_num] = page_text
                except Exception as p_err:
                    logger.warning(f"[Upload Pipeline] Vision transcription failed for page {page_num}: {p_err}")
        except Exception as ex:
            logger.warning(f"[Upload Pipeline] Vision page transcription error: {ex}")

        return ocr_results

    def _pdf_is_encrypted(self, file_path: str) -> bool:
        """True when the PDF is password-protected / encrypted.

        Detection layers: pypdf's is_encrypted, PyMuPDF's
        is_encrypted/needs_pass, and — when neither library is on the
        machine — the /Encrypt entry every encrypted PDF carries in
        its trailer. An encrypted PDF used to fall through all the
        text extractors, yield zero text, and get misdiagnosed as a
        'scanned' document."""
        try:
            import pypdf
            reader = pypdf.PdfReader(file_path)
            if reader.is_encrypted:
                return True
        except Exception:
            pass
        try:
            import pymupdf
            doc = pymupdf.open(file_path)
            try:
                if getattr(doc, "is_encrypted", False) or getattr(doc, "needs_pass", 0):
                    return True
            finally:
                doc.close()
        except Exception:
            pass
        try:
            with open(file_path, "rb") as f:
                data = f.read()
            if re.search(rb"/Encrypt\s+\d+\s+\d+\s+R", data):
                return True
            if b"/Encrypt" in data[-8192:]:
                return True
        except Exception:
            pass
        return False

    def parse_pdf(self, file_path: str, max_pages: int = 50, max_vision_pages: int = 15) -> str:
        """
        Multi-tier robust PDF parser for LUMIN.
        Strategy:
        1. Attempt fast text extraction using pypdf (or native PDF stream parser).
        2. Evaluate text density score (characters of real text per page).
        3. If density >= threshold (>= 45 chars/page), return extracted text with explicit document status metadata.
        4. If density < threshold (image-heavy / scanned PDF):
           a. Convert first N pages to image files (via fitz/pymupdf or pdf2image).
           b. Run OCR via pytesseract if available.
           c. Run Vision Model page transcription if OCR produces low text yield.
           d. If OCR or Vision Model yields text >= 50 chars, return OCR results tagged with 'using vision model + OCR'.
           e. If OCR and Vision are unavailable or low text yield, return structured vision handoff response referencing page
              image files so vision model (MiniCPM-V / Qwen2.5-VL) can inspect directly.
        5. Provide honest pagination reporting for large multi-page PDFs (pages read vs total pages).
        """
        if not os.path.exists(file_path):
            raise ValueError(f"File '{file_path}' does not exist.")

        filename = os.path.basename(file_path)

        # Header check
        try:
            with open(file_path, "rb") as f:
                header = f.read(1024)
            if b"%PDF" not in header:
                raise ValueError(f"Corrupted File: PDF file '{filename}' lacks valid %PDF header.")
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f"Corrupted File: Cannot read PDF '{filename}': {e}")

        # Encryption check BEFORE any text extraction: an encrypted
        # PDF yields no text from every extractor and was misdiagnosed
        # as a scan. It isn't a scan — it's locked, and it gets called
        # exactly that.
        if self._pdf_is_encrypted(file_path):
            raise ValueError(
                f"Password-Protected PDF: PDF document '{filename}' is password-protected (encrypted), "
                f"so I can't open it without the password — I haven't read anything inside it. "
                f"The file isn't corrupted; it's locked."
            )

        # Tier 1: Fast & rich native text + structural extraction (PyMuPDF primary, pypdf fallback)
        extracted_pages: List[str] = []
        num_pages = 0
        used_native_parser = False
        # Tracks whether ANY reader actually opened the document. A
        # file no reader could open is malformed — not a "scan" — and
        # the final fallback must say so instead of misdiagnosing it.
        pdf_opened = False
        pdf_metadata: Dict[str, str] = {}

        # Try PyMuPDF first - superior layout, tables, form fields, and text block extraction
        try:
            import pymupdf
            doc = pymupdf.open(file_path)
            num_pages = len(doc)
            pdf_opened = True
            if num_pages == 0:
                raise ValueError(f"Corrupted File: PDF document '{filename}' has 0 pages.")

            # Metadata extraction
            if doc.metadata:
                for meta_key in ("title", "author", "subject", "keywords", "creator"):
                    val = doc.metadata.get(meta_key)
                    if val and str(val).strip():
                        pdf_metadata[meta_key.capitalize()] = str(val).strip()

            limit = min(num_pages, max_pages)
            for page_idx in range(limit):
                page = doc[page_idx]
                page_components = []

                # 1. Structural Text / Blocks Extraction
                text_blocks = page.get_text("blocks")
                if text_blocks:
                    block_strings = []
                    for b in text_blocks:
                        if len(b) >= 5 and isinstance(b[4], str) and b[4].strip():
                            block_strings.append(b[4].strip())
                    if block_strings:
                        page_components.append("\n\n".join(block_strings))
                else:
                    raw_p_text = page.get_text("text") or ""
                    if raw_p_text.strip():
                        page_components.append(raw_p_text.strip())

                # 2. Table Extraction
                try:
                    tables = page.find_tables()
                    if tables and getattr(tables, "tables", None):
                        for t_idx, tab in enumerate(tables.tables, 1):
                            tab_data = tab.extract()
                            if tab_data and len(tab_data) > 0:
                                table_lines = [f"\n[Table {t_idx}]:"]
                                for row in tab_data:
                                    clean_row = [str(cell).strip() if cell is not None else "" for cell in row]
                                    table_lines.append("| " + " | ".join(clean_row) + " |")
                                page_components.append("\n".join(table_lines))
                except Exception:
                    pass

                # 3. Interactive Form Fields & Widgets Extraction
                try:
                    widgets = list(page.widgets())
                    if widgets:
                        form_lines = ["\n[Form Fields & Inputs]:"]
                        for w in widgets:
                            w_name = w.field_name or "Field"
                            w_val = w.field_value or "(empty)"
                            w_type = w.field_type_string or "input"
                            form_lines.append(f"• {w_name} ({w_type}): {w_val}")
                        page_components.append("\n".join(form_lines))
                except Exception:
                    pass

                p_full = "\n\n".join(page_components).strip()
                extracted_pages.append(p_full if p_full else "(No extractable text)")

            used_native_parser = True
            doc.close()
        except ValueError:
            raise
        except Exception as pymupdf_err:
            logger.debug(f"[Upload Pipeline] PyMuPDF native extraction notice for '{filename}': {pymupdf_err}")

        # Fallback to pypdf if PyMuPDF wasn't used
        if not used_native_parser:
            try:
                import pypdf
                reader = pypdf.PdfReader(file_path)
                num_pages = len(reader.pages)
                pdf_opened = True
                if num_pages == 0:
                    raise ValueError(f"Corrupted File: PDF document '{filename}' has 0 pages.")

                limit = min(num_pages, max_pages)
                for i in range(limit):
                    p_text = reader.pages[i].extract_text() or ""
                    extracted_pages.append(p_text.strip() if p_text.strip() else "(No extractable text)")
                used_native_parser = True
            except ValueError:
                raise
            except Exception:
                # Fallback to native PDF stream parser
                pass

        if not used_native_parser:
            try:
                with open(file_path, "rb") as f:
                    data = f.read()

                streams = re.findall(rb'stream[\r\n]+(.*?)[\r\n]+endstream', data, re.DOTALL)
                text_parts = []
                for s in streams:
                    decompressed = s
                    try:
                        decompressed = zlib.decompress(s)
                    except Exception:
                        pass

                    tj_matches = re.findall(rb'\((.*?)\)\s*Tj', decompressed)
                    for m in tj_matches:
                        decoded = m.decode("utf-8", errors="ignore").strip()
                        if decoded and len(decoded) > 1:
                            text_parts.append(decoded)

                    tj_arr_matches = re.findall(rb'\[(.*?)\]\s*TJ', decompressed, re.DOTALL)
                    for arr in tj_arr_matches:
                        parts = re.findall(rb'\((.*?)\)', arr)
                        line = "".join([p.decode("utf-8", errors="ignore") for p in parts if p]).strip()
                        if line and len(line) > 1:
                            text_parts.append(line)

                if text_parts:
                    extracted_pages = ["\n".join(text_parts[:1000])]
                    num_pages = 1
                    pdf_opened = True
                else:
                    raw_strings = re.findall(rb'\(([\w\s.,!?:;\-\'\"]{3,100})\)', data)
                    extracted = [s.decode("ascii", errors="ignore").strip() for s in raw_strings if len(s.strip()) > 3]
                    if extracted:
                        extracted_pages = ["\n".join(extracted[:500])]
                        num_pages = 1
                        pdf_opened = True
            except Exception:
                pass

        # Tier 2: Density Score Calculation & Scanned PDF Detection
        is_image_heavy = self.is_image_heavy_pdf(extracted_pages, min_avg_chars=45)
        pages_processed = len(extracted_pages)
        total_p_count = num_pages or pages_processed

        if not is_image_heavy and extracted_pages:
            # Clean text PDF - return formatted output
            status_msg = "Status: Text PDF → using document model"
            pagination_note = f"Processed {pages_processed} of {total_p_count} total pages. (Pages 1 to {pages_processed} fully read and analyzed)."
            if total_p_count > pages_processed:
                pagination_note += f" Note: Document has {total_p_count} pages total; first {pages_processed} pages were processed within context limits."

            pages_output = [
                f"[DOCUMENT INGESTION STATUS]: {status_msg}",
                f"[EXTRACTION METADATA]: extraction_method=text | total_pages={total_p_count} | pages_processed={pages_processed} | has_images=False | status_message=\"{status_msg}\"",
                f"[PAGINATION REPORT]: {pagination_note}\n",
                f"PDF Document: {filename}"
            ]
            for i, p_text in enumerate(extracted_pages):
                pages_output.append(f"--- Page {i + 1} ---\n{p_text}")
            return "\n\n".join(pages_output)

        # Tier 3: Image-Heavy / Scanned PDF Hand-off Pipeline
        logger.info(f"[Upload Pipeline] PDF '{filename}' identified as image-heavy / scanned. Initiating image conversion.")

        vis_limit = min(total_p_count or max_vision_pages, max_vision_pages)
        rendered_page_tuples = self._convert_pdf_to_images(file_path, max_pages=vis_limit)

        # Tier 3a: Attempt OCR or Vision Model Transcription on rendered page images
        ocr_results = self._ocr_page_images(rendered_page_tuples) if rendered_page_tuples else {}
        total_ocr_chars = sum(len(t) for t in ocr_results.values())

        if total_ocr_chars < 50 and rendered_page_tuples:
            vision_results = self._vision_transcribe_page_images(rendered_page_tuples)
            if sum(len(t) for t in vision_results.values()) >= 50:
                ocr_results = vision_results
                total_ocr_chars = sum(len(t) for t in ocr_results.values())

        if total_ocr_chars >= 50:
            # Successful OCR / Vision Transcription path
            status_msg = "Status: Detected image-based PDF → transcribed via Vision model + OCR"
            pages_proc = len(rendered_page_tuples)
            pagination_note = f"Processed {pages_proc} of {total_p_count} total pages via Vision/OCR (Pages 1 to {pages_proc})."

            pages_output = [
                f"[DOCUMENT INGESTION STATUS]: {status_msg}",
                f"[EXTRACTION METADATA]: extraction_method=vision_transcription | total_pages={total_p_count} | pages_processed={pages_proc} | has_images=True | status_message=\"{status_msg}\"",
                f"[PAGINATION REPORT]: {pagination_note}\n",
                f"PDF Document: {filename} (Scanned PDF - Processed via Vision/OCR)"
            ]
            for page_num in range(1, len(rendered_page_tuples) + 1):
                p_text = ocr_results.get(page_num, "(OCR/Vision produced no readable text for this page)")
                pages_output.append(f"--- Page {page_num} ---\n{p_text}")

            return "\n\n".join(pages_output)

        # If OCR was attempted but the OCR engine itself isn't on this
        # machine, say so in the result — don't let the missing reading
        # path stay invisible. Whatever text WAS extracted still returns.
        ocr_note_block = ""
        if getattr(self, "_ocr_engine_missing", False):
            ocr_note_block = f"\n\n{self.OCR_ENGINE_MISSING_NOTE}"

        # Tier 3b: Vision Model Hand-off if page images were generated
        if rendered_page_tuples:
            status_msg = "Status: Detected image-based PDF → using vision model"
            pages_proc = len(rendered_page_tuples)
            img_list_formatted = "\n".join([f"  - Page {p_num}: {p_path}" for p_num, p_path, _ in rendered_page_tuples])

            partial_text_block = ""
            if extracted_pages and any(p != "(No extractable text)" for p in extracted_pages):
                fragments = [p for p in extracted_pages if p != "(No extractable text)"]
                partial_text_block = f"\n\n[PARTIAL NATIVE TEXT FRAGMENTS]:\n" + "\n".join(fragments[:3])

            return (
                f"[DOCUMENT INGESTION STATUS]: {status_msg}\n"
                f"[EXTRACTION METADATA]: extraction_method=vision_required | total_pages={total_p_count} | pages_processed={pages_proc} | has_images=True | status_message=\"{status_msg}\"\n"
                f"[PAGINATION REPORT]: Rendered {pages_proc} of {total_p_count} total page images for direct visual inspection.\n\n"
                f"PDF Document: {filename} (Scanned / Image-Based PDF)\n"
                f"Total Pages: {total_p_count}\n"
                f"Page images rendered:\n"
                f"{img_list_formatted}"
                f"{partial_text_block}"
                f"{ocr_note_block}"
            )

        # Tier 4: Graceful Degradation if neither OCR nor image renderer is available
        status_msg = "Status: Detected image-based PDF → text layer extract"
        if extracted_pages and any(p != "(No extractable text)" for p in extracted_pages):
            fragments = [f"--- Page {i+1} ---\n{p}" for i, p in enumerate(extracted_pages) if p != "(No extractable text)"]
            return (
                f"[DOCUMENT INGESTION STATUS]: {status_msg}\n"
                f"[EXTRACTION METADATA]: extraction_method=text_partial | total_pages={total_p_count} | pages_processed={pages_processed} | has_images=False | status_message=\"{status_msg}\"\n\n"
                f"PDF Document: {filename} (Scanned / Image-Heavy PDF)\n"
                f"Total Pages: {total_p_count}\n"
                f"[LOW TEXT DENSITY NOTICE]: This document appears to be scanned or image-heavy.\n"
                f"Extracted partial text layers across {pages_processed} pages:\n\n" + "\n\n".join(fragments)
                + ocr_note_block
            )

        if not pdf_opened:
            # No reader could open this file at all and nothing could
            # be extracted or rendered. That is a malformed/unreadable
            # PDF — NOT a scan. Say the real thing instead of sending
            # the user hunting for a scanner setting that doesn't
            # exist.
            raise ValueError(
                f"Unreadable PDF: I couldn't read this PDF ('{filename}'). No PDF reader on this "
                f"machine could open it and no text could be pulled from it — the file may be "
                f"corrupted or damaged, or written in a variant the readers here don't understand. "
                f"It isn't a scanned document; it just couldn't be opened."
            )

        raise ValueError(
            f"Image-Based PDF: PDF document '{filename}' is made of scanned page images with no text layer to pull, "
            f"and the page readers aren't available on this machine yet — so I couldn't read any of it. "
            f"The file itself isn't corrupted; it's a scan, and this machine can't read scans yet."
        )

    def parse_docx(self, file_path: str) -> str:
        """Parses DOCX Word document using python-docx if available, or native Zip/XML fallback."""
        if not os.path.exists(file_path):
            raise ValueError(f"File '{file_path}' does not exist.")

        # Legacy .doc honesty: a real pre-2007 Word file is an OLE compound
        # document, not a ZIP. It used to fall through to the ZIP parser and
        # get mislabeled "Corrupted File: not a valid ZIP" — the file isn't
        # corrupted, it's just a format with no reader here yet. Say so.
        sniffed = self._sniff_file_kind(file_path)
        if sniffed and sniffed[0] == "ole":
            return (
                f"Word Document: {os.path.basename(file_path)}\n"
                f"This file is in the old pre-2007 Word format (.doc). I can't read that format yet, "
                f"so I haven't read anything inside it — the file itself isn't corrupted, it's just the older format."
            )

        # Method 1: Try python-docx if available
        try:
            import docx
            doc = docx.Document(file_path)
            paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            output = [f"Word Document: {os.path.basename(file_path)}\n"]
            if paragraphs:
                output.append("\n\n".join(paragraphs))
            if doc.tables:
                output.append("\n--- Tables ---")
                for i, table in enumerate(doc.tables):
                    output.append(f"Table {i+1}:")
                    for row in table.rows:
                        row_cells = [cell.text.strip() for cell in row.cells]
                        output.append("| " + " | ".join(row_cells) + " |")
            # Headers and footers carry real content (titles, page
            # numbers, disclaimers) and used to be silently dropped.
            header_texts, footer_texts = self._docx_header_footer_texts_docx(doc)
            if header_texts:
                output.append("\n--- Headers ---")
                output.extend(header_texts)
            if footer_texts:
                output.append("\n--- Footers ---")
                output.extend(footer_texts)
            return "\n".join(output)
        except Exception:
            pass

        # Method 2: Native Zip/XML extraction from word/document.xml
        try:
            with zipfile.ZipFile(file_path) as z:
                if "word/document.xml" not in z.namelist():
                    raise ValueError(f"Corrupted File: Word document '{os.path.basename(file_path)}' is missing 'word/document.xml'.")
                xml_data = z.read("word/document.xml")
                tree = ET.fromstring(xml_data)

                paragraphs = []
                # Find all paragraph tags <w:p>
                for p_elem in tree.iter():
                    if p_elem.tag.endswith("p"):
                        # Collect text tags <w:t> inside paragraph
                        p_text = "".join([t.text for t in p_elem.iter() if t.tag.endswith("t") and t.text])
                        if p_text.strip():
                            paragraphs.append(p_text.strip())

                # Headers/footers live in their own parts
                # (word/header*.xml, word/footer*.xml) — extract them
                # too instead of dropping them silently.
                header_texts, footer_texts = self._docx_header_footer_texts_zip(z)

                if paragraphs or header_texts or footer_texts:
                    out = f"Word Document: {os.path.basename(file_path)} (Parsed via Native XML Engine)\n"
                    if paragraphs:
                        out += "\n" + "\n\n".join(paragraphs)
                    if header_texts:
                        out += "\n\n--- Headers ---\n" + "\n".join(header_texts)
                    if footer_texts:
                        out += "\n\n--- Footers ---\n" + "\n".join(footer_texts)
                    return out

            raise ValueError(f"Corrupted File: Word document '{os.path.basename(file_path)}' contains no text elements in document XML.")
        except zipfile.BadZipFile:
            raise ValueError(f"Corrupted File: Word document '{os.path.basename(file_path)}' is not a valid ZIP file.")
        except ET.ParseError:
            raise ValueError(f"Corrupted File: Word document '{os.path.basename(file_path)}' has corrupted XML content.")
        except ValueError:
            raise
        except Exception as ex:
            raise ValueError(f"Corrupted File: Error parsing Word document '{os.path.basename(file_path)}': {ex}")

    @staticmethod
    def _docx_header_footer_texts_docx(doc) -> Tuple[List[str], List[str]]:
        """Header/footer paragraph texts from a python-docx Document,
        deduped across sections (the same header usually repeats)."""
        headers: List[str] = []
        footers: List[str] = []
        try:
            for section in doc.sections:
                for part, acc in ((section.header, headers), (section.footer, footers)):
                    try:
                        for p in part.paragraphs:
                            t = (p.text or "").strip()
                            if t and t not in acc:
                                acc.append(t)
                        for table in getattr(part, "tables", []) or []:
                            for row in table.rows:
                                for cell in row.cells:
                                    t = (cell.text or "").strip()
                                    if t and t not in acc:
                                        acc.append(t)
                    except Exception:
                        continue
        except Exception:
            pass
        return headers, footers

    @staticmethod
    def _docx_header_footer_texts_zip(z: zipfile.ZipFile) -> Tuple[List[str], List[str]]:
        """Header/footer paragraph texts from a DOCX zip's
        word/header*.xml / word/footer*.xml parts (native path)."""
        def _part_texts(prefix: str) -> List[str]:
            texts: List[str] = []
            names = sorted(
                n for n in z.namelist()
                if n.startswith(prefix) and n.endswith(".xml")
            )
            for name in names:
                try:
                    tree = ET.fromstring(z.read(name))
                except Exception:
                    continue
                for p_elem in tree.iter():
                    if p_elem.tag.endswith("p"):
                        p_text = "".join(
                            t.text for t in p_elem.iter()
                            if t.tag.endswith("t") and t.text
                        ).strip()
                        if p_text and p_text not in texts:
                            texts.append(p_text)
            return texts

        return _part_texts("word/header"), _part_texts("word/footer")

    # Extensions whose archive children are read as plain text directly.
    _ARCHIVE_TEXT_CHILD_EXTS = {".txt", ".md", ".json", ".csv", ".xml", ".html", ".css", ".js", ".ts", ".py", ".sql"}
    # Extensions whose archive children go through the real per-type parsers.
    _ARCHIVE_DOC_CHILD_EXTS = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt",
                               ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
    _ARCHIVE_CHILD_MAX_BYTES = 10 * 1024 * 1024  # per-entry read cap inside archives

    def _parse_archive_child(self, entry_name: str, raw: bytes) -> Optional[str]:
        """
        Reads one archive entry's bytes the way a direct upload would be read.
        Text entries decode as text; document/image entries are written to a
        temp file and run through the real per-type parsers — never
        raw-decoded UTF-8-ignore into garbage "content". Returns display
        text (truncated), or None when the entry can't be read here.
        """
        child_ext = os.path.splitext(entry_name)[1].lower()
        if child_ext in self._ARCHIVE_TEXT_CHILD_EXTS:
            text = raw.decode("utf-8", errors="ignore")
            # A binary file wearing a text extension decodes into
            # garbage, not content — never hand that to follow-ups.
            if self._looks_like_binary_text(text):
                return None
            return text[:1500] if text.strip() else None

        if child_ext not in self._ARCHIVE_DOC_CHILD_EXTS:
            # Unknown or media entry: trust the bytes, not the name.
            sniffed = self._sniff_bytes(raw[:512])
            if sniffed:
                kind = sniffed[0]
                if kind == "pdf":
                    child_ext = ".pdf"
                elif kind == "image":
                    child_ext = ".png"
                elif kind == "ole":
                    child_ext = ".doc"
                else:
                    return None
            else:
                # No signature — if it cleanly decodes as text, it is text.
                try:
                    text = raw.decode("utf-8")
                    if "\x00" not in text and text.strip():
                        return text[:1500]
                except Exception:
                    pass
                return None

        tmp_dir = tempfile.mkdtemp(prefix="lumin_archive_child_", dir=self.workspace_dir)
        try:
            base = self.sanitize_filename(os.path.basename(entry_name) or f"entry{child_ext}")
            if not os.path.splitext(base)[1]:
                base += child_ext
            tmp_path = os.path.join(tmp_dir, base)
            with open(tmp_path, "wb") as tf:
                tf.write(raw)
            try:
                if child_ext == ".pdf":
                    text = self.parse_pdf(tmp_path)
                elif child_ext in (".docx", ".doc"):
                    text = self.parse_docx(tmp_path)
                elif child_ext in (".xlsx", ".xls"):
                    text, _ = self.parse_excel(tmp_path)
                elif child_ext in (".pptx", ".ppt"):
                    text, _ = self.parse_pptx(tmp_path)
                else:  # image formats
                    text, _ = self.parse_image(tmp_path)
            except Exception as child_err:
                logger.debug(f"Archive entry '{entry_name}' could not be parsed: {child_err}")
                return None
            return text[:1500] if text and text.strip() else None
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def _parse_gzip_single_file(self, file_path: str, filename: str, nested_archive_exts, max_uncompressed: int) -> Tuple[str, str, str]:
        """
        Handles a plain single-file .gz (NOT a tarball): decompresses the
        one inner file and parses it by its real type. A bare .gz used to
        fall into the tar branch and come back "Corrupted Archive".
        """
        import gzip as gzip_module
        try:
            with gzip_module.open(file_path, "rb") as gf:
                raw = gf.read(max_uncompressed + 1)
        except Exception as gz_err:
            raise ValueError(f"Corrupted Archive: gzip file '{filename}' could not be decompressed ({gz_err}).")

        if len(raw) > max_uncompressed:
            return (
                f"Archive Quarantined: Decompressed size of '{filename}' exceeds safety limits.",
                f"Quarantined Archive ({filename})",
                "quarantined"
            )

        inner_name = filename[:-3] if filename.lower().endswith(".gz") else f"{filename} (decompressed)"
        inner_ext = os.path.splitext(inner_name)[1].lower()
        if inner_ext in nested_archive_exts:
            return (
                f"Archive Quarantined: Nested archive '{inner_name}' detected inside '{filename}'. Nested archives are prohibited for safety.",
                f"Quarantined Archive ({filename})",
                "quarantined"
            )

        inner_text = self._parse_archive_child(inner_name, raw)
        if inner_text:
            entry_block = f"--- Archive Entry: {inner_name} ({len(raw)} bytes) ---\n{inner_text}"
        else:
            entry_block = f"--- Archive Entry: {inner_name} ({len(raw)} bytes) ---\n(I couldn't read this file's contents here.)"
        content = (
            f"Archive Document: {filename} (gzip)\n"
            f"Contains: {inner_name} ({len(raw)} bytes)\n\n"
            f"{entry_block}"
        )
        summary = f"Archive ({filename}, gzip, 1 entry)"
        return content, summary, "parsed"

    def parse_archive(self, file_path: str, force_archive_ext: Optional[str] = None) -> Tuple[str, str, str]:
        """
        Parses archive formats (.zip, .tar, .gz) with memory awareness and nested archive quarantine.
        Returns (parsed_content, summary, status).
        force_archive_ext lets content sniffing route a misnamed file here as
        the archive type its bytes actually are (e.g. a ZIP named ".pdf").
        """
        filename = os.path.basename(file_path)
        ext = force_archive_ext or os.path.splitext(filename)[1].lower()

        nested_archive_exts = {".zip", ".tar", ".gz", ".tgz", ".rar", ".7z", ".bz2", ".xz"}
        MAX_UNCOMPRESSED = 50 * 1024 * 1024  # 50MB
        MAX_RATIO = 100.0

        if ext == ".zip":
            try:
                with zipfile.ZipFile(file_path, "r") as z:
                    infolist = z.infolist()

                    # Password-protected entries carry the encryption
                    # flag in their headers. Detect that up front and
                    # SAY password-protected — the old path let the
                    # RuntimeError from reading an encrypted entry
                    # escape as a generic parse failure, and "corrupted"
                    # was the label users heard for locked archives.
                    if any(getattr(info, "flag_bits", 0) & 0x1 for info in infolist):
                        return (
                            f"Password-Protected Archive: ZIP archive '{filename}' is password-protected — "
                            f"its entries are encrypted, so I couldn't read anything inside it without the password. "
                            f"The archive isn't corrupted; it's locked.",
                            f"Password-Protected ZIP Archive ({filename})",
                            "error"
                        )

                    try:
                        bad = z.testzip()
                    except RuntimeError:
                        return (
                            f"Password-Protected Archive: ZIP archive '{filename}' is password-protected — "
                            f"its entries are encrypted, so I couldn't read anything inside it without the password. "
                            f"The archive isn't corrupted; it's locked.",
                            f"Password-Protected ZIP Archive ({filename})",
                            "error"
                        )
                    if bad:
                        raise ValueError(f"Corrupted Archive: Corrupted file '{bad}' detected inside ZIP.")

                    total_size = 0
                    parsed_texts = []
                    unread_texts = []
                    skipped_texts = []
                    parsed_count = 0

                    for info in infolist:
                        child_ext = os.path.splitext(info.filename)[1].lower()
                        if child_ext in nested_archive_exts:
                            return (
                                f"Archive Quarantined: Nested archive '{info.filename}' detected inside '{filename}'. Nested archives are prohibited for safety.",
                                f"Quarantined Archive ({filename})",
                                "quarantined"
                            )

                        total_size += info.file_size
                        if info.compress_size > 0:
                            ratio = info.file_size / float(info.compress_size)
                            if ratio > MAX_RATIO:
                                return (
                                    f"Archive Quarantined: Archive expansion ratio ({ratio:.1f}:1) for '{info.filename}' exceeds safety limits.",
                                    f"Quarantined Archive ({filename})",
                                    "quarantined"
                                )

                        if total_size > MAX_UNCOMPRESSED:
                            return (
                                f"Archive Quarantined: Total uncompressed archive size exceeds limit ({MAX_UNCOMPRESSED/(1024*1024):.0f}MB).",
                                f"Quarantined Archive ({filename})",
                                "quarantined"
                            )

                        if info.is_dir():
                            continue

                        # Entries of a type the pipeline doesn't open
                        # inside archives used to vanish silently. List
                        # them by name so the user can see what was in
                        # the archive and what wasn't read.
                        if child_ext not in self.ALLOWED_EXTENSIONS:
                            skipped_texts.append(f"--- Archive Entry: {info.filename} ({info.file_size} bytes) ---\n(I skipped this one — I don't open '{child_ext or 'files with no extension'}' files from inside archives.)")
                            continue

                        if info.file_size > self._ARCHIVE_CHILD_MAX_BYTES:
                            unread_texts.append(f"--- Archive Entry: {info.filename} ({info.file_size} bytes) ---\n(I didn't read this one here — it's too large to open inside an archive.)")
                            continue
                        try:
                            with z.open(info) as subf:
                                sub_raw = subf.read(self._ARCHIVE_CHILD_MAX_BYTES + 1)
                            sub_txt = self._parse_archive_child(info.filename, sub_raw)
                            if sub_txt:
                                parsed_texts.append(f"--- Archive Entry: {info.filename} ({info.file_size} bytes) ---\n{sub_txt}")
                                parsed_count += 1
                            else:
                                unread_texts.append(f"--- Archive Entry: {info.filename} ({info.file_size} bytes) ---\n(I couldn't read this file's contents here.)")
                        except Exception as entry_err:
                            err_low = str(entry_err).lower()
                            if "password" in err_low or "encrypted" in err_low:
                                return (
                                    f"Password-Protected Archive: ZIP archive '{filename}' is password-protected — "
                                    f"its entries are encrypted, so I couldn't read anything inside it without the password. "
                                    f"The archive isn't corrupted; it's locked.",
                                    f"Password-Protected ZIP Archive ({filename})",
                                    "error"
                                )
                            unread_texts.append(f"--- Archive Entry: {info.filename} ({info.file_size} bytes) ---\n(I couldn't read this file's contents here.)")

                    content = f"Archive Document: {filename}\nTotal Files: {len(infolist)}\nParsed Text Files: {parsed_count}\n\n" + "\n\n".join(parsed_texts + unread_texts + skipped_texts)
                    summary = f"Archive ({filename}, {len(infolist)} entries)"
                    return content, summary, "parsed"
            except zipfile.BadZipFile:
                raise ValueError(f"Corrupted Archive: ZIP archive '{filename}' is corrupted or invalid.")
        elif ext == ".rar":
            try:
                import rarfile
            except ImportError:
                return (
                    f"Could not read RAR archive '{filename}'. The RAR reader isn't part of this copy of LUMIN, "
                    f"so I can't open RAR archives yet — I haven't read anything inside it.",
                    f"Unsupported RAR Archive ({filename})",
                    "error"
                )

            try:
                with rarfile.RarFile(file_path, "r") as rf:
                    # Password-protected RAR (incl. header-encrypted)
                    # gets called exactly that — never "corrupted".
                    if getattr(rf, "needs_password", None) and rf.needs_password():
                        return (
                            f"Password-Protected Archive: RAR archive '{filename}' is password-protected — "
                            f"its entries are encrypted, so I couldn't read anything inside it without the password. "
                            f"The archive isn't corrupted; it's locked.",
                            f"Password-Protected RAR Archive ({filename})",
                            "error"
                        )

                    bad = rf.testrar()
                    if bad:
                        return (
                            f"Could not read RAR archive '{filename}'. Corrupted entry '{bad}' detected inside the archive, "
                            f"so I couldn't read what's inside it.",
                            f"Corrupted RAR Archive ({filename})",
                            "corrupted"
                        )

                    infolist = rf.infolist()
                    total_size = 0
                    parsed_texts = []
                    unread_texts = []
                    skipped_texts = []
                    parsed_count = 0

                    for info in infolist:
                        child_ext = os.path.splitext(info.filename)[1].lower()
                        if child_ext in nested_archive_exts:
                            return (
                                f"Archive Quarantined: Nested archive '{info.filename}' detected inside '{filename}'. Nested archives are prohibited for safety.",
                                f"Quarantined Archive ({filename})",
                                "quarantined"
                            )

                        total_size += info.file_size
                        if info.compress_size > 0:
                            ratio = info.file_size / float(info.compress_size)
                            if ratio > MAX_RATIO:
                                return (
                                    f"Archive Quarantined: Archive expansion ratio ({ratio:.1f}:1) for '{info.filename}' exceeds safety limits.",
                                    f"Quarantined Archive ({filename})",
                                    "quarantined"
                                )

                        if total_size > MAX_UNCOMPRESSED:
                            return (
                                f"Archive Quarantined: Total uncompressed archive size exceeds limit ({MAX_UNCOMPRESSED/(1024*1024):.0f}MB).",
                                f"Quarantined Archive ({filename})",
                                "quarantined"
                            )

                        is_dir = info.isdir() if callable(getattr(info, "isdir", None)) else getattr(info, "is_dir", False)
                        if is_dir:
                            continue
                        if child_ext not in self.ALLOWED_EXTENSIONS:
                            skipped_texts.append(f"--- Archive Entry: {info.filename} ({info.file_size} bytes) ---\n(I skipped this one — I don't open '{child_ext or 'files with no extension'}' files from inside archives.)")
                            continue
                        if info.file_size > self._ARCHIVE_CHILD_MAX_BYTES:
                            unread_texts.append(f"--- Archive Entry: {info.filename} ({info.file_size} bytes) ---\n(I didn't read this one here — it's too large to open inside an archive.)")
                            continue
                        try:
                            with rf.open(info) as subf:
                                sub_raw = subf.read(self._ARCHIVE_CHILD_MAX_BYTES + 1)
                            sub_txt = self._parse_archive_child(info.filename, sub_raw)
                            if sub_txt:
                                parsed_texts.append(f"--- Archive Entry: {info.filename} ({info.file_size} bytes) ---\n{sub_txt}")
                                parsed_count += 1
                            else:
                                unread_texts.append(f"--- Archive Entry: {info.filename} ({info.file_size} bytes) ---\n(I couldn't read this file's contents here.)")
                        except Exception:
                            unread_texts.append(f"--- Archive Entry: {info.filename} ({info.file_size} bytes) ---\n(I couldn't read this file's contents here.)")

                    content = f"Archive Document: {filename}\nTotal Files: {len(infolist)}\nParsed Text Files: {parsed_count}\n\n" + "\n\n".join(parsed_texts + unread_texts + skipped_texts)
                    summary = f"Archive ({filename}, {len(infolist)} entries)"
                    return content, summary, "parsed"
            except Exception as e:
                # Password-protected RAR raises password errors from
                # open/test — name that failure mode honestly instead
                # of falling through to the "corrupted" label below.
                err_str = str(e)
                err_low = err_str.lower()
                if (
                    "password" in err_low or "encrypted" in err_low
                    or type(e).__name__ in ("RarPasswordRequired", "PasswordRequired", "RarEncryptionError")
                ):
                    return (
                        f"Password-Protected Archive: RAR archive '{filename}' is password-protected — "
                        f"its entries are encrypted, so I couldn't read anything inside it without the password. "
                        f"The archive isn't corrupted; it's locked.",
                        f"Password-Protected RAR Archive ({filename})",
                        "error"
                    )
                # Check for missing unrar/unrar binary (RarCannotExec or UNRAR tool errors)
                unrar_missing = False
                if getattr(rarfile, "RarCannotExec", None) and isinstance(e, rarfile.RarCannotExec):
                    unrar_missing = True
                elif getattr(rarfile, "RarExecError", None) and isinstance(e, rarfile.RarExecError):
                    unrar_missing = True
                elif any(k in err_str.lower() for k in ("unrar", "cannot find unrar", "unrar tool", "unrar binary", "unrar.exe", "no unrar", "executable not found", "not executable")):
                    unrar_missing = True

                if unrar_missing:
                    return (
                        f"Could not read RAR archive '{filename}'. The tool that opens RAR archives isn't on this machine, "
                        f"so I can't read what's inside it yet — the archive itself may be perfectly fine.",
                        f"UnRAR Binary Missing ({filename})",
                        "error"
                    )

                return (
                    f"Could not read RAR archive '{filename}'. The file appears corrupted or uses an unsupported RAR format ({e}).",
                    f"Corrupted RAR Archive ({filename})",
                    "corrupted"
                )
        elif ext == ".7z":
            try:
                import py7zr
                with py7zr.SevenZipFile(file_path, "r") as sz:
                    sz.test()
                    infolist = sz.list()
                    total_size = 0
                    parsed_texts = []
                    unread_texts = []
                    skipped_texts = []
                    parsed_count = 0

                    for info in infolist:
                        child_ext = os.path.splitext(info.filename)[1].lower()
                        if child_ext in nested_archive_exts:
                            return (
                                f"Archive Quarantined: Nested archive '{info.filename}' detected inside '{filename}'. Nested archives are prohibited for safety.",
                                f"Quarantined Archive ({filename})",
                                "quarantined"
                            )

                        u_size = getattr(info, "uncompressed", 0) or getattr(info, "file_size", 0)
                        c_size = getattr(info, "compressed", 0) or getattr(info, "compress_size", 0)
                        total_size += u_size

                        if c_size > 0:
                            ratio = u_size / float(c_size)
                            if ratio > MAX_RATIO:
                                return (
                                    f"Archive Quarantined: Archive expansion ratio ({ratio:.1f}:1) for '{info.filename}' exceeds safety limits.",
                                    f"Quarantined Archive ({filename})",
                                    "quarantined"
                                )

                        if total_size > MAX_UNCOMPRESSED:
                            return (
                                f"Archive Quarantined: Total uncompressed archive size exceeds limit ({MAX_UNCOMPRESSED/(1024*1024):.0f}MB).",
                                f"Quarantined Archive ({filename})",
                                "quarantined"
                            )

                        is_dir = getattr(info, "is_directory", False) or getattr(info, "is_dir", False)
                        if is_dir:
                            continue
                        if child_ext not in self.ALLOWED_EXTENSIONS:
                            skipped_texts.append(f"--- Archive Entry: {info.filename} ({u_size} bytes) ---\n(I skipped this one — I don't open '{child_ext or 'files with no extension'}' files from inside archives.)")
                            continue
                        if u_size > self._ARCHIVE_CHILD_MAX_BYTES:
                            unread_texts.append(f"--- Archive Entry: {info.filename} ({u_size} bytes) ---\n(I didn't read this one here — it's too large to open inside an archive.)")
                            continue
                        try:
                            sub_dict = sz.read([info.filename])
                            sub_txt = None
                            if sub_dict and info.filename in sub_dict:
                                sub_raw = sub_dict[info.filename].read(self._ARCHIVE_CHILD_MAX_BYTES + 1)
                                sub_txt = self._parse_archive_child(info.filename, sub_raw)
                            if sub_txt:
                                parsed_texts.append(f"--- Archive Entry: {info.filename} ({u_size} bytes) ---\n{sub_txt}")
                                parsed_count += 1
                            else:
                                unread_texts.append(f"--- Archive Entry: {info.filename} ({u_size} bytes) ---\n(I couldn't read this file's contents here.)")
                        except Exception:
                            unread_texts.append(f"--- Archive Entry: {info.filename} ({u_size} bytes) ---\n(I couldn't read this file's contents here.)")

                    content = f"Archive Document: {filename}\nTotal Files: {len(infolist)}\nParsed Text Files: {parsed_count}\n\n" + "\n\n".join(parsed_texts + unread_texts + skipped_texts)
                    summary = f"Archive ({filename}, {len(infolist)} entries)"
                    return content, summary, "parsed"
            except ImportError:
                raise ValueError(f"The 7z reader isn't installed in this copy of LUMIN, so '{filename}' can't be opened yet — the file itself isn't corrupted.")
            except Exception as e:
                # Password-protected 7z (incl. header encryption)
                # raises password errors — name that failure mode
                # honestly instead of calling the archive corrupted.
                err_low = str(e).lower()
                if (
                    "password" in err_low or "encrypted" in err_low
                    or type(e).__name__ in ("PasswordRequired", "RarPasswordRequired")
                ):
                    return (
                        f"Password-Protected Archive: 7z archive '{filename}' is password-protected — "
                        f"its entries are encrypted, so I couldn't read anything inside it without the password. "
                        f"The archive isn't corrupted; it's locked.",
                        f"Password-Protected 7z Archive ({filename})",
                        "error"
                    )
                raise ValueError(f"Corrupted Archive: 7z archive '{filename}' is corrupted or invalid ({e}).")
        else:
            import tarfile
            try:
                with tarfile.open(file_path, "r:*") as tar:
                    members = tar.getmembers()
                    for m in members:
                        child_ext = os.path.splitext(m.name)[1].lower()
                        if child_ext in nested_archive_exts:
                            return (
                                f"Archive Quarantined: Nested archive '{m.name}' detected inside '{filename}'. Nested archives are prohibited for safety.",
                                f"Quarantined Archive ({filename})",
                                "quarantined"
                            )

                    # Extract children the same way ZIP does — a tar used to
                    # get its entries listed by name only, contents unread.
                    parsed_texts = []
                    unread_texts = []
                    skipped_texts = []
                    parsed_count = 0
                    for m in members:
                        if not m.isfile():
                            continue
                        child_ext = os.path.splitext(m.name)[1].lower()
                        if child_ext in nested_archive_exts:
                            continue
                        if child_ext not in self.ALLOWED_EXTENSIONS:
                            skipped_texts.append(f"--- Archive Entry: {m.name} ({m.size} bytes) ---\n(I skipped this one — I don't open '{child_ext or 'files with no extension'}' files from inside archives.)")
                            continue
                        if m.size > self._ARCHIVE_CHILD_MAX_BYTES:
                            unread_texts.append(f"--- Archive Entry: {m.name} ({m.size} bytes) ---\n(I didn't read this one here — it's too large to open inside an archive.)")
                            continue
                        try:
                            subf = tar.extractfile(m)
                            sub_raw = subf.read(self._ARCHIVE_CHILD_MAX_BYTES + 1) if subf else b""
                            sub_txt = self._parse_archive_child(m.name, sub_raw)
                            if sub_txt:
                                parsed_texts.append(f"--- Archive Entry: {m.name} ({m.size} bytes) ---\n{sub_txt}")
                                parsed_count += 1
                            else:
                                unread_texts.append(f"--- Archive Entry: {m.name} ({m.size} bytes) ---\n(I couldn't read this file's contents here.)")
                        except Exception:
                            unread_texts.append(f"--- Archive Entry: {m.name} ({m.size} bytes) ---\n(I couldn't read this file's contents here.)")

                    content = f"Archive Document: {filename}\nTotal Entries: {len(members)}\nParsed Text Files: {parsed_count}\n\n" + "\n\n".join(parsed_texts + unread_texts + skipped_texts)
                    summary = f"Archive ({filename}, {len(members)} entries)"
                    return content, summary, "parsed"
            except ValueError:
                raise
            except Exception as e:
                # Not a tar at all — a plain single-file .gz lands here.
                # Decompress and parse the one inner file instead of
                # calling it corrupted.
                sniffed = self._sniff_file_kind(file_path)
                if sniffed and sniffed[0] == "gzip":
                    return self._parse_gzip_single_file(file_path, filename, nested_archive_exts, MAX_UNCOMPRESSED)
                raise ValueError(f"Corrupted Archive: Archive '{filename}' could not be extracted ({e}).")

    @staticmethod
    def _looks_like_tool_failure(text: str) -> bool:
        """True when a describe_image result is a tool FAILURE string
        (access refusal, not-found, execution exception) rather than a
        description or one of the vision admissions. Such strings used
        to be stored as the image's 'description' under a '(Visual
        Content Analyzed)' summary — a failure dressed as a reading."""
        low = str(text or "").strip().lower()
        if low.startswith((
            "error", "security exception", "security guard",
            "image file not found", "exception during tool execution",
            "tool '", "access denied", "permission denied",
        )):
            return True
        # Prefix brittleness (Dec 27, 2026 re-audit Low): the check
        # used to be startswith-only, so a failure whose first words
        # weren't in the list — "Security Guard: Access denied…"
        # arriving with a leading label, say — slipped through as a
        # description. The refusal phrases count anywhere in the
        # FIRST line; a real description's first line doesn't carry
        # them.
        first_line = low.split("\n", 1)[0]
        return (
            "security guard" in first_line
            or "access denied" in first_line
            or "exception during tool execution" in first_line
        )

    def parse_image(self, file_path: str) -> Tuple[str, str]:
        """Parses image file and generates rich vision analysis context."""
        filename = os.path.basename(file_path)

        # Zero-byte check FIRST (Dec 27 deep audit): an empty image
        # used to be misdiagnosed as "no vision model available" — a
        # false claim about the user's machine when the file itself
        # is simply empty.
        try:
            if os.path.getsize(file_path) == 0:
                return (
                    vision_empty_file_text(filename) + "\n",
                    f"Image Asset: {filename} (Empty file — 0 bytes, nothing to analyze)",
                )
        except Exception:
            pass

        vis_res = ""
        if self.tool_registry and hasattr(self.tool_registry, "execute_tool"):
            try:
                raw_vis = self.tool_registry.execute_tool("describe_image", file_path)
                vis_res = _tool_result_to_display(raw_vis)
            except Exception:
                pass

        # Honesty floor (Dec 27, 2026): when no vision-capable model
        # actually saw the picture, the stored content is the plain
        # no-vision admission and the summary says so. The old code
        # stored the pixel-sampler's invented "Visual Overview" and
        # labeled it "(Visual Content Analyzed)" either way, so the
        # agent later quoted a fabricated description as extracted fact.
        if not vis_res:
            vis_res = vision_unavailable_text(filename)

        if is_vision_unavailable(vis_res):
            description = f"{vis_res.strip()}\n"
            if is_vision_model_failed(vis_res):
                meta_summary = f"Image Asset: {filename} (Not visually analyzed — the vision model didn't answer)"
            elif is_vision_unreadable(vis_res):
                meta_summary = f"Image Asset: {filename} (Not visually analyzed — the vision model couldn't read this file)"
            else:
                meta_summary = f"Image Asset: {filename} (Not visually analyzed — no vision model available)"
            return description, meta_summary

        # A failure string is stored AS a failure — never relabeled
        # as a description of the picture.
        if self._looks_like_tool_failure(vis_res):
            return (
                f"{vis_res.strip()}\n",
                f"Image Asset: {filename} (Not visually analyzed — the image description step failed)",
            )

        description = f"{vis_res.strip()}\n"
        # Animated images are described from their first frame only —
        # disclose that instead of presenting frame 1 as the whole.
        anim_note = animated_first_frame_note(file_path)
        if anim_note and "first frame" not in description:
            description += anim_note.strip() + "\n"
        meta_summary = f"Image Asset: {filename} (Visual Content Analyzed)"

        return description, meta_summary

    def _find_ffmpeg_binaries(self) -> Tuple[Optional[str], Optional[str]]:
        """
        Locates ffmpeg and ffprobe executables using a prioritized fallback chain:
        1. In-memory cache from previous discovery.
        2. Config overrides ('ffmpeg_path', 'ffprobe_path').
        3. System PATH via shutil.which.
        4. Common Windows directories, user Documents/Downloads, and LocalAppData.
        5. Project-local portable binaries (<project_root>/bin/ffmpeg/ffmpeg.exe).
        6. Automatic on-demand portable provisioning for Windows environments.
        7. Co-located ffprobe in the same directory as discovered ffmpeg.
        """
        if hasattr(self, "_cached_ffmpeg_paths") and self._cached_ffmpeg_paths:
            c_ffmpeg, c_ffprobe = self._cached_ffmpeg_paths
            if c_ffmpeg and os.path.isfile(c_ffmpeg):
                return c_ffmpeg, c_ffprobe

        ffmpeg_path: Optional[str] = None
        ffprobe_path: Optional[str] = None

        # a. Optional config override
        if self.config:
            cfg_ffmpeg = self.config.get("ffmpeg_path")
            if cfg_ffmpeg and os.path.isfile(cfg_ffmpeg):
                ffmpeg_path = os.path.abspath(cfg_ffmpeg)

            cfg_ffprobe = self.config.get("ffprobe_path")
            if cfg_ffprobe and os.path.isfile(cfg_ffprobe):
                ffprobe_path = os.path.abspath(cfg_ffprobe)

        # b. System PATH lookup
        if not ffmpeg_path:
            which_ffmpeg = shutil.which("ffmpeg")
            if which_ffmpeg and os.path.isfile(which_ffmpeg):
                ffmpeg_path = which_ffmpeg

        if not ffprobe_path:
            which_ffprobe = shutil.which("ffprobe")
            if which_ffprobe and os.path.isfile(which_ffprobe):
                ffprobe_path = which_ffprobe

        # c. Common Windows locations
        if not ffmpeg_path:
            candidates: List[str] = []
            user_profile = os.environ.get("USERPROFILE") or os.environ.get("HOME") or ""
            local_appdata = os.environ.get("LOCALAPPDATA") or ""
            program_files = os.environ.get("ProgramFiles") or r"C:\Program Files"
            program_files_x86 = os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)"

            if user_profile:
                # %USERPROFILE%\Documents\ffmpeg-*\bin\ffmpeg.exe
                candidates.extend(glob.glob(os.path.join(user_profile, "Documents", "ffmpeg-*", "bin", "ffmpeg.exe")))
                candidates.extend(glob.glob(os.path.join(user_profile, "Documents", "ffmpeg", "bin", "ffmpeg.exe")))
                # %USERPROFILE%\Downloads\ffmpeg-*\bin\ffmpeg.exe
                candidates.extend(glob.glob(os.path.join(user_profile, "Downloads", "ffmpeg-*", "bin", "ffmpeg.exe")))
                candidates.extend(glob.glob(os.path.join(user_profile, "Downloads", "ffmpeg", "bin", "ffmpeg.exe")))

            # Common system paths
            candidates.append(r"C:\ffmpeg\bin\ffmpeg.exe")
            candidates.append(os.path.join(program_files, "ffmpeg", "bin", "ffmpeg.exe"))
            candidates.append(os.path.join(program_files_x86, "ffmpeg", "bin", "ffmpeg.exe"))
            candidates.append(r"C:\Program Files\ffmpeg\bin\ffmpeg.exe")
            candidates.append(r"C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe")

            # LocalAppData paths (WinGet, Scoop, or user-local installs)
            if local_appdata:
                candidates.extend(glob.glob(os.path.join(local_appdata, "Microsoft", "WinGet", "Packages", "*", "*", "bin", "ffmpeg.exe")))
                candidates.extend(glob.glob(os.path.join(local_appdata, "Programs", "ffmpeg", "bin", "ffmpeg.exe")))
                candidates.extend(glob.glob(os.path.join(local_appdata, "*", "bin", "ffmpeg.exe")))

            for c in candidates:
                if c and os.path.isfile(c):
                    ffmpeg_path = os.path.abspath(c)
                    break

        # d. Portable project-local binaries & auto-provision fallback
        if not ffmpeg_path:
            try:
                from utils.ffmpeg_bootstrap import find_portable_binaries, ensure_portable_ffmpeg
                p_ffmpeg, p_ffprobe = find_portable_binaries()
                if p_ffmpeg and os.path.isfile(p_ffmpeg):
                    ffmpeg_path = p_ffmpeg
                    if p_ffprobe and os.path.isfile(p_ffprobe):
                        ffprobe_path = p_ffprobe
                else:
                    # Attempt on-demand bootstrap (e.g. on Windows)
                    b_ffmpeg, b_ffprobe = ensure_portable_ffmpeg()
                    if b_ffmpeg and os.path.isfile(b_ffmpeg):
                        ffmpeg_path = b_ffmpeg
                        if b_ffprobe and os.path.isfile(b_ffprobe):
                            ffprobe_path = b_ffprobe
            except Exception as pe:
                logger.debug(f"Portable ffmpeg discovery/bootstrap skipped: {pe}")

        # e. Look for co-located ffprobe in same directory
        if ffmpeg_path and not ffprobe_path:
            bin_dir = os.path.dirname(ffmpeg_path)
            is_exe = ffmpeg_path.lower().endswith(".exe") or os.name == "nt"
            probe_candidate = os.path.join(bin_dir, "ffprobe.exe" if is_exe else "ffprobe")
            if os.path.isfile(probe_candidate):
                ffprobe_path = probe_candidate

        if ffmpeg_path:
            self._cached_ffmpeg_paths = (ffmpeg_path, ffprobe_path)

        return ffmpeg_path, ffprobe_path

    def _attempt_ffmpeg_bootstrap(self) -> Tuple[Optional[str], Optional[str]]:
        """
        Last-resort self-provisioning for ffmpeg: runs the portable
        bootstrap (utils.ffmpeg_bootstrap) directly and caches the result.
        Failure branches call this instead of telling the user to go
        download ffmpeg and edit their PATH by hand — setting up the
        tools is the app's job, not the user's.
        Returns (ffmpeg_path, ffprobe_path) or (None, None).
        """
        try:
            from utils.ffmpeg_bootstrap import ensure_portable_ffmpeg
            b_ffmpeg, b_ffprobe = ensure_portable_ffmpeg()
            if b_ffmpeg and os.path.isfile(b_ffmpeg):
                self._cached_ffmpeg_paths = (b_ffmpeg, b_ffprobe)
                return b_ffmpeg, b_ffprobe
        except Exception as be:
            logger.debug(f"Portable ffmpeg bootstrap attempt failed: {be}")
        return None, None

    def extract_audio_track(self, video_path: str, timeout_sec: float = 300.0) -> Optional[str]:
        """
        Extracts the audio stream from a video file to a temporary 16kHz mono WAV file
        using the discovered portable or system ffmpeg binary.
        Returns the path to the temporary WAV file, or None if extraction fails or ffmpeg is missing.
        """
        ffmpeg_path, _ = self._find_ffmpeg_binaries()
        if not ffmpeg_path or not os.path.exists(video_path):
            return None

        temp_wav = os.path.join(tempfile.gettempdir(), f"vid_audio_{int(time.time()*1000)}_{os.getpid()}.wav")
        try:
            cmd = [
                ffmpeg_path,
                "-y",
                "-i", video_path,
                "-vn",
                "-ac", "1",
                "-ar", "16000",
                "-acodec", "pcm_s16le",
                temp_wav
            ]
            proc = subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec
            )
            if proc.returncode == 0 and os.path.exists(temp_wav) and os.path.getsize(temp_wav) > 0:
                return temp_wav
            else:
                if os.path.exists(temp_wav):
                    try:
                        os.remove(temp_wav)
                    except Exception:
                        pass
                return None
        except Exception as e:
            logger.debug(f"Failed to extract audio track from {video_path}: {e}")
            if os.path.exists(temp_wav):
                try:
                    os.remove(temp_wav)
                except Exception:
                    pass
            return None

    def parse_video(self, file_path: str, max_frames: Optional[int] = None, include_audio: bool = False, query_hint: Optional[str] = None) -> Tuple[str, str]:
        """
        Extracts representative keyframes adaptively from video files (.mp4, .webm, .mkv, .avi, etc.)
        using ffmpeg (primary) or OpenCV (fallback), performs visual analysis via the local vision model,
        and constructs a detailed chronological visual summary with duration-aware sampling and resource bounding.
        The audio track is always extracted and transcribed when the file has one — no special
        request wording is needed. (include_audio / query_hint are accepted for caller compatibility.)
        """
        filename = os.path.basename(file_path)
        ext = os.path.splitext(filename)[1].lower()
        file_size = os.path.getsize(file_path) if os.path.exists(file_path) else 0

        ffmpeg_path, ffprobe_path = self._find_ffmpeg_binaries()

        has_cv2 = False
        try:
            import cv2
            has_cv2 = True
        except ImportError:
            has_cv2 = False

        if not ffmpeg_path and not has_cv2:
            # Don't hand the user a chore: try to provision the portable
            # ffmpeg build ourselves first, and only admit defeat plainly
            # if that doesn't work either.
            b_ffmpeg, b_ffprobe = self._attempt_ffmpeg_bootstrap()
            if b_ffmpeg:
                ffmpeg_path, ffprobe_path = b_ffmpeg, b_ffprobe or ffprobe_path
            else:
                msg = (
                    f"Video Media: {filename}\n\n"
                    f"I couldn't get the video tools set up on this machine, so I can't look inside this video yet. "
                    f"Nothing about the file itself is the problem — it's the tooling on my side."
                )
                summary = f"Video Media ({filename}, {file_size / (1024*1024):.1f} MB - video tools unavailable)"
                return msg, summary

        duration_sec = 0.0
        width = None
        height = None
        fps = None
        codec = None
        # None = unknown (no probe data); True/False once ffprobe has spoken.
        has_audio_stream: Optional[bool] = None

        # 1. Extract Video Stream Metadata
        if ffprobe_path:
            try:
                probe_cmd = [
                    ffprobe_path,
                    "-v", "error",
                    "-show_entries", "format=duration,size,bit_rate:stream=codec_name,codec_type,width,height,r_frame_rate,duration",
                    "-of", "json",
                    file_path
                ]
                probe_res = subprocess.run(
                    probe_cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=8
                )
                if probe_res.returncode == 0 and probe_res.stdout:
                    meta_json = json.loads(probe_res.stdout)
                    fmt = meta_json.get("format", {})
                    if "duration" in fmt:
                        try:
                            duration_sec = float(fmt["duration"])
                        except ValueError:
                            pass
                    streams = meta_json.get("streams", [])
                    if streams:
                        has_audio_stream = any(s.get("codec_type") == "audio" for s in streams)
                    for s in streams:
                        if s.get("codec_type") == "video":
                            width = s.get("width")
                            height = s.get("height")
                            codec = s.get("codec_name")
                            fps_str = s.get("r_frame_rate", "")
                            if "/" in fps_str:
                                try:
                                    num, den = fps_str.split("/")
                                    if float(den) > 0:
                                        fps = round(float(num) / float(den), 2)
                                except Exception:
                                    pass
                            break
            except Exception as e:
                logger.debug(f"ffprobe metadata extraction failed for {filename}: {e}")

        # Fallback metadata from cv2 if ffprobe did not get duration/size
        if has_cv2 and (duration_sec <= 0 or not width):
            try:
                import cv2
                cap = cv2.VideoCapture(file_path)
                if cap.isOpened():
                    c_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
                    c_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
                    if not fps and c_fps > 0:
                        fps = round(c_fps, 2)
                    if duration_sec <= 0 and c_frames > 0 and c_fps > 0:
                        duration_sec = round(c_frames / c_fps, 2)
                    if not width:
                        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                    cap.release()
            except Exception:
                pass

        # 2. Compute adaptive keyframe count and timestamps based on duration
        # Check ResourceGovernor for hardware constraints
        res_gov = getattr(self, "resource_governor", None)
        if not res_gov and self.tool_registry and hasattr(self.tool_registry, "resource_governor"):
            res_gov = self.tool_registry.resource_governor

        if max_frames is not None and max_frames > 0:
            target_count = max_frames
        elif duration_sec <= 0:
            target_count = 6
        elif duration_sec < 30.0:
            # Short (< 30s): 4-6 frames
            target_count = min(6, max(4, int(duration_sec / 5.0) if duration_sec >= 10.0 else 4))
        elif duration_sec <= 600.0:
            # Medium (30s - 10 min): scale up to ~12-20 frames
            ratio = (duration_sec - 30.0) / (600.0 - 30.0)
            target_count = int(12 + ratio * 8)
        elif duration_sec <= 7200.0:
            # Long (10 min - 2h): scale up to 20-40 frames max
            ratio = (duration_sec - 600.0) / (7200.0 - 600.0)
            target_count = int(20 + ratio * 20)
        else:
            # Very long (> 2h): hard cap at 48 frames (40-60 range)
            target_count = 48

        # Respect ResourceGovernor constraints if running on constrained hardware profiles
        if res_gov:
            try:
                sys_class = res_gov.classify_system_class()
                if sys_class == "Laptop / Low-Resource Class":
                    target_count = min(target_count, 12)
                elif sys_class == "Mid-End Desktop Class":
                    target_count = min(target_count, 24)
            except Exception:
                pass

        timestamps = []
        if duration_sec > 0:
            if duration_sec <= 2.0:
                timestamps = [round(duration_sec * 0.5, 2)]
            elif duration_sec <= 6.0:
                timestamps = [round(duration_sec * p, 2) for p in [0.2, 0.5, 0.8]]
            elif duration_sec < 30.0:
                step = 0.90 / float(target_count - 1) if target_count > 1 else 0.5
                timestamps = [round(duration_sec * (0.05 + i * step), 2) for i in range(target_count)]
            elif duration_sec <= 600.0:
                step = 0.94 / float(target_count - 1) if target_count > 1 else 0.5
                timestamps = [round(duration_sec * (0.03 + i * step), 2) for i in range(target_count)]
            else:
                step = 0.96 / float(target_count - 1) if target_count > 1 else 0.5
                timestamps = [round(duration_sec * (0.02 + i * step), 2) for i in range(target_count)]
        else:
            timestamps = [1.0, 3.0, 5.0, 8.0, 12.0, 20.0][:target_count]

        duration_formatted = str(datetime.timedelta(seconds=int(duration_sec))) if duration_sec >= 60 else f"{duration_sec:.1f}s"
        degradation_note = ""
        if duration_sec > 7200.0:
            degradation_note = (
                f"\n\n> **Note on Long Video Duration**: This video spans {duration_formatted} (over 2 hours). "
                f"A representative sample of {len(timestamps)} chronological keyframes was sampled across the full timeline. "
                "For fine-grained scene analysis of specific sections, consider uploading a shorter clip or specifying chapter timestamps."
            )

        # 3. Extract Keyframes to managed temporary directory
        temp_dir = tempfile.mkdtemp(prefix="lumin_video_frames_")
        extracted_frames = []

        try:
            if ffmpeg_path:
                for idx, ts in enumerate(timestamps):
                    frame_path = os.path.join(temp_dir, f"frame_{idx+1:02d}.jpg")
                    extract_cmd = [
                        ffmpeg_path,
                        "-y",
                        "-ss", str(ts),
                        "-i", file_path,
                        "-frames:v", "1",
                        "-q:v", "2",
                        frame_path
                    ]
                    try:
                        res = subprocess.run(
                            extract_cmd,
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            errors="replace",
                            timeout=10
                        )
                        if res.returncode == 0 and os.path.exists(frame_path) and os.path.getsize(frame_path) > 0:
                            extracted_frames.append((idx + 1, ts, frame_path))
                    except Exception as fe:
                        logger.warning(f"ffmpeg frame extraction failed at ts={ts}: {fe}")

            # Fallback to OpenCV if ffmpeg produced 0 frames
            if not extracted_frames and has_cv2:
                try:
                    import cv2
                    cap = cv2.VideoCapture(file_path)
                    if cap.isOpened():
                        total_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                        v_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
                        if total_f > 0:
                            f_step = max(1, total_f // (target_count + 1))
                            for idx in range(target_count):
                                frame_no = min(total_f - 1, f_step * (idx + 1))
                                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_no)
                                ret, frame = cap.read()
                                if ret and frame is not None:
                                    frame_path = os.path.join(temp_dir, f"frame_{idx+1:02d}.jpg")
                                    cv2.imwrite(frame_path, frame)
                                    ts = round(frame_no / v_fps, 2)
                                    extracted_frames.append((idx + 1, ts, frame_path))
                        cap.release()
                except Exception as cve:
                    logger.warning(f"OpenCV frame extraction fallback failed: {cve}")

            # 4. Extract and Transcribe the Video Audio Track.
            # Always transcribe when the file has an audio track — the user
            # shouldn't have to know the magic words ("transcribe", "lyrics",
            # "what was said") to get the spoken content of their own video.
            # The only skip: ffprobe definitively reported no audio stream.
            should_extract_audio = has_audio_stream is not False

            audio_transcript_section = ""
            audio_transcribed = False
            if should_extract_audio:
                temp_audio_wav = self.extract_audio_track(file_path)
                if temp_audio_wav:
                    try:
                        audio_full, _ = self.parse_audio(temp_audio_wav)
                        if "### Audio Transcription:" in audio_full:
                            t_text = audio_full.split("### Audio Transcription:", 1)[1]
                            t_text = t_text.split("### Audio Summary:", 1)[0].strip() if "### Audio Summary:" in t_text else t_text.strip()
                        else:
                            t_text = audio_full.strip()
                        audio_transcript_section = t_text
                        # "Audio Transcribed" may only be claimed when
                        # transcription actually produced text (Dec 27
                        # deep audit). parse_audio returns its honest
                        # failure text in the same shape — a failed or
                        # empty transcription is not a transcription.
                        audio_transcribed = self._transcription_succeeded(audio_full)
                    finally:
                        if os.path.exists(temp_audio_wav):
                            try:
                                os.remove(temp_audio_wav)
                            except Exception:
                                pass
                elif has_audio_stream:
                    audio_transcript_section = "I found an audio track in this video, but I couldn't pull it out to transcribe it."

            # 5. Describe Extracted Keyframes with Vision Model
            if not extracted_frames:
                if audio_transcribed and audio_transcript_section:
                    res_str = f"{width}x{height}" if width and height else "Unknown"
                    output = [
                        f"Video Media Analysis: {filename}",
                        f"- **Format**: {ext.upper()[1:] if ext else 'Video'}" + (f" ({codec})" if codec else ""),
                        f"- **Duration**: {duration_formatted} ({duration_sec:.2f} seconds)" if duration_sec > 0 else "- **Duration**: Unknown",
                        f"- **Resolution**: {res_str}" + (f" @ {fps} fps" if fps else ""),
                        f"- **Visual Keyframes**: None extracted",
                        "",
                        "### Video Audio Transcription:",
                        audio_transcript_section
                    ]
                    full_content = "\n".join(output)
                    summary = f"Video Media ({filename}, {duration_formatted}, Audio Transcribed)"
                    return full_content, summary

                msg = (
                    f"Video Media: {filename}\n\n"
                    f"Notice: Video stream recognized ({ext.upper()[1:] if ext else 'Video'}), but no keyframes could be extracted.\n"
                    f"Visual content cannot be described without extracted keyframe images, and I couldn't pull any "
                    f"frames out of this file with the tools on this machine — so I haven't seen what's in it."
                )
                summary = f"Video Media ({filename}, {file_size / (1024*1024):.1f} MB - No keyframes extracted)"
                return msg, summary

            frame_descriptions = []
            start_time = time.time()
            max_processing_time_sec = 120.0  # 2-minute total processing budget guard
            timed_out_early = False

            for frame_num, ts, frame_file in extracted_frames:
                # Time budget guard: ensure we don't hang indefinitely on massive frame sets
                if time.time() - start_time > max_processing_time_sec and len(frame_descriptions) >= 6:
                    timed_out_early = True
                    logger.warning(f"Video analysis reached processing time budget ({max_processing_time_sec}s). Completing with {len(frame_descriptions)} analyzed frames.")
                    break

                pct_str = f" (~{int((ts / duration_sec) * 100)}%)" if duration_sec > 0 else ""
                time_fmt = str(datetime.timedelta(seconds=int(ts))) if ts >= 60 else f"00:{ts:04.1f}"

                desc = ""
                if self.tool_registry and hasattr(self.tool_registry, "execute_tool"):
                    try:
                        raw_vis = self.tool_registry.execute_tool(
                            "describe_image",
                            frame_file,
                            query="Technical visual analysis task: Describe all subjects, actions, setting, dominant colors, visible text, objects, and scene details in this video frame accurately, factually, and in detail."
                        )
                        desc = _tool_result_to_display(raw_vis).strip()
                        # Reject canned refusal boilerplate on keyframes
                        refusal_markers = (
                            "cannot provide a description", "cannot provide descriptions",
                            "cannot describe visual", "unable to describe visual",
                            "cannot provide visual", "as per our guidelines",
                            "as per guidelines", "as an ai", "i cannot provide",
                            "i am unable to provide", "cannot describe this",
                            "unable to analyze visual", "cannot describe visual content",
                            "cannot describe any visual"
                        )
                        if not desc or any(kw in desc.lower() for kw in refusal_markers):
                            if hasattr(self.tool_registry, "_analyze_image_visual_features"):
                                desc = self.tool_registry._analyze_image_visual_features(frame_file, query="colors, objects, scene details")
                    except Exception as te:
                        logger.debug(f"Vision tool failed for frame {frame_num}: {te}")

                if not desc:
                    desc = f"Keyframe captured at {time_fmt}{pct_str} — not seen by a vision model."

                # Seen/unseen truth (Dec 27 deep audit): a frame only
                # counts as analyzed when a vision model actually
                # produced a description of it. The no-vision admission
                # and the bare capture placeholder are NOT sightings,
                # and the labels/summary below must not claim they are.
                # A tool FAILURE string is not a sighting either
                # (Dec 27, 2026 re-audit F5): a "Security Guard:
                # Access denied" frame used to count as seen because
                # this check skipped _looks_like_tool_failure.
                seen = bool(desc) and not is_vision_unavailable(desc) \
                    and not self._looks_like_tool_failure(desc) \
                    and not desc.startswith("Keyframe captured at")

                frame_descriptions.append({
                    "frame_num": frame_num,
                    "timestamp_str": time_fmt,
                    "timestamp_sec": ts,
                    "pct_str": pct_str,
                    "description": desc,
                    "seen": seen
                })

            if timed_out_early and frame_descriptions:
                first_ts = frame_descriptions[0]['timestamp_str']
                last_ts = frame_descriptions[-1]['timestamp_str']
                degradation_note += (
                    f"\n\n> **Note on Processing Scope**: Keyframe analysis reached the operational processing budget. "
                    f"{len(frame_descriptions)} representative keyframes were processed spanning {first_ts} to {last_ts}. "
                    "For full inspection of subsequent footage, consider uploading shorter clips or focusing on specific timestamps."
                )

            # 6. Construct comprehensive output
            res_str = f"{width}x{height}" if width and height else "Unknown"
            seen_count = sum(1 for fd in frame_descriptions if fd.get("seen"))

            output = [
                f"Video Media Analysis: {filename}",
                f"- **Format**: {ext.upper()[1:] if ext else 'Video'}" + (f" ({codec})" if codec else ""),
                f"- **Duration**: {duration_formatted} ({duration_sec:.2f} seconds)" if duration_sec > 0 else "- **Duration**: Unknown",
                f"- **Resolution**: {res_str}" + (f" @ {fps} fps" if fps else ""),
                f"- **Keyframes Analyzed**: {seen_count} of {len(frame_descriptions)} representative frames extracted via {'ffmpeg' if ffmpeg_path else 'OpenCV'} were actually seen by a vision model",
                "",
                "### Chronological Keyframe Breakdown:"
            ]

            for fd in frame_descriptions:
                output.append(f"--- Keyframe {fd['frame_num']} [Time: {fd['timestamp_str']}{fd['pct_str']}] ---")
                output.append(f"Visual Content: {fd['description']}")
                output.append("")

            # No boilerplate "overview" paragraph: a summary may only say
            # what the frames/transcript actually contain, and the per-frame
            # breakdown above already does that. The old canned text
            # ("scenes progress from the opening sequence…") described
            # videos it knew nothing about.
            if degradation_note:
                output.append(degradation_note.strip())

            if audio_transcript_section:
                output.append("")
                # The "Transcription" heading is a success claim too:
                # a failed transcription gets the plain "Audio" label
                # with its honest reason underneath.
                output.append("### Video Audio Transcription:" if audio_transcribed else "### Video Audio:")
                output.append(audio_transcript_section)

            full_content = "\n".join(output)
            summary = f"Video Media ({filename}, {seen_count} of {len(frame_descriptions)} keyframes seen by a vision model, {duration_formatted})"
            return full_content, summary

        finally:
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except Exception:
                pass

    # Markers of a FAILED or EMPTY transcription inside parse_audio's
    # output. The success label ("Audio Transcribed") is earned only
    # when none of these is what the transcription section holds.
    _TRANSCRIPT_FAILURE_MARKERS = (
        "could not transcribe", "couldn't transcribe",
        "no reliable speech", "whisper stt unavailable",
        "speech-to-text could not", "transcription timed out",
        "no reliable speech or lyrics could be transcribed",
    )

    @classmethod
    def _transcription_succeeded(cls, audio_full: str) -> bool:
        """True only when parse_audio output holds real transcribed
        text — not its honest failure/empty messages."""
        if not audio_full or "### Audio Transcription:" not in audio_full:
            return False
        section = audio_full.split("### Audio Transcription:", 1)[1]
        section = section.split("### Audio Summary:", 1)[0].strip()
        if not section:
            return False
        low = section.lower()
        return not any(m in low for m in cls._TRANSCRIPT_FAILURE_MARKERS)

    def parse_audio(self, file_path: str, max_duration_sec: float = 10800.0, query_hint: Optional[str] = None, stt_timeout_sec: Optional[float] = None) -> Tuple[str, str]:
        """
        Parses audio media files (.mp3, .wav, .ogg, .flac, .m4a, .aac, .wma, .aiff, .aif, .opus, .amr, .mp2, .ac3)
        and generates a local speech-to-text transcription using faster-whisper
        (medium -> small -> base) or SpeechRecognition with duration bounding, anti-hallucination settings,
        PCM 16kHz audio normalization via ffmpeg, and honest reporting when no reliable speech is detected.
        """
        filename = os.path.basename(file_path)
        ext = os.path.splitext(filename)[1].lower()
        file_size = os.path.getsize(file_path) if os.path.exists(file_path) else 0

        ffmpeg_path, ffprobe_path = self._find_ffmpeg_binaries()
        duration_sec = 0.0
        codec = ""
        sample_rate = ""
        channels = ""

        # 1. Metadata and duration extraction
        if ffprobe_path:
            try:
                cmd = [
                    ffprobe_path,
                    "-v", "quiet",
                    "-print_format", "json",
                    "-show_format",
                    "-show_streams",
                    file_path
                ]
                proc = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=10
                )
                if proc.returncode == 0 and proc.stdout:
                    meta_json = json.loads(proc.stdout)
                    fmt = meta_json.get("format", {})
                    if "duration" in fmt:
                        try:
                            duration_sec = float(fmt["duration"])
                        except ValueError:
                            pass
                    for s in meta_json.get("streams", []):
                        if s.get("codec_type") == "audio":
                            codec = s.get("codec_name", "")
                            sample_rate = s.get("sample_rate", "")
                            channels = str(s.get("channels", ""))
                            if duration_sec <= 0 and "duration" in s:
                                try:
                                    duration_sec = float(s["duration"])
                                except ValueError:
                                    pass
                            break
            except Exception as e:
                logger.debug(f"ffprobe metadata extraction failed for audio {filename}: {e}")

        if duration_sec <= 0 and ext == ".wav":
            try:
                import wave
                with wave.open(file_path, "rb") as wf:
                    frames = wf.getnframes()
                    rate = wf.getframerate()
                    if rate > 0:
                        duration_sec = round(frames / float(rate), 2)
                        channels = str(wf.getnchannels())
                        sample_rate = str(rate)
            except Exception:
                pass

        duration_formatted = (
            str(datetime.timedelta(seconds=int(duration_sec)))
            if duration_sec >= 60
            else (f"00:{duration_sec:04.1f}" if duration_sec > 0 else "Unknown")
        )

        duration_note = ""
        if duration_sec > max_duration_sec:
            duration_note = (
                f"\n\n[DURATION LIMIT]: Audio spans {duration_formatted}, exceeding the safety limit "
                f"({int(max_duration_sec // 60)} minutes). Transcription was bounded to protect responsiveness."
            )

        # 2. Format Normalization (convert non-WAV / non-standard audio to temp 16kHz mono PCM WAV via ffmpeg)
        is_clean_wav = False
        if ext == ".wav":
            try:
                import wave
                with wave.open(file_path, "rb") as wf:
                    n_ch = wf.getnchannels()
                    s_rate = wf.getframerate()
                    s_width = wf.getsampwidth()
                    if n_ch in (1, 2) and s_rate in (16000, 22050, 32000, 44100, 48000) and s_width == 2:
                        is_clean_wav = True
            except Exception:
                is_clean_wav = False

        if not is_clean_wav and not ffmpeg_path:
            try:
                from faster_whisper import WhisperModel  # noqa: F401
                has_fw = True
            except Exception:
                has_fw = False

            if not has_fw and ext != ".wav":
                # ffmpeg is needed to decode this format and Whisper can't
                # take it raw either. Provision the portable build ourselves
                # instead of sending the user off to install things by hand.
                b_ffmpeg, b_ffprobe = self._attempt_ffmpeg_bootstrap()
                if b_ffmpeg:
                    ffmpeg_path = b_ffmpeg
                    ffprobe_path = ffprobe_path or b_ffprobe
                else:
                    msg = (
                        f"Audio Media: {filename}\n\n"
                        f"I couldn't get the audio tools set up on this machine, so I can't transcribe this "
                        f"{ext.upper()[1:] if ext else 'audio'} file yet. The file itself is fine — it's the tooling on my side."
                    )
                    summary = f"Audio Media ({filename}, {file_size / (1024*1024):.1f} MB - audio tools unavailable)"
                    return msg, summary

        temp_normalized_wav = None
        target_audio_path = file_path
        needs_normalization = (not is_clean_wav) or (duration_sec > max_duration_sec)
        if needs_normalization and ffmpeg_path:
            temp_normalized_wav = os.path.join(tempfile.gettempdir(), f"norm_audio_{int(time.time()*1000)}_{os.getpid()}.wav")
            try:
                conv_cmd = [
                    ffmpeg_path,
                    "-y",
                    "-i", file_path,
                    "-vn",
                    "-ac", "1",
                    "-ar", "16000",
                    "-acodec", "pcm_s16le"
                ]
                if duration_sec > max_duration_sec:
                    conv_cmd.extend(["-t", str(max_duration_sec)])
                conv_cmd.append(temp_normalized_wav)
                res = subprocess.run(
                    conv_cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=300
                )
                if res.returncode == 0 and os.path.exists(temp_normalized_wav) and os.path.getsize(temp_normalized_wav) > 0:
                    target_audio_path = temp_normalized_wav
                else:
                    target_audio_path = file_path
            except Exception as ne:
                logger.debug(f"Audio normalization via ffmpeg failed: {ne}")
                target_audio_path = file_path

        transcript_text = None
        engine_name = None
        attempted_stt = False
        last_whisper_error = None

        if not hasattr(self, "_faster_whisper_models"):
            self._faster_whisper_models = {}

        # 3. Local Speech-to-Text Transcription Engine Selection
        # Speed-first Whisper model policy:
        # - Duration <= 90 s (or unknown + file < ~5 MB): base only first; escalate to small only if empty.
        # - Duration 90 s – 15 min: small first, then medium if empty.
        # - Duration > 15 min: small first; medium only if empty / user asks for max quality.
        is_high_quality_requested = bool(
            query_hint and any(kw in query_hint.lower() for kw in ("max quality", "high quality", "best accuracy", "highest quality", "medium model", "large model"))
        )

        if duration_sec > 0:
            if duration_sec <= 90.0:
                candidate_models = ("base", "small") if not is_high_quality_requested else ("small", "base")
            elif duration_sec <= 900.0:
                candidate_models = ("small", "medium") if not is_high_quality_requested else ("medium", "small")
            else:
                candidate_models = ("small", "medium") if not is_high_quality_requested else ("medium", "small")
        else:
            if file_size < 5 * 1024 * 1024:
                candidate_models = ("base", "small") if not is_high_quality_requested else ("small", "base")
            else:
                candidate_models = ("small", "medium") if not is_high_quality_requested else ("medium", "small")

        # Transcribe timeout ≈ max(30s, 2–3× audio duration), hard cap reasonable (e.g. 10–15 min for long files).
        # This budget used to be computed and then never enforced — a
        # hung Whisper call hung the upload forever. It is now the real
        # deadline for the transcription attempt (see the executor
        # below), and a timeout is reported as a timeout.
        if stt_timeout_sec is not None:
            transcribe_timeout_sec = float(stt_timeout_sec)
        elif duration_sec > 0:
            transcribe_timeout_sec = max(30.0, min(900.0, duration_sec * 2.5))
        else:
            transcribe_timeout_sec = 60.0

        print(f"[STT] Starting speech-to-text transcription for '{filename}'...")
        flush_stdout()

        try:
            def _try_faster_whisper():
                nonlocal transcript_text, engine_name, attempted_stt, last_whisper_error
                try:
                    from faster_whisper import WhisperModel
                    for model_size in candidate_models:
                        try:
                            attempted_stt = True
                            fw_model = self._faster_whisper_models.get(model_size)
                            if fw_model is None:
                                print(f"[STT] Loading faster-whisper {model_size}...")
                                flush_stdout()
                                logger.info(f"[STT] Loading faster-whisper {model_size}...")
                                loaded = None
                                try:
                                    import torch
                                    if torch.cuda.is_available():
                                        for c_type in ("float16", "int8_float16", "int8"):
                                            try:
                                                logger.info(f"[STT] Loading faster-whisper {model_size} on CUDA ({c_type})...")
                                                loaded = WhisperModel(model_size, device="cuda", compute_type=c_type)
                                                break
                                            except Exception as ce:
                                                logger.debug(f"[STT] CUDA {c_type} load failed ({ce}), trying next compute type...")
                                except Exception:
                                    pass
                                if loaded is None:
                                    try:
                                        logger.info(f"[STT] Loading faster-whisper {model_size} on CPU (int8)...")
                                        loaded = WhisperModel(model_size, device="cpu", compute_type="int8")
                                    except Exception as ae:
                                        logger.warning(f"[STT] faster-whisper CPU int8 load failed ({ae}), falling back to default...")
                                        loaded = WhisperModel(model_size, device="cpu", compute_type="default")
                                fw_model = loaded
                                self._faster_whisper_models[model_size] = fw_model

                            print(f"[STT] Transcribing with faster-whisper {model_size}...")
                            flush_stdout()
                            logger.info(f"[STT] Transcribing with faster-whisper {model_size}...")
                            transcribe_kwargs = {
                                "beam_size": 1,
                                "temperature": 0.0,
                                "condition_on_previous_text": False,
                                "no_speech_threshold": 0.6,
                            }
                            # Language is NEVER forced (Dec 27 deep
                            # audit): a filename containing "en" or a
                            # hint mentioning English used to pin
                            # language="en", which garbles any other
                            # language's speech. Whisper auto-detects
                            # the language from the audio itself; a
                            # filename hint may inform a human reader,
                            # but it must not force the decoder.

                            segments, _ = fw_model.transcribe(target_audio_path, **transcribe_kwargs)
                            lines = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
                            joined = " ".join(lines).strip()
                            if joined:
                                transcript_text = joined
                                engine_name = f"Faster-Whisper {model_size} (Local)"
                                last_whisper_error = None
                                return True
                            else:
                                last_whisper_error = None
                                if not engine_name:
                                    engine_name = f"Faster-Whisper {model_size} (Local)"
                                logger.debug(f"faster-whisper model '{model_size}' returned empty text, trying next fallback...")
                        except Exception as fme:
                            last_whisper_error = f"faster-whisper ({model_size}): {fme}"
                            logger.warning(f"[STT] faster-whisper model '{model_size}' failed: {fme}")
                            continue
                except Exception as fwe:
                    if not last_whisper_error:
                        last_whisper_error = f"faster-whisper unavailable: {fwe}"
                    logger.debug(f"faster-whisper package unavailable: {fwe}")
                return False

            # Single STT engine: faster-whisper (the maintained Whisper
            # implementation). openai-whisper was removed: it is effectively
            # unmaintained and duplicated this engine.
            # Run it under the real timeout budget: the worker thread
            # is abandoned (never joined) when the deadline passes, so
            # a hung model load or decode can't hang the upload.
            stt_timed_out = False
            _stt_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            try:
                _stt_future = _stt_executor.submit(_try_faster_whisper)
                _stt_future.result(timeout=transcribe_timeout_sec)
            except concurrent.futures.TimeoutError:
                stt_timed_out = True
                attempted_stt = True
                last_whisper_error = (
                    f"transcription timed out after {transcribe_timeout_sec:.0f}s"
                )
            finally:
                _stt_executor.shutdown(wait=False)

            # Honest empty / failed transcription handling (no invented lyrics)
            NO_RELIABLE_SPEECH_MSG = (
                "No reliable speech or lyrics could be transcribed from this audio.\n"
                "Possible reasons: instrumental mix, heavy effects, unclear singing, silence, or encoding limits.\n"
                "Local STT is strongest on clear spoken language; song lyrics are best-effort."
            )

            transcription_failed = not transcript_text
            if not transcript_text:
                if stt_timed_out:
                    engine_name = "None (transcription timed out)"
                    transcript_text = (
                        f"Audio file '{filename}' was uploaded and registered.\n\n"
                        f"Notice: Transcription timed out after {transcribe_timeout_sec:.0f} seconds, "
                        f"so I couldn't finish listening to this file — and I haven't guessed at "
                        f"anything that was said in it."
                    )
                elif attempted_stt and not last_whisper_error:
                    engine_name = f"{engine_name or 'Local Whisper STT'} – no reliable speech detected"
                    transcript_text = NO_RELIABLE_SPEECH_MSG
                else:
                    diag = f" (Details: {last_whisper_error})" if last_whisper_error else ""
                    engine_name = f"None (Whisper STT Unavailable{diag})"
                    transcript_text = (
                        f"Audio file '{filename}' was uploaded and registered.\n\n"
                        f"Notice: Whisper Speech-to-Text could not transcribe this file{diag}.\n\n"
                        f"The speech-to-text engine isn't available in this copy of LUMIN right now, so I couldn't "
                        f"make out what was said — and I haven't guessed at any of it."
                    )

            print(f"[STT] Completed speech-to-text transcription for '{filename}' ({engine_name}).")
            flush_stdout()

            # Audio specs are stated ONLY when they were actually read
            # from the file (ffprobe stream data or the WAV header).
            # The old fallback printed "Standard" — an invented spec —
            # and a half-known pair printed as " Hz,  ch".
            spec_bits = []
            if sample_rate:
                spec_bits.append(f"{sample_rate} Hz")
            if channels:
                spec_bits.append(f"{channels} ch")
            specs_line = (
                f"- **Audio Specs**: {', '.join(spec_bits)}" if spec_bits
                else "- **Audio Specs**: Not read from this file"
            )

            output = [
                f"Audio Media Analysis: {filename}",
                f"- **Format**: {ext.upper()[1:] if ext else 'Audio'}" + (f" ({codec})" if codec else ""),
                f"- **Duration**: {duration_formatted}" + (f" ({duration_sec:.2f} seconds)" if duration_sec > 0 else ""),
                f"- **File Size**: {file_size / (1024*1024):.2f} MB" if file_size >= 1024*1024 else f"- **File Size**: {file_size / 1024:.1f} KB",
                specs_line,
                f"- **Transcription Engine**: {engine_name}",
                "",
                # The "Transcription" heading is a success claim
                # (Dec 27, 2026 re-audit F-N1): a failed or empty
                # transcription gets a status heading with its honest
                # reason underneath, never the success label.
                "### Audio Transcription Status:" if transcription_failed
                else "### Audio Transcription:",
                transcript_text,
                "",
                "### Audio Summary:",
                f"Audio file '{filename}' ({duration_formatted if duration_sec > 0 else f'{file_size/1024:.1f} KB'}) processed. Transcription status: {engine_name}."
            ]
            if duration_note:
                output.append(duration_note)

            full_content = "\n".join(output)
            summary = f"Audio Media ({filename}, {duration_formatted if duration_sec > 0 else f'{file_size/1024:.1f} KB'}, {engine_name})"
            return full_content, summary
        finally:
            if temp_normalized_wav and os.path.exists(temp_normalized_wav):
                try:
                    os.remove(temp_normalized_wav)
                except Exception:
                    pass

    def parse_excel(self, file_path: str, max_sample_rows: int = 50) -> Tuple[str, str]:
        """
        Parses Excel spreadsheets (.xlsx, .xls) extracting sheet names, column headers,
        row/column counts, and formatted sample data tables.
        Uses openpyxl with native ZIP/XML fallback for .xlsx and xlrd for .xls.
        """
        filename = os.path.basename(file_path)
        ext = os.path.splitext(filename)[1].lower()
        sheets_data = []

        def _col_letter_to_idx(coord: str) -> int:
            m = re.match(r'([A-Za-z]+)', coord)
            if not m:
                return 0
            idx = 0
            for ch in m.group(1).upper():
                idx = idx * 26 + (ord(ch) - ord('A') + 1)
            return max(0, idx - 1)

        # Method 1: Try openpyxl for .xlsx
        if ext == ".xlsx":
            try:
                import openpyxl
                wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
                for sheetname in wb.sheetnames:
                    ws = wb[sheetname]
                    rows_sample = []
                    total_rows = 0
                    total_cols = 0
                    for row in ws.iter_rows(values_only=True):
                        total_rows += 1
                        if total_rows <= max_sample_rows + 1:
                            row_vals = [str(c).strip() if c is not None else "" for c in row]
                            while row_vals and row_vals[-1] == "":
                                row_vals.pop()
                            total_cols = max(total_cols, len(row_vals))
                            rows_sample.append(row_vals)
                    sheets_data.append({
                        "name": sheetname,
                        "total_rows": max(total_rows, ws.max_row or 0),
                        "total_cols": max(total_cols, ws.max_column or 0),
                        "rows": rows_sample
                    })
                wb.close()
            except Exception:
                sheets_data = []

            # Method 2: Native ZIP / XML Parser fallback for .xlsx (no external dependencies required)
            if not sheets_data:
                try:
                    with zipfile.ZipFile(file_path, "r") as z:
                        # 1. Parse Shared Strings Table
                        shared_strings = []
                        if "xl/sharedStrings.xml" in z.namelist():
                            sst_tree = ET.fromstring(z.read("xl/sharedStrings.xml"))
                            for si in sst_tree.findall("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}si"):
                                text_nodes = si.findall(".//{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")
                                s_val = "".join(t.text or "" for t in text_nodes)
                                shared_strings.append(s_val)

                        # 2. Parse Workbook sheet names
                        sheet_names = []
                        if "xl/workbook.xml" in z.namelist():
                            wb_tree = ET.fromstring(z.read("xl/workbook.xml"))
                            sheets_elem = wb_tree.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheets")
                            if sheets_elem is not None:
                                for s_elem in sheets_elem.findall("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheet"):
                                    s_name = s_elem.attrib.get("name", "Sheet")
                                    sheet_names.append(s_name)

                        # 3. Parse individual worksheets
                        ws_files = sorted([n for n in z.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")])
                        for idx, ws_file in enumerate(ws_files):
                            sheet_name = sheet_names[idx] if idx < len(sheet_names) else f"Sheet{idx+1}"
                            ws_tree = ET.fromstring(z.read(ws_file))
                            sheet_data_elem = ws_tree.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheetData")
                            rows_sample = []
                            total_rows = 0
                            max_cols = 0

                            if sheet_data_elem is not None:
                                for row_elem in sheet_data_elem.findall("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row"):
                                    total_rows += 1
                                    if total_rows <= max_sample_rows + 1:
                                        row_dict = {}
                                        for c_elem in row_elem.findall("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}c"):
                                            r_coord = c_elem.attrib.get("r", "")
                                            c_idx = _col_letter_to_idx(r_coord)
                                            t_attr = c_elem.attrib.get("t", "")
                                            v_elem = c_elem.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}v")
                                            val = ""
                                            if v_elem is not None and v_elem.text is not None:
                                                raw_val = v_elem.text.strip()
                                                if t_attr == "s":
                                                    try:
                                                        s_idx = int(raw_val)
                                                        val = shared_strings[s_idx] if s_idx < len(shared_strings) else raw_val
                                                    except Exception:
                                                        val = raw_val
                                                elif t_attr == "b":
                                                    val = "TRUE" if raw_val == "1" else "FALSE"
                                                else:
                                                    val = raw_val
                                            elif t_attr == "inlineStr":
                                                is_elem = c_elem.find(".//{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")
                                                if is_elem is not None and is_elem.text:
                                                    val = is_elem.text.strip()
                                            row_dict[c_idx] = val

                                        if row_dict:
                                            max_row_col = max(row_dict.keys()) + 1
                                            row_vals = [row_dict.get(i, "") for i in range(max_row_col)]
                                        else:
                                            row_vals = []
                                        max_cols = max(max_cols, len(row_vals))
                                        rows_sample.append(row_vals)

                            sheets_data.append({
                                "name": sheet_name,
                                "total_rows": total_rows,
                                "total_cols": max_cols,
                                "rows": rows_sample
                            })
                except Exception as xml_err:
                    logger.warning(f"Native XML Excel extraction failed for {filename}: {xml_err}")

        # Method 3: Try xlrd for legacy .xls (including a real .xls that was
        # renamed to .xlsx — the OLE magic bytes give it away)
        xlrd_missing = False
        sniffed = self._sniff_file_kind(file_path)
        is_legacy_xls = ext == ".xls" or (ext == ".xlsx" and sniffed is not None and sniffed[0] == "ole")
        if is_legacy_xls:
            try:
                import xlrd
            except ImportError:
                xlrd = None
                xlrd_missing = True
            if xlrd is not None:
                try:
                    book = xlrd.open_workbook(file_path)
                    for sheetname in book.sheet_names():
                        sh = book.sheet_by_name(sheetname)
                        rows_sample = []
                        for rx in range(min(sh.nrows, max_sample_rows + 1)):
                            row_vals = [str(sh.cell_value(rx, cx)).strip() for cx in range(sh.ncols)]
                            while row_vals and row_vals[-1] == "":
                                row_vals.pop()
                            rows_sample.append(row_vals)
                        sheets_data.append({
                            "name": sheetname,
                            "total_rows": sh.nrows,
                            "total_cols": sh.ncols,
                            "rows": rows_sample
                        })
                except Exception:
                    pass

        if not sheets_data:
            if is_legacy_xls and xlrd_missing:
                # No conversion homework for the user: the .xls reader is a
                # LUMIN dependency (it's in requirements.txt) — if it's absent,
                # that's on this install, not on the person uploading.
                return (
                    f"Excel Spreadsheet: {filename}\nNotice: This is an old-format Excel file (.xls), and the reader "
                    f"for old Excel files isn't installed in this copy of LUMIN yet, so I couldn't open it. "
                    f"I haven't read anything inside it.",
                    f"Excel Spreadsheet ({filename})"
                )
            return (
                f"Excel Spreadsheet: {filename}\nNotice: Spreadsheet contents could not be extracted from this file, "
                f"so I haven't read anything inside it.",
                f"Excel Spreadsheet ({filename})"
            )

        output = [
            f"Excel Spreadsheet: {filename}",
            f"Total Sheets: {len(sheets_data)} ({', '.join(s['name'] for s in sheets_data)})\n"
        ]

        for s_idx, sheet in enumerate(sheets_data, 1):
            s_name = sheet["name"]
            tot_rows = sheet.get("total_rows", len(sheet["rows"]))
            tot_cols = sheet.get("total_cols", 0)
            rows = sheet.get("rows", [])

            output.append(f"--- Sheet {s_idx}: '{s_name}' ({tot_rows} rows, {tot_cols} columns) ---")

            if not rows:
                output.append("(Sheet is empty)\n")
                continue

            headers = rows[0] if rows else []
            clean_headers = [h if h else f"Col_{i+1}" for i, h in enumerate(headers)]
            output.append(f"Columns: {', '.join(clean_headers)}")

            output.append("\n[Data Table Sample]:")
            col_count = max(len(clean_headers), max((len(r) for r in rows), default=0))
            if col_count > 0:
                header_line = "| " + " | ".join(clean_headers + [""] * (col_count - len(clean_headers))) + " |"
                sep_line = "| " + " | ".join(["---"] * col_count) + " |"
                output.append(header_line)
                output.append(sep_line)

                for r_idx, r_data in enumerate(rows[1:], 1):
                    padded = [str(x) for x in r_data] + [""] * (col_count - len(r_data))
                    output.append("| " + " | ".join(padded) + " |")

                if tot_rows > len(rows):
                    output.append(f"(Showing first {len(rows)-1} of {tot_rows} total rows)")

            output.append("")

        full_content = "\n".join(output)
        total_all_rows = sum(s.get("total_rows", 0) for s in sheets_data)
        summary = f"Excel Spreadsheet ({len(sheets_data)} sheets, {total_all_rows} total rows)"
        return full_content, summary

    def parse_pptx(self, file_path: str, max_slides: int = 50) -> Tuple[str, str]:
        """
        Parses PowerPoint presentations (.pptx, .ppt) extracting slide numbers, titles,
        and body text / bullet points for each slide.
        Uses python-pptx with native Zip/XML fallback for .pptx.
        """
        filename = os.path.basename(file_path)
        ext = os.path.splitext(filename)[1].lower()
        slides_data = []
        total_slides = 0

        # Legacy .ppt honesty: a real pre-2007 PowerPoint file is an OLE
        # compound document. python-pptx can never read it (it only reads
        # .pptx), so don't suggest installing it — give the plain admission.
        sniffed = self._sniff_file_kind(file_path)
        if sniffed and sniffed[0] == "ole":
            return (
                f"PowerPoint Presentation: {filename}\n"
                f"This file is in the old pre-2007 PowerPoint format (.ppt). I can't read that format yet, "
                f"so I haven't read anything inside it — the file itself isn't corrupted, it's just the older format.",
                f"PowerPoint Presentation ({filename}, legacy .ppt format)"
            )

        # Method 1: Try python-pptx if installed
        if ext == ".pptx":
            try:
                import pptx
                prs = pptx.Presentation(file_path)
                total_slides = len(prs.slides)
                for idx, slide in enumerate(prs.slides):
                    if idx >= max_slides:
                        break
                    title = ""
                    if slide.shapes.title and hasattr(slide.shapes.title, "text"):
                        title = slide.shapes.title.text.strip()

                    body_lines = []
                    for shape in slide.shapes:
                        if slide.shapes.title and shape == slide.shapes.title:
                            continue
                        if hasattr(shape, "has_table") and shape.has_table:
                            table_rows = []
                            for row in shape.table.rows:
                                row_cells = [cell.text.strip() for cell in row.cells]
                                if any(row_cells):
                                    table_rows.append("| " + " | ".join(row_cells) + " |")
                            if table_rows:
                                body_lines.append("\n".join(table_rows))
                        elif hasattr(shape, "text") and shape.text.strip():
                            body_lines.append(shape.text.strip())

                    notes_text = ""
                    try:
                        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                            notes = slide.notes_slide.notes_text_frame.text.strip()
                            if notes:
                                notes_text = notes
                    except Exception:
                        pass

                    slides_data.append({
                        "number": idx + 1,
                        "title": title,
                        "content": body_lines,
                        "notes": notes_text
                    })
            except Exception as pptx_err:
                logger.warning(f"python-pptx extraction failed for {filename}: {pptx_err}")
                slides_data = []

        # Method 2: Native Zip / XML Parser fallback for .pptx (no external dependencies required)
        if not slides_data and ext == ".pptx":
            try:
                with zipfile.ZipFile(file_path, "r") as z:
                    slide_files = sorted(
                        [n for n in z.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")],
                        key=lambda x: int(re.search(r'\d+', x).group()) if re.search(r'\d+', x) else 0
                    )
                    total_slides = len(slide_files)
                    for idx, sfile in enumerate(slide_files[:max_slides]):
                        xml_data = z.read(sfile)
                        tree = ET.fromstring(xml_data)
                        title = ""
                        body_lines = []

                        # Shapes text extraction
                        for sp in tree.findall(".//{http://schemas.openxmlformats.org/presentationml/2006/main}sp"):
                            is_title = False
                            ph = sp.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}ph")
                            if ph is not None and ph.attrib.get("type") in ("title", "ctrTitle"):
                                is_title = True

                            p_texts = []
                            for p in sp.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}p"):
                                text_runs = [t.text for t in p.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}t") if t.text]
                                if text_runs:
                                    p_texts.append("".join(text_runs).strip())

                            if is_title and p_texts:
                                title = " ".join(p_texts)
                            elif p_texts:
                                body_lines.extend(p_texts)

                        # Tables extraction
                        for tbl in tree.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}tbl"):
                            for tr in tbl.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}tr"):
                                row_cells = []
                                for tc in tr.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}tc"):
                                    c_texts = [t.text for t in tc.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}t") if t.text]
                                    row_cells.append("".join(c_texts).strip())
                                if any(row_cells):
                                    body_lines.append("| " + " | ".join(row_cells) + " |")

                        # Slide notes extraction
                        notes_text = ""
                        notes_file = f"ppt/notesSlides/notesSlide{idx+1}.xml"
                        if notes_file in z.namelist():
                            try:
                                n_tree = ET.fromstring(z.read(notes_file))
                                n_texts = [t.text for t in n_tree.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}t") if t.text]
                                if n_texts:
                                    notes_text = " ".join(n_texts).strip()
                            except Exception:
                                pass

                        slides_data.append({
                            "number": idx + 1,
                            "title": title,
                            "content": body_lines,
                            "notes": notes_text
                        })
            except Exception as xml_err:
                logger.warning(f"Native XML PowerPoint extraction failed for {filename}: {xml_err}")

        if not slides_data:
            return (
                f"PowerPoint Presentation: {filename}\nNotice: Presentation slides could not be extracted from this file, "
                f"so I haven't read anything inside it.",
                f"PowerPoint Presentation ({filename})"
            )

        output = [
            f"PowerPoint Presentation: {filename}",
            f"Total Slides: {total_slides}\n"
        ]

        for s in slides_data:
            s_num = s["number"]
            s_title = s["title"] or "(Untitled Slide)"
            output.append(f"--- Slide {s_num}: {s_title} ---")
            if s["title"] and s["title"] != "(Untitled Slide)":
                output.append(f"Title: {s['title']}")

            if s["content"]:
                output.append("Content:")
                for item in s["content"]:
                    for line in item.split("\n"):
                        if line.strip():
                            if line.strip().startswith("|") or line.strip().startswith("-") or line.strip().startswith("•"):
                                output.append(f"  {line.strip()}")
                            else:
                                output.append(f"  • {line.strip()}")
            else:
                output.append("Content: (No text body)")

            if s.get("notes"):
                output.append(f"Notes: {s['notes']}")
            output.append("")

        if total_slides > len(slides_data):
            output.append(f"(Showing first {len(slides_data)} of {total_slides} total slides)")

        full_content = "\n".join(output)
        summary = f"PowerPoint Presentation ({total_slides} slides)"
        return full_content, summary

    def parse_generic_file(self, file_path: str, mime_type: str = "") -> str:
        """Fallback parser for other structured formats (CSV, XLSX, JSON, etc.)."""
        ext = os.path.splitext(file_path)[1].lower()
        if ext in (".csv", ".json", ".xml", ".html", ".css", ".js", ".ts", ".py", ".md", ".sh", ".sql"):
            return self.parse_txt(file_path)
        
        size = os.path.getsize(file_path)
        # Honesty floor (Dec 27, 2026): a file type with no real parser
        # gets a plain admission, never a placeholder that downstream
        # code (or the model) can mistake for read content. This is the
        # generic rule for every type the pipeline cannot actually read.
        return (
            f"File: {os.path.basename(file_path)} ({ext.upper()[1:] if ext else 'Data'}, {size} bytes)\n"
            f"I can't read this kind of file yet — it's saved with your uploads, "
            f"but I haven't read anything inside it, so I can't tell you what's in it."
        )

    # ── Content Sniffing (magic bytes) ─────────────────────────────────────
    # The extension is only a claim; the bytes are the truth. process_file
    # sniffs every upload and, when the content disagrees with the name,
    # routes by CONTENT and says so plainly in the result.

    _OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

    # ISO-BMFF (ftyp) brand families. The bare presence of "ftyp" only
    # says "MP4-family container" — the BRANDS say what kind of media
    # it actually is. Routing every ftyp file to the video parser is
    # how .m4a/.m4b audiobooks and HEIC/AVIF photos got misread as
    # videos (Critical 12).
    _FTYP_AUDIO_BRANDS = {b"M4A ", b"M4B ", b"M4P ", b"F4A ", b"F4B "}
    _FTYP_IMAGE_BRANDS = {b"heic", b"heix", b"hevc", b"mif1", b"msf1", b"avif", b"avis"}
    _FTYP_VIDEO_BRANDS = {
        b"isom", b"iso2", b"iso3", b"iso4", b"iso5", b"iso6",
        b"mp41", b"mp42", b"mp4v", b"avc1", b"M4V ", b"qt  ", b"dash",
        b"F4V ", b"F4P ", b"3gp4", b"3gp5", b"3gp6", b"3g2a", b"mjp2",
    }

    @staticmethod
    def _ftyp_family(brand: bytes) -> Optional[str]:
        if brand in UploadPipeline._FTYP_AUDIO_BRANDS:
            return "audio"
        if brand in UploadPipeline._FTYP_IMAGE_BRANDS:
            return "image"
        if brand in UploadPipeline._FTYP_VIDEO_BRANDS:
            return "video"
        return None

    @staticmethod
    def _sniff_ftyp(head: bytes) -> Tuple[str, str]:
        """Routes an ISO-BMFF file by its FULL ftyp box: the major
        brand first, then the compatible-brands list. Audio brands
        (M4A /M4B ) → audio; HEIC/HEIF and AVIF brands → image;
        MP4/MOV brands → video. An unknown brand set keeps the
        historical video default."""
        brands = []
        if len(head) >= 12:
            brands.append(head[8:12])
        # Compatible brands follow the major brand + minor version,
        # bounded by the declared box size when it is sane.
        box_size = struct.unpack(">I", head[0:4])[0] if len(head) >= 4 else 0
        end = box_size if 16 <= box_size <= len(head) else min(len(head), 64)
        for off in range(16, max(16, end) - 3, 4):
            brands.append(head[off:off + 4])

        def _result(family: str, brand: bytes) -> Tuple[str, str]:
            if family == "audio":
                return "audio", "M4A/M4B audio file"
            if family == "image":
                if brand in (b"avif", b"avis"):
                    return "image", "AVIF image"
                return "image", "HEIC/HEIF image"
            return "video", "MP4 video"

        if brands:
            major_family = UploadPipeline._ftyp_family(brands[0])
            if major_family:
                return _result(major_family, brands[0])
            compat_families = {
                UploadPipeline._ftyp_family(b) for b in brands[1:]
            } - {None}
            if len(compat_families) == 1:
                family = compat_families.pop()
                brand = next(
                    b for b in brands[1:]
                    if UploadPipeline._ftyp_family(b) == family
                )
                return _result(family, brand)
        return "video", "MP4 video"

    @staticmethod
    def _sniff_bytes(head: bytes) -> Optional[Tuple[str, str]]:
        """Identifies a file kind from its leading bytes.

        Returns (kind, plain_label) or None when nothing is recognized.
        kind is one of: image, pdf, zip, gzip, video, audio, ole, 7z, rar.
        """
        if not head:
            return None
        if head.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image", "PNG image"
        if head.startswith(b"\xff\xd8\xff"):
            return "image", "JPEG image"
        if head[:6] in (b"GIF87a", b"GIF89a"):
            return "image", "GIF image"
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            return "image", "WebP image"
        if head.startswith(b"BM"):
            return "image", "BMP image"
        if head[:4] in (b"II*\x00", b"MM\x00*"):
            return "image", "TIFF image"
        if head.startswith(b"%PDF"):
            return "pdf", "PDF document"
        if head[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"):
            return "zip", "ZIP file"
        if head[:2] == b"\x1f\x8b":
            return "gzip", "gzip file"
        if head.startswith(b"7z\xbc\xaf\x27\x1c"):
            return "7z", "7-Zip archive"
        if head.startswith(b"Rar!\x1a\x07"):
            return "rar", "RAR archive"
        if len(head) >= 8 and head[4:8] == b"ftyp":
            return UploadPipeline._sniff_ftyp(head)
        if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
            return "audio", "WAV audio file"
        if head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
            return "audio", "MP3 audio file"
        if head.startswith(b"fLaC"):
            return "audio", "FLAC audio file"
        if head.startswith(b"OggS"):
            return "audio", "OGG audio file"
        if head.startswith(UploadPipeline._OLE_MAGIC):
            return "ole", "old pre-2007 Office document"
        return None

    def _sniff_file_kind(self, file_path: str) -> Optional[Tuple[str, str]]:
        """Sniffs the on-disk file at file_path; see _sniff_bytes."""
        try:
            with open(file_path, "rb") as f:
                head = f.read(512)
        except Exception:
            return None
        return self._sniff_bytes(head)

    @staticmethod
    def _ooxml_kind_for_zip(file_path: str) -> Optional[Tuple[str, str, str]]:
        """If a ZIP container is really an OOXML Office document, returns
        (route_kind, plain_label, kind_phrase) for it; otherwise None.
        A .docx renamed to .doc (or .pdf, or anything else) is still a
        Word document — its parts give it away."""
        try:
            with zipfile.ZipFile(file_path) as z:
                names = set(z.namelist())
        except Exception:
            return None
        if "word/document.xml" in names:
            return "docx", "Word document (.docx)", "a Word document"
        if "xl/workbook.xml" in names:
            return "excel", "Excel spreadsheet (.xlsx)", "a spreadsheet"
        if "ppt/presentation.xml" in names:
            return "pptx", "PowerPoint presentation (.pptx)", "a presentation"
        return None

    @staticmethod
    def _extension_kind(ext: str) -> Optional[str]:
        """The content kind an extension CLAIMS to be (for mismatch checks).

        OOXML formats (.docx/.xlsx/.pptx) are ZIP containers, so they map
        to "zip"; legacy Office formats map to "ole". Returns None for
        extensions with no sniffable claim (plain text, .tar, .rar, ...).
        """
        if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".tif", ".heic", ".heif", ".avif"):
            return "image"
        if ext in (".mp4", ".webm", ".mkv", ".avi", ".mov", ".flv", ".wmv"):
            return "video"
        if ext in UploadPipeline.AUDIO_EXTENSIONS:
            return "audio"
        if ext == ".pdf":
            return "pdf"
        if ext in (".docx", ".xlsx", ".pptx"):
            return "zip"
        if ext in (".doc", ".xls", ".ppt"):
            return "ole"
        if ext == ".zip":
            return "zip"
        if ext == ".gz":
            return "gzip"
        if ext == ".7z":
            return "7z"
        if ext == ".rar":
            return "rar"
        return None

    # ── Master Upload Pipeline Operations ───────────────────────────────────

    def process_file(
        self,
        file_path: str,
        original_name: Optional[str] = None,
        mime_type: Optional[str] = None,
        file_type: Optional[str] = None,
        query_context: Optional[str] = None
    ) -> UploadMetadata:
        """
        Executes full upload pipeline for a file:
        Validation -> Metadata Registration -> Parsing -> Storage.
        Handles memory-aware chunking, corrupted files, unsupported formats, and nested archives.
        """
        resolved_path = os.path.abspath(file_path)
        file_name = original_name or os.path.basename(resolved_path)
        safe_name = self.sanitize_filename(file_name)

        # Ensure file is sandboxed in workspace_dir (uploads/)
        workspace_abs = os.path.abspath(self.workspace_dir)
        os.makedirs(workspace_abs, exist_ok=True)
        if not resolved_path.startswith(workspace_abs) and os.path.exists(resolved_path):
            dest_path = os.path.join(workspace_abs, safe_name)
            if os.path.exists(dest_path) and os.path.abspath(dest_path) != resolved_path:
                stem, ext_part = os.path.splitext(safe_name)
                content_hash = self.compute_file_hash(resolved_path)[:6] or f"{int(time.time()*1000)}"
                unique_name = f"{stem}_{content_hash}{ext_part}"
                dest_path = os.path.join(workspace_abs, unique_name)
                if os.path.exists(dest_path) and os.path.abspath(dest_path) != resolved_path:
                    unique_name = f"{stem}_{content_hash}_{time.time_ns()}{ext_part}"
                    dest_path = os.path.join(workspace_abs, unique_name)

            try:
                shutil.copy2(resolved_path, dest_path)
                resolved_path = dest_path
            except Exception as cp_err:
                logger.warning(f"Could not copy file into upload workspace: {cp_err}")
        elif resolved_path in self.metadata_store and os.path.exists(resolved_path):
            # If resolved_path was already processed in metadata_store, create a distinct file copy to preserve both records
            stem, ext_part = os.path.splitext(safe_name)
            content_hash = self.compute_file_hash(resolved_path)[:6] or f"{int(time.time()*1000)}"
            unique_name = f"{stem}_{content_hash}_{time.time_ns()}{ext_part}"
            dest_path = os.path.join(workspace_abs, unique_name)
            try:
                shutil.copy2(resolved_path, dest_path)
                resolved_path = dest_path
            except Exception as cp_err:
                logger.warning(f"Could not create distinct copy for duplicate file: {cp_err}")
        
        file_size = os.path.getsize(resolved_path) if os.path.exists(resolved_path) else 0
        ext = os.path.splitext(safe_name)[1].lower()

        # Generate upload ID
        upload_id = f"up_{int(time.time())}_{hashlib.md5(file_name.encode()).hexdigest()[:6]}"
        file_hash = self.compute_file_hash(resolved_path) if os.path.exists(resolved_path) else ""

        # Auto-detect file type
        if not file_type or file_type in ("file", "unknown", "data", "binary", "application/octet-stream"):
            if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".tif", ".heic", ".heif", ".avif", ".svg"):
                file_type = "image"
            elif ext in (".mp4", ".webm", ".mkv", ".avi", ".mov", ".flv", ".wmv"):
                file_type = "video"
            elif ext in self.AUDIO_EXTENSIONS:
                file_type = "audio"
            elif ext == ".pdf":
                file_type = "pdf"
            elif ext in (".docx", ".doc"):
                file_type = "docx"
            elif ext in (".xlsx", ".xls"):
                file_type = "excel"
            elif ext in (".pptx", ".ppt"):
                file_type = "presentation"
            elif ext in (".txt", ".md", ".json", ".csv", ".py", ".js", ".ts", ".html", ".css", ".sql", ".log", ".yaml", ".yml"):
                file_type = "text"
            else:
                file_type = "file"
        elif ext in self.AUDIO_EXTENSIONS:
            file_type = "audio"

        # 0. A directory is never a readable upload (deep audit,
        # Dec 27, 2026): the pipeline once registered its own
        # pdf_renders cache folder as an "upload", and the agent's
        # summarize path then treated it as a document. Refuse
        # folders plainly, and never register them.
        if os.path.isdir(resolved_path):
            dir_err = f"'{file_name}' is a folder, not a file — I can't read a folder as a document."
            return UploadMetadata(
                upload_id=upload_id,
                original_name=file_name,
                safe_name=safe_name,
                file_path=resolved_path,
                file_size=file_size,
                mime_type=mime_type or "application/octet-stream",
                file_type=file_type,
                upload_time=datetime.datetime.now().isoformat(),
                file_hash=file_hash,
                permission_valid=False,
                status="error",
                error=dir_err,
                parsed_content=f"Upload Error (ERROR): {dir_err}",
                parsed_summary=f"File Error: {dir_err}"
            )

        # 1. Validation Phase
        is_valid, perm_err = self.validate_permissions(resolved_path, file_name, file_size)
        if not is_valid:
            status_tag = "rejected" if "Unsupported Format" in (perm_err or "") else ("quarantined" if "Security Block" in (perm_err or "") or "Violation" in (perm_err or "") else "error")
            meta = UploadMetadata(
                upload_id=upload_id,
                original_name=file_name,
                safe_name=safe_name,
                file_path=resolved_path,
                file_size=file_size,
                mime_type=mime_type or "application/octet-stream",
                file_type=file_type,
                upload_time=datetime.datetime.now().isoformat(),
                file_hash=file_hash,
                permission_valid=False,
                status=status_tag,
                error=perm_err,
                parsed_content=f"Upload Error ({status_tag.upper()}): {perm_err}",
                parsed_summary=f"File {status_tag.capitalize()}: {perm_err}"
            )
            self.metadata_store[resolved_path] = meta
            self._save_registry()
            return meta

        # 2. Parsing Phase
        parsed_text = ""
        parsed_summary = ""
        status = "parsed"
        error_msg = None
        PARSED_CONTENT_MAX_CHARS = 25000

        # Content sniffing: if the magic bytes disagree with the extension,
        # route by CONTENT and say so plainly in the result. The extension
        # is only a claim — a PNG named ".pdf" is a picture, not a document.
        route_kind: Optional[str] = None
        mismatch_note = ""
        sniffed = self._sniff_file_kind(resolved_path) if os.path.exists(resolved_path) else None
        if sniffed:
            sniffed_kind, sniffed_label = sniffed
            claimed_kind = self._extension_kind(ext)
            if claimed_kind and sniffed_kind != claimed_kind:
                route_kind = sniffed_kind
                display_label = sniffed_label
                kind_phrase = {
                    "image": "an image",
                    "pdf": "a PDF document",
                    "zip": "an archive",
                    "gzip": "an archive",
                    "7z": "an archive",
                    "rar": "an archive",
                    "video": "a video file",
                    "audio": "an audio file",
                    "ole": "an old Office document",
                }.get(sniffed_kind, "a different kind of file")
                if sniffed_kind == "zip":
                    # The container might be an Office document in disguise
                    # (e.g. a real .docx renamed to .doc) — read it as the
                    # document it is, not as an archive of XML parts.
                    ooxml = self._ooxml_kind_for_zip(resolved_path)
                    if ooxml:
                        route_kind, display_label, kind_phrase = ooxml
                mismatch_note = (
                    f"[File Type Note]: This is actually a {display_label}, "
                    f"even though it's named '{ext}' — I read it as {kind_phrase}."
                )

        try:
            # A verified content/extension mismatch routes FIRST, purely by
            # the sniffed kind — the extension-derived file_type must not
            # outrank the actual bytes.
            if route_kind == "image":
                parsed_text, parsed_summary = self.parse_image(resolved_path)
            elif route_kind == "video":
                parsed_text, parsed_summary = self.parse_video(resolved_path, query_hint=query_context)
            elif route_kind == "audio":
                parsed_text, parsed_summary = self.parse_audio(resolved_path)
            elif route_kind in ("zip", "gzip"):
                parsed_text, parsed_summary, status = self.parse_archive(
                    resolved_path, force_archive_ext=".zip" if route_kind == "zip" else ".gz")
            elif route_kind == "7z":
                parsed_text, parsed_summary, status = self.parse_archive(
                    resolved_path, force_archive_ext=".7z")
            elif route_kind == "rar":
                parsed_text, parsed_summary, status = self.parse_archive(
                    resolved_path, force_archive_ext=".rar")
            elif route_kind == "pdf":
                parsed_text = self.parse_pdf(resolved_path)
                parsed_summary = f"PDF Document ({file_size / (1024*1024):.1f} MB)"
            elif route_kind == "docx":
                parsed_text = self.parse_docx(resolved_path)
                parsed_summary = f"Word Document ({file_size / 1024:.1f} KB)"
            elif route_kind == "excel":
                parsed_text, parsed_summary = self.parse_excel(resolved_path)
            elif route_kind == "pptx":
                parsed_text, parsed_summary = self.parse_pptx(resolved_path)
            elif route_kind == "ole":
                # Content is a legacy OLE Office file wearing an OOXML name:
                # hand it to the family parser the NAME claims, which gives
                # the plain legacy-format admission (or, for spreadsheets,
                # the legacy reader) instead of a "corrupted" mislabel.
                if ext == ".pptx":
                    parsed_text, parsed_summary = self.parse_pptx(resolved_path)
                elif ext == ".xlsx":
                    parsed_text, parsed_summary = self.parse_excel(resolved_path)
                else:
                    parsed_text = self.parse_docx(resolved_path)
                    parsed_summary = f"Word Document ({file_size / 1024:.1f} KB)"
            elif ext == ".svg":
                # SVG is XML text wearing an image name: read it as the
                # text it is (honest) rather than handing markup bytes
                # to a vision model that takes raster images.
                parsed_text = self.parse_txt(resolved_path)
                parsed_summary = f"SVG Image ({len(parsed_text)} chars of XML text, {file_size / 1024:.1f} KB)"
            elif file_type == "image":
                parsed_text, parsed_summary = self.parse_image(resolved_path)
            elif ext in (".mp4", ".webm", ".mkv", ".avi", ".mov", ".flv", ".wmv") or file_type == "video":
                parsed_text, parsed_summary = self.parse_video(resolved_path, query_hint=query_context)
            elif ext in self.AUDIO_EXTENSIONS or file_type == "audio":
                parsed_text, parsed_summary = self.parse_audio(resolved_path)
            elif ext in (".zip", ".tar", ".gz", ".tgz", ".rar", ".7z"):
                parsed_text, parsed_summary, status = self.parse_archive(resolved_path)
            elif ext == ".pdf" or file_type == "pdf":
                parsed_text = self.parse_pdf(resolved_path)
                parsed_summary = f"PDF Document ({file_size / (1024*1024):.1f} MB)"
            elif ext in (".docx", ".doc") or file_type == "docx":
                parsed_text = self.parse_docx(resolved_path)
                parsed_summary = f"Word Document ({file_size / 1024:.1f} KB)"
            elif ext in (".xlsx", ".xls") or file_type == "excel":
                parsed_text, parsed_summary = self.parse_excel(resolved_path)
            elif ext in (".pptx", ".ppt") or file_type in ("pptx", "presentation"):
                parsed_text, parsed_summary = self.parse_pptx(resolved_path)
            elif file_type == "text" or ext in (".txt", ".md", ".json", ".csv", ".py", ".js", ".ts", ".html", ".css", ".sql", ".sh", ".log", ".yaml", ".yml"):
                parsed_text = self.parse_txt(resolved_path)
                parsed_summary = f"Text File ({len(parsed_text)} chars, {file_size / 1024:.1f} KB)"
            else:
                parsed_text = self.parse_generic_file(resolved_path, mime_type or "")
                parsed_summary = f"File ({ext.upper()[1:] if ext else 'Data'}, {file_size / 1024:.1f} KB)"

            if mismatch_note and parsed_text:
                parsed_text = mismatch_note + "\n\n" + parsed_text

            # Memory & Size-Aware Chunking / Progressive Summarization
            is_media = file_type in ("audio", "video") or ext in self.MEDIA_EXTENSIONS or ext in self.AUDIO_EXTENSIONS
            max_chars_threshold = 250000 if is_media else PARSED_CONTENT_MAX_CHARS
            if status == "parsed" and len(parsed_text) > max_chars_threshold:
                status = "partial"
                total_chars = len(parsed_text)
                pct = int((max_chars_threshold / float(total_chars)) * 100)
                
                # Structural Map generation for context
                struct_map = self.generate_structural_map(resolved_path, content=parsed_text)
                
                head_chunk = parsed_text[:150000 if is_media else 15000]
                tail_chunk = parsed_text[-50000 if is_media else -5000:]
                
                parsed_text = (
                    f"[PARTIAL PARSE NOTICE: File size exceeds memory budget ({total_chars} chars). "
                    f"Parsed first {max_chars_threshold} characters (~{pct}% of file). "
                    f"Progressive chunking applied.]\n\n"
                    f"{struct_map}\n\n"
                    f"=== HEAD EXTRACT (0-{len(head_chunk)} CHARS) ===\n{head_chunk}\n\n"
                    f"=== TAIL EXTRACT (LAST {len(tail_chunk)} CHARS) ===\n{tail_chunk}"
                )
                parsed_summary = f"[PARTIAL PARSE]: Parsed {pct}% of file ({total_chars} total chars). Progressive chunking applied."

        except Exception as parse_ex:
            err_str = str(parse_ex)
            if "Corrupted" in err_str:
                status = "corrupted"
            elif "Quarantined" in err_str:
                status = "quarantined"
            elif "Unsupported" in err_str:
                status = "rejected"
            else:
                status = "error"

            error_msg = f"Parsing Error ({status.upper()}): {err_str}"
            parsed_text = f"Error parsing file '{file_name}': {err_str}"
            parsed_summary = f"Parsing Failure ({status.capitalize()})"

        # 3. Metadata Registration
        meta = UploadMetadata(
            upload_id=upload_id,
            original_name=file_name,
            safe_name=safe_name,
            file_path=resolved_path,
            file_size=file_size,
            mime_type=mime_type or "application/octet-stream",
            file_type=file_type,
            upload_time=datetime.datetime.now().isoformat(),
            file_hash=file_hash,
            permission_valid=True,
            status=status,
            error=error_msg,
            parsed_content=parsed_text,
            parsed_summary=parsed_summary
        )

        self.metadata_store[resolved_path] = meta
        if parsed_text and status in ("parsed", "partial"):
            self.index_document_chunks(file_name, resolved_path, parsed_text)
        self._save_registry()
        logger.info(f"[Upload Pipeline] Successfully processed file '{file_name}' ({meta.human_size}). Status: {status}")
        return meta

    def process_batch(self, files_list: List[Dict[str, Any]]) -> List[UploadMetadata]:
        """Processes multiple uploaded files through the pipeline concurrently."""
        results = []
        for file_info in files_list:
            file_path = file_info.get("path") or file_info.get("file_path")
            if not file_path:
                continue
            orig_name = file_info.get("name") or file_info.get("original_name")
            mime_type = file_info.get("mimeType") or file_info.get("mime_type")
            file_type = file_info.get("type") or file_info.get("file_type")
            
            meta = self.process_file(file_path, original_name=orig_name, mime_type=mime_type, file_type=file_type)
            results.append(meta)
        return results

    def get_recent_uploads(self, limit: int = 5, distinct_by_content: bool = True) -> List[UploadMetadata]:
        """Returns the most recently uploaded/processed files in the workspace or metadata store."""
        records = list(self.metadata_store.values())
        if not records and os.path.exists(self.workspace_dir):
            files = glob.glob(os.path.join(self.workspace_dir, "*"))
            for f in sorted(files, key=os.path.getmtime, reverse=True):
                if os.path.basename(f).startswith("."):
                    continue
                abs_path = os.path.abspath(f)
                meta = self.process_file(abs_path)
                records.append(meta)

        valid_records = [r for r in records if os.path.exists(r.file_path)]
        valid_records.sort(key=lambda x: getattr(x, 'upload_time', ''), reverse=True)

        if distinct_by_content:
            distinct_records = []
            seen_identifiers = set()
            for r in valid_records:
                identifier = r.file_hash or r.file_path
                if identifier not in seen_identifiers:
                    distinct_records.append(r)
                    seen_identifiers.add(identifier)
            valid_records = distinct_records

        return valid_records[:limit]

    def index_document_chunks(self, file_name: str, file_path: str, content: str, chunk_size: int = 900, overlap: int = 150):
        """Splits document content into session chunks for retrieval across multi-turn queries."""
        if not content:
            return
        # Remove prior chunks for this file path
        self.session_chunks = [c for c in self.session_chunks if c.get("file_path") != file_path]
        
        # Split text into paragraphs / sections
        blocks = [b.strip() for b in re.split(r'\n{2,}', content) if b.strip()]
        current_chunk = ""
        chunk_idx = 0
        for block in blocks:
            if len(current_chunk) + len(block) > chunk_size and current_chunk:
                self.session_chunks.append({
                    "id": f"{file_name}_{chunk_idx}",
                    "file_name": file_name,
                    "file_path": file_path,
                    "content": current_chunk.strip(),
                    "terms": set(re.findall(r'\w+', current_chunk.lower()))
                })
                chunk_idx += 1
                # Retain overlap from end of current chunk
                current_chunk = current_chunk[-overlap:] + "\n" + block
            else:
                current_chunk = (current_chunk + "\n\n" + block).strip()

        if current_chunk:
            self.session_chunks.append({
                "id": f"{file_name}_{chunk_idx}",
                "file_name": file_name,
                "file_path": file_path,
                "content": current_chunk.strip(),
                "terms": set(re.findall(r'\w+', current_chunk.lower()))
            })

    def get_relevant_chunks_for_file(self, file_path: str, query: str = "", max_chars: int = 4000) -> str:
        """
        Retrieves relevant excerpts specifically for a given file path from session chunks
        or raw file content.
        """
        file_chunks = [c for c in self.session_chunks if c.get("file_path") == file_path or c.get("file_name") == os.path.basename(file_path)]
        if not file_chunks:
            if os.path.exists(file_path) and os.path.isfile(file_path):
                # Binary guard (Dec 27, 2026 re-audit F8): the raw
                # fallback used to read ANY file as text with
                # errors="replace", so a binary file (image, audio,
                # executable, archive…) became replacement-character
                # garbage indexed as if it were document text. Sniff
                # first: a binary kind — or NUL bytes in the head —
                # means there is no readable text here; say so
                # honestly instead of indexing noise.
                sniffed = None
                try:
                    sniffed = self._sniff_file_kind(file_path)
                except Exception:
                    sniffed = None
                is_binary = bool(sniffed and sniffed[0] not in ("text",))
                if not is_binary:
                    try:
                        with open(file_path, "rb") as bf:
                            is_binary = b"\x00" in bf.read(8192)
                    except Exception:
                        is_binary = False
                if is_binary:
                    return (
                        f"'{os.path.basename(file_path)}' is a binary "
                        f"file, not readable text, so there are no text "
                        f"excerpts to pull from it. Upload it through "
                        f"the normal file flow so it gets parsed "
                        f"properly first."
                    )
                try:
                    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                        raw_cnt = f.read()
                    self.index_document_chunks(os.path.basename(file_path), file_path, raw_cnt)
                    file_chunks = [c for c in self.session_chunks if c.get("file_path") == file_path or c.get("file_name") == os.path.basename(file_path)]
                except Exception:
                    pass
            if not file_chunks:
                if file_path in self.metadata_store and self.metadata_store[file_path].parsed_content:
                    cnt = self.metadata_store[file_path].parsed_content
                    return cnt[:max_chars]
                return ""

        query_terms = set(re.findall(r'\w+', query.lower())) if query else set()
        if not query_terms:
            selected = []
            cur_len = 0
            for c in file_chunks:
                if cur_len + len(c["content"]) > max_chars:
                    break
                selected.append(c["content"])
                cur_len += len(c["content"])
            return "\n\n---\n\n".join(selected)

        scored = []
        for c in file_chunks:
            c_text_low = c["content"].lower()
            matches = sum(1 for t in query_terms if t in c["terms"])
            freq = sum(c_text_low.count(t) for t in query_terms)
            score = (matches * 2.0) + (freq * 0.5)
            if score > 0:
                scored.append((score, c))

        scored.sort(key=lambda x: x[0], reverse=True)
        if not scored:
            scored = [(0.1, c) for c in file_chunks[:3]]

        selected = []
        cur_len = 0
        for _, c in scored:
            if cur_len + len(c["content"]) > max_chars:
                if not selected:
                    selected.append(c["content"][:max_chars])
                break
            selected.append(c["content"])
            cur_len += len(c["content"])

        return "\n\n---\n\n".join(selected)

    def get_relevant_chunks(self, target_or_query: str = "", query: str = "", max_chars: int = 4000) -> str:
        """
        Unified chunk retrieval method.
        Supports both signatures:
          - get_relevant_chunks(query: str, max_chars: int = 4000) -> session-wide search
          - get_relevant_chunks(file_path: str, query: str = "", max_chars: int = 4000) -> file-specific search
        """
        # If target_or_query matches a file path or registered file in session, dispatch to file-specific search
        if target_or_query and (os.path.exists(target_or_query) or os.path.isabs(target_or_query) or any(c.get("file_path") == target_or_query or c.get("file_name") == target_or_query for c in self.session_chunks)):
            return self.get_relevant_chunks_for_file(file_path=target_or_query, query=query, max_chars=max_chars)

        # Otherwise treat target_or_query as the search query
        search_q = target_or_query if target_or_query else query
        if not self.session_chunks:
            return ""

        query_terms = set(re.findall(r'\w+', search_q.lower()))
        if not query_terms:
            selected = []
            cur_len = 0
            for c in self.session_chunks:
                if cur_len + len(c["content"]) > max_chars:
                    break
                selected.append(f"[{c['file_name']}]:\n{c['content']}")
                cur_len += len(c["content"])
            return "\n\n---\n\n".join(selected)

        # Check if query specifically targets one document by filename or topic
        doc_scores = {}
        for c in self.session_chunks:
            fn = c["file_name"]
            c_text_low = c["content"].lower()
            fn_low = fn.lower()
            matches = sum(1 for t in query_terms if t in c["terms"])
            freq = sum(c_text_low.count(t) for t in query_terms)
            name_bonus = 10.0 if any(t in fn_low for t in query_terms) else 0.0
            chunk_score = (matches * 2.0) + (freq * 0.5) + name_bonus
            if chunk_score > 0:
                doc_scores[fn] = doc_scores.get(fn, 0.0) + chunk_score

        # Determine target file if one document is overwhelmingly more relevant
        scored = []
        is_comparison = any(w in search_q.lower() for w in ("compare", "comparison", "between", "both", "differ", "difference", "vs", "versus", "all"))
        dominant_doc = None
        if doc_scores and not is_comparison:
            sorted_docs = sorted(doc_scores.items(), key=lambda x: x[1], reverse=True)
            top_doc, top_score = sorted_docs[0]
            if len(sorted_docs) == 1 or (len(sorted_docs) > 1 and top_score > sorted_docs[1][1] * 1.3):
                dominant_doc = top_doc

        for c in self.session_chunks:
            if dominant_doc and c["file_name"] != dominant_doc:
                continue
            c_text_low = c["content"].lower()
            matches = sum(1 for t in query_terms if t in c["terms"])
            freq = sum(c_text_low.count(t) for t in query_terms)
            name_bonus = 5.0 if any(t in c["file_name"].lower() for t in query_terms) else 0.0
            score = (matches * 2.0) + (freq * 0.5) + name_bonus
            if score > 0:
                scored.append((score, c))

        scored.sort(key=lambda x: x[0], reverse=True)
        if not scored:
            fallback_chunks = [c for c in self.session_chunks if not dominant_doc or c["file_name"] == dominant_doc]
            scored = [(0.1, c) for c in fallback_chunks[:3]]

        selected_blocks = []
        total_len = 0
        for _, chunk in scored:
            snippet = f"--- [Excerpt from {chunk['file_name']}] ---\n{chunk['content']}"
            if total_len + len(snippet) > max_chars:
                break
            selected_blocks.append(snippet)
            total_len += len(snippet)

        if not selected_blocks:
            return ""

        return "### [SESSION DOCUMENT RELEVANT EXCERPTS]:\n" + "\n\n".join(selected_blocks) + "\n--- [END EXCERPTS] ---"

    def search_workspace(self, query: str = "", limit: int = 5) -> List[UploadMetadata]:
        """
        Searches all uploaded files in the managed workspace/session, sorted by query relevance.
        Accurately distinguishes specific files (by name, extension e.g. .rar vs .zip, ordinals
        e.g. 'first file', '2nd archive'), supports multi-file comparison ('both', 'all'),
        and preserves failed/corrupted files so errors can be reported without substitution.
        """
        records = list(self.metadata_store.values())
        if not records and os.path.exists(self.workspace_dir):
            files = glob.glob(os.path.join(self.workspace_dir, "*"))
            for f in sorted(files, key=os.path.getmtime, reverse=True):
                if os.path.basename(f).startswith("."):
                    continue
                abs_path = os.path.abspath(f)
                meta = self.process_file(abs_path)
                records.append(meta)

        valid_records = [r for r in records if os.path.exists(r.file_path) and (getattr(r, 'file_size', 0) > 0 or getattr(r, 'parsed_content', '') or getattr(r, 'error', ''))]
        if not valid_records:
            return []

        # Deduplicate by identifier
        distinct_records = []
        seen_ids = set()
        for r in valid_records:
            ident = r.file_hash or r.file_path
            if ident not in seen_ids:
                distinct_records.append(r)
                seen_ids.add(ident)
        valid_records = distinct_records

        # Sort chronological (oldest to newest) and reverse chronological (newest first)
        records_with_time = [r for r in valid_records if getattr(r, 'upload_time', None)]
        if records_with_time:
            chronological_records = sorted(records_with_time, key=lambda x: str(x.upload_time))
            newest_first_records = sorted(records_with_time, key=lambda x: str(x.upload_time), reverse=True)
        else:
            chronological_records = valid_records
            newest_first_records = valid_records

        low_query = (query or "").lower().strip()
        if not low_query:
            return newest_first_records[:limit]

        is_multi = any(w in low_query for w in ("both", "all", "compare", "comparison", "between", "difference", "differ", "each", "two", "2 archives", "2 files"))

        # Ordinal matching (e.g. "first file", "1st archive", "second file", "2nd archive", "last file")
        archive_exts = {".zip", ".rar", ".7z", ".tar", ".gz", ".tgz"}
        if "archive" in low_query:
            order_pool = [r for r in chronological_records if os.path.splitext(r.file_path)[1].lower() in archive_exts]
            rev_pool = [r for r in newest_first_records if os.path.splitext(r.file_path)[1].lower() in archive_exts]
        else:
            order_pool = chronological_records
            rev_pool = newest_first_records

        ordinal_target = None
        if any(p in low_query for p in ("first file", "1st file", "first archive", "1st archive", "the first", "initial file", "initial archive", "file 1")):
            if len(order_pool) >= 1:
                ordinal_target = order_pool[0]
        elif any(p in low_query for p in ("second file", "2nd file", "second archive", "2nd archive", "the second", "file 2")):
            if len(order_pool) >= 2:
                ordinal_target = order_pool[1]
        elif any(p in low_query for p in ("third file", "3rd file", "third archive", "3rd archive", "the third", "file 3")):
            if len(order_pool) >= 3:
                ordinal_target = order_pool[2]
        elif any(p in low_query for p in ("last file", "latest file", "most recent file", "newest file", "the last", "the latest", "the newest", "last archive", "latest archive")):
            if rev_pool:
                ordinal_target = rev_pool[0]

        # Extension / format specific matching
        ext_keywords = {
            ".rar": ["rar", ".rar"],
            ".zip": ["zip", ".zip"],
            ".7z": ["7z", ".7z", "sevenzip", "7-zip"],
            ".tar": ["tar", ".tar", "tarball"],
            ".gz": ["gz", ".gz", "gzip"],
            ".pdf": ["pdf", ".pdf"],
            ".docx": ["docx", ".docx", "word doc", "word document"],
            ".doc": [".doc"],
            ".xlsx": ["xlsx", ".xlsx", "excel", "spreadsheet", "sheet", "workbook"],
            ".xls": ["xls", ".xls", "excel", "spreadsheet", "sheet", "workbook"],
            ".pptx": ["pptx", "powerpoint", "slides", "slide deck"],
            ".csv": ["csv", ".csv"],
            ".json": ["json", ".json"],
            ".py": ["python", ".py", "script"],
            ".txt": ["txt", ".txt", "text document", "text file"]
        }

        target_exts = set()
        for ext, kws in ext_keywords.items():
            for kw in kws:
                # Word boundary check for short terms like rar, zip, 7z, pdf, doc
                if re.search(r'\b' + re.escape(kw) + r'\b', low_query) or (kw.startswith('.') and kw in low_query):
                    target_exts.add(ext)

        # If user explicitly asked for a specific format/extension and not a multi-comparison query
        if target_exts and not is_multi:
            ext_matches = [r for r in newest_first_records if os.path.splitext(r.file_path)[1].lower() in target_exts or any(kw in (r.original_name or "").lower() for ext in target_exts for kw in ext_keywords.get(ext, []))]
            if ext_matches:
                return [ext_matches[0]]

        if ordinal_target and not is_multi:
            return [ordinal_target]

        # Singular reference to "this archive" / "the archive" / "this file" / "the file"
        if not is_multi:
            if "archive" in low_query and rev_pool:
                return [rev_pool[0]]
            if any(p in low_query for p in ("this file", "the file", "this document", "the document", "what's inside", "what is inside", "what files are inside", "what do the text documents say", "what do the files say")) and newest_first_records:
                return [newest_first_records[0]]

        q_tokens = [t for t in re.findall(r'\w+', low_query) if len(t) > 2 and t not in (
            "the", "and", "for", "with", "this", "that", "from", "what", "does", "about", "file", "files", "document", "documents", "archive", "archives", "summarize", "main", "points", "inside", "tell", "show", "read", "say", "says"
        )]

        scored = []
        for meta in newest_first_records:
            f_ext = os.path.splitext(meta.file_path)[1].lower()
            orig_name_low = (meta.original_name or "").lower()
            safe_name_low = (meta.safe_name or "").lower()
            content_low = (meta.parsed_content or "").lower()

            score = 0.0

            # Extension match bonus
            if target_exts:
                if f_ext in target_exts:
                    score += 100.0
                elif any(kw in orig_name_low for ext in target_exts for kw in ext_keywords.get(ext, [])):
                    score += 80.0
                else:
                    # Penalize non-matching extension when user specifically asked for an extension
                    score -= 50.0

            # Name matching
            for token in q_tokens:
                if token in orig_name_low or token in safe_name_low:
                    score += 40.0
                elif token in content_low:
                    cnt = content_low.count(token)
                    score += min(cnt * 1.5, 25.0)

            # Keyword phrase match in content
            if len(low_query) > 6 and low_query in content_low:
                score += 30.0

            scored.append((score, meta))

        # If a single file was strongly requested (e.g. "the rar" or "the lease archive") and is not a multi query
        if not is_multi and scored:
            scored.sort(key=lambda x: x[0], reverse=True)
            top_score, top_meta = scored[0]
            if top_score > 30.0:
                # If top match is clearly distinguished from others, return only that match
                if len(scored) == 1 or top_score > (scored[1][0] + 20.0):
                    return [top_meta]

        # Multi-file or general relevance
        if any(s > 0 for s, _ in scored):
            scored.sort(key=lambda x: x[0], reverse=True)
            matched = [m for s, m in scored if s > 0]
            return matched[:limit]

        return newest_first_records[:limit]

    def cleanup_workspace(self, max_age_hours: int = 24, force_all: bool = False) -> Dict[str, Any]:
        """
        Cleans up temporary uploaded files older than max_age_hours
        or purges entire workspace if force_all is True.
        """
        removed_count = 0
        freed_bytes = 0
        errors = []

        now = time.time()
        max_age_seconds = max_age_hours * 3600

        if os.path.exists(self.workspace_dir):
            for file_name in os.listdir(self.workspace_dir):
                if file_name.startswith("."):
                    continue
                file_path = os.path.join(self.workspace_dir, file_name)
                try:
                    if os.path.isfile(file_path):
                        mtime = os.path.getmtime(file_path)
                        age = now - mtime
                        if force_all or age > max_age_seconds:
                            size = os.path.getsize(file_path)
                            os.remove(file_path)
                            removed_count += 1
                            freed_bytes += size
                            if file_path in self.metadata_store:
                                del self.metadata_store[file_path]
                except Exception as ex:
                    errors.append(f"Failed to remove {file_name}: {ex}")

        self._save_registry()
        return {
            "removed_files": removed_count,
            "freed_bytes": freed_bytes,
            "freed_human": f"{freed_bytes / (1024*1024):.2f} MB",
            "errors": errors
        }

    def compare_files(self, upload_records: List[UploadMetadata], simple_mode: bool = False) -> str:
        """
        Performs automatic structural, diff, and semantic comparison across two or more uploaded files.
        Calculates similarity ratios, structural deltas (added/removed classes, functions, imports),
        unified line diffs for code/text files, and key overlap summary.
        """
        if not upload_records or len(upload_records) < 2:
            return "File comparison requires at least two uploaded files."

        import difflib

        out = []

        if simple_mode:
            out.append("### 👶 Simple Plain-English Summary")
            out.append("Okay, simple version:")
            for rec in upload_records:
                name = rec.original_name
                ext = os.path.splitext(name)[1].lower()
                size = rec.human_size
                num_lines = len((rec.parsed_content or "").splitlines())
                
                if name == "agent.py" or "agent.py" in rec.file_path:
                    purpose = f"the main Python AI logic engine ({num_lines} lines of code)."
                elif "start_agent" in name or ext in (".bat", ".sh", ".cmd", ".ps1"):
                    purpose = f"a helper setup/launch script that starts the program."
                elif ext == ".py":
                    purpose = f"a Python source code file ({num_lines} lines, {size})."
                elif ext in (".json", ".yaml", ".yml", ".toml"):
                    purpose = f"a configuration file storing options and settings ({size})."
                elif ext in (".md", ".txt", ".rst"):
                    purpose = f"a text/documentation file ({num_lines} lines)."
                elif ext in (".pdf", ".docx", ".doc"):
                    purpose = f"a document file containing text ({size})."
                elif ext in (".js", ".ts", ".jsx", ".tsx"):
                    purpose = f"a JavaScript/TypeScript application code file ({num_lines} lines)."
                else:
                    purpose = f"a {ext.upper() if ext else 'data'} file ({size}, {num_lines} lines)."
                
                out.append(f"- **`{name}`**: {purpose}")
            
            if len(upload_records) == 2:
                cnt1 = upload_records[0].parsed_content or ""
                cnt2 = upload_records[1].parsed_content or ""
                matcher = difflib.SequenceMatcher(None, cnt1, cnt2)
                sim = matcher.ratio() * 100.0
                if sim > 80.0:
                    out.append(f"\nThey are almost identical ({sim:.1f}% similar), likely different versions or minor updates of the same file.\n")
                elif sim > 30.0:
                    out.append(f"\nThey share some overlapping content ({sim:.1f}% similar), but have noticeable differences.\n")
                else:
                    out.append("\nThey are completely different kinds of files with different roles in the project.\n")
            out.append("---\n")

        out.extend([
            f"### [MULTI-FILE INTELLIGENCE: CROSS-FILE COMPARISON REPORT ({len(upload_records)} FILES)]",
            "This report provides automated structural mapping, diff analysis, and semantic comparisons.\n"
        ])

        # 1. Structural Comparison Matrix
        out.append("#### 📊 1. File Structural & Metadata Matrix")
        matrix_rows = ["| File Name | File Type | Size | Line Count | Status |"]
        matrix_rows.append("|---|---|---|---|---|")

        contents = {}
        for rec in upload_records:
            cnt = rec.parsed_content or ""
            contents[rec.file_path] = cnt
            num_lines = len(cnt.splitlines())
            matrix_rows.append(f"| {rec.original_name} | {rec.file_type.upper()} | {rec.human_size} | {num_lines} lines | {rec.status} |")

        out.append("\n".join(matrix_rows))
        out.append("")

        # 2. Pairwise Similarity & Unified Diff Analysis
        out.append("#### 🔍 2. Pairwise Similarity & Differential Analysis")

        for i in range(len(upload_records)):
            for j in range(i + 1, len(upload_records)):
                rec1 = upload_records[i]
                rec2 = upload_records[j]

                cnt1 = contents[rec1.file_path]
                cnt2 = contents[rec2.file_path]

                # Compute text similarity ratio
                matcher = difflib.SequenceMatcher(None, cnt1, cnt2)
                sim_ratio = matcher.ratio() * 100.0

                label1 = rec1.original_name if rec1.original_name != rec2.original_name else f"{rec1.original_name} (File 1 - {os.path.basename(rec1.file_path)})"
                label2 = rec2.original_name if rec1.original_name != rec2.original_name else f"{rec2.original_name} (File 2 - {os.path.basename(rec2.file_path)})"

                out.append(f"##### Comparison: `{label1}` vs `{label2}`")
                out.append(f"- **Similarity Index**: {sim_ratio:.1f}%")

                lines1 = cnt1.splitlines()
                lines2 = cnt2.splitlines()

                diff = list(difflib.unified_diff(
                    lines1, lines2,
                    fromfile=label1,
                    tofile=label2,
                    lineterm=""
                ))

                added_count = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))
                removed_count = sum(1 for line in diff if line.startswith("-") and not line.startswith("---"))

                out.append(f"- **Line Deltas**: +{added_count} lines added, -{removed_count} lines removed")

                if diff:
                    out.append("\n```diff")
                    diff_snippet = diff[:60]
                    out.extend(diff_snippet)
                    if len(diff) > 60:
                        out.append(f"... [Truncated {len(diff) - 60} diff lines] ...")
                    out.append("```\n")
                else:
                    out.append("- **Diff Outcome**: Files are identical in content.\n")

        # 3. Structural Code / Document Element Delta Analysis
        out.append("#### 🧬 3. Structural Code & Document Element Breakdown")
        for rec in upload_records:
            s_map = self.generate_structural_map(rec.file_path, content=contents[rec.file_path])
            out.append(f"##### Structural Map for `{rec.original_name}`:")
            out.append(s_map)
            out.append("")

        return "\n".join(out)

    def format_ai_context(self, upload_records: List[UploadMetadata]) -> str:
        """Formats multiple upload records into a structured AI context prompt block."""
        if not upload_records:
            return ""

        output = [
            f"### [MANAGED UPLOAD WORKSPACE - {len(upload_records)} ATTACHED FILE(S) ACCESSIBLE]\n",
            "The user uploaded the following document(s) / file(s) via LUMIN's secure internal upload pipeline.",
            "All file contents, metadata, and visual analysis are parsed and directly available to you below:\n"
        ]

        for idx, record in enumerate(upload_records, 1):
            output.append(f"--- FILE {idx}/{len(upload_records)}: {record.original_name} ({record.file_type.upper()}) ---")
            output.append(f"• Path: {record.file_path}")
            output.append(f"• Permissions: {'Validated (Protected Mode active)' if record.permission_valid else 'Denied'}")
            output.append(f"• Size: {record.human_size} | Hash: {record.file_hash[:12]}")

            if record.error or record.status in ("error", "corrupted", "rejected", "quarantined"):
                output.append(f"• Error Status: {record.error or 'Failed to parse file'}")
                output.append("\n[PARSED CONTENT / ANALYSIS]:")
                output.append(f"[PARSING FAILED: {record.error or 'Corrupted file or missing parser'}. No content could be extracted from '{record.original_name}'. Do not substitute or invent content from any other file.]")
            else:
                output.append("\n[PARSED CONTENT / ANALYSIS]:")
                output.append(record.parsed_content.strip() or "(Empty file content)")
            output.append(f"\n--- END OF FILE {idx} ---\n")

        if len(upload_records) >= 2:
            comparison_report = self.compare_files(upload_records)
            output.append("\n" + comparison_report)

        return "\n".join(output)
