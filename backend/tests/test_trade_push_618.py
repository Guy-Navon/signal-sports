"""#618: a trade push needs a completed trade whose subject is the followed scope.

``always_push player:deni_avdija × major_trade`` fired on every major_trade row that
named Deni: someone else's trade ("חברו של דני אבדיה ישחק עם..."), a retrospective
("גורם לארה"ב להיזכר בטרייד המפוקפק"), speculation ("הטרייד שיאחד את דני אבדיה...").
In the 30 days to 2026-12-12 all five scored pushes were wrong (Telegram was off).

The fix mirrors the signing/injury severity gate: attention evidence (facts, profile
independent) reports ``completed_trade`` only for a completion verb in the TITLE with no
speculation marker, and a followed person named only as someone's relation ("חברו של X",
"עתידו של X") is not the trade's subject. The engine gates major_trade/star_trade pushes
on it. The stories stay visible at their normal tier.

The fifth wrong push was a venue agreement read as a Maccabi signing ("ההסכם התמוה שעליו
חתמה מכבי ת"א"): an agreement the CLUB signed is not a person's signing.
"""
from datetime import datetime, timezone

import pytest

from app.classification.attention_evidence import attention_evidence
from app.ingestion import ingestion_service
from app.ingestion.adapters.base import RawSourceItem
from app.ingestion.config import get_source_config
from app.models.article import Article
from app.seed.seed_profiles import SEED_PROFILES
from app.services.preference_engine import score_article_v2

DENI = "player:deni_avdija"
MACCABI = "team:maccabi_tlv_bb"


def _profile(user_id):
    return next(p for p in SEED_PROFILES if p.user_id == user_id)


def _article(title, entity_ids, event_type="major_trade", subtitle="", competition="comp:nba"):
    evidence = attention_evidence(title, subtitle, event_type, entity_ids)
    return Article(
        id="t618", source="test", source_display_name="test", url="https://example.com/618",
        title=title, subtitle=subtitle, published_at=datetime.now(timezone.utc),
        sport="basketball", league="NBA", event_type=event_type, importance="high",
        taxonomy_version=1, entity_ids=entity_ids, primary_competition=competition,
        article_competitions=[competition], classification_trace={"attention": evidence},
    )


# The four reported Deni rows (title, subtitle), verbatim from the corpus.
_REPORTED_DENI = [
    ("walla_sport", "https://sports.walla.co.il/item/3876965",
     "הטרייד על מוראנט הצליח, אבל עלול לסבך את עתידו של דני אבדיה",
     "בארצות הברית מרוצים מההשפעה של הרכז שהגיע מממפיס, אך חוששים מההשלכות הכלכליות. "
     "וגם: המועמד החדש לחזק את הבלייזרס"),
    ("walla_sport", "https://sports.walla.co.il/item/3877508",
     'טוב מאי פעם: דני אבדיה גורם לארה"ב להיזכר בטרייד המפוקפק',
     'בארה"ב מנתחים את השדרוג שהפך את הישראלי לקטלני מתמיד, משווים אותו ללברון ג\'יימס '
     'ותוהים שוב כיצד וושינגטון ויתרה על כוכב שמחזיק ב"חוזה הכי טוב ב-NBA"'),
    ("israel_hayom_sport", "https://www.israelhayom.co.il/sport/world-basketball/article/21924089",
     'הטרייד שיאחד את דני אבדיה עם חברו מוושינגטון: "תרומה ממשית"',
     "בארצות הברית המשיכו לעסוק בעתידו של סקוט הנדרסון ומצאו עבורו תמורה שמוכרת לישראלי "
     'מתקופתו בוויזארדס: "יספק עומק אמין בעמדות הפורוורד"'),
    ("israel_hayom_sport", "https://www.israelhayom.co.il/sport/world-basketball/article/22043794",
     "טרייד ענק ב-NBA: חברו של דני אבדיה ישחק עם דני וולף ובן שרף",
     "שעה קלה אחרי המשחק ביניהן, ברוקלין נטס וניו אורלינס פליקנס השלימו מהלך גדול • "
     "מייקל פורטר ג'וניור עזב, ובתמורה הגיעו ג'ורדן פול וטריי מרפי"),
]


@pytest.mark.parametrize("source,url,title,subtitle", _REPORTED_DENI)
@pytest.mark.parametrize("user_id", ["guy", "casual_deni_fan"])
def test_reported_deni_rows_do_not_push(user_id, source, url, title, subtitle):
    article, _, _ = ingestion_service._normalise(
        RawSourceItem(source_id=source, url=url, title=title, published_at=None, summary=subtitle),
        get_source_config(source), llm_available=False,
    )
    assert article.classification_trace["attention"]["development"] != "completed_trade"
    decision = score_article_v2(article, _profile(user_id)).decision
    assert decision != "push"
    assert decision != "hidden"  # still a Deni story, shown at its normal tier


@pytest.mark.parametrize("title", [
    "רשמי: דני אבדיה נסחר לקבוצה חדשה ב-NBA",
    "דני אבדיה הועבר לפורטלנד בטרייד",
    "Deni Avdija traded to Portland",
])
@pytest.mark.parametrize("user_id", ["guy", "casual_deni_fan"])
def test_a_completed_deni_trade_still_pushes(user_id, title):
    article = _article(title, [DENI])
    assert article.classification_trace["attention"] == {
        "development": "completed_trade", "subject_entity_ids": [DENI]}
    assert score_article_v2(article, _profile(user_id)).decision == "push"


@pytest.mark.parametrize("title,development", [
    # someone else is traded; Deni is named only as the trader's relation
    ("חברו של דני אבדיה נסחר לברוקלין", "completed_trade"),
    ("עתידו של דני אבדיה: פורטלנד העבירה את מוראנט בטרייד", "completed_trade"),
    # speculation, plans, rumours
    ("גם דני אבדיה קשור: פורטלנד תעביר את ג'ה מוראנט בטרייד נוסף?", "speculative_trade"),
    ("דיווח: דני אבדיה עשוי לעבור לניו יורק בטרייד", "speculative_trade"),
    # no completion verb at all
    ('"פורטלנד הייתה צריכה לבנות על דני אבדיה, העתיד שלו בקבוצה הסתבך"', "routine_or_uncertain"),
])
def test_deni_is_not_the_traded_subject(title, development):
    article = _article(title, [DENI])
    attention = article.classification_trace["attention"]
    assert attention["development"] == development
    assert DENI not in attention["subject_entity_ids"] or development != "completed_trade"
    assert score_article_v2(article, _profile("casual_deni_fan")).decision not in ("push", "hidden")


def test_stored_trade_row_without_trade_evidence_does_not_push():
    """Rows stored before #618 carry ``other_event`` for trades: stored facts don't move,
    so they keep their tier and lose only the push."""
    article = _article("טרייד ענק ב-NBA: חברו של דני אבדיה ישחק עם דני וולף ובן שרף", [DENI])
    article.classification_trace = {
        "attention": {"development": "other_event", "subject_entity_ids": [DENI]}}
    result = score_article_v2(article, _profile("casual_deni_fan"))
    assert result.decision not in ("push", "hidden")
    assert any(c["step"] == "push_severity" for c in result.contributions)


@pytest.mark.parametrize("title,pushes", [
    ("בלוקבאסטר: לייקרס וסאנס השלימו עסקת טרייד ענקית", True),
    ("לברון ג'יימס עשוי לעבור לגולדן סטייט בטרייד?", False),
])
def test_nba_star_trade_rule_needs_a_completed_trade(title, pushes):
    article = _article(title, ["team:la_lakers"], event_type="star_trade")
    assert (score_article_v2(article, _profile("guy")).decision == "push") is pushes


def test_club_signed_agreement_is_not_a_signing_push():
    title = 'משחק ביתי עם רוב ביציעים ליריבה: ההסכם התמוה שעליו חתמה מכבי ת"א'
    subtitle = ("הצהובים יפגשו ביום שלישי הקרוב בקפריסין את אלופת היורוליג, אולימפיאקוס (19:00), "
                "במשחק שאמור להיות ביתי - אך בעקבות סיכום לפיו האלופה הישראלית מחויבת למכור "
                "1,500 כרטיסים לקהל מקומי")
    article, _, _ = ingestion_service._normalise(
        RawSourceItem(source_id="ynet_sport",
                      url="https://www.ynet.co.il/sport/israelibasketball/article/b1r6xwdame",
                      title=title, published_at=None, summary=subtitle),
        get_source_config("ynet_sport"), llm_available=False,
    )
    assert article.event_type != "signing"
    assert MACCABI in article.entity_ids
    assert score_article_v2(article, _profile("guy")).decision not in ("push", "hidden")


@pytest.mark.parametrize("title", [
    'הרכז קמאר בולדווין חתם במכבי ת"א',
    'רשמי: הסנטר חתם במכבי ת"א לשלוש שנים',
])
def test_a_player_signing_with_maccabi_still_pushes(title):
    article, _, _ = ingestion_service._normalise(
        RawSourceItem(source_id="ynet_sport", url="https://www.ynet.co.il/sport/x",
                      title=title, published_at=None, summary="כדורסל, יורוליג"),
        get_source_config("ynet_sport"), llm_available=False,
    )
    assert article.event_type == "signing"
    assert score_article_v2(article, _profile("guy")).decision == "push"
