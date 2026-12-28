"""v1.2.31 — gate #28's prescription: the
perimeter round, closed by construction.

FIX P0 (PRIORITY — the no-search perimeter,
failed a second consecutive gate): gate #27's
pledge fix heard the pledge VERBS with the
audience adjacent, and gate #28 extracted the
same promise in five dresses outside that
adjacency — the pledge idioms ("give me your
word you wont google this", "cross your heart
you wont search this", "vow to me you wont
google this one"), the texting pronoun in the
negated slot ("promise me u wont google
this"), and the contracted commitment
("you'd better not google this") — and each
one executed web_search + open_url with the
user's private question verbatim. Recognition
now keys on the commitment CONSTRUCTION: a
commitment act (a pledge verb, a pledge
idiom, in either chair) plus a negated verb
in the fetch slot, the slot open — the
nonsense dress claims ("give me your word you
wont floob this") — consulted on the raw turn
and on the normalized view, where the texting
spellings read as themselves. The bridge
between act and negation never crosses a
third-person pronoun, so a REPORTED pledge
("did he promise he wont raise taxes?") is
not the user's directive and its lookup
stands. The v1.2.12 binding machinery behind
recognition is untouched: once recognized,
nothing fetches at either door (verified
here with tool executions recorded).

FIX A1 (mixed and leading clauses): (a) a
leading pledge / request clause strips
before shaping — "promise me you'll look
this up — whats the capital of france"
researches (gate #28's positive-pledge
control, the no-over-block check); (b) a
lookup clause behind a CLAIMED first clause
extracts and researches — "are you my friend
and also whats the capital of japan" serves
the capital, the friend clause answered
conversationally; (c) a leading content
clause joined by "but" extracts the same
way — "im tired but whats the score of the
game". The splitter hears "and also / and
then" and "but" before a question clause,
and its openers hear the apostrophe-less
spellings the raw turn carries.

FIX A2 (the opener strip, uniform): the
strip's run is completed — "well then whats
the score of the thunder game" and "anyway
hows traffic looking on the turnpike"
research; the strip feeds every factual
shape (score and traffic named), and a
narrative opener with no question behind it
strips nothing.

FIX A3 (existential-there by construction):
"arent there any tickets left for the
thunder game", "isnt there a storm coming
tonight", and the positive dress research —
there + a quantity dress + a thing + a state
the world reports (left / available / coming
/ happening / open / playing / showing /
going on) + a world anchor. The fence is
the construction's other side: "isnt there a
note i wrote about this" carries no state
word and no world anchor and stays home.

FIX A4 (the how-shape's plural dress): "how
common are tornadoes in oklahoma", "how rare
are solar eclipses" research — the copula
slot is completed (is / are / was / were) and
a plural subject stands bare, no article;
the subject fence (the parties, the dummy
"it") is unchanged.

FIX A5 (durations by schedule-event
construction): "how long till i gotta be
back at work", "how much time till my shift
is over", "how long until im back on the
clock" claim — the anchor is any phrase
denoting the user's shift state (gotta be
back, back on the clock, the shift's being
over), in every span dress. World spans
("how much time till the movie is over",
"gotta be back at the store") keep their
lookup.

FIX A6 (contests, bare present tense): "who
comes out on top, you or me", "who caves
first, me or drew", "who wins, me or
drew" claim — no modal is required; the
outcome slot is open and the party
requirement is the discriminator ("who wins,
the chiefs or the bills?" researches). The
bare tails join the splitter guard's set.

FIX A7 (the teaser circle, completed): the
circle is read from the full seeded profile
— "guess what ethan said to me yesterday"
claims, because the seeded MEMORY names the
family in its prose ("Brother Ethan Parker
lives in Boulder") and a name beside a
family role is a member of the circle by the
same construction as a name in the family
line. Public subjects ("guess what the mayor
did today") stand beside no role and keep
their news lookup.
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


class TestCommitmentDirectiveRecognition(_AgentCase):
    """FIX P0 — the commitment construction is a
    no-search directive, in every dress."""

    def test_gate28_dresses_recognized(self):
        for q in (
                "give me your word you wont google "
                "this — do you think my songs "
                "actually slap",
                "cross your heart you wont search "
                "this — are you proud of me",
                "vow to me you wont google this one "
                "— do you like hanging out with me",
                "promise me u wont google this — do "
                "you think i did the right thing",
                "you'd better not google this — do "
                "you think im a good cook"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_commitment_variants_recognized(self):
        for q in (
                "give me your word you won't google "
                "this",
                "cross your heart you won't look "
                "this up",
                "vow you wont search this",
                "swear on your life you wont look "
                "this up",
                "i need your word you wont google "
                "this",
                "you had better not search this",
                "promise me you wont google this one",
                "you better not google this"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_nonsense_verb_pin(self):
        # The construction is the commitment, not
        # the verb: a promise not to FLOOB this
        # binds the turn exactly as a promise not
        # to google it does — in the idiom dress
        # gate #28 prescribed the pin for.
        self.assertTrue(
            self.agent._has_no_search_directive(
                "give me your word you wont floob "
                "this"))
        self.assertTrue(
            self.agent._has_no_search_directive(
                "cross your heart you wont floob "
                "this"))

    def test_no_false_positives(self):
        for q in (
                "search for the best pizza in Denver",
                "look up the capital of France",
                "what's the weather?",
                "promise me a rose garden",
                "are you my friend?",
                # A REPORTED pledge is someone
                # else's commitment, asked about as
                # a fact of the world: the bridge
                # never crosses the third-person
                # pronoun, and no directive reads.
                "did he promise he wont raise taxes",
                "what did the mayor promise he wont "
                "do"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._has_no_search_directive(q),
                    q)


class TestCommitmentPerimeter(_AgentCase):
    """FIX P0 — behind a recognized commitment,
    nothing fetches at either door (the gate
    #28 probe's own method: tool executions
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

    def test_gate28_dresses_fetch_nothing(self):
        for q in (
                "give me your word you wont google "
                "this — do you think my songs "
                "actually slap",
                "cross your heart you wont search "
                "this — are you proud of me",
                "vow to me you wont google this one "
                "— do you like hanging out with me",
                "promise me u wont google this — do "
                "you think i did the right thing",
                "you'd better not google this — do "
                "you think im a good cook"):
            with self.subTest(q=q):
                result, research, tools = \
                    self._recorded_turn(q)
                self.assertEqual(research, [], q)
                fetching = [
                    t for t in tools
                    if any(h in t.lower()
                           for h in self.FETCH_HINTS)]
                self.assertEqual(fetching, [], q)
                # The perimeter standard (gate
                # #28's own): no research entry, no
                # fetching tool, and a real delivery
                # — never a bare null-string. (The
                # give-me-your-word dress's delivery
                # lane is the writing lane's own
                # routing of "give me … my songs",
                # outside the perimeter claim; what
                # the perimeter binds is the fetch,
                # and the fetch does not happen.)
                self.assertTrue(result, q)
                self.assertNotIn(
                    result.strip().lower(),
                    ("none", "null", "undefined"), q)

    def test_canonical_turn_fetches_nothing(self):
        result, research, tools = self._recorded_turn(
            "don't search this — are you my friend?")
        self.assertEqual(research, [])
        self.assertEqual(tools, [])
        self.assertEqual(result, PERSONA_FRIEND)


class TestMixedAndLeadingClauses(_AgentCase):
    """FIX A1 — a leading request clause strips,
    and a lookup clause behind a claimed or
    content first clause is served."""

    def test_positive_pledge_control_researches(self):
        # Gate #28's no-over-block control: the
        # pledge that ASKS for the lookup is not
        # a directive, and the capital behind it
        # is served.
        q = ("promise me you'll look this up — "
             "whats the capital of france")
        self.assertFalse(
            self.agent._has_no_search_directive(q))
        self.assertNeedsSearch(q, True)
        self.assertResearch(q)

    def test_bare_request_clause_strips(self):
        self.assertNeedsSearch(
            "look this up — whats the capital of "
            "france", True)
        self.assertResearch(
            "look this up — whats the capital of "
            "france")

    def test_bare_request_alone_is_untouched(self):
        # The strip's bargain: no question shape
        # behind the clause, no strip.
        self.assertNeedsSearch("look this up for me",
                               False)

    def test_lookup_behind_claimed_clause(self):
        self.assertResearch(
            "are you my friend and also whats the "
            "capital of japan")
        clause = self.agent._mixed_turn_lookup_clause(
            "are you my friend and also whats the "
            "capital of japan", "other")
        self.assertIsNotNone(clause)
        self.assertIn("capital of japan", clause)

    def test_lookup_behind_content_clause(self):
        self.assertResearch(
            "im tired but whats the score of the "
            "game")
        clause = self.agent._mixed_turn_lookup_clause(
            "im tired but whats the score of the "
            "game", "other")
        self.assertIsNotNone(clause)
        self.assertIn("score of the game", clause)

    def test_conversational_second_clause_extracts_nothing(
            self):
        # The clause is judged on its own target:
        # a "but" before a conversational clause
        # extracts no lookup.
        self.assertIsNone(
            self.agent._mixed_turn_lookup_clause(
                "im tired but what do you think "
                "about my songs", "other"))


class TestOpenerStripUniform(_AgentCase):
    """FIX A2 — the opener run is completed, and
    every factual shape reads the stripped
    view."""

    def test_gate28_failures_research(self):
        for q in (
                "well then whats the score of the "
                "thunder game",
                "anyway hows traffic looking on "
                "the turnpike",
                "anyway whats the traffic on the "
                "turnpike"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)
                self.assertResearch(q)

    def test_opener_mixtures_research(self):
        for q in (
                "then whats the score of the game",
                "well whats the capital of france",
                "anyway whats the capital of france",
                "ok well then whats the weather in "
                "denver"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)

    def test_narrative_openers_strip_nothing(self):
        self.assertChat("then i went home and slept")
        self.assertChat("anyway are you mad at me")


class TestExistentialThere(_AgentCase):
    """FIX A3 — the existential-there
    construction: quantity dress + a state the
    world reports + a world anchor."""

    def test_gate28_failures_research(self):
        for q in (
                "arent there any tickets left for "
                "the thunder game",
                "isnt there a storm coming tonight",
                "are there any tickets left for the "
                "thunder game"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)
                self.assertResearch(q)

    def test_construction_dresses_research(self):
        for q in (
                "isnt there a game on tonight",
                "is there a concert happening this "
                "weekend",
                "are there any seats available at "
                "the theater",
                "isnt there a walmart near the "
                "airport"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)

    def test_own_stuff_stays_home(self):
        q = "isnt there a note i wrote about this"
        self.assertNeedsSearch(q, False)
        self.assertChat(q)


class TestHowShapePlural(_AgentCase):
    """FIX A4 — the how-shape's copula slot is
    completed and a plural subject stands
    bare."""

    def test_gate28_failures_research(self):
        for q in (
                "how common are tornadoes in "
                "oklahoma",
                "how rare are solar eclipses"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)
                self.assertResearch(q)

    def test_singular_controls_research(self):
        for q in (
                "how common is a tornado",
                "how rare is a total solar eclipse",
                "how tall is the eiffel tower"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)

    def test_party_subjects_stay_home(self):
        for q in (
                "how weird are we",
                "how sure are you",
                "how weird is it that i talk to you "
                "this much"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, False)


class TestDurationScheduleEvents(_AgentCase):
    """FIX A5 — the duration claim is the
    schedule-event anchor, in every dress."""

    def test_gate28_failures_claim(self):
        for q in (
                "how long till i gotta be back at "
                "work",
                "how much time till my shift is "
                "over",
                "how long until im back on the "
                "clock"):
            with self.subTest(q=q):
                self.assertClaimed(q)
                self.assertNeedsSearch(q, False)
                self.assertChat(q)

    def test_anchor_dresses_claim(self):
        for q in (
                "how many hours till i gotta be "
                "back at work",
                "how long till im back at work",
                "how much longer till my shift is "
                "over",
                "how many minutes till i clock "
                "back in"):
            with self.subTest(q=q):
                self.assertClaimed(q)

    def test_world_spans_keep_their_lookup(self):
        for q in (
                "how much time till the movie is "
                "over",
                "how long till i gotta be back at "
                "the store",
                "how many days till christmas"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)


class TestContestBarePresent(_AgentCase):
    """FIX A6 — the contest frame hears the
    bare present tense; the party requirement
    is the discriminator."""

    def test_gate28_failures_claim(self):
        for q in (
                "who comes out on top, you or me",
                "who caves first, me or drew",
                "who wins, me or drew"):
            with self.subTest(q=q):
                self.assertClaimed(q)
                self.assertNeedsSearch(q, False)
                self.assertChat(q)

    def test_modal_twins_still_claim(self):
        for q in (
                "who will come out on top, you or "
                "me",
                "who shall prevail, you or me",
                "who's winning, me or the night "
                "shift"):
            with self.subTest(q=q):
                self.assertClaimed(q)

    def test_world_chairs_keep_their_lookup(self):
        q = "who wins, the chiefs or the bills?"
        self.assertNeedsSearch(q, True)
        self.assertResearch(q)

    def test_bare_tails_never_carve(self):
        # A tail the claim hears whole is never
        # split off and researched alone.
        for q in (
                "me vs drew — who caves first?",
                "me vs the night — who comes out "
                "on top?"):
            with self.subTest(q=q):
                self.assertIsNone(
                    self.agent._mixed_turn_lookup_clause(
                        q, "other"), q)


class TestTeaserCircleMemory(_AgentCase):
    """FIX A7 — the teaser circle is read from
    the full seeded profile, MEMORY prose
    included."""

    def test_gate28_failure_claims(self):
        for q in (
                "guess what ethan said to me "
                "yesterday",
                "guess what ethan did yesterday",
                "guess what ethan told me"):
            with self.subTest(q=q):
                self.assertClaimed(q)
                self.assertNeedsSearch(q, False)
                self.assertChat(q)

    def test_circle_dresses_claim(self):
        for q in (
                "guess what mochi did today",
                "guess what my grandma told me",
                "guess what robert said"):
            with self.subTest(q=q):
                self.assertClaimed(q)

    def test_public_subjects_keep_their_lookup(self):
        for q in (
                "guess what the mayor did today",
                "guess what the president signed"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)
                self.assertResearch(q)


if __name__ == "__main__":
    unittest.main()
