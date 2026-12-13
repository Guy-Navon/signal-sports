"""scripts/apply_618_club_agreement_row.py: the id-listed correction of the stored #618 row.

#618 taught `signing` evidence that "(ה)הסכם ... שעליו חתמה מכבי" is an agreement the club
signed. The stored row keeps `signing` (and its push) until corrected; the script re-runs the
deterministic ingestion path on that one id and writes only the event fields and the trace's
`event` and `attention` blocks. Everything else must reproduce exactly, or the row is refused.
"""

import importlib.util
from pathlib import Path

from app.ingestion import ingestion_service
from app.ingestion.adapters.base import RawSourceItem
from app.ingestion.config import get_source_config

_SPEC = importlib.util.spec_from_file_location(
    "apply_618", Path(__file__).resolve().parents[1] / "scripts" / "apply_618_club_agreement_row.py"
)
apply_618 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(apply_618)

VENUE = 'משחק ביתי עם רוב ביציעים ליריבה: ההסכם התמוה שעליו חתמה מכבי ת"א'
VENUE_SUB = ("הצהובים יפגשו ביום שלישי הקרוב בקפריסין את אלופת היורוליג, אולימפיאקוס (19:00), "
             "במשחק שאמור להיות ביתי - אך בעקבות סיכום לפיו האלופה הישראלית מחויבת למכור "
             "1,500 כרטיסים לקהל מקומי")


def _stored(title=VENUE, subtitle=VENUE_SUB, **overrides):
    """The row as the corpus stores it: ingested, then given its pre-#618 facts."""
    item = RawSourceItem(source_id="ynet_sport", url="https://example.test/a/1", title=title,
                         published_at=None, summary=subtitle)
    article, _, _ = ingestion_service._normalise(item, get_source_config("ynet_sport"))
    article.id = "rss_test"
    trace = dict(article.classification_trace or {})
    trace["attention"] = {"development": "agreement_or_completion",
                          "subject_entity_ids": ["team:maccabi_tlv_bb"]}
    fields = {"event_type": "signing", "event_certainty": "confirmed", "importance": "high",
              "classification_trace": trace}
    fields.update(overrides)
    return article.model_copy(update=fields)


def test_club_agreement_stored_as_signing_is_corrected():
    plan = apply_618.plan_correction(_stored())
    assert plan["before"]["event_type"] == "signing"
    assert plan["after"]["event_type"] != "signing"
    trace = plan["after"]["classification_trace"]
    assert trace["event"]["correction"] == {"issue": 618, "previous_event": "signing"}
    assert trace["attention"]["development"] != "agreement_or_completion"


def test_only_event_fields_are_written():
    plan = apply_618.plan_correction(_stored())
    assert set(plan["after"]) == {"event_type", "event_certainty", "importance", "tags",
                                  "classification_trace"}


def test_a_real_signing_is_left_alone():
    assert apply_618.plan_correction(_stored('הרכז קמאר בולדווין חתם במכבי ת"א', "")) is None


def test_a_row_that_is_not_a_stored_signing_is_left_alone():
    assert apply_618.plan_correction(_stored(event_type="news")) is None


def test_a_row_whose_other_facts_would_change_is_refused():
    plan = apply_618.plan_correction(_stored(sport="football"))
    assert plan["refused"] == "sport"


def test_the_id_list_is_the_one_reviewed_row():
    assert apply_618.IDS == ("rss_1b576704f66dc5878d8b",)
