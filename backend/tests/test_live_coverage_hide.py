"""Live coverage never reaches the feed, with or without a score (2026-12-13).

The owner rule (2026-11-16) hides live score updates ("רבע 3, 06:23: X - Y 59:34"). Sport5's
live-tracker links carry no score ("חי, לחצו למעקב: פורטלנד (אבדיה) - אטלנטה") and reached the
feed, as did live headlines without a score ("חי, רבע ראשון: מכבי ת"א - הפועל ת"א"). A title that
OPENS as live coverage ("חי," / "חי:") or invites to follow live ("לחצו למעקב") is now hidden too.
Broadcast announcements keep their place: they are schedules, not live coverage.
"""
import pytest

from app.classification.live_score import is_live_coverage
from app.models.article import Article
from app.seed.seed_profiles import SEED_PROFILES
from app.services.preference_engine import score_article_v2
from app.services.relevance_engine import score_article

LIVE_COVERAGE = [
    "חי, לחצו למעקב: פורטלנד (אבדיה) - אטלנטה",
    "לחצו למעקב: אבדיה ופורטלנד מול יוטה בבית",
    "רבע גמר הגביע. לחצו למעקב: דני אבדיה ופורטלנד מול ממפיס",
    "לחצו למעקב חי: צ`לסי - ליברפול 0:1",
    'חי, רבע ראשון: מכבי ת"א - הפועל ת"א',
    "חי, המשחק הופסק: בשיקטאש - הפועל באר-שבע 0:0",
    "חי: צוקרמן ושימנוב - ששקו ודומיניקו 2:2",
    "רבע 3, 06:23: קריית אתא - מכבי אשדוד 59:34",   # the original rule still holds
]

NOT_LIVE = [
    "14:00, חי בספורט2: דניאל פרץ בהרכב סאות'המפטון בדרבי",
    "ב-11:00: שידור חי מהגרלת סיבוב ח' בגביע, ליגת העל מצטרפת",
    "דני אבדיה חי את החלום: 33 נקודות מול סן אנטוניו",
    "סיום: מכבי תל אביב - הפועל ירושלים 88:80",
    "מכבי תל אביב ניצחה את הפועל ירושלים 88:80",
    "",
]


@pytest.mark.parametrize("title", LIVE_COVERAGE)
def test_live_coverage_is_detected(title):
    assert is_live_coverage(title)


@pytest.mark.parametrize("title", NOT_LIVE)
def test_stories_and_broadcast_announcements_are_not(title):
    assert not is_live_coverage(title)


@pytest.mark.parametrize("engine", [score_article_v2, score_article])
@pytest.mark.parametrize("user_id", ["guy", "casual_deni_fan"])
def test_the_reported_tracker_link_is_hidden_for_every_profile(engine, user_id):
    from datetime import datetime, timezone
    article = Article(
        id="t", source="sport5_sport", source_display_name="t", url="https://example.com/t",
        title="חי, לחצו למעקב: פורטלנד (אבדיה) - אטלנטה", published_at=datetime.now(timezone.utc),
        sport="basketball", league="NBA", event_type="news", importance="high", taxonomy_version=1,
        entity_ids=["player:deni_avdija", "team:portland_blazers", "team:atlanta_hawks"],
        primary_competition="comp:nba", article_competitions=["comp:nba"],
    )
    profile = next(p for p in SEED_PROFILES if p.user_id == user_id)
    assert engine(article, profile).decision == "hidden"
