"""v1.2.25 — gate #22's Claim A prescription.

FIX A1 (count durations, any user-schedule
anchor): P13's family keyed the duration claim
on the anchor — shift, next shift / day off,
payday — and gate #22 walked the same remainder
anchored one event over: "how many minutes
till my BREAK?", "how long till my break?",
"how many minutes until my LUNCH?", "how many
hours till I GET A BREAK?" The break is an
event inside the user's own shift exactly as
the get-off is; P13d claims the anchor (break /
lunch, count or how-long dress, the get-a-break
dress, and the break's own length). The stated
pattern names no break, so the claim is the
bar — the lane answers honestly from context
rather than asking the web when his break is.

FIX A2 (local-state version / inventory): P1e
claimed the local-state COUNT ("how many
models are installed?"), and gate #22 walked
the local-state FACT — "what version of
Windows do I HAVE?" — into web search, which
cannot know what is installed on the machine
the user is talking to. P22 claims the
first-person possession of a version or
inventory fact (version questions closed by
"do I have / use / run" or "am I running",
inventory amounts over the machine's own
resources, the machine's own identifiers in
possessive dress). The discriminator is the
possessor: "what version of Windows is
LATEST?" names no first person and keeps its
lookup.

FIX A3 (permission openers by construction):
A21 heard the opener's literal verbs, and gate
#22 walked the same ask in the two dresses
speech actually wears — the IDIOM ("can I pick
your brain?", "can I bend your ear?") and the
HONESTY opener ("can I be honest with you?",
"let me be real with you"). Both are the
opener construction — a communicative act
whose only audience is the assistant — and
both claim in A21 now. The discriminator is
the idiom's object: "can I pick UP my order
early?" is a store's policy question; the
idiom's object is the assistant's own body
part in possessive dress.

FIX A4 (what-time get-off): P6e claimed the
shift's END in its end/finish dresses and P13
has heard "when do I get off?" since v1.2.18,
but the WHAT-TIME dress of the get-off itself
("what time do I get off tonight?") fell
between the families and researched. P6e
claims the dress and core/profile.py serves
the stated end clock for it, mirroring the
end/finish serves.

FIX A5 (P1f money-out): P1f claimed the
money coming IN (make / earn / get) and gate
#22 walked the same first-person amount going
OUT — "how much did I SPEND at FreshMart last
week?", "how much do I PAY for rent?", "how
much did it COST ME?" The verb's direction
was never the claim; the first-person subject
is. P1f now hears spend / pay / owe in every
dress and the cost-me frame, completing P10's
transaction shapes (their possessive gate is
superseded, recorded at P10). The
discriminator is unchanged and third-party.

FIX A6 (past personal-event recall): "when's
the last time I took a day off?", "when did I
last see the dentist?", "how long since I had
a day off?" ask after the user's OWN past.
P6c claimed the work instance because the
schedule serves it; P23 claims the family —
a last-time frame over a first-person event
is a recall of the user's life in every dress.

FIX A7 (playful user-vs-X comparison): A13
heard the comparative adjective, and gate #22
walked the same pair-comparison in contest
dress — "who's WINNING, me or the night
shift?", "me vs the night — who's up?" — where
one party is the user's own evening wearing a
name. A13 claims the contest dress (a first-
or second-person party is required), and the
mixed-turn splitter's new contest guard keeps
the vs-frame's tail from being carved off and
researched standalone. A contest between two
world entities keeps its lookup.

FIX A8 (routine-sequence habit dress): P20
keyed the habit claim on the frequency
adverb, and gate #22 walked the same routines
in SEQUENCE dress — "what's the FIRST THING I
do when I get home?", "what do I do FIRST
when I wake up?" — where the habit marker is
the ordinal. P20 claims the sequence frames.

FIX A9 (the recall residual, closed): gate
#21 scored "remind me how many hours my shift
is" a serve gap — the recall inversion's
general scan assumed everything after the
wh-words was subject + verb, so the measure
noun rode in front of the subject and the
scan produced the salad "how many IS hours my
shift", which no serve recognizes. The scan
now absorbs the measure noun into the
wh-phrase ("how many HOURS …") and the
of-phrase into "what kind OF <noun>", so the
inversion produces the direct form and the
serve lands. The generated invariant below is
extended to the multi-word wh dresses.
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



class TestBreakAnchors(_AgentCase):
    """FIX A1 — durations anchored to the user's
    own break / lunch claim in every dress."""

    def test_gate22_failures_claim(self):
        for q in (
                "how many minutes till my break?",
                "how long till my break?",
                "how many minutes until my lunch?",
                "how many hours till I get a break?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_break_dresses_claim(self):
        for q in (
                "how long until my break?",
                "how many hours till my lunch?",
                "how long is my break?",
                "how many minutes is my lunch?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_anchor_discriminator(self):
        # A span ending at the WORLD's event names
        # no personal anchor and keeps its lookup.
        self.assertResearch(
            "how many minutes till the store opens?")
        self.assertResearch(
            "how long until the movie starts?")


class TestLocalState(_AgentCase):
    """FIX A2 — version / inventory facts about
    the user's own machine claim local-state."""

    def test_gate22_failure_claims(self):
        self.assertChat("what version of Windows do I have?")

    def test_local_state_dresses_claim(self):
        for q in (
                "what version of Python do I have installed?",
                "what version of the app am I running?",
                "what version of Chrome do I use?",
                "how much storage do I have?",
                "what's my IP address?",
                "what's my computer name?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_version_discriminator(self):
        # The world's current release names no
        # first person and keeps its lookup.
        self.assertResearch(
            "what version of Windows is latest?")
        self.assertResearch(
            "what version of Android just came out?")


class TestPermissionIdiomHonesty(_AgentCase):
    """FIX A3 — the opener construction in its
    idiom and honesty dresses."""

    def test_gate22_failures_claim(self):
        for q in (
                "can I pick your brain?",
                "can I be honest with you?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_idiom_and_honesty_dresses_claim(self):
        for q in (
                "can I bend your ear?",
                "may I be frank with you?",
                "can I be real with you?",
                "let me be honest with you",
                "let me be real with you"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_pickup_discriminator(self):
        # A store's policy is not an idiom: the
        # pickup's object is the user's order, not
        # the assistant's body part.
        self.assertResearch("can I pick up my order early?")
        self.assertResearch("can I get a refund at Walmart?")


class TestWhatTimeGetOff(_AgentCase):
    """FIX A4 — the what-time get-off dress
    claims and serves the stated end clock."""

    def test_gate22_failure_serves_end(self):
        result = self.assertChat(
            "what time do I get off tonight?")
        self.assertEqual(
            result, "Your shift ends at 8:00 AM on "
                    "your schedule (Thu–Mon, "
                    "12am–8am).")

    def test_get_off_dresses_serve(self):
        for q in (
                "what time do I get off?",
                "what time does my shift get off?"):
            with self.subTest(q=q):
                result = self.assertChat(q)
                self.assertEqual(
                    result, "Your shift ends at 8:00 AM "
                            "on your schedule (Thu–Mon, "
                            "12am–8am).")

    def test_store_close_discriminator(self):
        self.assertResearch("what time does the store close?")


class TestMoneyOut(_AgentCase):
    """FIX A5 — first-person amounts claim in
    the money-out direction too."""

    def test_gate22_failures_claim(self):
        for q in (
                "how much did I spend at FreshMart last week",
                "how much do I pay for rent?",
                "how much did it cost me?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_money_out_dresses_claim(self):
        for q in (
                "how much did I pay for my car?",
                "how much have I spent this month?",
                "how much did I spend on my house?",
                "how much do I owe on my car?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_third_party_discriminator(self):
        self.assertResearch(
            "how much did the store make last night?")
        self.assertResearch(
            "how much did he spend at the store?")


class TestPastEventRecall(_AgentCase):
    """FIX A6 — last-time frames over first-
    person events claim personal recall."""

    def test_gate22_failures_claim(self):
        for q in (
                "when's the last time I took a day off",
                "when did I last see the dentist?",
                "how long since I had a day off?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_recall_dresses_claim(self):
        for q in (
                "when was the last time I worked a double?",
                "when did I last call my grandma?",
                "how long has it been since I slept in?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_third_party_discriminator(self):
        # A third party's last time names no first
        # person and keeps its lookup.
        self.assertResearch(
            "when's the last time the store closed "
            "early?")
        self.assertResearch(
            "when's the last time he called you?")


class TestPlayfulContest(_AgentCase):
    """FIX A7 — the contest dress of the pair
    comparison, and the splitter's contest
    guard for the vs-frame's tail."""

    def test_gate22_failures_claim(self):
        for q in (
                "who's winning, me or the night shift?",
                "me vs the night — who's up?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_contest_dresses_claim(self):
        for q in (
                "who's more tired, me or you?",
                "who's losing, me or this shift?",
                "you vs me — who's ahead?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_contest_discriminator(self):
        # A real score is a world fact: both
        # parties world entities, no lookup lost.
        self.assertResearch(
            "who's winning, the Thunder or the Lakers?")
        self.assertResearch(
            "who's winning the game right now?")


class TestRoutineSequence(_AgentCase):
    """FIX A8 — the sequence dress of the habit
    family: the ordinal is the habit marker."""

    def test_gate22_failures_claim(self):
        for q in (
                "what's the first thing I do when I get home",
                "what do I do first when I wake up?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_sequence_dresses_claim(self):
        for q in (
                "what's the last thing I do before bed?",
                "what do I do last at night?",
                "what's my routine after work?"):
            with self.subTest(q=q):
                self.assertChat(q)


# The serve surface for the recall invariant,
# extended to the multi-word wh dresses (FIX
# A9): every direct question the seeded profile
# serves deterministically. The test computes
# each serve live and GENERATES its recall
# dress mechanically (the statement-order undo
# below) — no hand-listed pairs.
RECALL_SERVE_SURFACE_V1225 = (
    "what is my name?",
    "where do I live?",
    "what is my job?",
    "what is my schedule?",
    "what are my cats?",
    "what are my cats called?",
    "how many cats do I have?",
    "what is my middle name?",
    "when do I work next?",
    "what time does my shift start?",
    "how long is my shift?",
    "when is my next shift?",
    "when is my next day off?",
    "what do I do for work?",
    # The multi-word wh dresses (v1.2.25):
    "how many hours is my shift?",
    "how many minutes is my shift?",
    "what time does my shift end?",
    "what kind of work do I do?",
)

_BE_AUX = {"is", "are", "was", "were", "am"}
_DO_AUX = {"do", "does", "did"}


def _statement_order(direct: str) -> str:
    """The mechanical statement-order dress of a
    direct question (the v1.2.23 generator,
    carried forward): do-support drops out,
    re-inflecting a third-person verb, and a
    be-auxiliary steps behind its subject,
    pausing before a trailing participle."""
    toks = direct.rstrip("?").split()
    wh_len = 2 if (
        toks[0] == "how" or toks[:2] == ["what", "time"]
    ) else 1
    aux_idx = None
    for i in range(wh_len, len(toks)):
        if toks[i] in _BE_AUX or toks[i] in _DO_AUX:
            aux_idx = i
            break
    assert aux_idx is not None, direct
    aux = toks[aux_idx]
    head = toks[:wh_len]
    between = toks[wh_len:aux_idx]
    after = toks[aux_idx + 1:]
    if aux in _DO_AUX:
        if after[0].lower() in ("i", "we"):
            subject, verb, tail = \
                after[:1], after[1], after[2:]
        else:
            subject, verb, tail = \
                after[:-1], after[-1], []
        if subject[0].lower() not in ("i", "we") and \
                not verb.endswith("s"):
            verb = verb + "s"
        return " ".join(
            head + between + subject + [verb] + tail)
    if len(after) >= 2 and re.search(r"ed$|en$", after[-1]):
        return " ".join(
            head + between + after[:-1] + [aux, after[-1]])
    return " ".join(head + between + after + [aux])


class TestRecallMultiWordWh(_AgentCase):
    """FIX A9 — the recall inversion absorbs the
    multi-word wh-phrase, so the residual serve
    lands through the recall dress."""

    def test_gate22_residual_serves(self):
        result, research = self._fresh_first_turn(
            "remind me how many hours my shift is")
        self.assertEqual(research, [])
        self.assertNotIn("set_reminder", result)
        self.assertEqual(
            result, "Your shift is 8 hours on your "
                    "schedule (Thu–Mon, 12am–8am).")

    def test_inversion_unit_set(self):
        cases = {
            "remind me how many hours my shift is":
                "how many hours is my shift",
            "remind me how many cats i have":
                "how many cats do i have",
            "remind me what kind of work i do":
                "what kind of work do i do",
            "remind me what kind of person i am":
                "what kind of person am i",
            "remind me what time my shift ends":
                "what time does my shift end",
            "remind me how long my shift is":
                "how long is my shift",
        }
        for low, expected in cases.items():
            with self.subTest(low=low):
                self.assertIn(
                    expected,
                    LuminAgent._recall_embedded_question(
                        low))

    def test_invariant_generated_from_serve_surface(self):
        profile = parse_user_profile(SEED_USER)
        for direct in RECALL_SERVE_SURFACE_V1225:
            with self.subTest(direct=direct):
                serve = personal_facts_answer(
                    profile, direct.lower())
                self.assertIsNotNone(
                    serve, f"serve surface: {direct}")
                dress = _statement_order(direct)
                recall = f"remind me {dress}"
                result, research = \
                    self._fresh_first_turn(recall)
                self.assertEqual(research, [], recall)
                self.assertNotIn(
                    "set_reminder", result, recall)
                self.assertEqual(result, serve, recall)

    def test_genuine_reminder_still_fires(self):
        result, _research = self._fresh_first_turn(
            "remind me to buy cat food Friday")
        self.assertIn("set_reminder", result)


if __name__ == "__main__":
    unittest.main()
