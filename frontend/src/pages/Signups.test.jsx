import React from "react";
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";

vi.mock("@/api/client", () => ({ getAdminSignups: vi.fn(), decideSignup: vi.fn() }));

import { SignupsList, signupMethodLabel } from "./Signups";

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
