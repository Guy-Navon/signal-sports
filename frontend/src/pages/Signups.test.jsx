import React from "react";
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";

vi.mock("@/api/client", () => ({ getAdminSignups: vi.fn(), decideSignup: vi.fn() }));

import { SignupsList, decisionNotice, signupMethodLabel } from "./Signups";

const item = (over = {}) => ({
  id: "usr_1", email: "friend@gmail.com", display_name: "חבר", created_at: "2026-12-15T20:00:00Z",
  approval_status: "pending", approval_decided_at: null, email_verified_method: "google_authoritative",
  google: true, ...over,
});

function render(data) {
  return renderToStaticMarkup(
    <SignupsList status="pending" onStatus={() => {}} data={data} error={null}
                 busyId={null} onRefresh={() => {}} onDecide={() => {}} />,
  );
}

describe("Signups console (#653)", () => {
  it("lists a pending account with approve and reject", () => {
    const html = render({ pending: 1, items: [item()] });
    expect(html).toContain("friend@gmail.com");
    expect(html).toContain("אישור");
    expect(html).toContain("דחייה");
  });

  it("a rejected account can still be approved, not rejected again", () => {
    const html = render({ pending: 0, items: [item({ approval_status: "rejected" })] });
    expect(html).toContain("אישור");
    expect(html).not.toContain("דחייה");
  });

  it("shows an empty state", () => {
    expect(render({ pending: 0, items: [] })).toContain('data-testid="signups-empty"');
  });

  it("names the sign-up method", () => {
    expect(signupMethodLabel(item())).toBe("Google");
    expect(signupMethodLabel(item({ google: false, email_verified_method: "link" }))).toBe("סיסמה + מייל");
  });
});

describe("decision email notice (#667)", () => {
  const decided = (over) => ({ ...item(), approval_status: "approved", ...over });

  it("says the email went out", () => {
    expect(decisionNotice(decided({ notification: "sent" }))).toEqual({
      tone: "info", text: "friend@gmail.com אושר/ה ונשלח מייל.",
    });
    expect(decisionNotice(decided({ approval_status: "rejected", notification: "sent" })).text)
      .toBe("friend@gmail.com נדחה/תה ונשלח מייל.");
  });

  it("warns when the email was not sent, the decision still stands", () => {
    expect(decisionNotice(decided({ notification: "not_sent" })))
      .toEqual({ tone: "warn", text: "friend@gmail.com אושר/ה, אבל המייל לא נשלח (שגיאת שליחה)." });
    expect(decisionNotice(decided({ notification: "no_mailer" })).text)
      .toBe("friend@gmail.com אושר/ה, אבל המייל לא נשלח (לא מוגדר שירות מייל).");
  });

  it("stays quiet when nothing changed or the server says nothing", () => {
    expect(decisionNotice(decided({ notification: "unchanged" }))).toBeNull();
    expect(decisionNotice(decided({}))).toBeNull();
  });

  it("renders the notice as a live status", () => {
    const html = renderToStaticMarkup(
      <SignupsList status="pending" onStatus={() => {}} data={{ pending: 0, items: [] }} error={null}
                   notice={{ tone: "info", text: "נשלח" }}
                   busyId={null} onRefresh={() => {}} onDecide={() => {}} />,
    );
    expect(html).toContain('role="status"');
    expect(html).toContain("נשלח");
  });
});
