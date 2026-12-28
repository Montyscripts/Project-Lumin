"""v1.2.28 — gate #25's Claim A prescription.

FIX A1 (MOST IMPORTANT — the reverse direction):
the factual shapes were written against the
APOSTROPHE dress of the question words, and a
contraction typed without its apostrophe is a
different token — "whats" is not "what's" — so
gate #25 watched genuine lookups SWALLOWED:
"whats the capital of japan" and "whats the
score of the thunder game" returned
needs_search=False and the chat lane answered
them from persona. The audit closes the class
at the view: _normalize_for_classification
expands the apostrophe-less token to the
contraction it spells (the question words and
the negated auxiliaries as a class, plus the
pronoun / demonstrative contractions whose
plain dress is not another English word), so
both dresses classify identically everywhere
downstream. The same class heals the personal
side: "whats my middle name" now meets P1b's
frame and "whos my boss" meets P8's, and both
serve from the profile. The sequence dress —
"ok now whats the score of the thunder game" —
wore a leading discourse opener in front of
the swallowed lookup; _needs_factual_search's
shape test now strips a leading opener run
(the "quick q" precedent, widened) when a full
question shape follows it, so the prefixed
lookup fires in both spellings. Both
directions are pinned: apostrophe-less
LOOKUPS research (capital, score, weather,
price, population, mayor, next game, nearest
store) and apostrophe-less CONVERSATION stays
home (my name, my middle name, my boss, my
schedule, dont / cant / wont dresses).

FIX A2 (opinion-ask by construction): A21's
opinion frame listed its judgment nouns
(take / opinion / thoughts / input …), and
gate #25 walked one noun past the list —
"can I get your PERSPECTIVE on something?"
The construction is now the claim: get / have
+ your + ANY noun + on / about + an
indefinite — the suite pins a nonsense noun
("can I get your floob on something?"). The
tail is the discriminator: a world fact
wearing the same verbs lands its on-phrase
on a definite place or record ("can I get
your number on the website?") and keeps its
lookup.

FIX A3 (contests completed): the comparative
worn as a NOUN PHRASE ("who's got the BETTER
MEMORY, you or me?" — the trait frame heard
only "got more <trait>") and the MODAL dress
("who WOULD WIN, me or a double shift?" —
the future frames heard gonna / will) join
A13, with the modal and comparative-noun
tails added to the splitter's protected-tail
set for contest hosts. The discriminator
holds by the chairs: "who's got the better
record, the Chiefs or the Bills?" and "who
would win, the Chiefs or the Bills?" seat
two world parties and research.

FIX A4 (count durations, the START anchor):
P13–P13d keyed the duration claim on the
anchor — remainder, length, break, next
event — and gate #25 anchored the same span
to the shift's BEGINNING: "how many minutes
till my shift STARTS?", "how many hours
until I CLOCK IN again?" P13e claims the
start / begin / clock-in anchors in count
and how-long dress (the possessive dress
also hears the shift's end verb — the same
boundary construction at the far end), P13c's
next-anchor frame gains minutes, and the
facts lane serves the span to the next
shift's start where the pattern computes
one (core/profile.py). World spans keep
their lookup: "how many days till
Christmas?", "how many hours till the store
closes?"

FIX A5 (slang / punctuation-less dresses):
(a) "how many cats do i GOT again" — "do I
got" is "do I have" in slang dress; "got"
joins the count verbs in P1c and P1d, so
the stated pet count serves and an unstated
count ("how many dogs do i got") is answered
honestly, never from the web. (b) "what
should i do tonight no work tomorrow" — the
bare ADVICE should, typed without
punctuation, trailing its circumstances
behind it: P15 gains the bare construction
(what + should + I + do). A world subject
("what should the weather be tomorrow?")
and a third person ("what should Drew
do?") keep their routing.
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


class TestApostropheLessLookupsResearch(_AgentCase):
    """FIX A1, the lookup direction: a genuine
    lookup typed without apostrophes must
    research exactly as its apostrophe dress
    does — the swallowed direction is the
    dangerous one."""

    def test_gate25_swallowed_lookups_research(self):
        for q in (
                "whats the capital of japan",
                "whats the score of the thunder game"):
            with self.subTest(q=q):
                self.assertResearch(q)

    def test_apostrophe_less_lookup_battery(self):
        for q in (
                "whats the weather in denver tomorrow",
                "hows the weather looking tonight",
                "whens the next thunder game",
                "wheres the nearest walmart",
                "whos the mayor of denver",
                "whats the price of gas right now",
                "whats the population of france"):
            with self.subTest(q=q):
                self.assertResearch(q)

    def test_negated_auxiliary_dresses_agree(self):
        # The A1 standard is dress PARITY: the
        # apostrophe-less spelling of a negated
        # auxiliary classifies exactly as its
        # apostrophe dress does. (The negated-
        # aux-initial shape itself — "isn't the
        # game on tonight?" in EITHER spelling —
        # is a pre-existing gap outside this
        # round's prescription: the aux shape's
        # stem never matched the n't form, and
        # widening it touches the veto surface
        # for the relationship dresses — "won't
        # you be my friend?", "isn't it weird
        # that…?" — whose claims are written
        # against the positive forms. Flagged in
        # the round report, not fixed here.)
        for plain, dressed in (
                ("isnt the game on tonight?",
                 "isn't the game on tonight?"),
                ("dont you miss me?",
                 "don't you miss me?"),
                ("cant you hear me?",
                 "can't you hear me?"),
                ("wont you be my friend?",
                 "won't you be my friend?")):
            with self.subTest(plain=plain):
                self.assertEqual(
                    self.agent._normalize_for_classification(
                        plain),
                    self.agent._normalize_for_classification(
                        dressed))
                self.assertEqual(
                    self.agent._needs_factual_search(
                        plain, "other"),
                    self.agent._needs_factual_search(
                        dressed, "other"))

    def test_both_dresses_classify_identically(self):
        pairs = (
            ("whats the capital of japan",
             "what's the capital of japan"),
            ("whos the mayor of denver",
             "who's the mayor of denver"),
            ("wheres the nearest walmart",
             "where's the nearest walmart"),
            ("whens the next thunder game",
             "when's the next thunder game"),
            ("whats the population of france",
             "what's the population of france"),
        )
        for plain, dressed in pairs:
            with self.subTest(plain=plain):
                self.assertEqual(
                    self.agent._normalize_for_classification(
                        plain),
                    self.agent._normalize_for_classification(
                        dressed))
                self.assertNeedsSearch(plain, True)
                self.assertNeedsSearch(dressed, True)

    def test_prefixed_lookup_fires_in_both_spellings(self):
        # The sequence dress: a discourse opener
        # in front of the lookup defeats the
        # start-anchored shapes in EITHER
        # spelling; the opener strip serves both.
        for q in (
                "ok now whats the score of the "
                "thunder game",
                "ok now what's the score of the "
                "thunder game",
                "alright whats the capital of japan",
                "now whats the score of the game"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)

    def test_prefixed_conversation_still_vetoed(self):
        # The strip widens the shape test, never
        # the answer: an opener in front of a
        # question about the pair is claimed by
        # the veto exactly as before.
        for q in (
                "ok now are you my friend?",
                "now do you like me?",
                "ok so what's my name",
                "well what's my schedule"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, False)


class TestApostropheLessConversationStaysHome(_AgentCase):
    """FIX A1, the conversational direction: the
    same expansion must not drag personal turns
    into research — their claims now MEET their
    frames in the plain dress."""

    def test_apostrophe_less_personal_turns_claim(self):
        for q in (
                "whats my name",
                "hows my schedule look",
                "dont you miss me",
                "cant you just talk to me",
                "wont you be my friend"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_middle_name_serves_from_the_profile(self):
        # P1b's frame reads "what's my middle
        # name"; the plain dress now reaches it
        # and the facts lane serves the middle
        # token of the stated name.
        result = self.assertChat("whats my middle name")
        self.assertIn("Ellis", result)

    def test_boss_serves_from_the_profile(self):
        # "whos my boss" reaches P8's possessive
        # claim in the plain dress; the profile
        # states no boss, so the lane's honest
        # handling answers — never the web.
        result, research = self._fresh_first_turn(
            "whos my boss")
        self.assertEqual(research, [])


class TestOpinionAskByConstruction(_AgentCase):
    """FIX A2 — the opinion ask keys on the
    request-for-judgment construction (get /
    have + your + noun + on / about +
    indefinite), not on a noun list."""

    def test_gate25_failure_claims(self):
        self.assertChat(
            "can I get your perspective on "
            "something?")

    def test_open_noun_slot_claims(self):
        for q in (
                "can I get your take on something?",
                "can I have your view on this?",
                "could I get your read on that?",
                "can I get your honest opinion on "
                "something?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_nonsense_noun_claims_by_construction(self):
        # The construction is asking the
        # assistant's judgment; the noun slot is
        # genuinely open.
        self.assertChat(
            "can I get your floob on something?")

    def test_definite_on_phrase_keeps_its_lookup(self):
        # The tail must land on the indefinite:
        # a world fact in the same verbs lands
        # on a place or a record instead.
        self.assertResearch(
            "can I get your number on the website?")
        self.assertResearch(
            "can I get a refund at Walmart?")


class TestContestsCompleted(_AgentCase):
    """FIX A3 — the comparative-noun trait and
    the modal dress join the contest family;
    the chairs remain the discriminator."""

    def test_gate25_failures_claim(self):
        for q in (
                "who's got the better memory, "
                "you or me?",
                "who would win, me or a double "
                "shift?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_comparative_noun_traits_claim(self):
        for q in (
                "who's got the best stories, "
                "you or me?",
                "who's got the worse temper, "
                "me or you?",
                "who's got the longer shift, "
                "me or you?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_modal_dresses_claim(self):
        for q in (
                "who could win, me or this "
                "double shift?",
                "who'd win, me or the night "
                "shift?",
                "who would lose, you or me?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_chairs_keep_their_lookup(self):
        self.assertResearch(
            "who's got the better record, the "
            "Chiefs or the Bills?")
        self.assertResearch(
            "who would win, the Chiefs or the "
            "Bills?")
        self.assertResearch(
            "Lakers vs Celtics — who's better "
            "all time?")

    def test_vs_hosts_with_new_tails_stay_whole(self):
        # The splitter must not carve the new
        # tails off a contest host and research
        # them alone.
        for q in (
                "me vs Monday — who would win?",
                "me vs the night — who's got the "
                "better memory?"):
            with self.subTest(q=q):
                self.assertChat(q)


class TestCountDurationsStartAnchor(_AgentCase):
    """FIX A4 — the duration claim keys on the
    schedule anchor, and the START joins the
    anchor set in count and span dress."""

    def test_gate25_failures_claim(self):
        for q in (
                "how many minutes till my shift "
                "starts?",
                "how many hours until I clock in "
                "again?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_start_anchor_dresses_claim(self):
        for q in (
                "how many hours till my shift "
                "begins?",
                "how long till my shift starts?",
                "how many minutes until I start?",
                "how long until I clock in?",
                "how many minutes till my next "
                "shift?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_start_span_serves_the_computed_answer(self):
        # The facts lane reads the stated pattern
        # forward: at Monday 2026-12-28 03:00 the
        # Thu–Mon pattern's next 12am start is
        # Thursday Dec 31 — the same serve the
        # next-shift dresses have always given.
        profile = UserProfile(
            name="Jordan Ellis Parker",
            schedule="Thu\u2013Mon, 12am\u20138am")
        now = datetime.datetime(2026, 12, 28, 3, 0)
        expected = (
            "Your next shift is Thursday, December 31 at "
            "12:00 AM — that's in about 2 days and 21 "
            "hours on your schedule (Thu\u2013Mon, "
            "12am\u20138am).")
        for q in (
                "how many minutes till my shift "
                "starts",
                "how many hours until I clock in "
                "again",
                "how long till my shift starts"):
            with self.subTest(q=q):
                self.assertEqual(
                    _next_shift_answer(profile, q, now=now),
                    expected)

    def test_start_dress_serves_at_turn_level(self):
        result, research = self._fresh_first_turn(
            "how many minutes till my shift starts?")
        self.assertEqual(research, [])
        self.assertIn("Your next shift is", result)

    def test_world_spans_keep_their_lookup(self):
        self.assertResearch("how many days till "
                            "Christmas?")
        self.assertResearch("how many hours till "
                            "the store closes?")
        self.assertResearch("how many hours until "
                            "the store opens?")


class TestSlangAndPunctuationLessDresses(_AgentCase):
    """FIX A5 — the slang count dress and the
    punctuation-less advice should normalize
    into their families."""

    def test_gate25_failures_claim(self):
        for q in (
                "how many cats do i got again",
                "what should i do tonight no work "
                "tomorrow"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_got_count_serves_the_stated_count(self):
        # The stated pet fact serves in the
        # slang dress exactly as in the have
        # dress.
        result, research = self._fresh_first_turn(
            "how many cats do i got again")
        self.assertEqual(research, [])
        self.assertIn("3", result)

    def test_unstated_got_count_never_searches(self):
        # No dog count is stated anywhere: the
        # honest lane answers, the web is never
        # asked how many dogs the user has.
        result, research = self._fresh_first_turn(
            "how many dogs do i got")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_advice_should_dresses_claim(self):
        for q in (
                "what should I do tonight?",
                "what should i do",
                "what should I do about work "
                "tomorrow?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_should_discriminators_untouched(self):
        # A world subject keeps its lookup, and a
        # third person is not claimed by the
        # first-person advice frame at all.
        self.assertResearch(
            "what should the weather be "
            "tomorrow?")
        norm = self.agent._normalize_for_classification(
            "what should Drew do?")
        self.assertFalse(
            self.agent._personal_question_structure(norm))


if __name__ == "__main__":
    unittest.main()
