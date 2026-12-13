"""Reports of the same game are one card (2026-12-13).

Three outlets reported Portland's loss to Atlanta with Deni Avdija's double-double; the feed
showed them as separate cards. Two general causes:

1. The outcome-reversal markers (#142) were written for deals ("the deal collapsed", "will not
   sign"); in a game report "פורטלנד קרסה והפסידה" is how the game went, so Israel Hayom's report
   was refused as a "material update". Result states no longer read reversal markers.
2. A result is identified by its match (#124), yet two reports of one game needed heavy word
   overlap. The same-game rescue: both are the same result state, both name exactly the same pair
   of clubs (a title naming a third club is a round-up, not a game report), and two title
   scorelines must agree.
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.clustering.anchor_enrichment import enrich_article_anchors
from app.clustering.anchor_validators import LexicalFrequencyValidator
from app.clustering.claims import claims_compatible
from app.clustering.contract import ClusterInput
from app.clustering.service import cluster_articles

T0 = datetime(2026, 12, 13, 3, tzinfo=timezone.utc)
_V = LexicalFrequencyValidator()
POR, ATL, DEN = "team:portland_blazers", "team:atlanta_hawks", "team:denver_nuggets"
DENI = "player:deni_avdija"
_SOURCES = ("walla_sport", "ynet_sport", "one_sport", "sport5_sport", "israel_hayom_sport")


def _art(article_id, source, title, hours, subtitle="", entity_ids=(DENI, POR, ATL),
         event_type="match_result"):
    stored, _ = enrich_article_anchors(title, subtitle, _V)
    return ClusterInput(
        id=article_id, source=source, title=title, subtitle=subtitle,
        published_at=T0 + timedelta(hours=hours), sport="basketball", event_type=event_type,
        entity_ids=tuple(entity_ids), primary_competition="comp:nba",
        story_anchors=tuple(s.to_json() for s in stored),
    )


def _background():
    """A realistic night of NBA results: Deni, Portland, "נקודות", "הפסד" are common."""
    words = ("ניצחון", "הפסד", "קלע", "ריבאונדים", "אסיסטים", "שלשות", "מאזן", "מחצית",
             "רבע", "הארכה", "ספסל", "פתיחה", "שיא", "רצף", "קהל", "חוץ", "בית", "יתרון",
             "פיגור", "מהפך")
    return [_art(f"bg{i}", _SOURCES[i % 5], f"דני אבדיה {w}{i} נקודות ופורטלנד {w}",
                 -10 + i * 0.4, subtitle=f"הפסד {w}{i}x הישראלי", entity_ids=(DENI, POR))
            for i, w in enumerate(words)]


def _clusters(*articles):
    ids = {a.id for a in articles}
    result = cluster_articles(list(articles) + _background())
    return [sorted(m for m in c.member_ids if m in ids) for c in result.clusters
            if len(set(c.member_ids) & ids) > 1]


IH = ("israel_hayom_sport", "דאבל דאבל לדני אבדיה: פורטלנד קרסה והפסידה גם לאטלנטה",
      "הבלייזרס הובילו כבר ב-16 מול ההוקס, אבל ראו את היריבה מהמזרח רצה ליתרון 17 משלה "
      "ומנצחת 114:121 • הפסד שלישי ברציפות לישראלי, שקלע 25 נקודות והוסיף 11 אסיסטים")
YNET = ("ynet_sport", "דאבל דאבל של אבדיה לא עזר לפורטלנד, שהפסידה בפעם השלישית ברציפות",
        "הפורוורד הישראלי קלע 23 נקודות, הוסיף 10 אסיסטים ו-6 ריבאונדים, אך זה לא עזר לבלייזרס"
        " - שנוצחה בידי אטלנטה וירדה למאזן 10:15")
ONE = ("one_sport", "דאבל דאבל לאבדיה, פורטלנד נכנעה 121:114 להוקס",
       "הפסד שלישי ברציפות לבלייזרס במשחק בו הישראלי קלע 25 נקודות, הוסיף 11 אסיסטים ו-8 "
       "ריבאונדים והוביל את רשימת הקלעים בקבוצתו")


def test_the_three_reported_game_reports_are_one_card():
    arts = [_art(f"r{i}", src, t, i * 0.5, s) for i, (src, t, s) in enumerate((IH, YNET, ONE))]
    assert _clusters(*arts) == [["r0", "r1", "r2"]]


def test_a_game_collapse_is_not_an_outcome_reversal():
    a = _art("a", *IH[:2], 0, IH[2])
    b = _art("b", *ONE[:2], 1, ONE[2])
    assert claims_compatible(a, b) == (True, "")


def test_a_deal_collapse_still_is():
    a = _art("a", "walla_sport", "העסקה של מכבי עם השחקן קרסה", 0, event_type="signing",
             entity_ids=("team:maccabi_tlv_bb",))
    b = _art("b", "ynet_sport", "מכבי חתמה עם השחקן", 1, event_type="signing",
             entity_ids=("team:maccabi_tlv_bb",))
    assert claims_compatible(a, b)[0] is False


def test_different_games_of_the_same_team_stay_apart():
    a = _art("a", *ONE[:2], 0, ONE[2])
    b = _art("b", "ynet_sport", "פורטלנד ניצחה את דנבר 110:101, אבדיה עם 30", 6,
             "הבלייזרס חזרו לנצח", entity_ids=(DENI, POR, DEN))
    assert _clusters(a, b) == []


def test_a_round_up_naming_a_third_club_is_not_the_game_report():
    a = _art("a", *ONE[:2], 0, ONE[2])
    b = _art("b", "ynet_sport", "אטלנטה גברה על פורטלנד, דנבר ניצחה בבית", 1, "",
             entity_ids=(POR, ATL, DEN))
    assert _clusters(a, b) == []


def test_two_title_scores_must_agree():
    a = _art("a", "one_sport", "פורטלנד נכנעה 121:114 להוקס", 0, "", entity_ids=(POR, ATL))
    b = _art("b", "ynet_sport", "פורטלנד ניצחה את אטלנטה 105:99", 4, "", entity_ids=(POR, ATL))
    assert _clusters(a, b) == []


def test_the_rescue_is_for_result_states_only():
    a = _art("a", *ONE[:2], 0, ONE[2], event_type="news")
    b = _art("b", *YNET[:2], 1, YNET[2], event_type="news")
    assert _clusters(a, b) == []


@pytest.mark.parametrize("title", [
    'שחקני אטלנטה "נהנו להביס את פורטלנד" - ובפורטלנד ענו',      # the result only inside a quote
    "למרות ההפסד, בפורטלנד מחמיאים לאבדיה",                      # despite the loss: a reaction
    "המאמן של פורטלנד: מה השתבש מול אטלנטה",                      # no result in the title
])
def test_a_reaction_to_the_game_is_not_the_game_report(title):
    a = _art("a", *ONE[:2], 0, ONE[2])
    b = _art("b", "ynet_sport", title, 2, "")
    assert _clusters(a, b) == []


def test_a_round_up_naming_a_third_club_in_its_subtitle_is_not_the_game_report():
    a = _art("a", *ONE[:2], 0, ONE[2])
    b = _art("b", "walla_sport", "פורטלנד הפסידה לאטלנטה, הלילה בליגה", 1,
             "וגם: דנבר ניצחה בבית", entity_ids=(POR, ATL, DEN))
    assert _clusters(a, b) == []


def test_gershayim_are_not_a_quotation():
    from app.classification.event_evidence import title_reports_result
    assert title_reports_result('המשבר נמשך: הפועל ת"א נכנעה 74:72 להפועל העמק')
