import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Activity, ArrowRight, RefreshCw, Star } from "lucide-react";
import { getAnalyticsOverview, getAnalyticsPeople, getAnalyticsPerson } from "@/api/client";
import AnalyticsOverview from "@/pages/AnalyticsOverview";
import PageHeader from "@/components/shared/PageHeader";
import SectionCard from "@/components/shared/SectionCard";
import { consoleAlert, consoleButton } from "@/components/ops/consoleStyles";
import { BarChart, HBars, StatTile } from "@/components/analytics/Charts";
import DecisionRates from "@/components/analytics/DecisionRates";
import {
  PERIODS, ago, deviceLabel, groupByDay, itemTone, minutes, percent,
  stepText, timeOfDay, timelineText,
} from "@/components/analytics/analyticsModel";

// Owner analytics dashboard (#674, #675; docs/ANALYTICS.md). Admin only
// (console route + backend require_admin). ?u=<user id> opens one person.

export default function Analytics() {
  const [params, setParams] = useSearchParams();
  const userId = params.get("u");
  const days = Number(params.get("d")) || 30;
  const tab = params.get("t") === "overview" ? "overview" : "people";

  const setDays = (d) => {
    const next = new URLSearchParams(params);
    next.set("d", String(d));
    setParams(next);
  };
  const openPerson = (id) => {
    const next = new URLSearchParams(params);
    if (id) next.set("u", id);
    else next.delete("u");
    setParams(next);
  };
  const setTab = (t) => {
    const next = new URLSearchParams(params);
    next.set("t", t);
    next.delete("u");
    setParams(next);
  };

  return (
    <div className="max-w-4xl space-y-5">
      <PageHeader title="נתונים" icon={Activity} subtitle="מה כל אחד עושה באפליקציה" />
      <PeriodPicker days={days} onDays={setDays} />
      {userId ? (
        <PersonView userId={userId} days={days} onBack={() => openPerson(null)} />
      ) : (
        <>
          <Tabs tab={tab} onTab={setTab} />
          {tab === "overview" ? (
            <OverviewView days={days} onOpen={openPerson} />
          ) : (
            <PeopleView days={days} onOpen={openPerson} />
          )}
        </>
      )}
    </div>
  );
}

export function PeriodPicker({ days, onDays }) {
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label="תקופה">
      {PERIODS.map((p) => (
        <button
          key={p.days}
          type="button"
          aria-pressed={days === p.days}
          onClick={() => onDays(p.days)}
          className={consoleButton(days === p.days ? "primary" : "ghost", "min-h-[44px]")}
        >
          {p.label}
        </button>
      ))}
    </div>
  );
}

const TABS = [
  { id: "people", label: "אנשים" },
  { id: "overview", label: "סקירה כללית" },
];

function Tabs({ tab, onTab }) {
  return (
    <div className="flex gap-1 border-b border-border" role="tablist" aria-label="תצוגה">
      {TABS.map((t) => (
        <button
          key={t.id}
          type="button"
          role="tab"
          aria-selected={tab === t.id}
          onClick={() => onTab(t.id)}
          className={`px-4 min-h-[44px] text-sm border-b-2 -mb-px ${tab === t.id ? "border-signal-feed text-foreground font-medium" : "border-transparent text-text-secondary"}`}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

function OverviewView({ days, onOpen }) {
  const { data, error, reload } = useLoad(() => getAnalyticsOverview(days), [days]);
  useEffect(() => {
    // "Now in the app" stays current while the page is open.
    const id = setInterval(reload, 60_000);
    return () => clearInterval(id);
  }, [reload]);
  return <AnalyticsOverview data={data} error={error} onOpenPerson={onOpen} />;
}

function useLoad(loader, deps) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(async () => {
    try {
      setData(await loader());
      setError(null);
    } catch (err) {
      setError(err.message);
    }
  }, deps);
  useEffect(() => {
    setData(null);
    load();
  }, [load]);
  return { data, error, reload: load };
}

function RefreshButton({ onClick }) {
  return (
    <button type="button" onClick={onClick} className={consoleButton("ghost")}>
      <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
      רענון
    </button>
  );
}

// ── People ───────────────────────────────────────────────────────────────────

function PeopleView({ days, onOpen }) {
  const { data, error, reload } = useLoad(() => getAnalyticsPeople(days), [days]);
  return <PeopleList data={data} error={error} onRefresh={reload} onOpen={onOpen} />;
}

export function PeopleList({ data, error, onRefresh, onOpen, now = new Date() }) {
  const items = data?.items ?? [];
  return (
    <SectionCard title="אנשים" icon={Activity} actions={<RefreshButton onClick={onRefresh} />}>
      {error && <div className={consoleAlert("error")}>{error}</div>}
      {!data && !error && <p className="text-sm text-text-dim">טוען…</p>}
      {data && items.length === 0 && <p className="text-sm text-text-dim">אין משתמשים.</p>}
      <ul className="space-y-2" data-testid="analytics-people">
        {items.map((p) => (
          <li key={p.id}>
            <button
              type="button"
              onClick={() => onOpen(p.id)}
              className="w-full text-right rounded-lg border border-border p-3 hover:border-text-dim min-h-[44px]"
            >
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-medium truncate">
                    {p.display_name || "—"}
                    {p.role === "admin" && <span className="text-xs text-text-dim"> · ניהול</span>}
                  </div>
                  <bdi dir="ltr" className="text-xs text-text-secondary break-all">{p.email}</bdi>
                </div>
                <span className="text-xs text-text-dim">פעילות אחרונה: {ago(p.last_active_at, now)}</span>
              </div>
              <div className="mt-2 grid grid-cols-3 sm:grid-cols-6 gap-2 text-xs">
                <Metric label="ימים" value={p.days_active} />
                <Metric label="ביקורים" value={p.visits} />
                <Metric label="זמן" value={minutes(p.active_minutes)} />
                <Metric label="פתיחות" value={`${p.opens}${p.impressions ? `/${p.impressions}` : ""}`} />
                <Metric label="אחוז פתיחה" value={percent(p.open_rate)} />
                <Metric label="משוב 👍/👎" value={`${p.positive}/${p.negative}`} />
              </div>
              {(p.device || !p.onboarded || p.approval_status !== "approved") && (
                <div className="mt-1 text-xs text-text-dim">
                  {[
                    p.approval_status === "pending" ? "בהמתנה לאישור" : null,
                    p.approval_status === "rejected" ? "הבקשה נדחתה" : null,
                    !p.onboarded ? "הרשמה לא הושלמה" : null,
                    deviceLabel(p.device),
                  ].filter(Boolean).join(" · ")}
                </div>
              )}
            </button>
          </li>
        ))}
      </ul>
    </SectionCard>
  );
}

function Metric({ label, value }) {
  return (
    <div className="min-w-0">
      <div className="text-text-dim">{label}</div>
      <div className="font-medium tabular-nums truncate">{value}</div>
    </div>
  );
}

// ── One person ───────────────────────────────────────────────────────────────

function PersonView({ userId, days, onBack }) {
  const { data, error, reload } = useLoad(() => getAnalyticsPerson(userId, days), [userId, days]);
  return <PersonDetail data={data} error={error} onBack={onBack} onRefresh={reload} />;
}

export function PersonDetail({ data, error, onBack, onRefresh, now = new Date() }) {
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <button type="button" onClick={onBack} className={consoleButton("ghost", "min-h-[44px]")}>
          <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
          כל האנשים
        </button>
        <RefreshButton onClick={onRefresh} />
      </div>
      {error && <div className={consoleAlert("error")}>{error}</div>}
      {!data && !error && <p className="text-sm text-text-dim">טוען…</p>}
      {data && <PersonBody data={data} now={now} />}
    </div>
  );
}

function PersonBody({ data, now }) {
  const s = data.summary;
  return (
    <>
      <SectionCard title={s.display_name || s.email || s.id} icon={Activity}>
        <bdi dir="ltr" className="block text-xs text-text-secondary break-all mb-3">{s.email}</bdi>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          <StatTile label="פעילות אחרונה" value={ago(s.last_active_at, now)} />
          <StatTile label="ימים פעילים" value={s.days_active} hint={`${s.visits} ביקורים`} />
          <StatTile label="זמן באפליקציה" value={minutes(s.active_minutes)} />
          <StatTile label="פתיחת כתבות" value={s.opens} hint={s.impressions ? `מתוך ${s.impressions} שהוצגו (${percent(s.open_rate)})` : null} />
          <StatTile label="עוד כאלה / חיובי" value={s.positive} />
          <StatTile label="פחות כאלה / שלילי" value={s.negative} />
          <StatTile label="הכי עמוק בפיד" value={s.deepest_card ? `כרטיס ${s.deepest_card}` : "—"} />
          <StatTile label="מכשיר" value={s.device ? s.device.os : "—"} hint={deviceLabel(s.device)} />
        </div>
      </SectionCard>

      <SectionCard title="פעילות לפי יום">
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <div className="text-xs font-medium mb-1">דקות פעילות</div>
            <BarChart
              ariaLabel="דקות פעילות לפי יום"
              data={data.activity_by_day.map((d) => ({ label: d.day.slice(5).split("-").reverse().join("/"), title: d.day, value: d.active_minutes }))}
              format={(v) => minutes(v)}
            />
          </div>
          <div>
            <div className="text-xs font-medium mb-1">כתבות שנפתחו</div>
            <BarChart
              ariaLabel="כתבות שנפתחו לפי יום"
              data={data.activity_by_day.map((d) => ({ label: d.day.slice(5).split("-").reverse().join("/"), title: d.day, value: d.opens }))}
            />
          </div>
        </div>
      </SectionCard>

      <SectionCard title="האם הפיד מדויק? אחוז פתיחה לפי רמת חשיבות">
        <DecisionRates byDecision={s.by_decision} />
      </SectionCard>

      <Interests data={data} />

      <SectionCard title="ציר זמן">
        <Timeline items={data.timeline} />
      </SectionCard>
    </>
  );
}

function Interests({ data }) {
  const i = data.interests;
  const list = (rows) => rows.map((r) => ({
    key: r.id,
    label: (
      <span>
        {r.name}
        {r.followed && <Star className="inline w-3 h-3 ms-1 text-signal-push" aria-label="במעקב" />}
      </span>
    ),
    value: r.opens,
  }));
  return (
    <SectionCard title="מה מעניין באמת (לפי כתבות שנפתחו)">
      <div className="grid gap-4 md:grid-cols-2">
        <Block title="קבוצות ושחקנים">{i.entities.length ? <HBars rows={list(i.entities)} /> : <Empty />}</Block>
        <Block title="מקורות">{i.sources.length ? <HBars rows={list(i.sources)} /> : <Empty />}</Block>
        <Block title="ענפים">{i.sports.length ? <HBars rows={list(i.sports)} /> : <Empty />}</Block>
        <Block title="ליגות">{i.competitions.length ? <HBars rows={list(i.competitions)} /> : <Empty />}</Block>
      </div>
      <div className="mt-4 text-xs space-y-1">
        <div>
          <span className="text-text-dim">במעקב: </span>
          {data.follows.length ? data.follows.map((f) => f.name).join(", ") : "לא נבחר כלום"}
        </div>
        {i.followed_never_opened.length > 0 && (
          <div>
            <span className="text-text-dim">במעקב, אבל אף כתבה לא נפתחה: </span>
            {i.followed_never_opened.map((f) => f.name).join(", ")}
          </div>
        )}
        <div className="text-text-dim">★ = נבחר למעקב</div>
      </div>
    </SectionCard>
  );
}

function Block({ title, children }) {
  return (
    <div>
      <div className="text-xs font-medium mb-1.5">{title}</div>
      {children}
    </div>
  );
}

function Empty() {
  return <p className="text-xs text-text-dim">אין עדיין פתיחות.</p>;
}

const TONE_DOT = {
  activity: "bg-signal-feed",
  positive: "bg-signal-high",
  negative: "bg-signal-hidden",
  account: "bg-text-dim",
};

export function Timeline({ items }) {
  const groups = groupByDay(items);
  if (groups.length === 0) return <p className="text-sm text-text-dim">אין פעילות בתקופה.</p>;
  return (
    <div className="space-y-4" data-testid="analytics-timeline">
      {groups.map((g) => (
        <section key={g.key}>
          <h3 className="text-xs font-semibold text-text-secondary mb-1.5">{g.heading}</h3>
          <ol className="space-y-1.5">
            {g.items.map((item, idx) => (
              <li key={`${item.at}-${item.kind}-${idx}`} className="flex gap-2 text-sm">
                <span className="text-xs text-text-dim tabular-nums w-11 shrink-0 pt-0.5">{timeOfDay(item.at)}</span>
                <span className={`mt-1.5 h-2 w-2 rounded-full shrink-0 ${TONE_DOT[itemTone(item)]}`} aria-hidden="true" />
                <div className="min-w-0">
                  <div className="break-words">{timelineText(item)}</div>
                  {item.kind === "visit" && (
                    <>
                      <div className="text-xs text-text-dim">{deviceLabel(item)}</div>
                      {item.steps?.length > 0 && (
                        <ol className="mt-1 space-y-0.5 border-s border-border ps-2">
                          {item.steps.map((step, sIdx) => (
                            <li key={`${step.at}-${sIdx}`} className="text-xs break-words">
                              <span className="text-text-dim tabular-nums">{timeOfDay(step.at)} </span>
                              {step.article?.url ? (
                                <a href={step.article.url} target="_blank" rel="noopener noreferrer" className="hover:underline">
                                  {stepText(step)}
                                </a>
                              ) : (
                                stepText(step)
                              )}
                            </li>
                          ))}
                        </ol>
                      )}
                    </>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </section>
      ))}
    </div>
  );
}
