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

import datetime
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
    # Uniform value cleanup (Dec 27, 2026, v1.2.3): the same
    # markdown-residue stripping the name parser applies. The
    # bold-colon label shape ("- **Cats:** Nova, …") leaves the
    # closing "**" of the label at the head of the captured value;
    # without this strip the first candidate was "** Nova" and
    # the whole line silently yielded no pets, while the
    # colon-outside shape ("- **Cats**: …") parsed fine.
    value = " ".join(value.split()).strip().rstrip(".").strip()
    value = value.strip("*").strip()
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
            cand = cand.strip().strip("*").strip()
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
                    # The captured value goes through the SAME
                    # cleanup as every other field (v1.2.3): this
                    # branch used to hand the pet parser the raw
                    # capture, so the bold-colon shape
                    # ("- **Cats:** …") kept the label's closing
                    # "**" and parsed to nothing.
                    names = _parse_pet_names(value)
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
    r"\bwhat(?:'s|\s+is)\s+my\s+(?:full\s+)?name\b"
    # "Who am I?" asks the same name fact in who-form (Dec 27,
    # 2026, v1.2.3): it resolves through this path — "You're
    # <name>." when the profile states one, the personal lane's
    # honest don't-know when it doesn't — never a web search.
    r"|\bwho\s+am\s+i\b"
    # The inverted forms (Dec 27, 2026, v1.2.4 adversarial
    # gate): "do you know who I am?", "tell me who I am",
    # "who do you think I am?" — the same name fact, flipped
    # word order, same deterministic answer.
    r"|\b(?:do\s+you\s+know|(?:can|could)\s+you\s+tell\s+me|"
    r"tell\s+me)\s+who\s+i\s+am\b"
    r"|\bwho\s+do\s+you\s+(?:think|say)\s+i\s+am\b"
    # The want-to-know dress (v1.2.9, gate #6, FIX A3):
    # "i want to know my name" asks this same fact with no
    # question word at all; the personal lane now claims
    # the frame (see _is_personal_question), so the
    # deterministic answer must recognize it too.
    r"|\bi(?:\s+want\s+to|\s+wanna|\s+need\s+to|\s+would\s+like\s+to|"
    r"'d\s+like\s+to)\s+know\s+my\s+(?:full\s+)?name\b",
    re.IGNORECASE)
_PERSONAL_MIDDLE_NAME_QUESTION_RE = re.compile(
    # The middle name (v1.2.12, gate #9, FIX A3): the fact
    # lives INSIDE the profile's own name field — "Jordan
    # Ellis Parker" states it — but no facts frame
    # claimed the question, so the wh- shape sent it to web
    # search. The answer is the name's middle token(s),
    # served by personal_facts_answer below.
    r"\bwhat(?:'s|\s+is)\s+my\s+middle\s+name\b",
    re.IGNORECASE)
_PERSONAL_HOME_QUESTION_RE = re.compile(
    r"\bwhere\s+do\s+i\s+live\b"
    r"|\bwhere\s+do\s+i\s+come\s+from\b"
    r"|\bwhere\s+am\s+i\s+from\b"
    # The inverted form (v1.2.9, FIX A3): "i want to know
    # where i live" — the home fact in statement order.
    r"|\bwhere\s+i\s+live\b",
    re.IGNORECASE)
_PERSONAL_JOB_QUESTION_RE = re.compile(
    r"\bwhat(?:'s|\s+is)\s+my\s+(?:job|occupation)\b"
    r"|\bwhat\s+do\s+i\s+do\s+(?:for\s+(?:a\s+)?living|for\s+work)\b"
    # The bare dress (v1.2.18, gate #15, FIX A1):
    # "what do I do?" at the end of the turn is the
    # job question with the qualifier dropped — the
    # same fact the qualified forms serve, and the
    # form a composed turn's last clause takes ("who
    # am I, where do I live, and what do I do?").
    # End-anchored on purpose: a qualifier that
    # follows ("what do I do now?") is the advice
    # reading, not this fact.
    r"|\bwhat\s+do\s+i\s+do\s*\??\s*$"
    r"|\bwhat\s+(?:kind|sort|type)\s+of\s+work\s+do\s+i\s+do\b"
    r"|\bwhere\s+do\s+i\s+work\b",
    re.IGNORECASE)
_PERSONAL_SCHEDULE_QUESTION_RE = re.compile(
    r"\bwhat(?:'s|\s+is)\s+my\s+(?:work\s+)?schedule\b"
    r"|\bwhen\s+do\s+i\s+work\b"
    r"|\bwhat\s+are\s+my\s+(?:work\s+)?hours\b"
    # The when/do dress of the same schedule fact
    # (v1.2.11, gate #8, FIX A2): "when is my next
    # shift?", "do I have work tonight?", "am I working
    # tomorrow?" — the deterministic answer is the stated
    # schedule sentence, exactly what the possessive
    # forms serve; the personal lane claims the frames
    # (P6 in core/agent.py), and this pattern is what
    # lets the fact itself be served, not just routed.
    r"|\bwhen\s+(?:is|do|does)\s+(?:i\s+work\s+next|"
    r"my\s+(?:next\s+)?shift)\b"
    r"|\bwhen(?:'s|\s+is)\s+my\s+next\s+shift\b"
    r"|\bdo\s+i\s+(?:have\s+work|work)\s+"
    r"(?:tonight|today|tomorrow|this\s+week|this\s+weekend)\b"
    r"|\bam\s+i\s+(?:working|at\s+work|on\s+shift|"
    r"scheduled(?:\s+to\s+work)?)\s+"
    r"(?:tonight|today|tomorrow|this\s+week|this\s+weekend)\b"
    # The day-off dress of the same fact (v1.2.12, gate
    # #9, FIX A3): "when's my next day off?", "do I have
    # tomorrow off?", "am I off tonight?" — the rest days
    # are the stated pattern read from the other side,
    # and the served answer is the same stated schedule
    # sentence the shift forms serve. The personal lane
    # claims the frames (P6b in core/agent.py).
    r"|\bwhen(?:'s|\s+is)\s+my\s+next\s+day\s+off\b"
    r"|\bdo\s+i\s+have\s+(?:the\s+day\s+off|"
    r"(?:tonight|today|tomorrow|this\s+week|"
    r"this\s+weekend)\s+off)\b"
    r"|\bam\s+i\s+off\s+"
    r"(?:tonight|today|tomorrow|this\s+week|this\s+weekend)\b"
    # The past-tense dress of the same fact (v1.2.13,
    # gate #10, FIX A4): "did I work yesterday?", "was I
    # working Monday?", "when did I last work?" — served
    # by _past_schedule_answer's date arithmetic when the
    # stated pattern names its days; these alternatives
    # are the fallback, so an unparseable pattern still
    # serves the stated schedule sentence rather than
    # nothing.
    r"|\bdid\s+i\s+(?:work|have\s+work)\s+"
    r"(?:yesterday|last\s+night|today|tonight|"
    r"(?:on\s+)?(?:monday|tuesday|wednesday|thursday|"
    r"friday|saturday|sunday))\b"
    r"|\bwas\s+i\s+(?:working|at\s+work|on\s+shift|"
    r"scheduled(?:\s+to\s+work)?)\b"
    r"|\bwhen\s+did\s+i\s+(?:last\s+work|work\s+last)\b"
    # The forward dress of the same fact (v1.2.17,
    # gate #14, FIX A3): "how long until my next
    # shift / day off?" — served by _next_shift_answer's
    # arithmetic when the stated pattern parses; these
    # alternatives are the fallback, so an unparseable
    # pattern still serves the stated schedule sentence
    # rather than nothing. The personal lane claims the
    # frames (P13 in core/agent.py).
    r"|\bhow\s+long\s+(?:until|till)\s+my\s+next\s+"
    r"(?:shift|day\s+off)\b"
    # The length and remaining dresses of the same
    # fact (v1.2.18, gate #15, FIX A3): "how long is
    # my shift?" and "how long do I have left on my
    # shift?" / "when do I get off?" — served by
    # _shift_length_answer's and
    # _shift_time_left_answer's arithmetic when the
    # stated pattern parses; these alternatives are
    # the fallback, so an unparseable pattern still
    # serves the stated schedule sentence. The
    # get-off alternative is kept to its work dress
    # (a trailing work/shift/tonight/today or the
    # end of the turn), so "when do I get off the
    # bus?" is not this fact.
    r"|\bhow\s+long\s+is\s+my\s+(?:shift|"
    r"work\s*day|workday)\b"
    r"|\bhow\s+(?:long|much\s+longer)\s+do\s+i\s+"
    r"have\s+left\b"
    r"|\bwhen\s+do\s+i\s+get\s+off"
    r"(?:\s+(?:work|my\s+shift|tonight|today))?"
    r"\s*\??\s*$"
    # The START dress of the same fact (v1.2.22,
    # gate #19, FIX A3): "what time does my shift
    # start?", "what time do I start work?", "when
    # do I start?" — served by _shift_start_answer's
    # stated start clock when the pattern names
    # one; these alternatives are the fallback, so
    # an unparseable pattern still serves the
    # stated schedule sentence. The personal lane
    # claims the frames (P6d in core/agent.py).
    r"|\bwhat\s+time\s+(?:does|do)\s+"
    r"(?:my\s+(?:next\s+)?shift|i)\s+"
    r"(?:start|begin)\b"
    r"|\bwhat\s+time\s+do\s+i\s+(?:start|begin)\b"
    r"|\bwhen\s+(?:do|does)\s+i\s+(?:start|begin)\b"
    # The count dress of the remainder (v1.2.22,
    # gate #19, FIX A8): "how many hours till I
    # get off?", "how many hours left on my
    # shift?" — served by _shift_time_left_answer
    # against the clock when the user is on
    # shift; these alternatives are its fallback,
    # exactly as the how-long dresses above.
    r"|\bhow\s+many\s+(?:hours?|minutes?)\s+"
    r"(?:till|until|before)\s+i\s+get\s+off\b"
    r"|\bhow\s+many\s+(?:hours?|minutes?)\s+"
    r"(?:left|remaining)\b[^.?!]*\bmy\s+shift\b"
    r"|\bhow\s+many\s+(?:hours?|minutes?)\s+"
    r"do\s+i\s+have\s+left\b"
    # The END dress of the same fact (v1.2.24,
    # gate #21, FIX A8): "what time does my
    # shift end?", "when does my shift end?" —
    # served by _shift_end_answer's stated end
    # clock when the pattern names one; these
    # alternatives are the fallback, so a
    # pattern naming no end clock still serves
    # the stated schedule sentence. The personal
    # lane claims the frames (P6e in
    # core/agent.py).
    r"|\bwhat\s+time\s+(?:does|do)\s+"
    r"(?:my\s+(?:next\s+)?shift|i)\s+"
    r"(?:end|finish)\b"
    r"|\bwhat\s+time\s+do\s+i\s+(?:end|finish)\b"
    r"|\bwhen\s+(?:do|does)\s+"
    r"(?:i|my\s+(?:next\s+)?shift)\s+"
    r"(?:end|finish)\b"
    # The GET-OFF dress of the same end (v1.2.25,
    # gate #22, FIX A4): "what time do I get off
    # tonight?" — this alternative is the
    # fallback for _shift_end_answer, exactly as
    # the end/finish dresses above are.
    r"|\bwhat\s+time\s+(?:do|does)\s+"
    r"(?:i|my\s+(?:next\s+)?shift)\s+"
    r"get\s+off\b"
    # The count dress of the length (v1.2.24,
    # gate #21, FIX A3): "how many hours is my
    # shift?" — served by _shift_length_answer
    # when the pattern's clocks parse; this
    # alternative is its fallback.
    r"|\bhow\s+many\s+(?:hours?|minutes?)\s+"
    r"is\s+my\s+(?:shift|work\s*day|workday)\b",
    re.IGNORECASE)
_PERSONAL_CATS_QUESTION_RE = re.compile(
    r"\bwhat\s+(?:are|is)\s+my\s+cat'?s?'?\s+names?\b"
    r"|\bwhat'?s\s+my\s+cat'?s?'?\s+names?\b"
    r"|\bwhat\s+are\s+my\s+cats\b",
    re.IGNORECASE)
_PERSONAL_DOGS_QUESTION_RE = re.compile(
    r"\bwhat\s+(?:are|is)\s+my\s+dog'?s?'?\s+names?\b"
    r"|\bwhat'?s\s+my\s+dog'?s?'?\s+names?\b"
    r"|\bwhat\s+are\s+my\s+dogs\b",
    re.IGNORECASE)
_PERSONAL_PETS_QUESTION_RE = re.compile(
    r"\bwhat\s+(?:pets|animals)\s+do\s+i\s+have\b"
    r"|\bwhat\s+are\s+my\s+pets?'?\s+names?\b"
    r"|\bdo\s+i\s+have\s+(?:any\s+)?pets\b",
    re.IGNORECASE)
_PERSONAL_PET_COUNT_QUESTION_RE = re.compile(
    # The pet count (v1.2.12, gate #9, FIX A3): "how many
    # cats do I have?" asks for the LENGTH of the stated
    # pet list — a fact the profile states outright — but
    # the how-many lookup shape outranked every personal
    # claim and the web was asked. Group 1 is the kind
    # word; the answer counts that kind's list.
    # The slang dress (v1.2.28, gate #25, FIX A5):
    # "how many cats do I GOT again?" is the same count
    # in the grammar speech uses — "got" joins the verb
    # slot so the stated count serves in that dress too,
    # exactly as the classifier's P1c/P1d claim hears it.
    r"\bhow\s+many\s+(cats|dogs|pets|animals)\s+do\s+i\s+"
    r"(?:have|own|keep|got)\b",
    re.IGNORECASE)

# The schedule in past tense (v1.2.13, gate #10, FIX A4):
# "did I work yesterday?", "was I working Monday?",
# "when did I last work?" The stated schedule is a weekly
# pattern ("Thu–Mon, 12am–8am"), so these are date
# arithmetic over the pattern, not new facts: yesterday's
# weekday decides. The day set is parsed from the schedule
# string itself — a range ("Thu–Mon", "Monday to Friday")
# read inclusively in week order, wrapping past Sunday,
# or the set of individually named days ("Mon, Wed, Fri").
# A schedule that names no weekday ("nights", "varies")
# yields no day set and no past-tense answer: the general
# schedule sentence is the fallback, never a guess.
_PERSONAL_DID_WORK_RE = re.compile(
    r"\b(?:did\s+i\s+(?:work|have\s+work)|was\s+i\s+"
    r"(?:working|at\s+work|on\s+shift|"
    r"scheduled(?:\s+to\s+work)?))"
    r"\s+(?:on\s+)?"
    r"(yesterday|last\s+night|today|tonight|monday|"
    r"tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    re.IGNORECASE)
_PERSONAL_LAST_WORK_RE = re.compile(
    r"\bwhen\s+did\s+i\s+(?:last\s+work|work\s+last)\b",
    re.IGNORECASE)
_DAY_TOKEN_INDEX = {
    "mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3,
    "thur": 3, "thurs": 3, "fri": 4, "sat": 5, "sun": 6}
_DAY_TOKEN_RE = re.compile(
    r"\b(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)"
    r"(?:day)?\b", re.IGNORECASE)
_DAY_RANGE_RE = re.compile(
    r"\b(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)"
    r"(?:day)?\s*(?:-|\bto\b|\bthrough\b|\bthru\b)\s*"
    r"(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)"
    r"(?:day)?\b", re.IGNORECASE)
_WEEKDAY_FULL = {
    "monday": 0, "tuesday": 1, "wednesday": 2,
    "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
_WEEKDAY_NAMES = (
    "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday")


def _schedule_workdays(schedule):
    """The weekday indexes (Mon=0) a stated schedule names,
    or None when it names none (see the block comment
    above _PERSONAL_DID_WORK_RE)."""
    if not schedule:
        return None
    text = str(schedule).lower().replace("–", "-") \
        .replace("—", "-")
    m = _DAY_RANGE_RE.search(text)
    if m:
        start = _DAY_TOKEN_INDEX[m.group(1)]
        end = _DAY_TOKEN_INDEX[m.group(2)]
        days = set()
        d = start
        while True:
            days.add(d)
            if d == end:
                break
            d = (d + 1) % 7
        return days
    days = {_DAY_TOKEN_INDEX[mm.group(1)]
            for mm in _DAY_TOKEN_RE.finditer(text)}
    return days or None


def _past_schedule_answer(profile, low, today=None):
    """The deterministic answer for the past-tense
    schedule questions, or None when the question is
    outside the family, the profile states no schedule,
    or the schedule names no weekdays (the general
    schedule sentence is then the fallback). "Last
    night" is read as yesterday's date — the night that
    just passed belongs to the day it grew out of, which
    is the same convention the claim side documents."""
    schedule = profile.schedule
    if not schedule:
        return None
    if not (_PERSONAL_DID_WORK_RE.search(low)
            or _PERSONAL_LAST_WORK_RE.search(low)):
        return None
    days = _schedule_workdays(schedule)
    if days is None:
        return None
    today = today or datetime.date.today()
    if _PERSONAL_LAST_WORK_RE.search(low):
        for back in range(0, 8):
            d = today - datetime.timedelta(days=back)
            if d.weekday() in days:
                name = _WEEKDAY_NAMES[d.weekday()]
                if back == 0:
                    return (
                        f"Today ({name}) is a work day on "
                        f"your schedule ({schedule}).")
                if back == 1:
                    return (
                        f"Yesterday ({name}) was your last "
                        f"work day on your schedule "
                        f"({schedule}).")
                return (
                    f"Your last work day was {name}, "
                    f"{d.strftime('%B')} {d.day} — your "
                    f"schedule is {schedule}.")
        return None
    word = _PERSONAL_DID_WORK_RE.search(low).group(1).lower()
    if word in ("yesterday", "last night"):
        target = today - datetime.timedelta(days=1)
        label = ("Yesterday" if word == "yesterday"
                 else "Last night")
        when = f"{label} ({_WEEKDAY_NAMES[target.weekday()]})"
        verb = "was"
    elif word in ("today", "tonight"):
        target = today
        when = (f"{'Today' if word == 'today' else 'Tonight'} "
                f"({_WEEKDAY_NAMES[target.weekday()]})")
        verb = "is"
    else:
        want = _WEEKDAY_FULL[word]
        delta = (today.weekday() - want) % 7
        target = today - datetime.timedelta(days=delta)
        when = _WEEKDAY_NAMES[want]
        verb = "is" if delta == 0 else "was"
    if target.weekday() in days:
        return (f"Yes — {when} {verb} a work day on your "
                f"schedule ({schedule}).")
    return (f"No — {when} {verb}n't a work day on your "
            f"schedule ({schedule}).")


# The schedule read FORWARD (v1.2.17, gate #14, FIX
# A3): "how long until my next shift?" is the stated
# weekly pattern read toward the future — the same
# date arithmetic _past_schedule_answer runs backward,
# plus the shift's start time, which the schedule
# string itself states ("Thu–Mon, 12am–8am" starts at
# 12am). The day set comes from _schedule_workdays;
# the start time is the FIRST clock time the string
# names, in am/pm dress ("12am", "8:30 pm") or 24-hour
# dress ("22:00"). A schedule that names no weekdays,
# or no start time (for the shift form), yields no
# answer here: the general schedule sentence is the
# fallback, never a guess. The day-off form needs no
# clock: the next date whose weekday is OUTSIDE the
# stated set is the answer, today included when today
# is already a rest day.
_PERSONAL_NEXT_SHIFT_RE = re.compile(
    r"\bhow\s+long\s+(?:until|till)\s+my\s+next\s+"
    r"(shift|day\s+off)\b"
    # The count dress (v1.2.24, gate #21, FIX
    # A3): "how many days until my next shift?"
    # asks the same forward span in counted
    # units — the answer below names the date
    # and the span, which is the count spoken
    # the schedule's own way.
    r"|\bhow\s+many\s+(?:days?|weeks?|hours?)\s+"
    r"(?:until|till)\s+my\s+next\s+"
    r"(shift|day\s+off)\b",
    re.IGNORECASE)
# The start-anchor dresses (v1.2.28, gate #25,
# FIX A4): "how many minutes till my shift
# starts?", "how long until I clock in again?"
# ask for the same forward span the pattern
# above computes — the time left until the
# next shift BEGINS — wearing the boundary
# verb instead of the word "next". The serve
# is _next_shift_answer's own: the next work
# day's start clock, read against now. (The
# END dress — "how long till my shift ends?"
# — is claimed by the classifier with these,
# but no serve is computed for it here: the
# remainder on the CURRENT shift is
# _shift_length_answer's family, and a span to
# a FUTURE shift's end is not read off the
# pattern in this lane.)
# The bare next-shift dress joins the serve
# (v1.2.33, gate #30, FIX A5): "how many
# hours till i work again" names no clock
# word at all — the span ends at the user's
# working again, which is his next shift's
# start by construction, and the same
# computed answer serves it.
_PERSONAL_SHIFT_START_SPAN_RE = re.compile(
    r"\bhow\s+(?:long|many\s+(?:minutes?|hours?|"
    r"days?|weeks?))\s+(?:until|till|before)\s+"
    r"(?:my\s+(?:next\s+)?shift\s+"
    r"(?:starts?|begins?)|"
    r"i\s+(?:clock\s+in|start|begin)|"
    r"i\s+work\s+again)\b",
    re.IGNORECASE)
_SCHEDULE_START_AMPM_RE = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", re.IGNORECASE)
_SCHEDULE_START_24H_RE = re.compile(r"\b(\d{1,2}):(\d{2})\b")


def _schedule_start_time(schedule):
    """The shift start time a stated schedule names —
    its first clock time — or None when it names none
    (see the block comment above _PERSONAL_NEXT_SHIFT_RE)."""
    if not schedule:
        return None
    text = str(schedule)
    m = _SCHEDULE_START_AMPM_RE.search(text)
    if m:
        hour = int(m.group(1)) % 12
        if m.group(3).lower() == "pm":
            hour += 12
        return datetime.time(hour, int(m.group(2) or 0))
    m = _SCHEDULE_START_24H_RE.search(text)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
        if hour <= 23 and minute <= 59:
            return datetime.time(hour, minute)
    return None


def _humanize_until(delta) -> str:
    """A timedelta as a rough spoken span — "2 days
    and 3 hours", "5 hours and 20 minutes", "40
    minutes" — whole units only, largest first."""
    minutes = int(delta.total_seconds() // 60)
    days, rem = divmod(minutes, 24 * 60)
    hours, mins = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days} day{'s' if days != 1 else ''}")
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if mins and not days:
        parts.append(f"{mins} minute{'s' if mins != 1 else ''}")
    return " and ".join(parts) if parts else "less than a minute"


def _next_shift_answer(profile, low, now=None):
    """The deterministic answer for "how long until my
    next shift / day off?", or None when the question
    is outside the family, the profile states no
    schedule, or the pattern doesn't parse (the general
    schedule sentence is then the fallback)."""
    m = _PERSONAL_NEXT_SHIFT_RE.search(low)
    if m:
        # Either dress's capture: the span form's
        # group 1, the count form's group 2
        # (v1.2.24).
        _target = m.group(1) or m.group(2)
    elif _PERSONAL_SHIFT_START_SPAN_RE.search(low):
        # The start-anchor dresses (v1.2.28): the
        # span to the next shift's start, computed
        # by the shift branch below.
        _target = "shift"
    else:
        return None
    schedule = profile.schedule
    if not schedule:
        return None
    days = _schedule_workdays(schedule)
    if days is None:
        return None
    now = now or datetime.datetime.now()
    if _target.lower().startswith("day"):
        for offset in range(0, 8):
            d = now.date() + datetime.timedelta(days=offset)
            if d.weekday() in days:
                continue
            name = _WEEKDAY_NAMES[d.weekday()]
            if offset == 0:
                return (
                    f"Today ({name}) is a day off on your "
                    f"schedule ({schedule}).")
            when = "Tomorrow" if offset == 1 else name
            return (
                f"Your next day off is {when}, "
                f"{d.strftime('%B')} {d.day} on your "
                f"schedule ({schedule}).")
        return None
    start = _schedule_start_time(schedule)
    if start is None:
        return None
    for offset in range(0, 9):
        d = now.date() + datetime.timedelta(days=offset)
        if d.weekday() not in days:
            continue
        cand = datetime.datetime.combine(d, start)
        if cand <= now:
            continue
        name = _WEEKDAY_NAMES[d.weekday()]
        clock = cand.strftime("%I:%M %p").lstrip("0")
        return (
            f"Your next shift is {name}, "
            f"{d.strftime('%B')} {d.day} at {clock} — "
            f"that's in about {_humanize_until(cand - now)} "
            f"on your schedule ({schedule}).")
    return None


# The schedule's own LENGTH and the time LEFT on it
# (v1.2.18, gate #15, FIX A3): the stated pattern
# names both ends of the shift ("Thu–Mon, 12am–8am"),
# so "how long is my shift?" is subtraction over the
# string itself, and "how long do I have left on my
# shift?" / "when do I get off?" are the same window
# read against the clock. The end time is the SECOND
# clock the string names; the length wraps midnight
# (an 8pm–4am shift is 8 hours, not -16). A pattern
# that names fewer than two clocks yields no computed
# answer here: the general schedule sentence is the
# fallback, never a guess. The time-left answer
# speaks only when the user is ON a shift right now
# (today's window, or yesterday's still running past
# midnight); off shift it stays silent and the
# stated schedule sentence serves, rather than a
# fabricated countdown to a shift that hasn't begun.
_PERSONAL_SHIFT_LENGTH_RE = re.compile(
    r"\bhow\s+long\s+is\s+my\s+(?:shift|"
    r"work\s*day|workday)\b"
    # The count dress (v1.2.24, gate #21, FIX
    # A3): "how many hours is my shift?" asks
    # the same subtraction in counted units —
    # the length is one fact, and the serve
    # below speaks it the same way ("Your shift
    # is 8 hours …"), the counted unit already
    # the span's own largest unit.
    r"|\bhow\s+many\s+(?:hours?|minutes?)\s+"
    r"is\s+my\s+(?:shift|work\s*day|workday)\b",
    re.IGNORECASE)
_PERSONAL_SHIFT_LEFT_RE = re.compile(
    r"\bhow\s+(?:long|much\s+longer)\s+do\s+i\s+"
    r"have\s+left\b"
    r"|\bhow\s+much\s+longer\b[^.?!]*\bmy\s+shift\b"
    r"|\bwhen\s+do\s+i\s+get\s+off"
    r"(?:\s+(?:work|my\s+shift|tonight|today))?"
    r"\s*\??\s*$"
    # The count dress (v1.2.22, gate #19, FIX
    # A8): the remainder asked as a count of
    # units — "how many hours till I get off?",
    # "how many hours left on my shift?", "how
    # many minutes do I have left?" The answer
    # is the same span _shift_time_left_answer
    # already computes, spoken the same way; the
    # counted unit changes the question's shape,
    # not its fact.
    r"|\bhow\s+many\s+(?:hours?|minutes?)\s+"
    r"(?:till|until|before)\s+i\s+get\s+off\b"
    r"|\bhow\s+many\s+(?:hours?|minutes?)\s+"
    r"(?:left|remaining)\b[^.?!]*\bmy\s+shift\b"
    r"|\bhow\s+many\s+(?:hours?|minutes?)\s+"
    r"do\s+i\s+have\s+left\b",
    re.IGNORECASE)


def _schedule_end_time(schedule):
    """The shift END a stated schedule names — its
    second clock time — or None when it names fewer
    than two (see the block comment above)."""
    if not schedule:
        return None
    text = str(schedule)
    matches = _SCHEDULE_START_AMPM_RE.findall(text)
    if len(matches) >= 2:
        hour = int(matches[1][0]) % 12
        if matches[1][2].lower() == "pm":
            hour += 12
        return datetime.time(hour, int(matches[1][1] or 0))
    matches = _SCHEDULE_START_24H_RE.findall(text)
    if len(matches) >= 2:
        hour, minute = int(matches[1][0]), int(matches[1][1])
        if hour <= 23 and minute <= 59:
            return datetime.time(hour, minute)
    return None


def _schedule_shift_minutes(schedule):
    """The length of one shift in minutes, from the
    stated start and end clocks, wrapping midnight —
    or None when either clock is missing or the two
    are the same (a zero-length reading is a parse
    failure, not a fact)."""
    start = _schedule_start_time(schedule)
    end = _schedule_end_time(schedule)
    if start is None or end is None:
        return None
    mins = (end.hour * 60 + end.minute) \
        - (start.hour * 60 + start.minute)
    mins %= 24 * 60
    return mins or None


def _shift_length_answer(profile, low):
    """The deterministic answer for "how long is my
    shift?", or None outside the family / when the
    pattern names no end clock."""
    if not _PERSONAL_SHIFT_LENGTH_RE.search(low):
        return None
    schedule = profile.schedule
    if not schedule:
        return None
    mins = _schedule_shift_minutes(schedule)
    if mins is None:
        return None
    span = _humanize_until(
        datetime.timedelta(minutes=mins))
    return (f"Your shift is {span} on your schedule "
            f"({schedule}).")


def _shift_time_left_answer(profile, low, now=None):
    """The deterministic answer for the time-remaining
    family ("how long do I have left on my shift?",
    "how much longer on my shift?", "when do I get
    off?"), or None outside the family, when the
    pattern doesn't parse, or when the user is not on
    a shift at `now` (the stated schedule sentence is
    then the serve — see the block comment above)."""
    if not _PERSONAL_SHIFT_LEFT_RE.search(low):
        return None
    schedule = profile.schedule
    if not schedule:
        return None
    days = _schedule_workdays(schedule)
    start = _schedule_start_time(schedule)
    mins = _schedule_shift_minutes(schedule)
    if days is None or start is None or mins is None:
        return None
    now = now or datetime.datetime.now()
    get_off = bool(re.search(
        r"\bwhen\s+do\s+i\s+get\s+off\b", low))
    for offset in (-1, 0):
        d = now.date() + datetime.timedelta(days=offset)
        if d.weekday() not in days:
            continue
        win_start = datetime.datetime.combine(d, start)
        win_end = win_start + datetime.timedelta(
            minutes=mins)
        if win_start <= now < win_end:
            clock = win_end.strftime("%I:%M %p") \
                .lstrip("0")
            left = _humanize_until(win_end - now)
            if get_off:
                return (
                    f"You get off at {clock} — about "
                    f"{left} from now on your schedule "
                    f"({schedule}).")
            return (
                f"You have about {left} left on your "
                f"shift — you get off at {clock} "
                f"({schedule}).")
    return None


# The schedule's START (v1.2.22, gate #19, FIX
# A3): the stated pattern names the shift's first
# clock outright ("Thu–Mon, 12am–8am" starts at
# 12am — the same first clock _next_shift_answer
# reads for its arithmetic), so "what time does
# my shift start?", "what time do I start
# work?", and "when do I start?" are served from
# the string itself, never from a search. A
# pattern that names no clock yields no answer
# here: the general schedule sentence (which
# carries these forms as its fallback in
# _PERSONAL_SCHEDULE_QUESTION_RE) is the serve,
# never a guess.
_PERSONAL_SHIFT_START_RE = re.compile(
    r"\bwhat\s+time\s+(?:does|do)\s+"
    r"(?:my\s+(?:next\s+)?shift|i)\s+"
    r"(?:start|begin)\b"
    r"|\bwhat\s+time\s+do\s+i\s+(?:start|begin)\b"
    r"|\bwhen\s+(?:do|does)\s+i\s+(?:start|begin)\b",
    re.IGNORECASE)


def _shift_start_answer(profile, low):
    """The deterministic answer for the start-time
    family ("what time does my shift start?" and
    its dresses), or None outside the family, when
    the profile states no schedule, or when the
    schedule names no start clock."""
    if not _PERSONAL_SHIFT_START_RE.search(low):
        return None
    schedule = profile.schedule
    if not schedule:
        return None
    start = _schedule_start_time(schedule)
    if start is None:
        return None
    clock = datetime.datetime.combine(
        datetime.date(2000, 1, 1), start) \
        .strftime("%I:%M %p").lstrip("0")
    return (f"Your shift starts at {clock} on "
            f"your schedule ({schedule}).")


# The schedule's END (v1.2.24, gate #21, FIX
# A8): the mirror of the START serve above.
# P6d claimed the start dress in v1.2.22 and
# this lane served the stated first clock; the
# END dress — "what time does my shift end?",
# "what time do I end work?", "when does my
# shift end?" — had no serve at all, and gate
# #21 watched it web-searched for the second
# clock the same pattern states ("12am–8am"
# ends at 8am — the same second clock
# _schedule_end_time reads for the length).
# The family is completed symmetrically: the
# stated end clock serves here, and the
# general schedule branch below carries the
# same forms as its fallback, so a pattern
# naming no end clock still serves the stated
# schedule sentence rather than nothing. The
# on-shift get-off forms keep their own serve
# (_shift_time_left_answer, checked earlier):
# this family is the pattern's end clock, not
# today's remainder.
_PERSONAL_SHIFT_END_RE = re.compile(
    r"\bwhat\s+time\s+(?:does|do)\s+"
    r"(?:my\s+(?:next\s+)?shift|i)\s+"
    r"(?:end|finish)\b"
    r"|\bwhat\s+time\s+do\s+i\s+(?:end|finish)\b"
    r"|\bwhen\s+(?:do|does)\s+"
    r"(?:i|my\s+(?:next\s+)?shift)\s+"
    r"(?:end|finish)\b"
    # The GET-OFF dress of the same end (v1.2.25,
    # gate #22, FIX A4): "what time do I get off
    # tonight?" asks for this same second clock in
    # the get-off's own words — the when-dress has
    # been served by the time-left lane since
    # v1.2.18, but the what-time dress had no
    # serve at all and the turn researched. It
    # serves the stated end clock here, like the
    # end/finish dresses above.
    r"|\bwhat\s+time\s+(?:do|does)\s+"
    r"(?:i|my\s+(?:next\s+)?shift)\s+"
    r"get\s+off\b",
    re.IGNORECASE)


def _shift_end_answer(profile, low):
    """The deterministic answer for the end-time
    family ("what time does my shift end?" and
    its dresses), or None outside the family,
    when the profile states no schedule, or when
    the schedule names no end clock."""
    if not _PERSONAL_SHIFT_END_RE.search(low):
        return None
    schedule = profile.schedule
    if not schedule:
        return None
    end = _schedule_end_time(schedule)
    if end is None:
        return None
    clock = datetime.datetime.combine(
        datetime.date(2000, 1, 1), end) \
        .strftime("%I:%M %p").lstrip("0")
    return (f"Your shift ends at {clock} on "
            f"your schedule ({schedule}).")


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
    # The middle name (v1.2.12, gate #9, FIX A3): served
    # from the name field's own middle token(s) — the
    # field states it outright. Checked FIRST and closed:
    # a two-token name states no middle name, and the
    # honest result is None (the don't-know path), never
    # the full-name answer to a question that asked for
    # the middle.
    if _PERSONAL_MIDDLE_NAME_QUESTION_RE.search(low):
        tokens = (profile.name or "").split()
        if len(tokens) >= 3:
            return (
                f"Your middle name is "
                f"{' '.join(tokens[1:-1])}.")
        return None
    asked_name = bool(_PERSONAL_NAME_QUESTION_RE.search(low))
    asked_home = bool(_PERSONAL_HOME_QUESTION_RE.search(low))
    if asked_name or asked_home:
        facts = profile.identity_facts()
        if not facts:
            return None
        name, location = facts
        answer = None
        if asked_name and asked_home:
            if name and location:
                answer = f"You're {name}, and you live in {location}."
            elif name:
                answer = f"You're {name}."
            elif location:
                answer = f"You live in {location}."
        elif asked_name:
            answer = f"You're {name}." if name else None
        else:
            answer = f"You live in {location}." if location else None
        # The composed triple (v1.2.18, gate #15, FIX
        # A1): a turn that asks the job ALONGSIDE the
        # name or the home ("who am I, where do I
        # live, and what do I do?") gets the job
        # sentence appended — through v1.2.17 this
        # branch returned first, the job clause fell
        # out of the facts serve entirely, and the
        # clause machinery researched it. A job-only
        # turn never reaches this branch and is served
        # by the job branch below, unchanged.
        if answer is not None and profile.job and \
                _PERSONAL_JOB_QUESTION_RE.search(low):
            answer += f" Your job is {profile.job}."
        return answer
    # The past-tense schedule (v1.2.13, gate #10, FIX
    # A4): date arithmetic over the stated pattern,
    # checked before the general schedule branch — the
    # general pattern now carries the past-tense forms
    # too, as the fallback for a schedule whose days
    # don't parse, and the specific answer must win when
    # it can be computed.
    _past = _past_schedule_answer(profile, low)
    if _past is not None:
        return _past
    # The schedule read forward (v1.2.17, gate #14,
    # FIX A3): "how long until my next shift?" — the
    # computed answer wins when the pattern parses;
    # the general schedule branch below carries the
    # same forms as its fallback, so an unparseable
    # pattern still serves the stated schedule sentence
    # rather than nothing.
    _next = _next_shift_answer(profile, low)
    if _next is not None:
        return _next
    # The schedule's length and the time left on it
    # (v1.2.18, gate #15, FIX A3): computed from the
    # stated pattern's two clocks when they parse;
    # the general schedule branch below carries the
    # same forms as its fallback.
    _length = _shift_length_answer(profile, low)
    if _length is not None:
        return _length
    _left = _shift_time_left_answer(profile, low)
    if _left is not None:
        return _left
    # The schedule's start (v1.2.22, gate #19,
    # FIX A3): the stated start clock, computed
    # from the pattern's first named time when it
    # parses; the general schedule branch below
    # carries the same forms as its fallback.
    _start = _shift_start_answer(profile, low)
    if _start is not None:
        return _start
    # The schedule's end (v1.2.24, gate #21,
    # FIX A8): the stated end clock, mirroring
    # the start serve above; the general
    # schedule branch below carries the same
    # forms as its fallback.
    _end = _shift_end_answer(profile, low)
    if _end is not None:
        return _end
    # Schedule before job: "what's my work schedule?" carries both
    # words, and the schedule is what was asked.
    if _PERSONAL_SCHEDULE_QUESTION_RE.search(low):
        if profile.schedule:
            return f"Your work schedule is {profile.schedule}."
        return None
    if _PERSONAL_JOB_QUESTION_RE.search(low):
        return f"Your job is {profile.job}." if profile.job else None
    # The pet count (v1.2.12, gate #9, FIX A3): the length
    # of the stated list for the kind asked — "how many
    # cats do I have?" is 3 when the Cats line names
    # three. Checked before the name patterns (the count
    # question names no names). An unstated kind is None,
    # the honest don't-know, never a guessed zero.
    _count_m = _PERSONAL_PET_COUNT_QUESTION_RE.search(low)
    if _count_m:
        _kind = _count_m.group(1).lower()
        if _kind == "cats":
            _names, _noun = profile.cats, "cat"
        elif _kind == "dogs":
            _names, _noun = profile.dogs, "dog"
        else:
            _names, _noun = profile.pets, "pet"
        if not _names:
            return None
        _n = len(_names)
        return f"You have {_n} {_noun}{'s' if _n != 1 else ''}."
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
