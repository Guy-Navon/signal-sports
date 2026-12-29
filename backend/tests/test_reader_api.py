"""The read-only API for one external client (#695, docs/READER_API.md)."""

import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from app.core import security_deps
from app.db.database import SessionLocal
from app.db.orm_models import ArticleRow, GameResultRow, ResultsProviderHealthRow
from app.models.article import Article
from app.repositories import article_repository, game_result_repository
from app.results.models import NormalizedGame

TOKEN = "reader-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
MACCABI = "team:maccabi_tlv_bb"
NOW = datetime.now(timezone.utc)
EUROLEAGUE = "comp:euroleague"


@pytest.fixture(autouse=True)
def _reader(client, monkeypatch):
    monkeypatch.setenv("READER_TOKEN_SHA256", hashlib.sha256(TOKEN.encode()).hexdigest())
    security_deps._reader_limiter.reset()
    with SessionLocal() as session:  # other tests leave health rows and ingested articles behind
        session.query(ResultsProviderHealthRow).delete()
        session.query(ArticleRow).filter(ArticleRow.id.like("rss_%")).delete()
        session.commit()
    yield
    with SessionLocal() as session:
        session.query(ResultsProviderHealthRow).delete()
        session.query(ArticleRow).filter(ArticleRow.id.like("rss_reader_%")).delete()
        session.query(GameResultRow).filter(GameResultRow.external_id.like("reader_%")).delete()
        session.commit()


def add_game(name, hours, *, status="scheduled", score=(None, None), provider="fake",
             competition=EUROLEAGUE, home_id=MACCABI, start=None):
    start = start or NOW + timedelta(hours=hours)
    with SessionLocal() as session:
        game_result_repository.upsert(session, NormalizedGame(
            provider=provider, external_id=f"reader_{name}", competition_id=competition,
            sport="basketball", status=status, start_time=start.isoformat(),
            home_team_name="Maccabi Tel Aviv", away_team_name="Example BC", home_team_id=home_id,
            home_score=score[0], away_score=score[1]))
        session.commit()


def add_success(provider, hours_ago, competition=EUROLEAGUE):
    at = (NOW - timedelta(hours=hours_ago)).isoformat()
    with SessionLocal() as session:
        session.add(ResultsProviderHealthRow(
            provider=provider, competition_id=competition, last_success_at=at))
        session.commit()
    return at


def add_article(name, hours_ago, **values):
    fields = dict(
        id=f"rss_reader_{name}", source="ynet_sport", source_display_name="Ynet",
        url=f"https://example.com/{name}", title=name, sport="basketball",
        published_at=NOW - timedelta(hours=hours_ago), event_type="news", importance="medium",
        primary_competition="comp:euroleague", entity_ids=[MACCABI],
        classification_trace={"secret": 1}, classification_reason="internal")
    with SessionLocal() as session:
        article_repository.insert(session, Article(**{**fields, **values}))


def games(client, **params):
    response = client.get("/api/reader/games", params=params, headers=AUTH)
    assert response.status_code == 200, response.text
    return response.json()["games"]


def articles(client, **params):
    response = client.get("/api/reader/articles", params=params, headers=AUTH)
    assert response.status_code == 200, response.text
    return response.json()


# ── Access ────────────────────────────────────────────────────────────────────

PATHS = ("/api/reader/games", "/api/reader/articles")


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("value", ["", "short"])
def test_without_a_configured_token_the_routes_do_not_exist(client, monkeypatch, path, value):
    monkeypatch.setenv("READER_TOKEN_SHA256", value)
    assert client.get(path, headers=AUTH).status_code == 404


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("header", [
    None, "Bearer", "Bearer wrong", f"Basic {TOKEN}",
    # The stored hash is not itself a credential.
    f"Bearer {hashlib.sha256(TOKEN.encode()).hexdigest()}",
])
def test_only_the_token_opens_them(client, path, header):
    headers = {"Authorization": header} if header else {}
    assert client.get(path, headers=headers).status_code == 401


def test_sessions_and_the_bypass_do_not_open_them(admin_client, user_client, client, monkeypatch):
    for path in PATHS:
        assert admin_client.get(path).status_code == 401
        assert user_client.get(path).status_code == 401
    monkeypatch.setenv("ALLOW_INSECURE_AUTH_BYPASS", "true")
    assert client.get(PATHS[0]).status_code == 401


@pytest.mark.parametrize("path", [
    "/api/articles", "/api/me/profile", "/api/results/guy", "/api/profiles", "/api/ingest/runs"])
def test_the_token_opens_nothing_else(client, path):
    assert client.get(path, headers=AUTH).status_code == 401


@pytest.mark.parametrize("path", PATHS)
def test_there_is_nothing_to_write(client, path):
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert client.request(method, path, headers=AUTH).status_code == 405


def test_wrong_tokens_do_not_use_up_the_clients_share(client):
    for _ in range(security_deps.READER_RATE_LIMIT_PER_MINUTE + 5):
        client.get(PATHS[0], headers={"Authorization": "Bearer wrong"})
    codes = [client.get(PATHS[0], headers=AUTH).status_code
             for _ in range(security_deps.READER_RATE_LIMIT_PER_MINUTE + 1)]
    assert (codes[0], codes[-2], codes[-1]) == (200, 200, 429)


@pytest.mark.parametrize("path", PATHS)
def test_one_request_at_a_time_so_the_apps_users_do_not_wait(client, path):
    with security_deps._reader_slot:
        busy = client.get(path, headers=AUTH)
        assert (busy.status_code, busy.headers["Retry-After"]) == (429, "2")
        assert client.get(path).status_code == 401  # a stranger is not told that it is busy
    assert client.get(path, headers=AUTH).status_code == 200


def test_the_place_is_free_again_after_any_ending(client, monkeypatch):
    def broken(*_, **__):
        raise RuntimeError("stored data")

    assert client.get(PATHS[0], params={"limit": 0}, headers=AUTH).status_code == 422
    assert not security_deps._reader_slot.locked()
    with monkeypatch.context() as patch:
        patch.setattr(article_repository, "get_rss_articles", broken)
        with pytest.raises(RuntimeError):
            client.get(PATHS[1], headers=AUTH)
    assert not security_deps._reader_slot.locked()


# ── Games ─────────────────────────────────────────────────────────────────────

def test_games_around_now_in_order_with_what_is_known(client):
    add_game("done", -20, status="final", score=(88, 80))
    add_game("next", 30)
    add_game("old", -24 * 5, status="final", score=(1, 2))
    add_game("far", 24 * 10)
    done, upcoming = games(client, team=MACCABI)
    assert (done["status"], done["home"]["score"], done["away"]["score"]) == ("final", 88, 80)
    assert done["home"]["name_he"] == "מכבי תל אביב"
    assert (done["away"]["id"], done["away"]["name_he"]) == (None, None)
    assert done["competition"]["en"] == "EuroLeague"
    assert (upcoming["status"], upcoming["home"]["score"], upcoming["overdue"]) == (
        "scheduled", None, False)
    assert upcoming["synced_at"]


def test_a_game_that_should_have_ended_says_its_result_is_missing(client):
    add_game("stuck", -6)
    add_game("playing", -1, status="live", score=(40, 41))
    assert [g["overdue"] for g in games(client, team=MACCABI)] == [True, False]


def test_only_the_provider_that_serves_a_competition_is_read(client):
    add_game("served", 1)
    add_game("other", 1, provider="thesportsdb")
    assert [g["source"] for g in games(client, team=MACCABI)] == ["fake"]


def test_a_stale_provider_is_replaced_by_its_fallback_as_in_the_app(client, monkeypatch):
    monkeypatch.setenv("RESULTS_PROVIDER_ROUTES", "comp:euroleague=euroleague")
    add_game("routed", -20, provider="euroleague")
    add_game("fallback", -20, status="final", score=(90, 80))
    add_success("euroleague", 30)
    add_success("fake", 0)
    [game] = games(client, team=MACCABI)
    assert (game["source"], game["status"], game["home"]["score"]) == ("fake", "final", 90)


# How each provider stores a game whose hour it does not know, and the same day with an hour.
@pytest.mark.parametrize("provider, midnight", [
    ("winner", datetime(2026, 12, 27, 22, tzinfo=timezone.utc)),  # 00:00 in Israel
    ("thesportsdb", datetime(2026, 12, 28, tzinfo=timezone.utc)),
])
def test_a_game_without_a_known_hour_is_never_overdue(client, monkeypatch, provider, midnight):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 28, 18, tzinfo=timezone.utc)

    monkeypatch.setattr("app.api.routes_reader.datetime", Clock)
    monkeypatch.setenv("RESULTS_PROVIDER_ROUTES", f"comp:ibl={provider}")
    monkeypatch.setenv("RESULTS_PROVIDER_STALE_HOURS", "0")
    ibl = {"provider": provider, "competition": "comp:ibl", "status": "unknown"}
    add_game("no_hour", 0, start=midnight, **ibl)
    add_game("hour", 0, start=midnight + timedelta(hours=10), **ibl)
    add_game("day_before", 0, start=midnight - timedelta(days=1), **ibl)
    found = [(g["time_known"], g["overdue"]) for g in games(client, team=MACCABI, days_back=1)]
    assert found == [(False, False), (False, False), (True, True)]
    # Its day is not over, so it still belongs to "from now on".
    assert [g["time_known"] for g in games(client, team=MACCABI, days_back=0)] == [False]


def test_no_games_is_told_apart_from_no_data(client, monkeypatch):
    at = add_success("fake", 3)

    def answer(**params):
        response = client.get(PATHS[0], params=params, headers=AUTH)
        assert response.status_code == 200, response.text
        return response.json()

    body = answer(competition=[EUROLEAGUE, "comp:nba", EUROLEAGUE], team="team:nobody")
    assert (body["results_enabled"], body["games"]) == (True, [])
    assert body["competitions"] == [
        {"id": EUROLEAGUE, "he": "יורוליג", "en": "EuroLeague", "source": "fake",
         "last_success_at": at},
        {"id": "comp:nba", "he": "NBA", "en": "NBA", "source": "fake", "last_success_at": None}]
    # Without a filter: everything that is collected.
    monkeypatch.setenv("RESULTS_COMPETITIONS", "comp:nba,comp:ibl")
    assert [c["id"] for c in answer()["competitions"]] == ["comp:nba", "comp:ibl"]
    monkeypatch.setenv("RESULTS_ENABLED", "false")
    body = answer()
    assert (body["results_enabled"], body["competitions"], body["games"]) == (False, [], [])


def test_games_are_filtered_and_limited_to_the_nearest(client):
    add_game("nba", 1, competition="comp:nba", home_id=None)
    add_game("a", -40)
    add_game("b", 2)
    add_game("c", 100)
    assert len(games(client, competition="comp:euroleague")) == 3
    assert len(games(client, competition=["comp:euroleague", "comp:nba"])) == 4
    [nearest] = games(client, team=MACCABI, limit=1)
    assert nearest["start_time"] == (NOW + timedelta(hours=2)).isoformat()


@pytest.mark.parametrize("params", [{"days_back": 15}, {"days_ahead": 99}, {"limit": 0}])
def test_windows_are_bounded(client, params):
    assert client.get(PATHS[0], params=params, headers=AUTH).status_code == 422


# ── Articles ──────────────────────────────────────────────────────────────────

def test_articles_are_recent_real_and_carry_only_public_fields(client):
    add_article("fresh", 1)
    add_article("stale", 50)
    body = articles(client, entity=MACCABI)
    [only] = body["articles"]
    assert (only["title"], only["entities"][0]["en"]) == ("fresh", "Maccabi Tel Aviv")
    assert only["url"] == "https://example.com/fresh"
    assert set(only) == {
        "id", "title", "subtitle", "language", "source", "url", "published_at", "sport",
        "competitions", "entities", "event_type", "event_certainty", "importance", "also_in"}


def test_a_sample_article_is_never_news(client):
    with SessionLocal() as session:
        article_repository.insert(session, Article(
            id="reader_sample", source="ynet_sport", source_display_name="Ynet",
            url="https://example.com/sample", title="sample", sport="basketball",
            published_at=NOW, event_type="news", importance="medium", entity_ids=["team:reader_sample"]))
    try:
        assert articles(client, entity="team:reader_sample")["articles"] == []
    finally:
        with SessionLocal() as session:
            session.query(ArticleRow).filter(ArticleRow.id == "reader_sample").delete()
            session.commit()


def test_one_story_is_one_entry_with_its_other_sources(client):
    add_article("first", 3, cluster_id="story")
    add_article("second", 1, cluster_id="story", source_display_name="Walla")
    add_article("untagged", 0.5, cluster_id="story", entity_ids=[])
    add_article("alone", 2)
    body = articles(client, entity=MACCABI)
    assert [a["title"] for a in body["articles"]] == ["second", "alone"]
    assert [s["url"] for s in body["articles"][0]["also_in"]] == [
        "https://example.com/untagged", "https://example.com/first"]


def test_articles_filter_by_competition_and_say_how_many_are_left(client):
    # An id of its own: other tests leave articles in the shared database.
    mine = {"entity_ids": ["team:reader_test"]}
    add_article("euro", 1, **mine)
    add_article("also", 2, primary_competition=None, article_competitions=["comp:euroleague"], **mine)
    add_article("nba", 1, primary_competition="comp:nba", **mine)

    def found(**params):
        body = articles(client, entity="team:reader_test", **params)
        return [a["title"] for a in body["articles"]], body["more"]

    assert found(competition="comp:euroleague", limit=1) == (["euro"], 1)
    assert found(competition="comp:nba") == (["nba"], 0)


def test_a_published_time_with_an_offset_is_compared_as_an_instant(client):
    israel, now = timezone(timedelta(hours=2)), datetime.now(timezone.utc)
    add_article("inside", 0, published_at=(now - timedelta(minutes=50)).astimezone(israel))
    add_article("outside", 0, published_at=(now - timedelta(minutes=70)).astimezone(israel))
    assert [a["title"] for a in articles(client, entity=MACCABI, hours=1)["articles"]] == ["inside"]
