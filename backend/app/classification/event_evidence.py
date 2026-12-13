"""
Semantic evidence contract for article event types.

The classifier and LLM merge can propose event types, but specific non-news
events are accepted only when the title/subtitle text contains positive
evidence for that semantic event. On doubt, callers should fall back to news.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from app.taxonomy.resolver import is_team_name


EVENT_CERTAINTIES = {"confirmed", "probable", "weak"}


@dataclass(frozen=True)
class Pattern:
    value: str
    word: bool = False
    hword: bool = False   # Hebrew word: match only at a Hebrew word boundary
    regex: bool = False   # value is a raw regular expression


@dataclass(frozen=True)
class EventEvidenceRule:
    required_any: tuple[tuple[Pattern, ...], ...]
    blockers: tuple[Pattern, ...] = ()
    confirmed_any: tuple[Pattern, ...] = ()


@dataclass(frozen=True)
class EventEvidence:
    event_type: str
    valid: bool
    certainty: str


def phrase(value: str) -> Pattern:
    return Pattern(value)


def word(value: str) -> Pattern:
    return Pattern(value, word=True)


def hword(value: str) -> Pattern:
    return Pattern(value, hword=True)


def regex(value: str) -> Pattern:
    return Pattern(value, regex=True)


_HEBREW_LETTERS = set("אבגדהוזחטיכךלמםנןסעפףצץקרשת")

# Single prepositional/article prefix letters that may legitimately attach to a
# Hebrew word (ב/ל/מ/כ/ה), optionally preceded by ו (and) or ש (that).
_HEBREW_PREFIX_LETTERS = set("בלמכה")
_HEBREW_CONJ_LETTERS = set("וש")


def _is_hebrew_word_occurrence(text: str, idx: int, needle: str) -> bool:
    """True when ``needle`` at ``idx`` is a standalone Hebrew word, allowing
    only a legitimate prepositional prefix chain ([ו|ש] [ב|ל|מ|כ|ה]?).

    Blocks substring hits inside larger words: "זכו" inside "לזכות" is blocked
    by the trailing letter; "גמר" inside "נגמר" is blocked by the illegal
    prefix; "גמר" inside "לגמרי" is blocked by the trailing letter; "בגמר" and
    "ובגמר" are accepted.
    """
    end = idx + len(needle)
    if end < len(text) and text[end] in _HEBREW_LETTERS:
        return False
    # Walk back over an allowed prefix chain.
    i = idx
    if i > 0 and text[i - 1] in _HEBREW_PREFIX_LETTERS:
        i -= 1
    if i > 0 and text[i - 1] in _HEBREW_CONJ_LETTERS:
        i -= 1
    return i == 0 or text[i - 1] not in _HEBREW_LETTERS


def _find_hebrew_word(text: str, needle: str) -> bool:
    start = 0
    while True:
        idx = text.find(needle, start)
        if idx == -1:
            return False
        if _is_hebrew_word_occurrence(text, idx, needle):
            return True
        start = idx + 1


def _contains(text: str, pattern: Pattern) -> bool:
    if pattern.regex:
        return bool(re.search(pattern.value, text))
    if pattern.word:
        return bool(re.search(r"\b" + re.escape(pattern.value) + r"\b", text))
    if pattern.hword:
        return _find_hebrew_word(text, pattern.value)
    return pattern.value in text


def _has_any(text: str, patterns: tuple[Pattern, ...]) -> bool:
    return any(_contains(text, pattern) for pattern in patterns)


def _matches_required_groups(text: str, groups: tuple[tuple[Pattern, ...], ...]) -> bool:
    return all(_has_any(text, group) for group in groups)


_DEATH_ACCIDENT = (
    phrase("נהרג"), phrase("נפטר"), phrase("תאונה קטלנית"),
)

_NEGOTIATION = (
    phrase('במו"מ'), phrase('מו"מ'), phrase("במו״מ"), phrase("מו״מ"),
    phrase("במשא ומתן"), phrase("מגעים"), phrase("שיחות"),
    phrase("מתקרב"), phrase("מתקרבת"), phrase("סיכם"), phrase("סיכמה"),
    phrase("על סף חתימה"), phrase("על סף סיכום"),  # on the verge of agreement (#60)
    # Anticipated completion is not completion (#138): "expected to add/join" is a deal
    # in progress. Doubles as a signing BLOCKER (signing lists _NEGOTIATION as blockers),
    # so a secondary clause's completed-transaction keyword cannot promote the article.
    phrase("צפוי לצרף"), phrase("צפויה לצרף"),
    phrase("צפוי להצטרף"), phrase("צפויה להצטרף"),
    phrase("negotiations"), phrase("negotiation"),
    phrase("in talks"), phrase("advanced talks"), word("talks"),
)

_CANDIDATE = (
    phrase("מועמד"), phrase("מועמדת"), phrase("בודקת"), phrase("בודק"),
    phrase("על הכוונת"), phrase("עוקבת"), phrase("עוקב"),
    phrase("מעוניינת"), phrase("מעוניין"),
    phrase("עשוי להגיע"), phrase("עשויה להגיע"),
    phrase("המטרות הבאות"), phrase("המטרה הבאה"),
    phrase("monitoring"), phrase("candidate"), phrase("interested in"),
    phrase("wants"), phrase("want"), phrase("dreams of"), phrase("dreaming of"),
    word("target"),
)

_SIGNING_COMPLETE = (
    phrase("חתם"), phrase("חתמה"), phrase("חתמו"), phrase("החתים"),
    phrase("חתימה"), phrase("הצטרף"), phrase("הצטרפה"),
    phrase("לעונה נוספת"), phrase("מונה למאמן"), phrase("מונתה למאמן"),
    phrase("מונתה למאמנת"), phrase("מונה למאמנת"), phrase("מינוי"),
    phrase("הארכת חוזה"), phrase("האריך חוזה"), phrase("האריכה חוזה"),
    phrase("חוזה חדש"), phrase("signed"), phrase("signing"), word("signs"), word("sign"),
)

# A company, broadcaster or sponsor "signing a deal" is not a person's signing (#413). Only the
# unambiguous shape counts: a corporate noun in the same clause, shortly before "חתמה/חתמו על
# (ה)הסכם". A person's "חתם על הסכם" (and every "חוזה" wording) is untouched. Corpus (4281 rows):
# the pattern "חתם/חתמה/חתמו על הסכם" occurs once, the ynet Netflix story.
_CORPORATE_DEAL = (
    regex(
        r"(?<![א-ת])[הו]?(?:ענקית|חברת|חברה|רשת|ערוץ|תאגיד|נטפליקס|אמזון|ספונסר|חסות|"
        r"הימורים|סטרימינג)(?![א-ת])[^.|:;!?]{0,30}(?<![א-ת])חתמ(?:ה|ו)\s+על\s+ה?הסכם"
    ),
)

# An agreement the CLUB signed ("ההסכם התמוה שעליו חתמה מכבי", #618) is not a person's
# signing: the relative clause "(ה)הסכם ... שעליו חתמה/חתמו" names the agreement as what
# was signed. A player's "חתם על הסכם" (masculine, no relative clause) is untouched.
_CLUB_AGREEMENT = (
    regex(r"(?<![א-ת])ה?הסכם(?![א-ת])[^.|:;!?]{0,25}(?<![א-ת])ש?עליו\s+חתמ(?:ה|ו)(?![א-ת])"),
)

_RELEASE_COMPLETE = (
    phrase("שוחרר"), phrase("שוחררה"), phrase("שוחררו"),
    phrase("שחררה את"), phrase("שחרר את"),
    # DEPARTURE forms. Only the FEMININE "נפרדה מ" was here (issue #113) — so
    # "ים מדר נפרד מהפועל ת\"א" (masculine) slipped past the signing blocker, and a
    # farewell article inherited event_type=signing from a subtitle that merely mentioned
    # the already-completed transfer ("אחרי שחתם במכבי ת\"א"). A second source, whose
    # subtitle lacked "חתם", classified the same story as news — a cross-source fact
    # disagreement that made the pair unclusterable. A departure is not a signing.
    phrase("נפרדה מ"), phrase("נפרד מ"), phrase("נפרדו מ"),
    # hword, not the contiguous phrase "פרידה מ" (#138): the construct/definite forms —
    # "מילות הפרידה של ים מדר מהפועל", "פוסט פרידה" — carry the same departure fact
    # without the preposition attached. hword still rejects substrings of larger words.
    phrase("עוזב את"), phrase("עוזבת את"), hword("פרידה"),
    phrase("released"), phrase("waived"), phrase("cut by"), phrase("roster cuts"),
)

# A home-venue move written as a move (#242). "המעבר של" alone is a person's transfer in
# 5 of its 6 corpus rows ("המעבר של קאדין קרינגטון להפועל"), so it counts only with a club
# family name as its subject. Hosting is the infinitive "לארח" with a venue object; a
# normal home game is "תארח" and is not matched. Kept apart from the #229 vocabulary
# because these phrases are routine BACKGROUND in subtitles while a club plays abroad
# ("הצהובים, שבחרו לארח את משחקי היורוליג בלימסול, ..."): see governance_step_context().
_HOME_VENUE_MOVE = (
    regex(r'(?<![א-ת])המעבר של (?:מכבי|הפועל|בית["״]ר|עירוני)(?![א-ת])'),
    phrase("לארח את משחקי"),
    regex(r"(?<![א-ת])לארח ב(?:אולם|היכל)"),
)

_CLUB_GOVERNANCE_229 = (
    # ownership / control
    # "אחוז(ים) מהבעלות", not bare "מהבעלות": "חלק מהבעלות על המונדיאל" is FIFA.
    phrase("אחוז מהבעלות"), phrase("אחוזים מהבעלות"), phrase("בעלי המניות"), phrase("בעל המניות"), phrase("מניות המועדון"),
    phrase("מאבק השליטה"), phrase("מאבקי השליטה"), phrase("השליטה במועדון"),
    phrase("הבעלים הבא"), phrase("בעלים חדש"),
    # legal
    phrase("סעד זמני"), phrase("בוררות"), phrase("הבורר"), phrase("צו מניעה"),
    # home venue / league membership
    phrase("המגרש הביתי"), phrase("משחקי הבית"), phrase("להחזיר את משחקי"),
    phrase("יחזרו לישראל"), phrase("יחזרו ארצה"),
    phrase('מנכ"ל היורוליג'), phrase('יו"ר היורוליג'), phrase("נציגי היורוליג"),
    phrase("ownership"), phrase("controlling stake"), phrase("arbitration"),
)

_CLUB_GOVERNANCE = _CLUB_GOVERNANCE_229 + _HOME_VENUE_MOVE


def governance_step_context(title: str, subtitle: str) -> bool:
    """May a concrete step in the TITLE count as a club-governance step? (#242 review)

    The push gate reads its step verb in the title, while the event may be proven by the
    subtitle alone. A #242 home-venue phrase that appears only in the subtitle is
    background, so it never makes an unrelated title decision ("אודקה החליט: סורקין
    יפתח") a governance step. The #229 vocabulary keeps its subtitle path unchanged
    (follow-up issue: an owner decision, because narrowing it costs the Recanati push).
    """
    title, subtitle = (title or "").lower(), (subtitle or "").lower()
    return _has_any(title, _CLUB_GOVERNANCE) or _has_any(subtitle, _CLUB_GOVERNANCE_229)

_RELEASE_BLOCKERS = (
    phrase("לא שוחרר"), phrase("לא שוחררה"), phrase("לא שוחררו"),
    phrase("בית החולים"), phrase("hospital"), phrase("released from hospital"),
)

# ── title_win assertion semantics (issue #60) ────────────────────────────────
# A championship WORD is not championship EVIDENCE. title_win is accepted only
# for (a) a champion-noun ASSERTION (the noun used as a predicate, not as an
# epithet for the reigning champion), (b) a trophy-lift verb, or (c) a
# win-verb + championship-object compound at Hebrew word boundaries.

# Trophy-lift verbs — an actual crowning moment; sufficient alone.
# ── Trophy evidence (#125) ────────────────────────────────────────────────────
# Split into two, because they are NOT the same strength of evidence.
#
# CROWNING stands alone — but only as a COMPOUND of a crowning verb AND a champion noun.
#
# The verb alone is not enough: "הוכתר כמלך הסלים" (crowned scoring king) is not a title. And
# a fixed phrase list is not enough either: the old list held only the ABSOLUTE forms
# ("הוכתרה כאלופה"), so the CONSTRUCT form — "הוכתרה כאלופת יורוליג", crowned champion-OF the
# EuroLeague, a completely ordinary way to report a real title — matched nothing and was
# silently missed. Verb × noun covers every inflection.
_TITLE_WIN_CROWNING_VERB = (
    phrase("הוכתר"), phrase("הוכתרה"), phrase("הוכתרו"),
    phrase("crowned"),
)

# LIFTING is ambiguous ON ITS OWN and must NOT stand alone (#125). "הניף" simply means
# "lifted" — and in the real feed the CROWD lifted the PLAYERS at an opening training
# session ("הקהל … והניף את השחקנים"), which was classified as a title win. A lift is
# title evidence only when what is lifted is a TROPHY.
_TITLE_WIN_LIFT_VERB = (
    phrase("הניפה"), phrase("הניף"), phrase("lifted"), phrase("lifts"),
)
_TITLE_WIN_TROPHY_OBJECT = (
    hword("גביע"), phrase("הגביע"), phrase("בגביע"),
    hword("תואר"), phrase("התואר"), phrase("בתואר"),
    word("trophy"), word("cup"), word("title"),
)
_TITLE_WIN_VERB = (
    hword("זוכה"), hword("זכה"), hword("זכתה"), hword("זכו"),
    word("won"), word("wins"), word("win"), phrase("clinched"), phrase("clinches"),
)
_TITLE_WIN_OBJECT = (
    phrase("בגביע"), phrase("הגביע"), hword("גביע"),
    phrase("בתואר"), hword("תואר"), phrase("באליפות"),
    word("title"), word("trophy"), phrase("championship"),
)
# Medal-placement blockers (#63 product decision): winning silver/bronze at a
# championship is an achievement, not a title win. Gold is deliberately NOT
# blocked — gold at a championship IS winning it. Class rule, not an
# article-specific patch: "זכתה במדליית הארד באליפות" must not validate while
# "זכתה במדליית הזהב באליפות" / "זכתה באליפות" still do.
_MEDAL_PLACEMENT = (
    phrase("מדליית ארד"), phrase("מדליית הארד"), phrase("מדלית ארד"),
    phrase("מדליית כסף"), phrase("מדליית הכסף"), phrase("מדלית כסף"),
    phrase("bronze medal"), phrase("silver medal"),
)

# ASPIRATION blockers (#125). A title that someone HOPES to win is not a title won.
# The Hebrew infinitive is the trap: "להניף" (TO lift) contains "הניף" (lifted) as a
# substring, so "מגיע לאחי הארי קיין להניף את גביע העולם" — *deserves* to lift the World
# Cup, having won nothing — validated as an actual title win. An infinitive or a wish can
# never be a completed event. Class rule, not a headline patch.
_TITLE_WIN_ASPIRATION = (
    phrase("להניף"),            # infinitive: "to lift"
    phrase("מגיע ל"),           # "deserves to…"
    phrase("ראוי ל"),           # "worthy of…"
    phrase("מחכה לראות"),       # "waiting to see…"
    phrase("חולם על"), phrase("חולמת על"),
    phrase("שואף ל"), phrase("שואפת ל"),
    phrase("יכול לזכות"), phrase("יכולה לזכות"),
    phrase("deserves to"), phrase("hopes to"), phrase("aiming to"),
    phrase("dreams of"), phrase("dreaming of"),
)

# NEGATION / CANCELLATION blockers (#125). A cancelled deal is not a title win — and the
# real feed classified "עסקת ענאן חלאילי לאינטר מבוטלת" (the transfer is CANCELLED) as one,
# because a champion epithet elsewhere in the subtitle supplied the "assertion".
_TITLE_WIN_NEGATION = (
    phrase("מבוטלת"), phrase("מבוטל"), phrase("בוטלה"), phrase("בוטל"),
    phrase("נכשלה"), phrase("נכשל"),
    phrase("לא זכה"), phrase("לא זכתה"), phrase("לא יזכה"), phrase("לא תזכה"),
    phrase("cancelled"), phrase("canceled"), phrase("called off"),
    phrase("failed to win"),
)

_TITLE_WIN_BLOCKERS = (
    _DEATH_ACCIDENT + _CANDIDATE + _MEDAL_PLACEMENT
    + _TITLE_WIN_ASPIRATION + _TITLE_WIN_NEGATION
    + (
        phrase("wants the title"), phrase("want the title"),
        phrase("dreams of a title"), phrase("dreaming of a title"),
        phrase("title candidate"), phrase("title contender"),
    )
)

# Hebrew champion nouns considered for the assertion analysis.
_CHAMPION_NOUNS_HE = ("אלוף", "אלופה", "אלופת", "אלופות")
_CHAMPION_NOUNS_EN = ("champion", "champions")

# Words that mark the champion noun as an OBJECT/reference (epithet), not a
# predicate assertion: "את אלופת העולם" (the object marker), "של האלופה", …
_CHAMPION_EPITHET_PRECEDERS_HE = frozenset({
    "את", "של", "על", "עם", "מול", "נגד", "אצל", "לקראת", "בפני", "כמו",
    "אחרי", "לפני",
    # ROLE NOUNS (#125). A champion noun that describes a PERSON'S ROLE at a club is an
    # epithet about a THIRD PARTY, never an assertion that anyone just won:
    # "נשיא אלופת איטליה" = "the president OF the champions of Italy". The real feed
    # classified a CANCELLED transfer as a title win on exactly this construction.
    "נשיא", "מאמן", "מאמנת", "בעלי", "בעל", "מנכ\"ל", "מנהל", "סוכן",
    "כוכב", "כוכבת", "שחקן", "שחקנית", "קפטן", "אוהדי", "אוהד",
    # #403. A future or past copula is a forecast or a memory ("בוסטון תהיה אלופה"), not a title
    # won now; "לשעבר" in front is a former champion.
    "לשעבר",
    "להיות", "אהיה", "נהיה", "תהיה", "יהיה", "יהיו", "הייתה", "היתה", "היה", "היו",
})
_CHAMPION_EPITHET_PRECEDERS_EN = frozenset({
    "the", "of", "against", "vs", "with", "former", "defending", "reigning",
})

# Competition NAMES that contain champion vocabulary. Their spans are masked
# before the assertion analysis — a competition's name is never title_win
# evidence. Registered competitions come from the shared keyword table
# (imported below); this tuple adds real competition names not (yet) in the
# registry. It is a list of NAMES, not per-headline patches.
_UNREGISTERED_CHAMPION_TERM_COMPETITIONS = (
    "אלוף האלופים",   # Israeli Super Cup ("Champion of Champions")
    "מגן האלופים",    # Community Shield style naming
    "גביע האלופות",   # historical European Champions Cup naming
)


def _champion_term_competition_names() -> tuple[str, ...]:
    """All known competition-name phrases containing a champion noun."""
    try:  # deferred import — competition keywords live with the facts stage
        from app.classification.facts import _COMPETITION_KEYWORDS
        from app.classification.sport_guards import SHARED_CHAMPIONS_LEAGUE_NAMES
        # The shared Champions League name (#407) is in no competition's keyword list:
        # it maps to comp:ucl or comp:bcl per article. It is a competition name all the same.
        registered = tuple(
            kw
            for kws in (*_COMPETITION_KEYWORDS.values(), SHARED_CHAMPIONS_LEAGUE_NAMES)
            for kw in kws
            if any(noun in kw for noun in _CHAMPION_NOUNS_HE + _CHAMPION_NOUNS_EN)
        )
    except ImportError:  # pragma: no cover — circular-import safety
        registered = ()
    return registered + _UNREGISTERED_CHAMPION_TERM_COMPETITIONS


def _mask_competition_names(text: str) -> str:
    """Blank out competition-name spans so their vocabulary cannot become
    event evidence ("ליגת האלופות", "אלוף האלופים")."""
    for name in _champion_term_competition_names():
        idx = text.find(name)
        while idx != -1:
            text = text[:idx] + (" " * len(name)) + text[idx + len(name):]
            idx = text.find(name, idx + 1)
    return text


def _preceding_word(text: str, idx: int) -> str:
    """The whitespace-delimited token immediately before position ``idx``."""
    left = text[:idx].rstrip()
    if not left:
        return ""
    return left.split()[-1].lstrip(_QUOTE)  # '"נהיה אלופת ...' is the word "נהיה"


# ── Champion noun with no subject in front (#403) ────────────────────────────
# A predicate assertion has a SUBJECT in front of the noun: "ספרד אלופה", "כפיר נוב אלוף אירופה",
# "קימי אנטונלי - אלוף העולם". With nothing in front of it, the noun IS the subject, an epithet
# for someone the story is about: "אלוף העולם פנה לטראמפ", "אלופת ה-NBA מתלוננת: ...".
# The rule: such a noun asserts only when its NOUN PHRASE ends the clause, or a copula or a named
# club follows it: "אלופה! ...", "אלופת ליגת ווינר סל: מכבי", "אלופת היורוליג היא מכבי",
# "אלופת היורוליג מכבי תל אביב". The noun phrase is the noun, what it is champion OF (one word or
# competition name, so any other word is a predicate) and a qualifier ("בפעם השלישית", "החדשה", a
# year). No word counts. A registered club alone after a colon names the winner whatever stands
# before the colon: "אלופת היורוליג הגדולה: מכבי תל אביב". So "אלופת ה-NBA נחתה בישראל: מכבי תל אביב"
# asserts, as it did before #403. A quote is speech: 'אלופת ישראל: "הפסדנו"'.
_CLAUSE_BREAK = re.compile(r"[:;!?|\n]|(?<![.\s]\S)\.(?=\s|$)")  # the dots of "ת.א." end nothing
_WORD = r"[^\s:;.!?|,]+"
_CONSTRUCT_NOUNS = frozenset({"אלוף", "אלופת", "אלופות"})  # "אלופה" takes no complement
_COMPLEMENT = re.compile(rf"\s+(?:(?:ליגת|ליגה|הליגה|גביע)\s+)?{_WORD}(?:\s+\d+(?![^\s:;.!?|,]))?")
_QUALIFIERS = re.compile(
    rf"(?:\s+(?:(?:בפעם|לפעם|לעונה|בעונה|לעונת|לשנה|בשנה)\s+{_WORD}(?:\s+ב{_WORD})?"
    r"|החדשה|החדש|הטרייה|הטרי|(?:בת|בן)\s+\d+"
    r"|בכדורסל|בכדורגל|בטניס|לנוער|לנשים|לגברים|\d{4}(?:/\d{2,4})?))*"
)
_QUOTE = "\"'״”“׳"
_PHRASE_CLOSED = re.compile(r"\s*(?:$|[:!|\n;.?])|\s[-–—]\s|\s+(?:היא|הוא|הם|הן)(?![א-ת])")
_SPEECH_FOLLOWS = re.compile(rf"(?:\s*:|\s[-–—])\s*[{_QUOTE}]")
_FORMER = re.compile(r"\s+לשעבר(?![א-ת])")
_FORMER_BEFORE_NOUN_EN = re.compile(r"\b(?:former|ex)\b(?:\s+\S+){0,2}\s*$")


def _clause_start(text: str, pos: int) -> int:
    start = 0
    for match in _CLAUSE_BREAK.finditer(text, 0, pos):
        start = match.end()
    return start


@lru_cache(maxsize=1)
def _competition_name_pattern() -> re.Pattern:
    # Deferred like _champion_term_competition_names: the keywords live with the facts stage.
    from app.classification.facts import _COMPETITION_KEYWORDS
    from app.classification.sport_guards import SHARED_CHAMPIONS_LEAGUE_NAMES

    names = {
        kw for kws in (*_COMPETITION_KEYWORDS.values(), SHARED_CHAMPIONS_LEAGUE_NAMES) for kw in kws
    }
    return re.compile("|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)))


def _after_noun_phrase(text: str, start: int, end: int) -> str:
    """What follows the noun phrase of the champion noun at ``start:end`` (see above)."""
    rest = _competition_name_pattern().sub("§", text[end:])  # a name is one word, however long
    if text[start:end] in _CONSTRUCT_NOUNS and not _FORMER.match(rest):
        rest = rest[m.end():] if (m := _COMPLEMENT.match(rest)) else rest
    return rest[_QUALIFIERS.match(rest).end():]


def _noun_phrase_asserts(text: str, start: int, end: int) -> bool:
    """The noun at ``start:end`` opens its clause: is it an inverted assertion (see above)?"""
    rest = _after_noun_phrase(text, start, end)
    if _SPEECH_FOLLOWS.match(rest):
        return False
    if _PHRASE_CLOSED.match(rest):
        return True
    clauses = _CLAUSE_BREAK.split(rest, maxsplit=2)
    colon_next = rest[len(clauses[0]):].startswith(":")
    return is_team_name(clauses[0]) or (colon_next and is_team_name(clauses[1]))


def _is_subjectless_epithet(text: str, start: int, end: int) -> bool:
    """The champion noun at ``start:end`` opens its clause and is not an inverted assertion."""
    if text[_clause_start(text, start):start].strip(" \t\"'״”“׳-–—,"):
        return False
    return not _noun_phrase_asserts(text, start, end)


def _has_champion_noun(text: str) -> bool:
    """A champion noun appears at all (any inflection), competition names masked out.

    Deliberately weaker than `_has_champion_assertion`: this is the OBJECT half of a
    crowning compound ("הוכתרה כאלופת …"), where the verb already supplies the assertion.
    """
    masked = _mask_competition_names(text)
    if any(noun in masked for noun in _CHAMPION_NOUNS_HE):
        return True
    return any(re.search(r"\b" + noun + r"\b", masked) for noun in _CHAMPION_NOUNS_EN)


def _bare_champion_nouns(masked: str):
    """Spans of champion nouns that could be predicates by their form alone: a whole bare word,
    with no reference marker (a prefix letter, an object marker, a role noun) in front of it."""
    for noun in _CHAMPION_NOUNS_HE:
        start = 0
        while True:
            idx = masked.find(noun, start)
            if idx == -1:
                break
            start = idx + 1
            end = idx + len(noun)
            # Whole bare word: no attached Hebrew letter on either side —
            # any prefix (ה/ל/ב/מ/כ/ו/ש) marks a reference, not an assertion.
            if idx > 0 and masked[idx - 1] in _HEBREW_LETTERS:
                continue
            if end < len(masked) and masked[end] in _HEBREW_LETTERS:
                continue
            if _preceding_word(masked, idx) in _CHAMPION_EPITHET_PRECEDERS_HE:
                continue
            yield idx, end
    for noun in _CHAMPION_NOUNS_EN:
        for m in re.finditer(r"\b" + noun + r"\b", masked):
            if _preceding_word(masked, m.start()) in _CHAMPION_EPITHET_PRECEDERS_EN:
                continue
            yield m.start(), m.end()


def _has_champion_assertion(text: str) -> bool:
    """True when a champion noun is used as a bare predicate assertion.

    Valid:   "ניו יורק אלופת ה-NBA"  (X [is] champion of Y — a title win)
    Invalid: "האלופה חזרה מהאימון"    (definite article → reigning-champion epithet)
             "מתקרב לאלופת איטליה"    (prepositional prefix → epithet)
             "מנסים להכתים את אלופת העולם" (object marker → epithet)
             "אלוף העולם פנה לטראמפ"  (no subject in front → the noun IS the subject, #403)
             "אלוף העולם לשעבר עבר מהפך" (a former champion, #403)
    """
    masked = _mask_competition_names(text)
    for start, end in _bare_champion_nouns(masked):
        if _FORMER.match(_after_noun_phrase(masked, start, end)):
            continue
        if _FORMER_BEFORE_NOUN_EN.search(masked[:start]):
            continue
        if _is_subjectless_epithet(masked, start, end):
            continue
        return True
    return False


# ── Words that report no win (#403) ──────────────────────────────────────────
# A FORECAST is a frame that opens the claim, and cancels what it introduces: "המומחים צופים: בוסטון
# אלופה". A forecast word that opens nothing frames nothing, so "מכבי אלופת היורוליג, התחזיות התבדו"
# and "התחזית התבדתה: מכבי אלופת היורוליג" keep their title. "צופים" is mostly a crowd ("מול אלפי
# צופים:"), so it counts only with a pundit in front or "כי" after it.
_FORECAST = re.compile(
    r"(?<![א-ת])נחרצים\s*:"
    r"|(?<![א-ת])(?:הפרשנים|המומחים|האנליסטים|הפרשן|המומחה|האנליסט)\s+צופ(?:ים|ה)\s*:"
    r"|(?<![א-ת])צופ(?:ים|ה|ות)\s+כי(?![א-ת])"
    r"|(?<![א-ת])(?:מנבאים|מנבא|מהמרים על|מהמר על|מהמרת על|ההימור שלנו|ההימור שלי)(?![א-ת])"
    r"|(?:^|(?<=[:;!?|\n]))\s*(?:"
    r"[בלמ]?ה?(?:סקר(?:\s+ה\S+)?|תחזית|תחזיות)(?:\s+של\s+\S+)?|survey|poll|predictions?"
    r")\s*:"
    r"|\bpredicts\b"
)
# A counterfactual, the winner as an object, a lift that will not happen: their own clause only.
_NO_WIN_CLAUSE = re.compile(
    r"[^:;!?|\n]*(?:"
    r"(?<![א-ת])(?:(?:הייתה|היתה|היה)\s+זוכה|היו\s+זוכים)(?![א-ת])"
    r"|את הזוכה|לא תניף|לא יניף|\bwould have won\b"
    r")[^:;!?|\n]*"
)


def _reported_part(text: str) -> str:
    """``text`` without the clauses that report no win."""
    forecast = _FORECAST.search(text)
    if forecast:
        text = text[:forecast.start()]
    return _NO_WIN_CLAUSE.sub(" ", text)


# ── Grand Slam win evidence (#133) ────────────────────────────────────────────
# The slam rule originally accepted only win VERBS (זכה/זכתה/זוכה) plus the
# ENGLISH "champion". The Hebrew champion NOUN was missing on the slam side while
# title_win already recognised it — so "יאניק סינר אלוף ווימבלדון", the clearest
# possible Grand Slam headline, was claimed by title_win and never reached a
# tennis preference keyed on grand_slam_winner. The gap was a Hebrew/English
# vocabulary asymmetry, not a missing headline.
#
# The champion noun is read through the SAME assertion/epithet analysis title_win
# uses (`_has_champion_assertion`), so a reigning-champion epithet — "מול אלופת
# ווימבלדון", "מאמן אלופת אוסטרליה" — still does not assert that anyone just won.
_GRAND_SLAM_CONTEXT = (
    phrase("grand slam"), phrase("גראנד סלאם"),
    phrase("roland garros"), phrase("רולאן גארוס"), phrase("french open"),
    phrase("wimbledon"), phrase("וימבלדון"),
    phrase("us open"), phrase('ארה"ב הפתוחה'), phrase('ארה״ב הפתוחה'),  # #225
    phrase("australian open"), phrase("אליפות אוסטרליה"),
)
_GRAND_SLAM_WIN_VERB = (
    phrase("winner"), phrase("wins"), phrase("won"), phrase("champion"),
    phrase("זוכה"), phrase("זכה"), phrase("זכתה"),
)
# Being knocked out of a slam is the OPPOSITE of winning it — and a beaten
# defending champion is the single commonest way a champion noun appears beside a
# slam name ("אלופת ווימבלדון הודחה בסיבוב הראשון"). Without this, extending the
# rule to the champion noun would promote eliminations into wins, which is the
# exact false positive #133 forbids. Early-round vocabulary blocks the slam win
# outright so `early_round_result` — proposed later — can claim the article.
_GRAND_SLAM_ELIMINATION = (
    phrase("סיבוב ראשון"), phrase("סיבוב שני"), phrase("סיבוב שלישי"),
    phrase("first round"), phrase("second round"), phrase("third round"),
    phrase("round of 16"), phrase("round of 32"),
    phrase("הודח"),  # covers הודחה / הודחו
    phrase("knocked out"), phrase("eliminated"), phrase("crashes out"),
)
# A slam win inherits every title_win blocker: an aspired, negated, cancelled,
# candidate, medal-placement or death-context "win" is no more a Grand Slam than
# it is a domestic title.
_GRAND_SLAM_BLOCKERS = _TITLE_WIN_BLOCKERS + _GRAND_SLAM_ELIMINATION


def _has_grand_slam_win_evidence(text: str) -> bool:
    """Slam context plus an actual assertion that someone WON it."""
    if _has_any(text, _GRAND_SLAM_BLOCKERS):
        return False
    text = _reported_part(text)
    if not _has_any(text, _GRAND_SLAM_CONTEXT):
        return False
    if _has_any(text, _GRAND_SLAM_WIN_VERB):
        return True
    return _has_champion_assertion(text)


# A clause that ASKS is not a report (#403): "זו אלופת העולם שאתם רוצים לראות?", "מי תהיה האלופה?".
# The asking clause starts after a comma, a spaced dash or a joined question word ("מכבי אלופת
# היורוליג, ומה עכשיו?" asserts first and asks next), unless "האם" or "מי" opens the sentence ("מי
# אלופת העולם, ספרד או צרפת?").
_QUESTION_CLAUSE = re.compile(
    r"(?<![א-ת])(?:האם|מי)\s[^:;.!?|\n]*\?"
    r"|(?:(?!\s[-–—]\s|\sו(?:מה|מי|איך|למה|מתי)\s)[^:;.!?|\n,])*\?"
)


def _has_title_win_evidence(text: str) -> bool:
    """The full title_win evidence contract: CROWNING or LIFT+TROPHY or ASSERTION or compound.

    Every branch requires the subject to have ACTUALLY WON. A trophy noun alone is not
    evidence, and neither is a lift (#125), a forecast, a counterfactual, an epithet for the
    story's subject or a question (#403). An individual award ("זכה בתואר המצטיין") still counts:
    whether it should is an open owner question on #403.
    """
    if _has_any(text, _TITLE_WIN_BLOCKERS):
        return False
    text = _QUESTION_CLAUSE.sub(" ", _reported_part(text))
    # Crowned AS A CHAMPION — any inflection, absolute or construct.
    if _has_any(text, _TITLE_WIN_CROWNING_VERB) and _has_champion_noun(text):
        return True
    # Ambiguous alone: a lift is title evidence only when a TROPHY is what got lifted.
    # "והניף את השחקנים" (the crowd lifted the players) is not a title win.
    if _has_any(text, _TITLE_WIN_LIFT_VERB) and _has_any(text, _TITLE_WIN_TROPHY_OBJECT):
        return True
    if _has_champion_assertion(text):
        return True
    masked = _mask_competition_names(text)
    return _has_any(masked, _TITLE_WIN_VERB) and _has_any(masked, _TITLE_WIN_OBJECT)


def reads_as_champion_epithet(text: str) -> bool:
    """A champion noun stands bare in ``text``, and ``text`` still reports no title (#403).

    Such a story is about someone who IS or WAS a champion, so it ends at `news`: its win words
    ("ניצחונו הראשון כאלוף העולם") describe the champion, not a game to report as `match_result`.
    """
    return (
        next(_bare_champion_nouns(_mask_competition_names(text)), None) is not None
        and not _has_title_win_evidence(text)
    )


# finals_result requires BOTH a finals context AND a result signal (issue #60):
# a knockout-stage preview or feature mentioning "גמר" is not a finals result.
_FINALS_CONTEXT = (
    hword("גמר"), phrase("finals"), word("final"), phrase("championship game"),
    phrase("championship series"),
)

# A quarter-/semi-final is not a final (#230). `hword("גמר")` accepts the "ה" prefix, so
# "לעלות לרבע הגמר" satisfied the finals context and every Winner Cup group-stage story
# became finals_result (6 corpus rows, all of them). The rounds are MASKED before the
# context check rather than blocked: "ניצחה בחצי הגמר ותפגוש את מכבי בגמר" still names
# a real final elsewhere in the text.
_SUBFINAL_ROUND = re.compile(
    r"(?:רבע|חצי|שמינית)[\s\-־]+ה?גמר|(?:quarter|semi)[\s\-]?finals?"
)


def _mask_subfinal_rounds(text: str) -> str:
    return _SUBFINAL_ROUND.sub(" ", text)
# "גבר/גברה/גברו על" — prevailed over (#225). Anchored on "על" (optionally after the
# score: "גברה 78:80 על מקסימה רומא") because the bare forms collide: "גברים" (men),
# "הגברה" (amplification), "עליה גברה רק בשנה שעברה" (a past meeting). On the corpus
# the anchored form hit 26 rows, every one a result. "התגבר על" is deliberately NOT
# included: it is just as often "התגברה על פציעה" (overcame an injury).
PREVAILED_OVER_PATTERN = (
    r"(?<![א-ת])[וש]?גבר(?:ה|ו)?\s+(?:\d{1,3}\s?[:\-]\s?\d{1,3}\s+)?על(?![א-ת])"
)

# "נכנע/נכנעה/נכנעו ל-Y" — succumbed to Y. Anchored on the "ל" prefix of the opponent
# (optionally after the score: "נכנעה 86:75 לחובנטוד"), like "גבר על" above. On the corpus
# (2026-11-18) every TITLE with it was a game result, about 20 rows across basketball,
# football, handball and volleyball, and many were stored as `news`; the real case was
# "כמה חבל: מכבי נכנעה לאולימפיאקוס". The non-game senses are excluded: negated or hedged
# ("לא נכנע", "כמעט נכנעה") and giving in to pressure/demands/injury.
SUCCUMBED_TO_PATTERN = (
    r"(?<![א-ת])(?<!לא )(?<!כמעט )[וש]?נכנע(?:ה|ו)?\s+(?:\d{1,3}\s?[:\-]\s?\d{1,3}\s+)?"
    r"ל(?!(?:לחץ|לחצי|דרישות|דרישת|תכתיב|פציע|מחלה|גורל))(?=[א-ת\-\d'])"
)

_RESULT_VERB = (
    # "לניצחונות" (to wins: "תרומה לניצחונות", "הדרך לניצחונות") is about winning in general,
    # not a result (2026-12-13: it made a ranking piece a match_result). Every other form,
    # the singular "הובילו לניצחון" included, still counts.
    regex(r"(?<!ל)ניצח|ל(?=ניצח(?!ונות))ניצח"),
    regex(PREVAILED_OVER_PATTERN),
    regex(SUCCUMBED_TO_PATTERN),
    phrase("הפסיד"), phrase("הפסידה"), phrase("הפסידו"),
    phrase("הביס"), phrase("הביסה"),   # routed/crushed — a genuine result verb (#60)
    phrase("תוצאה"), phrase("beats"), phrase("beat"), phrase("defeats"),
    phrase("defeat"), word("won"), phrase("loses"), phrase("lost"), phrase("victory"),
)
_RESULT_SIGNAL = _RESULT_VERB + (
    phrase("ניצחון"), phrase("הפסד"),
    phrase("מנצח"),      # present-tense win forms (מנצח/מנצחת/מנצחים)
    regex(r"\d+[:-]\d+"),  # an explicit score ("2:2", "4-1") is a result signal
)
# A TITLE that reports a game's outcome (2026-12-13, clustering's same-game rule): a result
# verb, a win/loss noun or a scoreline, plus the elimination/stoppage verbs headlines use.
_TITLE_RESULT_EXTRA = (
    phrase("הודחה"), phrase("הודחו"), phrase("הודח"), phrase("נעצרה"), phrase("נעצרו"),
    phrase("נוצחה"), phrase("נוצחו"), phrase("תבוסה"), phrase("תבוסת"), phrase("גברה"),
    phrase("גברו"), phrase("גבר"),
)


# A quotation in a headline: an opening mark at the start or after a space/colon, a closing mark
# before a space, punctuation or the end. Gershayim inside a word (ת"א, ב"ש) never open one.
_HEADLINE_QUOTE = re.compile(r'(?:^|(?<=[\s:]))["״“”][^"״“”]*["״“”](?=[\s,.:;!?\-]|$)')
# "למרות ההפסד / הניצחון" (despite the loss) is background to a reaction, not a report.
_CONCESSIVE_RESULT = re.compile(r"למרות\s+ה(?:הפסד|ניצחון|תבוסה)\S*")


def title_reports_result(title: str) -> bool:
    """True when a headline reports a game's outcome (not a reaction, quote or preview).

    Result words inside a quotation ("נהנו להביס את דני אבדיה") or in a concessive clause
    ("למרות ההפסד, בפורטלנד מחמיאים") do not count: those headlines react to the game.
    """
    text = _CONCESSIVE_RESULT.sub(" ", _HEADLINE_QUOTE.sub(" ", (title or "").lower()))
    return _has_any(text, _RESULT_SIGNAL + _TITLE_RESULT_EXTRA)


_SCORE_OR_RESULT_CONTEXT = (
    phrase("תוצאה"), phrase("ניצחון"), phrase("הפסד"), phrase("result"),
    phrase("score"), phrase("victory"),
)

# A LIVE SCORELINE IS A RESULT ASSERTION (#218).
#
# `_RESULT_VERB` requires a verb — ניצח / הפסיד / beats. Hebrew live-match headlines
# do not use one; the house style is a bare scoreline:
#
#     "חי מאלוף האלופים: הפועל באר שבע - מכבי תל אביב 0:0"
#     "רבע 3, 08:31: איטליה - ישראל 41:32"
#     "דקה 36: מנ. יונייטד - מנ. סיטי 0:0"
#
# Measured on the corpus: 19 titles carry a "TeamA - TeamB N:M" scoreline and 14 were
# stored as `news`, because the LLM proposed `match_result` and Guardrail 4b rejected
# it for want of a verb the genre never uses.
#
# BOTH signals are required, and that restraint is the whole point. A preview quotes a
# past scoreline routinely — "מתרפקת על ה-0:5 מהמפגש הקודם" — so the bare number proves
# nothing on its own. A LIVE MARKER is what separates "this match is being played" from
# "here is a number about a past one"; 13 of the 14 recovered rows carry one.
#
# Expressed as ONE pattern with two lookaheads rather than two entries, because
# `required_any` is AND-across-groups and OR-within-a-group: this has to sit INSIDE the
# result-verb group as an alternative to it, not beside it as an extra requirement.
_LIVE_SCORELINE = regex(
    r"(?=.*\d{1,3}\s?[:\-]\s?\d{1,3})"
    r"(?=.*(?:מחצית|דקה\s*\d|רבע\s*\d|רבע ראשון|רבע שני|רבע שלישי|רבע רביעי|"
    r"(?:^|[\s:])חי\s|halftime|half-time))"
)

# ── Title-local event types (#125) ────────────────────────────────────────────
# Event types whose claim must be asserted in the TITLE. Subtitle-only evidence is
# REJECTED outright, not merely downgraded.
#
# Why title_win needs this and most event types do not: championship vocabulary is
# routinely used as an EPITHET for a third party in a subordinate clause — "מול אנגליה
# אלופת העולם" (against England, the world champions), "אלופת תורכמניסטן ארקדאג" (the
# team they will face). Structurally that is indistinguishable from a genuine assertion
# ("מכבי חיפה אלופת המדינה"); only its POSITION separates them. No newspaper buries "X
# won the championship" in a subtitle clause while headlining a coach's message.
#
# #60 already built the title-first ladder, but only used it to cap CERTAINTY at
# "probable" — leaving the event VALID. On the live corpus that loophole let five
# subtitle-only epithets stand as title wins, while both genuine wins asserted it in the
# title. Certainty separation was already perfect; it just was not enforced.
# grand_slam_winner joins title_win here (#133). Once the champion NOUN counts as
# slam-win evidence, a champion word sitting in a SUBTITLE is the same epithet trap
# #125 documented for domestic titles ("מול אלופת ווימבלדון" under a match report),
# and the certainty cap alone was already proven insufficient there. A slam win is
# asserted in the title or it is not that event.
#
# major_trade joins them (#223). A trade in a SUBTITLE is background, not news: the
# census's only push was an opinion column on Deni ("פורטלנד הייתה צריכה לבנות על דני
# אבדיה") whose subtitle evaluated a PAST trade for another player ("הטרייד על ג'ה מוראנט
# היה נכון"). On the live corpus all 3 subtitle-only major_trade rows were false — that
# column, detainees "הועברו לחקירה", and a final screening that "הועבר" to another arena —
# while all 5 title-asserted ones were genuine trades. A real trade is headlined.
#
# schedule joins them (#224). "לקראת" (ahead of) in a SUBTITLE is background — "לקראת
# העונה", "לקראת האפשרות שלא יישאר" — not a fixture. Census #2: 59 of 99 corpus schedule
# rows rested on a subtitle-only "לקראת", and schedule is the most aggressively hidden
# event in Guy's profile, so a Deni ranking story and a Deni contract story were hidden.
TITLE_LOCAL_EVENT_TYPES: frozenset[str] = frozenset(
    {"title_win", "grand_slam_winner", "major_trade", "schedule"}
)

# Broadcast vocabulary that ANNOUNCES a broadcast (#406). The bare word "שידור" is not one:
# on the 2026-11-01 corpus 7 of 16 "שידור" schedule titles were something that happened on air
# ("בארקלי פרץ בבכי בשידור חי", "התפוצץ בשידור") or broadcasting-industry news ("זכויות
# השידור", "שידורי אתלטיקת הנשים בדרך לשינוי"). The real announcements take five forms:
# a call to watch, a broadcast label heading the title, a future-tense broadcast, a listing,
# and a broadcast plural with a time word.
#
# The label may follow a time word and/or a clock time ("הערב בשידור חי:", "ב–11:00: שידור
# חי מ…", "בשעה 20:00:") and be quoted or followed by : | - – or a "מ…" source. It may NOT
# follow an arbitrary word: "אימה בשידור חי: אוהדים תקפו עיתונאים" happened on air.
# Known limits, all schedule on main too: a bare past-tense "צפו" ("מיליונים צפו בשידור החי
# של הגמר") reads like the imperative, and "שידור חי מ…" can be a metaphor ("מהגיהנום").
_ON_AIR_TIME_WORD = r"(?:הערב|הלילה|היום|מחר)"
_CLOCK_TIME = r"(?:(?:ב[-–]?|בשעה\s+)?\d{1,2}:\d{2})"
_BROADCAST_ANNOUNCEMENT = (
    # "שצפו" (who watched) is past tense; only a standalone "צפו" is a call to watch.
    regex(r"(?<![א-ת])צפו\s*:?\s*ב?(?:ה)?שידור"),
    regex(
        r"^\s*(?:" + _ON_AIR_TIME_WORD + r"\s+)?(?:" + _CLOCK_TIME + r"\s*[:,]?\s*)?"
        r"[\"״“”']?ב?שידור\s+(?:חי|ישיר)[\"״“”']?"
        r"(?:\s+ב[-–]?[^\s:|]+(?:\s+\d+)?)?"          # an optional channel: "ב-ONE", "בספורט 5"
        r"\s*(?::|\||-|–|—|מ)"
    ),
    # Word-bounded ("ישודרג" = will be upgraded); "ישודר?" asks whether it will air.
    regex(r"(?<![א-ת])[וש]?(?:ישודר|ישודרו|תשודר)(?![א-ת?])"),
    regex(r"(?<![א-ת])[וש]?(?:יועבר|יועברו|תועבר)\s+בשידור"),
    regex(r"לוח\s+(?:ה)?שידורים"),
    # "שידורי יורוקאפ השבוע", "בשידורי הערב:": a broadcast plural followed, within three
    # words, by a time word is a listing. "שידורי אתלטיקת הנשים בדרך לשינוי" names no time;
    # "מהשידורים הערב" (from the broadcasts) is not a listing, so only ב/ה may prefix it.
    regex(r"(?<![א-ת])ב?(?:ה)?שידורי(?:ם)?\s+(?:[^\s:]+\s+){0,3}?"
          r"(?:השבוע|הערב|היום|הלילה|מחר|ב?ל?סוף השבוע|המחזור)(?![א-ת])"),
)

# A negated broadcast ("המשחק לא ישודר בטלוויזיה") is news about the broadcast, not a slot.
_BROADCAST_NEGATION = (phrase("לא ישודר"), phrase("לא תשודר"), phrase("לא יועבר"))


EVENT_EVIDENCE_RULES: dict[str, EventEvidenceRule] = {
    # Existing editorial types already have preference affinities and are explicitly
    # never clustered. Previously the classifier could not emit either of them.
    "analysis": EventEvidenceRule(
        required_any=((hword("ניתחו"), hword("מנתחים"), phrase("ניתוח טקטי"),
                       regex(r'ב["״][^"״\n]+["״]\s+העריכו'), hword("ייעצו"), phrase("העלו שאלה"),
                       word("analysis")),),
    ),
    "interview": EventEvidenceRule(
        required_any=((phrase("בראיון"), phrase("בריאיון"), phrase("בפודקאסט"),
                       phrase("in an interview"), phrase("in a podcast")),),
    ),
    # Franchise geography, not a player changing teams. A relocation report
    # needs both franchise/home context and a physical move; mere arena news,
    # trade language or a negated destination is insufficient.
    "relocation": EventEvidenceRule(
        required_any=(
            (phrase("פרנצ'ייז"), phrase("המועדון"), phrase("הקבוצה"),
             phrase("ביתו"), word("franchise"), word("team")),
            (phrase("לעזוב את העיר"), phrase("להעביר את המועדון"),
             phrase("יעביר את ביתו"),
             word("relocate"), word("relocation"), phrase("move to another city")),
        ),
        blockers=(phrase("אין לאן לעבור"), phrase("ללא יעד"),
                  phrase("לא תעבור"), phrase("will not relocate")),
    ),
    # Club governance (#229): ownership, control, legal dispute, home venue, league
    # membership. Census #2: 6 of the owner's 8 pushes were Maccabi stories of this kind,
    # all stored `news`. The vocabulary is deliberately narrow — each phrase was checked
    # on the corpus. Excluded on purpose: "הבעלים של" (Ryan Reynolds, a federation
    # chairman), "בעלות על" (FIFA), bare "משחקי היורוליג" (every round-up says it).
    "club_governance": EventEvidenceRule(
        required_any=(_CLUB_GOVERNANCE,),
        confirmed_any=_CLUB_GOVERNANCE,
    ),
    "signing": EventEvidenceRule(
        required_any=(_SIGNING_COMPLETE,),
        blockers=_NEGOTIATION + _CANDIDATE + _RELEASE_COMPLETE + _CORPORATE_DEAL + _CLUB_AGREEMENT,
        confirmed_any=(
            phrase("חתם"), phrase("חתמה"), phrase("חתמו"),
            phrase("signed"), phrase("הצטרף"), phrase("הצטרפה"),
        ),
    ),
    "release": EventEvidenceRule(
        required_any=(_RELEASE_COMPLETE,),
        blockers=_RELEASE_BLOCKERS,
        confirmed_any=(phrase("שוחרר"), phrase("שוחררה"), phrase("released"), phrase("waived")),
    ),
    "negotiation": EventEvidenceRule(
        required_any=(_NEGOTIATION,),
        confirmed_any=(phrase('מו"מ'), phrase("מו״מ"), phrase("במשא ומתן"), phrase("negotiations")),
    ),
    "candidate": EventEvidenceRule(
        required_any=(_CANDIDATE,),
        confirmed_any=(phrase("מועמד"), phrase("מועמדת"), phrase("candidate")),
    ),
    "injury": EventEvidenceRule(
        required_any=((
            phrase("נפצע"), phrase("נפצעה"), phrase("פציעה"), phrase("ייעדר"),
            phrase("יעדר"), phrase("פצוע"), phrase("בספק"), phrase("קרע"),
            phrase("חבלה"), phrase("injured"), phrase("injury"), phrase("out for"),
        ),),
        blockers=_DEATH_ACCIDENT,
        confirmed_any=(phrase("פציעה"), phrase("injury"), phrase("injured")),
    ),
    "major_trade": EventEvidenceRule(
        required_any=((
            phrase("טרייד"), phrase("נסחר"), phrase("נסחרה"),
            phrase("הועבר"), phrase("הועברה"), phrase("traded"),
            phrase("trade deal"), word("trade"),
        ),),
        confirmed_any=(phrase("טרייד"), phrase("traded"), phrase("trade deal")),
    ),
    # title_win is validated by _has_title_win_evidence() (assertion semantics,
    # issue #60) — this entry exists so the event type is known to the table;
    # required_any is replaced by the custom check in validate_event_evidence.
    "title_win": EventEvidenceRule(
        required_any=((),),
        blockers=_TITLE_WIN_BLOCKERS,
        confirmed_any=_TITLE_WIN_CROWNING_VERB + _TITLE_WIN_VERB,
    ),
    "finals_result": EventEvidenceRule(
        required_any=(_FINALS_CONTEXT, _RESULT_SIGNAL),
        blockers=_TITLE_WIN_BLOCKERS,
        confirmed_any=(hword("גמר"), phrase("finals"), phrase("championship game")),
    ),
    # Assertion-strict like title_win (#133) — required_any is replaced by the
    # custom check in validate_event_evidence; this entry exists so the event
    # type is known to the table and carries its blockers.
    "grand_slam_winner": EventEvidenceRule(
        required_any=((),),
        blockers=_GRAND_SLAM_BLOCKERS,
        confirmed_any=_GRAND_SLAM_WIN_VERB,
    ),
    "playoff_result": EventEvidenceRule(
        required_any=((phrase("פלייאוף"), phrase("playoffs"), phrase("playoff")),),
        confirmed_any=(phrase("פלייאוף"), phrase("playoffs"), phrase("playoff")),
    ),
    "early_round_result": EventEvidenceRule(
        required_any=((
            phrase("סיבוב ראשון"), phrase("סיבוב שני"), phrase("סיבוב שלישי"),
            phrase("first round"), phrase("second round"), phrase("third round"),
            phrase("round of 16"), phrase("round of 32"),
        ),),
        confirmed_any=(phrase("סיבוב"), phrase("round")),
    ),
    "regular_season_result": EventEvidenceRule(
        required_any=((phrase("ליגה הרגילה"), phrase("regular season")),),
        confirmed_any=(phrase("regular season"), phrase("ליגה הרגילה")),
    ),
    "schedule": EventEvidenceRule(
        required_any=((
            phrase('לו"ז'), phrase("לוח משחקים"), phrase("לקראת"), phrase("תאריכים"),
            phrase("schedule"), phrase("preview"), phrase("upcoming"), phrase("fixture"),
            phrase("fixtures"),
        ) + _BROADCAST_ANNOUNCEMENT,),
        # A live stream of a press conference is not a fixture (#224): "צפו בשידור הישיר:
        # מסיבת העיתונאים של מכבי והפועל" was schedule only because "שידור" (broadcast).
        blockers=(phrase("מסיבת העיתונאים"), phrase("מסיבת עיתונאים"), phrase("press conference"))
        + _BROADCAST_NEGATION,
        confirmed_any=(phrase('לו"ז'), phrase("לוח משחקים"), phrase("schedule"), phrase("fixtures")),
    ),
    "match_result": EventEvidenceRule(
        # A result VERB, or a live scoreline (score + live marker together).
        required_any=(_RESULT_VERB + (_LIVE_SCORELINE,),),
        blockers=(
            phrase("לקראת"), phrase("preview"), phrase("upcoming"),
            phrase("schedule"), phrase("fixture"), phrase("fixtures"),
        ),
        confirmed_any=_SCORE_OR_RESULT_CONTEXT,
    ),
}

_EVENT_SPORT_COMPATIBILITY: dict[str, frozenset[str]] = {
    "grand_slam_winner": frozenset({"tennis"}),
    "early_round_result": frozenset({"tennis"}),
}

def join_evidence_text(title: str, subtitle: str | None) -> str:
    """Title and subtitle as ONE text to validate, with a clause break between them, so a clause
    of one can never run into the other (a question in the subtitle masked the title: #403)."""
    return f"{title} | {subtitle}" if subtitle else title


def validate_event_evidence(
    event_type: str,
    text: str,
    *,
    source: str = "rules",
    sport: str | None = None,
) -> EventEvidence:
    """Validate a proposed event type against the shared evidence table."""
    event_type = event_type or "news"
    if event_type == "news":
        return EventEvidence("news", True, "confirmed")

    allowed_sports = _EVENT_SPORT_COMPATIBILITY.get(event_type)
    if sport is not None and allowed_sports is not None and sport not in allowed_sports:
        return EventEvidence("news", False, "confirmed")

    normalized = (text or "").lower()
    rule = EVENT_EVIDENCE_RULES.get(event_type)
    if rule is None:
        return EventEvidence("news", False, "confirmed")

    if event_type == "relocation" and "יעביר את ביתו" in normalized:
        # Moving a player's private home alone is not franchise relocation.
        # Require the coordinated franchise subject ("X ו<team>") too.
        from app.taxonomy.entities import ENTITIES
        coordinated_team = any(
            re.search(r"(?<![א-ת])ו" + re.escape(alias.lower()) + r"(?![א-ת])", normalized)
            for entity in ENTITIES.values() if entity.kind == "team"
            for alias in entity.aliases
        )
        if not coordinated_team:
            return EventEvidence("news", False, "confirmed")

    if event_type == "grand_slam_winner":
        # Same assertion semantics as title_win (#133): slam context plus a real
        # win assertion — a win verb or a bare champion-noun predicate — never a
        # champion epithet, an elimination, or an aspiration.
        if not _has_grand_slam_win_evidence(normalized):
            return EventEvidence("news", False, "confirmed")
        # Validity is assertion-strict, so a rules-sourced slam win is confirmed
        # by construction; LLM proposals stay weak per contract. This also closes
        # the feminine-verb gap that left "נוסקובה זכתה בווימבלדון" merely
        # `probable` because only the masculine זכה sat in confirmed_any.
        return EventEvidence(
            "grand_slam_winner", True, "weak" if source == "llm" else "confirmed"
        )

    if event_type == "title_win":
        # Assertion semantics (issue #60): champion-noun assertion, trophy
        # verb, or win-verb + championship-object compound — never a champion
        # word alone, an epithet, or a competition name.
        if not _has_title_win_evidence(normalized):
            return EventEvidence("news", False, "confirmed")
        # Validity is now assertion-strict, so a rules-sourced title_win is
        # confirmed by construction; LLM proposals remain weak per contract.
        return EventEvidence("title_win", True, "weak" if source == "llm" else "confirmed")

    if event_type == "finals_result":
        normalized = _mask_subfinal_rounds(normalized)

    valid = _rule_valid(rule, normalized)
    if not valid:
        return EventEvidence("news", False, "confirmed")

    certainty = _certainty_for(rule, normalized, source)
    return EventEvidence(event_type, True, certainty)


def _rule_valid(rule: EventEvidenceRule, text: str) -> bool:
    if _has_any(text, rule.blockers):
        return False
    return _matches_required_groups(text, rule.required_any)


def _certainty_for(rule: EventEvidenceRule, text: str, source: str) -> str:
    if source == "llm":
        return "weak"
    if _has_any(text, rule.confirmed_any):
        return "confirmed"
    return "probable"
