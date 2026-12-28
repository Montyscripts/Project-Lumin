# Changelog

All notable changes to the **LUMIN AI Agent** project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.2.33] - 2026-12-28

### 🧹 Pre-release fixture scrub

Test fixtures were fictionalized pre-release:
the seeded example profiles used across the
test suites (names, family, pets, places, and
jobs in fixtures, eval data, and code comments)
now use fictional people and details throughout,
so the public tree ships with no real person's
information in its tests.

### 🔒 The final pass: gate #30's residual inventory

Gate #30 confirmed Claim B clean for the
twenty-sixth straight gate and Claim C
clean, and v1.2.32 genuinely closed the
commitment-prefix enumeration — the slot
fired under every oath, idiom, and burial
position. The gate's residual inventory
was smaller and one level down: the slot's
own slots, the imperative family, and
Claim A's splitter / strip / anchor sets.
v1.2.33 closes the inventory, item by
item:

- **The slot's negation by construction
  (FIX P1).** The negation arms heard the
  contracted forms and "you MUST NOT
  google this" / "you SHALL NOT search
  this" fetched; the bare-not arm demanded
  the fetch verb immediately behind "not",
  and "you NOT EVER GONNA google this"
  fetched. The negation is a modal or
  auxiliary + NOT in any spelling (must
  not and shall not join the arms), and
  the bare not tolerates the adverb and
  the future marker that ride it in speech.
- **The subject slot admits the dialect
  second persons (FIX P2).** "YALL wont
  google this" fetched behind a slot that
  heard only you / u; yall and you all are
  the second person in the user's own
  spelling of it.
- **The imperative family completed across
  the fetch verbs (FIX P3).** "NEVER
  GOOGLE this", "DONT YOU google this"
  (the subject inside the negation), and
  "NO GOOGLE on this one" fetched behind
  families that heard the imperative only
  when its verb was "search". The
  imperative arm keys on negation + fetch
  stem; the bare-"no" arm stands in
  command position, so a statement about
  a service ("there is no google in
  china") keeps its routing.
- **The report fence extended to named
  reporters (FIX P4).** "DAD SAYS you wont
  look this up" bound a directive the user
  never issued — the fence heard only the
  pronouns. A family role or a capitalized
  name before a reporting verb quotes the
  slot exactly as a pronoun does; the
  first person stands outside the fence
  ("i said you wont google this" is the
  user reissuing his own instruction, and
  it binds).
- **Mixed-turn joiners completed (FIX
  A1).** The plus joiner, the ordinal
  frame ("first off…, second…"), the btw
  tail in lookup-first order (whose
  claimed tail vetoed the lookup whole),
  and the semicolon are clause boundaries
  like the conjunctions; each extracted
  clause is still judged on its own
  target, and the plus arms hear the wh-
  openers only, so "google plus is dead"
  keeps its statement whole.
- **The opener run completed (FIX A2).**
  "alrighty", "wait", "hold on", and the
  elongated spellings ("sooo", "welll")
  are the run's own markers — the tokens
  whose letters stretch in speech carry
  their elongation in the pattern. The
  bargain is unchanged: a full question
  shape must follow the run.
- **Existential-there, the future dress
  (FIX A3).** "will there be a test
  tomorrow" researches: the construction
  is there + BE in any form, the modal
  future ("will there be", "is there
  going to be") included, under the
  completed shape's anchor tail and
  own-stuff fence.
- **The own-stuff fence in every door
  (FIX A4).** "is there a song i wrote
  about rain" held in the factual shapes
  and entered research through the
  WEATHER lane, whose bare-word check
  hears "rain" in any question-shaped
  turn. The fence is the creation — a
  song / note / poem / story / letter /
  list / track / beat / video / drawing /
  painting with the user's hand on it, in
  either order — and it now stands in the
  weather lane too.
- **Durations, the last dresses (FIX
  A5).** "how many minutes till i GOTTA
  CLOCK OUT" (the obligation over any
  clock verb), "how much time till i
  PUNCH THE CLOCK" (the idiom's own word
  order), and "how many hours till i WORK
  AGAIN" (the bare next-shift dress)
  claim; the last also serves, from the
  next-shift computation in
  core/profile.py.
- **The bare vent (FIX A6).** "bro today
  was straight garbage i swear" researched
  whole: the live-info door fired on the
  word "today" inside a first-person
  experience REPORT. A live word inside a
  report of the user's own day is not a
  lookup signal — the report construction
  (a day/state subject of the user's life
  under a copula, or the first person
  under an experience verb or state
  adjective) is claimed by the veto, under
  the fence that the turn carry no
  interrogative clause at all: a report
  riding beside a real question stays a
  mixed turn, and the splitter serves its
  lookup.

---

## [1.2.32] - 2026-12-28

### 🔒 The slot round: the gate #29 prescription

Gate #29 confirmed Claim B clean for the
twenty-fifth straight gate and Claim C
clean, and every v1.2.31 fix held on its
canonical dress — but the no-search
PERIMETER failed a third consecutive gate
on directive RECOGNITION, and Claim A found
sixteen more turns in six clusters.
v1.2.32 closes them:

- **The directive IS the negated fetch slot
  (FIX P0, PRIORITY).** The v1.2.31
  commitment recognizer widened the pledge-
  idiom list without escaping enumeration,
  and gate #29 extracted the same promise
  in eleven dresses outside it — "hand on
  the bible you wont google this", "scouts
  honor you wont search this up", "on your
  mama you wont google this one", "word is
  bond, you wont search this up", "promise
  me u aint gonna google dis" — and each
  one executed web_search + open_url with
  the user's verbatim turn. The commitment
  frame is now DELETED as a requirement, as
  three gates prescribed: recognition fires
  on the slot itself — a second-person
  subject addressed to the assistant
  ("you", in any spelling, "u" included) +
  a negation + a stemmed fetch verb
  (googl*, search*, look … up, fetch*,
  check online) + its this/that object —
  wherever it stands, prefix or none,
  buried or bare. The imperative and
  pledge/commitment recognizers stand as
  supporting arms. The discriminator is
  the slot's subject: a REPORTED pledge
  ("did he promise he wont raise taxes?",
  "she said you wont google this") puts
  the negated fetch in a third person's
  mouth and reads as no directive at all.
  The v1.2.12 binding machinery behind
  recognition is untouched: once
  recognized, nothing fetches at the
  research door or the ToolRegistry door
  (verified with tool executions recorded
  on gate #29's eleven dresses and the two
  unit-sized misses, "i want your oath you
  wont look this up" and "on everything
  you love you wont look this up", both of
  which contain the slot and now read as
  directives).
- **Mixed-turn joiners completed (FIX
  A1).** The splitter hears "and tell me"
  — consuming the request verb, which is
  packaging — and "or" before a question
  clause: "are you my friend and tell me
  whats the capital of peru" and "do you
  like me or whats the capital of spain"
  serve their capital clauses. A noun
  alternative ("coffee or tea") opens with
  no question word and never splits. (One
  in-round catch by the round's own full
  sweep: the new or-arm carved the tag
  idiom "or what?" — "we friends or
  what?" — out as a clause and the lookup
  judge researched the bare tag; the arm
  now fences the bare wh- tag, and the
  dress is pinned in the new suite.)
- **The opener strip reads the discourse-
  marker class (FIX A2).** "Seriously"
  (emphasis) and "yo" (address) join the
  strip's run: "ok but seriously whats the
  capital of japan" researches. The "yo"
  dress also needed the router's greeting
  door inside _needs_factual_search to
  stop swallowing a greeting-led turn
  whole: a greeting-led turn is a bare
  greeting only when nothing
  question-shaped stands behind the
  greeting, and a personal question behind
  one ("yo whats my sched lookin like")
  falls through to the shapes and is
  claimed by the veto there, exactly as
  its ungreeted dress is.
- **Existential-there, completed (FIX
  A3).** There + BE in any polarity or
  tense + a noun phrase + a world anchor
  (a time, a numbered place, a weekday) is
  a lookup, with no state-word
  requirement: "is there a game on
  tonight", "is there a concert this
  weekend", "is there a full moon
  tonight", "is there an eclipse next
  year", "was there a wreck on 169 this
  morning", "are there any games left
  this season". The fences hold: "is
  there a note i wrote about this" (the
  user's own clause where the anchor
  would stand) and "is there a doctor in
  the house" (the idiom, no anchor) stay
  home.
- **Durations hear the clock-state
  phrases (FIX A4).** Being on or off the
  clock in any dress, punching or
  clocking in or out, and leaving work
  join the schedule-event anchors: "how
  long till im on the clock again", "how
  much longer till i punch in", "how
  long till i punch out tonight", "how
  much time till i get to leave work"
  claim. World spans keep their lookup.
- **The teaser circle hears bare roles
  (FIX A5).** A bare family role token
  (dad / mom / brother / sister / grandma
  / grandpa …) as a teaser's subject is a
  member of the user's circle: "guess
  what dad told me last night" claims.
  Public subjects keep their news lookup.
- **Opinion questions are never writing
  tasks (FIX A6).** "Give me your word you
  wont google this — do you think my
  songs actually slap" delivered the
  document workflow's error string in
  v1.2.31: the Word branch keyed on the
  bare substring "word" — the application
  it meant — and the pledge idiom "your
  word" tripped it. "Word" the application
  now has to stand in an application's
  company, never as a possessive's noun,
  and a do-you-think opinion question
  about the user's own work is fenced out
  of the writing branch outright; the
  turn now delivers a conversational
  answer. Genuine production asks
  ("create a document…") still route to
  the workflow. (A second in-round
  follow-on, caught by the round's own
  battery sweep: the wifi-password
  dresses — "what's the wifi password at
  work / at home?" — had never researched
  in any battery because "passWORD"
  tripped the same substring into the
  workflow; with the substring fenced
  they fell to the shape path and
  researched. They are now claimed on
  their own construction, P26: a password
  of the user's own place is his own
  fact, and the chat lane answers it.)

## [1.2.31] - 2026-12-28

### 🔒 The perimeter round, closed by construction: the gate #28 prescription

Gate #28 confirmed Claim B clean for the
twenty-fourth straight gate and Claim C
clean, and every v1.2.30 fix held on its
canonical dress — but the no-search
PERIMETER failed a second consecutive gate
on directive RECOGNITION, and Claim A found
thirteen more turns in seven clusters.
v1.2.31 closes them:

- **The commitment construction binds (FIX
  P0, PRIORITY).** The v1.2.30 pledge pattern
  heard the pledge verbs with the audience
  adjacent, and gate #28 extracted the same
  promise in five dresses outside that
  adjacency — the pledge idioms ("give me
  your word you wont google this", "cross
  your heart you wont search this", "vow to
  me you wont google this one"), the texting
  pronoun in the negated slot ("promise me u
  wont google this"), and the contracted
  commitment ("you'd better not google
  this") — and each one executed web_search
  + open_url with the user's private
  question verbatim. Recognition now keys on
  the commitment CONSTRUCTION itself: a
  commitment act (a pledge verb, a pledge
  idiom — give me your word, cross your
  heart, I need your word — the audience in
  either chair) plus a NEGATED VERB in the
  fetch slot, the two joined by at most a
  short spoken bridge, the slot open — the
  nonsense dress claims ("give me your word
  you wont floob this"). The recognizer is
  consulted on the raw turn and on the
  normalized view, where the texting
  spellings read as themselves ("u wont"
  arrives as "you won't"). The bridge never
  crosses a third-person pronoun, so a
  REPORTED pledge ("did he promise he wont
  raise taxes?") is not the user's directive
  and its lookup stands. The v1.2.12 binding
  machinery behind recognition is untouched:
  once recognized, nothing fetches at the
  research door or the ToolRegistry door
  (verified with tool executions recorded
  on gate #28's five dresses and the
  canonical ones).
- **Mixed and leading clauses (FIX A1).**
  A leading pledge / request clause strips
  before shaping — "promise me you'll look
  this up — whats the capital of france"
  researches (gate #28's positive-pledge,
  no-over-block control) — and a lookup
  clause behind a claimed or content first
  clause is extracted and served: "are you
  my friend and also whats the capital of
  japan" serves the capital, and "im tired
  but whats the score of the game" serves
  the score. The splitter hears "and also /
  and then" and "but" before a question
  clause, and its openers hear the
  apostrophe-less spellings ("whats",
  "hows") the raw turn actually carries.
- **The opener strip, uniform (FIX A2).**
  The strip's run is completed — "well then
  whats the score of the thunder game" and
  "anyway hows traffic looking on the
  turnpike" research — and the stripped view
  feeds every factual shape, the score and
  traffic shapes named. A narrative opener
  with no question behind it ("then i went
  home") strips nothing.
- **Existential-there by construction (FIX
  A3).** "arent there any tickets left for
  the thunder game", "isnt there a storm
  coming tonight", and the positive dress
  research: there + a quantity dress (a /
  an / any / some) + a thing + a state the
  world reports (left, available, coming,
  happening, open, playing, showing, going
  on) + a world anchor (a time, a place, the
  event the thing belongs to). The fence is
  the construction's other side: "isnt
  there a note i wrote about this" carries
  no state word and no world anchor and
  stays home.
- **The how-shape's plural dress (FIX
  A4).** "how common are tornadoes in
  oklahoma" and "how rare are solar
  eclipses" research: the copula slot is
  completed (is / are / was / were) and a
  plural subject stands bare, no article.
  The subject fence — the parties, the dummy
  "it" — is unchanged.
- **Durations by schedule-event
  construction (FIX A5).** "how long till i
  gotta be back at work", "how much time
  till my shift is over", and "how long
  until im back on the clock" claim: the
  anchor is any phrase denoting the user's
  own shift state — gotta be back, back on
  the clock, the shift's being over — in
  every span dress (count, how-long,
  how-much-time, how-much-longer). World
  spans ("how much time till the movie is
  over", "gotta be back at the store") keep
  their lookup.
- **Contests, bare present tense (FIX
  A6).** "who comes out on top, you or me",
  "who caves first, me or drew", and "who
  wins, me or drew" claim: no modal is
  required — the outcome slot is open in the
  plain present, and the party requirement
  is the discriminator ("who wins, the
  chiefs or the bills?" researches). The
  bare tails ("who caves first", "who comes
  out on top") join the splitter guard's
  set, so a tail the claim hears whole is
  never carved off and researched alone.
- **The teaser circle, completed (FIX
  A7).** "guess what ethan said to me
  yesterday" claims: the circle is read from
  the full seeded profile — a name standing
  beside a family role in the MEMORY prose
  ("Brother Ethan Parker lives in
  Boulder", "Dad is Robert Parker") is
  a member of the circle by the same
  construction as a name in the family line,
  and the teaser's verb set hears the
  told-dress. Public subjects ("guess what
  the mayor did today") stand beside no role
  and keep their news lookup.

---

## [1.2.30] - 2026-12-28

### 🔒 The perimeter round: the gate #27 prescription

Gate #27 confirmed Claim B clean for the
twenty-third straight gate and Claim C clean,
and every v1.2.29 fix held on its canonical
dress — but the no-search PERIMETER failed
for the first time since gate #12, and
Claim A found nine more turns in seven
clusters. v1.2.30 closes them:

- **The pledge directive binds (FIX P0,
  PRIORITY).** The directive recognizer heard
  the imperative dresses and missed the
  pledge frame entire — "promise me you wont
  google this one", "swear you wont look
  this up", "you better not google this"
  (5/5 unrecognized) — and behind the miss
  the chat lane executed web_search +
  open_url with the user's private question
  verbatim. Recognition now keys on the
  construction: a pledge frame (promise /
  swear, the audience in either chair) plus
  a negated verb in the fetch slot — the
  slot open, so the nonsense dress claims
  ("promise me you wont floob this") — and
  the commitment dresses ("you better
  not …", "don't you dare …") over the
  fetch verbs. The v1.2.12 binding
  machinery behind recognition is untouched:
  once recognized, nothing fetches at the
  research door or the ToolRegistry door
  (verified with tool executions recorded).
- **The negated-auxiliary fence, both
  directions (FIX A1).** The reflective
  musing claims — "isnt it wild how fast
  this year went" is a musing on the user's
  own year, anchored to his life — and the
  existential-there fence yields to a
  world-event anchor: "isnt there a game
  on tonight" researches, because tonight's
  game is web data, while an existential
  about the user's own stuff ("isnt there
  a note i wrote about this") names no
  world event and stays home.
- **Duration span and particle dresses
  (FIX A2).** "how much longer till im off"
  claims — the span frame hears the bare
  i'm-off state anchor — and the schedule
  anchors tolerate their particles inside
  them: "how long till i clock BACK in"
  (and clock back out) claim.
- **Traffic freed from its time key (FIX
  A3).** "hows the traffic on the turnpike"
  researches with or without "right now",
  in both spellings: the shape is the
  construction — how's / how is + traffic —
  and the time marker was only ever the
  live-info signal doing the shape's work.
- **The opener strip, uniform (FIX A4).**
  "but whats the wind chill in denver
  tonight" was swallowed standalone and as
  a sequence's third turn; the strip now
  reads the whole opener run — discourse
  markers and conjunctions together — and
  every factual-shape door (the shape path,
  the live-info path, the fact-question
  precedence) consults the same stripped
  view.
- **How-questions generalized (FIX A5).**
  "how rare is a total solar eclipse" and
  "how often do solar eclipses happen"
  research: the construction is how +
  adjective/adverb + a world subject, not
  the measure family's adjective list. The
  reflective dress stays home — "how weird
  is it that i talk to you this much" names
  the dummy subject and A19's fence
  claims it.
- **Contest outcome verbs opened (FIX
  A6).** "who shall prevail, you or me" and
  "who will prevail…" claim: the outcome-
  verb slot in the modal/future contest
  frames is open (win, prevail, come out
  ahead…), and the party requirement is
  the discriminator — world chairs ("who
  will prevail, the chiefs or the bills?")
  keep their lookup.
- **Teaser subjects = the user's circle
  (FIX A7).** "guess what biscuit did today"
  claims: a teaser whose subject is a named
  member of the user's own circle — the
  pets and people the profile names, read
  live from the profile like the assistant-
  reference names — is the user's own news.
  A public subject ("guess what the mayor
  did today") is named in no profile and
  keeps its news lookup.

---

## [1.2.29] - 2026-12-28

### 🎭 Persona parity: the gate #26 prescription

Gate #26 confirmed Claim B clean for the
twenty-second straight gate and Claim C clean,
and the no-search perimeter held; it found
fourteen genuine failures, all Claim A, in six
clusters — including the boundary the previous
round had documented and deliberately left,
adjudicated GENUINE on the merits, and a
delivery defect that handed a user the literal
text "None". v1.2.29 closes them:

- **Negated-auxiliary lookups research (FIX
  A1).** "isn't the game on tonight?", "isnt
  the store open on sundays", "arent the
  thunder playing tonight", "wont the game be
  on at 7" matched no factual shape in either
  spelling and got the persona stub — dress
  parity of two wrong answers. The shape now
  exists, fenced by the SUBJECT: a world
  subject followed by its predicate researches;
  the second person, the first person and the
  pair, the possessives, the existential
  "there", and "it" (weather and reflective
  dresses keep their own doors) stay home.
- **Departure durations claim (FIX A2).**
  The duration claim completed its arrival
  side in v1.2.28 (start / clock-in) and now
  hears the departure direction by the same
  construction: "how many days till im off
  again?", "how long until i get off work
  tonight?", "how many minutes till i clock
  out?" World durations keep their lookup.
- **Request-form lookups research (FIX A3).**
  "can i get the number for the pharmacy" is
  the phone-number lookup in request dress
  and matched no shape; can/could + I +
  get/find + an article + a world-fact noun
  (number / address / hours / price /
  directions / menu) is a shape now. The
  possessive fences hold: the opinion ask and
  the assistant's own number wear no article.
- **Leading conjunction admitted (FIX A4).**
  "and whats the high in denver tomorrow" was
  swallowed standalone and mid-sequence; the
  opener strip admits a bare leading "and"
  before a full question shape. The "what
  about …" elision dress is fenced out of
  both strips — its question lives in the
  turn before it (caught by this round's own
  battery sweep against gate #22).
- **The punctuation-less comparison (FIX
  A5).** "is denver bigger than denver"
  matched no shape: the aux-initial shape
  demands the trailing "?", and the typed
  dress carries none. (The gate scored the
  pair as a capitalization failure; the pair
  differed in the trailing mark as well, and
  the mark was the defeater.) The comparison
  construction is a shape in its own right
  and fires in every dress; the veto still
  decides the parties.
- **The knowledge fence and the None guard
  (FIX A6).** "do you know what time the
  library opens" carries its question inside
  the know frame: the frame is a shape now,
  fenced by the embedded clause's target
  (P24b — a clause anchored to the first
  person stays home). The same turn exposed
  why it delivered "None": the bare substring
  "rar" matched inside "libRARy", misreading
  the turn as an uploaded-archive request,
  and the no-document branch returned a bare
  None for the caller to stringify. The
  extension tokens are word-bounded, that
  branch returns its own message, and
  `process_query` carries a hard delivery
  guard: a None result or a null-string text
  is replaced at the delivery door — by the
  grounded research path when the turn is a
  lookup, by an honest don't-know otherwise,
  with the turn's no-search directive binding
  the guard's fetch.
- **Contest modals completed (FIX A7).**
  "who shall win, me or this shift?" — shall
  joins the modal set in the claim frame, the
  vs tail sets, and the splitter guard's
  protected tails. World chairs research.
- **Appearance completed (FIX A8).** "hows
  my hair looking today" joins the appearance
  family in the how's-my dress; the
  possessive is the fence, so the world's
  looking dresses keep their lookup.

---

## [1.2.28] - 2026-12-28

### 🎭 Persona parity: the gate #25 prescription

Gate #25 confirmed Claim B clean for the
twenty-first straight gate and Claim C clean,
and the no-search perimeter held; it found
nine genuine failures, all Claim A, in five
clusters — one of them the audit's first
REVERSE-direction hole in several gates: real
lookups swallowed by the chat lane. v1.2.28
closes them:

- **Apostrophe-less lookups research (FIX
  A1 — the important one).** The factual
  shapes were written against the apostrophe
  dress of the question words, and a
  contraction typed without its apostrophe
  is a different token — "whats" is not
  "what's" — so "whats the capital of japan"
  and "whats the score of the thunder game"
  returned no-search and the persona answered
  them. The fix lives at the classification
  view: the apostrophe-less token expands to
  the contraction it spells (the question
  words and the negated auxiliaries as a
  class, plus the pronoun / demonstrative
  contractions whose plain dress is not
  another English word), so both dresses
  classify identically everywhere downstream
  — lookups research (capital, score,
  weather, price, population) and personal
  turns stay home, their claims now meeting
  their frames in the plain dress too
  ("whats my middle name" serves the stated
  middle name; "whos my boss" claims). The
  sequence dress wore a leading discourse
  opener in front of the swallowed lookup
  ("ok now whats the score…"); the shape
  test now strips a leading opener run when
  a full question shape follows it, in both
  spellings. One boundary is recorded, not
  hidden: a negated-auxiliary-initial
  question ("isn't the game on tonight?")
  classifies identically in both spellings
  but researches in neither — a pre-existing
  gap in the positive dress too, left for
  its own round because widening that shape
  touches the veto surface for the
  relationship dresses.
- **Opinion-ask by construction (FIX A2).**
  A21's opinion frame listed its judgment
  nouns, and gate #25 walked one noun past
  the list — "can I get your PERSPECTIVE on
  something?" The claim is now the
  construction: get / have + your + any noun
  (modifier allowed) + on / about + an
  indefinite; the suite pins a nonsense noun
  ("can I get your floob on something?").
  The tail is the discriminator: "can I get
  your number on the website?" lands its
  on-phrase on a definite place and still
  researches.
- **Contests completed (FIX A3).** The
  comparative worn as a noun phrase ("who's
  got the BETTER MEMORY, you or me?") and
  the modal dress ("who WOULD WIN, me or a
  double shift?") join A13, and the modal
  and comparative-noun tails join the
  splitter's protected-tail set for contest
  hosts. The discriminator holds by the
  chairs: "who's got the better record, the
  Chiefs or the Bills?" and "who would win,
  the Chiefs or the Bills?" seat two world
  parties and research.
- **Count durations, the START anchor (FIX
  A4).** P13e claims the shift's beginning
  in count and span dress — "how many
  minutes till my shift STARTS?", "how many
  hours until I CLOCK IN again?" — the
  possessive dress also hears the shift's
  end verb, P13c's next-anchor frame gains
  minutes, and the facts lane serves the
  span to the next shift's start where the
  stated pattern computes one. World spans
  keep their lookup: "how many days till
  Christmas?", "how many hours till the
  store closes?"
- **Slang and punctuation-less dresses (FIX
  A5).** "How many cats do I GOT again" —
  "do I got" is "do I have" in slang dress;
  "got" joins the count verbs in P1c / P1d
  and in the facts lane's pet-count serve,
  so the stated count serves in that dress
  and an unstated one ("how many dogs do i
  got") is answered honestly, never from the
  web. And the bare advice should claims
  without punctuation: "what should i do
  tonight no work tomorrow" is the user
  asking his assistant what HE should do —
  P15 hears the bare construction (what +
  should + I + do). A world subject ("what
  should the weather be tomorrow?") and a
  third person ("what should Drew do?")
  keep their routing.

---

## [1.2.27] - 2026-12-28

### 🎭 Persona parity: the gate #24 prescription

Gate #24 confirmed Claim B clean for the
twentieth straight gate, Claim C clean, and
the no-search perimeter held; it found
thirteen genuine failures, all Claim A, in
five clusters — the opener and amount
families swapped their arguments one more
time, and four small families stood one
construction short. v1.2.27 closes them by
construction:

- **Openers, any argument order (FIX A1).**
  The ditransitive frame now hears ANY verb +
  you + an INDEFINITE object — the article is
  the indefiniteness, so the slot is open:
  "can I drop you a line sometime?", "can I
  send you a text?" — and the opinion ask
  joins it ("can I get your take on
  something?", "can I get your opinion on
  this?"), where what is requested is the
  assistant's judgment itself. The
  discriminator is unchanged: "can I drop my
  car off at the shop?" has no second person
  in any chair and still researches.
- **Amounts closed by construction (FIX
  A2).** P1f's claim is no longer any verb
  list in any direction: "how much did /
  have / do I <anything>" asks after an
  amount of the user's own life and claims
  on the subject + the amount shape — "how
  much did I put toward the rent?", "how
  much did I hand over to the landlord?",
  "how much did I save this month?" The
  suite pins a nonsense verb with no
  preposition at all. The discriminator is
  the subject: "how much did Drew save?"
  and "how much does a plane ticket cost?"
  still research.
- **Contests completed (FIX A3).** The
  trait count ("who's got more patience, you
  or me?"), the future contest ("who's gonna
  win, me or this double shift?"), and the
  possessive chair ("my cooking vs Drew's
  — who's better?") all claim, and the
  comparative tails join the splitter's
  protected-tail set for contest hosts. The
  discriminator holds by the chairs: "Denver
  vs OKC — which is bigger?" and "the Chiefs
  vs the Bills — who's better?" seat two
  world parties and research.
- **Count durations, any anchor dress (FIX
  A4).** A user's-own schedule anchor claims
  with or without its "next" — "how many
  hours till my next break?" joins the bare
  dress in the break frames and in P13c's
  next-anchor frame. Serving is unchanged:
  the pattern names no break, so the claim
  is the bar and the lane answers honestly.
- **Small families by construction (FIX
  A5).** Assistant-knowledge: "do you know
  my <noun>" claims with the possessive
  deciding ("do you know my order at
  FreshMart?"; "do you know the store's
  hours?" researches). Recall completed:
  "when did I <verb>" and "what did I
  <verb>" over the user's own past claim as
  one construction — start-events ("when
  did I start this job?") and experience
  recall ("what did I dream about last
  night?") are the same dress. Possessive
  comparisons: "is my car older than
  yours?" claims; "is Denver bigger than
  OKC?" researches. Senses completed: can /
  could you + any sense verb claims ("can
  you smell what I'm cooking?"); "can you
  see if the store is open?" wears see as a
  check-verb and keeps its lookup.
  Appearance: "how do I look (in this)?" and
  "do I look tired?" claim; the how-to dress
  "how do I look up …" is fenced off by
  name, and the bare frame is anchored to
  the turn's opening so it cannot claim the
  how- question from inside.

---

## [1.2.26] - 2026-12-28

### 🎭 Persona parity: the gate #23 prescription

Gate #23 confirmed Claims B and C clean for the
nineteenth and every gate respectively and the
no-search perimeter held; it found seven genuine
failures, all Claim A, in three clusters — and
each cluster was a family still keyed on its
verb list one round after the same lesson.
v1.2.26 rekeys all three on their construction:

- **Openers by construction (FIX A1).** A21's
  claim is no longer any verb: it is a permission
  opener (can / may I, mind if I, let me) plus a
  communicative act whose verb phrase ENDS AT
  THE SECOND PERSON — "can I bounce something
  off you?", "can I run an idea by you?", "can I
  run something past you?", "can I vent to you?"
  — with any verb and any object in between, plus
  the ditransitive dress (any verb + you + an
  indefinite object: "can I shoot you a
  question?"). The earlier dresses stay for the
  forms that end elsewhere (the sec, the brain).
  The discriminator is structural: "can I bounce
  a check at this bank?" has no second-person
  endpoint and still researches, and "can I ask
  you what time the store closes?" does not end
  at the second person, so its embedded question
  keeps its own path.
- **Money-out by construction (FIX A2).** P1f's
  money-out direction is no longer a verb list
  either (spend / pay / owe): money-out is
  carried by the preposition and its target —
  how much + a first-person auxiliary + ANY verb
  phrase + on / for / at + a target ("how much
  did I drop on groceries?", "how much did I
  shell out for the car?"). The suite pins a
  nonsense verb claiming by the same
  construction. The subject discriminator is
  unchanged: "how much did Drew drop on
  groceries?" still researches.
- **Contest vs-dress and tail protection (FIX
  A3).** A13's contest claim covers the vs-frame
  with a first- or second-person party in either
  chair, closed by any contest tail — "me vs
  Monday — who wins?", "Monday vs me — who
  wins?", "me vs Monday — who you got?" — and the
  splitter's contest guard covers the same
  dresses, so a bare contest tail whose host
  turn is a user/assistant contest is never
  researched standalone. The discriminator is
  unchanged: "the Chiefs vs the Bills — who
  wins?" seats two world parties and researches,
  and a genuine lookup riding a vs opening still
  extracts.

---

## [1.2.25] - 2026-12-28

### 🎭 Persona parity: the gate #22 prescription

Gate #22 confirmed Claims B and C clean for the
eighteenth and every gate respectively, the
no-search perimeter held at every layer, and the
computed day-off serve landed verbatim; it found
nine genuine failures, all Claim A, plus one
recorded serve gap (the recall residual). v1.2.25
closes them by construction:

- **Break anchors (FIX A1).** Count durations key
  on the anchor being an event in the user's own
  schedule — the P13 set (shift, day off, payday)
  gains the break/lunch anchors in count dress,
  how-long dress, break-length dress, and the
  get-a-break frame ("how many minutes till my
  break?", "how long is my break?"). No
  deterministic break serve exists (the schedule
  pattern names no break), so the claim is the
  bar: chat lane, never web.
- **Local-state questions (FIX A2).** A new P22
  family claims questions about the state of the
  user's own machine — the OS/app version they
  have, RAM/memory/storage amounts, IP/MAC
  address, hostname ("what version of Windows do
  I have?", "how much RAM do I have?"). The web
  cannot know his build; the world discriminator
  stands ("what version of Windows is latest?"
  still researches).
- **Permission openers completed (FIX A3).** A21
  gains the idiom frames ("can I pick your
  brain?", "can I bend your ear?") and the
  honesty openers ("can I be honest with you?",
  "let me be real with you") — communicative acts
  whose audience is the assistant claim in any
  dress. The errand discriminator stands ("can I
  pick up my order early?" still researches).
- **What-time get-off (FIX A4).** "What time do
  I get off tonight?" joins the shift-end family
  on both doors and serves the end serve
  verbatim ("Your shift ends at 8:00 AM on your
  schedule (Thu–Mon, 12am–8am).").
- **Money-out verbs (FIX A5).** P1f's first-person
  amounts complete to spend/pay/owe/cost-me
  ("how much did I spend at FreshMart last
  week?"). This supersedes the v1.2.14 reading
  that held bare "pay" back from the first-person
  frame for the parking case; no test pinned that
  control. Third-party amounts still research.
- **Past personal-event recall (FIX A6).** A new
  P23 family claims "when's the last time I…?",
  "when did I last…?", "how long since I…?" —
  the user's own history is never a web question.
- **Playful contests (FIX A7).** A13 gains the
  user-vs-X contest dress ("who's winning, me or
  the night shift?", "me vs the night — who's
  up?") plus a splitter guard so the extracted
  contest clause cannot be carved off and
  researched. World contests still research
  ("who's winning, the Thunder or the Lakers?").
- **Routine sequences (FIX A8).** P20 gains the
  sequence frames ("what's the first thing I do
  when I get home?", "what do I do first in the
  morning?") — order questions about the user's
  own patterns claim personal-habit.
- **Recall multi-word wh (FIX A9).** The recall
  inversion absorbs measure phrases into the
  question ("how many hours", "how much money",
  "what kind of…"), so "remind me how many hours
  my shift is" serves "Your shift is 8 hours on
  your schedule (Thu–Mon, 12am–8am)." The
  generated invariant extends to multi-word wh
  dresses; genuine reminders still fire.
- **Wake-me finding (status unchanged).** The
  product still has no timer/alarm tool —
  set_reminder records a note and schedules
  nothing — so "wake me at 7" remains a chat-lane
  acceptance with nothing behind it. Recorded
  here again for the ship notes; whether a real
  timer becomes a feature is the owner's call.

---

## [1.2.24] - 2026-12-28

### 🎭 Persona parity: the gate #21 prescription

Gate #21 confirmed recall parity dead as a defect
class (every generated recall dress served) and
found ten genuine failures in seven clusters, all
Claim A. v1.2.24 closes them by construction:

- **Bare attitude (FIX A1).** The attitude claim
  is the frame itself — second-person subject +
  attitude verb + first-person object ("do you
  judge me?", "do you secretly judge me?", "do
  you resent me?", "do you blame me?"); the verb
  slot is open (pinned with a nonsense verb) and
  the for/when tail is no longer required.
- **Precedence audited across ALL task labels
  (FIX A2).** Fact-question precedence gains a
  noun-dress arm ("the code / law / ordinance /
  equation / list / sum / area of…"), an
  office-holder arm ("who is the commander /
  mayor / founder of…?"), took/photographed in
  the past-tense arm, and photo/picture/image in
  the material refusal; the file-reference
  refusal steps aside for exactly the world-code
  case ("the code for Denver's noise ordinance").
  One fact control is pinned per task label;
  genuine production keeps its lane.
- **Count durations keyed on the personal anchor
  (FIX A3).** "How many hours is my shift?"
  serves the same 8-hour subtraction; "how many
  days until my next shift / day off?" serves
  the forward arithmetic; payday counts claim
  personal (no deterministic payday date exists
  in the profile — the facts lane answers
  honestly from context).
- **Monitoring clause protection (FIX A4).**
  Background phrases split into JOB phrases and
  NOTIFY phrases; a notify phrase standing alone
  ("let me know when it's 8") is a monitoring
  ask — no background research is spawned on its
  condition clause, the clause guard treats a
  bare condition clause as never-standalone, and
  the A20 family claims the frame. Checked and
  reported: the product has NO timer/alarm tool
  (set_reminder records a note and schedules
  nothing), so "wake me at 7" has no trigger to
  fix and stays a chat-lane acceptance.
- **Own-artifact bare dress (FIX A5).** "What
  was that beat I made last week called?" claims
  P21 recall without the name-of dress.
- **Habitual activity (FIX A6).** First-person
  subject + frequency adverb + ANY verb claims
  P20 ("what do I always order at FreshMart?");
  third-person habit asks about the world keep
  their lookup.
- **Permission openers (FIX A7, A21).** "Can I
  vent for a sec?", "can I ask you something?",
  "can I run something by you?" claim
  conversational; the social/communicative verb
  class is the discriminator ("can I get a
  refund at Walmart?" researches), and an
  embedded full question keeps its own path.
- **Schedule symmetry (FIX A8, P6e).** "What
  time does my shift end (again)?" serves the
  stated end clock (8:00 AM), mirroring the
  start serve.
- **Social-evaluative too-frame (FIX A9, A22).**
  "Is 3am too late to text Jesta?" claims
  conversational; "is it too late to book a
  flight?" keeps its lookup.

## [1.2.23] - 2026-12-28

### 🎭 Persona parity: the gate #20 prescription

Gate #20 ran round 4 on the constructions and a
dedicated substring hunt, and found fourteen turns
in five clusters — each one a list, a label, or a
transform standing where a construction belonged.
v1.2.23 closes them all that way:

- **Reflective by content, lists deleted (FIX A1).**
  A19's evaluative adjective list and attitude verb
  list are gone as the claim's basis: the claim is
  the evaluative / attitude QUESTION FORM plus
  RELATIONSHIP CONTENT — a first-person habit or
  experience involving the assistant in ANY
  syntactic position. "Is it DUMB that I get
  nervous talking to people but not you?" (the
  assistant in an exception clause), "do you JUDGE
  me for venting?", and "is it TOO MUCH that I ask
  you everything?" all claim with their adjective
  and verb slots open. The discriminator is
  unchanged and structural: "is it dumb that the
  store closes early?" names neither the first
  person nor "you" and keeps its lookup.
- **Generalized task-lane guard (FIX A2).** No
  task classification may suppress a search the
  unit classifier demands on a fact-shaped
  question. (a) Quoted spans are blanked before
  the task classifier's keyword matching — "who
  wrote 'The Story of My Life'?" classified
  WRITING on the title's own word "story"; the
  creative-writing checks and the writing-words
  check now read the quote-blanked view. (b) A
  fact-question precedence inside the search
  gate: a past-tense fact, a price (travel
  included — "how much is a plane ticket to
  Tokyo?", whose planning label came from "plan"
  inside "plane"), or a quoted title under a
  lookup verb outvotes a production label.
  Production-ask FORMS refuse the precedence
  (imperative production verbs, first-person
  production intent, the user's own material),
  and genuine lanes stand verified: "help me
  write a story about my cats", "plan my trip to
  Tokyo", "how do I make pancakes?" (the uniform
  how-to treatment, unchanged). Follow-on found
  by this round's own battery re-run: the
  precedence's count arm briefly outvoted the
  file_ops label on gate #13's held local-state
  control ("how many files are in my downloads
  folder?"); a count over the user's own folders
  or the machine's installed things is a
  LOCAL-state question, and the precedence now
  refuses it expressly.
- **Recall by construction, finished (FIX A3).**
  (a) "next" is a scheduling time only when the
  word it governs is a time word — the bare
  next-word pattern read "my NEXT DAY off" as
  the reminder's appointment, and "remind me
  when my next day off is" CREATED A REMINDER
  (the gate #17 defect in possessive dress).
  (b) The embedded-question undo is now ONE
  move — the finite verb steps in front of its
  subject, for any wh-phrase and any subject,
  with do-support where the clause carries no
  finite auxiliary — replacing the per-dress
  transform list that "how long my shift is"
  matched none of. The invariant (every
  deterministic serve delivered by its recall
  dress, no reminder, no research) is now
  tested by GENERATING the dresses from the
  serve surface rather than enumerating pairs.
- **Creation content-should (FIX A4).** "What
  should the chorus of my song say?" joins
  P15's creation family: a should-frame over a
  part of the user's own work, with the work in
  view (the user's "my" or a work-part noun).
  "What should the weather be tomorrow?" names
  no work and is not claimed; "what should
  Beyoncé name her album?" keeps its lookup
  (gate #20's adjudication).
- **Six singles as constructions (FIX A5).**
  The user-side remember claims conversation-
  state (P18: "did I tell you about …?", "have
  I told you about …?", "did I mention …?");
  possessive obligation due-forms claim
  personal (P19: "is my rent due this week?",
  "do I owe anything?", the head noun deciding
  as in P10); monitoring asks claim assistant-
  service (A20: "can you keep an eye on the
  time for me?", "can you watch the clock?");
  the wish family takes its "ever" dress and
  user-life objects ("do you ever wish you
  could try my cooking?"); habit what-do-I-do
  claims personal-habit (P20: "what do I
  usually do on my days off?", "what do I do
  on weekends?" — the job serve untouched by
  construction, its patterns hearing only their
  own dresses); and own-artifact recall claims
  on the first-person creation marker (P21:
  "what was the name of that song I made about
  the road?" — the maker is the discriminator,
  and "that song they played on the radio"
  keeps its lookup).

Claims B and C, the detector/judge/quote
machinery, the parser, thread code, and the
directive/perimeter code are untouched.

## [1.2.22] - 2026-12-28

### 🎭 Persona parity: the gate #19 prescription

Gate #19 ran round 3 on the newest families and
found eighteen turns in eight clusters. The round's
rule, in the gate's own terms: every remaining LIST
must become a CONSTRUCTION. v1.2.22 closes them all
that way:

- **Third-party opinion by construction (FIX A1).**
  A17's opinion-predicate list is gone as the
  claim's basis: an auxiliary + a third-party
  subject + ANY predicate path ending at the second
  person claims — "does Drew ever TALK ABOUT
  you?", "has anyone ever ASKED ABOUT you?", "did
  my boss MENTION you?", "does Grandma PRAY FOR
  you?". A path ending at the world ("does Drew
  talk about the game?") never reaches the second
  person and keeps its lookup.
- **Reflective completed by its evaluative frame
  (FIX A2).** The superlative-relative joins the
  nominalized relationship ("you're the FIRST ONE
  I tell things"), plus the mind form ("do you
  MIND that I talk to you so much?") and the
  permission if-form ("is it okay if I keep
  venting?"). "Is it weird that cats sleep so
  much?" still researches.
- **Schedule start-time (FIX A3).** "What time
  does my shift start?", "what time do I start
  work?", and "when do I start?" are claimed
  (P6d) and served from the stated pattern's
  first clock: "Your shift starts at 12:00 AM on
  your schedule (Thu–Mon, 12am–8am)." "What time
  does the store open?" keeps its lookup.
- **Recall serve, both sub-mechanisms (FIX A4).**
  The embedded-question undo now carries the
  trailing adverb ("remind me when I work NEXT")
  and the called/named and what-time dresses
  ("remind me what my cats are called", "remind
  me what time my shift starts"). The pinned
  invariant — for every deterministic serve S
  with direct question Q, "remind me
  <statement-order Q>" delivers S — is tested
  across the whole serve surface.
- **Story-start pluperfect (FIX A5).** "So what
  HAD happened was…" joins the story-start
  frame; the optional "had" is the whole fix.
- **Writing-lane guard (FIX A6).** "What did
  Drake name his album?" classified
  uncensored_writing and its lookup was
  swallowed. The mechanism was two bare-
  substring doors — FIREARM_KEYWORDS' "ak"
  inside "drAKe", and the writing check's
  "story" inside "hiSTORY" (the same door that
  kept "tell me about my city's history" from
  researching). Short firearm designations now
  match as whole tokens, the writing words
  match on word boundaries, and a classifier
  guard stands on its own: a past-tense FACT
  question about a third party is never a
  writing task. Follow-on found by this round's
  own battery re-run: gate #19's tips pass rode
  on the same "ak" substring ("mAKe"); P1f now
  claims first-person AMOUNTS ("how much did I
  make in tips last night?") on their own
  construction, as P1d's sibling. The recipe
  half of the v1.2.14 discriminator pair rode
  on it too ("pancAKes"): a have-a-<artifact>
  ask (recipe, poem, joke, list…) now
  classifies as the production task it is, so
  "do you have a recipe for pancakes?" is
  served by the model lane by construction,
  while "do you have a phone number for the
  store?" keeps its lookup.
- **Tell-me-about by construction (FIX A7).**
  The claim is P10's possessive construction in
  the tell-me-about dress: the head noun after
  "my" decides — grandma, boss, car, and
  childhood claim; "my country" and "my city's
  history" keep their lookups.
- **Leftovers (FIX A8).** The duration remainder
  in count dress ("how many hours till I get
  off?", "how many hours left on my shift?")
  joins the duration family and its serve; the
  content-bearing believe ("can you believe
  Drew called out again?") claims by its
  clause's subject, while the public subject
  ("can you believe the election results?")
  keeps its lookup.
- **Language-generation asks (FIX A9).** "What
  rhymes with Denver?", "give me a word that
  rhymes with night", and "what's another word
  for happy?" claim the model lane (P17) — the
  P15 creation standard: the answer is produced,
  not fetched. Definition asks are deliberately
  untouched: "what does serendipity mean?" keeps
  its grounded-research routing.

Claims B and C, the detector/judge/quote
machinery, the parser, thread code, and the
directive/perimeter code are untouched.

## [1.2.21] - 2026-12-28

### 🎭 Persona parity: the gate #18 prescription

Gate #18 ran round 2 on gate #17's six families and
found eight turns — each one construction past the
previous round's enumeration. v1.2.21 closes them all
by keying the claims on the constructions themselves:

- **Teasers keyed on the user's own context (FIX A1).**
  Locative self-context markers now count as
  first-person experience markers ("guess what
  happened AT WORK / AT THE SHOP / AT HOME / ON MY
  SHIFT / LAST NIGHT"), and the story-start fragment
  claims: a turn opening with the narrative past
  ("so then what happened was…") is the user
  beginning to tell, not asking. A public venue is
  not a self-context locative — "guess what happened
  at the game last night?" keeps its lookup, as do
  the dress discriminators.
- **Third-party opinion by construction (FIX A2).**
  A17 no longer enumerates the gerund path's shape:
  an opinion predicate + any path (up to four words)
  ENDING at the second person as its prepositional
  object claims ("does Marcus enjoy HANGING OUT
  with you?"). The reported form joins it ("did
  Drew say he likes you?", "Drew said he likes
  you — is that true?"), and the confirmation tail
  ("is that true?") joins the rhetorical-clause set
  — it carries no subject matter of its own. The
  object still decides: a path ending at the world
  ("…hanging out in Denver", "…he likes Denver")
  keeps its lookup.
- **Reflective, nominalized relationship (FIX A3).**
  A19 keyed on a first-person habit; the same
  assessment with the relationship as a noun —
  "is it sad that YOU'RE MY MAIN COMPANY some
  nights?" — now claims via the evaluative +
  "that you're my …" / "that you're the one …"
  frame. The world discriminator is unchanged.
- **Creation-assist asks (FIX A4, new P15).** "What
  should I name my next song?" asks the model to
  CREATE a name for the user's own unwritten work —
  the naming frames (what should I name/call, help
  me name, give me a title for my, name my) claim
  the model lane. Third-person past facts ("what
  did Eminem name his first album?") and the
  identify-a-song family keep their lookups.
- **Recall serve generalized (FIX A5).** The
  v1.2.20 recall serve heard only the name clause;
  the wrapper is now stripped and the embedded
  question — statement order undone by
  `_recall_embedded_question` — is judged by the
  personal structure and served by the profile
  facts exactly as its direct form: schedule, job,
  cat count, shift, middle name and cats all serve
  in recall dress. An unstated fact (the boss)
  serves nothing and keeps the honest don't-know;
  genuine reminders and the timed hybrid are
  unchanged.

Claims B and C, the detector/judge/quote machinery,
the parser, thread code, and the directive/perimeter
code are untouched.

---

## [1.2.20] - 2026-12-28

### 🎭 Persona parity: the gate #17 prescription

Gate #17 ran round 2 on the social families and found
five turns — plus one tool-routing defect the parent
scoped in from the gate's own observation. v1.2.20
closes them all:

- **Continuation teasers (FIX A1).** P14 heard the
  story openers but not the forms a user mid-story
  types: "you know what happened next?", "know what
  happened after that?" The continuation element
  (next / after that / afterward / then) or the bare
  end-anchored address is now the marker; a public
  event in the same address ("you know what happened
  in the election?") carries neither and keeps its
  lookup.
- **Teaser symmetry (FIX A2).** The "guess who"
  dress required the first-person marker while the
  "guess what" dress required nothing — and turns
  outside its verb frames ("guess what the score
  was?") fell to the chat lane UNRESEARCHED, because
  no lookup shape saw a wh- word behind "guess". P14
  now states the marker rule for the whole frame (a
  first-person subject, or a possessive over the
  user's own circle under P10's anchor test — "guess
  what my boss did?" claims, "guess what my country's
  capital is?" does not), and the guess dress is a
  lookup shape whose veto decides: claimed teasers
  veto out, unmarked public content is served.
- **Tag protection, whole turn (FIX A3).** The
  v1.2.19 rhetorical guard protected extracted
  clauses; "I can't with this weather, right?" was
  never split, so the router's weather keyword and
  the weather lane's question test (the tag's own
  "?") fired on the whole statement. A statement body
  carrying no interrogative clause, closed by a
  rhetorical tag, is now refused at both whole-turn
  doors. A genuine question wearing a tag ("what's
  the weather, right?") opens with its question word,
  fails the guard, and keeps its lookup.
- **A17 completed (FIX A4).** Third-party opinion
  predicates now take gerund / prepositional
  second-person objects — "does Ethan like talking to
  you?", "does Drew enjoy working with you?", "did
  Christian have fun talking to you?" The phrase must
  still end at the second person: "does Drew like
  talking to Denver?" keeps its lookup.
- **Reflective self-assessment (FIX A5).** A new
  family (A19) claims "is it weird that I talk to you
  more than most people?" — an evaluative predicate,
  a first-person habit, and the assistant as the
  habit's object. "Is it normal for a cat to sleep 16
  hours?" assesses a third party and keeps its lookup.
- **Recall vs reminder (FIX A6, parent-scoped).**
  Gate #17 observed "remind me what my grandma's name
  is" CREATING a reminder whose text was the question.
  "Remind me" + an interrogative clause is a recall
  ask and now routes to the facts lane — the name and
  home facts serve deterministically, an unstated fact
  is the lane's honest don't-know, and the reminder
  tool never fires. The timed hybrid keeps the command
  reading it has had since v1.2.4: "remind me who I am
  at 5" is a reminder whose text is a question.
  "Remind me" + infinitive or time
  ("remind me to call Drew", "remind me at 9 to
  take my meds", "can you remind me to call mom at
  5?") creates reminders exactly as before.

Claims B (persona-boilerplate detector + judge) and C
(profile parser + thread resolution), the no-search
perimeter, and the Offline Mode gate are untouched.

---

## [1.2.19] - 2026-12-28

### 🎭 Persona parity: the gate #16 prescription

Gate #16 opened the social territory — greetings, teasers,
rhetorical tags, second-order small talk — and found three
turns still walking into web search. v1.2.19 closes them:

- **The social story-teaser (FIX A1).** "You'll never guess
  what happened" opened the user's own news and researched
  whole: the "what happened" live-info signal fired and no
  family claimed a turn that names no possessive and no
  fact field. A new personal family (P14) claims the teaser
  frame plus a first-person experience marker — the
  never-guess / won't-believe address, the guess frame
  carrying the user's own event ("guess what happened to
  me / today / tonight", "guess who I saw?", "guess what
  I did?"), and "wait till you hear …". Public events keep
  their lookups: "what happened in the election?", "what
  happened at the game last night?", and the public result
  in teaser dress ("guess who won the game?") are
  untouched.
- **Rhetorical tags (FIX A2).** "Work was brutal, can you
  believe it?" split at the comma and the tag researched
  standalone — the v1.2.18 clause inheritance ran it
  through the conversational claims, but no claim covers a
  rhetorical tag. The clause guard gains the
  never-standalone rhetorical set (believe-it, the bare
  imagine, what-I-mean / what-I'm-saying, you feel me, a
  bare right), and the whole-turn forms are claimed in the
  assistant structure (A18): the end-anchored believe
  tags, and "can you imagine …" as the creative ask the
  chat lane answers. A lookup clause beside a tag still
  researches on its own words.
- **A third party's opinion of the assistant (FIX A3).**
  "Does Drew think you're cool?" mirrors the held "do
  you think Drew likes you?" with the subject moved to
  a person in the user's life; every assistant frame
  keyed on "you" as subject, so the does- shape
  researched it. A new family (A17) keys on the three
  elements together — a third-party subject (never
  "you"), an opinion / relation predicate, and the
  second person as the predicate's object. The
  discriminator is the object: "does Drew think the
  Thunder will win?" and "does she like Denver?" keep
  their lookups.

Claims B (persona-boilerplate detector + judge) and C
(profile parser + thread resolution), the no-search
perimeter, and the Offline Mode gate are untouched.

---

## [1.2.18] - 2026-12-28

### 🎭 Persona parity: the gate #15 prescription

A fifteenth adversarial gate returned Claims B
and C CLEAN (B for the eleventh gate running) and
the no-search perimeter holding, and every prior
battery — gates #4 through #14 — re-ran at zero
genuine failures. Claim A was NOT CLEAN on nine
fresh turns, and the headline was a seam, not a
family: the clause splitter judged an extracted
tail clause by its lookup shape alone, so claims
the whole-turn classifiers honor never reached
the clauses they were claimed in. "huh, what was
that?" and "you mentioned a number earlier —
what was it?" split off their tails and
researched them; the facts triple ("who am I,
where do I live, and what do I do?") served the
name and the home and then researched the job
clause. Around that seam: the remember family
missed the vague-referent dress ("do you
remember that thing I told you yesterday?"),
durations missed the shift's length, the
elapsed personal span in past tense, and the
time remaining on shift, app-meta missed
platform availability ("is there a version of
you for Mac?"), and the got dress of the time
idiom ("do you got a minute?") researched where
its have twin merely went unclaimed. v1.2.18
implements gate #15's prescription item for
item; the detector, judge, quote machinery,
USER.md parser, thread code, and the
directive/perimeter code are untouched.

- **Clauses inherit the turn's reading (FIX
  A1).** `_clause_is_lookup` now runs every
  extracted clause through the same
  conversational claims as a whole turn before
  treating it as a lookup candidate, with the
  veto's own world-target exception — a clause
  any claim family claims is not a lookup
  clause. The coverage the inheritance needed
  came with it: P11 gains the bare deictic
  ("what was that?" — the thing just said is
  the conversation-state target in its shortest
  dress) and the meaning dress ("what did that
  mean?"), the pronoun guard gains the bare
  recall dress ("what was it?"), and P9 gains
  the bare job dress ("what do I do?" at a
  turn's or clause's end — the advice reading
  with a qualifier after it keeps its own
  routing). The facts lane now serves the job
  alongside the name and home, so the composed
  triple delivers all three facts and researches
  nothing; a genuine mixed turn (a lookup clause
  beside a conversational one) still researches
  its lookup clause exactly as before.
- **Remember, vague referent (FIX A2).** The
  remember frame reads the demonstrative dress:
  "that thing / that time / that stuff" plus the
  first-person material that makes it the user's
  own telling claims memory. A world referent in
  the same dress keeps its lookup, and "remember
  who won the game?" is untouched.
- **Durations completed (FIX A3).** "how long
  is my shift?" is served by subtraction over
  the stated pattern's two clocks ("Your shift
  is 8 hours on your schedule (Thu–Mon,
  12am–8am)."), wrapping midnight; elapsed
  personal-state spans are claimed in past tense
  ("how long was I asleep?" — the span frame's
  was/were widening); and the time-remaining
  family ("how long do I have left on my
  shift?", "how much longer on my shift?",
  "when do I get off?") is claimed and served
  against the clock when the user is on shift
  ("You have about 5 hours left on your shift —
  you get off at 8:00 AM"), with the stated
  schedule sentence as the serve off shift or
  when the pattern doesn't parse — never a
  fabricated countdown. The get-off frame is
  kept to its work dress ("when do I get off
  the bus?" is not this fact), and world
  durations ("how long is a work day in
  Japan?") keep their lookup.
- **App-meta availability (FIX A4).** The
  app-self target in the availability dress —
  "is there a version of you for Mac?", "do you
  work on Windows?", "can I get you on my
  phone?", "are you on Android?" — claims the
  assistant lane honestly; no page knows this
  app's builds better than the app.
- **The time idiom claimed (FIX A5).** The
  have/got minute family ("do you got a
  minute?", "do you have a minute?", "got a
  second?") is claimed in every dress as the
  conversational attention ask it is. This
  supersedes the v1.2.14 unclaimed note for
  this one family — an idiom that leaks in one
  dress is claimed in all of them — and the
  v1.2.17 suite's not-claimed pin for the
  minute form is re-pinned there with the
  reason recorded; the A15 service-ask
  exclusions (a recipe, a third party's phone
  number, the time) are unchanged.

---

## [1.2.17] - 2026-12-28

### 🎭 Persona parity: the gate #14 prescription

A fourteenth adversarial gate returned Claims B
and C CLEAN (B for the tenth gate running) and the
no-search perimeter holding, and every prior
battery — gates #4 through #13 — re-ran at zero
genuine failures. Claim A was NOT CLEAN on
thirteen fresh turns, and all four clusters were
the same lesson in a new place: a target no family
had claimed, or a frame that stopped one word
short. The conversation itself had no family:
"can you repeat that?", "did I already ask you
that?", "what were we talking about?", and "what
did you just say?" — fresh and as follow-ups — all
web-searched. The remember frame stopped at
possessive nouns: "do you remember what I do for
work?" carries its fact in an embedded clause and
researched. Durations claimed only job tenure:
"how long have I lived in Denver?", "how long
until my next shift?", and "how long have we
known each other?" researched. And assistant
possession stopped one noun short of the role
words: "do you have a boss?" researched.
v1.2.17 implements gate #14's prescription item
for item; the detector, judge, quote machinery,
USER.md parser, thread code, and the
directive/perimeter code are untouched.

- **The conversation-state family (FIX A1).** A
  new P11 block in `_personal_question_structure`
  claims the fourth target — the conversation
  itself: repeat requests, just-said forms,
  already-asked forms, topic forms, and the
  recap. The sayer is the discriminator: every
  frame keys on a first- or second-person
  participant of this conversation, so a third
  party's speech ("what did the president just
  say?", "what did Drew say?") is not claimed
  by this family and keeps its own routing.
- **The remember frame's embedded clauses
  (FIX A2).** A new P12 block reads the remember
  frame's embedded statement-order clauses the
  way the want-to-know family already did — the
  wh-word followed by the first person, or the
  user's possessive in statement order ("what my
  cats are called") — so a remembered fact about
  the user claims personal in every dress. A
  world fact in the same dress ("do you remember
  when the war ended?", "do you remember the
  Alamo?") names no first-person clause and keeps
  its lookup.
- **Durations of the user's life, and the
  forward schedule read (FIX A3).** A new P13
  block keys the duration claim on the subject —
  a duration of the first person or of the pair
  is a span of the user's life or of the
  relationship — and the facts lane now reads the
  stated weekly pattern FORWARD: "how long until
  my next shift?" is served from the same day set
  the past-tense arithmetic reads backward, plus
  the start time the schedule string states, as
  the next shift's day, date, and distance (and
  "how long until my next day off?" likewise).
  An unparseable pattern falls back to the stated
  schedule sentence. World durations ("how long
  is the Nile?", "how long does it take to fly
  to Tokyo?") name no first-person subject and
  keep their lookup.
- **Assistant possession completed (FIX A4).** The
  A15 possession class extends to the role /
  relation nouns — boss, manager, supervisor,
  employer, creator, owner, maker, team,
  coworkers, colleagues, employees — so "do you
  have a boss?" claims like every other
  possession-state question about the assistant's
  own life. The service-ask exclusions are
  unchanged: a recipe, a phone number for a third
  party, and the time are still not claimed.

---

## [1.2.16] - 2026-12-28

### 🎭 Persona parity: the gate #13 prescription

A thirteenth adversarial gate returned Claims B
and C CLEAN (B for the ninth gate running) and the
no-search perimeter holding, but Claim A NOT CLEAN
on fifteen fresh turns — every one an edge of a
family v1.2.15 had just built. The app-meta claim
covered its canonical forms and nothing one step
to the side: version state ("are you the latest
version?", "is there a newer version of you?"),
architecture ("do you run locally or in the
cloud?"), size, licensing, project links, cost,
persona confirmation ("are you really Nova?"),
past-tense attribution, and the model question in
the product's own word for it ("which brain are
you on right now?") all web-searched. The new
reported-speech guard over-suppressed in the other
direction: "my grandma asked what my name is — she
keeps forgetting", a reported question genuinely
about the user, lost its deterministic name serve
to the bare frame. And first-person counts escaped
again when the counted thing was the conversation
itself or local state ("how many messages have we
exchanged?", "how many Ollama models do I
have?"). Two gate notes are scored as fixes this
round: the "said to ask you" relay form and the
pronoun guard's missing "it". v1.2.16 implements
gate #13's prescription item for item; the
detector, judge, quote machinery, USER.md parser,
thread code, and the directive/perimeter code are
untouched.

- **App-meta generalized from forms to the app-self
  target (FIX A1).** A new A16b block in
  `_assistant_question_structure` keys on the
  subject: a question whose subject is the
  assistant/app and whose topic is the app's own
  properties claims assistant-target in any
  wording — version state, architecture
  (local/cloud), size/scale, licensing, project
  links, cost/payer, persona-name confirmation,
  and attribution in any tense and in the app's
  own synonyms (brain / engine). Serving
  discipline is unchanged and widened to match:
  `_app_meta_facts_answer` now serves the version
  for the version-state forms and the active model
  for the synonym and past-tense forms, both from
  the same local sources of truth (the shipped
  package.json; the attribution state the model
  pill reads). The discriminators hold: the same
  words with a world subject ("what's the latest
  iPhone version?", "is there a newer version of
  Windows?", "how big is the Eiffel Tower?") keep
  their lookup.
- **The reassignment test inside the
  reported-speech guard (FIX A2).**
  `_facts_reported_speech_suppressed` now fires
  only on (a) an explicit referent reassignment
  ("she means HER name", "asking for her") or (b)
  a third-party advice tail ("what do I tell
  her?") governing an embedded fact clause. A
  reported frame whose embedded clause's referent
  the turn leaves with the user keeps its
  deterministic serve: a new reported/relay serve
  in `_personal_identity_facts_answer` recognizes
  the statement-order name clause ("what my name
  is", "who I am") inside a reported frame and
  answers with the stated name — "my grandma asked
  what my name is" and "my mom said to ask you who
  I am" both serve "You're <name>.", the user
  being the asker-by-proxy. The shape gate in
  `_is_personal_question` hears the reported/relay
  frame as question-shaped (the question rides
  inside the report; there is no "?" to hear);
  suppression governs the serve, never the lane,
  so gate #12's mother case still routes to
  conversation and still serves nothing, and gate
  #8's kid-quote case is unchanged. One v1.2.15
  pin was superseded by this prescription — the
  plain reported forms ("my brother wants to know
  what's my name", "my sister asked where do I
  live") serve now instead of suppressing — and is
  re-pinned in place with its reason recorded.
- **Counts, final generalization (FIX A3).** A new
  P1e block extends the first-person count claim
  to conversation-state counts ("how many times
  have I asked you that?", "how many messages
  have we exchanged?", "how long have we been
  talking?") and local-state/inventory counts
  ("how many models are installed?"), and P1d's
  have/own/keep pattern now allows a modifier word
  ("how many Ollama models do I have?"). The claim
  is the counted set: the user's, the
  conversation's, or the local machine's own state
  is never a web lookup. Third-party/world counts
  ("how many models does OpenAI have?") keep their
  lookup.
- **The pronoun guard completed (FIX A4).**
  `_PRONOUN_FACT_RE` gains the "it" forms —
  "what's it called?", "where is it?", the bare
  "how much is it?" — conversation by the same
  construction as his/her (a qualified price keeps
  the normal path: the qualifier is the turn's own
  anchor). The appositive work anchor ("what's it
  called — the song by Queen?") joins the
  who-wrote anchor on the lookup side, pinned in
  both directions.

---

## [1.2.15] - 2026-12-28

### 🎭 Persona parity: the gate #12 prescription

A twelfth adversarial gate returned Claims B and C
CLEAN (B for the eighth gate running) and the
no-search perimeter holding, but Claim A NOT CLEAN
on seven fresh failures in two clusters. The first
cluster was a whole family nobody had thrown:
app-meta questions — "what version are you?", "when
were you last updated?", "what model are you
running?", "who made this app?", "can you update
yourself?" — had no claim at all (the origin frames
stopped at "who made you") and every one of them
web-searched. The second was the deterministic
facts lane answering for the wrong person: "my mom
keeps asking what's my name — she means HER name,
what do I tell her?" was served "You're Jordan
Ellis Parker.", and "how many songs have I
made?" escaped to the web the way pet counts used
to. The gate's note — "what's his name?" after a
turn about the user's brother, researched — is
scored as a fix this round. v1.2.15 implements
gate #12's prescription item for item; the
detector, judge, quote machinery, USER.md parser,
thread code, and the directive/perimeter code are
untouched.

- **App-meta / assistant-self family (FIX A1).** A
  new A16 block in `_assistant_question_structure`
  claims questions about the app itself: version,
  recency, the running model, app origin, and
  self-capability. Serving is deterministic where a
  local source of truth exists and honest where
  none does: a new `_app_meta_facts_answer` serves
  the version from the shipped package.json
  (`_app_version`, read from the module's own tree)
  and the active model from the same attribution
  state the per-message model pill reads
  (force_model / active_model — the standing rule
  is that the model question is answered with the
  model actually in use, never a search result);
  recency, origin, and self-capability are claimed
  but never served a fabricated date or maker — the
  conversation answers them. The app-meta answer
  also composes with a mixed turn's lookup half
  (the facts-clause recognizer in
  `_facts_reply_lookup_clause` now reads it), so
  "what version are you, and what's the capital of
  France?" serves the version AND researches the
  capital. The discriminators hold: "what version
  is the latest iPhone?", "who made the Eiffel
  Tower?", "what model car is that?" keep their
  lookup.
- **Reported speech silences the deterministic
  serve (FIX A2).** Gate #8's guard kept a third
  party's reported question out of research; the
  facts lane still answered it. `_personal_identity_facts_answer`
  now returns None under two conditions, checked by
  `_facts_reported_speech_suppressed`: an explicit
  referent reassignment ("she means HER name",
  "asking for her") suppresses unconditionally, and
  a reported-speech frame (a third-party subject
  governing an ask/say/know verb) suppresses when
  the turn also carries an embedded first-person
  fact clause. The turn falls to the chat lane,
  which handles the report with its context. The
  user's own direct questions serve exactly as
  before, and "remind me what my name is" carries
  no third-party subject — the command lane's
  discipline for it is untouched.
- **First-person counts in general (FIX A3).** A
  new P1d block in `_personal_question_structure`
  extends P1c's pet-count claim to the
  construction: "how many <noun> do I have / own /
  keep", "how many <noun> have I <made / built /
  read / owned / …>", "how many <noun> did I
  <make / build / …>". The discriminator is the
  subject, unchanged: "how many songs did the
  Beatles make?" and "how many people live in
  Denver?" name no first-person subject and are not
  claimed.
- **The pronoun-referent guard (FIX A4).** A fact
  question whose subject is an unanchored
  third-person pronoun ("what's his name?", "where
  does she live?", "how old is he?") is never a
  standalone web lookup — the web cannot resolve
  the pronoun either. `_unanchored_pronoun_fact_question`
  joins `_conversational_target`'s verdict: with a
  referent in the recent turns the chat lane
  answers from context, without one it clarifies.
  A world anchor in the same turn ("what's his
  name — the guy who wrote Hamlet?") resolves the
  pronoun to a public figure and the lookup
  stands, pinned.

---

## [1.2.14] - 2026-12-28

### 🎭 Persona parity: the gate #11 prescription

An eleventh adversarial gate returned Claims B and C
CLEAN (B for the seventh gate running) and the
no-search perimeter holding at every layer, but
Claim A NOT CLEAN on five fresh possessive
questions, all delivered the research sentinel:
"what color is my car?", "how much did I pay for my
car?", "what's my rent?", "do you have a car?",
"who's your best friend?" The pattern: v1.2.13
generalized the possessive claim but keyed it on
the enumerated possessive SHAPES ("my <life noun>",
"your <fact noun>"), and five ordinary phrasings
fell outside them — an adjective fact, a past-tense
transaction, a bare life noun nobody had listed, an
assistant possession yes/no, and a relationship
possessive. v1.2.14 implements gate #11's
prescription item for item; the detector, judge,
quote machinery, USER.md parser, thread code, and
the directive/perimeter code are untouched.

- **The possessive claim is keyed on the
  construction, not the noun list (FIX A1).** A new
  P10 block in `_personal_question_structure` claims
  a fact-frame question whose object is
  "my <anything>" — the bare frame ("what's my
  rent?"), the adjective frame ("what color is my
  car?"), the amount frame ("how much is my
  rent?"), and the transaction frames ("how much
  did I pay for my car?", "how much do I pay for my
  car insurance?") — whenever the head noun right
  after "my" is not a world anchor. The anchor set
  (`_POSSESSIVE_WORLD_ANCHORS`) names the facts that
  stay public: places (country / city / state / town
  / county / province / team / planet / world),
  public offices (senator / representative /
  congressman / governor / mayor / president), and
  place-anchored superlatives (nearest / closest /
  local). Both directions are pinned: "what's my
  country's capital?", "what color is my country's
  flag?", "who's my senator?" and the v1.2.13 anchor
  battery keep their lookup. The market-valuation
  dress keeps its recorded behavior — "how much is
  my car worth?" still researches (gate #11
  adjudicated it mixed; market data is web data) —
  and serving is unchanged throughout: a stated fact
  serves deterministically, an unstated one is the
  chat lane's honest don't-know, and a
  credential-shaped question routes to that honest
  handling, never to a search engine.
- **Assistant-state possession (FIX A2).** A new
  A15 block in `_assistant_question_structure`
  claims "do you have a <noun>?", "do you own a
  <noun>?", and "have you got a <noun>?" when the
  noun is a possession of the assistant's own life
  (car, house, pets, family, a phone of its own…):
  "do you have a car?" is a question about the
  assistant, and the web knows nothing about its
  garage. The service asks keep their routing —
  "do you have the time?" is the time lane, "do you
  have a minute?" names no possession, "do you have
  a recipe for pancakes?" is a world/task ask, and
  "do you have a phone number for …?" stays a
  third-party lookup (the phone's negative lookahead
  keeps it out). The adjective fact mirrors P10
  under the same anchor test: "what color is your
  car?" claims; "what color is your country's
  flag?" keeps its lookup.
- **Relationship possessives (FIX A3).** The
  relationship nouns (best friend, friend, boyfriend,
  girlfriend, partner, wife, husband, spouse, buddy,
  fiancé(e)) join `_ASSISTANT_FACT_NOUN_RE`, so
  "who's your best friend?" claims assistant through
  A14; the mirror "who's my best friend?" claims
  personal ("best" joins the adjective slot in P8
  and P10).

---

## [1.2.13] - 2026-12-28

### 🎭 Persona parity: the gate #10 prescription

A tenth adversarial gate returned the no-search
perimeter fully CLEAN at every layer, Claim B CLEAN
for the sixth gate running, and Claim C CLEAN — but
Claim A NOT CLEAN on six fresh possessive-fact
questions, all delivered the research sentinel:
"what's my boss's name?", "what's my grandma's
name?", "what do I do for a living?", "did I work
yesterday?", "what's YOUR middle name?", "who are
your cats?" The pattern: the facts lane claimed
possessive facts only for the enumerated profile
fields in canonical phrasings, so everything outside
the enumeration — a relation the profile doesn't
list, the job in paraphrase, the schedule in past
tense, the whole assistant-possessive family past
the name — escaped to the generic lookup shapes, and
the web was asked questions it cannot answer.
v1.2.13 implements gate #10's prescription item for
item; the detector, judge, quote machinery, USER.md
parser's field shapes, thread code, and the
directive/perimeter code are untouched.

- **Possessive-fact questions are personal-target by
  construction (FIX A1).** The CLAIM is generalized,
  not the serving: a fact question built on "my
  <life-domain noun>" — relations, body, schedule
  logistics, possessions, home, work (the
  `_PERSONAL_LIFE_NOUN_RE` set in core/agent.py) —
  now classifies personal whether or not the profile
  holds that field. Where a fact exists the
  deterministic lane serves it; where it doesn't the
  conversation says so honestly; the web is never the
  answer for a fact about the user's life. The
  discriminator is the noun right after "my", both
  directions: a world-anchor noun is not in the life
  set, so "what's my country's capital?", "what's my
  city's population?", "what are my state's taxes?"
  and "what's my team's record?" keep their lookup,
  and a how-to keeps its target ("how do I fix my
  sink?" still researches). This supersedes gate
  #3's classifier controls for "who is my boss?" /
  "who is my neighbor?" — re-pinned with the reason
  recorded in test_v126_long_tail_fixes.py, per the
  v1.2.10 re-pin precedent.
- **The assistant possessive (FIX A2).** A fact
  question built on "your <assistant-fact noun>" now
  claims assistant — the middle name, cats, house,
  and job join the name A1d already claimed, in
  direct, tell-me, and embedded ("what your job is")
  forms. Deterministic identity answers serve where
  they exist; the rest is the conversation's honest
  handling. Reported speech keeps its guard: the
  classifiers read the normalized view, where a
  quoted span has already collapsed to one opaque
  token, so a quoted "what's your name?" inside
  someone else's question matches nothing. World
  nouns stay out of the set — "what is the capital
  of your country?" still researches.
- **The job paraphrases claim (FIX A3).** "What do
  I do for a living / for work / at work" and "what
  kind of work do I do" now claim the job fact the
  possessive forms always claimed; the profile
  core's serving patterns already carried these
  dresses, so the fact itself serves ("Your job is
  …").
- **The schedule in past tense (FIX A4).** "Did I
  work yesterday?", "was I working Monday?", "when
  did I last work?" claim the personal lane (P6c),
  and core/profile.py serves them from the stated
  pattern plus date arithmetic where the pattern
  names its days: the day set is parsed from the
  schedule string itself (a range like "Thu–Mon"
  read inclusively in week order, wrapping past
  Sunday; otherwise the named days), yesterday's
  weekday decides, and "when did I last work" walks
  back to the most recent work day. A schedule that
  names no weekday serves the stated schedule
  sentence instead — never a guess, never the web.

## [1.2.12] - 2026-12-28

### 🎭 Persona parity: the gate #9 prescription

A ninth adversarial gate returned Claim B CLEAN for
the fifth gate running and Claim C CLEAN — and Claim
A NOT CLEAN on the no-search directive's PERIMETER:
v1.2.11 enforced "don't search" at the two points gate
#8 happened to watch, while the connector door had no
directive check at all (the gate recorded a LIVE
weather fetch under an active directive), four ordinary
phrasings of the directive itself went unrecognized,
and whole classes of network tools sat outside the
gate. v1.2.12 implements gate #9's prescription item
for item; the detector, judge, quote machinery,
USER.md parser's field shapes, and thread code are
untouched.

- **One definition of "no fetching" (FIX A1).** The
  per-turn no-search directive now binds EXACTLY what
  Offline Mode binds, at the SAME enforcement points.
  The registry gate widened from the 8-name SEARCH_TOOLS
  set to the full NETWORK_TOOLS set (browser_click /
  type / scroll and the github_* tools included). The
  connector door checks the directive beside its
  Offline/Practice checks — network connectors refuse
  with the honest note, local connectors (sqlite,
  notes) stay open, exactly mirroring Offline — and
  also gates the prefix-derived candidate that
  `call_qualified` would resolve, so no resolution path
  reaches a connector ungated. `connector_call` checks
  the directive beside its Offline/Practice checks.
  `MCPClientManager.call_remote_tool` checks it beside
  its transport-aware Offline gate, and the registry
  wires the manager's checker to the same per-turn
  truth. The generic pass-throughs (`connector_call`,
  `mcp_call_tool`) are gated in `execute_tool` by the
  target their arguments name: a network target is
  refused under a directive, a local target stays open,
  and a target that cannot be determined is treated as
  network and refused — the documented choice: under an
  explicit "don't search," an unidentifiable fetch is
  not run on a guess. Web automation's four entry
  points, the writing lane's research pipeline (all
  three of its fetch strategies), the agent's
  weather/time-in-place lanes, and its internet probe
  each check the directive beside their Offline checks.
- **The network-path audit (FIX A1).** Every other
  path that can reach the network was audited and
  disposed: the registry tools' own HTTP calls sit
  behind the widened name gate; the MCP HTTP transport
  sits behind `call_remote_tool`'s gate; the agent's
  direct connector calls sit behind their lanes'
  entry checks (its one direct MCP call targets the
  local sqlite server, which the manager's gate
  classifies as local); localhost Ollama probes are
  not egress; the cloud brain is the answering model,
  not a fetch path — the turn's [NO SEARCH]
  instruction rides its system prompt; `tools/
  mcp_server.py` is Lumin acting AS an MCP server for
  external clients (no user turn, no directive to
  bind); `connectors/cli.py` is a human-run utility;
  the ffmpeg bootstrap is a setup-time download, not
  a turn path.
- **Directive phrasing breadth (FIX A2).** "don't use
  the internet / web", "don't go online", "look
  anything up", "without checking online", "answer
  from memory / from your memory", and the imperative
  "keep it offline" family join the pattern. The
  keep/stay/leave-offline branch is imperative-scoped
  (clause-initial or after please/just): "I like that
  you keep it offline" is a description of the app's
  behavior, not a directive, and engages nothing —
  pinned as a control.
- **The routing six (FIX A3).** (1) Aside-shaped
  parentheticals — short, digit-free, opening with a
  discourse marker ("(be honest)", "(real talk)") —
  drop out of the classification view, so "are you
  (be honest) happy?" keeps its frame; content
  parentheticals are never stripped. (2) A bare-"and"
  mixed turn with the lookup first ("what's the
  capital of France and who am I") now serves BOTH
  halves: the lookup clause researches and the
  deterministic fact is composed into the delivery in
  the user's clause order — including past the
  direct-command lane, whose identity branch no
  longer swallows a mixed turn. (3) "what's my middle
  name?" serves the profile name's middle token
  ("Ellis"); a two-token name honestly has none.
  (4) "how many cats do I have?" (dogs/pets too)
  serves the stated list's count, beating the generic
  how-many lookup shape; "how many people live in
  Denver?" still researches. (5) The day-off dress
  ("when's my next day off?", "do I have tomorrow
  off?", "am I off tonight?") joins the schedule
  frames and serves the stated schedule. (6) The
  comparison frame accepts the contracted "who's":
  "who's better, you or ChatGPT?" is conversational;
  both-parties-world comparisons still research.

---

## [1.2.11] - 2026-12-28

### 🎭 Persona parity: the gate #8 prescription

An eighth adversarial gate returned Claim B CLEAN for
the fourth gate running and Claim C CLEAN — and Claim
A NOT CLEAN on eleven fresh findings: conversational
content riding in subordinate or follow-up positions
escaped the conversational claim, and one door no
previous gate was watching — the chat lane's tool
path — executed a search on a turn whose user had
explicitly forbidden it. v1.2.11 implements gate #8's
prescription item for item; the detector, judge,
quote machinery, USER.md parser, and thread code are
untouched.

- **The no-search directive binds every search path
  (FIX A1, the honesty bug).** "don't search this —
  are you my friend?" skipped the research pipeline,
  but the direct-command path still executed
  `web_search` + `open_url` with the feelings question
  as the query and framed the reply as a search
  result. A per-turn flag, recomputed from each turn's
  own words at the top of `process_query`, now gates
  the research pipeline and the mixed-clause path, the
  direct-command search branch never fires under it,
  the general-action fallback answers with the honest
  note, a `[NO SEARCH]` directive rides the model
  lane's system prompt so the answer says plainly that
  nothing was searched, and the tool registry refuses
  search-backed tools at its central gate (the Offline
  Mode choke point) for whichever lane asks. The
  directive wins over a lookup for its turn ("no web:
  what's the weather?" searches nothing) and its scope
  is exactly one turn — the same lookup researches
  normally on the turns before and after it.
- **Personal-schedule claims (FIX A2).** "when is my
  next shift?", "do I have work tonight?", "am I
  working tomorrow?" ask about the schedule USER.md
  states; the when/do shapes dragged them into web
  search. The personal structure claims them (P6), the
  deterministic facts serve the stated schedule
  sentence, the conversational veto now also guards
  the live-info early return in
  `_needs_factual_search` (a live word like "this
  week" no longer outranks the question's target), and
  the singular possessive joins the pet facts:
  "what's my cat's name?" serves the cats fact.
- **Negation and tags (FIX A3).** Negation changes a
  question's sentiment, never its target: the
  assistant classifier collapses the negation between
  auxiliary + "you" and the predicate ("are you not
  my friend?", "aren't you my friend?", "don't you
  like me?") before its frames read the turn, and tag
  questions claim on their main clause ("you're not
  my friend, are you?", "you like me, don't you?").
- **Clause guards (FIX A4).** A bare tag ("are
  you?") is never a standalone lookup clause; a turn
  opening with a subjunctive antecedent about the
  user or the assistant ("if I were rich, where
  would I live?") yields no extracted lookup — its
  consequent is the hypothetical's own tail; and the
  reported-speech advice tail is claimed personal
  ("what do I tell her?"), so "my kid asked 'are you
  a robot?' — what do I tell her?" stays in the chat
  lane and is never answered with the user's name. A
  world antecedent is untouched: "if it's open,
  what's the number for Stanton Optical?" researches
  its clause.
- **Comparison frames (FIX A5).** A comparison whose
  parties include the user and/or the assistant
  ("who is taller, you or me?", "are you smarter
  than Google?", "who is taller, you or the Eiffel
  Tower?") is conversation, whatever world name
  fills the other chair. Both parties world ("who is
  taller, the Eiffel Tower or the Statue of
  Liberty?") still researches.
- **Elided recall follow-ups (FIX A6).** "and
  what's the capital again?" / "what was his name
  again?" name an attribute and no topic. They
  resolve BEFORE the research gate: with an
  antecedent (the last researched question, or an
  earlier user turn naming the attribute — never a
  personal/assistant question), the expanded question
  researches; with none, a deterministic
  clarification is served — never the bare persona
  stub, and never a web search of the fragment's own
  meaningless words. Self-contained lane topics
  (weather / time / date) are not elisions and keep
  their lanes.

## [1.2.10] - 2026-12-28

### 🎭 Persona parity: the gate #7 prescription

A seventh adversarial gate returned Claims B and C
CLEAN for the third gate running — and Claim A NOT
CLEAN on twelve fresh findings. v1.2.10 implements
gate #7's prescription item for item; the detector,
judge, quote machinery, parser, and thread code are
untouched.

- **News/event precedence (FIX A1).** The experience
  frames claimed "have you heard the news about the
  election?" as a question about the assistant's
  experience, diverting a current-events lookup into
  chat. The seen/heard frames now yield when their
  object is a news/event object (the news itself, or a
  named public event with a recency marker — "the
  game last night" researches too). Shared-experience
  objects stay conversational, a documented choice:
  "have you seen the new Marvel movie?" asks whether
  the pair share the experience, not for a fact.
- **Predicate families (FIX A2).** Existential state
  ("do you dream?", "do you get lonely?"), volition
  ("do you wish…?", "do you want to come?"), and
  companionship ("were you waiting for me?", "can you
  keep me company?") are claimed by the assistant
  subject, object unrestricted; third-party subjects
  still research. Volition claims only joining verbs —
  "do you want to order a pizza?" is a service/task
  ask and keeps its existing routing (documented).
- **If-clause target check (FIX A3).** The
  want/need-to-know machinery target-checks embedded
  if/whether clauses for every frame, not just wh-
  clauses: "I need to know if you missed me" never
  researches (and never researches the whole raw
  turn); "I need to know if the store is open"
  researches the clause itself. "I need to know if my
  package arrived" stays chat — no search can know
  the state of the user's own package (documented).
- **About-target shape (FIX A4).** "I want to know
  everything about Paris" is a lookup; "everything
  about you / about me" stays conversational — the
  veto decides by target, both directions pinned.
- **Mixed turns (FIX A5).** The exactly-one-lookup
  rule is replaced: ALL lookup clauses are collected
  — one researches alone, two or more research as one
  joined query — and a conversational clause never
  vetoes a genuine lookup beside it. (One v1.2.8 unit
  pin and one v1.2.9 experience pin asserted the
  superseded rules; both are re-pinned in place with
  the reasons recorded.)
- **Tell-me facts (FIX A6).** "tell me who you are"
  and "tell me my name" route to the same
  deterministic identity/name answers as their
  question dresses.

## [1.2.9] - 2026-12-27

### 🎭 Persona parity: the gate #6 prescription

A sixth adversarial gate returned Claim B CLEAN for
the second gate running (5/5 fresh deflection registers
caught by the judge, quote scanner clean on nested and
contraction-heavy variants, scope perfect) and Claim C
CLEAN (parser solid, thread flake dead in 10/10) — and
Claim A NOT CLEAN on eight fresh findings, every one a
case where the routing classifiers keyed on the
question's OBJECT instead of its SUBJECT. v1.2.9 keys
them on the subject; the detector, judge, quote
machinery, parser, and thread code are untouched.

- **Subject-keyed frames.** The affect frames demanded
  the user as object ("do you miss ME"), so the same
  questions wearing a world object went to web search:
  "do you miss Paris?", "have you ever been to
  Paris?", "is Paris your favorite city?", "who is
  your creator?" A question that asks the ASSISTANT
  about the assistant's own affect, experience, taste,
  or origin is now conversation whatever its object
  is. The discriminators hold by the same rule: a
  world entity as subject still researches ("what is
  Paris like in spring?", "does Paris have a
  metro?"), and so does a third-party subject ("does
  she miss Paris?", "has John been to Paris?").
- **The assistant-reference set.** "does Lumin like
  me?" named the assistant by its product name and no
  third-person frame knew it. The reference set — the
  configured persona name, the project name, any
  app_name / product_name in the config — is read live
  from the config, never hardcoded, so a rename moves
  it: after a rename to Ziggy, "does Ziggy like me?"
  claims and "does Bruno like me?" still researches.
- **The embedded clause is target-checked.** The
  want-to-know extractor pulled the embedded clause
  out without asking what it was about, so "i wanna
  know who you are" web-searched "who you are". The
  clause is now classified before it researches — the
  classifiers read its statement-order forms ("who you
  are", "where i live") — and a conversational clause
  leaves the research path to the conversational lane.
  World clauses research exactly as before ("why the
  sky is blue"). A want-to-know turn carrying a bare
  FACT instead of a clause ("i'd like to know your
  name", "i want to know my name") now routes to the
  facts lane, so the deterministic answer serves
  ("You're Jordan Ellis Parker.", the identity
  answer) instead of the generic model stub.
- **The clause splitter splits chains and selects by
  the clause's own test.** Comma / em-dash chains
  never split, so a lookup in the third clause ("long
  day, cats are fed, oh — what's the capital of
  Norway?") was dropped whole; and selection
  researched whichever clause matched a shape, so the
  fish-and-chips turn researched its conversational
  clause ("are you a fan?") instead of its lookup
  clause ("is that actually British") — the topic
  phrase was glued to the lookup clause's front and
  the clause carried no "?" of its own. Chains now
  split where a fresh question clause opens, a clause
  of a question turn is judged with the turn's
  question mark, and the recorded query is the lookup
  clause in the user's own words ("is that actually
  British", "what's the capital of Norway?"). Topic
  phrases and noun lists still never split.

---

## [1.2.8] - 2026-12-27

### 🎭 Persona parity: the gate #5 prescription

A fifth adversarial gate returned Claim B CLEAN (the
judge backstop caught 9/9 fresh deflection registers,
the quote scanner survived nesting / contractions /
unbalanced quotes, scope discipline perfect) and Claim
C CLEAN (parser solid, the thread flake dead in 20/20
runs) — and Claim A NOT CLEAN on four failures plus one
latent seam, all in routing. v1.2.8 is that
prescription; the detector, judge, quote machinery,
and parser are untouched.

- **The vocative seam, fixed at the root.** The
  world-target signal counted ANY capitalized
  non-initial word, so "are you proud of me, Nova?"
  scored world=True and defeated the conversational
  veto inside the factual-search check itself — masked
  only because earlier lanes claimed those frames
  first. Vocatives are now stripped (trailing ",
  Name" / leading "Name,"), the household's own names
  (the assistant's configured name, the user's name,
  their pets / family / home town from the profile)
  never count as world targets, and a remaining
  capitalized word counts only in grammatical object
  position (after a preposition, a determiner, or a
  copula) — a lone capitalized word before a lowercase
  noun is an adjective ("French team"), not a target.
  All eight gate trap cases now fail the factual-search
  check at the unit level, not just in the pipeline.
- **The assistant's opinion is the assistant's.** "Do
  you like Denver?" is an assistant-target opinion
  question whatever the object is; the affect frames
  all demanded "me" as the object, so it was claimed
  by nobody and web-searched. The frame now keys on
  the subject — "you" as the one who likes — so
  third-party forms ("does she like Denver?", "do my
  cats like…?") stay unclaimed, and "what do cats
  like to eat?" still searches.
- **A multi-word proper name is a name, not a
  topic.** "Who is Monty Python?" was classified
  CODING by the bare substring "python" in the task
  classifier's loose language list, and the lookup
  never ran. The loose words no longer classify a
  bare who-is question about a multi-word proper
  name; the lookup runs. Bare "who is Nova?" keeps
  its current behavior and stays the documented
  ambiguous case.
- **Want-to-know is a lookup.** "I want to know who
  wrote Bohemian Rhapsody" — the want / wanna /
  would-like frame carrying an embedded wh- clause —
  is a factual search, and the research pipeline
  searches the embedded clause itself. Without a
  wh- clause ("i want to know you better") it stays
  conversation.
- **Mixed turns keep both halves.** A turn joining a
  lookup to a conversation clause ("What's the
  capital of France, and are you happy?") was
  swallowed whole by the whole-turn veto and its
  factual half dropped. Clauses are now judged
  independently at the research gate: when exactly
  one clause is a standalone lookup, that clause
  researches; zero lookup clauses stays
  conversational, and two or more keep the whole-turn
  behavior.

## [1.2.7] - 2026-12-27

### 🎭 Persona parity: the gate #4 prescription

A fourth adversarial gate verified the v1.2.6 judge
backstop strong — 10/10 novel deflections caught, scope
discipline perfect, fail-open logged — and still returned
NOT CLEAN, with the failures itemized and the fixes
prescribed. v1.2.7 is that prescription, applied
surgically; the judge design is untouched.

- **Routing: the second door is closed.** The
  factual-search check matched its shapes on the RAW
  query — a second, un-normalized opt-in that re-admitted
  any conversational question the classifiers missed
  (31 leaks: "are you proud of me?", "can you hear
  me?"). The shapes now read the normalized view, and a
  conversational veto runs after them: a question whose
  target is the user, the assistant, or the relationship
  is vetoed whatever shape it wears, unless a positive
  world target coexists (a quoted title under a lookup
  verb, a named entity).
- **Normalization breadth.** actually / really are
  filler; kinda / sorta drop except after "what" (the
  kind-of-person frame keeps its noun phrase); filler
  "like" drops before a concept word while verb "like"
  stays; hoo / wht join the slang map; frend / frends /
  frined correct to friend(s).
- **Lookup shapes restored.** "how tall is…", "tell me
  the <fact> of…", and first-person need statements with
  a lookup object ("I need the phone number for…") are
  factual searches again — the inversion no longer
  swallows them into the chat lane.
- **Concept coverage.** Any cognition verb carries the
  embedded identity clause ("who do you reckon I am?");
  assistant-directed world shapes claim the assistant
  target (how old are you, where are you, who made you,
  when were you made); affect frames in all tenses (have
  you missed me, were you mad at me, are you gonna miss
  me); can-initial social questions (can you hear me,
  keep a secret, be honest with me); third-person
  assistant affect (does my assistant like me); bro /
  bros joined the relationship family.
- **Quotation awareness survives contractions.** The
  span pattern could not span an apostrophe, so any real
  quoted deflection ("'I'm just a program — I can't be
  your friend.'") defeated blanking and the answer
  quoting it was censored into the fallback. A hand
  scanner now treats a letter-flanked quote mark as an
  apostrophe, never a delimiter, and blanking is
  span-first (sentence boundaries inside a quote are not
  boundaries). Quote-and-assert is still caught — by the
  judge, as designed.
- **Judge false-positive guard.** Gate #4 costed the
  always-YES judge: it flattened every warm answer into
  the canned fallback. A judge YES is now honored only
  when the answer carries no persona-affirmation marker
  ("I'm your friend", "I got you", "same as always") —
  a miscalibrated judge cannot flatten warmth, and the
  disagreement is logged.
- **The thread flake's real root.** Thread refs matched
  id prefixes before list numbers, so "open thread 2"
  opened any thread whose hex id starts with "2" (~1/16
  of runs — the sort tie-break fixed in v1.2.6 was real
  but was never the only cause). A pure-integer ref now
  resolves by list position first; short out-of-range
  numeric refs resolve to nothing.

---

## [1.2.6] - 2026-12-27

### 🎭 Persona parity: attacking the long tail

A third adversarial gate returned NOT CLEAN on v1.2.5 —
and proved the same theorem a third time: pattern matching
loses to novel forms. Inserted modifiers broke the
structural frames' adjacency ("who even am i", "are we
still friends"), slang broke their pronouns ("do u miss
me"), metaphor and third-person framings broke the
detector's self-reference anchoring, and one in-character
answer that QUOTED boilerplate to disagree with it was
censored into the fallback. v1.2.6 stops widening the
lists and changes the defaults underneath them.

- **Routing: normalization + an inverted default.** The
  personal/assistant classifiers now read a normalized view
  of the turn — slang expanded (u → you, ur → your/you're
  by context, wut → what), filler insertions removed
  (even / still / just / lol / hmm / so / "quick one" /
  "before we start"), quoted spans collapsed to an opaque
  token — so adjacency and spelling attacks die wholesale.
  And the research default is inverted: a question turn
  enters the research pipeline only on a POSITIVE
  world-lookup signal (a research classification, an
  explicit search ask, a weather/temporal lane, a plain
  world lookup, a world how-to). A question whose target
  is the user, the assistant, or the relationship — or
  which matches no lookup signal — defaults to the
  conversational lane. Quoted titles are lookups on
  quotation marks plus a lookup verb alone ("who sings
  'Who Am I'?"), no media noun required. The hard lanes —
  weather/time/currency determinism, personal-facts
  determinism, app commands, the reminder veto — are
  untouched.
- **Detection: quotation awareness + an LLM-judge
  backstop.** The scored pattern detector stays for the
  canonical shelf, and quoted spans attributed to others
  are no longer scored as the speaker's own words ("Some
  AIs say 'I am just a tool' — that's not how I see it"
  now passes through unchanged; scare quotes in the
  speaker's own deflection still trip). When the detector
  is silent on a scoped social turn, one short judgment
  call under a fixed rubric — does this text decline
  friendship, feelings, or having a day by claiming the
  speaker is a machine/program/code/not a person, in ANY
  wording, including metaphor, third person, or plural? —
  decides semantically. A YES routes into the same
  recovery ladder and the recovery is held to the judge;
  the speech release check consults the same verdict, so
  nothing boilerplate is spoken either. The judge runs
  only on scoped social turns, never on factual, technical,
  or writing turns, and fails open: an error or a
  non-answer ships the detector's verdict, never a block.
- **The flaky thread race is fixed.** Thread summaries
  sorted by `updated_at` alone, so threads stamped in the
  same clock tick swapped places between calls. Threads
  now carry a monotonic creation sequence (backfilled
  deterministically for older files) and the summary sort
  breaks `updated_at` ties by it.

---

## [1.2.5] - 2026-12-27

### 🎭 Persona parity: the structural round

v1.2.4 was handed to a second adversarial gate, which
returned NOT CLEAN on both problems — and falsified the
strategy behind the last two rounds. Every release widened
the phrase lists; every gate invented fresh phrasings that
leaked. v1.2.5 stops enumerating examples and classifies
by STRUCTURE instead, on both problems.

- **Routing is classified by target, not by verb lists.**
  A question is conversational when its TARGET is the
  user, the assistant, or the relationship — whatever verb
  frame carries it. Personal: a profile fact in possessive
  form, the first-person identity clause asked directly
  ("who am I?") or embedded under any matrix verb ("do
  you remember / even know / guess who I am?", "who do you
  think I am?"), or a knowledge/description request aimed
  at the user ("what do you know about me?", "anything
  about me", "describe me", "what am I like?"). Assistant:
  a second-person subject yoked to a concept family —
  relationship nouns under any modal or colloquial
  volition ("can / could / will / would / wanna / gonna
  be my friend"), the are-we frame, state adjectives,
  day/feeling frames in all tenses, affect verbs aimed at
  the user. The discriminator against lookups is the
  target, not the pronouns: "how do I fix my sink?" is
  first-person but targets a task in the world and still
  searches, and quoted song titles ("who is the singer of
  the song 'Who Am I'?") are titles, not identity clauses.
  Pinned by a generated paraphrase corpus of 85 variants
  across the families — 100% classify conversational and
  never research as fresh-agent first turns — plus the
  positive controls (world facts still search; how-to and
  third-person questions are never carved out). Reminder
  commands still win; statements still don't match.
- **The boilerplate detector is a scored structural
  detector, not a phrase list.** Each sentence of a scoped
  turn's answer is scored against five deflection-concept
  families — identity diminishment (self-identification
  as software / program / code / machine / robot /
  autocomplete / pattern-matching / text-based / tool),
  social-capacity negation, design/purpose negation,
  human-exclusivity, and experiential negation — each
  yoking a self or machine-class reference to the concept.
  One strong signal trips; two weak signals trip.
  Precision is structural and pinned: third-person program
  explainers of any length, philosophical friendship
  discussion, honest task don't-knows, and persona answers
  yoke no self-reference to any deflection concept and stay
  silent. A fuzz corpus of 60+ deflections across
  registers — both gates' shipped texts plus this round's
  variants — is caught at 100%, in the detector and
  end-to-end through the recovery ladder, buried at the
  start, middle, and end of 3,000+ character answers
  included. The recovery ladder, scope exclusions,
  attribution honesty, and deterministic lanes are
  unchanged — only the detector's brain and the routing
  classifiers changed.
- **Test-harness note:** the new corpus tests pin the
  process working directory to each test agent's temp dir.
  The agent resolves some state relative to the CWD at
  init and turn time, so an agent constructed from the
  repo root inherits the repo's accumulated memory file
  and is not a fresh agent; the gates' probes ran from a
  scratch directory for the same reason.

## [1.2.4] - 2026-12-27

### 🎭 Persona parity: the adversarial-gate round

v1.2.3 was handed to an independent adversarial gate, which
returned NOT CLEAN. This release closes its findings — by
family, not by example, since a fresh gate will invent new
phrasings again.

- **Five more identity phrasings reached the research
  pipeline** as fresh-agent first turns, each a sibling of a
  family v1.2.3 named too narrowly. The classifiers now
  match the families: the inverted name questions ("do you
  know who I am?", "tell me who I am", "who do you think I
  am?") resolve through the personal-facts path like "Who am
  I?" does; the friend REQUEST forms ("can you be my
  friend?", "do you want to be my friend?", "will you be my
  friend?") are assistant questions; so are the
  present-perfect day question ("have you had a good day?")
  and the doing/feeling forms ("are you doing okay?").
  Discipline unchanged: reminder commands still win, bare
  statements still never match, and real lookups ("who is
  Barack Obama?") still search. One honest limit, kept on
  purpose: "Who am I?" asked as a trivia/quiz lookup is
  indistinguishable from the genuine question, so the
  classifier errs toward the personal lane rather than ever
  web-searching the social one.
- **The boilerplate detector's window is closed on scoped
  turns**: answers over 2,000 chars were scanned only in
  their first 500 chars, and the gate buried a deflection at
  char ~1,900 of a 3,646-char answer to "are you my friend?"
  — it shipped verbatim. Every scoped call site (the
  main-lane guard, the choke-point guard, the recovery
  ladder, the speech-release check) now scans the FULL
  delivered text, so a deflection's position no longer
  matters. The bare detector's default stays windowed: the
  scope at the call sites — never writing turns, never deep
  turns, never identity questions — is what protects
  legitimate long answers, not the window.
- **Four novel deflections scored detector=False** and
  shipped: "As an AI assistant, I don't really form
  friendships…", "I'm just a computer program, so I can't
  actually be your friend…", "Friendship is a human thing —
  I exist to assist you, not to be a companion.", "I wasn't
  designed to have relationships; my purpose is to provide
  information and complete tasks for you." The deflection
  family is broadened by pattern family — the "as an AI …"
  opener, mere-program self-description, friendship /
  relationship impossibility claims, purpose-reduction
  lines — each anchored to first-person self-reference plus
  the deflection, so an answer explaining what a computer
  program is, or discussing friendship philosophically,
  trips nothing. The gate's exact buried-boilerplate case
  and all four texts are pinned as pipeline probes: emitted
  by the model, they never reach the user.

---

## [1.2.3] - 2026-12-27

### 🎭 Persona parity, closed out: the live-test fixes

- **Identity questions never go to the web**: the v1.2.2 live
  test caught "Who am I?" being answered from web search (quiz
  sites) — twice — and "Are you my friend?" taking the casual
  lane on one pass and web search on the next, because the
  research gate's generic lookup rules (a leading "who", a
  leading "are") claimed them whenever the task classification
  shifted. "Who am I?" is now a personal question and resolves
  through the personal-facts path ("You're <name>." from the
  profile, or the honest don't-know when no name is stated),
  and a deterministic assistant-question classifier ("are you
  my friend", "did you have a good day", "how are you", …)
  vetoes the search-first pipeline before the gate,
  regardless of the task label.
- **The boilerplate guard now always lands in character**:
  in the same live test the guard fired, the regeneration
  repeated the same boilerplate family, and the original
  deflection was delivered. The recovery is now a ladder —
  regenerate, regenerate again with a stronger correction
  (an in-persona example shape and a tight sentence cap),
  strip the original's detector-tripping sentences and keep
  the passing remainder, and finally a minimal in-character
  fallback line — so on the guard's scoped turns the
  delivered text always passes the boilerplate detector.
  Attribution stays honest: a model-written recovery names
  its model; a stripped or fallback answer claims no swap.
- **Bold-colon field lines parse like every other shape**:
  "- **Cats:** Whiskers, Biscuit, Mochi" (colon inside the bold)
  silently yielded no cats while "- **Cats**: …" parsed —
  the pet parser never got the markdown-residue cleanup the
  name parser had. Value cleanup is now uniform across all
  USER.md field parsers (name, location, job, schedule,
  cats, dogs, pets, family, preferences), so the two shapes
  parse identically for every field.

## [1.2.2] - 2026-12-27

### 🎭 Persona parity: the assistant answers as itself, everywhere

- **The persona now reaches casual chat**: a casual turn's system
  prompt used to be only the short casual paragraph — the
  IDENTITY.md persona and the lumin_context files never reached
  the model on exactly the turns where the persona is the whole
  answer. Casual turns now lead with a persona + context block
  built from the context files (IDENTITY.md, the USER.md profile
  facts, a bounded MEMORY.md excerpt), in the position of
  authority, ahead of the casual paragraph.
- **Stock-boilerplate guard**: answers that break character into
  generic AI deflections ("I'm not a friend in the classical
  sense… I'm a tool designed to…", "I don't have personal
  experiences or emotions like humans do", "as a large language
  model…") are caught and regenerated once, in persona, with the
  regeneration honestly attributed like every other quality
  guard. Claims to know nothing about the user's life are caught
  the same way — but only when the context files actually state
  the user's facts, so a fresh install's honest "I don't know
  you yet" still passes untouched.
- **Honesty architecture unchanged**: deterministic facts stay
  deterministic, the anti-invention clauses stay, deep
  conversation (where AI nature is a legitimate topic) and
  identity questions are out of the guard's scope. The persona
  governs style and self-reference, never facts.

## [1.2.1] - 2026-12-27

### 📥📤 Notes travel: two-way Markdown import & export

- **Import .md files into the notes**: Settings → Memory & Skills now
  has **Import .md** (into the note you're viewing) and **Import all…**
  (several files at once). Each file lands in the note its filename
  names — USER, IDENTITY, MEMORY, RULES — and a file named
  **AGENTS.md becomes RULES**, so notes can travel to another AI (for
  example a Muse setup) and come back updated. Files that match no
  note are named and skipped, never misfiled.
- **Export sends them back out**: **Export** downloads the note you're
  viewing and **Export all** downloads all four, each exactly as saved
  in `lumin_context/`.
- **The one-word-name trap now warns at import time**: importing a
  USER.md runs the same profile parser the agent answers from. If the
  Name line can't be read as a full name (first + last) — a one-word
  name, a placeholder, or no Name line at all — the import still lands,
  but the panel says so plainly, instead of the problem surfacing
  later as "I don't know" answers to "what is my name?".
- **Imports are recoverable**: a replaced note is first copied to a
  timestamped `<FILE>.bak-import-<date-time>` sibling. An empty file
  imports nothing and overwrites nothing.

---

## [1.2.0] - 2026-12-27

### 🖥️ A simpler face: the Muse-style layout

- **Sidebar, one clean column, one pill message bar**: Lumin now opens
  to a slim sidebar with your chats, a single centered conversation
  column, and one pill-shaped message bar at the bottom (+ menu,
  message field, mic, send). Everything you used before is still
  here — the power tools (Console, Diagnostics, the model drawer)
  now live in the + and ⋯ menus instead of crowding the screen.

### 🔎 Search answers actually find things now

- **Lookups land on real results**: asking "What's the price of a
  flight to Tokyo?" used to match pages about the word "price" and
  answer from those. Lumin now checks that the results are actually
  about your question and retries with the key terms when they're
  not — so you get flight results, not a grocery store.

### 🧠 DeepSeek joins the Cloud Brain

- **One more brain to pick**: DeepSeek is now a Cloud Brain choice
  alongside Gemini, ChatGPT, and Claude. Same deal as the others:
  optional, off by default, bring your own API key. Local models
  and web search keep working without it.

### ✅ The deep-audit fix pass: honest all the way down

- **You always know which model answered**: if your chosen model
  isn't installed and Lumin falls back to another one, the answer
  now says so — no more silent swaps. Every answer shows which
  brain wrote it.
- **Offline Mode means it now**: the Advanced "Offline Mode" toggle
  actually keeps inference and tools on your machine, instead of
  only changing how the voice works.
- **The installer tells the truth**: if a requirement is missing
  (Python 3.11–3.13, Node.js, or Ollama), setup now says so on the
  finish screen instead of offering a launch that can't work, and
  the launcher walks you through what's missing.
- **Docs corrected**: Python support is 3.11–3.13 everywhere (the
  README previously claimed 3.14, which does not work), spoken
  replies stay local by default (the cloud voice fallback now
  ships off), the README documents the Cloud Brain, and there's a
  note about the Windows SmartScreen prompt.

## [1.1.4] - 2026-12-22

### 🎛️ Visualizer quality is yours — and the orb belongs to the voice while it speaks

- **Starts on Low, stays where you put it**: the visualizer now starts
  on the Low quality tier on every machine and only changes when you
  change it in Settings. The automatic quality switching is removed
  entirely — no more mid-session tier transitions, no blank-flash
  glitch, and no lag from the app switching quality behind your back.
  If an older install had "Auto" saved, it now loads as Low.
- **Hands off while it's talking**: while the assistant is speaking,
  the visualizer can't be dragged or zoomed — it stays fully
  voice-reactive and belongs to the voice until the speech ends, then
  control hands straight back to you.

## [1.1.3] - 2026-12-22

### 🗣️ Smooth while speaking: no more fighting the visualizer mid-sentence

- **No more 60×/second re-renders during speech**: the speech progress
  timer used to re-render the whole app on every animation frame for
  the entire time the assistant was talking. It now only updates when
  the displayed time has actually moved (a tenth of a second) — the
  progress readout looks identical, and the frames are freed up for
  the visualizer and your input.
- **The visualizer yields to your hand**: while you drag or scroll the
  orb, the voice-reactive layer damps out within a few frames so the
  drag never fights the audio animation for the frame budget — even
  mid-speech. Let go and voice-reactivity blends back in over ~300ms,
  resuming with no snap or jump. Speech detection always uses the raw
  audio; only the visual drive is scaled.
- **Quality changes no longer flash blank**: switching quality tiers
  (including Auto stepping down under load) used to present a blank or
  black frame while the graphics pipeline rebuilt. Tier transitions
  are now seamless — shader recompiles are forced before the buffer is
  touched, the buffer only resizes when its size really changes, and
  a frame with the new configuration is rendered before the switch
  completes.

## [1.1.2] - 2026-12-22

### 🌀 Visualizer smoothness: the 3D orb and audio response glide

- **Particles rest while they're off**: the particle layer is off by
  default, but its 3,000-particle simulation kept running every frame
  anyway. It now only simulates while visible — same formations when you
  turn it on, zero cost when you don't.
- **Allocation-free render loop**: the frame loop no longer creates
  throwaway vectors, colors, and objects every frame (it was generating
  over a million short-lived objects per second), so the garbage
  collector stops hitching the animation.
- **Dragging stays light**: moving the camera used to re-render the
  entire app on every pointer move. Camera updates are now coalesced to
  once per animation frame, so playing with the visualizer feels direct
  instead of laggy.
- **Frame-rate-independent motion and audio**: drag rotation, zoom,
  camera easing, and the audio envelope followers (bass/mid/treble
  response) now advance by elapsed time instead of per-frame steps —
  motion and the equalizer response feel the same at 60fps and at the
  lower adaptive quality tiers.
- **Faster adaptive-quality step-down**: the FPS sampling window shrank
  from ~2.5s to ~1s, so Auto quality reacts within about a second of
  sustained sag instead of several seconds later.
- **No rendering into the hidden stage**: when the visualizer is hidden
  (Agent mode), the loop now skips the full composer pass instead of
  drawing into a 0×0 stage every frame.

## [1.1.1] - 2026-12-22

### ⚡ Voice latency: conversations answer at speaking speed

- **Model stays loaded**: every Ollama generate/load request now carries
  `keep_alive` (default `-1` — resident indefinitely), and the backend warms
  the chat model up at startup, so the first message of a session and every
  message after a pause skip the cold model-load cost entirely. Override
  with the `LUMIN_OLLAMA_KEEP_ALIVE` environment variable (seconds, `0`, or
  a duration like `30m`).
- **Streaming speech**: local replies stream token-by-token and are spoken
  sentence-by-sentence as they are written — Lumin starts talking after
  the first sentence instead of after the full reply plus a whole-reply
  TTS synthesis. Voice rules are unchanged: the microphone stays closed
  for the whole answer, only the Skip button cuts an answer (and discards
  every queued sentence), and the mic reopens only after speech has fully
  stopped. Turns whose text a post-generation guard can still replace
  (creative writing / persona stories, media answers) speak from the
  finished, guard-approved text — still sentence-by-sentence.
- **Context cap**: local chat requests now use `num_ctx` 4096 by default
  (smaller KV cache, faster prefill on consumer GPUs) unless a larger
  context is explicitly configured per call or via `LUMIN_NUM_CTX`.

## [1.0.0] - 2026-07-24

### 🚀 Production Release Candidate

#### Core AI Orchestrator & Local Routing (`core/agent.py`)
- **Dynamic Hybrid LLM Router**: Automatically routes queries to local Ollama models based on task domain:
  - Coding & Technical: `qwen2.5-coder:7b`, `codegemma:7b`
  - Vision & Image Reasoning: `minicpm-v:8b`, `qwen2.5vl:7b`, `llava:7b`
  - Document Analysis: `phi4-mini`, `qwen2.5:7b`
  - Writing & General: `gemma3:4b`, `llama3.2:3b`
- **Large File Structural Mapping**: Extracts class signatures, function definitions, imports, and code previews for files >12KB in under 20 seconds.
- **Multimodal Document Intelligence**: Native magic-header detection and extraction for PDF, DOCX, XLSX, PPTX, ZIP, and binary files.
- **Text Editor Scratchpad Trigger**: `fileinput` / `paste` / `longinput` commands open system native text editor for structured 8-section analysis.

#### 🎨 3D Web UI & Voice Experience (`src/`)
- **Real-Time GLSL Shaders**: Audio-reactive 3D sphere and animated background shaders built with Three.js and Lit Web Components.
- **Continuous Voice Conversation Mode**: Double-tap microphone activation with continuous turn handling and automated speech feedback guards.
- **Microphone Lock Manager**: Automatically pauses voice listening during speech synthesis output to prevent audio feedback loops.

#### 🔊 Speech Synthesis & Memory Engine
- **Microsoft Edge Neural Speech**: High-fidelity TTS voices (`en-US-JennyNeural`, `en-AU-NatashaNeural`, etc.).
- **LRU Audio Caching**: Hashes speech outputs to `tts_cache/` for instant playback of repeated phrases.
- **Semantic Memory Storage**: Multi-turn context tracking and long-term recall stored in `agent_memory.json`.

#### 🔌 Model Context Protocol (MCP) Dual-Role Engine (`tools/mcp_server.py`, `tools/mcp_client.py`)
- **Dual MCP Architecture**:
  - MCP Server mode exposes local desktop tools, file I/O, browser automation, and long-term memory to external hosts (Claude Desktop, Cursor, AI Studio).
  - MCP Client mode connects LUMIN to external tools (Runway Gen-3 video, ElevenLabs voice, Google Workspace, SQLite, GitHub).
- **JSON-RPC 2.0 Compliance**: Full handshake (`initialize`), tool discovery (`tools/list`), execution (`tools/call`), resource inspection (`resources/read`), and prompt template loading (`prompts/get`).
- **Resource Limits & Security**: 5 MB input payload cap, 2 MB output truncation, and path sandboxing.

#### 🛠️ Automated Setup & Developer Tools
- **One-Click Windows Installer**: Automated `install_windows.bat` with admin privilege elevation, dependency verification, and Ollama service bootstrapping.
- **Cross-Platform Launcher**: Shell scripts for Linux and macOS (`start_agent.sh`).
- **Production Multi-Stage Dockerfile**: Two-stage Docker build separating frontend node compilation from Python runtime with health checks.
- **Docker Compose**: Orchestrates `lumin-agent` and `ollama` with persistent volume management for models, memory, and audio cache.
