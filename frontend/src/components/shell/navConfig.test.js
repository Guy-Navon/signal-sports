import { describe, it, expect } from "vitest";
import {
  PRODUCT_NAV_ITEMS,
  OPS_PRODUCT_NAV_ITEMS,
  OPS_NAV_ITEMS,
  OPS_PATHS,
  getOpsNavItems,
  getAreaForPath,
  getMobileNavItems,
} from "./navConfig";

describe("navConfig", () => {
  describe("nav item lists", () => {
    it("merges consumer calibration into preferences", () => {
      expect(PRODUCT_NAV_ITEMS.map((i) => i.path)).toEqual([
        "/",
        "/preferences",
        "/results",
      ]);
    });

    it("preserves the console's existing product rail", () => {
      expect(OPS_PRODUCT_NAV_ITEMS.map((item) => item.path)).toEqual(["/", "/preferences", "/calibration", "/results"]);
    });

    it("keeps all ops routes", () => {
      expect(OPS_NAV_ITEMS.map((i) => i.path)).toEqual(["/sources", "/debug", "/llm-qa", "/signups", "/users", "/analytics"]);
    });

    it("every item has a Hebrew-first label and an icon", () => {
      for (const item of [...PRODUCT_NAV_ITEMS, ...OPS_NAV_ITEMS]) {
        expect(item.label.length).toBeGreaterThan(0);
        expect(item.icon).toBeTruthy();
      }
    });
  });

  describe("getOpsNavItems", () => {
    it("includes llm-qa only in backend mode", () => {
      expect(getOpsNavItems(true).map((i) => i.path)).toContain("/llm-qa");
      expect(getOpsNavItems(false).map((i) => i.path)).not.toContain("/llm-qa");
    });

    it("always includes sources and debug", () => {
      for (const isBackendMode of [true, false]) {
        const paths = getOpsNavItems(isBackendMode).map((i) => i.path);
        expect(paths).toContain("/sources");
        expect(paths).toContain("/debug");
      }
    });
  });

  describe("getAreaForPath", () => {
    it.each([
      ["/", "product"],
      ["/preferences", "product"],
      ["/calibration", "product"],
      ["/results", "product"],
      ["/sources", "ops"],
      ["/debug", "ops"],
      ["/llm-qa", "ops"],
    ])("resolves %s to %s", (path, area) => {
      expect(getAreaForPath(path)).toBe(area);
    });

    it("treats unknown paths as product", () => {
      expect(getAreaForPath("/nope")).toBe("product");
    });

    it("stays in sync with OPS_PATHS", () => {
      for (const path of OPS_PATHS) {
        expect(getAreaForPath(path)).toBe("ops");
      }
    });
  });

  describe("getMobileNavItems", () => {
    it("product area shows product items plus a console entry", () => {
      const paths = getMobileNavItems("product", false).map((i) => i.path);
      expect(paths).toEqual(["/", "/preferences", "/results", "/sources"]);
    });

    it("product area drops the console entry for a visitor who may not enter it", () => {
      // A regular user's dock showed "קונסולה", which only bounced back to
      // the feed (RequireOpsRole). The masthead already hid it (#54).
      const paths = getMobileNavItems("product", true, { showConsoleEntry: false }).map((i) => i.path);
      expect(paths).toEqual(["/", "/preferences", "/results"]);
      expect(getMobileNavItems("product", true, { showConsoleEntry: true }).map((i) => i.path))
        .toContain("/sources");
    });

    it("ops area shows ops items plus a back-to-feed entry", () => {
      const paths = getMobileNavItems("ops", true).map((i) => i.path);
      expect(paths).toEqual(["/sources", "/debug", "/llm-qa", "/signups", "/users", "/analytics", "/"]);
    });

    it("ops area respects the llm-qa backend gate", () => {
      const paths = getMobileNavItems("ops", false).map((i) => i.path);
      expect(paths).toEqual(["/sources", "/debug", "/"]);
    });
  });
});
