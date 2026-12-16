import { useEffect } from "react";
import { postAnalyticsEvents } from "@/api/client";
import { startTracking, track } from "@/analytics/tracker";

/** Start owner analytics (#673) while `enabled` (the reader's own session in
 * the product shell) and record a screen view per route. */
export function useAnalytics(enabled, pathname) {
  useEffect(() => {
    if (!enabled) return undefined;
    return startTracking({ send: postAnalyticsEvents });
  }, [enabled]);

  useEffect(() => {
    if (enabled) track("screen_view", { path: pathname });
  }, [enabled, pathname]);
}
