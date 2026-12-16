import React from "react";
import { HBars } from "@/components/analytics/Charts";
import { DECISION_LABELS, percent } from "@/components/analytics/analyticsModel";

/** Open rate per decision level: is the feed's ranking right for the reader? */
export default function DecisionRates({ byDecision }) {
  const rows = Object.entries(byDecision || {}).map(([key, v]) => ({
    key,
    label: DECISION_LABELS[key] ?? key,
    value: v.impressions ? v.opens / v.impressions : 0,
    display: v.impressions ? `${v.opens}/${v.impressions} · ${percent(v.opens / v.impressions)}` : "לא הוצג",
  }));
  return (
    <>
      <HBars rows={rows} max={1} />
      <p className="mt-2 text-xs text-text-dim">
        אם הפיד מדויק, אחוז הפתיחה של "חשוב" גבוה מזה של "רגיל" ו"נמוך".
      </p>
    </>
  );
}
