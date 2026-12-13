"""scripts/apply_to_wins_row.py: the id-listed correction of the stored "לניצחונות" row."""

import importlib.util
from pathlib import Path

from app.ingestion import ingestion_service
from app.ingestion.adapters.base import RawSourceItem
from app.ingestion.config import get_source_config

_SPEC = importlib.util.spec_from_file_location(
    "apply_to_wins", Path(__file__).resolve().parents[1] / "scripts" / "apply_to_wins_row.py")
apply_to_wins = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(apply_to_wins)

TITLE = "מהצמדים הטובים ב-NBA: דני אבדיה ודמיאן לילארד בטופ 8"
SUB = ("שני כוכבי פורטלנד מקדימים גם את שיי גילג'ס-אלכסנדר ואג'יי מיטשל בדירוג שבוחן תרומה "
       "לניצחונות. ויקטור וומבניאמה ודילן הארפר בפסגה, ובינתיים הבלייזרס מרגישים היטב")


def _stored(title=TITLE, subtitle=SUB, **overrides):
    item = RawSourceItem(source_id="ynet_sport", url="https://example.test/a/1", title=title,
                         published_at=None, summary=subtitle)
    article, _, _ = ingestion_service._normalise(item, get_source_config("ynet_sport"))
    article.id = "rss_test"
    fields = {"event_type": "match_result", "event_certainty": "probable"}
    fields.update(overrides)
    return article.model_copy(update=fields)


def test_the_ranking_row_stored_as_a_result_is_corrected():
    plan = apply_to_wins.plan_correction(_stored())
    assert plan["before"]["event_type"] == "match_result"
    assert plan["after"]["event_type"] == "news"
    assert plan["after"]["classification_trace"]["event"]["correction"]["previous_event"] == "match_result"


def test_a_real_result_is_left_alone():
    assert apply_to_wins.plan_correction(_stored("פורטלנד ניצחה את סן אנטוניו 110:101", "")) is None


def test_a_row_whose_other_facts_would_change_is_refused():
    assert apply_to_wins.plan_correction(_stored(sport="football"))["refused"] == "sport"


def test_the_id_list_is_the_one_reviewed_row():
    assert apply_to_wins.IDS == ("rss_46db23c201063c80a196",)
