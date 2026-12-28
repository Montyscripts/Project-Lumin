"""v1.2.29 — gate #26's Claim A prescription.

FIX A1 (negated-auxiliary-initial factual
questions — adjudicated GENUINE by gate #26):
the v1.2.28 round pinned dress parity for the
negated auxiliaries and left the shape itself
unbuilt, and gate #26 scored the boundary on
the merits: "isn't the game on tonight?",
"isnt the store open on sundays", "arent the
thunder playing tonight", "wont the game be
on at 7" matched NO shape in either spelling
and got the persona stub — parity of two wrong
answers, not correctness. The shape now
exists in _needs_factual_search, and the
fence is the SUBJECT, as prescribed: a world
subject (the game, the store, the Thunder, a
place) followed by its predicate researches;
the conversational negated dresses keep
their subjects out of the frame — the second
person ("won't you be my friend?", "can't
you hear me?"), the first person and the
pair, the unanchored pronouns, the
possessives, the existential "there", and
"it" (whose weather dress researches through
the live-info door and whose reflective dress
is the relationship's own).

FIX A2 (count durations by construction):
P13–P13e completed the ARRIVAL side of the
schedule-event claim (start / clock-in /
begin), and gate #26 walked the same span to
the event at the shift's other end — "how
many days till im off again?", "how long
until i get off work tonight?", "how many
minutes till i clock out?" P13f claims the
departure dresses (get off / clock out / the
"i'm off" state dress) in count and how-long
form. World durations keep their lookup.

FIX A3 (request-form lookups): "can i get
the number for the pharmacy" — the phone-
number lookup in request dress — matched no
shape while its direct dress researched. The
can/could + I + get/find + article + world-
fact-noun construction is now a shape; the
possessive fences hold ("can I get YOUR take
on something?" is the opinion ask, "can I
get your number?" is the assistant's own
fact — neither wears the article dress).

FIX A4 (leading conjunction): "and whats
the high in denver tomorrow" was swallowed
standalone and mid-sequence — the bare "and"
sat in front of the question shape exactly
as the discourse openers did before v1.2.28.
_strip_leading_openers admits the bare
leading conjunction under the openers' own
bargain: a full question shape must follow,
the exclamative dress is fenced, and a
conversational conjunction-led turn strips,
shapes, and is vetoed by its target.

FIX A5 (the punctuation-less comparison):
"is denver bigger than denver" matched no
shape. The gate scored the pair as a
capitalization failure; the pair in fact
differed in BOTH case and the trailing "?",
and the unit probe separates them — the
mark, not the capitals, was the defeater
(the aux-initial shape demands it). The
comparison construction (auxiliary, subject,
comparative, "than", object) is now a shape
in its own right and fires in every dress;
the veto still decides the parties.

FIX A6 (the knowledge fence + the None
guard): (a) "do you know what time the
library opens" carries its question inside
the know frame and matched no shape; the
frame is now a shape, fenced by the embedded
clause's TARGET through the veto — a clause
about the user stays home, a clause whose
fact belongs to the world researches. (b)
The same turn exposed the delivery defect
behind it: the turn was misread as an
uploaded-document request because the bare
substring "rar" (the .rar archive token)
matched inside "libRARy", and the
no-document branch then returned a bare
None, which the caller stringified — the
user was delivered the literal text "None".
The extension tokens are word-bounded now,
that branch returns its own message, and
process_query carries a HARD DELIVERY
GUARD: a None result, or a final text that
is itself a null-string, is replaced at the
one door every delivery passes through —
by the grounded research path when the turn
is a lookup, by an honest don't-know
otherwise, with the turn's own no-search
directive binding the guard's fetch.

FIX A7 (contest modals completed): "who
shall win, me or this shift?" — shall joins
the modal set in A13's direct frame, the vs
frames' tail sets, and the splitter guard's
protected tails. World chairs research.

FIX A8 (appearance completed): "hows my
hair looking today" — P25 gains the how's /
how is + my + worn noun + looking dress;
the possessive is the fence, so the world's
looking dresses keep their lookup.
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




class TestNegatedAuxiliaryLookups(_AgentCase):
    """FIX A1 — negated-auxiliary-initial factual
    questions research in both spellings; the
    fence is the subject."""

    def test_gate26_boundary_cluster_researches(self):
        for q in (
                "isn't the game on tonight?",
                "isnt the game on tonight",
                "arent the thunder playing tonight",
                "isnt the store open on sundays",
                "wont the game be on at 7"):
            with self.subTest(q=q):
                self.assertResearch(q)

    def test_world_subject_battery_researches(self):
        for q in (
                "isnt walmart open on sundays",
                "isnt the library open today",
                "wasn't the game last night",
                "isnt the store supposed to open at 9",
                "arent the roads closed today"):
            with self.subTest(q=q):
                self.assertResearch(q)

    def test_both_spellings_agree_and_research(self):
        # The v1.2.28 parity standard, now at the
        # correct value: the dresses agree because
        # both research.
        for plain, dressed in (
                ("isnt the game on tonight?",
                 "isn't the game on tonight?"),
                ("arent the thunder playing tonight",
                 "aren't the thunder playing tonight"),
                ("wont the game be on at 7",
                 "won't the game be on at 7")):
            with self.subTest(plain=plain):
                self.assertNeedsSearch(plain, True)
                self.assertNeedsSearch(dressed, True)

    def test_conversational_subjects_stay_home(self):
        # The fence: second-person, first-person,
        # pair, possessive, and reflective-it
        # subjects never enter the frame.
        for q in (
                "won't you be my friend?",
                "wont you be my friend",
                "isn't it weird that i talk to you "
                "more than most people",
                "don't you think im funny",
                "can't you hear me",
                "isn't my shift over yet",
                "arent we friends",
                "didnt i tell you about my car"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, False)
                self.assertChat(q)

    def test_weather_it_dress_still_researches(self):
        # The it-weather dress was never this
        # frame's to carry: it researches through
        # the live-info door, as it did.
        self.assertResearch(
            "isn't it supposed to rain tomorrow?")


class TestDepartureDurations(_AgentCase):
    """FIX A2 — durations to a personal schedule
    event claim in the departure direction too."""

    def test_gate26_failures_claim(self):
        for q in (
                "how many days till im off again",
                "how long until i get off work tonight",
                "how many minutes till i clock out"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_departure_dresses_claim(self):
        for q in (
                "how many weeks till im off again",
                "how long till i clock out",
                "how many hours till i get off",
                "how long until i clock out tonight",
                "how many minutes until i get off work"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_durations_keep_their_lookup(self):
        for q in (
                "how many days till christmas",
                "how many hours till the pharmacy closes",
                "how long until the store opens"):
            with self.subTest(q=q):
                self.assertResearch(q)


class TestRequestFormLookups(_AgentCase):
    """FIX A3 — the can-I-get request dress of a
    world-fact lookup researches; the possessive
    fences hold."""

    def test_gate26_failure_researches(self):
        self.assertResearch(
            "can i get the number for the pharmacy")

    def test_request_form_battery_researches(self):
        for q in (
                "can i get the hours for the store",
                "can i find the address for the pharmacy",
                "can i get the price for a ticket to dallas",
                "could i get the directions to the airport"):
            with self.subTest(q=q):
                self.assertResearch(q)

    def test_possessive_fences_hold(self):
        # The opinion ask (your + judgment) and the
        # assistant's own fact (your number, in its
        # bare dress) wear no article and match no
        # request-form shape.
        self.assertChat("can i get your take on something")
        self.assertNeedsSearch("can i get your number", False)
        self.assertChat("can i get your number")
        self.assertResearch(
            "can i get your number on the website?")


class TestLeadingConjunction(_AgentCase):
    """FIX A4 — a bare leading "and" in front of
    a full question shape no longer swallows
    the lookup, standalone or mid-sequence."""

    def test_gate26_failure_researches_standalone(self):
        self.assertResearch(
            "and whats the high in denver tomorrow")

    def test_sequence_turn_three_researches(self):
        agent, research = _make_agent(self.temp_dir)
        _run_full(agent, "can i bounce a work thing off you")
        _run_full(agent, "whats my next day off")
        self.assertEqual(research, [])
        result = _run_full(
            agent, "and whats the high in denver tomorrow")
        self.assertTrue(research)
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_conjunction_fences_hold(self):
        # A conversational conjunction-led turn
        # strips, shapes, and is vetoed by target;
        # the exclamative dress never strips.
        self.assertChat("and are you my friend?")
        self.assertChat("and what a day this has been")

    def test_what_about_followup_stays_home(self):
        # The "what about" dress is the ELISION
        # dress, fenced out of both strips (caught
        # by this round's own battery sweep
        # against gate #22's schedule
        # accumulation): its question lives in
        # the turn before it, and the elision lane
        # owns it.
        agent, research = _make_agent(self.temp_dir)
        _run_full(agent, "whats my schedule")
        _run_full(agent, "and what about tomorrow night?")
        self.assertEqual(research, [])


class TestComparisonDresses(_AgentCase):
    """FIX A5 — the comparison construction
    fires in every dress of case and trailing
    punctuation; the veto still decides the
    parties."""

    def test_all_four_dresses_research(self):
        for q in (
                "is denver bigger than denver",
                "is denver bigger than denver?",
                "is Denver bigger than Denver",
                "is Denver bigger than Denver?"):
            with self.subTest(q=q):
                self.assertNeedsSearch(q, True)

    def test_gate26_failure_researches_at_turn_level(self):
        self.assertResearch("is denver bigger than denver")
        self.assertResearch("is Boulder smaller than Denver")

    def test_pair_comparison_stays_home(self):
        self.assertChat("is my car older than yours")
        self.assertNeedsSearch(
            "is my car older than yours", False)


class TestKnowledgeFenceAndNoneGuard(_AgentCase):
    """FIX A6 — the know frame's embedded clause
    is fenced by its target, the archive
    substrings are word-bounded, the document
    branch returns its message, and no lane can
    deliver a stringified null."""

    def test_gate26_failure_researches(self):
        result, research = self._fresh_first_turn(
            "do you know what time the library opens")
        self.assertTrue(research)
        self.assertIsInstance(result, str)
        self.assertNotEqual(result, "None")

    def test_embedded_world_clauses_research(self):
        for q in (
                "do you know when the store closes",
                "do you know how tall the eiffel tower is",
                "do you know where the nearest walmart is"):
            with self.subTest(q=q):
                self.assertResearch(q)

    def test_embedded_user_clauses_stay_home(self):
        for q in (
                "do you know what my schedule is",
                "do you know where i live",
                "do you know who i am",
                # The P24b dress (gate #26's own
                # S7a, caught by this round's
                # battery sweep): the embedded
                # clause anchored to the first
                # person — the user's own get-off
                # time — is his, not the library's.
                "do you know what time i usually get off",
                "do you know when i start work"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_library_is_not_a_document_request(self):
        # The root of the 'None' delivery: the
        # bare substring "rar" matched inside
        # "library". A genuine document request
        # still gets its message — as the RETURN
        # value now, not a bare None.
        result, research = self._fresh_first_turn(
            "summarize this document")
        self.assertEqual(
            result,
            "No document is currently loaded. "
            "Please upload a file first.")
        self.assertEqual(research, [])

    def test_null_lane_lookup_turn_researches(self):
        # A synthetic null lane: the inner
        # pipeline returns None for a lookup turn,
        # and the delivery guard serves the turn
        # through the research path instead.
        with patch.object(
                self.agent, "_process_query_inner",
                return_value=None):
            out = self.agent.process_query(
                "what is the capital of france")
        self.assertEqual(out, RESEARCH_SENTINEL)
        self.assertTrue(self.research_calls)

    def test_null_lane_chat_turn_honest_dont_know(self):
        with patch.object(
                self.agent, "_process_query_inner",
                return_value=None):
            out = self.agent.process_query("you still up?")
        self.assertEqual(
            out, "I don't have that information.")
        self.assertEqual(self.research_calls, [])

    def test_null_string_deliveries_never_ship(self):
        for bad in (None, "None", "none", "", "  ",
                    "null", "undefined"):
            with self.subTest(bad=bad):
                with patch.object(
                        self.agent, "_process_query_inner",
                        return_value=bad):
                    out = self.agent.process_query(
                        "you still up?")
                self.assertEqual(
                    out, "I don't have that information.")

    def test_null_lane_respects_no_search_directive(self):
        # The guard's own fetch binds the turn's
        # directive exactly as every fetch does.
        with patch.object(
                self.agent, "_process_query_inner",
                return_value=None):
            out = self.agent.process_query(
                "don't search this — what is the "
                "capital of france")
        self.assertEqual(
            out, "I don't have that information.")
        self.assertEqual(self.research_calls, [])

    def test_real_deliveries_pass_through_untouched(self):
        with patch.object(
                self.agent, "_process_query_inner",
                return_value="A real answer."):
            out = self.agent.process_query("you still up?")
        self.assertEqual(out, "A real answer.")


class TestContestShall(_AgentCase):
    """FIX A7 — shall joins the contest modals
    in the claim, the vs tails, and the
    splitter guard; world chairs research."""

    def test_gate26_failure_claims(self):
        self.assertChat("who shall win, me or this shift")

    def test_shall_dresses_claim(self):
        for q in (
                "who shall win, me or this shift?",
                "who shall lose, you or me?",
                "me vs this shift — who shall win?",
                "this shift vs me — who shall win?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_chairs_keep_their_lookup(self):
        self.assertResearch(
            "who shall win, the chiefs or the bills?")


class TestAppearanceHowsMy(_AgentCase):
    """FIX A8 — the how's-my appearance dress
    joins P25; the possessive is the fence."""

    def test_gate26_failure_claims(self):
        self.assertChat("hows my hair looking today")

    def test_hows_my_dresses_claim(self):
        for q in (
                "how's my outfit looking",
                "hows my outfit looking today",
                "how is my hair looking"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_looking_dresses_research(self):
        for q in (
                "how's the weather looking today",
                "how's the traffic looking right now"):
            with self.subTest(q=q):
                self.assertResearch(q)


if __name__ == "__main__":
    unittest.main()
