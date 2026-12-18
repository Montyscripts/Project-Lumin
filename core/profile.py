"""
Profile Core for LUMIN AI Agent (Dec 18, 2026).

ONE profile system, modeled on a structured assistant-profile +
user-profile pair — the way a real assistant setup works: the
assistant has a profile (its name, its identity sentence, its
persona) and the user has a profile (name, home, job, schedule,
pets, family, preferences), and everything reads from those two.

This module is the single place that loads and parses
lumin_context/IDENTITY.md and lumin_context/USER.md for facts.
Before this module, the parsing lived scattered across
core/agent.py — a who-are-you reader here, a USER.md name parser
there, each round adding its own per-question patch (the user's
mandate: "no more fix here, fix there"). The consumers — the
canned who-are-you sentence, the deterministic personal-fact
answers, the ranked-files contract, the prompt-assembly context
block, the saved-profile capture — all read through here now.

No new storage format and no migration: the profiles are parsed
from the existing markdown files, conservatively (recognizable
shapes only, never a guess) and placeholder-safely (the shipped
defaults' stub values yield empty fields, not facts). Anything in
USER.md that doesn't parse into a field is preserved as notes and
still injected into the prompt by the context layer, exactly as
before.
"""

import os
import re
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

from core.diagnostics import get_logger
from core.prompts import DEFAULT_ASSISTANT_NAME

logger = get_logger("profile")


# ---------------------------------------------------------------------
# Line normalization
# ---------------------------------------------------------------------

def unescape_context_line(line: str) -> str:
    """Normalizes one lumin_context line for parsing: the shipped
    default files escape markdown (`##### \\- text`), user files
    don't. Strips the `#####` line prefix and backslash escapes so
    both forms parse identically. (Moved here from core/agent.py —
    this module owns context-file parsing now.)"""
    s = re.sub(r"^#####\s?", "", str(line or ""))
    return re.sub(r"\\([#\-_&*.>])", r"\1", s)


def _clean_value(value) -> str:
    """One field value, tidied: whitespace collapsed, surrounding
    markdown emphasis and one trailing period removed."""
    v = " ".join(str(value or "").split()).strip()
    v = v.strip("*").strip()
    if v.endswith("."):
        v = v[:-1].strip()
    return v


_PLACEHOLDER_WORDS = frozenset({
    "user", "your name", "full name", "name", "unknown", "n/a", "na",
    "none", "tbd", "anonymous", "lumin", "example", "sample",
    "placeholder", "-", "—", "…", "...",
})


def _is_placeholder(value: str) -> bool:
    """True when a field value is a stub, not a fact: empty, an
    angle-bracket template placeholder (`<your full name>`), or a
    known placeholder word. A placeholder yields an EMPTY field —
    never an answer."""
    if not value:
        return True
    if "<" in value or ">" in value:
        return True
    return value.strip().lower() in _PLACEHOLDER_WORDS


# ---------------------------------------------------------------------
# USER profile
# ---------------------------------------------------------------------

@dataclass
class UserProfile:
    """The structured user profile parsed from USER.md. Every field
    is None/empty when the file doesn't state it in a recognizable
    shape — the profile never guesses. `notes` is the remainder of
    the file (every line not consumed as a field), preserved so
    unparsed content is never lost; `raw_text` is the file itself,
    which the context layer still injects whole."""
    name: Optional[str] = None
    location: Optional[str] = None
    job: Optional[str] = None
    schedule: Optional[str] = None
    pets: List[str] = field(default_factory=list)
    cats: List[str] = field(default_factory=list)
    dogs: List[str] = field(default_factory=list)
    family: Optional[str] = None
    preferences: Optional[str] = None
    notes: str = ""
    raw_text: Optional[str] = None

    def identity_facts(self):
        """(name, location) — either element possibly None — or None
        when the file states neither. The shape the deterministic
        name/location answers have always used."""
        if self.name is None and self.location is None:
            return None
        return (self.name, self.location)


_NAME_LINE_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?\**\s*name\s*\**\s*[:：]\s*(.+?)\s*$",
    re.IGNORECASE)
_LOCATION_LINE_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?\**\s*(?:location|hometown|home\s*town|"
    r"lives\s+in|based\s+in)\s*\**\s*[:：]\s*(.+?)\s*$",
    re.IGNORECASE)
_AGE_PART_RE = re.compile(
    r"^(?:\d{1,3}(?:\s*(?:years?\s*old|y\.?o\.?))?|age\s+\d{1,3})$",
    re.IGNORECASE)
_NAME_PLACEHOLDERS = frozenset({
    "user", "your name", "full name", "name", "unknown", "n/a",
    "na", "none", "tbd", "anonymous", "lumin"})


def _field_line_re(label_alternation: str) -> re.Pattern:
    return re.compile(
        r"^\s*(?:[-*•]\s*)?\**\s*(?:" + label_alternation +
        r")\s*\**\s*[:：]\s*(.+?)\s*$",
        re.IGNORECASE)


_USER_FIELD_RES = (
    ("job", _field_line_re(r"job|work|occupation")),
    ("schedule", _field_line_re(
        r"work\s+schedule|schedule|working\s+hours|hours")),
    ("cats", _field_line_re(r"cats|cat")),
    ("dogs", _field_line_re(r"dogs|dog")),
    ("pets", _field_line_re(r"pets|pet")),
    ("family", _field_line_re(r"family")),
    ("preferences", _field_line_re(r"preferences|preference")),
)


def _parse_user_name_value(value):
    """Splits a "Name:" line value ("Alex Rivera, 34, Denver,
    Colorado") into (name, location-or-None): the first segment is
    the name, the remaining segments are the location with
    age-shaped parts ("27", "27 years old", "age 27") dropped.
    Returns (None, None) when the first segment isn't a plausible
    full name — 2–5 plain words, no digits, no placeholder — so the
    shipped default's "- **Name**: User" yields nothing."""
    value = " ".join(str(value or "").split()).strip().strip("*").strip()
    if not value or "<" in value or ">" in value:
        return (None, None)
    parts = [p.strip().strip("*").strip() for p in value.split(",")]
    parts = [p for p in parts if p]
    if not parts:
        return (None, None)
    candidate = parts[0]
    words = candidate.split()
    if (len(words) < 2 or len(words) > 5 or len(candidate) > 60
            or any(c.isdigit() for c in candidate)
            or candidate.lower() in _NAME_PLACEHOLDERS
            or not all(w[0].isalpha() for w in words)):
        return (None, None)
    rest = [p for p in parts[1:]
            if not _AGE_PART_RE.match(p)]
    location = None
    if rest and len(rest) <= 3 and all(
            len(p) <= 40 and any(c.isalpha() for c in p)
            for p in rest):
        location = ", ".join(rest)
    return (candidate, location)


_SCHEDULE_TAIL_SPLIT_RE = re.compile(r"\s+[—–]\s+|\s+-\s+")
_SCHEDULE_LIKE_RE = re.compile(
    r"\b(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)(?:day)?\b"
    r"|\b\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)\b"
    r"|\b\d{1,2}:\d{2}\b",
    re.IGNORECASE)


def _derive_schedule(job_value: str):
    """The schedule stated inside a Job line's dash-separated tail
    ("Night shift at Denver General Hospital — Thu–Mon, 12am–8am" →
    "Thu–Mon, 12am–8am"), or None when no tail looks like a
    schedule (a day name or a time must appear)."""
    if not job_value:
        return None
    parts = _SCHEDULE_TAIL_SPLIT_RE.split(job_value)
    if len(parts) < 2:
        return None
    tail = parts[-1].strip()
    if tail and _SCHEDULE_LIKE_RE.search(tail):
        return tail
    return None


_PET_DESCRIPTOR_WORDS = frozenset({
    "his", "her", "my", "their", "the", "a", "an", "and", "twin",
    "triplet", "sons", "daughters", "son", "daughter", "boys",
    "girls", "babies", "kids", "children", "two", "three", "four",
    "five", "six", "seven", "eight", "nine", "ten", "both", "named",
    "called",
})


def _parse_pet_names(value):
    """Pet names from one field line's value, or None when the
    value doesn't yield clean names. Handles both the list shape
    ("Whiskers, Milo, Luna") and the sentence shape ("Whiskers (orange
    tabby), and his twin sons Milo and Luna"): parentheticals are
    dropped, leading descriptor words ("his twin sons") are
    stripped, and every surviving candidate must look like a name
    (1–3 capitalized alphabetic words) — one bad candidate rejects
    the whole line rather than guessing."""
    value = str(value or "")
    if "<" in value or ">" in value:
        return None
    value = re.sub(r"\([^)]*\)", " ", value)
    value = " ".join(value.split()).strip().rstrip(".").strip()
    if not value:
        return None
    names = []
    for segment in value.split(","):
        seg = segment.strip()
        if not seg:
            continue
        seg = re.sub(r"^and\s+", "", seg, flags=re.IGNORECASE)
        while True:
            m = re.match(r"^([A-Za-z]+)\b\s*", seg)
            if m and m.group(1).lower() in _PET_DESCRIPTOR_WORDS:
                seg = seg[m.end():].strip()
            else:
                break
        for cand in re.split(r"\s+and\s+", seg):
            cand = cand.strip()
            if not cand:
                continue
            words = cand.split()
            if not (1 <= len(words) <= 3) or len(cand) > 30:
                return None
            if not all(
                    w[0].isupper()
                    and all(ch.isalpha() or ch in "'’-" for ch in w)
                    for w in words):
                return None
            names.append(cand)
    return names or None


def parse_user_profile(text) -> UserProfile:
    """Parses USER.md text into a UserProfile. Field lines are
    consumed; every other line lands in `notes`, so nothing the
    user wrote is ever lost."""
    profile = UserProfile(raw_text=text)
    if not text:
        profile.notes = ""
        return profile
    notes_lines = []
    job_value = None
    for raw in text.splitlines():
        line = unescape_context_line(raw)
        consumed = False
        m = _NAME_LINE_RE.match(line)
        if m:
            consumed = True
            if profile.name is None:
                profile.name, loc = _parse_user_name_value(m.group(1))
                if loc and profile.location is None:
                    profile.location = loc
        if not consumed:
            m = _LOCATION_LINE_RE.match(line)
            if m:
                consumed = True
                if profile.location is None:
                    loc = _clean_value(m.group(1))
                    if (not _is_placeholder(loc) and len(loc) <= 80
                            and any(c.isalpha() for c in loc)):
                        profile.location = loc
        if not consumed:
            for field_name, rx in _USER_FIELD_RES:
                m = rx.match(line)
                if not m:
                    continue
                consumed = True
                value = _clean_value(m.group(1))
                if field_name in ("cats", "dogs", "pets"):
                    names = _parse_pet_names(m.group(1))
                    if names:
                        getattr(profile, field_name).extend(names)
                        if field_name != "pets":
                            profile.pets.extend(names)
                elif field_name == "job":
                    if job_value is None and not _is_placeholder(value) \
                            and len(value) <= 200 \
                            and any(c.isalnum() for c in value):
                        job_value = value
                        profile.job = value
                elif field_name == "schedule":
                    if profile.schedule is None \
                            and not _is_placeholder(value) \
                            and len(value) <= 120 \
                            and any(c.isalnum() for c in value):
                        profile.schedule = value
                elif field_name == "family":
                    if profile.family is None \
                            and not _is_placeholder(value) \
                            and len(value) <= 300:
                        profile.family = value
                elif field_name == "preferences":
                    if profile.preferences is None \
                            and not _is_placeholder(value) \
                            and len(value) <= 300:
                        profile.preferences = value
                break
        if not consumed:
            notes_lines.append(raw)
    if profile.schedule is None and job_value:
        profile.schedule = _derive_schedule(job_value)
    profile.notes = "\n".join(notes_lines).strip()
    return profile


# ---------------------------------------------------------------------
# ASSISTANT profile
# ---------------------------------------------------------------------

DEFAULT_IMPORTANT_FILES = [
    "core/agent.py — Main brain and orchestrator of the entire agent",
    "core/router.py — Intent classification + model & tool routing",
    "tools/registry.py — Central control for every tool (browser, files, shell, etc.)",
    "server.js — WebSocket + HTTP bridge between UI and backend",
    "src/main.tsx — Main entry point of the 3D visualizer UI",
    "lumin_context/IDENTITY.md — Personality, hard rules, and output contracts",
]


@dataclass
class AssistantProfile:
    """The structured assistant profile: the configured display
    name (agent_config remains its source of truth), the identity
    sentence and ranked-files contract parsed from IDENTITY.md, the
    user-added persona additions, and the file itself as the
    persona/style body the context layer injects."""
    display_name: str = DEFAULT_ASSISTANT_NAME
    identity_sentence: Optional[str] = None
    ranked_files: Optional[List[str]] = None
    persona_additions: List[str] = field(default_factory=list)
    raw_text: Optional[str] = None

    def important_files_answer(self) -> str:
        """The exact ranked-files reply: the IDENTITY.md list when
        the file defines one, the built-in default otherwise — the
        bullets and NOTHING else."""
        bullets = self.ranked_files or list(DEFAULT_IMPORTANT_FILES)
        return "- " + "\n- ".join(bullets)


def _parse_ranked_files(lines):
    """The ranked important-files bullets defined by IDENTITY.md's
    CRITICAL FILE RANKING section, or None when the file doesn't
    define a usable list."""
    start = None
    for i, line in enumerate(lines):
        if "critical file ranking" in line.lower():
            start = i
            break
    if start is None:
        return None
    bullets = []
    for line in lines[start + 1:]:
        s = line.strip()
        m = re.match(r"^[-*•]\s+(.+)$", s)
        if m:
            bullets.append(m.group(1).strip())
            if len(bullets) == 6:
                break
        elif bullets:
            break
    if len(bullets) < 4:
        return None
    pathish = sum(
        1 for b in bullets
        if "/" in b or re.search(r"\.\w{1,4}\b", b))
    if pathish < len(bullets) // 2:
        return None
    return bullets


def _parse_identity_sentence(lines, configured_name: str):
    """The who-are-you sentence defined by IDENTITY.md (its Core
    Identity section's quoted "I am …" sentence), or None when the
    file defines none. When the sentence names the default LUMIN
    but the user renamed the assistant, the configured name is
    substituted — the same in-memory-only rule the runtime context
    layer applies to the built-in default."""
    in_core = False
    sentence = None
    for line in lines:
        s = line.strip()
        if re.match(r"^#{1,6}\s+core identity\b", s.lower()):
            in_core = True
            continue
        if in_core and re.match(r"^#{1,6}\s+", s):
            break
        if in_core:
            m = re.search(r"[\"“](I am\s+[^\"”]{10,}?)[\"”]", s)
            if m:
                sentence = m.group(1).strip()
                break
    if not sentence:
        return None
    name = configured_name or DEFAULT_ASSISTANT_NAME
    if name != DEFAULT_ASSISTANT_NAME:
        sentence = re.sub(
            rf"^I am\s+{re.escape(DEFAULT_ASSISTANT_NAME)}\b",
            f"I am {name}", sentence)
    return sentence


def _parse_persona_additions(lines):
    """The bullets of IDENTITY.md's "## User-added persona" section
    — the additions the chat persona flow appended — in order."""
    additions = []
    in_section = False
    for line in lines:
        s = line.strip()
        if re.match(r"^##\s+user-added persona\s*$", s.lower()):
            in_section = True
            continue
        if in_section and re.match(r"^#{1,6}\s+", s):
            break
        if in_section:
            m = re.match(r"^[-*•]\s+(.+)$", s)
            if m:
                additions.append(m.group(1).strip())
    return additions


def parse_assistant_profile(text, configured_name: str) -> AssistantProfile:
    """Parses IDENTITY.md text into an AssistantProfile under the
    configured display name."""
    profile = AssistantProfile(
        display_name=configured_name or DEFAULT_ASSISTANT_NAME,
        raw_text=text)
    if not text:
        return profile
    lines = [unescape_context_line(l) for l in text.splitlines()]
    profile.identity_sentence = _parse_identity_sentence(
        lines, profile.display_name)
    profile.ranked_files = _parse_ranked_files(lines)
    profile.persona_additions = _parse_persona_additions(
        [l for l in text.splitlines()])
    return profile


# ---------------------------------------------------------------------
# Deterministic personal-fact answers
# ---------------------------------------------------------------------

_PERSONAL_NAME_QUESTION_RE = re.compile(
    r"\bwhat(?:'s|\s+is)\s+my\s+(?:full\s+)?name\b", re.IGNORECASE)
_PERSONAL_HOME_QUESTION_RE = re.compile(
    r"\bwhere\s+do\s+i\s+live\b"
    r"|\bwhere\s+do\s+i\s+come\s+from\b"
    r"|\bwhere\s+am\s+i\s+from\b",
    re.IGNORECASE)
_PERSONAL_JOB_QUESTION_RE = re.compile(
    r"\bwhat(?:'s|\s+is)\s+my\s+(?:job|occupation)\b"
    r"|\bwhat\s+do\s+i\s+do\s+(?:for\s+(?:a\s+)?living|for\s+work)\b"
    r"|\bwhere\s+do\s+i\s+work\b",
    re.IGNORECASE)
_PERSONAL_SCHEDULE_QUESTION_RE = re.compile(
    r"\bwhat(?:'s|\s+is)\s+my\s+(?:work\s+)?schedule\b"
    r"|\bwhen\s+do\s+i\s+work\b"
    r"|\bwhat\s+are\s+my\s+(?:work\s+)?hours\b",
    re.IGNORECASE)
_PERSONAL_CATS_QUESTION_RE = re.compile(
    r"\bwhat\s+(?:are|is)\s+my\s+cats?'?\s+names?\b"
    r"|\bwhat'?s\s+my\s+cats?'?\s+names?\b"
    r"|\bwhat\s+are\s+my\s+cats\b",
    re.IGNORECASE)
_PERSONAL_DOGS_QUESTION_RE = re.compile(
    r"\bwhat\s+(?:are|is)\s+my\s+dogs?'?\s+names?\b"
    r"|\bwhat'?s\s+my\s+dogs?'?\s+names?\b"
    r"|\bwhat\s+are\s+my\s+dogs\b",
    re.IGNORECASE)
_PERSONAL_PETS_QUESTION_RE = re.compile(
    r"\bwhat\s+(?:pets|animals)\s+do\s+i\s+have\b"
    r"|\bwhat\s+are\s+my\s+pets?'?\s+names?\b"
    r"|\bdo\s+i\s+have\s+(?:any\s+)?pets\b",
    re.IGNORECASE)


def _join_names(names) -> str:
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return ", ".join(names[:-1]) + f", and {names[-1]}"


def _pet_sentence(kind: str, names) -> str:
    if len(names) == 1:
        return f"Your {kind} is {names[0]}."
    return f"Your {kind}s are {_join_names(names)}."


def personal_facts_answer(profile: UserProfile, query: str):
    """The deterministic answer for the standard personal-fact
    families — name, location, job, schedule, pets — built from the
    structured USER profile: one natural sentence naming exactly
    what was asked and what the profile states. Returns None when
    the question is outside the families or the profile doesn't
    state the asked fact; the personal lane's model path then
    answers as before."""
    low = str(query or "").lower()
    asked_name = bool(_PERSONAL_NAME_QUESTION_RE.search(low))
    asked_home = bool(_PERSONAL_HOME_QUESTION_RE.search(low))
    if asked_name or asked_home:
        facts = profile.identity_facts()
        if not facts:
            return None
        name, location = facts
        if asked_name and asked_home:
            if name and location:
                return f"You're {name}, and you live in {location}."
            if name:
                return f"You're {name}."
            if location:
                return f"You live in {location}."
            return None
        if asked_name:
            return f"You're {name}." if name else None
        return f"You live in {location}." if location else None
    # Schedule before job: "what's my work schedule?" carries both
    # words, and the schedule is what was asked.
    if _PERSONAL_SCHEDULE_QUESTION_RE.search(low):
        if profile.schedule:
            return f"Your work schedule is {profile.schedule}."
        return None
    if _PERSONAL_JOB_QUESTION_RE.search(low):
        return f"Your job is {profile.job}." if profile.job else None
    if _PERSONAL_CATS_QUESTION_RE.search(low):
        return _pet_sentence("cat", profile.cats) if profile.cats else None
    if _PERSONAL_DOGS_QUESTION_RE.search(low):
        return _pet_sentence("dog", profile.dogs) if profile.dogs else None
    if _PERSONAL_PETS_QUESTION_RE.search(low):
        return _pet_sentence("pet", profile.pets) if profile.pets else None
    return None


# ---------------------------------------------------------------------
# The service
# ---------------------------------------------------------------------

class ProfileService:
    """Loads and owns the two structured profiles. The single
    reader of lumin_context/IDENTITY.md and lumin_context/USER.md:
    constructed with a provider for the context directory (the
    agent's base_dir moves in tests, so it is resolved per call)
    and a provider for the configured assistant name (agent_config
    stays its source of truth). Parsing is re-done per call — the
    files are small and can change between turns (a persona
    addition, a profile apply), and the previous readers all
    re-read per call too."""

    def __init__(
            self,
            context_dir_provider: Callable[[], str],
            name_provider: Optional[Callable[[], str]] = None):
        self._context_dir_provider = context_dir_provider
        self._name_provider = name_provider

    # -- file access -------------------------------------------------
    def context_dir(self) -> str:
        return self._context_dir_provider()

    def identity_path(self) -> str:
        return os.path.join(self.context_dir(), "IDENTITY.md")

    def user_path(self) -> str:
        return os.path.join(self.context_dir(), "USER.md")

    @staticmethod
    def _read(path: str):
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8",
                          errors="ignore") as f:
                    return f.read()
        except Exception as e:
            logger.error(f"Error reading profile file {path}: {e}")
        return None

    def read_identity_text(self):
        """The active IDENTITY.md's raw text, or None when absent."""
        return self._read(self.identity_path())

    def read_user_text(self):
        """The active USER.md's raw text, or None when absent."""
        return self._read(self.user_path())

    # -- profiles ------------------------------------------------------
    def configured_name(self) -> str:
        if self._name_provider is not None:
            try:
                return self._name_provider() or DEFAULT_ASSISTANT_NAME
            except Exception:
                return DEFAULT_ASSISTANT_NAME
        return DEFAULT_ASSISTANT_NAME

    def assistant_profile(self) -> AssistantProfile:
        return parse_assistant_profile(
            self.read_identity_text(), self.configured_name())

    def user_profile(self) -> UserProfile:
        return parse_user_profile(self.read_user_text())

    # -- canned answers (the consumers' one door) ----------------------
    def who_answer(self):
        """The who-are-you sentence defined by the active
        IDENTITY.md, or None when the file defines none (the stock
        name-interpolated sentence then stands)."""
        return self.assistant_profile().identity_sentence

    def important_files_answer(self) -> str:
        """The exact ranked-files reply from the assistant
        profile (the file's list, else the built-in default)."""
        return self.assistant_profile().important_files_answer()

    def personal_facts_answer(self, query: str):
        """The deterministic personal-fact answer for this turn, or
        None when the model lane should answer."""
        return personal_facts_answer(self.user_profile(), query)
