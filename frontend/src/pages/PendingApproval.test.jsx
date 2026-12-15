import React from "react";
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";

const state = vi.hoisted(() => ({ auth: null }));
vi.mock("@/context/AuthContext", () => ({ useAuth: () => state.auth }));

import PendingApproval, { pendingCopy } from "./PendingApproval";

function render(status) {
  state.auth = {
    user: { id: "u", email: "friend@gmail.com", approval_status: status },
    refreshSession: vi.fn(),
    logout: vi.fn(),
  };
  return renderToStaticMarkup(<MemoryRouter><PendingApproval /></MemoryRouter>);
}

describe("PendingApproval (#653)", () => {
  it("tells a pending account it waits, offers a re-check and sign-out", () => {
    const html = render("pending");
    expect(html).toContain("החשבון ממתין לאישור");
    expect(html).toContain('data-testid="pending-check"');
    expect(html).toContain("התנתקות");
    expect(html).toContain("friend@gmail.com");
  });

  it("a rejected account gets no re-check button", () => {
    const html = render("rejected");
    expect(html).toContain(pendingCopy("rejected").title);
    expect(html).not.toContain('data-testid="pending-check"');
  });
});
