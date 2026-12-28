"""v1.2.24 — gate #21's Claim A prescription.

FIX A1 (bare attitude): A19's attitude frame
required a trailing reason clause ("do you
judge me FOR venting?"), and gate #21 walked
the same question bare — "do you judge me?",
"do you SECRETLY judge me?", "do you resent
me?", "do you blame me?" — all researched. The
claim is now the construction itself: second
person subject + attitude verb + first person
object, the verb slot OPEN (any word standing
in the verb's chair of this frame is being
used as an attitude verb, because the frame's
other two chairs fix the reading — the tests
below pin the mechanism honestly with a
nonsense verb, "floob", which no list contains
and the frame still claims). Up to two
pre-verb words (adverbs) are welcome, none of
them a pronoun or determiner, so a third
party can never slip into the subject's chair.

FIX A2 (precedence audited across ALL task
labels): v1.2.23's fact-question precedence
outvoted the writing and planning labels, and
gate #21 found the same disease one lane over
— "what's the code for Denver's noise
ordinance?" classified CODING on the bare
"code for" keyword and its lookup was vetoed.
The precedence now carries two more arms (a
reference fact in noun dress — "the <code /
law / ordinance / equation / list / sum /
area> of / for / in …" — and an office-holder
in role dress, "who is the <commander / mayor
/ founder> of …?"), the past-tense arm hears
"took / photographed", and the material
refusal covers "this photo / picture / image".
One fact-question control is pinned per label
below. The audit also found the refusal's own
false positive: the file-reference patterns
match the bare words "the code" (the user's
codebase), so the ordinance question read as
a turn about an uploaded file and the
precedence refused itself before any arm ran;
the refusal now steps aside for exactly the
world-code case (a fact-noun question whose
code's object is a place in possessive dress
or a legal noun), and every other file
reference refuses as before. Genuine
production and material turns keep their
lanes, pinned as negative controls.

FIX A3 (durations keyed on the personal
anchor): "how many hours is my shift?" (the
count dress of the shift's LENGTH) and "how
many days till payday?" (a count anchored to
the pay cycle) both researched. The claim is
now the anchor — a span ending at the user's
own shift, next shift / day off, or payday is
his in every dress (span or count). The
shift-length count is served by the same
subtraction as its how-long form; the
next-shift count by the forward arithmetic;
payday has no deterministic date in the
profile, so the claim is the bar and the
facts lane answers honestly from context.

FIX A4 (monitoring clause protection): "let
me know when it's 8" spawned a background
RESEARCH job on the extracted clause "it's
8" — the user was told "I'm researching
\"it's 8\" in the background". The background
phrases now split into JOB phrases (in the
background, while I talk, keep working on
that) and NOTIFY phrases (let me know when,
tell me when it's done): a notify phrase
standing alone is a MONITORING ask, its
"when" clause a CONDITION (a subject in a
state), never a job — the extractor returns
None for it, the clause guard treats a bare
condition clause as never-standalone (the
rhetorical tags' class), and the A20 family
claims the frame so the chat lane accepts
it. A notify phrase riding a real job still
extracts the job. Wake-me finding (checked,
not fixed — see TestMonitoringFrame): the
product has NO timer/alarm tool; the only
time-related tool is set_reminder, which
records a note (and an immediate toast on
Windows) and schedules nothing. "Wake me at
7" therefore stays what gate #21 found it:
accepted in the chat lane, no tool fired —
there is no trigger to fix.

FIX A5 (P21 bare dress): own-artifact recall
heard the name-of and did-I-call dresses;
"what was that beat I made last week
called?" and "what was that song I made
about the road?" researched. The claim is
the first-person creation marker behind a
demonstrative artifact, in every dress.

FIX A6 (P20 habitual activity): the habit
frames heard only the bare verb "do"; "what
do I always order at FreshMart?", "what do I
usually get at the shop?" researched. The
claim is first-person subject + frequency
adverb + ANY verb; the subject is the
discriminator (third-person habit asks about
the world keep their lookup).

FIX A7 (permission openers, A21): "can I
vent for a sec?", "can I ask you something?",
"can I tell you something?", "can I run
something by you?" researched. The opener
construction — permission modal + first
person + a social/communicative verb with
the assistant or an indefinite something as
its object — claims conversational. The verb
class is the discriminator ("can I get a
refund at Walmart?" keeps its lookup), and
an embedded full question keeps its own
path ("can I ask you what time the store
closes?" still researches).

FIX A8 (schedule symmetry, P6e): the
what-time dress served the shift's START
(v1.2.22) but not its END — "what time does
my shift end (again)?" researched. The end
dress now claims (P6e) and serves the stated
end clock from core/profile.py, mirroring
the start serve, with the schedule sentence
as the unparseable-pattern fallback.

FIX A9 (social-evaluative too-frame, A22):
"is 3am too late to text Jesta?" researched
while its advice-dress sibling ("should I
text Jesta back?") stayed home. The
evaluative frame (a time or "it" + too late
/ early / much / soon) closed by a personal
social action (text / call / message a
person in the user's life) claims
conversational; a world-logistics act ("is
it too late to book a flight?") keeps its
lookup. The time slot reads time TOKENS
(digits, am/pm) because the classifier's
normalized view reduces "3am" to "am" — the
frame hears both dresses.
"""

import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.agent import LuminAgent  # noqa: E402
from core.profile import (  # noqa: E402
    parse_user_profile, personal_facts_answer)

FAKE_MODELS = ["llama3.2:3b", "llama3.1:8b", "dolphin3",
               "qwen2.5vl:7b"]
PERSONA_FRIEND = (
    "Course I'm your friend — I'm your bro. "
    "I got you, same as always.")
RESEARCH_SENTINEL = "RESEARCH PIPELINE WAS ENTERED"

SEED_IDENTITY = (
    "# IDENTITY.md\n\n"
    "- **Name:** Nova\n"
    "- **Vibe:** Funny, warm, strong, street-smart bro — casual, "
    "loose, relaxed, confident and direct.\n")
SEED_USER = (
    "# USER.md\n\n"
    "- **Name**: Jordan Ellis Parker\n"
    "- **Location**: Denver, Colorado\n"
    "- **Job**: Night shift at a coffee shop\n"
    "- **Schedule:** Thu–Mon, 12am–8am\n"
    "- **Cats**: Whiskers, Biscuit, Mochi\n")
SEED_MEMORY = (
    "# MEMORY.md\n\n"
    "## Who Jordan is\n"
    "- Jordan Ellis Parker, 31, Denver. Builds applications. "
    "Works nights Thu-Mon 12am-8am at a coffee shop. "
    "Cats: Whiskers and twin sons Biscuit and Mochi.\n")


def _make_agent(temp_dir, seed=True):
    _prev_cwd = os.getcwd()
    os.chdir(temp_dir)
    try:
        agent = LuminAgent(
            memory_file=os.path.join(
                temp_dir, "agent_memory.json"))
    finally:
        os.chdir(_prev_cwd)
    config_path = os.path.join(temp_dir, "agent_config.json")
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump({"assistant_name": "Nova"}, f)
    agent.config_path = config_path
    agent.config = {"assistant_name": "Nova"}
    agent.assistant_name = "Nova"
    agent.user_system_prompt = ""
    agent.force_model = None
    agent.tts_enabled = False
    agent.base_dir = temp_dir
    ctx_dir = os.path.join(temp_dir, "lumin_context")
    os.makedirs(ctx_dir, exist_ok=True)
    if seed:
        for name, text in (
                ("IDENTITY.md", SEED_IDENTITY),
                ("USER.md", SEED_USER),
                ("MEMORY.md", SEED_MEMORY),
                ("RULES.md", "# RULES.md\n")):
            with open(os.path.join(ctx_dir, name), "w",
                      encoding="utf-8") as f:
                f.write(text)
    agent.ollama_client = MagicMock()
    agent._fetch_local_models = \
        lambda *a, **k: list(FAKE_MODELS)
    agent.local_models = list(FAKE_MODELS)
    agent._test_base_dir = temp_dir
    research_calls = []

    def _record_research(query, model):
        research_calls.append(query)
        return RESEARCH_SENTINEL
    agent._handle_grounded_research_query = _record_research
    return agent, research_calls


def _as_text(result):
    if isinstance(result, str):
        return result
    try:
        return str(result["output"])
    except Exception:
        return str(result)


def _run_full(agent, query, responder=None):
    responder = responder or (lambda p, s, m: PERSONA_FRIEND)

    def fake_generate(prompt, system_instruction, model,
                      **kwargs):
        return responder(
            prompt, system_instruction or "", model)

    agent.ollama_client.generate_content.side_effect = \
        fake_generate
    gov_ok = patch.object(
        agent.resource_governor, "is_model_allowed",
        return_value=(True, "OK"))
    gov_filter = patch.object(
        agent.resource_governor, "filter_allowed_models",
        side_effect=lambda c: list(c))
    out = io.StringIO()
    _prev_cwd = os.getcwd()
    os.chdir(getattr(agent, "_test_base_dir", _prev_cwd))
    try:
        with gov_ok, gov_filter, redirect_stdout(out):
            result = _as_text(agent.process_query(query))
    finally:
        os.chdir(_prev_cwd)
    return result


class _AgentCase(unittest.TestCase):
    def setUp(self):
        self._env = patch.dict(
            os.environ, {"LUMIN_DISABLE_LOCAL_TTS": "1"})
        self._env.start()
        self.addCleanup(self._env.stop)
        self.temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_dir, True)
        self.agent, self.research_calls = _make_agent(
            self.temp_dir)

    def _fresh_first_turn(self, q):
        """A brand-new agent's first turn (the gate's
        exact setup): returns (result, research)."""
        td = tempfile.mkdtemp()
        try:
            agent, research = _make_agent(td)
            result = _run_full(agent, q)
            return result, research
        finally:
            shutil.rmtree(td, True)

    def assertChat(self, q):
        result, research = self._fresh_first_turn(q)
        self.assertEqual(research, [], q)
        self.assertNotEqual(result, RESEARCH_SENTINEL, q)
        return result

    def assertResearch(self, q):
        result, research = self._fresh_first_turn(q)
        self.assertTrue(research, q)
        return result


class TestBareAttitude(_AgentCase):
    """FIX A1 — the bare attitude form: do-you +
    attitude verb + me, no tail required, the
    verb slot open by construction."""

    def test_gate21_failures_claim(self):
        for q in (
                "do you secretly judge me?",
                "do you judge me?",
                "do you resent me?",
                "do you blame me?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_verb_slot_is_open_by_construction(self):
        # The mechanism, pinned honestly: the claim
        # is the FRAME (second-person subject, a
        # verb, first-person object), not a verb
        # list — a nonsense verb no list contains
        # claims in the frame's chair, with and
        # without an adverb.
        for q in (
                "do you floob me?",
                "do you ever floob me?",
                "do you secretly floob me?"):
            with self.subTest(q=q):
                low = self.agent.\
                    _normalize_for_classification(q)
                self.assertTrue(
                    self.agent._assistant_question_structure(
                        low,
                        self.agent.
                        _assistant_reference_names()), q)
                self.assertChat(q)

    def test_tailed_form_still_claims(self):
        self.assertChat("do you judge me for venting?")

    def test_embedded_third_party_subject_not_this_frame(self):
        # "do you think he likes me?" carries a
        # third-person subject inside it; the bare
        # frame's pre-verb words may not be
        # pronouns, so the frame itself must not
        # be what claims it (its own families hear
        # it — the turn stays home either way).
        low = self.agent._normalize_for_classification(
            "do you think he likes me?")
        self.assertFalse(bool(re.search(
            r"\bdo\s+you\s+"
            r"(?:(?!(?:i|you|he|she|it|we|they|"
            r"me|my|your|his|her|their|the|a|an)\b)"
            r"[a-z]+\s+){0,2}?"
            r"[a-z]+\s+me\b", low)))
        self.assertChat("do you think he likes me?")


class TestTaskLaneAudit(_AgentCase):
    """FIX A2 — one fact-question control per
    task label: the label may stand, the fact
    question's search is served anyway."""

    # (question, label the classifier must give
    # or a label the audit accepts, served?)
    FACT_CONTROLS = (
        ("what's the code for Denver's noise "
         "ordinance?", "coding"),
        ("who wrote 'The Story of My Life'?", None),
        ("how much is a plane ticket to Tokyo?",
         "planning"),
        ("what is the equation for the area of a "
         "circle?", "math"),
        ("what's the sum of the angles in a "
         "triangle?", "math"),
        ("who founded YouTube?", "browsing"),
        ("who is the commander of the Denver "
         "police department?", "system"),
        ("what's on the list of endangered "
         "species?", "file_ops"),
        ("who took the most famous photo of the "
         "moon landing?", "image_analysis"),
        ("what year was the glock 19 released?",
         "uncensored_writing"),
    )

    def test_fact_question_control_per_label(self):
        for q, want_task in self.FACT_CONTROLS:
            with self.subTest(q=q):
                task = self.agent._classify_query_task(q)
                if want_task is not None:
                    self.assertEqual(task, want_task, q)
                self.assertTrue(
                    self.agent._needs_factual_search(
                        q, task), q)

    def test_coding_door_researches_at_turn_level(self):
        self.assertResearch(
            "what's the code for Denver's noise "
            "ordinance?")

    def test_negative_controls_keep_their_lanes(self):
        # Material, production, and local-state
        # turns: the precedence refuses, the veto
        # stands, no search is served.
        for q in (
                "what does this document say about "
                "the mayor?",
                "what does this function do?",
                "who took this photo?",
                "how many files are in my downloads "
                "folder?",
                "code me a reminder app",
                "write a poem about my cats",
                "plan my trip to Tokyo",
                "calculate 15 percent of 200 for me"):
            with self.subTest(q=q):
                task = self.agent._classify_query_task(q)
                self.assertFalse(
                    self.agent._needs_factual_search(
                        q, task), q)

    def test_world_code_exception_is_narrow(self):
        # The uploaded-file refusal still refuses
        # a genuine material turn that merely
        # contains "the code": a this-material
        # reference stands behind the exception.
        self.assertFalse(
            self.agent._fact_question_precedence(
                "what's the code for this function?"))


class TestCountDurations(_AgentCase):
    """FIX A3 — count durations keyed on the
    personal anchor."""

    def test_count_shift_length_serves(self):
        result = self.assertChat(
            "how many hours is my shift?")
        self.assertIn("Your shift is 8 hours", result)

    def test_count_until_next_shift_serves(self):
        result = self.assertChat(
            "how many days until my next shift?")
        self.assertIn("Your next shift is", result)

    def test_count_until_next_day_off_serves(self):
        result = self.assertChat(
            "how many days until my next day off?")
        self.assertIn("day off", result)

    def test_payday_count_claims(self):
        # No deterministic payday date exists in
        # the profile: the claim is the bar, and
        # the turn is answered from context, never
        # from the web.
        self.assertChat("how many days till payday?")
        self.assertChat("how many days until my payday?")
        self.assertChat("how long till payday?")

    def test_world_count_discriminator_researches(self):
        self.assertResearch(
            "how many days until the store opens?")

    def test_profile_level_serves(self):
        profile = parse_user_profile(SEED_USER)
        self.assertEqual(
            personal_facts_answer(
                profile, "how many hours is my shift?"),
            "Your shift is 8 hours on your schedule "
            "(Thu–Mon, 12am–8am).")


class TestMonitoringFrame(_AgentCase):
    """FIX A4 — the monitoring frame: a notify
    phrase standing alone is not a background
    job, and its condition clause is never an
    extracted lookup."""

    def test_gate21_failure_no_research(self):
        result, research = self._fresh_first_turn(
            "let me know when it's 8")
        self.assertEqual(research, [])
        self.assertNotIn("researching", result)

    def test_extractor_refuses_monitoring_forms(self):
        for q in (
                "let me know when it's 8",
                "let me know when the package arrives",
                "tell me when it's done"):
            with self.subTest(q=q):
                self.assertIsNone(
                    self.agent._extract_background_request(
                        q), q)

    def test_notify_riding_a_job_still_extracts(self):
        req = self.agent._extract_background_request(
            "research quantum computers and let me "
            "know when it's done")
        self.assertIsNotNone(req)
        self.assertEqual(req["kind"], "research")
        self.assertIn("quantum computers",
                      req["query"])

    def test_pinned_background_behaviors_intact(self):
        req = self.agent._extract_background_request(
            "research quantum computers in the "
            "background")
        self.assertEqual(
            req, {"kind": "research",
                  "query": "quantum computers"})
        req = self.agent._extract_background_request(
            "pull llama3.2:3b in the background")
        self.assertEqual(
            req, {"kind": "model_pull",
                  "model": "llama3.2:3b"})
        self.assertEqual(
            self.agent._extract_background_request(
                "keep working on that"),
            {"kind": "empty"})
        self.assertIsNone(
            self.agent._extract_background_request(
                "research quantum computers"))

    def test_condition_clause_unit_set(self):
        for text in ("it's 8", "it is done",
                     "you're finished",
                     "the package arrives"):
            with self.subTest(text=text):
                self.assertTrue(
                    self.agent._is_condition_clause(
                        text), text)
        for text in ("quantum computers",
                     "cheap flights",
                     "pull the model"):
            with self.subTest(text=text):
                self.assertFalse(
                    self.agent._is_condition_clause(
                        text), text)

    def test_monitoring_frame_claims(self):
        low = self.agent._normalize_for_classification(
            "let me know when it's 8")
        self.assertTrue(
            self.agent._assistant_question_structure(
                low,
                self.agent._assistant_reference_names()))
        self.assertTrue(
            self.agent._is_monitoring_frame(
                "let me know when it's 8"))
        # A store-hours remainder is ALSO a condition
        # clause by construction ("the store opens" =
        # a subject in a state), so the frame helper
        # hears it and the extractor refuses it as a
        # job too: the whole notify-alone family is
        # monitoring, accepted in the chat lane, and
        # no background research is spawned on the
        # clause — the same treatment as the clock
        # form, pinned below. (The A20 dress claims
        # only the it-state forms for the
        # conversational STRUCTURE; the monitoring
        # refusal at the extractor is the wider one.)
        result, research = self._fresh_first_turn(
            "let me know when the store opens")
        self.assertEqual(research, [])
        self.assertNotIn("researching", result)

    def test_no_timer_or_alarm_tool_exists(self):
        # The wake-me finding, pinned as a fact
        # about the product: the registry carries
        # NO timer/alarm tool — set_reminder only
        # records a note — so "wake me at 7" has
        # no trigger to fix and stays a chat-lane
        # acceptance (no research, no tool).
        tools = set(self.agent.tool_registry.tools)
        self.assertIn("set_reminder", tools)
        for name in tools:
            self.assertNotIn("alarm", name)
            self.assertNotIn("timer", name)
            self.assertNotIn("wake", name)
        self.assertChat("wake me at 7")


class TestOwnArtifactBareDress(_AgentCase):
    """FIX A5 — P21's bare dress."""

    def test_gate21_failures_claim(self):
        for q in (
                "what was that beat I made last "
                "week called?",
                "what was that song I made about "
                "the road?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_name_of_dress_still_claims(self):
        self.assertChat(
            "what was the name of that song I made "
            "about the road?")

    def test_third_party_maker_researches(self):
        self.assertResearch(
            "what was that song they played at "
            "the wedding?")


class TestHabitActivity(_AgentCase):
    """FIX A6 — P20's habitual-activity dress."""

    def test_gate21_failures_claim(self):
        for q in (
                "what do I always order at "
                "FreshMart?",
                "what do I usually get at the shop?",
                "what do I always watch on my days "
                "off?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_bare_do_dress_still_claims(self):
        self.assertChat(
            "what do I usually do on my days off?")

    def test_third_person_subject_researches(self):
        self.assertResearch(
            "what do people usually do in Japan?")


class TestPermissionOpeners(_AgentCase):
    """FIX A7 — A21, the permission opener."""

    def test_gate21_failures_claim(self):
        for q in (
                "can I vent for a sec?",
                "can I ask you something?",
                "can I tell you something?",
                "can I run something by you?",
                "mind if I vent?",
                "can I share something with you?",
                "can I get something off my chest?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_policy_discriminator_researches(self):
        self.assertResearch(
            "can I get a refund at Walmart?")

    def test_embedded_question_keeps_its_path(self):
        # The opener frame hears only indefinite
        # objects; a full embedded question inside
        # the ask keeps its own lookup path.
        self.assertResearch(
            "can I ask you what time the store "
            "closes?")


class TestShiftEnd(_AgentCase):
    """FIX A8 — P6e, the schedule's end dress."""

    def test_end_serves_at_turn_level(self):
        for q in (
                "what time does my shift end?",
                "what time does my shift end again?",
                "when does my shift end?"):
            with self.subTest(q=q):
                result = self.assertChat(q)
                self.assertIn(
                    "Your shift ends at 8:00 AM",
                    result)

    def test_profile_level_serve(self):
        profile = parse_user_profile(SEED_USER)
        self.assertEqual(
            personal_facts_answer(
                profile, "what time does my shift "
                "end?"),
            "Your shift ends at 8:00 AM on your "
            "schedule (Thu–Mon, 12am–8am).")

    def test_start_serve_unchanged(self):
        profile = parse_user_profile(SEED_USER)
        self.assertEqual(
            personal_facts_answer(
                profile, "what time does my shift "
                "start?"),
            "Your shift starts at 12:00 AM on "
            "your schedule (Thu–Mon, 12am–8am).")

    def test_world_end_discriminator_researches(self):
        self.assertResearch(
            "what time does the store close?")


class TestSocialEvaluativeToo(_AgentCase):
    """FIX A9 — A22, the social-evaluative
    too-frame."""

    def test_gate21_failure_claims(self):
        self.assertChat("is 3am too late to text Jesta?")

    def test_dresses_claim(self):
        for q in (
                "is it too late to text her?",
                "is it too early to call Grandma?",
                "is 11pm too late to call my "
                "brother?",
                "is now too late to message him?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_logistics_discriminator_researches(self):
        self.assertResearch(
            "is it too late to book a flight?")


if __name__ == "__main__":
    unittest.main()
