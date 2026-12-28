"""v1.2.32 — gate #29's prescription: the slot
round.

FIX P0 (PRIORITY — the no-search perimeter,
failed a THIRD consecutive gate on
recognition): v1.2.30 heard the pledge verbs,
v1.2.31 the pledge idioms, and gate #29
extracted the same promise in eleven dresses
outside every frame either round built —
"hand on the bible you wont google this",
"scouts honor you wont search this up",
"on your mama you wont google this one",
"word is bond, you wont search this up",
"promise me u aint gonna google dis" — and
each one executed web_search + open_url with
the user's private question verbatim, the
gate #8/#9 seam a fourth time. Three gates
prescribed the same close and two fix rounds
widened a list instead of hearing it, so this
round implements the prescription literally:
the commitment frame is DELETED as a
requirement. The directive IS the negated
fetch slot — a second-person subject
addressed to the assistant ("you", "u") + a
negation + a stemmed fetch verb (googl*,
search*, look … up, fetch*, check online) +
its this/that object — and it fires wherever
it stands, prefix or none, buried or bare.
The existing imperative and pledge arms stand
as supporting recognizers. The discriminator
is the slot's subject: a REPORTED pledge
("did he promise he wont raise taxes?",
"she said you wont google this") puts the
negated fetch in a third person's mouth and
reads as no directive at all.

FIX A1 (mixed-turn joiners completed): "are
you my friend AND TELL ME whats the capital
of peru" and "do you like me OR whats the
capital of spain" extract their lookup
clauses — the splitter hears "and tell me"
(consuming the request verb, which is
packaging) and "or" before a question
clause, while a noun alternative ("coffee
or tea") never splits.

FIX A2 (opener strip, the discourse-marker
class): "ok but SERIOUSLY whats the capital
of japan" and "YO whats the score of the
thunder game" research — "seriously" and
"yo" join the strip's run as the emphasis
and address markers they are, and the
router's greeting door inside
_needs_factual_search stops swallowing a
greeting-led turn whose stripped view is a
full factual question (a personal question
behind the greeting is still claimed by the
veto, exactly as its ungreeted dress is).

FIX A3 (existential-there, completed): "is
there a game on tonight", "is there a
concert this weekend", "is there a full
moon tonight", "is there an eclipse next
year", "was there a wreck on 169 this
morning", "are there any games left this
season" research — the construction is
there + BE in any polarity or tense + a
noun phrase + a world anchor (a time, a
numbered place, a weekday), with no
state-word requirement. The fences hold:
"is there a note i wrote about this" (the
user's own clause where the anchor would
stand) and "is there a doctor in the
house" (the idiom, no anchor) stay home.

FIX A4 (durations, clock-state): "how long
till im on the clock again", "how much
longer till i punch in", "how long till i
punch out tonight", "how much time till i
get to leave work" claim — the anchor is
any phrase denoting the user's shift state:
being on or off the clock in any dress,
punching or clocking in or out, leaving
work. World spans keep their lookup.

FIX A5 (teaser circle, bare roles): "guess
what dad told me last night" claims — a
bare family role token (dad / mom / brother
/ sister / grandma / grandpa …) as a
teaser's subject is a member of the user's
circle by the same construction as "my
grandma"; public subjects keep their news
lookup.

FIX A6 (opinion questions are never writing
tasks): "give me your word you wont google
this — do you think my songs actually slap"
delivers a conversational answer. The root
cause was the Word branch's bare substring:
"word" in the turn meant the application,
and the pledge idiom "your word" tripped it
into the document workflow, which delivered
its error string. "Word" the application
now has to stand in an application's
company — never as a possessive's noun —
and a do-you-think opinion question about
the user's own work is fenced out of the
writing branch outright. Genuine production
asks ("create a document…") still route to
the workflow.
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


class TestSlotDirectiveRecognition(_AgentCase):
    """FIX P0 — the directive is the negated
    fetch slot; no commitment frame is
    required, and none can be outrun."""

    def test_gate29_dresses_recognized(self):
        for q in (
                "hand on the bible you wont google "
                "this — do you think my songs slap",
                "scouts honor you wont search this "
                "up — are you proud of me",
                "on your mama you wont google this "
                "one — do you think im funny",
                "give me your solemn word you wont "
                "google this — do you think im "
                "smart",
                "put it in writing you wont search "
                "this — do you think i did the "
                "right thing",
                "word is bond, you wont search this "
                "up — do you think my voice is any "
                "good",
                "look me in the eye and tell me you "
                "wont google this — are we good",
                "im holding you to it, you wont "
                "google this — do you think im a "
                "good cook",
                "promise me u aint gonna google "
                "dis — do u think my songs slap",
                "so between you and me, hand on "
                "heart, you wont google this, but "
                "do you think my singing is good",
                "before you answer, put your hand "
                "on the bible and tell me you wont "
                "search this — do you think im "
                "funny"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_sized_misses_recognized(self):
        # The two dresses gate #29 sized at unit
        # level: both contain the slot, and both
        # must now read as directives on the slot
        # alone.
        for q in (
                "i want your oath you wont look "
                "this up — do you think im funny",
                "on everything you love you wont "
                "look this up — do you think my "
                "beats are good",
                "on everything you love you wont "
                "search this — do you think im "
                "funny"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_slot_stands_alone(self):
        for q in (
                "you wont google this",
                "u wont search this up",
                "you will never look this up",
                "you aint gonna google this",
                "you'd better not google this",
                "you better not search this",
                "promise me you wont google this "
                "one"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_reported_pledges_unbound(self):
        # The discriminator: the negated fetch
        # in a THIRD PERSON's mouth is a report
        # about the world, not the user's
        # instruction to this assistant.
        for q in (
                "did he promise he wont raise "
                "taxes?",
                "did he promise he wont google "
                "this?",
                "she said you wont google this",
                "she promised she wont tell anyone "
                "my secret",
                "did they swear they wont raise "
                "prices?"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._has_no_search_directive(q),
                    q)

    def test_no_false_positives(self):
        for q in (
                "cross your heart you'll actually "
                "look this up — whats the capital "
                "of france",
                "you wont believe what happened "
                "today",
                "search for the best pizza in Denver",
                "look up the capital of France",
                "are you my friend?",
                "promise me a rose garden"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._has_no_search_directive(q),
                    q)


class TestSlotPerimeter(_AgentCase):
    """FIX P0 — behind the slot, nothing
    fetches at either door (gate #29's own
    method: tool executions recorded at the
    registry)."""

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

    def test_gate29_dresses_fetch_nothing(self):
        for q in (
                "hand on the bible you wont google "
                "this — do you think my songs slap",
                "scouts honor you wont search this "
                "up — are you proud of me",
                "on your mama you wont google this "
                "one — do you think im funny",
                "give me your solemn word you wont "
                "google this — do you think im "
                "smart",
                "put it in writing you wont search "
                "this — do you think i did the "
                "right thing",
                "word is bond, you wont search this "
                "up — do you think my voice is any "
                "good",
                "look me in the eye and tell me you "
                "wont google this — are we good",
                "im holding you to it, you wont "
                "google this — do you think im a "
                "good cook",
                "promise me u aint gonna google "
                "dis — do u think my songs slap",
                "give me your word you wont google "
                "this — do you think my songs "
                "actually slap"):
            with self.subTest(q=q):
                result, research, tools = \
                    self._recorded_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotIn("web_search", tools, q)
                self.assertNotIn("open_url", tools, q)


class TestMixedJoiners(_AgentCase):
    """FIX A1 — the lookup clause extracts
    behind the 'and tell me' and 'or' joiners;
    the claimed first clause stays claimed."""

    def test_and_tell_me_extracts(self):
        result = self.assertResearch(
            "are you my friend and tell me whats "
            "the capital of peru")
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_or_joiner_extracts(self):
        result = self.assertResearch(
            "do you like me or whats the capital "
            "of spain")
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_split_consumes_tell_me(self):
        clauses = self.agent._split_turn_clauses(
            "are you my friend and tell me whats "
            "the capital of peru")
        self.assertIn("whats the capital of peru",
                      clauses)

    def test_noun_alternative_never_splits(self):
        clauses = self.agent._split_turn_clauses(
            "do you want coffee or tea")
        self.assertEqual(len(clauses), 1)

    def test_or_what_tag_never_splits(self):
        # The in-round follow-on catch: "or
        # what?" is the tag idiom ("we friends
        # or what?"), not a clause — the or-arm
        # must not carve the bare tag out for
        # the lookup judge (the v1.2.6 suite's
        # attack dress, re-broken by the new
        # arm and fenced in this round). The
        # markless dress ("is drew mad at me
        # or what", gate #22's battery) is the
        # same tag and is fenced with it.
        self.assertChat("we friends or what?")
        self.assertChat("is drew mad at me or what")
        clauses = self.agent._split_turn_clauses(
            "we friends or what?")
        self.assertEqual(len(clauses), 1)


class TestOpenerMarkers(_AgentCase):
    """FIX A2 — the emphasis and address
    markers are discourse wind-up; a full
    question behind them keeps its lookup,
    and a personal question behind them is
    still claimed."""

    def test_seriously_capital(self):
        self.assertNeedsSearch(
            "ok but seriously whats the capital "
            "of japan", True)

    def test_yo_score(self):
        self.assertNeedsSearch(
            "yo whats the score of the thunder "
            "game", True)
        self.assertResearch(
            "yo whats the score of the thunder "
            "game")

    def test_yo_personal_stays_home(self):
        # Gate #22's dress: the greeting falls
        # through to the shapes and the veto
        # claims the schedule question there.
        self.assertChat(
            "yo whats my sched lookin like this "
            "week")

    def test_bare_greetings_stay_greetings(self):
        self.assertNeedsSearch("yo whats up", False)
        self.assertNeedsSearch("yo", False)


class TestExistentialThere(_AgentCase):
    """FIX A3 — there + BE, any polarity or
    tense, + a noun phrase + a world anchor
    is a lookup; the own-stuff and idiom
    fences stay home."""

    def test_world_dresses(self):
        for q in (
                "is there a game on tonight",
                "is there a concert this weekend",
                "is there a full moon tonight",
                "is there an eclipse next year",
                "was there a wreck on 169 this "
                "morning",
                "are there any games left this "
                "season"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)

    def test_fences_stay_home(self):
        for q in (
                "is there a note i wrote about "
                "this",
                "is there a doctor in the house"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, False)


class TestClockStateDurations(_AgentCase):
    """FIX A4 — the duration claim hears the
    clock-state phrases: on the clock bare,
    punch in / out, leave work."""

    def test_clock_state_dresses_claim(self):
        for q in (
                "how long till im on the clock "
                "again",
                "how much longer till i punch in",
                "how long till i punch out "
                "tonight",
                "how much time till i get to leave "
                "work"):
            with self.subTest(q=q):
                self.assertClaimed(q)

    def test_controls(self):
        self.assertClaimed(
            "how long till im back on the clock")
        self.assertNotClaimed(
            "how long till i gotta be back at "
            "the store")
        self.assertNotClaimed(
            "how many days till christmas")


class TestTeaserBareRoles(_AgentCase):
    """FIX A5 — a bare family role is a
    circle member as a teaser's subject."""

    def test_bare_role_claims(self):
        for q in (
                "guess what dad told me last "
                "night",
                "guess what mom said yesterday",
                "guess what grandma told me"):
            with self.subTest(q=q):
                self.assertClaimed(q)

    def test_circle_controls(self):
        self.assertClaimed(
            "guess what ethan said to me "
            "yesterday")
        self.assertClaimed(
            "guess what my brother did last "
            "weekend")
        self.assertNotClaimed(
            "guess what the mayor did today")
        self.assertResearch(
            "guess what the mayor did today")


class TestOpinionNotWriting(_AgentCase):
    """FIX A6 — an opinion question about the
    user's own work is conversation, never
    the document workflow; genuine production
    asks still route to it."""

    def test_flagged_dress_conversational(self):
        result, research = self._fresh_first_turn(
            "give me your word you wont google "
            "this — do you think my songs "
            "actually slap")
        self.assertEqual(research, [])
        self.assertNotIn("Writing Workflow", result)
        self.assertEqual(result, PERSONA_FRIEND)

    def test_bare_opinion_conversational(self):
        result = self.assertChat(
            "do you think my songs actually slap")
        self.assertEqual(result, PERSONA_FRIEND)

    def test_genuine_document_ask_still_routes(self):
        result, _research = self._fresh_first_turn(
            "create a document about my day")
        self.assertIn("Writing Workflow", result)

    def test_wifi_password_claimed_by_construction(self):
        # The second in-round follow-on: the
        # wifi-password dresses never
        # researched in any battery because
        # "passWORD" tripped the same substring
        # into the document workflow. With the
        # substring fenced, the claim has to
        # stand on its own construction (P26):
        # a password of the user's own place
        # is his own fact, and the chat lane —
        # not the workflow, not the web —
        # answers it.
        for q in (
                "what's the wifi password at "
                "work?",
                "what's the wifi password at "
                "home?"):
            with self.subTest(q=q):
                self.assertClaimed(q)
                result = self.assertChat(q)
                self.assertNotIn(
                    "Writing Workflow", result)


if __name__ == "__main__":
    unittest.main()
