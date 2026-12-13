"""
Claim compatibility for duplicate-edge creation (#142).

    A shared anchor is not a duplicate event — and neither is a shared thread.

The Diarra pair is the law's frozen proof: same subject, same ongoing transfer
thread, 12h apart — and the two reports CONTRADICT each other (israel_hayom:
the Reds are still pursuing him; walla: he will not sign and is closing with
Kasimpasa). A user shown only one of those cards is told something false
about the state of the world. Contradictory, reversed or materially changed
reports must remain separately visible (fixture class
``material_update_same_thread``).

The v1 rule is deliberately deterministic and narrow — no claim NLU:

  * A bounded list of OUTCOME-REVERSAL markers ("לא יחתום", "בוטלה",
    "ירד מהפרק", …) — the #125 negation/cancellation law applied at pair
    level.
  * TITLE ONLY. The corpus proves the subtitle is a trap: the israel_hayom
    member of the frozen Hankins must-merge group carries "לא יגיע" in its
    subtitle about a DIFFERENT player (an incidental secondary claim), while
    every genuine reversal in the corpus (Diarra, the cancelled Halaili deal)
    states its reversal in the headline. A newsroom that reverses a story
    says so in the title.
  * A CONDITIONAL guard: "אם לא יחתום עד שלישי" (IF he does not sign by
    Tuesday) is deadline reporting inside an open negotiation, not a
    reversal. A marker directly preceded by a conditional word does not
    count.
  * ASYMMETRY is the signal. One side reverses, the other does not → a
    material update: NO duplicate edge, ever (it may later share a
    saga/thread identifier — deliberately out of v1 scope). BOTH sides
    reversing is two sources reporting the same collapse — those are genuine
    duplicates and stay eligible.

Missing a reversal (marker not in the list) is SAFE: the pair merely remains
subject to every other gate, which is the status quo. Falsely detecting one
would block a genuine merge — which is why the list is title-only, guarded,
and frozen-corpus-audited (blast radius on the live corpus: exactly the
Diarra and Halaili-cancellation reports).
"""

from app.clustering.contract import ClusterInput

#: Event states that report a game's outcome. A result is identified by its match (#124).
RESULT_STATES = frozenset({
    "match_result", "playoff_result", "regular_season_result", "early_round_result",
    "finals_result", "title_win", "grand_slam_winner",
})

# Outcome-reversal markers — the deal/story is declared DEAD or undone.
# Bounded and deliberate; extend only with a corpus-audited case.
_REVERSAL_MARKERS: tuple[str, ...] = (
    # will not sign / arrive / move
    "לא יחתום", "לא תחתום", "לא יגיע", "לא תגיע", "לא יעבור", "לא תעבור",
    # pulled out / collapsed / exploded
    "נסוג מ", "נסוגה מ", "קרסה", "התפוצצה",
    # cancelled
    "מבוטלת", "מבוטל", "בוטלה", "בוטל",
    # off the table / rejected the offer
    "ירד מהפרק", "ירדה מהפרק", "דחה את ההצעה", "דחתה את ההצעה",
    # English
    "will not sign", "called off", "deal off", "pulled out", "cancelled",
    "canceled",
)

# A marker directly preceded by one of these is a CONDITION, not a claim:
# "אם לא יחתום עד שלישי - הוא יפתח בשבת" reports a deadline, not a reversal.
_CONDITIONAL_PRECEDERS: tuple[str, ...] = ("אם", "ואם", "שאם", "במידה", "בתנאי", "if")


def _preceding_word(text: str, idx: int) -> str:
    left = text[:idx].rstrip()
    if not left:
        return ""
    # Strip surrounding punctuation — a quoted headline glues '"' onto "אם".
    return left.split()[-1].strip("\"'״׳“”‘’,.:;!?()-")


def title_claims_reversal(title: str) -> bool:
    """True when the TITLE asserts an outcome reversal (guarded, unconditional)."""
    text = (title or "").lower()
    for marker in _REVERSAL_MARKERS:
        start = 0
        while True:
            idx = text.find(marker, start)
            if idx == -1:
                break
            start = idx + 1
            if _preceding_word(text, idx) in _CONDITIONAL_PRECEDERS:
                continue
            return True
    return False


def claims_compatible(a: ClusterInput, b: ClusterInput) -> tuple[bool, str]:
    """May this pair form a DUPLICATE edge, as far as claim polarity goes?

    Returns (compatible, detail). Asymmetric reversal → material update →
    incompatible. Symmetric (both or neither) → compatible; two sources both
    reporting the same collapse are genuine duplicates.
    """
    if a.event_type in RESULT_STATES:
        # The markers describe a deal or story being undone. In a game report "קרסה" /
        # "התפוצצה" describe how the game went (2026-12-13: "פורטלנד קרסה והפסידה גם
        # לאטלנטה" was refused as a material update of the same game).
        return True, ""
    ra, rb = title_claims_reversal(a.title), title_claims_reversal(b.title)
    if ra != rb:
        reversed_id = a.id if ra else b.id
        return False, f"outcome reversal on one side only ({reversed_id})"
    return True, ""


# ── Honour selection (2026-12-13) ───────────────────────────────────────────────
# "נבחר לחמישיית הטורניר", "בנבחרת גביע ה-NBA", "ממצטייני", "בקבוצת הטורניר": one honour,
# written differently by every outlet. A marker word, compared without a one-letter prefix.
_HONOUR_MARKERS = frozenset({
    "נבחר", "נבחרה", "נבחרו", "נבחרת", "חמישיית", "חמישייה", "מצטייני", "מצטיין",
    "קבוצת", "all-nba", "all-star",
    # A place in a ranking (2026-12-13): "בדירוג ה-MVP", "בטופ 8", "במקום השמיני", "במרוץ ל-MVP".
    "דירוג", "טופ", "מקום", "מיקום", "מרוץ", "מירוץ", "ranking", "top",
})
# Period words name WHICH honour ("of the week" vs "of the season"): never shared context.
_HONOUR_PERIODS = frozenset({
    "עונה", "שבוע", "חודש", "שנה", "מחזור", "היום", "השנה", "העונה", "השבוע", "החודש",
})
_NOT_CONTEXT = frozenset({"nba", "ב-nba", "ה-nba"})
_ONE_LETTER_PREFIXES = "בלהומשכ"


def _stem(token: str) -> str:
    """Strip up to two one-letter prefixes ("מהצמדים" -> "צמדים", "בדירוג" -> "דירוג"),
    never below three letters."""
    for _ in range(2):
        if len(token) > 3 and token[0] in _ONE_LETTER_PREFIXES:
            token = token[1:]
    return token


def _forms(token: str) -> set[str]:
    """The token and its prefix-stripped forms, so "בצמדים" and "מהצמדים" meet on "צמדים"."""
    out = {token}
    for _ in range(2):
        if len(token) > 3 and token[0] in _ONE_LETTER_PREFIXES:
            token = token[1:]
            out.add(token)
    return out


def _headline_body(title: str) -> str:
    """The title without a short opening exclamation ("ענק:", "כבוד גדול:")."""
    head, sep, rest = (title or "").partition(":")
    return rest if sep and len(head.split()) <= 2 else (title or "")


def honour_title(title: str) -> bool:
    """True when the title reports a selection/honour (a marker word, prefix-insensitive)."""
    from app.clustering.tokens import tokenize
    return any(_forms(t) & _HONOUR_MARKERS for t in tokenize(_headline_body(title)))


def honour_context(title_a: str, title_b: str, name_words: set[str]) -> tuple[str, ...]:
    """Title words both headlines share beyond the person's name, the markers, "NBA" and
    period words: what the honour is ("גביע" for the NBA Cup)."""
    from app.clustering.tokens import tokenize
    names = set().union(*(_forms(w) for w in name_words)) if name_words else set()

    def words(title):
        out = set()
        for t in tokenize(_headline_body(title)):
            forms = _forms(t)
            if (forms & _HONOUR_MARKERS or forms & _HONOUR_PERIODS or t in _NOT_CONTEXT
                    or forms & names or len(_stem(t)) < 3 or t.isdigit()):
                continue
            out |= {f for f in forms if len(f) >= 3}
        return out

    return tuple(sorted(words(title_a) & words(title_b)))


# ── Same game (2026-12-13) ──────────────────────────────────────────────────────────
import re as _re

_SCORE = _re.compile(r"(?<!\d)(\d{1,3})\s*[:\-]\s*(\d{1,3})(?!\d)")


def _anchor_dicts(anchors):
    for x in anchors or ():
        d = x if isinstance(x, dict) else getattr(x, "to_json", lambda: None)()
        if d and d.get("anchor"):
            yield d


def article_teams(article: ClusterInput) -> frozenset[str]:
    """Every canonical club the article names: its facts plus its anchors (title or subtitle)."""
    teams = {e for e in article.entity_ids if e.startswith("team:")}
    teams |= {d["anchor"] for d in _anchor_dicts(article.story_anchors)
              if d["anchor"].startswith("team:")}
    return frozenset(teams)


def title_teams(article: ClusterInput) -> frozenset[str]:
    """The canonical clubs the TITLE names."""
    return frozenset(d["anchor"] for d in _anchor_dicts(article.story_anchors)
                     if d["anchor"].startswith("team:") and d.get("source") == "title")


def title_scores(title: str) -> frozenset[tuple[int, int]]:
    """Scorelines in the title, order-free ("121:114" == "114:121")."""
    return frozenset(tuple(sorted((int(x), int(y)))) for x, y in _SCORE.findall(title or ""))


def _title_names_outside_player(article: ClusterInput, pair: frozenset[str]) -> bool:
    """True when the TITLE headlines a registered player whose club is not one of the pair."""
    from app.taxonomy.entities import ENTITIES
    for d in _anchor_dicts(article.story_anchors):
        key = d["anchor"]
        if d.get("source") != "title" or not key.startswith("player:"):
            continue
        ent = ENTITIES.get(key)
        if ent is not None and ent.team_id and ent.team_id not in pair:
            return True
    return False


def same_game(a: ClusterInput, b: ClusterInput) -> tuple[str, ...]:
    """The pair of clubs two result reports share when they report the same game, else ().

    Both name exactly the same two clubs; neither TITLE names a third club (a round-up is not
    a game report); each title names at least one of the two; and two title scorelines agree.
    """
    if a.event_type not in RESULT_STATES:
        return ()
    # Both headlines must REPORT the result: a reaction, a quote, a coach's status or a lineup
    # story about the same game is a different story (whole-corpus review 2026-12-13).
    from app.classification.event_evidence import title_reports_result
    if not (title_reports_result(a.title) and title_reports_result(b.title)):
        return ()
    pair = article_teams(a) & article_teams(b)
    if len(pair) != 2 or article_teams(a) != pair or article_teams(b) != pair:
        # Exactly the same two clubs on both sides: an article that also names a third club
        # (even only in its subtitle) is a round-up or a different angle, not this game report.
        return ()
    ta, tb = title_teams(a), title_teams(b)
    if (ta - pair) or (tb - pair) or not (ta & pair) or not (tb & pair):
        return ()
    if _title_names_outside_player(a, pair) or _title_names_outside_player(b, pair):
        return ()  # "וומבי קיבל מנוחה ... דונצ'יץ' שוב כיכב": a round-up, not this game
    sa, sb = title_scores(a.title), title_scores(b.title)
    if sa and sb and not (sa & sb):
        return ()
    return tuple(sorted(pair))
