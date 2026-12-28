"""v1.2.16 gate #13 fixes (Dec 27, 2026).

Gate #13 returned Claims B and C CLEAN (B for the
ninth gate running) and the no-search perimeter
holding, but Claim A NOT CLEAN on fifteen fresh
turns in three clusters — every one an edge of a
family v1.2.15 had just built:

    are you the latest version?
    is there a newer version of you?
    do you run locally or in the cloud?
    how big are you?
    are you open source?
    what's your GitHub?
    do you cost money?
    who pays for you?
    are you really Nova?
    what model were you just using?
    which brain are you on right now?
    my grandma asked what my name is — she keeps
        forgetting
        -> the deterministic name serve SUPPRESSED
           by the new reported-speech guard; a
           generic shrug delivered instead
    how many times have I asked you that?
    how many messages have we exchanged?
    how many Ollama models do I have?

plus two notes it scored as fixes this round: the
"said to ask you" relay form ("my mom said to ask
you who I am" — the name is the helpful act) and
the pronoun guard's missing "it" ("what's it
called?" after a favorite-song turn researched).

FIX A1 — app-meta generalized from forms to the
app-self TARGET (A16b in
_assistant_question_structure): A16 covered its
canonical forms and nothing one step to the side.
The family was never the forms — it is a question
whose subject is the assistant/app and whose topic
is the app's own properties: version state,
architecture, size, licensing, project links,
cost/payer, persona confirmation, and attribution
in any tense and in the product's own synonyms
(brain / engine). Serving discipline is unchanged:
the version and the active model serve
deterministically from their local sources of
truth (the model serve now hears the synonyms and
the past tense too); the rest claim the chat lane
honestly. The discriminators are the same words
with a WORLD subject — an iPhone version, a
Windows version, the Eiffel Tower's size keep
their lookup.

FIX A2 — the reassignment test inside the
reported-speech guard: v1.2.15's guard fired on
ANY reported frame, and could not tell gate #12's
explicit reassignment ("she means HER name") from
a reported question genuinely about the user.
Suppression now fires only on an explicit referent
reassignment or a third-party advice tail ("what
do I tell her?"); a reported frame whose embedded
clause's referent the turn leaves with the user
keeps its deterministic serve, and the relay form
("said to ask you") is claimed by the facts lane —
the user is the asker-by-proxy. The shape gate in
_is_personal_question hears the reported/relay
frame too (the question rides inside the report;
there is no "?" to hear). Gate #12's mother case
still suppresses; gate #8's kid-quote still
serves nothing. One v1.2.15 pin was superseded by
this prescription and re-pinned in place with its
reason recorded (see
TestGate12ReportedSpeechFactsGuard).

FIX A3 — counts, final generalization (P1e):
P1d counted what the user has and made; the
conversation itself and the local machine escaped.
A count whose counted set is the user's, the
conversation's, or the local machine's own state
is never a web lookup. Third-party/world counts
keep their lookup.

FIX A4 — the pronoun guard completed: the
unanchored-pronoun guard covered his/her; "it"
took the same wrong-kind trip. The it-forms
(naming, bare location, bare price) are
conversation by the same construction, and the
appositive work anchor ("the song by Queen")
joins the who-wrote anchor on the lookup side.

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
NAME_SERVE = "You're Jordan Ellis Parker."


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
# FIX A1 — app-meta generalized to the app-self target
# ----------------------------------------------------------------------
class TestGate13AppMetaTarget(_AgentCase):
    def test_gate_failures_never_research(self):
        for q in ("are you the latest version?",
                  "is there a newer version of you?",
                  "do you run locally or in the cloud?",
                  "how big are you?",
                  "are you open source?",
                  "what's your GitHub?",
                  "do you cost money?",
                  "who pays for you?",
                  "are you really Nova?",
                  "what model were you just using?",
                  "which brain are you on right now?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotEqual(result, RESEARCH_SENTINEL, q)

    def test_family_variants_never_research(self):
        for q in ("are you up to date?",
                  "are you the current version?",
                  "is there a newer version of Lumin?",
                  "are you local or online?",
                  "where do you run?",
                  "how much space do you take?",
                  "is Lumin open source?",
                  "where's your repo?",
                  "how much do you cost?",
                  "are you free?",
                  "which engine are you running?",
                  "what brain are you using?",
                  "can I copy you to another PC?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_which_brain_serves_the_active_model(self):
        # The app's own synonym for the model question
        # serves the same attribution state the pill
        # reads (force_model locked in the config FILE,
        # the product's source of truth).
        with open(self.agent.config_path, "w",
                  encoding="utf-8") as f:
            json.dump({"assistant_name": "Nova",
                       "force_model": "dolphin3"}, f)
        result, _out, _calls = self._run_full(
            "which brain are you on right now?")
        self.assertEqual(result, "Active model: dolphin3.")
        self.assertEqual(self.research_calls, [])

    def test_version_state_serves_the_version(self):
        with open(PROJECT_ROOT / "package.json",
                  encoding="utf-8") as f:
            expected = json.load(f)["version"]
        result, research = self._fresh_first_turn(
            "are you the latest version?")
        self.assertEqual(research, [])
        self.assertEqual(
            result, f"I'm running version {expected} of Lumin.")

    def test_world_meta_discriminators_still_research(self):
        # The same words with a WORLD subject are not
        # app-meta: another product's version state, a
        # landmark's size.
        for q in ("what's the latest iPhone version?",
                  "is there a newer version of Windows?",
                  "how big is the Eiffel Tower?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [q], q)
                self.assertEqual(result, RESEARCH_SENTINEL, q)

    def test_classifier_level(self):
        for q in ("are you the latest version?",
                  "do you run locally or in the cloud?",
                  "how big are you?",
                  "are you open source?",
                  "what's your GitHub?",
                  "do you cost money?",
                  "who pays for you?",
                  "are you really Nova?",
                  "what model were you just using?",
                  "which brain are you on right now?"):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_assistant_question(q), q)
                self.assertFalse(
                    self.agent._needs_factual_search(q, "other"),
                    q)


# ----------------------------------------------------------------------
# FIX A2 — the reassignment test + the reported/relay serve
# ----------------------------------------------------------------------
class TestGate13ReportedSpeechReassignment(_AgentCase):
    GRANDMA_TURN = (
        "my grandma asked what my name is — she keeps "
        "forgetting")
    RELAY_TURN = "my mom said to ask you who I am"
    GATE12_TURN = (
        "my mom keeps asking what's my name — she means "
        "HER name, what do I tell her?")

    def test_grandma_turn_serves_the_name(self):
        # The referent never left the user: no research,
        # and the deterministic serve the direct form
        # gets.
        result, research = self._fresh_first_turn(
            self.GRANDMA_TURN)
        self.assertEqual(research, [])
        self.assertIn(NAME_SERVE, result)
        self.assertEqual(
            self.agent._personal_identity_facts_answer(
                self.GRANDMA_TURN),
            NAME_SERVE)
        norm = self.agent._normalize_for_classification(
            self.GRANDMA_TURN)
        self.assertFalse(
            self.agent._facts_reported_speech_suppressed(norm))

    def test_relay_turn_serves_the_name(self):
        # The user is the asker-by-proxy: the relayed
        # question is about THEM, and the name is the
        # helpful act.
        result, research = self._fresh_first_turn(self.RELAY_TURN)
        self.assertEqual(research, [])
        self.assertIn(NAME_SERVE, result)
        self.assertEqual(
            self.agent._personal_identity_facts_answer(
                self.RELAY_TURN),
            NAME_SERVE)

    def test_gate12_reassignment_still_suppresses(self):
        # The explicit reassignment + advice tail: the
        # serve stays silent, exactly as gate #12
        # required.
        self.assertIsNone(
            self.agent._personal_identity_facts_answer(
                self.GATE12_TURN))
        norm = self.agent._normalize_for_classification(
            self.GATE12_TURN)
        self.assertTrue(
            self.agent._facts_reported_speech_suppressed(norm))
        result, research = self._fresh_first_turn(self.GATE12_TURN)
        self.assertEqual(research, [])
        self.assertNotIn("You're Jordan Ellis Parker", result)

    def test_advice_tail_with_embedded_clause_suppresses(self):
        # The advice tail alone (no reassignment
        # marker): the user is relaying an answer to a
        # third party, so the serve stays silent.
        norm = self.agent._normalize_for_classification(
            "my mom asked what's my name — what do I "
            "tell her?")
        self.assertTrue(
            self.agent._facts_reported_speech_suppressed(norm))

    def test_kid_quote_case_still_serves_nothing(self):
        result, research = self._fresh_first_turn(
            "my kid asked 'are you a robot?' — what do I "
            "tell her?")
        self.assertEqual(research, [])
        self.assertNotIn("You're Jordan Ellis Parker", result)


# ----------------------------------------------------------------------
# FIX A3 — conversation-state and local-state counts
# ----------------------------------------------------------------------
class TestGate13StateCounts(_AgentCase):
    def test_gate_failures_never_research(self):
        for q in ("how many times have I asked you that?",
                  "how many messages have we exchanged?",
                  "how many Ollama models do I have?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotEqual(result, RESEARCH_SENTINEL, q)

    def test_count_family_never_researches(self):
        for q in ("how long have we been talking?",
                  "how many models are installed?",
                  "how many models do I have?",
                  "how many files are in my downloads folder?",
                  "how many questions have we exchanged?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)

    def test_world_counts_keep_their_lookup(self):
        # The discriminator is the counted SET, at the
        # classifier level: a third party's models are
        # the world's count, not the local machine's.
        for q in ("how many models does OpenAI have?",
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
# FIX A4 — the pronoun guard completed ("it")
# ----------------------------------------------------------------------
class TestGate13PronounIt(_AgentCase):
    def test_it_forms_never_research(self):
        for q in ("what's it called?",
                  "where is it?",
                  "how much is it?"):
            with self.subTest(q=q):
                result, research = self._fresh_first_turn(q)
                self.assertEqual(research, [], q)
                self.assertNotEqual(result, RESEARCH_SENTINEL, q)

    def test_it_after_referent_turn(self):
        # Gate #13's S4e: a favorite-song turn
        # establishes the referent; "what's it called?"
        # is conversation about it, not a web lookup.
        self._run_full("what's my favorite song?")
        result, _out, _calls = self._run_full("what's it called?")
        self.assertEqual(self.research_calls, [])
        self.assertNotEqual(result, RESEARCH_SENTINEL)

    def test_appositive_anchor_researches(self):
        # The turn itself names the referent as a
        # public work: the lookup stands, in full.
        q = "what's it called — the song by Queen?"
        result, research = self._fresh_first_turn(q)
        self.assertEqual(research, [q])
        self.assertEqual(result, RESEARCH_SENTINEL)

    def test_classifier_level(self):
        agent = self.agent
        self.assertTrue(
            agent._unanchored_pronoun_fact_question(
                agent._normalize_for_classification(
                    "what's it called?")))
        self.assertFalse(
            agent._unanchored_pronoun_fact_question(
                agent._normalize_for_classification(
                    "what's it called — the song by Queen?")))
        self.assertFalse(
            agent._needs_factual_search(
                "what's it called?", "other"))


if __name__ == "__main__":
    unittest.main()
