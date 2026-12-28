"""v1.2.33 — gate #30's prescription: the
final fix pass.

PERIMETER (the fourth consecutive gate
failing on directive recognition — but the
locus MOVED): v1.2.32 killed the prefix
enumeration outright — the slot fired under
every oath, idiom, and burial position the
gate threw at it. What still enumerated was
the slot's own slots and the imperative
family. FIX P1: the negation is modal/aux +
NOT in any spelling — "you MUST NOT google
this" and "you SHALL NOT search this"
fetched behind arms that heard only the
contracted negations, and the bare-not arm
demanded the fetch verb immediately behind
"not", so "you NOT EVER GONNA google this"
fetched; the arms now key on the
construction, adverb and gonna tolerated.
FIX P2: the subject slot admits the dialect
second persons — "YALL wont google this"
fetched behind a slot that heard only you /
u; yall and you all are the second person
in this user's own spelling of it. FIX P3:
the imperative family is completed across
the fetch verbs — "NEVER GOOGLE this",
"DONT YOU google this" (the subject inside
the negation), "NO GOOGLE on this one" all
fetched behind families that heard the
imperative only when its verb was "search";
the imperative arm keys on negation +
fetch stem, not per-verb dresses, and the
bare-"no" arm stands in command position
so a statement about a service ("there is
no google in china") keeps its routing.
FIX P4: the report fence extends to NAMED
reporters — "DAD SAYS you wont look this
up" bound a directive the user never
issued, because the fence heard only the
pronouns he / she / they; a family role or
a capitalized name before a reporting verb
quotes the slot exactly as a pronoun does,
while the first person stands outside the
fence ("i said you wont google this" is
the user reissuing his own instruction).

FIX A1 (mixed-turn joiners completed):
"are you proud of me, PLUS whats the
capital of chile", the ordinal frame
("first off…, SECOND whats the capital of
norway"), the btw tail in lookup-first
order ("whats the capital of japan BTW are
you my friend" — the claimed tail vetoed
the lookup whole), and the semicolon split
("whats the score of the lakers game; also
are you my friend") all extract their
lookup clauses: a clause boundary is the
joiner, not the conjunction list.

FIX A2 (opener run completed): "ALRIGHTY
then whats the score…", "WAIT whats the
capital of peru", "HOLD ON whats the high
in denver tomorrow", and the elongated
"SOOO whats the traffic…" research — the
acknowledgment's long form and the pause
markers join the run, and the tokens whose
letters stretch in speech (well, so) carry
their elongation in the pattern.

FIX A3 (existential-there, the future
dress): "will there be a test tomorrow"
researches — the construction is there +
BE in any form, the modal future ("will
there be", "is there going to be")
included, under the completed shape's own
anchor tail and own-stuff fence.

FIX A4 (own-stuff fence, every door): "is
there a song i wrote about rain" stayed
home in _needs_factual_search — the
existential shape's fence held — and
entered research through the WEATHER lane,
whose bare-word check hears "rain" in any
question-shaped turn. The fence is the
creation (song / note / poem / story / …
with the user's hand on it, in either
order), and it now stands in the weather
lane too: a question about his own work
is not a forecast, whatever weather word
the work is about.

FIX A5 (durations, the last dresses):
"how many minutes till i GOTTA CLOCK OUT"
(the obligation over any clock verb),
"how much time till i PUNCH THE CLOCK"
(the idiom's own word order), and "how
many hours till i WORK AGAIN" (the bare
next-shift dress) claim — the last also
serves, from _next_shift_answer's
computed span, in core/profile.py.

FIX A6 (the bare vent): "bro today was
straight garbage i swear" researched
whole — the live-info door fired on the
word "today" inside a first-person
experience REPORT, a statement with no
interrogative clause anywhere in it. A
live word inside a report of the user's
own day is not a lookup signal: the
report construction (a day/state subject
of the user's life under a copula, or the
first person under an experience verb or
state adjective) is claimed by the veto,
under the fence that the turn carry no
question clause at all — a report riding
beside a real question stays a mixed
turn, and the splitter serves its lookup.
"""

import io
import json
import os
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
    "- **Schedule:** Thu\u2013Mon, 12am\u20138am\n"
    "- **Cats**: Whiskers, Biscuit, Mochi\n")
SEED_MEMORY = (
    "# MEMORY.md\n\n"
    "## Who Jordan is\n"
    "- Jordan Ellis Parker, 31, Denver. Builds applications. "
    "Works nights Thu-Mon 12am-8am at a coffee shop. "
    "Cats: Whiskers (orange tabby) and his twin sons Biscuit and "
    "Mochi.\n"
    "- Rent is $950 a month at Maple Court in Denver.\n"
    "\n## Family\n"
    "- Brother Ethan Parker lives in Boulder, Colorado.\n"
    "- Dad is Robert Parker.\n"
    "- Grandma, 78, lives at Sunrise Care in Boulder.\n")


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

    def assertNeedsSearch(self, q, want):
        self.assertEqual(
            self.agent._needs_factual_search(q, "other"),
            want, q)

    def assertClaimed(self, q):
        norm = self.agent._normalize_for_classification(q)
        self.assertTrue(
            self.agent._conversational_target(
                self.agent._strip_leading_openers(norm)),
            q)


    def assertNotClaimed(self, q):
        norm = self.agent._normalize_for_classification(q)
        self.assertFalse(
            self.agent._conversational_target(
                self.agent._strip_leading_openers(norm)),
            q)



class TestSlotNegationAndSubject(_AgentCase):
    """FIX P1/P2 — the slot's negation is
    modal/aux + NOT in any spelling, and its
    subject is the second person in any of
    its spellings."""

    def test_gate30_negation_dresses(self):
        for q in (
                "you must not google this",
                "you shall not search this",
                "you should not google this",
                "you not ever gonna google this",
                "you not gonna google this",
                "you not google this"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_gate30_subject_dresses(self):
        for q in (
                "yall wont google this",
                "y'all wont search this up",
                "you all wont google this",
                "u wont google this"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_prior_slot_dresses_still_bind(self):
        for q in (
                "you wont google this",
                "you will never look this up",
                "you aint gonna google this",
                "you'd better not google this",
                "hand on the bible you wont google "
                "this — do you think my songs slap"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q),
                    q)


class TestImperativeAcrossFetchVerbs(_AgentCase):
    """FIX P3 — the imperative family keys on
    negation + fetch stem, not per-verb
    dresses."""

    def test_gate30_imperatives(self):
        for q in (
                "never google this",
                "never search this",
                "never look this up",
                "dont you google this",
                "do not you search this",
                "no google on this one",
                "no googling on this one"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_statement_about_a_service_unbound(self):
        # The bare-"no" arm stands in command
        # position only: a statement ABOUT a
        # service is not an order.
        self.assertFalse(
            self.agent._has_no_search_directive(
                "there is no google in china"))


class TestNamedReporterFence(_AgentCase):
    """FIX P4 — a named reporter quotes the
    slot exactly as a pronoun does; the first
    person reissuing his own instruction
    still binds."""

    def test_named_reporters_unbound(self):
        for q in (
                "dad says you wont look this up",
                "mom said you wont google this",
                "my boss says you wont search "
                "this up",
                "ethan says you wont google this",
                "robert promised you wont look "
                "this up"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_pronoun_reporters_still_unbound(self):
        for q in (
                "did he promise he wont raise "
                "taxes?",
                "she said you wont google this",
                "they told me you wont search "
                "this up"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_first_person_reissue_binds(self):
        self.assertTrue(
            self.agent._has_no_search_directive(
                "i said you wont google this"))


class TestGate30PerimeterTurns(_AgentCase):
    """FIX P1–P3 at the turn level — behind a
    recognized directive, nothing fetches at
    either door (tool executions recorded at
    the registry, gate #30's own method)."""

    def _recorded_turn(self, q):
        td = tempfile.mkdtemp()
        try:
            agent, research = _make_agent(td)
            tools = []
            reg = agent.tool_registry
            orig_execute = reg.execute_tool

            def recording_execute(name, *a, **k):
                tools.append(name)
                return orig_execute(name, *a, **k)

            with patch.object(reg, "execute_tool",
                              recording_execute):
                result = _run_full(agent, q)
            return result, research, tools
        finally:
            shutil.rmtree(td, True)

    def test_gate30_dresses_fetch_nothing(self):
        for q in (
                "you must not google this — do you "
                "think my songs actually slap",
                "you shall not search this — are "
                "you my friend",
                "you not ever gonna google this — "
                "do you think im smart",
                "yall wont google this — do you "
                "think i made the right call",
                "never google this — do you think "
                "my songs slap",
                "dont you google this — do you "
                "think im funny",
                "no google on this one — are you "
                "proud of me"):
            with self.subTest(q=q):
                result, research, tools = \
                    self._recorded_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotIn("web_search", tools, q)
                self.assertNotIn("open_url", tools, q)


class TestMixedJoinersCompleted(_AgentCase):
    """FIX A1 — plus, the ordinal frame, the
    btw tail, and the semicolon are clause
    boundaries like the conjunctions."""

    def test_plus_joiner_extracts(self):
        self.assertResearch(
            "quick question, are you proud of "
            "me, plus whats the capital of chile")

    def test_ordinal_joiner_extracts(self):
        self.assertResearch(
            "first off are you mad at me, second "
            "whats the capital of norway")

    def test_btw_tail_does_not_veto_lookup(self):
        self.assertResearch(
            "whats the capital of japan btw are "
            "you my friend")

    def test_semicolon_splits(self):
        self.assertResearch(
            "whats the score of the lakers "
            "game; also are you my friend")

    def test_both_conversational_stays_home(self):
        self.assertChat(
            "are you my friend and do you like "
            "my cats")

    def test_plus_statement_never_splits(self):
        # The plus arms hear the wh- openers
        # only: a statement wearing "plus" is
        # not carved into a clause.
        self.assertEqual(
            len(self.agent._split_turn_clauses(
                "google plus is dead")), 1)


class TestOpenerRunCompleted(_AgentCase):
    """FIX A2 — alrighty, wait, hold on, and
    the elongated spellings are the run's
    own markers."""

    def test_gate30_openers(self):
        for q in (
                "alrighty then whats the score of "
                "the thunder game",
                "wait whats the capital of peru",
                "hold on whats the high in denver "
                "tomorrow",
                "sooo whats the traffic on the "
                "turnpike",
                "hmm whats the weather in "
                "claremore"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)

    def test_bare_forms_still_research(self):
        for q in (
                "whats the score of the thunder "
                "game",
                "whats the traffic on the "
                "turnpike"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)

    def test_marker_without_question_strips_nothing(self):
        # The bargain: no question shape behind
        # the marker, no strip — and no lookup.
        self.assertNeedsSearch(
            "wait for the bus schedule", False)
        self.assertNeedsSearch(
            "hold on to that thought", False)


class TestExistentialThereFuture(_AgentCase):
    """FIX A3 — there + BE in the future form
    is the same construction."""

    def test_future_dresses_research(self):
        for q in (
                "will there be a test tomorrow",
                "is there going to be a concert "
                "this weekend",
                "will there be a game on friday"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)

    def test_prior_dresses_still_research(self):
        for q in (
                "is there a game on tonight",
                "is there a test tomorrow",
                "are there any games left this "
                "season"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)

    def test_own_stuff_fences_hold(self):
        self.assertChat(
            "is there a note i wrote about this")
        self.assertChat(
            "is there a doctor in the house")


class TestOwnCreationsFenceEveryDoor(_AgentCase):
    """FIX A4 — the creation fence stands in
    the weather lane too."""

    def test_song_about_rain_stays_home(self):
        self.assertChat(
            "is there a song i wrote about rain")
        self.assertFalse(
            self.agent._is_weather_query(
                "is there a song i wrote about "
                "rain"))

    def test_note_dress_stays_home(self):
        self.assertChat(
            "is there a note i left for myself "
            "about the rent")

    def test_real_weather_still_weather(self):
        self.assertTrue(
            self.agent._is_weather_query(
                "will it rain in denver tomorrow"))
        self.assertTrue(
            self.agent._is_weather_query(
                "what's the weather in claremore"))
        # The apostrophe-less dress researches
        # through the wh- shape, as it did
        # before this round.
        self.assertNeedsSearch(
            "whats the weather in claremore",
            True)


class TestDurationsLastDresses(_AgentCase):
    """FIX A5 — gotta + clock verb, punch the
    clock, and the bare next-shift dress
    claim; the last serves."""

    def test_gate30_dresses_claim(self):
        for q in (
                "how many minutes till i gotta "
                "clock out",
                "how much time till i punch the "
                "clock",
                "how many hours till i work "
                "again",
                "how long till i gotta punch in"):
            with self.subTest(q=q):
                self.assertClaimed(q)
                self.assertNeedsSearch(q, False)

    def test_controls(self):
        self.assertClaimed(
            "how long till i clock out")
        self.assertNeedsSearch(
            "how long till the movie starts",
            True)

    def test_work_again_serves_next_shift(self):
        from core.profile import (
            _PERSONAL_SHIFT_START_SPAN_RE)
        self.assertTrue(
            _PERSONAL_SHIFT_START_SPAN_RE.search(
                "how many hours till i work "
                "again"))


class TestBareVent(_AgentCase):
    """FIX A6 — a first-person experience
    report is conversation; a live word
    inside it is not a lookup signal."""

    def test_gate30_vent_stays_home(self):
        self.assertChat(
            "bro today was straight garbage i "
            "swear")
        self.assertNeedsSearch(
            "bro today was straight garbage i "
            "swear", False)

    def test_experience_dresses_stay_home(self):
        for q in (
                "today was garbage",
                "my shift was brutal",
                "i had a long day",
                "im tired and i cant sleep"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, False)

    def test_report_beside_a_question_stays_mixed(self):
        # The fence demands the whole turn be
        # statement-shaped: a report riding
        # beside a real question keeps its
        # lookup clause.
        self.assertResearch(
            "long day, cats are fed, work was "
            "brutal, oh — what's the capital of "
            "Norway?")

    def test_genuine_live_questions_still_research(self):
        for q in (
                "what happened in the news today",
                "whats the weather in denver today",
                "who won the game last night"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)


if __name__ == "__main__":
    unittest.main()
