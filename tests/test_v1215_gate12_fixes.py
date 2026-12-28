"""v1.2.15 gate #12 fixes (Dec 27, 2026).

Gate #12 returned Claims B and C CLEAN (B for the
eighth gate running) and the no-search perimeter
holding, but Claim A NOT CLEAN on seven fresh
failures in two clusters:

    what version are you?
    when were you last updated?
    what model are you running?
    who made this app?
    can you update yourself?
    my mom keeps asking what's my name — she means
        HER name, what do I tell her?
        -> served "You're Jordan Ellis Parker."
    how many songs have I made?

plus the note it scored as a fix this round:
"what's his name?" (after a turn about the user's
brother) researched.

FIX A1 — app-meta / assistant-self (A16 in
_assistant_question_structure): questions about the
APP itself — version, recency, the running model,
app origin, self-capability — had NO family at all;
the origin frames stopped at "who made you", so one
step to the side every one of them web-searched.
The claim is structural (the target is the app);
serving is deterministic where a local source of
truth exists — the version from package.json, the
active model from the attribution state the
per-message pill reads — and the chat lane's
honest handling everywhere else. No fabricated
dates, no invented maker.

FIX A2 — reported speech on the DETERMINISTIC
facts lane: gate #8's guard kept a third party's
reported question out of research, but the facts
lane still ANSWERED it, serving the user's own
name for a question the turn itself reassigns to
the mother. The serve now stays silent under an
explicit referent reassignment ("she means HER
name") and under a reported-speech frame governing
an embedded first-person fact clause. The user's
own direct questions serve exactly as before.

FIX A3 — first-person counts in general (P1d in
_personal_question_structure): P1c claimed the
pet count; an activity count ("how many songs
have I made?") escaped the same way. The claim is
the first-person subject — have/own, have + past
participle, did + verb — not the noun. Third-party
counts keep their lookup at the classifier level.

FIX A4 — the pronoun-referent guard
(_unanchored_pronoun_fact_question, consulted by
_conversational_target): a fact question whose
subject is an unanchored third-person pronoun is
never a standalone web lookup — the web cannot
resolve the pronoun either. A world anchor in the
same turn ("the guy who wrote Hamlet") resolves
the pronoun to a public figure and the lookup
stands.

No real network is used anywhere in this file.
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

from core.agent import LuminAgent

FAKE_MODELS = ["llama3.2:3b", "llama3.1:8b", "dolphin3", "qwen2.5vl:7b"]

SEED_IDENTITY = (
    "# IDENTITY.md\n\n"
    "- **Name:** Nova\n"
    "- **Vibe:** Funny, warm, strong, street-smart bro — casual, "
    "loose, relaxed, confident and direct.\n"
)
SEED_USER = (
    "# USER.md\n\n"
    "- **Name**: Jordan Ellis Parker\n"
    "- **Location**: Denver, Colorado\n"
    "- **Job**: Night shift at a coffee shop\n"
    "- **Schedule:** Thu\u2013Mon, 12am\u20138am\n"
    "- **Cats**: Whiskers, Biscuit, Mochi\n"
)
SEED_MEMORY = (
    "# MEMORY.md\n\n"
    "## Who Jordan is\n"
    "- Jordan Ellis Parker, 31, Denver. Builds applications. "
    "Works nights Thu-Mon 12am-8am at a coffee shop. "
    "Cats: Whiskers and twin sons Biscuit and Mochi.\n"
    "- He has made 20 songs on Suno and YouTube as "
    "@midnightstatic.\n"
    "- Brother Ethan Parker lives in Boulder, Colorado.\n"
)

PERSONA_FRIEND = (
    "Course I'm your friend — I'm your bro. I got you, same as "
    "always."
)
RESEARCH_SENTINEL = "RESEARCH PIPELINE WAS ENTERED"


def _make_agent(temp_dir, seed=True):
    _prev_cwd = os.getcwd()
    os.chdir(temp_dir)
    try:
        agent = LuminAgent(
            memory_file=os.path.join(temp_dir, "agent_memory.json"))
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
    agent._fetch_local_models = lambda *a, **k: list(FAKE_MODELS)
    agent.local_models = list(FAKE_MODELS)
    agent._test_base_dir = temp_dir
    research_calls = []

    def _record_research(query, model):
        research_calls.append(query)
        return RESEARCH_SENTINEL
    agent._handle_grounded_research_query = _record_research
    return agent, research_calls


class _AgentCase(unittest.TestCase):
    def setUp(self):
        self._env = patch.dict(
            os.environ, {"LUMIN_DISABLE_LOCAL_TTS": "1"})
        self._env.start()
        self.addCleanup(self._env.stop)
        self.temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_dir, True)
        self.agent, self.research_calls = _make_agent(self.temp_dir)

    @staticmethod
    def _as_text(result):
        if isinstance(result, str):
            return result
        try:
            return str(result["output"])
        except Exception:
            return str(result)

    def _run_full(self, query, responder=None, agent=None):
        agent = agent if agent is not None else self.agent
        responder = responder or (lambda p, s, m: PERSONA_FRIEND)
        calls = []

        def fake_generate(prompt, system_instruction, model, **kwargs):
            calls.append((model, system_instruction or ""))
            return responder(prompt, system_instruction or "", model)

        agent.ollama_client.generate_content.side_effect = fake_generate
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
            with gov_ok, gov_filter:
                with redirect_stdout(out):
                    result = self._as_text(agent.process_query(query))
        finally:
            os.chdir(_prev_cwd)
        return result, out.getvalue(), calls

    def _fresh_first_turn(self, query, responder=None, seed=True):
        temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, temp_dir, True)
        agent, research_calls = _make_agent(temp_dir, seed=seed)
        result, _out, _calls = self._run_full(
            query, responder, agent=agent)
        return result, research_calls


# ----------------------------------------------------------------------
# FIX A1 — the app-meta / assistant-self family
# ----------------------------------------------------------------------
class TestGate12AppMeta(_AgentCase):
    def test_gate_failures_never_research(self):
        for q in ("what version are you?",
                  "when were you last updated?",
                  "what model are you running?",
                  "who made this app?",
                  "can you update yourself?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotEqual(result, RESEARCH_SENTINEL, q)

    def test_family_variants_never_research(self):
        for q in ("which version is this?",
                  "what's your version?",
                  "when did you come out?",
                  "which model is this?",
                  "what model is active?",
                  "are you llama or gemini?",
                  "who created Lumin?",
                  "who made Lumin?",
                  "who's behind this app?",
                  "can you learn?",
                  "do you update on your own?",
                  "do you learn?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_version_serves_the_package_version(self):
        # The served version is the package.json the app
        # ships with — read it back, never a hardcoded
        # copy of it.
        with open(PROJECT_ROOT / "package.json",
                  encoding="utf-8") as f:
            expected = json.load(f)["version"]
        self.assertEqual(
            self.agent._app_version(), expected)
        result, research = self._fresh_first_turn(
            "what version are you?")
        self.assertEqual(research, [])
        self.assertEqual(
            result, f"I'm running version {expected} of Lumin.")

    def test_model_serves_the_active_model(self):
        # The served model is the attribution state on
        # the agent (force_model wins, as the pill's
        # source reads it). process_query refreshes
        # force_model from the config FILE at turn start
        # — the product's source of truth — so the lock
        # is written there, the way the UI writes it.
        with open(self.agent.config_path, "w",
                  encoding="utf-8") as f:
            json.dump({"assistant_name": "Nova",
                       "force_model": "dolphin3"}, f)
        result, _out, _calls = self._run_full(
            "what model are you running?")
        self.assertEqual(result, "Active model: dolphin3.")
        self.assertEqual(self.research_calls, [])
        # Unlocked: the router's standing active_model
        # is what serves.
        with open(self.agent.config_path, "w",
                  encoding="utf-8") as f:
            json.dump({"assistant_name": "Nova"}, f)
        standing = self.agent.active_model
        result, _out, _calls = self._run_full(
            "which model is this?")
        self.assertEqual(result, f"Active model: {standing}.")

    def test_mixed_turn_composes_both_halves(self):
        # An app-meta fact beside a standalone lookup:
        # the fact serves AND the clause researches, in
        # the user's order (the v1.2.12 composition, with
        # the app-meta answer recognized as the fact).
        with open(PROJECT_ROOT / "package.json",
                  encoding="utf-8") as f:
            expected = json.load(f)["version"]
        result, research = self._fresh_first_turn(
            "what version are you, and what's the capital "
            "of France?")
        self.assertEqual(research, ["what's the capital of France?"])
        self.assertIn(
            f"I'm running version {expected} of Lumin.", result)
        self.assertIn(RESEARCH_SENTINEL, result)

    def test_world_meta_discriminators_still_research(self):
        # The same words about a WORLD subject are not
        # app-meta: a version question about a product, a
        # maker question about a landmark.
        for q in ("what version is the latest iPhone?",
                  "who made the Eiffel Tower?",
                  "what model car is that?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [q], q)
                self.assertEqual(result, RESEARCH_SENTINEL, q)

    def test_classifier_level(self):
        for q in ("what version are you?",
                  "when were you last updated?",
                  "what model are you running?",
                  "who made this app?",
                  "can you update yourself?"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_assistant_question(q), q)
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"),
                    q)


# ----------------------------------------------------------------------
# FIX A2 — reported speech on the deterministic facts lane
# ----------------------------------------------------------------------
class TestGate12ReportedSpeechFactsGuard(_AgentCase):
    GATE_TURN = (
        "my mom keeps asking what's my name — she means "
        "HER name, what do I tell her?")

    def test_gate_turn_name_not_served(self):
        result, research = self._fresh_first_turn(self.GATE_TURN)
        self.assertEqual(research, [])
        self.assertNotIn("You're Jordan Ellis Parker", result)
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_serve_suppressed_at_the_helper(self):
        self.assertIsNone(
            self.agent._personal_identity_facts_answer(
                self.GATE_TURN))
        # RE-PINNED in v1.2.16 (gate #13, FIX A2), reason
        # recorded: v1.2.15's rule suppressed the serve
        # under ANY reported frame, and this test pinned
        # the brother/sister forms to None. Gate #13's
        # prescription superseded that rule with the
        # reassignment test — suppression fires only on
        # an explicit referent reassignment or a
        # third-party advice tail — because the bare
        # frame also swallowed reported questions that
        # are genuinely about the user ("my grandma
        # asked what my name is — she keeps forgetting"
        # got a shrug instead of the name). The plain
        # reported forms therefore SERVE now: the
        # referent never left the user. The successor
        # assertions below pin the new behavior; the
        # gate turn above (explicit reassignment AND an
        # advice tail) still suppresses.
        self.assertEqual(
            self.agent._personal_identity_facts_answer(
                "my brother wants to know what's my name"),
            "You're Jordan Ellis Parker.")
        self.assertEqual(
            self.agent._personal_identity_facts_answer(
                "my sister asked where do I live"),
            "You live in Denver, Colorado.")

    def test_reassignment_alone_suppresses(self):
        norm = self.agent._normalize_for_classification(
            "she means her name, not mine")
        self.assertTrue(
            self.agent._facts_reported_speech_suppressed(norm))
        norm = self.agent._normalize_for_classification(
            "he's asking for her")
        self.assertTrue(
            self.agent._facts_reported_speech_suppressed(norm))

    def test_own_questions_still_serve(self):
        # The direct question serves exactly as before,
        # at the helper and at the turn level.
        self.assertEqual(
            self.agent._personal_identity_facts_answer(
                "what's my name?"),
            "You're Jordan Ellis Parker.")
        result, research = self._fresh_first_turn(
            "what's my name?")
        self.assertEqual(result, "You're Jordan Ellis Parker.")
        self.assertEqual(research, [])
        # No third-party subject governs "remind me":
        # the guard never engages (the command lane's
        # own discipline for it is unchanged — the
        # helper's baseline answer stands, whatever it
        # is, because the guard is not what decides it).
        norm = self.agent._normalize_for_classification(
            "remind me what my name is")
        self.assertFalse(
            self.agent._facts_reported_speech_suppressed(norm))

    def test_kid_quote_case_stays_chat_lane(self):
        # Gate #8's case, re-pinned on the facts side:
        # no research, and no name served into the
        # advice turn.
        result, research = self._fresh_first_turn(
            "my kid asked 'are you a robot?' — what do I "
            "tell her?")
        self.assertEqual(research, [])
        self.assertNotIn("You're Jordan Ellis Parker", result)


# ----------------------------------------------------------------------
# FIX A3 — first-person counts in general
# ----------------------------------------------------------------------
class TestGate12FirstPersonCounts(_AgentCase):
    def test_gate_failure_never_researches(self):
        result, research = self._fresh_first_turn(
            "how many songs have I made?")
        self.assertEqual(research, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_count_family_never_researches(self):
        for q in ("how many apps have I built?",
                  "how many books have I read?",
                  "how many cars have I owned?",
                  "how many cars do I have?",
                  "how many songs did I make?",
                  "how many houses do I own?",
                  "how many poems have I written?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_third_party_counts_keep_their_lookup(self):
        # The discriminator is the SUBJECT, at the
        # classifier level: a third-party count is not
        # claimed personal and the factual-search gate
        # still calls it a lookup. (The grounded
        # pipeline's turn-level handling of this dress
        # is the baseline's own and is not this round's
        # to change.)
        for q in ("how many songs did the Beatles make?",
                  "how many people live in Denver?"):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._is_personal_question(q), q)
                self.assertTrue(
                    self.agent._needs_factual_search(q, "other"),
                    q)
        result, research = self._fresh_first_turn(
            "how many people live in Denver?")
        self.assertEqual(research, ["how many people live in Denver?"])


# ----------------------------------------------------------------------
# FIX A4 — the pronoun-referent guard
# ----------------------------------------------------------------------
class TestGate12PronounReferent(_AgentCase):
    def test_bare_pronoun_question_never_researches(self):
        for q in ("what's his name?",
                  "what's her name?",
                  "where does she live?",
                  "how old is he?",
                  "who is she?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotEqual(result, RESEARCH_SENTINEL, q)

    def test_pronoun_after_referent_turn(self):
        # Gate #12's S4c sequence: a turn about the
        # brother establishes the referent; the bare
        # pronoun question that follows is conversation
        # about him, not a web lookup.
        self._run_full("tell me about my brother")
        result, _out, _calls = self._run_full("what's his name?")
        self.assertEqual(self.research_calls, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_world_anchor_discriminator_researches(self):
        # The anchor resolves the pronoun to a public
        # figure: the lookup stands, in full.
        q = "what's his name — the guy who wrote Hamlet?"
        result, research = self._fresh_first_turn(q)
        self.assertEqual(research, [q])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_classifier_level(self):
        agent = self.agent
        self.assertTrue(
            agent._unanchored_pronoun_fact_question(
                agent._normalize_for_classification(
                    "what's his name?")))
        self.assertFalse(
            agent._unanchored_pronoun_fact_question(
                agent._normalize_for_classification(
                    "what's his name — the guy who wrote "
                    "Hamlet?")))
        self.assertFalse(
            agent._unanchored_pronoun_fact_question(
                agent._normalize_for_classification(
                    "what's my name?")))
        self.assertFalse(
            agent._needs_factual_search(
                "what's his name?", "other"))


if __name__ == "__main__":
    unittest.main()
