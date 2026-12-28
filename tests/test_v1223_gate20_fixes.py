"""v1.2.23 — gate #20's Claim A prescription.

FIX A1 (reflective by CONTENT, lists deleted):
A19 keyed the reflective claim on two word
LISTS — an evaluative adjective set (weird /
normal / okay / strange / sad / silly …) and an
attitude verb set (mind …) — and gate #20
walked the same assessment past both lists'
edges three times in one sweep: "is it DUMB
that I get nervous talking to people but not
you?" (adjective off the list; the assistant in
an EXCEPTION clause, not the habit's object
chair), "do you JUDGE me for venting?"
(attitude verb off its list), "is it TOO MUCH
that I ask you everything?" (evaluative phrase
off the list; the assistant squarely the
habit's object). The claim is now the
evaluative / attitude QUESTION FORM plus
RELATIONSHIP CONTENT: the adjective and verb
slots are OPEN (any word fills them), and the
content clause discriminates — it must name
the first person AND the assistant, in any
syntactic position (object, exception clause,
attitude subject, experiencer). The world
discriminator is unchanged and structural:
"is it dumb that the store closes early?" and
"is it weird that cats sleep so much?" name
neither and keep their lookups, and a
first-person habit that never involves the
assistant ("is it normal that I sleep all
day?") is untouched.

FIX A2 (generalized task-lane guard): no task
classification may suppress a search the unit
classifier demands on a fact-shaped question.
Two doors, both shut. (a) Quoted spans are
blanked before the task classifier's keyword
matching: "who wrote 'The Story of My Life'?"
classified WRITING on the title's own word
"story" and its lookup was vetoed by the
label — the classifier now reads the
quote-blanked view for its creative-writing
checks and its writing-words check, exactly as
the routing families have since v1.2.6. (b) A
fact-question PRECEDENCE inside
_needs_factual_search: when a production label
(writing / planning / math / coding / …) would
veto a search the shapes demand, the turn is
consulted as a fact question by construction —
a past-tense fact (a wh- question carrying a
completed-act lookup verb, or a did/was/were
question whose subject is not the pair), a
price (the how-much / how-many shape, travel
prices included: "how much is a plane ticket
to Tokyo?", whose PLANNING label came from
"plan" inside "plane"), or a quoted title
under a lookup verb. Production-ask FORMS keep
their lanes twice over: an imperative
production verb or a first-person production
intent refuses the precedence outright, and a
turn referencing the user's own material (an
uploaded file, "this function / code / file")
is refused too — its facts live with the
material. Genuine lanes verified standing:
"help me write a story about my cats" (writing),
"plan my trip to Tokyo" (planning), "how do I
make pancakes?" (the uniform how-to treatment,
unchanged — gate #20's own adjudication).
Follow-on found by this round's battery
re-run: the precedence's count arm briefly
outvoted the file_ops label on gate #13's
held local-state control ("how many files are
in my downloads folder?") — a count over the
user's own folders or the machine's installed
things is a LOCAL-state question (P1e's
family), and the precedence now refuses it
expressly; the label there was the veto
working as intended.

FIX A3 (recall by construction, finished):
the recall turn is judged and served by the
direct form's own machinery for EVERY embedded
subject and EVERY deterministic serve. Two
sub-mechanisms closed. (a) The time half of
the recall test read "my NEXT DAY off" as the
reminder's appointment (next + any word), so
"remind me when my next day off is" CREATED A
REMINDER — the gate #17 defect in possessive
dress; "next" is a scheduling time only when
the word it governs is a time word (next week
/ next friday / next morning). (b) The
embedded-question undo was a list of
transforms, one per dress earlier gates had
thrown, and "how long my shift is" matched
none (its wh-phrase "how long" stood in no
transform's list), so no candidate existed
and the duration serve never landed. The undo
is now ONE move — statement order puts the
subject before its finite verb; question
order puts the finite verb first — applied to
any wh-phrase (how long / how many / what
time / the bare wh- words) and any subject,
with do-support where the clause carries no
finite auxiliary (the first person's own
"do", a first person behind the counted
thing, a determiner-led subject whose lexical
verb closes the clause in third-person
dress). The invariant — for every
deterministic serve S with direct question Q,
"remind me <statement-order Q>" delivers S,
with no reminder created and no research —
is tested below by GENERATING the recall
dresses from the serve surface (a mechanical
statement-order undo applied to each direct
question), not by enumerating pairs.

FIX A4 (P15 content-should): the creation
family heard naming ("what should I name my
song?") and topic ("what should my song be
about?") but not CONTENT — "what should the
chorus of my song say?" researched, though
the chorus's words are the model's to invent.
The should-frame over a part of the user's
own work (a determiner-led subject, a content
verb — say / be / do / sound like / look like
/ go — and the work in view: the user's "my"
or a work-part noun) claims, as does the
first-person dress ("what should I say in
the chorus?"). Discriminators: "what should
the weather be tomorrow?" names no work and
is not claimed; "what should Beyoncé name
her album?" keeps its lookup (gate #20's
adjudication — a third-party creative
hypothetical has real web surface).

FIX A5 (six singles as constructions):
(a) the user-side remember — "did I tell you
about …?", "have I told you about …?", "did
I mention …?" claim conversation-state (P18):
what the user told his assistant lives in
this conversation's history and no index;
(b) possessive obligation due-forms — "is my
rent due this week?", "when is my rent
due?", "do I owe anything?" claim personal
(P19), the head noun deciding as in P10 (a
world anchor keeps its lookup);
(c) assistant-directed monitoring asks —
"can you keep an eye on the time for me?",
"can you watch the clock?", "keep track of
… for me" claim assistant-service (A20): a
search cannot keep an eye on anything;
(d) the wish family completed — "do you EVER
wish you could try my cooking?" joins A11's
volition claim (the "ever" dress, and
user-life objects in place of joining verbs);
(e) habit what-do-I-do — "what do I usually
do on my days off?", "what do I do on
weekends?", "what do I do for fun?" claim
personal-habit (P20); the job serve is
untouched by construction (the profile's job
pattern hears only its qualified and
bare-end-anchored dresses, so a habit turn
gets the lane's model path, never a job
sentence it did not ask for, never the web);
(f) own-artifact recall — "what was the name
of that song I made about the road?" claims
personal (P21) on its first-person creation
marker; the maker is the discriminator
("that song THEY played on the radio" keeps
its lookup).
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


class TestReflectiveByContent(_AgentCase):
    """FIX A1 — the reflective claim keyed on
    relationship content, its adjective and verb
    slots open."""

    def test_gate20_failures_claim(self):
        for q in (
                "is it dumb that I get nervous talking "
                "to people but not you?",
                "do you judge me for venting?",
                "is it too much that I ask you "
                "everything?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_fresh_evaluatives_and_verbs_claim(self):
        # Words no list in the code contains: the
        # construction, not the vocabulary, claims.
        for q in (
                "is it messed up that I talk to you "
                "all night?",
                "is it pathetic that you're the one "
                "I tell everything?",
                "do you blame me for venting?",
                "do you resent me for venting so "
                "much?",
                "am I hopeless for talking to you "
                "every night?",
                "is it excessive if I lean on you "
                "like this?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_discriminators_research(self):
        for q in (
                "is it dumb that the store closes "
                "early?",
                "is it weird that cats sleep so "
                "much?"):
            with self.subTest(q=q):
                self.assertResearch(q)

    def test_assistant_free_habit_not_claimed(self):
        # A first-person habit that never involves
        # the assistant is not this family: the
        # classifier must not claim it as an
        # assistant question.
        low = self.agent._normalize_for_classification(
            "is it normal that I sleep all day?")
        self.assertFalse(
            self.agent._assistant_question_structure(
                low, self.agent._assistant_reference_names()))

    def test_classifier_level(self):
        for q in (
                "is it dumb that I get nervous "
                "talking to people but not you?",
                "do you judge me for venting?",
                "is it too much that I ask you "
                "everything?"):
            with self.subTest(q=q):
                low = self.agent.\
                    _normalize_for_classification(q)
                self.assertTrue(
                    self.agent._assistant_question_structure(
                        low,
                        self.agent.
                        _assistant_reference_names()), q)
                self.assertTrue(
                    self.agent._is_assistant_question(q),
                    q)
                task = self.agent._classify_query_task(q)
                self.assertFalse(
                    self.agent._needs_factual_search(
                        q, task), q)


class TestTaskLaneGuard(_AgentCase):
    """FIX A2 — quoted spans blanked before task
    keyword matching, and the fact-question
    precedence over production labels."""

    def test_quoted_title_researches(self):
        self.assertResearch(
            "who wrote 'The Story of My Life'?")

    def test_unquoted_title_researches(self):
        self.assertResearch(
            "who wrote the story of my life?")

    def test_plane_ticket_researches(self):
        self.assertResearch(
            "how much is a plane ticket to Tokyo?")

    def test_classifier_level(self):
        q = "who wrote 'The Story of My Life'?"
        task = self.agent._classify_query_task(q)
        self.assertNotIn(
            task, ("writing", "uncensored_writing"), q)
        self.assertTrue(
            self.agent._needs_factual_search(q, task), q)
        # The precedence itself, consulted under the
        # labels the turns used to wear:
        self.assertTrue(
            self.agent._needs_factual_search(
                "who wrote 'The Story of My Life'?",
                "writing"))
        self.assertTrue(
            self.agent._needs_factual_search(
                "how much is a plane ticket to Tokyo?",
                "planning"))
        self.assertTrue(
            self.agent._needs_factual_search(
                "what did Shakespeare write?",
                "writing"))

    def test_production_lanes_stand(self):
        # Genuine production asks keep their lanes:
        # no research, the model lane answers.
        self.assertChat("help me write a story about "
                        "my cats")
        self.assertChat("plan my trip to Tokyo")
        self.assertChat("write a poem about the ocean")

    def test_precedence_refusals(self):
        # The precedence refuses production forms and
        # the user's own material, whatever label the
        # turn wears.
        self.assertFalse(
            self.agent._needs_factual_search(
                "what does this function do?", "coding"))
        self.assertFalse(
            self.agent._needs_factual_search(
                "how do I make pancakes?", "other"))
        self.assertFalse(
            self.agent._fact_question_precedence(
                "write a story about what happened"))

    def test_local_state_count_keeps_its_veto(self):
        # Gate #13's held control: a count over the
        # user's own downloads folder is local state,
        # not a world fact — the file_ops label is
        # the veto working as intended there.
        result = self.assertChat(
            "how many files are in my downloads "
            "folder?")
        self.assertNotIn("set_reminder", result)
        self.assertFalse(
            self.agent._needs_factual_search(
                "how many files are in my downloads "
                "folder?", "file_ops"))


# The serve surface for the recall invariant:
# every direct question the seeded profile
# serves deterministically. The test computes
# each serve live and GENERATES its recall
# dress mechanically (the statement-order undo
# below) — no hand-listed pairs.
RECALL_SERVE_SURFACE = (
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
)

_BE_AUX = {"is", "are", "was", "were", "am"}
_DO_AUX = {"do", "does", "did"}


def _statement_order(direct: str) -> str:
    """The mechanical statement-order dress of a
    direct question: do-support drops out ("where
    do I live" -> "where I live", re-inflecting a
    third-person verb: "what time does my shift
    start" -> "what time my shift starts"), and a
    be-auxiliary steps behind its subject ("what
    is my name" -> "what my name is"), pausing
    before a trailing participle ("what are my
    cats called" -> "what my cats are called")."""
    toks = direct.rstrip("?").split()
    # Wh-phrase length: "how <measure>" and
    # "what time" are two words, the rest one.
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
        # After the auxiliary: the subject, then
        # the main verb, then any tail. A
        # first-person subject is one token and
        # the verb follows it ("where do I live",
        # "what do I do for work"); a determiner-
        # led subject runs to the clause's last
        # token, which is the verb ("what time
        # does my shift start"). Third-person
        # subjects re-inflect the verb for
        # statement order.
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
    # Be-auxiliary: it steps behind the subject —
    # to the end of the clause, or just before a
    # trailing participle.
    if len(after) >= 2 and re.search(r"ed$|en$", after[-1]):
        return " ".join(
            head + between + after[:-1] + [aux, after[-1]])
    return " ".join(head + between + after + [aux])


class TestRecallByConstruction(_AgentCase):
    """FIX A3 — the recall turn judged and served
    by the direct form's own machinery, for every
    embedded subject and every deterministic
    serve."""

    def test_gate20_headline_defect(self):
        # The possessive-subject dress must NOT
        # create a reminder, and its serve must land.
        result, research = self._fresh_first_turn(
            "remind me when my next day off is")
        self.assertEqual(research, [])
        self.assertNotIn("set_reminder", result)
        self.assertEqual(
            result, "Your work schedule is Thu–Mon, "
                    "12am–8am.")

    def test_gate20_duration_serve(self):
        result, research = self._fresh_first_turn(
            "remind me how long my shift is")
        self.assertEqual(research, [])
        self.assertNotIn("set_reminder", result)
        self.assertEqual(
            result, "Your shift is 8 hours on your "
                    "schedule (Thu–Mon, 12am–8am).")

    def test_invariant_generated_from_serve_surface(self):
        profile = parse_user_profile(SEED_USER)
        for direct in RECALL_SERVE_SURFACE:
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

    def test_general_inversion_unit_set(self):
        cases = {
            "remind me how long my shift is":
                "how long is my shift",
            "remind me when my next day off is":
                "when is my next day off",
            "remind me what my cats are called":
                "what are my cats called",
            "remind me what time my shift starts":
                "what time does my shift start",
            "remind me when i work next":
                "when do i work next",
            "remind me how many cats i have":
                "how many cats do i have",
            "remind me what i do for work":
                "what do i do for work",
        }
        for low, expected in cases.items():
            with self.subTest(low=low):
                self.assertIn(
                    expected,
                    LuminAgent._recall_embedded_question(
                        low))

    def test_next_time_word_still_timed(self):
        # "next" governing a TIME word still marks
        # the timed hybrid; the possessive-subject
        # reading is the only thing that changed.
        self.assertFalse(
            self.agent._is_recall_question(
                "remind me what my name is next week",
                "remind me what my name is next week"))
        self.assertTrue(
            self.agent._is_recall_question(
                "remind me when my next day off is",
                "remind me when my next day off is"))

    def test_genuine_reminder_and_timed_hybrid(self):
        result, _research = self._fresh_first_turn(
            "remind me to buy cat food Friday")
        self.assertIn("set_reminder", result)
        result, _research = self._fresh_first_turn(
            "remind me who I am at 5")
        self.assertIn("set_reminder", result)

    def test_unknown_fact_stays_honest(self):
        result, research = self._fresh_first_turn(
            "remind me who my boss is")
        self.assertEqual(research, [])
        self.assertNotIn("set_reminder", result)


class TestContentShould(_AgentCase):
    """FIX A4 — P15's content-should dress."""

    def test_gate20_failure_claims(self):
        self.assertChat(
            "what should the chorus of my song say?")

    def test_content_dresses_claim(self):
        for q in (
                "what should I say in the chorus?",
                "what should my song be about?",
                "what should the last verse sound "
                "like?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_discriminators(self):
        # A third party's creative hypothetical
        # keeps its lookup (gate #20 adjudication).
        self.assertResearch(
            "what should Beyoncé name her album?")
        # A should-dress forecast names no work.
        low = self.agent._normalize_for_classification(
            "what should the weather be tomorrow?")
        self.assertFalse(
            self.agent._personal_question_structure(low))


class TestUserSideRemember(_AgentCase):
    """FIX A5(a) — P18, the user as the sayer."""

    def test_telling_frames_claim(self):
        for q in (
                "did I tell you about the guy at "
                "work with the truck?",
                "have I told you about my grandma?",
                "did I mention my car broke down?",
                "did I ever tell you about my "
                "brother?"):
            with self.subTest(q=q):
                self.assertChat(q)


class TestObligationDue(_AgentCase):
    """FIX A5(b) — P19, the due dress of the
    possessive obligation."""

    def test_due_forms_claim(self):
        for q in (
                "is my rent due this week?",
                "when is my rent due?",
                "do I owe anything?",
                "is my payment due?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_world_anchor_keeps_lookup(self):
        low = self.agent._normalize_for_classification(
            "is my country due for an election?")
        self.assertFalse(
            self.agent._personal_question_structure(low))


class TestMonitoringAsks(_AgentCase):
    """FIX A5(c) — A20, the monitoring service
    ask."""

    def test_monitoring_forms_claim(self):
        for q in (
                "can you keep an eye on the time "
                "for me?",
                "can you watch the time?",
                "can you watch the clock?",
                "keep track of my shift for me"):
            with self.subTest(q=q):
                self.assertChat(q)


class TestWishCompleted(_AgentCase):
    """FIX A5(d) — the wish family's ever dress
    and user-life objects."""

    def test_wish_forms_claim(self):
        for q in (
                "do you ever wish you could try my "
                "cooking?",
                "do you ever wish you could visit?",
                "do you wish you could see my "
                "cats?"):
            with self.subTest(q=q):
                self.assertChat(q)


class TestHabitDress(_AgentCase):
    """FIX A5(e) — P20, the habit reading of
    what-do-I-do."""

    def test_habit_forms_claim(self):
        for q in (
                "what do I usually do on my days "
                "off?",
                "what do I do on weekends?",
                "what do I do for fun?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_habit_turn_gets_no_job_sentence(self):
        # The claim routes the turn; the profile's
        # job serve must not answer a habit
        # question with the job fact.
        profile = parse_user_profile(SEED_USER)
        for q in (
                "what do i usually do on my days "
                "off?",
                "what do i do on weekends?"):
            with self.subTest(q=q):
                self.assertIsNone(
                    personal_facts_answer(profile, q))

    def test_job_dress_still_serves(self):
        profile = parse_user_profile(SEED_USER)
        self.assertEqual(
            personal_facts_answer(
                profile, "what do i do for work?"),
            "Your job is Night shift at a coffee shop.")


class TestOwnArtifactRecall(_AgentCase):
    """FIX A5(f) — P21, the first-person
    creation marker."""

    def test_own_artifact_claims(self):
        for q in (
                "what was the name of that song I "
                "made about the road?",
                "what did I call that track I made?",
                "what's the name of the poem I "
                "wrote for my grandma?"):
            with self.subTest(q=q):
                self.assertChat(q)

    def test_third_party_maker_researches(self):
        self.assertResearch(
            "what was the name of that song they "
            "played on the radio?")


if __name__ == "__main__":
    unittest.main()
