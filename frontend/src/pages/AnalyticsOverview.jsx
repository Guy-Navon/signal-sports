import React from "react";
import { Activity, Radio } from "lucide-react";
import SectionCard from "@/components/shared/SectionCard";
import { consoleAlert } from "@/components/ops/consoleStyles";
import { BarChart, HBars, StatTile } from "@/components/analytics/Charts";
import {
  DECISION_LABELS, FEEDBACK_LABELS, SECTION_NAMES, ago, delta, minutes, percent, screenLabel, timeOfDay,
} from "@/components/analytics/analyticsModel";
import DecisionRates from "@/components/analytics/DecisionRates";

// Owner analytics overview (#675; docs/ANALYTICS.md): everyone together.

const DAY_NAMES = ["א׳", "ב׳", "ג׳", "ד׳", "ה׳", "ו׳", "ש׳"];
const CELL_FILL = "hsl(var(--signal-feed))";

/** @type {Array<{ key: string, title: string, format: (v: number) => string }>} */
const DAILY_CHARTS = [
  { key: "active_readers", title: "קוראים פעילים", format: (v) => String(v) },
  { key: "visits", title: "ביקורים", format: (v) => String(v) },
  { key: "opens", title: "כתבות שנפתחו", format: (v) => String(v) },
  { key: "active_minutes", title: "דקות באפליקציה", format: (v) => minutes(v) },
];

function dayLabel(day) {
  return day.slice(5).split("-").reverse().join("/");
}

export default function AnalyticsOverview({ data, error, onOpenPerson, now = new Date() }) {
  if (error) return <div className={consoleAlert("error")}>{error}</div>;
  if (!data) return <p className="text-sm text-text-dim">טוען…</p>;
  const k = data.kpis;
  const p = data.previous;
  return (
    <div className="space-y-4" data-testid="analytics-overview">
      <Live live={data.live} onOpenPerson={onOpenPerson} now={now} />

      <SectionCard title="במספרים" icon={Activity}>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          <StatTile label="פעילים בתקופה" value={`${k.active_readers}/${k.readers}`} hint={delta(k.active_readers, p.active_readers)} />
          <StatTile label="ביקורים" value={k.visits} hint={delta(k.visits, p.visits)} />
          <StatTile label="זמן באפליקציה" value={minutes(k.active_minutes)} hint={delta(k.active_minutes, p.active_minutes)} />
          <StatTile label="הרשמות חדשות" value={k.new_signups} hint={delta(k.new_signups, p.new_signups)} />
          <StatTile label="כתבות שנפתחו" value={k.opens} hint={delta(k.opens, p.opens)} />
          <StatTile label="אחוז פתיחה" value={percent(k.open_rate)} hint={k.impressions ? `${k.impressions} כרטיסים הוצגו` : null} />
          <StatTile label="משוב חיובי" value={k.positive} hint={delta(k.positive, p.positive)} />
          <StatTile label="משוב שלילי" value={k.negative} hint={delta(k.negative, p.negative)} />
        </div>
        <p className="mt-2 text-xs text-text-dim">ההשוואה היא לתקופה באותו אורך שלפניה.</p>
      </SectionCard>

      <SectionCard title="לאורך זמן">
        <div className="grid gap-4 md:grid-cols-2">
          {DAILY_CHARTS.map(({ key, title, format }) => (
            <div key={key}>
              <div className="text-xs font-medium mb-1">{title}</div>
              <BarChart
                ariaLabel={`${title} לפי יום`}
                data={data.daily.map((d) => ({ label: dayLabel(d.day), title: d.day, value: d[key] }))}
                format={format}
              />
            </div>
          ))}
        </div>
      </SectionCard>

      <SectionCard title="משפך: מהרשמה לשימוש קבוע">
        <Funnel steps={data.funnel} />
      </SectionCard>

      <SectionCard title="חזרה לפי שבוע הרשמה">
        <Retention rows={data.retention} />
      </SectionCard>

      <SectionCard title="מתי נכנסים (שעון ישראל)">
        <Heatmap grid={data.heatmap} />
      </SectionCard>

      <SectionCard title="האם הפיד מדויק?">
        <div className="grid gap-5 md:grid-cols-2">
          <div>
            <div className="text-xs font-medium mb-1.5">אחוז פתיחה לפי רמת חשיבות</div>
            <DecisionRates byDecision={data.feed.by_decision} />
          </div>
          <div>
            <div className="text-xs font-medium mb-1.5">אחוז פתיחה לפי אזור בפיד</div>
            <HBars
              max={1}
              rows={data.feed.by_section.map((s) => ({
                key: s.section,
                label: SECTION_NAMES[s.section] ?? s.section,
                value: s.impressions ? s.opens / s.impressions : 0,
                display: s.impressions ? `${s.opens}/${s.impressions} · ${percent(s.opens / s.impressions)}` : "לא הוצג",
              }))}
            />
            <div className="text-xs font-medium mt-4 mb-1.5">עד כמה עמוק גוללים (ביקורים)</div>
            <HBars rows={data.feed.depth.map((b) => ({ key: b.bucket, label: `כרטיס ${b.bucket}`, value: b.visits }))} />
          </div>
        </div>
        <NegativeList items={data.feed.negative} onOpenPerson={onOpenPerson} />
        <DeadList items={data.feed.dead} />
      </SectionCard>

      <SectionCard title="מה פותחים">
        <div className="grid gap-4 md:grid-cols-2">
          {[
            ["top_entities", "קבוצות ושחקנים"],
            ["top_sources", "מקורות"],
            ["top_sports", "ענפים"],
            ["top_competitions", "ליגות"],
          ].map(([key, title]) => (
            <div key={key}>
              <div className="text-xs font-medium mb-1.5">{title}</div>
              {data.feed[key].length ? (
                <HBars rows={data.feed[key].map((r) => ({ key: r.id, label: r.name, value: r.opens }))} />
              ) : (
                <p className="text-xs text-text-dim">אין עדיין פתיחות.</p>
              )}
            </div>
          ))}
        </div>
      </SectionCard>

      <SectionCard title="מכשירים">
        <Devices devices={data.devices} />
      </SectionCard>
    </div>
  );
}

export function Live({ live, onOpenPerson, now = new Date() }) {
  return (
    <SectionCard title="עכשיו באפליקציה" icon={Radio}>
      {live.now.length === 0 ? (
        <p className="text-sm text-text-dim" data-testid="live-empty">אף אחד לא באפליקציה ברגע זה.</p>
      ) : (
        <ul className="space-y-1.5" data-testid="live-now">
          {live.now.map((r) => (
            <li key={`${r.user_id}-${r.since}`}>
              <button type="button" onClick={() => onOpenPerson(r.user_id)} className="text-sm text-right hover:underline min-h-[44px]">
                <span className="inline-block h-2 w-2 rounded-full bg-signal-high me-2" aria-hidden="true" />
                {r.name || r.email} · {screenLabel(r.screen)} · מ־{timeOfDay(r.since)} · {ago(r.last_event_at, now)}
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs text-text-dim">
        בשעה האחרונה: {live.last_hour.readers} קוראים · {live.last_hour.opens} כתבות נפתחו
      </p>
    </SectionCard>
  );
}

export function Funnel({ steps }) {
  const top = Math.max(1, steps[0]?.count ?? 1);
  return (
    <div className="space-y-2">
      <HBars
        max={top}
        rows={steps.map((s) => ({ key: s.key, label: s.label, value: s.count, display: `${s.count} · ${percent(s.count / top)}` }))}
      />
      {steps.slice(1).map((s, i) => {
        const prev = steps[i];
        const lost = prev.people.filter((x) => !s.people.includes(x));
        if (lost.length === 0) return null;
        return (
          <details key={s.key} className="text-xs">
            <summary className="cursor-pointer text-text-secondary min-h-[44px] flex items-center">
              {lost.length} נעצרו לפני "{s.label}"
            </summary>
            <bdi dir="ltr" className="block break-all text-text-dim">{lost.join(", ")}</bdi>
          </details>
        );
      })}
    </div>
  );
}

export function Retention({ rows }) {
  if (!rows.length) return <p className="text-xs text-text-dim">אין עדיין הרשמות.</p>;
  const width = Math.max(...rows.map((r) => r.weeks.length));
  return (
    <div className="overflow-x-auto">
      <table className="text-xs tabular-nums border-separate border-spacing-0.5">
        <thead>
          <tr className="text-text-dim">
            <th className="text-right font-normal pe-2">שבוע הרשמה</th>
            <th className="font-normal px-1">גודל</th>
            {Array.from({ length: width }, (_, i) => (
              <th key={i} className="font-normal px-1">{i === 0 ? "שבוע 0" : `+${i}`}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.week}>
              <th scope="row" className="text-right font-normal pe-2 whitespace-nowrap">{dayLabel(r.week)}</th>
              <td className="px-1 text-center">{r.size}</td>
              {Array.from({ length: width }, (_, i) => {
                const v = r.weeks[i];
                return (
                  <td key={i} className="px-1.5 py-1 text-center rounded relative">
                    {v === undefined ? "" : (
                      <>
                        <span className="absolute inset-0 rounded" style={{ background: CELL_FILL, opacity: 0.12 + v * 0.75 }} aria-hidden="true" />
                        <span className="relative">{percent(v)}</span>
                      </>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-1 text-xs text-text-dim">אחוז מהנרשמים באותו שבוע שהיו פעילים בכל שבוע שאחריו.</p>
    </div>
  );
}

export function Heatmap({ grid }) {
  const max = Math.max(1, ...grid.flat());
  return (
    <div className="overflow-x-auto">
      <table className="text-[10px] border-separate border-spacing-px" aria-label="פעילות לפי יום ושעה">
        <thead>
          <tr>
            <th />
            {Array.from({ length: 24 }, (_, h) => (
              <th key={h} className="font-normal text-text-dim w-3">{h % 6 === 0 ? h : ""}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {grid.map((row, d) => (
            <tr key={d}>
              <th scope="row" className="font-normal text-text-dim pe-1">{DAY_NAMES[d]}</th>
              {row.map((v, h) => (
                <td key={h} title={`${DAY_NAMES[d]} ${h}:00 · ${v}`} className="w-3 h-4 rounded-sm bg-surface-3 relative">
                  {v > 0 && (
                    <span className="absolute inset-0 rounded-sm" style={{ background: CELL_FILL, opacity: 0.2 + (v / max) * 0.8 }} />
                  )}
                  <span className="sr-only">{v}</span>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-1 text-xs text-text-dim">כהה יותר = יותר כניסות ופתיחות כתבות.</p>
    </div>
  );
}

function Devices({ devices }) {
  if (!devices.readers) return <p className="text-xs text-text-dim">אין עדיין ביקורים מדודים.</p>;
  const rows = (pairs) => pairs.map(([name, n]) => ({ key: name, label: name, value: n }));
  const DEVICE = { mobile: "נייד", tablet: "טאבלט", desktop: "מחשב" };
  return (
    <div className="grid gap-4 md:grid-cols-3">
      <div>
        <div className="text-xs font-medium mb-1.5">סוג</div>
        <HBars rows={rows(devices.device.map(([k, n]) => [DEVICE[k] ?? k, n]))} />
      </div>
      <div>
        <div className="text-xs font-medium mb-1.5">מערכת</div>
        <HBars rows={rows(devices.os)} />
      </div>
      <div>
        <div className="text-xs font-medium mb-1.5">דפדפן</div>
        <HBars rows={rows(devices.browser)} />
      </div>
      <p className="text-xs text-text-dim md:col-span-3">
        מותקן כאפליקציה במסך הבית: {devices.installed} מתוך {devices.readers}
      </p>
    </div>
  );
}

function NegativeList({ items, onOpenPerson }) {
  return (
    <div className="mt-5">
      <div className="text-xs font-medium mb-1.5">משוב שלילי אחרון</div>
      {items.length === 0 ? (
        <p className="text-xs text-text-dim">אין משוב שלילי בתקופה.</p>
      ) : (
        <ul className="space-y-1.5 text-xs" data-testid="negative-list">
          {items.map((n, i) => (
            <li key={`${n.at}-${i}`} className="break-words">
              <span className="text-text-dim tabular-nums">{timeOfDay(n.at)} </span>
              <button type="button" onClick={() => onOpenPerson(n.user_id)} className="hover:underline">
                <bdi dir="ltr">{n.user}</bdi>
              </button>
              {` · "${FEEDBACK_LABELS[n.action] ?? n.action}" · `}
              {n.article.url ? (
                <a href={n.article.url} target="_blank" rel="noopener noreferrer" className="hover:underline">{n.article.title || n.article.id}</a>
              ) : (n.article.title || n.article.id)}
              {n.decision ? ` · הוצג כ"${DECISION_LABELS[n.decision] ?? n.decision}"` : ""}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function DeadList({ items }) {
  if (!items.length) return null;
  return (
    <div className="mt-5">
      <div className="text-xs font-medium mb-1.5">הוצגו הכי הרבה ואף אחד לא פתח</div>
      <ul className="space-y-1 text-xs">
        {items.map((r) => (
          <li key={r.article.id} className="break-words">
            {r.article.url ? (
              <a href={r.article.url} target="_blank" rel="noopener noreferrer" className="hover:underline">{r.article.title || r.article.id}</a>
            ) : (r.article.title || r.article.id)}
            <span className="text-text-dim"> · {r.article.source} · הוצג {r.impressions} פעמים ל־{r.readers} קוראים</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
