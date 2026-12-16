import React from "react";
import { Check, Star } from "lucide-react";
import SignalStrength from "@/components/signal-ui/SignalStrength";

// One selectable scope chip: tap = Follow/unfollow; star = "אל תפספס לי".
// Disabled (non-selectable) chips render as "בקרוב" — visible, not followable.
// `meta` (optional) is a secondary line under the label, e.g. the team's
// sport (#660); it is part of the button's accessible name.
export default function FollowChip({
  label, meta = null, followed = false, starred = false, selectable = true,
  onToggle = undefined, onStar = undefined,
}) {
  if (!selectable) {
    return (
      <span className="sg-interest-row" aria-disabled="true">
        <bdi dir="auto">{label}</bdi>
        <small>בקרוב</small>
      </span>
    );
  }
  return (
    <span className="sg-interest-row" data-followed={followed || undefined}>
      <button type="button" onClick={onToggle} aria-pressed={followed} className="sg-interest-row__pick">
        {followed ? <Check size={16} aria-hidden="true" /> : <span className="sg-interest-row__check" aria-hidden="true" />}
        <span className="sg-interest-row__text">
          <bdi dir="auto">{label}</bdi>
          {meta && <small className="sg-interest-row__meta">{meta}</small>}
        </span>
      </button>
      {followed && (
        <button
          type="button"
          onClick={onStar}
          title={starred ? "עדיפות רגילה" : "אל תפספס לי"}
          aria-label={`${starred ? "עדיפות רגילה" : "אל תפספס לי"}: ${label}`}
          aria-pressed={starred}
          className="sg-interest-row__star"
        >
          <SignalStrength decision={starred ? "push" : "high_feed"} />
          <Star size={14} className={starred ? "fill-current" : ""} aria-hidden="true" />
        </button>
      )}
    </span>
  );
}
