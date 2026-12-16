import React from "react";
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import PrivacyNote from "./PrivacyNote";
import { PRIVACY_SECTIONS } from "./Privacy";

describe("privacy notice (#673)", () => {
  it("tells the reader usage is measured and links the privacy page", () => {
    const html = renderToStaticMarkup(<MemoryRouter><PrivacyNote /></MemoryRouter>);
    expect(html).toContain("אנחנו מודדים את השימוש");
    expect(html).toContain('href="/privacy"');
  });

  it("says what is not collected: no screen recording, no IP with usage", () => {
    const text = PRIVACY_SECTIONS.flatMap((s) => s.items).join(" ");
    expect(text).toContain("אין הקלטת מסך");
    expect(text).toContain("IP");
    expect(text).toContain("מחיקת החשבון");
  });
});
