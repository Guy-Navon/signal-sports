import { Rss, Settings, Sliders, BarChart2, Database, Bug, FlaskConical, Terminal, UserCheck, Users, Activity } from "lucide-react";

// Product area — the consumer experience.
export const PRODUCT_NAV_ITEMS = [
  { path: "/", label: "הפיד שלי", icon: Rss },
  { path: "/preferences", label: "העדפות", icon: Settings },
  { path: "/results", label: "תוצאות", icon: BarChart2 },
];

// The console's cross-surface rail keeps its existing links and icons. The
// legacy calibration URL now redirects, but the Ops UI stays identical (#492).
export const OPS_PRODUCT_NAV_ITEMS = [
  PRODUCT_NAV_ITEMS[0],
  PRODUCT_NAV_ITEMS[1],
  { path: "/calibration", label: "כיוונון", icon: Sliders },
  PRODUCT_NAV_ITEMS[2],
];

// Ops console — dev/QA tooling, visually separated from the product.
export const OPS_NAV_ITEMS = [
  { path: "/sources", label: "מקורות", icon: Database },
  { path: "/debug", label: "דיבאג", icon: Bug },
  { path: "/llm-qa", label: "QA LLM", icon: FlaskConical, backendOnly: true },
  // Owner approval of new accounts (#653).
  { path: "/signups", label: "הצטרפות", icon: UserCheck, backendOnly: true },
  // The owner's read-only users screen.
  { path: "/users", label: "משתמשים", icon: Users, backendOnly: true },
  // Owner analytics dashboard (#674, #675).
  { path: "/analytics", label: "נתונים", icon: Activity, backendOnly: true },
];

export const OPS_PATHS = OPS_NAV_ITEMS.map((item) => item.path);

export function getOpsNavItems(isBackendMode) {
  return OPS_NAV_ITEMS.filter((item) => !item.backendOnly || isBackendMode);
}

export function getAreaForPath(pathname) {
  return OPS_PATHS.includes(pathname) ? "ops" : "product";
}

// Mobile bottom bar: current area's items plus one entry to cross over.
// showConsoleEntry follows canEnterOpsShell, as the masthead does (#54): a
// visitor who may not enter the console gets no entry that bounces back.
export function getMobileNavItems(area, isBackendMode, { showConsoleEntry = true } = {}) {
  if (area === "ops") {
    return [...getOpsNavItems(isBackendMode), { path: "/", label: "לפיד", icon: Rss }];
  }
  if (!showConsoleEntry) return [...PRODUCT_NAV_ITEMS];
  return [...PRODUCT_NAV_ITEMS, { path: "/sources", label: "קונסולה", icon: Terminal }];
}
