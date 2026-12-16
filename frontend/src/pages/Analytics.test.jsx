import React from "react";
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";

vi.mock("@/api/client", () => ({ getAnalyticsPeople: vi.fn(), getAnalyticsPerson: vi.fn() }));

import { PeopleList, PersonDetail, Timeline } from "./Analytics";
import DecisionRates from "@/components/analytics/DecisionRates";
import {
  ago, deviceLabel, groupByDay, minutes, percent, stepText, timelineText,
} from "@/components/analytics/analyticsModel";

const NOW = new Date("2026-12-20T12:00:00Z");

const person = (over = {}) => ({
  id: "usr_1", email: "dad@example.com", display_name: "אבא", role: "user", approval_status: "approved",
  created_at: "2026-12-16T10:00:00Z", onboarded: true, follows: 2,
  last_active_at: "2026-12-20T10:00:00Z", days_active: 3, visits: 5, active_minutes: 42, feed_loads: 9,
  impressions: 40, opens: 6, open_rate: 0.15, positive: 2, negative: 1, deepest_card: 18,
  device: { device: "mobile", os: "iOS", browser: "Safari", standalone: true },
  by_decision: {
    push: { impressions: 0, opens: 0 }, high_feed: { impressions: 10, opens: 4 },
    feed: { impressions: 20, opens: 2 }, low_feed: { impressions: 10, opens: 0 },
  },
  ...over,
});

const article = { id: "a1", title: "מכבי ניצחה", source: "ynet", url: "https://example.com/a1" };

const timeline = [
  { at: "2026-12-20T10:00:00Z", kind: "visit", minutes: 12, active_minutes: 5, impressions: 23, deepest_card: 14,
    device: "mobile", os: "iOS", browser: "Safari", standalone: true,
    steps: [
      { at: "2026-12-20T10:00:05Z", kind: "screen", path: "/" },
      { at: "2026-12-20T10:02:00Z", kind: "open", pos: 3, section: "important", decision: "high_feed", article },
      { at: "2026-12-20T10:05:00Z", kind: "filter", filters: ["basketball"] },
    ] },
  { at: "2026-12-20T09:58:00Z", kind: "feedback", action: "less_like_this", article },
  { at: "2026-12-19T08:00:00Z", kind: "follows_changed", via: "interests",
    added: [{ id: "team:x", name: "הפועל תל אביב" }], removed: [] },
  { at: "2026-12-16T10:00:00Z", kind: "signup" },
];

describe("analytics model", () => {
  it("formats durations, rates, devices and recency", () => {
    expect(minutes(0)).toBe("0 דק׳");
    expect(minutes(0.4)).toBe("פחות מדקה");
    expect(minutes(42)).toBe("42 דק׳");
    expect(minutes(135)).toBe("2 שע׳ 15 דק׳");
    expect(percent(0.153)).toBe("15%");
    expect(percent(null)).toBe("—");
    expect(deviceLabel({ device: "mobile", os: "iOS", browser: "Safari", standalone: true }))
      .toBe("נייד · iOS · Safari · מותקן כאפליקציה");
    expect(ago("2026-12-20T11:59:30Z", NOW)).toBe("עכשיו");
    expect(ago("2026-12-20T11:30:00Z", NOW)).toBe("לפני 30 דקות");
    expect(ago("2026-12-20T07:00:00Z", NOW)).toBe("לפני 5 שעות");
    expect(ago("2026-12-19T07:00:00Z", NOW)).toBe("אתמול");
    expect(ago(null, NOW)).toBe("אף פעם");
  });

  it("writes each timeline item and visit step in neutral Hebrew", () => {
    expect(timelineText(timeline[0])).toBe("ביקור · 12 דק׳ · 5 דק׳ פעיל · 23 כרטיסים הוצגו · עד כרטיס 14");
    expect(timelineText(timeline[1])).toBe('משוב "פחות כאלה" על: מכבי ניצחה (ynet)');
    expect(timelineText(timeline[2])).toBe("הוספה למעקב: הפועל תל אביב (בחירת תחומים)");
    expect(timelineText(timeline[3])).toBe("הרשמה");
    expect(stepText(timeline[0].steps[0])).toBe("מסך: פיד");
    expect(stepText(timeline[0].steps[1])).toBe("פתיחה: מכבי ניצחה (ynet) · כרטיס 3 · חשובים · חשוב");
    expect(stepText(timeline[0].steps[2])).toBe("סינון: basketball");
  });

  it("groups the timeline by Israel day, newest first", () => {
    const groups = groupByDay(timeline);
    expect(groups.map((g) => g.key)).toEqual(["2026-12-20", "2026-12-19", "2026-12-16"]);
    expect(groups[0].items).toHaveLength(2);
  });
});

describe("analytics screens", () => {
  it("lists people with their key numbers", () => {
    const html = renderToStaticMarkup(
      <PeopleList data={{ days: 30, items: [person()] }} error={null} onRefresh={() => {}} onOpen={() => {}} now={NOW} />,
    );
    expect(html).toContain("dad@example.com");
    expect(html).toContain("לפני 2 שעות");
    expect(html).toContain("6/40");
    expect(html).toContain("15%");
    expect(html).toContain("2/1");
  });

  it("flags a pending or stuck reader in the list", () => {
    const html = renderToStaticMarkup(
      <PeopleList data={{ days: 30, items: [person({ approval_status: "pending", onboarded: false, device: null })] }}
                  error={null} onRefresh={() => {}} onOpen={() => {}} now={NOW} />,
    );
    expect(html).toContain("בהמתנה לאישור");
    expect(html).toContain("הרשמה לא הושלמה");
  });

  it("shows open rate per decision level", () => {
    const html = renderToStaticMarkup(<DecisionRates byDecision={person().by_decision} />);
    expect(html).toContain("4/10 · 40%");
    expect(html).toContain("לא הוצג");
  });

  it("renders a person's page: tiles, charts, interests and timeline", () => {
    const data = {
      days: 30,
      summary: person(),
      follows: [{ scope: "team", target_id: "team:x", name: "הפועל תל אביב" }],
      interests: {
        sources: [{ id: "ynet", name: "ynet", opens: 4, followed: false }],
        sports: [], competitions: [],
        entities: [{ id: "team:y", name: "מכבי תל אביב", opens: 3, followed: true }],
        followed_never_opened: [{ id: "team:x", name: "הפועל תל אביב", scope: "team" }],
      },
      activity_by_day: [{ day: "2026-12-19", visits: 1, active_minutes: 5, opens: 2, feed_loads: 1 },
                        { day: "2026-12-20", visits: 2, active_minutes: 9, opens: 1, feed_loads: 3 }],
      timeline,
    };
    const html = renderToStaticMarkup(
      <PersonDetail data={data} error={null} onBack={() => {}} onRefresh={() => {}} now={NOW} />,
    );
    expect(html).toContain("כל האנשים");
    expect(html).toContain("מתוך 40 שהוצגו (15%)");
    expect(html).toContain("במעקב, אבל אף כתבה לא נפתחה: </span>הפועל תל אביב");
    expect(html).toContain('href="https://example.com/a1"');
    expect(html).toContain("דקות פעילות לפי יום");
  });

  it("says when there is no activity", () => {
    expect(renderToStaticMarkup(<Timeline items={[]} />)).toContain("אין פעילות בתקופה");
  });
});
