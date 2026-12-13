"""A person selected for an honour, reported in different words, is one story.

On 2026-12-12 four outlets reported that Deni Avdija was named to the NBA Cup all-tournament
team, each in its own words ("בנבחרת גביע ה-NBA", "נבחר לאחד ממצטייני גביע ה-NBA", "בקבוצת
הטורניר של גביע ה-NBA", "נבחר לחמישיית הטורניר בגביע ה-NBA"). All are `news`, so the pair
falls into Tier C, whose jaccard floor none reached (0.08-0.24), and the subject-anchor rescue
is off for `news` by decision (#142). The feed showed four cards for one story.

The honour rescue is narrow: both titles headline the same registered person, both carry a
selection marker, and the titles share a context word beyond the name, the markers, the
opening exclamation, "NBA" and period words. Different honours ("of the week" vs "of the
season") and different people stay apart.
"""
from datetime import datetime, timedelta, timezone

from app.clustering.anchor_enrichment import enrich_article_anchors
from app.clustering.anchor_validators import LexicalFrequencyValidator
from app.clustering.contract import ClusterInput
from app.clustering.service import cluster_articles

T0 = datetime(2026, 12, 12, 18, tzinfo=timezone.utc)
_V = LexicalFrequencyValidator()
DENI = "player:deni_avdija"

REPORTED = [
    ("ynet_sport", "ענק: דני אבדיה בנבחרת גביע ה-NBA",
     "כוכב פורטלנד העמיד ממוצעים של 27.6 נקודות, 8.6 ריבאונדים ו-6.8 אסיסטים בחמישה משחקים"),
    ("sport5_sport", "ענק: דני אבדיה נבחר לאחד ממצטייני גביע ה-NBA", ""),
    ("one_sport", "כבוד גדול: אבדיה בקבוצת הטורניר של גביע ה-NBA",
     "הפורוורד של פורטלנד, שהצטיין במסגרת הטורניר שבו קבוצתו הגיעה לרבע הגמר, זכה לכבוד הגדול"),
    ("walla_sport", "ענק: דני אבדיה נבחר לחמישיית הטורניר בגביע ה-NBA",
     "דני אבדיה ממשיך לבסס את מעמדו כאחד הכוכבים הבולטים ב-NBA. הפורוורד הישראלי של פורטלנד "
     "נבחר היום (שבת) לנבחרת המצטיינים של גביע ה-NBA"),
]


def _art(article_id, source, title, hours, subtitle="", entity_ids=(DENI,), event_type="news"):
    stored, _ = enrich_article_anchors(title, subtitle, _V)
    return ClusterInput(
        id=article_id, source=source, title=title, subtitle=subtitle,
        published_at=T0 + timedelta(hours=hours), sport="basketball", event_type=event_type,
        entity_ids=tuple(entity_ids), primary_competition="comp:nba",
        story_anchors=tuple(s.to_json() for s in stored),
    )


_SOURCES = ("walla_sport", "ynet_sport", "one_sport", "sport5_sport", "israel_hayom_sport")
_FILLER_WORDS = ("קלע", "מסר", "חסם", "ריבאונד", "הפסד", "ניצחון", "מאמן", "פציעה", "חוזה",
                 "שחקן", "דירוג", "קהל", "אוהדים", "שיא", "עונה", "סגל", "מחמאות", "ראיון",
                 "פודקאסט", "מבקרים", "טופ", "קשת", "סל", "צמד", "יריבה", "מערב", "מזרח",
                 "אולסטאר", "הגנה", "התקפה")


def _background():
    """A realistic window: Deni is in ~25 articles a day, so his name, "NBA", "נבחר" and the
    marker words are common (in production "אבדיה" df=25, "nba" df=29 in a 379-row window)."""
    out = []
    for i, word in enumerate(_FILLER_WORDS):
        extra = " נבחר לחמישיית" if i % 4 == 0 else ""
        out.append(_art(f"bg{i}", _SOURCES[i % 5], f"דני אבדיה {word}{i} ב-NBA{extra}", -20 + i * 0.5,
                        subtitle=f"פורטלנד {word}{i}x הגארד"))
    return out


def _clusters(*articles):
    """The clusters among ``articles`` (background members are left out of the answer)."""
    ids = {a.id for a in articles}
    result = cluster_articles(list(articles) + _background())
    return [sorted(m for m in c.member_ids if m in ids) for c in result.clusters
            if len(set(c.member_ids) & ids) > 1]


def test_the_four_reported_selection_stories_form_one_cluster():
    articles = [_art(f"r{i}", src, title, i, sub) for i, (src, title, sub) in enumerate(REPORTED)]
    assert _clusters(*articles) == [["r0", "r1", "r2", "r3"]]


def test_different_honours_of_the_same_person_stay_apart():
    a = _art("a", "walla_sport", "דני אבדיה נבחר לחמישיית השבוע במערב", 0)
    b = _art("b", "ynet_sport", "דני אבדיה נבחר לחמישיית העונה", 5)
    assert _clusters(a, b) == []


def test_a_selection_and_an_unrelated_story_of_the_same_person_stay_apart():
    a = _art("a", "walla_sport", "ענק: דני אבדיה נבחר לחמישיית הטורניר בגביע ה-NBA", 0)
    b = _art("b", "ynet_sport", "ענק: דני אבדיה קלע 33 נקודות בניצחון על סן אנטוניו", 3)
    assert _clusters(a, b) == []


def test_different_people_selected_for_the_same_honour_stay_apart():
    a = _art("a", "walla_sport", "ענק: דני אבדיה נבחר לחמישיית הטורניר בגביע ה-NBA", 0)
    b = _art("b", "ynet_sport", "לברון ג'יימס בנבחרת גביע ה-NBA", 2,
             entity_ids=("player:lebron_james",))
    assert _clusters(a, b) == []


def test_the_rescue_is_for_news_only():
    # Other person-centric states already have their own anchor rescue and are unchanged.
    a = _art("a", "walla_sport", "דני אבדיה נבחר לחמישיית הטורניר בגביע ה-NBA", 0,
             event_type="match_result")
    b = _art("b", "ynet_sport", "דני אבדיה בנבחרת גביע ה-NBA", 2, event_type="match_result")
    assert _clusters(a, b) == []
