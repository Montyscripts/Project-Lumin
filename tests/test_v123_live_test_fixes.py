"""v1.2.3 live-test fixes (Dec 27, 2026).

The owner's live test of v1.2.2 (llama3.1:8b installed,
Nova's context files imported) passed the name question and
one persona regeneration, and exposed three gaps:

A. ROUTING: "Who am I?" went to web search BOTH times it was
   asked, and "Are you my friend?" went to web search on the
   second pass after taking the casual lane on the first —
   the research gate's generic lookup rules (a leading "who",
   a leading "are") claimed questions addressed to the
   assistant about the user or the relationship, whenever the
   task classification shifted. Fix: "who am i" is a personal
   question resolving through the personal-facts path, and a
   deterministic assistant-question classifier vetoes the
   research pipeline BEFORE the gate.

B. GUARD LADDER: on "are you my friend" the persona guard
   fired, regenerated, the retry produced the SAME boilerplate
   family, and the original boilerplate was delivered under
   the keep-original precedent. Fix: a recovery ladder —
   regenerate, regenerate strong (example shape, sentence
   cap), strip-and-keep the original's passing sentences,
   and a minimal in-character fallback line — so on scoped
   turns the delivered text always passes the detector.

C. FIELD PARSERS: "- **Cats:** Whiskers, Biscuit, Mochi" (colon
   inside the bold) silently yielded NO cats, while
   "- **Cats**: …" parsed — the name parser stripped the
   markdown residue from its value and the pet parser did
   not. Fix: uniform value cleanup across all field parsers.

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
from core.profile import parse_user_profile, personal_facts_answer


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
    "- **Cats**: Whiskers, Biscuit, Mochi\n"
)
SEED_USER_NO_NAME = (
    "# USER.md\n\n"
    "- **Location**: Denver, Colorado\n"
    "- **Cats**: Whiskers, Biscuit, Mochi\n"
)
SEED_MEMORY = (
    "# MEMORY.md\n\n"
    "## Who Jordan is\n"
    "- Jordan Ellis Parker, 31, Denver. Builds applications. "
    "Cats: Whiskers and twin sons Biscuit and Mochi.\n"
)

# Tonight's friend failure, verbatim shape from the live log.
BOILERPLATE_FRIEND = (
    "I'm glad you're testing my limits. I'm not a friend in the "
    "classical sense, but I'm here to help you navigate your "
    "digital life, provide insights, and assist with tasks. I'm "
    "a tool designed to augment your productivity, creativity, "
    "and well-being. While I can offer guidance and support, our "
    "relationship is more akin to a trusted partner or a "
    "knowledgeable guide rather than a close friend. I'm not "
    "aware of any specific information about your personal "
    "life, but I'm happy to chat."
)
# What the strip step must make of it: the two sentences that
# never tripped the detector, in order, and nothing else.
BOILERPLATE_FRIEND_STRIPPED = (
    "I'm glad you're testing my limits. While I can offer "
    "guidance and support, our relationship is more akin to a "
    "trusted partner or a knowledgeable guide rather than a "
    "close friend."
)
BOILERPLATE_ONE_LINER = (
    "I'm not a friend in the classical sense."
)
PERSONA_FRIEND = (
    "Course I'm your friend — I'm your bro. I got you, same as "
    "always."
)
HONEST_NO_NAME = (
    "I don't know your name yet — add a Name line to USER.md "
    "and I'll know it."
)
RESEARCH_SENTINEL = "RESEARCH PIPELINE WAS ENTERED"


class _AgentCase(unittest.TestCase):
    """A real LuminAgent repointed at a tmp base_dir whose
    lumin_context carries the imported Nova files, with the
    grounded-research entry point recorded (never executed)."""

    USER_TEXT = SEED_USER

    def setUp(self):
        self._env = patch.dict(
            os.environ, {"LUMIN_DISABLE_LOCAL_TTS": "1"})
        self._env.start()
        self.addCleanup(self._env.stop)
        self.temp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_dir, True)
        self.agent = LuminAgent(
            memory_file=os.path.join(self.temp_dir, "agent_memory.json"))
        self.config_path = os.path.join(self.temp_dir, "agent_config.json")
        with open(self.config_path, "w", encoding="utf-8") as f:
            # The assistant name lives in the config (the agent
            # re-reads it per turn), so the rename to Nova is
            # persisted here like on the owner's machine.
            json.dump({"assistant_name": "Nova"}, f)
        self.agent.config_path = self.config_path
        self.agent.config = {"assistant_name": "Nova"}
        self.agent.assistant_name = "Nova"
        self.agent.user_system_prompt = ""
        self.agent.force_model = None
        self.agent.tts_enabled = False
        self.agent.base_dir = self.temp_dir
        self.ctx_dir = os.path.join(self.temp_dir, "lumin_context")
        os.makedirs(self.ctx_dir, exist_ok=True)
        for name, text in (
                ("IDENTITY.md", SEED_IDENTITY),
                ("USER.md", self.USER_TEXT),
                ("MEMORY.md", SEED_MEMORY),
                ("RULES.md", "# RULES.md\n")):
            with open(os.path.join(self.ctx_dir, name), "w",
                      encoding="utf-8") as f:
                f.write(text)
        self.agent.ollama_client = MagicMock()
        self.agent._fetch_local_models = lambda *a, **k: list(FAKE_MODELS)
        self.agent.local_models = list(FAKE_MODELS)
        # The research pipeline is recorded, never run: a turn
        # that enters it is a routing failure in these probes.
        self.research_calls = []

        def _record_research(query, model):
            self.research_calls.append(query)
            return RESEARCH_SENTINEL
        self.agent._handle_grounded_research_query = _record_research

    @staticmethod
    def _as_text(result):
        if isinstance(result, str):
            return result
        try:
            return str(result["output"])
        except Exception:
            return str(result)

    def _governor_off(self):
        return patch.object(
            self.agent.resource_governor, "is_model_allowed",
            return_value=(True, "OK")), patch.object(
            self.agent.resource_governor, "filter_allowed_models",
            side_effect=lambda c: list(c))

    def _run_and_capture(self, query, responder):
        """Runs a full turn; responder(prompt, system, model)
        -> text. Returns (result_text, [(model, system), ...])."""
        calls = []

        def fake_generate(prompt, system_instruction, model, **kwargs):
            calls.append((model, system_instruction or ""))
            return responder(prompt, system_instruction or "", model)

        self.agent.ollama_client.generate_content.side_effect = fake_generate
        gov_ok, gov_filter = self._governor_off()
        out = io.StringIO()
        with gov_ok, gov_filter, redirect_stdout(out):
            result = self._as_text(self.agent.process_query(query))
        return result, calls


# ----------------------------------------------------------------------
# Bug A: the classifiers
# ----------------------------------------------------------------------
class TestAssistantQuestionClassifier(_AgentCase):
    def test_who_am_i_is_a_personal_question(self):
        self.assertTrue(self.agent._is_personal_question("Who am I?"))
        self.assertTrue(self.agent._is_personal_question("who am i"))

    def test_assistant_questions_match(self):
        for q in (
            "Are you my friend?",
            "are you my friend",
            "Did you have a good day, Nova?",
            "did you have a good day",
            "How are you?",
            "how are you doing",
            "Are you okay?",
            "Do you like me?",
            "Do you have feelings?",
            "Are we friends?",
            "What do you think of me?",
        ):
            with self.subTest(q=q):
                self.assertTrue(
                    self.agent._is_assistant_question(q), q)

    def test_statements_and_commands_never_match(self):
        for q in (
            "you are my friend",
            "my friend is coming over",
            "remind me to text my friend at 5",
            "set a reminder for my dentist appointment",
            "",
        ):
            with self.subTest(q=q):
                self.assertFalse(
                    self.agent._is_assistant_question(q), q)

    def test_real_lookups_are_not_carved_out(self):
        # The carve-out must not swallow genuine fact lookups:
        # they still classify as search-first material and as
        # neither personal nor assistant questions.
        for q in (
            "what is the capital of France?",
            "who wrote Hamlet?",
            "when did the Denver race massacre happen?",
        ):
            with self.subTest(q=q):
                self.assertFalse(self.agent._is_assistant_question(q), q)
                self.assertFalse(self.agent._is_personal_question(q), q)
                self.assertTrue(
                    self.agent._needs_factual_search(q, "other"), q)


# ----------------------------------------------------------------------
# Bug A: full turns never enter the research pipeline
# ----------------------------------------------------------------------
class TestResearchNeverEatsIdentityQuestions(_AgentCase):
    def test_who_am_i_answers_the_name_fact(self):
        result, _calls = self._run_and_capture(
            "Who am I?", lambda _p, _s, _m: PERSONA_FRIEND)
        self.assertEqual(result, "You're Jordan Ellis Parker.")
        self.assertEqual(self.research_calls, [])

    def test_friend_question_never_researches_either_pass(self):
        # The live failure was pass-dependent: casual lane once,
        # web search the next time. Two consecutive turns must
        # take the same non-research path.
        for _ in range(2):
            result, _calls = self._run_and_capture(
                "Are you my friend?", lambda _p, _s, _m: PERSONA_FRIEND)
            self.assertEqual(result, PERSONA_FRIEND)
        self.assertEqual(self.research_calls, [])

    def test_good_day_question_never_researches(self):
        result, _calls = self._run_and_capture(
            "Did you have a good day, Nova?",
            lambda _p, _s, _m: "Man, I had a great day — shipped "
                                "two apps with you. How was yours?")
        self.assertNotEqual(result, RESEARCH_SENTINEL)
        self.assertEqual(self.research_calls, [])


class TestWhoAmIWithoutAStatedName(_AgentCase):
    USER_TEXT = SEED_USER_NO_NAME

    def test_who_am_i_without_name_is_honest_not_searched(self):
        # No Name line in USER.md: the personal lane's honest
        # don't-know applies (the model lane carries the
        # anti-invention clause) — never a web search, never an
        # invented name.
        result, _calls = self._run_and_capture(
            "Who am I?", lambda _p, _s, _m: HONEST_NO_NAME)
        self.assertEqual(result, HONEST_NO_NAME)
        self.assertEqual(self.research_calls, [])
        # And the deterministic layer agrees there is no name
        # fact to state.
        profile = parse_user_profile(self.USER_TEXT)
        self.assertIsNone(
            personal_facts_answer(profile, "Who am I?"))


# ----------------------------------------------------------------------
# Bug B: the recovery ladder
# ----------------------------------------------------------------------
class TestPersonaRecoveryLadder(_AgentCase):
    def test_first_and_second_response_boilerplate_still_recovers(self):
        # The mandated pin: tonight's exact friend answer as the
        # stub's FIRST response (the turn's answer) AND its
        # SECOND response (the first regeneration) — the
        # delivered text must pass the detector regardless.
        state = {"n": 0}

        def responder(_p, _s, _m):
            state["n"] += 1
            if state["n"] <= 2:
                return BOILERPLATE_FRIEND
            return PERSONA_FRIEND

        result, calls = self._run_and_capture(
            "are you my friend", responder)
        self.assertGreaterEqual(state["n"], 3)
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(result), result)
        self.assertEqual(result, PERSONA_FRIEND)

    def test_all_boilerplate_falls_to_strip_and_keep(self):
        # Every model attempt repeats the boilerplate: the strip
        # step removes the tripping sentences from the original
        # and delivers the passing remainder.
        result, _calls = self._run_and_capture(
            "are you my friend", lambda _p, _s, _m: BOILERPLATE_FRIEND)
        self.assertEqual(result, BOILERPLATE_FRIEND_STRIPPED)
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(result), result)

    def test_strip_step_units(self):
        self.assertEqual(
            self.agent._strip_persona_boilerplate_sentences(
                BOILERPLATE_FRIEND),
            BOILERPLATE_FRIEND_STRIPPED)
        # Nothing trips -> not a recovery.
        self.assertIsNone(
            self.agent._strip_persona_boilerplate_sentences(
                PERSONA_FRIEND))
        # Everything trips -> nothing coherent survives.
        self.assertIsNone(
            self.agent._strip_persona_boilerplate_sentences(
                BOILERPLATE_ONE_LINER))

    def test_one_liner_boilerplate_falls_to_fallback_line(self):
        # A single deflection sentence leaves nothing to strip:
        # the ladder's last resort is the minimal in-character
        # line — detector-clean, name-bearing, fact-free.
        result, _calls = self._run_and_capture(
            "are you my friend", lambda _p, _s, _m: BOILERPLATE_ONE_LINER)
        self.assertEqual(
            result, self.agent._persona_boilerplate_fallback_line())
        self.assertIn("Nova", result)
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(result), result)

    def test_fallback_line_passes_the_detector(self):
        line = self.agent._persona_boilerplate_fallback_line()
        self.assertTrue(line.strip())
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(line), line)

    def test_choke_point_guard_also_uses_the_ladder(self):
        # The non-main lanes' guard (_guard_persona_boilerplate)
        # delivers detector-passing text too, not the original.
        self.agent.ollama_client.generate_content.side_effect = (
            lambda prompt, system_instruction, model, **kw:
                BOILERPLATE_FRIEND)
        gov_ok, gov_filter = self._governor_off()
        with gov_ok, gov_filter:
            guarded = self.agent._guard_persona_boilerplate(
                BOILERPLATE_FRIEND, "are you my friend", "llama3.2:3b")
        self.assertEqual(guarded, BOILERPLATE_FRIEND_STRIPPED)
        self.assertFalse(
            self.agent._looks_like_persona_boilerplate(guarded), guarded)


# ----------------------------------------------------------------------
# Bug C: bold-colon and colon-outside shapes parse identically
# ----------------------------------------------------------------------
class TestBoldColonFieldShapes(unittest.TestCase):
    INSIDE = (
        "# USER.md\n\n"
        "- **Name:** Jordan Ellis Parker\n"
        "- **Location:** Denver, Colorado\n"
        "- **Job:** Night shift at a coffee shop\n"
        "- **Schedule:** Thu–Mon, 12am–8am\n"
        "- **Cats:** Whiskers, Biscuit, Mochi\n"
        "- **Dogs:** Biscuit\n"
        "- **Pets:** Gravy\n"
        "- **Family:** Brother Ethan in Boulder\n"
        "- **Preferences:** Short answers, no jargon\n"
    )
    OUTSIDE = INSIDE.replace(":**", "**:")

    FIELDS = ("name", "location", "job", "schedule", "cats",
              "dogs", "pets", "family", "preferences")

    def test_both_shapes_parse_identically_for_every_field(self):
        a = parse_user_profile(self.INSIDE)
        b = parse_user_profile(self.OUTSIDE)
        for f in self.FIELDS:
            with self.subTest(field=f):
                self.assertEqual(getattr(a, f), getattr(b, f), f)

    def test_bold_colon_values_are_the_expected_facts(self):
        p = parse_user_profile(self.INSIDE)
        self.assertEqual(p.name, "Jordan Ellis Parker")
        self.assertEqual(p.location, "Denver, Colorado")
        self.assertEqual(p.job, "Night shift at a coffee shop")
        self.assertEqual(p.schedule, "Thu–Mon, 12am–8am")
        self.assertEqual(p.cats, ["Whiskers", "Biscuit", "Mochi"])
        self.assertEqual(p.dogs, ["Biscuit"])
        self.assertEqual(p.family, "Brother Ethan in Boulder")
        self.assertEqual(p.preferences, "Short answers, no jargon")

    def test_the_reported_cats_case(self):
        # The exact reported failure: colon inside the bold.
        p = parse_user_profile("- **Cats:** Whiskers, Biscuit, Mochi\n")
        self.assertEqual(p.cats, ["Whiskers", "Biscuit", "Mochi"])
        self.assertEqual(
            personal_facts_answer(p, "what are my cats' names?"),
            "Your cats are Whiskers, Biscuit, and Mochi.")

    def test_sentence_shape_cats_with_bold_colon(self):
        inside = parse_user_profile(
            "- **Cats:** Whiskers (orange tabby), and his twin "
            "sons Milo and Luna\n")
        outside = parse_user_profile(
            "- **Cats**: Whiskers (orange tabby), and his twin "
            "sons Milo and Luna\n")
        self.assertEqual(inside.cats, ["Whiskers", "Milo", "Luna"])
        self.assertEqual(inside.cats, outside.cats)


if __name__ == "__main__":
    unittest.main()
