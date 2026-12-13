"""Detect live in-game score updates ("ticker lines") by their title.

Owner rule (2026-11-16): a headline such as
"רבע 3, 06:23: קריית אתא - מכבי אשדוד 59:34" never appears in the feed. It is a
snapshot of a match in progress, superseded minutes later, and the results page
already carries the score.

A title is a live update when it has BOTH:

* a fixture scoreline — "TeamA - TeamB N:M" (the " - " separator before the
  score is what separates it from "אחרי 0:0 במחצית" in a real story), and
* a live marker in the house positions the Israeli sources use: a prefix that
  ends with a colon ("רבע 3, 06:23:", "דקה 36:", "מחצית ראשונה:", "חי, רבע
  ראשון:", "חי מהיורוליג:", "חי בספורט1:"), or a parenthesised period suffix
  ("(רבע 1)", "(מחצית)", "(מחצית 1)").

Final results ("סיום: ...", "X ניצחה את Y 88:80") are deliberately not matched.
This complements `_LIVE_SCORELINE` in event_evidence.py, which accepts the same
genre as match_result evidence; that classification stays, the feed hides it.
"""

from __future__ import annotations

import re

_SCORELINE = re.compile(r"\S\s+[-–]\s+\S.*?\d{1,3}\s?:\s?\d{1,3}")

_PERIOD = (
    r"(?:רבע\s*\d|רבע\s+(?:ראשון|שני|שלישי|רביעי)"
    r"|דקה\s*\d+(?:\+\d+)?"
    r"|מחצית(?:\s+(?:ראשונה|שנייה|שניה|\d))?"
    r"|הארכה)"
)

_LIVE_PREFIX = re.compile(
    r"^\s*(?:"
    r"(?:חי\s*,\s*)?" + _PERIOD + r"[^:]*:"   # "רבע 3, 06:23:", "חי, מחצית ראשונה:"
    r"|חי\s+[מב]\S*[^:]*:"                    # "חי מהיורוליג:", "חי בספורט1:"
    r")"
)

_LIVE_SUFFIX = re.compile(r"\(\s*" + _PERIOD + r"\s*\)\s*$")


def has_live_marker(title: str | None) -> bool:
    """The title carries a live marker in a house position, with or without a scoreline.

    "מחצית: מכבי תל אביב מובילה 40:52 על ריאל מדריד" has no " - " fixture scoreline,
    so it is not a ticker line for the feed rule, but it is still a snapshot of a
    match in progress. Story clustering uses this to keep such snapshots out (#584).
    """
    if not title:
        return False
    return bool(_LIVE_PREFIX.search(title) or _LIVE_SUFFIX.search(title))


def is_live_score_update(title: str | None) -> bool:
    if not title:
        return False
    if not _SCORELINE.search(title):
        return False
    return has_live_marker(title)


# Live COVERAGE without a scoreline (2026-12-13): a title that opens as live ("חי," / "חי:") or
# invites the reader to follow live ("לחצו למעקב", Sport5's live-tracker links). Broadcast
# announcements ("14:00, חי בספורט2: ...", "שידור חי מ...") do not open with it and stay visible.
_LIVE_OPENING = re.compile(r"^\s*חי\s*[,:]")
_FOLLOW_LIVE = re.compile(r"לחצו\s+למעקב")


def is_live_coverage(title: str | None) -> bool:
    """A live score update, or any headline that is live coverage of a game in progress."""
    if not title:
        return False
    return (is_live_score_update(title) or bool(_LIVE_OPENING.search(title))
            or bool(_FOLLOW_LIVE.search(title)))
