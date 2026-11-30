"""#584 point 1: live/in-play exclusion is decided by the TITLE's live position only.

The old rule excluded any article whose title OR subtitle contained "מחצית",
"שידור חי", "לייב" or a standalone "חי". Finished reports recount the halves
("נפצע בסוף המחצית הראשונה"), so on 2026-11-30 eight of the Deni Avdija injury
reports never reached the matcher and the story showed as separate cards. The
same substring missed the actual live tickers ("רבע 1, 06:16: ...", "דקה 5: ..."),
which then clustered with each other.

A live snapshot is now what the owner's live-ticker rule calls one
(classification/live_score.py), plus the live-position marker without a fixture
scoreline ("מחצית: מכבי תל אביב מובילה 40:52 על ריאל מדריד").
"""

from datetime import datetime, timedelta, timezone

import pytest

from app.clustering.config import DEFAULT_CONFIG as CFG
from app.clustering.contract import ClusterInput
from app.clustering.event_states import is_in_play
from app.clustering.service import cluster_articles

BASE = datetime(2026, 11, 30, 0, 0, tzinfo=timezone.utc)


class TestLiveSnapshotsStayExcluded:
    @pytest.mark.parametrize("title", [
        # the frozen fixture cases (clustering_cases.json, excluded_from_candidacy)
        "שוויץ - קולומביה 0:0 (מחצית)",
        "חי מהמונדיאל: שווייץ - קולומביה 0:0",
        "מחצית: שווייץ - קולומביה 0:0",
        "חי מרבע גמר המונדיאל: ספרד - בלגיה 1:1",
        "חי מרבע הגמר, מחצית: ספרד - בלגיה 1:1",
        # live position without a fixture scoreline
        "מחצית: מכבי תל אביב מובילה 40:52 על ריאל מדריד",
        "חי, מחצית ראשונה: מכבי פ\"ת - הפועל ת\"א",
        "חי, רבע ראשון: מכבי ת\"א - הפועל ת\"א",
        # live tickers the old substring rule missed (they clustered with each other)
        "רבע 1, 06:16: הפועל חולון - גליל עליון 9:9",
        "רבע 3, 06:23: קריית אתא - מכבי אשדוד 59:34",
        "רבע ראשון: פרטיזן בלגרד - מכבי ת\"א 00:00",
        "דקה 5: בני יהודה - אחי נצרת 0:0",
    ])
    def test_live_title_is_in_play(self, title):
        assert is_in_play(title)


class TestFinishedReportsAreNotInPlay:
    @pytest.mark.parametrize("title,subtitle", [
        # the halves recounted in the subtitle of a finished report (all 2026-11-30)
        ("סיבה לדאגה? דני אבדיה נפצע בניצחון הדרמטי של פורטלנד",
         "פחות משתי דקות למחצית, הכוכב הישראלי ספג ברך לירך הימנית, ירד לחדר ההלבשה ולא חזר לשחק."),
        ("צפו: רגע הפציעה של דני אבדיה מול ניו אורלינס",
         "פורטלנד עדכנה לגבי מצבו של הכוכב הישראלי, שלא חזר למחצית השנייה"),
        ("כמה חבל: מכבי נכנעה לאולימפיאקוס בתום דרמת ענק",
         "בחצי הראשון, נתנו מחצית שנייה נהדרת"),
        # "מחצית" in the title of a story about a finished match
        ("דרמת העונה באירופה: המשחק נגמר ב-5:6 משוגע אחרי 0:0 במחצית", ""),
        ("עם בליץ במחצית השנייה: 0:4 ליובנטוס על ונציה", ""),
        ("\"אבדיה ניסה לרוץ במהלך המחצית, אך סבל מכאב\"", ""),
        ("קשיים כלכליים ונפשיים: מחצית מהכדורגלניות בעולם שוקלות לפרוש", ""),
        # a news event that happened on air is not a match in progress
        ("בדמעות, בשידור חי: ברק בכר התפטר ממכבי חיפה", ""),
        # "לייב" inside a name
        ("וראסנה קילל את צוות השיפוט, לייבוביץ' חס עליו", ""),
        # a broadcast line ahead of kickoff
        ("15:30, חי בספורט4: גלוך בהרכב אייאקס מול דן האח", ""),
    ])
    def test_not_in_play(self, title, subtitle):
        assert not is_in_play(title, subtitle)


def _anchor(key, source="title"):
    return {"anchor": key, "role": "unknown", "source": source,
            "validator_id": "taxonomy", "reason_code": "canonical_taxonomy"}


def _injury(_id, source, title, subtitle, hours, ents):
    return ClusterInput(
        id=_id, source=source, title=title, subtitle=subtitle,
        published_at=BASE + timedelta(hours=hours), sport="basketball",
        event_type="injury", event_certainty="probable",
        entity_ids=tuple(ents),
        story_anchors=tuple(_anchor(e) for e in ents),
    )


AVDIJA = "player:deni_avdija"
POR = "team:portland_blazers"
NOP = "team:new_orleans_pelicans"

# The five sources' reports of the injury, as stored on 2026-11-30 (subtitles trimmed).
INJURY_REPORTS = [
    _injury("s5", "sport5_sport",
            "דני אבדיה נפצע, ניצחון 109:112 דרמטי לפורטלנד על ניו אורלינס", "",
            0.0, (NOP, AVDIJA, POR)),
    _injury("ih", "israel_hayom_sport",
            "אבדיה נפצע וירד: פורטלנד מחקה פיגור של 15 נקודות וניצחה את ניו אורלינס",
            "דני, הקלע המוביל של הבלייזרס, ספג מכה בירך הימנית בסוף המחצית הראשונה ולא חזר לשחק",
            0.2, (NOP, POR, AVDIJA)),
    _injury("yn", "ynet_sport",
            "סיבה לדאגה? דני אבדיה נפצע בניצחון הדרמטי של פורטלנד",
            "פחות משתי דקות למחצית, הכוכב הישראלי ספג ברך לירך הימנית, ירד לחדר ההלבשה ולא חזר לשחק",
            2.5, (AVDIJA, POR)),
    _injury("one", "one_sport",
            "דני אבדיה נפצע, פורטלנד ניצחה את הפליקנס",
            "הכוכב הישראלי רשם 7 נקודות ב-15 דקות ולאחר מכן נפגע ברגלו",
            4.2, (AVDIJA, POR, NOP)),
    _injury("wl", "walla_sport",
            "דני אבדיה נפצע, פורטלנד חזרה מפיגור 15 וניצחה",
            "הישראלי נפצע הלילה בסיום המחצית הראשונה בניצחון 109:112 על ניו אורלינס, "
            "לא חזר לשחק במחצית השנייה",
            4.5, (AVDIJA, POR)),
]


class TestAvdijaInjuryIsOneStory:
    def test_no_report_is_excluded_as_live(self):
        result = cluster_articles(INJURY_REPORTS, CFG)
        assert result.excluded_ids == []

    def test_the_five_sources_form_one_cluster(self):
        result = cluster_articles(INJURY_REPORTS, CFG)
        assert len(result.clusters) == 1
        assert set(result.clusters[0].member_ids) == {"s5", "ih", "yn", "one", "wl"}

    def test_a_half_time_snapshot_of_the_game_still_stays_out(self):
        snapshot = ClusterInput(
            id="ht", source="sport5_sport",
            title="מחצית: ניו אורלינס - פורטלנד 55:52",
            published_at=BASE - timedelta(hours=1), sport="basketball",
            event_type="injury", event_certainty="probable",
            entity_ids=(AVDIJA, POR, NOP),
            story_anchors=tuple(_anchor(e) for e in (AVDIJA, POR, NOP)),
        )
        result = cluster_articles([snapshot, *INJURY_REPORTS], CFG)
        assert "ht" in result.excluded_ids
        assert "ht" not in result.clustered_article_ids
