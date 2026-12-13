"""The same ranking story, reported by several outlets, must be one card (2026-12-13).

Two failures kept "Deni Avdija and Damian Lillard among the NBA's top duos" as two cards:

1. Classification: the result verb "ניצח" was matched as a substring, so "לניצחונות"
   ("תרומה לניצחונות", contribution to wins) in ynet's subtitle made a ranking piece a
   `match_result`. Clustering never compares different event types. Only "לניצחונות" is
   excluded: a broader exclusion of the noun moved 134 events, many of them real results.
2. Clustering: as `news` the pair is Tier C (jaccard 0.16 < 0.35), Deni's name is too common to
   be evidence, and Hebrew prefixes split "מהצמדים" from "בצמדים". The honour rescue now also
   covers a person's place in a RANKING (דירוג, טופ, מקום, מרוץ), with prefix-insensitive
   context words.
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.classification.event_evidence import validate_event_evidence
from app.clustering.anchor_enrichment import enrich_article_anchors
from app.clustering.anchor_validators import LexicalFrequencyValidator
from app.clustering.contract import ClusterInput
from app.clustering.service import cluster_articles

# ── 1. a noun "ניצחון/ניצחונות" is not a result verb ─────────────────────────────────

@pytest.mark.parametrize("text", [
    "מהצמדים הטובים ב-NBA: דני אבדיה ודמיאן לילארד בטופ 8 שני כוכבי פורטלנד מקדימים גם "
    "את שיי גילג'ס-אלכסנדר בדירוג שבוחן תרומה לניצחונות",
    "המאמן מדבר על הדרך לניצחונות",
    "סוארס חשף: הסיבה שמסי עדיין לא חושב על פרישה. יוסיף לניצחונות",
])
def test_to_wins_is_not_result_evidence(text):
    assert validate_event_evidence("match_result", text).event_type != "match_result"


@pytest.mark.parametrize("text", [
    "פורטלנד ניצחה את סן אנטוניו",
    "מכבי ניצחו את ולנסיה 85:80",
    "דאלאס ניצח את פורטלנד בתום מותחן",
    "אחרי שניצחה את מילווקי, פורטלנד עולה",
    # deliberately unchanged: the singular after "ל", and the plural without it
    "שני כישרונות בני 18 הובילו את ליון לניצחון חוץ",
    "יצחקי ואנורותוסיס רשמו ניצחון 3 ברצף עם 0:3",
])
def test_the_verb_still_is(text):
    assert validate_event_evidence("match_result", text).event_type == "match_result"


# ── 2. one ranking story, many wordings ─────────────────────────────────────────────

T0 = datetime(2026, 12, 12, 10, tzinfo=timezone.utc)
_V = LexicalFrequencyValidator()
DENI = "player:deni_avdija"
_SOURCES = ("walla_sport", "ynet_sport", "one_sport", "sport5_sport", "israel_hayom_sport")
_FILLER = ("קלע", "מסר", "חסם", "ריבאונד", "הפסד", "ניצחון", "מאמן", "פציעה", "חוזה", "שחקן",
           "קהל", "אוהדים", "שיא", "סגל", "מחמאות", "ראיון", "פודקאסט", "מבקרים", "קשת", "סל",
           "יריבה", "מערב", "מזרח", "אולסטאר", "הגנה", "התקפה", "ספסל", "פתיחה", "חמישייה", "טריפל")


def _art(article_id, source, title, hours, subtitle="", entity_ids=(DENI,)):
    stored, _ = enrich_article_anchors(title, subtitle, _V)
    return ClusterInput(
        id=article_id, source=source, title=title, subtitle=subtitle,
        published_at=T0 + timedelta(hours=hours), sport="basketball", event_type="news",
        entity_ids=tuple(entity_ids), primary_competition="comp:nba",
        story_anchors=tuple(s.to_json() for s in stored),
    )


def _background():
    """Deni is in ~25 articles a day: his name, "NBA", Portland, the ranking words and the
    MVP race are common, as in production."""
    out = []
    for i, word in enumerate(_FILLER):
        extra = (" בדירוג" if i % 5 == 0 else "") + (" במרוץ ל-MVP" if i % 3 == 0 else "")
        out.append(_art(f"bg{i}", _SOURCES[i % 5], f"דני אבדיה {word}{i} ב-NBA{extra}",
                        -20 + i * 0.5, subtitle=f"פורטלנד {word}{i}x כוכבי"))
    return out


def _clusters(*articles):
    ids = {a.id for a in articles}
    result = cluster_articles(list(articles) + _background())
    return [sorted(m for m in c.member_ids if m in ids) for c in result.clusters
            if len(set(c.member_ids) & ids) > 1]


def test_the_reported_duo_ranking_pair_is_one_story():
    a = _art("ynet", "ynet_sport", "מהצמדים הטובים ב-NBA: דני אבדיה ודמיאן לילארד בטופ 8", 0,
             "שני כוכבי פורטלנד מקדימים גם את שיי גילג'ס-אלכסנדר ואג'יי מיטשל בדירוג")
    b = _art("s5", "sport5_sport", "דירוג דני אבדיה ודמיאן לילארד בצמדים המובילים ב-NBA", 1,
             "שיתוף הפעולה חסר: צמד כוכבי פורטלנד בין 10 הזוגות המובילים בליגה")
    assert _clusters(a, b) == [["s5", "ynet"]]


def test_the_mvp_ladder_reports_of_one_day_are_one_story():
    titles = [
        ("walla_sport", "מדהים: דני אבדיה ממשיך לטפס בדירוג ה-MVP של ה-NBA"),
        ("ynet_sport", '"הקליעה שלו בשיא": דני אבדיה ממשיך לטפס בדירוג ה-MVP הרשמי של ה-NBA'),
        ("one_sport", "ממשיך לטפס: דני אבדיה במקום השמיני במרוץ ל-MVP"),
        ("sport5_sport", "ממשיך לטפס: הדירוג של אבדיה במירוץ ל-MVP"),
    ]
    arts = [_art(f"m{i}", src, t, i) for i, (src, t) in enumerate(titles)]
    assert _clusters(*arts) == [["m0", "m1", "m2", "m3"]]


def test_different_rankings_of_the_same_person_stay_apart():
    a = _art("a", "walla_sport", "דני אבדיה במקום השמיני במרוץ ל-MVP", 0)
    b = _art("b", "ynet_sport", "דני אבדיה בטופ 10 של קלעי השלשות", 2)
    assert _clusters(a, b) == []


def test_a_ranking_and_a_game_story_of_the_same_person_stay_apart():
    a = _art("a", "walla_sport", "דני אבדיה ממשיך לטפס בדירוג ה-MVP", 0)
    b = _art("b", "ynet_sport", "דני אבדיה קלע 30 וטיפס לפסגת הקלעים של המשחק", 2)
    assert _clusters(a, b) == []


def test_ranking_stories_hours_apart_are_different_angles():
    # Whole-corpus review (2026-12-13): every true honour/ranking duplicate was published within
    # 3.6 h; the false pairs were 12-22 h apart ("the rise in the MVP race" vs the next day's
    # pundit opinion; "entered the MVP top 10" vs "entered All-NBA territory").
    a = _art("a", "walla_sport", "אחרי הופעת הענק: העלייה של דני אבדיה במרוץ לתואר ה-MVP", 0)
    b = _art("b", "ynet_sport", '"דני אבדיה צריך להיות בחמישייה הראשונה במרוץ ל-MVP"', 22)
    c = _art("c", "one_sport", "דני אבדיה נכנס לראשונה לטופ 10 במירוץ ל-MVP", 30)
    d = _art("d", "sport5_sport", '"אבדיה נכנס לטריטוריה של חמישיית העונה ב-NBA"', 42)
    assert _clusters(a, b) == []
    assert _clusters(c, d) == []
