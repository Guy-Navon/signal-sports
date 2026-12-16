import React from "react";
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import AnalyticsOverview, { Funnel, Heatmap, Live, Retention } from "./AnalyticsOverview";
import { delta } from "@/components/analytics/analyticsModel";

const NOW = new Date("2026-12-20T12:00:00Z");
const kpis = (over = {}) => ({ readers: 5, active_readers: 3, new_signups: 2, visits: 12, active_minutes: 64,
  impressions: 200, opens: 18, open_rate: 0.09, positive: 4, negative: 2, ...over });
const zeros = (n) => Array.from({ length: n }, () => 0);

const overview = {
  days: 7,
  kpis: kpis(),
  previous: kpis({ visits: 9, active_readers: 3 }),
  daily: [{ day: "2026-12-19", active_readers: 2, visits: 3, opens: 4, active_minutes: 12 },
          { day: "2026-12-20", active_readers: 3, visits: 5, opens: 6, active_minutes: 20 }],
  funnel: [
    { key: "signed_up", label: "נרשמו", count: 5, people: ["a", "b", "c", "d", "e"] },
    { key: "approved", label: "אושרו", count: 5, people: ["a", "b", "c", "d", "e"] },
    { key: "onboarded", label: "השלימו הרשמה", count: 4, people: ["a", "b", "c", "d"] },
  ],
  retention: [{ week: "2026-12-13", size: 4, weeks: [1, 0.5] }],
  heatmap: Array.from({ length: 7 }, (_, d) => (d === 2 ? [...zeros(20), 3, 0, 0, 0] : zeros(24))),
  devices: { device: [["mobile", 3]], os: [["iOS", 2], ["Android", 1]], browser: [["Safari", 2]], installed: 1, readers: 3 },
  live: { now: [{ user_id: "u1", email: "orit@example.com", name: "אורית", since: "2026-12-20T11:50:00Z",
                  last_event_at: "2026-12-20T11:59:30Z", screen: "/results", device: "mobile", os: "iOS" }],
          last_hour: { readers: 2, opens: 3, events: 40 } },
  feed: {
    by_decision: { push: { impressions: 0, opens: 0 }, high_feed: { impressions: 20, opens: 8 },
                   feed: { impressions: 100, opens: 9 }, low_feed: { impressions: 80, opens: 1 } },
    by_section: [{ section: "important", impressions: 20, opens: 8 }],
    depth: [{ bucket: "1-5", visits: 2 }, { bucket: "41+", visits: 1 }],
    negative: [{ at: "2026-12-20T10:00:00Z", user: "dad@example.com", user_id: "u2", action: "not_interested",
                 decision: "low_feed", article: { id: "a1", title: "כדורגל", source: "ynet", url: "https://example.com/a1" } }],
    dead: [{ article: { id: "a2", title: "טבלה", source: "ONE", url: null }, impressions: 9, readers: 3 }],
    top_sources: [{ id: "ynet", name: "ynet", opens: 6 }], top_sports: [], top_competitions: [], top_entities: [],
  },
};

describe("analytics overview (#675)", () => {
  it("compares with the previous period", () => {
    expect(delta(12, 9)).toBe("+3 לעומת התקופה הקודמת");
    expect(delta(2, 5)).toBe("−3 לעומת התקופה הקודמת");
    expect(delta(3, 3)).toBe("כמו בתקופה הקודמת");
  });

  it("renders every section", () => {
    const html = renderToStaticMarkup(<AnalyticsOverview data={overview} error={null} onOpenPerson={() => {}} now={NOW} />);
    for (const text of ["עכשיו באפליקציה", "במספרים", "לאורך זמן", "משפך", "חזרה לפי שבוע הרשמה",
                        "מתי נכנסים", "האם הפיד מדויק?", "מה פותחים", "מכשירים"]) {
      expect(html).toContain(text);
    }
    expect(html).toContain("3/5");
    expect(html).toContain("+3 לעומת התקופה הקודמת");
    expect(html).toContain("8/20 · 40%");
    expect(html).toContain("הוצג כ&quot;נמוך&quot;");
    expect(html).toContain("הוצג 9 פעמים ל־3 קוראים");
    expect(html).toContain("מותקן כאפליקציה במסך הבית: 1 מתוך 3");
  });

  it("shows who is in the app now, and the empty state", () => {
    const html = renderToStaticMarkup(<Live live={overview.live} onOpenPerson={() => {}} now={NOW} />);
    expect(html).toContain("אורית · תוצאות");
    const empty = renderToStaticMarkup(<Live live={{ now: [], last_hour: { readers: 0, opens: 0, events: 0 } }} onOpenPerson={() => {}} />);
    expect(empty).toContain('data-testid="live-empty"');
  });

  it("names who stopped at each funnel step", () => {
    const html = renderToStaticMarkup(<Funnel steps={overview.funnel} />);
    expect(html).toContain("1 נעצרו לפני &quot;השלימו הרשמה&quot;");
    expect(html).toContain(">e<");
  });

  it("renders retention and the heatmap with readable values", () => {
    expect(renderToStaticMarkup(<Retention rows={overview.retention} />)).toContain("50%");
    const heat = renderToStaticMarkup(<Heatmap grid={overview.heatmap} />);
    expect(heat).toContain('title="ג׳ 20:00 · 3"');
  });

  it("shows loading and errors", () => {
    expect(renderToStaticMarkup(<AnalyticsOverview data={null} error={null} onOpenPerson={() => {}} />)).toContain("טוען");
    expect(renderToStaticMarkup(<AnalyticsOverview data={null} error="boom" onOpenPerson={() => {}} />)).toContain("boom");
  });
});
