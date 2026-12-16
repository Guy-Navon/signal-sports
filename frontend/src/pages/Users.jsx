import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw, Users as UsersIcon } from "lucide-react";
import { getAdminUsers } from "@/api/client";
import PageHeader from "@/components/shared/PageHeader";
import SectionCard from "@/components/shared/SectionCard";
import { consoleAlert, consoleButton } from "@/components/ops/consoleStyles";
import { formatDateTime } from "@/api/normalizers";

// The owner's users screen: who exists, who finished onboarding, what they
// follow and when they were last active. Read-only, admin only (console route
// + backend require_admin). Built from data the app already records.

export const USER_FILTERS = [
  { id: "all", label: "הכול" },
  { id: "active7", label: "פעילים השבוע" },
  { id: "stuck", label: "הרשמה לא הושלמה" },
  { id: "idle", label: "בלי פעילות 7+ ימים" },
];

const STATUS_LABELS = { pending: "בהמתנה לאישור", rejected: "הבקשה נדחתה" };
const SCOPE_LABELS = { team: "קבוצות", player: "שחקנים", competition: "ליגות", sport: "ענפים" };
const DAY_MS = 24 * 60 * 60 * 1000;

/** The latest activity stamp we know of: a feed view, a session ping or a login. */
export function lastActivity(user) {
  const stamps = [user.last_feed_view_at, user.last_seen_at, user.last_login_at].filter(Boolean);
  if (stamps.length === 0) return null;
  return stamps.reduce((a, b) => (new Date(a) >= new Date(b) ? a : b));
}

/** "היום" / "אתמול" / "לפני 5 ימים" / "לפני 3 שבועות" / "לפני 2 חודשים". */
export function relativeDays(iso, now = new Date()) {
  if (!iso) return "אף פעם";
  const days = Math.floor((now.getTime() - new Date(iso).getTime()) / DAY_MS);
  if (days <= 0) return "היום";
  if (days === 1) return "אתמול";
  if (days < 14) return `לפני ${days} ימים`;
  if (days < 60) return `לפני ${Math.floor(days / 7)} שבועות`;
  return `לפני ${Math.floor(days / 30)} חודשים`;
}

export function finishedOnboarding(user) {
  return Boolean(user.onboarding_completed_at);
}

export function filterUsers(items, filter, now = new Date()) {
  switch (filter) {
    case "active7":
      return items.filter((u) => u.active_days_7 > 0);
    case "stuck":
      return items.filter((u) => !finishedOnboarding(u) && u.approval_status !== "rejected");
    case "idle":
      return items.filter((u) => {
        const last = lastActivity(u);
        return !last || now.getTime() - new Date(last).getTime() >= 7 * DAY_MS;
      });
    default:
      return items;
  }
}

export function summarize(items) {
  return {
    total: items.length,
    active7: items.filter((u) => u.active_days_7 > 0).length,
    onboarded: items.filter(finishedOnboarding).length,
  };
}

/** Follows grouped by scope, in the server's order (teams first). */
export function groupFollows(follows = []) {
  const groups = [];
  for (const f of follows) {
    let group = groups.find((g) => g.scope === f.scope);
    if (!group) {
      group = { scope: f.scope, label: SCOPE_LABELS[f.scope] ?? f.scope, names: [] };
      groups.push(group);
    }
    group.names.push(f.name);
  }
  return groups;
}

export default function Users() {
  const [filter, setFilter] = useState("all");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    try {
      setData(await getAdminUsers());
      setError(null);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const stats = data ? summarize(data.items) : null;
  return (
    <div className="max-w-3xl space-y-5">
      <PageHeader
        title="משתמשים"
        icon={UsersIcon}
        subtitle={stats ? `${stats.total} חשבונות · ${stats.active7} פעילים השבוע · ${stats.onboarded} השלימו הרשמה` : "טוען…"}
      />
      <UsersList filter={filter} onFilter={setFilter} data={data} error={error} onRefresh={load} />
    </div>
  );
}

export function UsersList({ filter, onFilter, data, error, onRefresh, now = new Date() }) {
  const items = filterUsers(data?.items ?? [], filter, now);
  return (
    <SectionCard
      title="חשבונות"
      icon={UsersIcon}
      actions={
        <button type="button" onClick={onRefresh} className={consoleButton("ghost")} data-testid="users-refresh">
          <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
          רענון
        </button>
      }
    >
      <div className="flex flex-wrap gap-2 mb-3" role="group" aria-label="סינון">
        {USER_FILTERS.map((f) => (
          <button
            key={f.id}
            type="button"
            aria-pressed={filter === f.id}
            onClick={() => onFilter(f.id)}
            className={consoleButton(filter === f.id ? "primary" : "ghost", "min-h-[44px]")}
          >
            {f.label}
          </button>
        ))}
      </div>
      {error && <div className={consoleAlert("error")}>{error}</div>}
      {data && items.length === 0 && (
        <p className="text-sm text-text-dim" data-testid="users-empty">אין משתמשים בסינון הזה.</p>
      )}
      <ul className="space-y-2" data-testid="users-list">
        {items.map((user) => (
          <UserCard key={user.id} user={user} now={now} />
        ))}
      </ul>
    </SectionCard>
  );
}

function UserCard({ user, now }) {
  const last = lastActivity(user);
  const groups = groupFollows(user.follows);
  const status = STATUS_LABELS[user.approval_status];
  return (
    <li className="rounded-lg border border-border p-3 space-y-1.5" data-testid="user-card">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="min-w-0">
          <div className="font-medium truncate">
            {user.display_name || "—"}
            {user.role === "admin" && <span className="text-xs text-text-dim"> · ניהול</span>}
          </div>
          <bdi dir="ltr" className="text-sm text-text-secondary break-all">{user.email || user.id}</bdi>
        </div>
        <span className="text-xs text-text-dim" title={last ? formatDateTime(last) : undefined}>
          פעילות אחרונה: {relativeDays(last, now)}
        </span>
      </div>
      {status && <div className="text-xs text-text-dim">{status}</div>}
      <div className="text-xs text-text-dim">
        הרשמה {formatDateTime(user.created_at)} · {user.google ? "Google" : "סיסמה"} ·{" "}
        {finishedOnboarding(user) ? "הרשמה הושלמה" : "הרשמה לא הושלמה"}
      </div>
      <div className="text-xs text-text-dim">
        כניסות לפיד: {user.active_days_7} מתוך 7 הימים האחרונים · {user.active_days_30} ימים ב־30 יום ·{" "}
        {user.feed_views_30} צפיות
      </div>
      {groups.length === 0 ? (
        <div className="text-xs text-text-dim">לא נבחר מעקב</div>
      ) : (
        <div className="text-sm space-y-0.5">
          {groups.map((g) => (
            <div key={g.scope}>
              <span className="text-text-dim">{g.label}: </span>
              {g.names.join(", ")}
            </div>
          ))}
        </div>
      )}
    </li>
  );
}
