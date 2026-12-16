import React from "react";
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";

vi.mock("@/api/client", () => ({ getAdminUsers: vi.fn() }));

import { UsersList, filterUsers, groupFollows, lastActivity, relativeDays, summarize } from "./Users";

const NOW = new Date("2026-12-16T12:00:00Z");
const daysAgo = (n) => new Date(NOW.getTime() - n * 86400000).toISOString();

const user = (over = {}) => ({
  id: "usr_1", email: "friend@gmail.com", display_name: "חבר", role: "user",
  created_at: daysAgo(20), approval_status: "approved", google: true, email_verified: true,
  onboarding_completed_at: daysAgo(19), interests_completed_at: daysAgo(19),
  last_login_at: daysAgo(3), last_seen_at: daysAgo(2), active_sessions: 1,
  last_feed_view_at: daysAgo(1), active_days_7: 2, active_days_30: 5, feed_views_30: 9,
  follows: [
    { scope: "team", target_id: "team:maccabi_tlv_bb", name: "מכבי תל אביב" },
    { scope: "team", target_id: "team:hapoel_tlv_bb", name: "הפועל תל אביב" },
    { scope: "player", target_id: "player:deni_avdija", name: "דני אבדיה" },
  ],
  ...over,
});

describe("users screen helpers", () => {
  it("last activity is the latest of feed view, session and login", () => {
    expect(lastActivity(user())).toBe(daysAgo(1));
    expect(lastActivity(user({ last_feed_view_at: null, last_seen_at: null, last_login_at: null }))).toBeNull();
  });

  it("says how long ago in Hebrew", () => {
    expect(relativeDays(daysAgo(0), NOW)).toBe("היום");
    expect(relativeDays(daysAgo(1), NOW)).toBe("אתמול");
    expect(relativeDays(daysAgo(5), NOW)).toBe("לפני 5 ימים");
    expect(relativeDays(daysAgo(21), NOW)).toBe("לפני 3 שבועות");
    expect(relativeDays(daysAgo(90), NOW)).toBe("לפני 3 חודשים");
    expect(relativeDays(null, NOW)).toBe("אף פעם");
  });

  it("filters active, stuck in onboarding, and idle accounts", () => {
    const active = user({ id: "a" });
    const stuck = user({ id: "s", onboarding_completed_at: null, active_days_7: 0,
                         last_feed_view_at: null, last_seen_at: daysAgo(10), last_login_at: daysAgo(10) });
    const rejected = user({ id: "r", onboarding_completed_at: null, approval_status: "rejected" });
    const items = [active, stuck, rejected];
    expect(filterUsers(items, "active7", NOW).map((u) => u.id)).toEqual(["a", "r"]);
    expect(filterUsers(items, "stuck", NOW).map((u) => u.id)).toEqual(["s"]);
    expect(filterUsers(items, "idle", NOW).map((u) => u.id)).toEqual(["s"]);
    expect(filterUsers(items, "all", NOW)).toHaveLength(3);
  });

  it("summarizes the header counts", () => {
    expect(summarize([user(), user({ active_days_7: 0, onboarding_completed_at: null })]))
      .toEqual({ total: 2, active7: 1, onboarded: 1 });
  });

  it("groups follows by kind", () => {
    expect(groupFollows(user().follows)).toEqual([
      { scope: "team", label: "קבוצות", names: ["מכבי תל אביב", "הפועל תל אביב"] },
      { scope: "player", label: "שחקנים", names: ["דני אבדיה"] },
    ]);
  });
});

describe("users list", () => {
  const render = (data, filter = "all") => renderToStaticMarkup(
    <UsersList filter={filter} onFilter={() => {}} data={data} error={null} onRefresh={() => {}} now={NOW} />,
  );

  it("shows who, activity and what they follow", () => {
    const html = render({ total: 1, items: [user()] });
    expect(html).toContain("friend@gmail.com");
    expect(html).toContain("פעילות אחרונה: אתמול");
    expect(html).toContain("מכבי תל אביב, הפועל תל אביב");
    expect(html).toContain("סיים הרשמה");
  });

  it("marks an account that chose nothing and a pending one", () => {
    const html = render({ total: 1, items: [user({ follows: [], approval_status: "pending" })] });
    expect(html).toContain("לא בחר מה לעקוב");
    expect(html).toContain("ממתין לאישור");
  });

  it("shows an empty state for a filter with no match", () => {
    expect(render({ total: 1, items: [user()] }, "stuck")).toContain('data-testid="users-empty"');
  });
});
