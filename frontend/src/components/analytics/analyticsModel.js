// Owner analytics dashboard (#674, #675; docs/ANALYTICS.md): pure helpers that
// turn the admin analytics API into Hebrew lines for the console.

export const PERIODS = [
  { days: 1, label: "יום" },
  { days: 7, label: "שבוע" },
  { days: 30, label: "חודש" },
  { days: 90, label: "3 חודשים" },
];

export const DECISION_LABELS = {
  push: "דורש תשומת לב",
  high_feed: "חשוב",
  feed: "רגיל",
  low_feed: "נמוך",
  hidden: "מוסתר",
};

export const FEEDBACK_LABELS = {
  more_like_this: "עוד כאלה",
  less_like_this: "פחות כאלה",
  not_interested: "לא מעניין",
  never_show: "אל תציג שוב",
  mute_source: "השתקת מקור",
  always_notify: "תמיד להתריע",
};

const SCREEN_LABELS = {
  "/": "פיד",
  "/results": "תוצאות",
  "/preferences": "העדפות",
  "/account": "חשבון",
};

export const SECTION_NAMES = {
  lead: "כותרת ראשית",
  important: "חשובים",
  stream: "הזרם",
  latest: "אחרונים",
  brief: "בקצרה",
};

const SECTION_LABELS = {
  lead: "כותרת ראשית",
  important: "חשובים",
  stream: "הזרם",
  latest: "אחרונים",
  brief: "בקצרה",
  member: "מקור נוסף",
};

const VIA_LABELS = { interests: "בחירת תחומים", profile: "העדפות", calibration: "כיול" };

export function screenLabel(path) {
  if (!path) return "מסך";
  if (SCREEN_LABELS[path]) return SCREEN_LABELS[path];
  const base = `/${path.split("/")[1] || ""}`;
  return SCREEN_LABELS[base] ?? path;
}

export function percent(rate) {
  if (rate === null || rate === undefined) return "—";
  return `${Math.round(rate * 100)}%`;
}

/** "+3 לעומת קודם" / "−2 לעומת קודם" / "כמו קודם". */
export function delta(current, previous) {
  if (previous === null || previous === undefined) return null;
  const d = Math.round((current || 0) - (previous || 0));
  if (d === 0) return "כמו בתקופה הקודמת";
  return `${d > 0 ? "+" : "−"}${Math.abs(d)} לעומת התקופה הקודמת`;
}

export function minutes(value) {
  if (!value) return "0 דק׳";
  if (value < 1) return "פחות מדקה";
  if (value < 60) return `${Math.round(value)} דק׳`;
  const h = Math.floor(value / 60);
  const m = Math.round(value % 60);
  return m ? `${h} שע׳ ${m} דק׳` : `${h} שע׳`;
}

export function deviceLabel(d) {
  if (!d) return null;
  const kind = { mobile: "נייד", tablet: "טאבלט", desktop: "מחשב" }[d.device] ?? d.device;
  const parts = [kind, d.os, d.browser].filter(Boolean);
  if (d.standalone) parts.push("מותקן כאפליקציה");
  return parts.join(" · ");
}

/** "היום" / "אתמול" / "לפני 3 ימים" / "לפני 4 שעות" / "לפני 10 דקות". */
export function ago(iso, now = new Date()) {
  if (!iso) return "אף פעם";
  const ms = now.getTime() - new Date(iso).getTime();
  const min = Math.floor(ms / 60000);
  if (min < 2) return "עכשיו";
  if (min < 60) return `לפני ${min} דקות`;
  const hours = Math.floor(min / 60);
  if (hours < 24) return hours === 1 ? "לפני שעה" : `לפני ${hours} שעות`;
  const days = Math.floor(hours / 24);
  if (days === 1) return "אתמול";
  return `לפני ${days} ימים`;
}

export function timeOfDay(iso) {
  try {
    return new Date(iso).toLocaleTimeString("he-IL", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jerusalem" });
  } catch {
    return "";
  }
}

export function dayHeading(iso) {
  try {
    return new Date(iso).toLocaleDateString("he-IL", {
      weekday: "long", day: "numeric", month: "numeric", timeZone: "Asia/Jerusalem",
    });
  } catch {
    return "";
  }
}

function israelDay(iso) {
  try {
    return new Date(iso).toLocaleDateString("en-CA", { timeZone: "Asia/Jerusalem" });
  } catch {
    return "";
  }
}

/** Timeline items grouped by Israel day, newest day first (items arrive newest first). */
export function groupByDay(items = []) {
  const groups = [];
  for (const item of items) {
    const key = israelDay(item.at);
    let group = groups.at(-1);
    if (!group || group.key !== key) {
      group = { key, heading: dayHeading(item.at), items: [] };
      groups.push(group);
    }
    group.items.push(item);
  }
  return groups;
}

function articleText(article) {
  if (!article) return "כתבה";
  const title = article.title || "כתבה שנמחקה";
  return article.source ? `${title} (${article.source})` : title;
}

function names(list = []) {
  return list.map((t) => t.name).join(", ");
}

/** One Hebrew line for a timeline item (a visit's steps are separate). */
export function timelineText(item) {
  switch (item.kind) {
    case "signup":
      return "הרשמה";
    case "approval":
      return item.status === "rejected" ? "הבקשה נדחתה" : "ההצטרפות אושרה";
    case "interests_done":
      return "סיום בחירת תחומי עניין";
    case "onboarding_done":
      return "סיום ההרשמה";
    case "login":
      return item.device ? `התחברות · ${item.device}` : "התחברות";
    case "visit": {
      const parts = [`ביקור · ${minutes(item.minutes)}`];
      if (item.active_minutes) parts.push(`${minutes(item.active_minutes)} פעיל`);
      if (item.impressions) parts.push(`${item.impressions} כרטיסים הוצגו`);
      if (item.deepest_card) parts.push(`עד כרטיס ${item.deepest_card}`);
      return parts.join(" · ");
    }
    case "feed_day":
      return `${item.feed_loads} טעינות של הפיד (לפני מדידת ביקורים)`;
    case "article_opened":
      return `פתיחה: ${articleText(item.article)}${item.decision ? ` · ${DECISION_LABELS[item.decision] ?? item.decision}` : ""}`;
    case "feedback":
      return `משוב "${FEEDBACK_LABELS[item.action] ?? item.action}" על: ${articleText(item.article)}`;
    case "follows_changed": {
      const parts = [];
      if (item.added?.length) parts.push(`הוספה למעקב: ${names(item.added)}`);
      if (item.removed?.length) parts.push(`הסרה ממעקב: ${names(item.removed)}`);
      const via = VIA_LABELS[item.via];
      return `${parts.join(" · ") || "שינוי מעקב"}${via ? ` (${via})` : ""}`;
    }
    case "results_players_changed":
      return `בחירת שחקנים לתוצאות: ${names(item.players) || "אף אחד"}`;
    default:
      return item.kind;
  }
}

/** One Hebrew line for a step inside a visit. */
export function stepText(step) {
  switch (step.kind) {
    case "screen":
      return `מסך: ${screenLabel(step.path)}`;
    case "open": {
      const where = [
        step.pos ? `כרטיס ${step.pos}` : null,
        SECTION_LABELS[step.section] ?? null,
        DECISION_LABELS[step.decision] ?? null,
      ].filter(Boolean).join(" · ");
      return `פתיחה: ${articleText(step.article)}${where ? ` · ${where}` : ""}`;
    }
    case "filter":
      return `סינון: ${step.filters?.length ? step.filters.join(", ") : "הכול"}`;
    case "more_shown":
      return `לחיצה על "עוד"${SECTION_LABELS[step.section] ? ` ב${SECTION_LABELS[step.section]}` : ""}`;
    case "results_game":
      return "פתיחת פרטי משחק";
    case "results_tab":
      return `לשונית תוצאות: ${step.tab ?? ""}`;
    default:
      return step.kind;
  }
}

export const NEGATIVE_KINDS = new Set(["less_like_this", "not_interested", "never_show", "mute_source"]);

export function itemTone(item) {
  if (item.kind === "feedback") return NEGATIVE_KINDS.has(item.action) ? "negative" : "positive";
  if (item.kind === "visit" || item.kind === "article_opened") return "activity";
  return "account";
}
