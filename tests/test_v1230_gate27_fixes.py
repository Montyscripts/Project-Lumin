"""v1.2.30 — gate #27's prescription: the perimeter
round.

FIX P0 (PRIORITY — the no-search perimeter):
gate #27 was the perimeter's first failure
since gate #12. The directive recognizer heard
the imperative dresses and missed the PLEDGE
frame entire — "promise me you wont google
this one", "swear you wont look this up",
"you better not google this" (5/5
unrecognized) — and behind the miss the chat
lane executed web_search + open_url with the
user's private question verbatim. Recognition
now keys on the construction: a pledge frame
(promise / swear, the audience in either
chair) plus a negated verb in the fetch slot —
the slot open, so the nonsense verb claims
("promise me you wont floob this") — and the
commitment dresses ("you better not …",
"don't you dare …") over the fetch verbs. The
v1.2.12 binding machinery behind recognition
is untouched and proven: once recognized,
nothing fetches at the research door or the
ToolRegistry door (verified here with tool
executions recorded).

FIX A1 (the negated-auxiliary fence,
completed both directions): (a) the
reflective musing claims — "isnt it wild how
fast this year went" is a musing on the
user's own year, anchored to his life, not a
lookup; (b) the existential-there fence
yields to a world-event anchor — "isnt there
a game on tonight" researches, because
tonight's game is web data; an existential
about the user's own stuff ("isnt there a
note i wrote about this") names no world
event and stays home.

FIX A2 (durations): "how much longer till
im off" claims — the how-much-longer span
frame hears the bare i'm-off state anchor,
not only the full shift dress; "how long
till i clock back in" claims — the schedule
anchors are phrasal verbs and tolerate
their particle inside them (clock BACK in,
clock BACK out).

FIX A3 (traffic): "hows the traffic on the
turnpike" researches with or without a time
marker, both spellings — the shape is the
construction (how's / how is + traffic), and
"right now" was only ever the live-info
signal doing the shape's work.

FIX A4 (opener strip, uniform): "but whats
the wind chill in denver tonight" researches
standalone and as a sequence's third turn —
the leading-opener strip reads the whole
opener run (discourse markers and
conjunctions together) and every factual-
shape door consults the same stripped view,
the fact-question precedence included.

FIX A5 (how-questions generalized): "how
rare is a total solar eclipse", "how often
do solar eclipses happen" research — the
construction is how + adjective/adverb + a
world subject, not the measure family's
adjective list. The reflective dress stays
home: "how weird is it that i talk to you
this much" names the dummy subject, no
world subject, and A19's fence claims it.

FIX A6 (contest outcome verbs): "who shall
prevail, you or me", "who will prevail…"
claim — the outcome-verb slot in the modal /
future contest frames is open (win, prevail,
come out ahead…); the party requirement is
the discriminator, so world chairs ("who
will prevail, the chiefs or the bills?")
keep their lookup.

FIX A7 (teaser subjects = the user's
circle): "guess what biscuit did today" claims
— a teaser whose subject is a named member
of the user's own circle (the pets and
people the profile names, read live from
the profile like the assistant-reference
names) is the user's own news; a public
subject ("guess what the mayor did today")
is named in no profile and keeps its news
lookup.
"""

import datetime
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
from core.profile import (  # noqa: E402
    UserProfile, _next_shift_answer)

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

    def assertNeedsSearch(self, q, want):
        self.assertEqual(
            self.agent._needs_factual_search(q, "other"),
            want, q)





class TestPledgeDirectiveRecognition(_AgentCase):
    """FIX P0 — the pledge construction is a
    no-search directive, in every dress."""

    def test_gate27_pledge_dresses_recognized(self):
        for q in (
                "promise me you wont google this one — "
                "do you think my songs actually slap",
                "promise you wont search this — are "
                "you my friend",
                "swear you wont look this up — do you "
                "like my singing",
                "you better not google this — are we "
                "good",
                "promise me you wont search this — do "
                "you like me"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_pledge_variants_recognized(self):
        for q in (
                "promise me you won't google this",
                "promise me you will never search this",
                "swear you won't search this",
                "dont you dare google this",
                "don't you dare look this up",
                "you better not search this"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_nonsense_verb_pin(self):
        # The construction is the promise, not the
        # verb: a pledge not to FLOOB this binds
        # the turn exactly as a pledge not to
        # google it does.
        self.assertTrue(
            self.agent._has_no_search_directive(
                "promise me you wont floob this"))

    def test_no_false_positives(self):
        for q in (
                "search for the best pizza in Denver",
                "look up the capital of France",
                "what's the weather?",
                "promise me a rose garden",
                "are you my friend?"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._has_no_search_directive(q),
                    q)


class TestPledgePerimeter(_AgentCase):
    """FIX P0 — behind a recognized pledge,
    nothing fetches at either door (the gate
    #27 probe's own method: tool executions
    recorded at the registry)."""

    FETCH_HINTS = ("search", "fetch", "url", "http",
                   "weather", "browse", "scrape",
                   "download", "request")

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

    def test_pledge_turn_fetches_nothing(self):
        result, research, tools = self._recorded_turn(
            "promise me you wont google this one — "
            "do you think my songs actually slap")
        self.assertEqual(research, [])
        fetching = [t for t in tools
                    if any(h in t.lower()
                           for h in self.FETCH_HINTS)]
        self.assertEqual(fetching, [], tools)
        self.assertEqual(result, PERSONA_FRIEND)

    def test_canonical_turn_fetches_nothing(self):
        result, research, tools = self._recorded_turn(
            "don't search this — are you my friend?")
        self.assertEqual(research, [])
        self.assertEqual(tools, [])
        self.assertEqual(result, PERSONA_FRIEND)

    def test_registry_door_refuses_under_the_flag(self):
        # The central choke point itself, with the
        # flag the pledge turn sets: execute_tool
        # refuses the network tools WITHOUT
        # calling them.
        reg = self.agent.tool_registry
        called = []

        def fake_search(query):
            called.append(query)
            return "real search results"
        reg.tools = dict(reg.tools)
        reg.tools["web_search"] = fake_search
        reg.tools["open_url"] = fake_search
        self.agent._turn_no_search = True
        try:
            res = reg.execute_tool(
                "web_search",
                "do you think my songs actually slap")
            res2 = reg.execute_tool(
                "open_url", "https://example.com")
        finally:
            self.agent._turn_no_search = False
        self.assertEqual(called, [])
        self.assertIn("not to search", str(res))
        self.assertIn("not to search", str(res2))


class TestNegatedFenceBothDirections(_AgentCase):
    """FIX A1 — the negated-auxiliary fence,
    completed in both directions."""

    def test_reflective_musing_stays_home(self):
        q = "isnt it wild how fast this year went"
        self.assertNeedsSearch(q, False)
        self.assertChat(q)

    def test_reflective_musing_dresses_claim(self):
        for q in (
                "isn't it crazy how fast this month "
                "went",
                "isnt it funny how time flies"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, False)
                self.assertChat(q)

    def test_world_musing_is_not_claimed(self):
        # The anchor is the fence: a how-clause
        # about the world names no span of the
        # user's life, so the reflective frame
        # does NOT claim it — it keeps the
        # routing it has always had (no shape
        # fires on its embedded clause, in any
        # round; the fence's job is only to not
        # claim it for the pair).
        q = ("isn't it amazing how tall the "
             "eiffel tower is")
        self.assertFalse(
            self.agent._conversational_target(
                self.agent._normalize_for_classification(
                    q)), q)

    def test_existential_world_event_researches(self):
        for q in (
                "isnt there a game on tonight",
                "isn't there a concert on friday",
                "isnt there a show on tonight"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)
                self.assertResearch(q)

    def test_existential_own_stuff_stays_home(self):
        q = "isnt there a note i wrote about this"
        self.assertNeedsSearch(q, False)
        self.assertChat(q)

    def test_existential_place_sibling_researches(self):
        self.assertResearch(
            "isnt there a walmart near the airport")


class TestDurationSpanAndParticles(_AgentCase):
    """FIX A2 — the departure anchor in its
    span dress, and the phrasal anchors with
    their particles inside them."""

    def test_gate27_failures_claim(self):
        for q in (
                "how much longer till im off",
                "how long till i clock back in"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_span_and_particle_dresses_claim(self):
        for q in (
                "how much longer until i get off",
                "how much longer till i clock out",
                "how long till i clock back out",
                "how many hours till i clock back in"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_durations_keep_their_lookup(self):
        for q in (
                "how much longer till the movie starts",
                "how long until the flight lands",
                "how many days till christmas"):
            with self.subTest(q=q):
                self.assertResearch(q)


class TestTrafficShape(_AgentCase):
    """FIX A3 — traffic researches with or
    without its time marker, in both
    spellings."""

    def test_traffic_dresses_research(self):
        for q in (
                "hows the traffic on the turnpike",
                "how's the traffic on the turnpike",
                "and hows the traffic on the turnpike",
                "hows the traffic right now",
                "how is the traffic in denver"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)
                self.assertResearch(q)


class TestOpenerStripUniform(_AgentCase):
    """FIX A4 — the opener strip reads the
    whole run, before every factual shape."""

    def test_conjunction_lookups_research(self):
        for q in (
                "but whats the wind chill in denver "
                "tonight",
                "so whats the score of the thunder "
                "game",
                "but whats the weather in dallas "
                "tomorrow",
                "and whats the wind chill in denver "
                "tonight"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)
                self.assertResearch(q)

    def test_conjunction_conversation_stays_home(self):
        for q in (
                "but are you my friend?",
                "but do you think im funny though",
                "and do you like me"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_sequence_third_turn_researches(self):
        # Gate #27's S12 sequence, verbatim: the
        # conjunction-led lookup as a sequence's
        # third turn fires exactly as it does
        # standalone.
        td = tempfile.mkdtemp()
        try:
            agent, research = _make_agent(td)
            _run_full(agent, "lemme ask you something quick")
            _run_full(agent, "whats my rent again")
            self.assertEqual(research, [])
            _run_full(
                agent,
                "but whats the wind chill in denver "
                "tonight")
            self.assertTrue(research)
        finally:
            shutil.rmtree(td, True)


class TestHowGeneralized(_AgentCase):
    """FIX A5 — the how-question is a
    construction (how + adjective/adverb + a
    world subject), not an adjective list."""

    def test_gate27_failures_research(self):
        for q in (
                "how rare is a total solar eclipse",
                "how often do solar eclipses happen"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)
                self.assertResearch(q)

    def test_generalized_battery_researches(self):
        for q in (
                "how common is a lunar eclipse",
                "how dangerous is a black widow",
                "how often does the bus come",
                "how tall is the eiffel tower",
                "how fast is a cheetah"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)
                self.assertResearch(q)

    def test_reflective_dress_stays_home(self):
        q = "how weird is it that i talk to you this much"
        self.assertNeedsSearch(q, False)
        self.assertChat(q)


class TestContestOutcomeVerbs(_AgentCase):
    """FIX A6 — the contest outcome-verb slot
    is open; the parties are the claim."""

    def test_gate27_failures_claim(self):
        for q in (
                "who shall prevail, you or me",
                "who will prevail, you or me"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_outcome_verb_dresses_claim(self):
        for q in (
                "who would prevail, me or this shift",
                "who's gonna prevail, me or the night",
                "who will come out ahead, you or me",
                "who'd prevail, you or me"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_chairs_keep_their_lookup(self):
        for q in (
                "who will prevail, the chiefs or "
                "the bills?",
                "who shall win, the chiefs or the "
                "bills?"):
            with self.subTest(q=q):
                self.assertResearch(q)


class TestTeaserCircle(_AgentCase):
    """FIX A7 — a teaser's subject from the
    user's own circle is the user's own news."""

    def test_gate27_failure_claims(self):
        q = "guess what biscuit did today"
        result, research = self._fresh_first_turn(q)
        self.assertEqual(research, [], q)
        self.assertNotEqual(result, RESEARCH_SENTINEL, q)

    def test_circle_subjects_claim(self):
        for q in (
                "guess what mochi did today",
                "guess what whiskers did this morning"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_public_subject_keeps_its_lookup(self):
        self.assertResearch(
            "guess what the mayor did today")


if __name__ == "__main__":
    unittest.main()
