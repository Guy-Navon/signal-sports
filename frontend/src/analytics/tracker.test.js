import { describe, expect, it, vi } from "vitest";
import {
  MAX_QUEUE, cardProps, createTracker, isTracking, positionOf, referrerHost, sectionOf,
  startTracking, track, visitId,
} from "./tracker";

function memoryStorage() {
  const data = new Map();
  return /** @type {any} */ ({ getItem: (k) => data.get(k) ?? null, setItem: (k, v) => data.set(k, v) });
}

describe("visit id", () => {
  it("is random, well formed and kept for the tab", () => {
    const storage = memoryStorage();
    const first = visitId(storage);
    expect(first).toMatch(/^v[0-9a-f]{32}$/);
    expect(visitId(storage)).toBe(first);
    expect(visitId(memoryStorage())).not.toBe(first);
  });
});

describe("tracker queue", () => {
  it("batches events with the visit id and a timestamp", async () => {
    const send = vi.fn().mockResolvedValue(null);
    const t = createTracker({ send, now: () => 1000, sessionId: "vabcdefgh" });
    t.track("screen_view", { path: "/" });
    t.flush();
    expect(send).toHaveBeenCalledWith(
      { session_id: "vabcdefgh", events: [{ type: "screen_view", t: 1000, path: "/" }] },
      { keepalive: false },
    );
    expect(t.pending()).toBe(0);
  });

  it("flushes by itself when the queue fills", () => {
    const send = vi.fn().mockResolvedValue(null);
    const t = createTracker({ send, sessionId: "vabcdefgh" });
    for (let i = 0; i < MAX_QUEUE; i += 1) t.track("heartbeat", { props: { s: 1 } });
    expect(send).toHaveBeenCalledTimes(1);
  });

  it("a failed send never throws into the app", async () => {
    const t = createTracker({ send: () => { throw new Error("down"); }, sessionId: "vabcdefgh" });
    t.track("screen_view", { path: "/" });
    expect(() => t.flush()).not.toThrow();
    const rejecting = createTracker({ send: () => Promise.reject(new Error("down")), sessionId: "vabcdefgh" });
    rejecting.track("screen_view", { path: "/" });
    expect(() => rejecting.flush()).not.toThrow();
  });

  it("does nothing with an empty queue", () => {
    const send = vi.fn();
    createTracker({ send, sessionId: "vabcdefgh" }).flush();
    expect(send).not.toHaveBeenCalled();
  });
});

// A tiny DOM stand-in (the suite has no DOM environment): elements know
// their ancestors' classes and attributes, enough for closest/getAttribute.
function el(attrs, ...ancestorClasses) {
  const classes = ancestorClasses;
  return {
    getAttribute: (name) => (name in attrs ? attrs[name] : null),
    closest(selector) {
      if (selector.includes("[data-aid]")) return "data-aid" in attrs ? this : null;
      const wanted = selector.split(",").map((s) => s.trim().replace(/^\./, ""));
      return wanted.some((c) => classes.includes(c)) ? this : null;
    },
  };
}

function fakeDoc(cards) {
  return /** @type {any} */ ({ querySelectorAll: () => cards.filter((c) => c.getAttribute("data-aid-member") === null) });
}

describe("card facts from the feed layout", () => {
  const a1 = el({ "data-aid": "a1", "data-decision": "push" }, "sg-lead");
  const a2 = el({ "data-aid": "a2", "data-decision": "high_feed" }, "sg-important");
  const a3 = el({ "data-aid": "a3", "data-decision": "feed" }, "sg-stream", "sg-main");
  const a9 = el({ "data-aid": "a9", "data-aid-member": "" }, "sg-members", "sg-stream", "sg-main");
  const a4 = el({ "data-aid": "a4", "data-decision": "low_feed" }, "sg-box", "sg-brief");
  const doc = fakeDoc([a1, a2, a3, a9, a4]);

  it("names the section, position and decision", () => {
    expect(sectionOf(a1)).toBe("lead");
    expect(sectionOf(a2)).toBe("important");
    expect(sectionOf(a3)).toBe("stream");
    expect(sectionOf(a9)).toBe("member");
    expect(sectionOf(a4)).toBe("brief");
    expect(positionOf(a3, doc)).toBe(3);
    expect(positionOf(a4, doc)).toBe(4); // members are not cards
    expect(cardProps(a2, doc)).toEqual({ pos: 2, decision: "high_feed", section: "important" });
  });
});

describe("referrer", () => {
  it("keeps only another site's host", () => {
    expect(referrerHost("https://wa.me/123?text=x", "signal.example")).toBe("wa.me");
    expect(referrerHost("https://signal.example/login", "signal.example")).toBeUndefined();
    expect(referrerHost("", "signal.example")).toBeUndefined();
    expect(referrerHost("not a url", "signal.example")).toBeUndefined();
  });
});

function fakeWindow() {
  const listeners = new Map();
  const on = (target) => ({
    addEventListener: (type, fn) => listeners.set(`${target}:${type}`, fn),
    removeEventListener: (type) => listeners.delete(`${target}:${type}`),
  });
  const document = {
    ...on("doc"),
    visibilityState: "visible",
    referrer: "",
    body: {},
    querySelectorAll: () => [],
  };
  const win = /** @type {any} */ ({
    ...on("win"),
    document,
    screen: { width: 390, height: 844 },
    location: { host: "signal.example" },
    matchMedia: () => ({ matches: false }),
    navigator: {},
    setInterval: () => 1,
    clearInterval: () => {},
    setTimeout: () => 1,
    clearTimeout: () => {},
  });
  return { win, fire: (key, event) => listeners.get(key)?.(event), listeners };
}

describe("startTracking", () => {
  it("starts a visit, records clicks on cards, flushes on hide, and stops cleanly", () => {
    const { win, fire, listeners } = fakeWindow();
    const send = vi.fn().mockResolvedValue(null);
    const stop = startTracking({ send, win });
    expect(isTracking()).toBe(true);

    const card = el({ "data-aid": "a2", "data-decision": "high_feed" }, "sg-important");
    win.document.querySelectorAll = () => [card];
    fire("doc:click", { target: card });
    // A click flushes at once (the reader is leaving for the article).
    let events = send.mock.calls.flatMap(([body]) => body.events);
    expect(events.map((e) => e.type)).toEqual(["session_start", "article_open"]);
    expect(events[0].props).toMatchObject({ screen: "390x844", standalone: false });
    expect(events[1]).toMatchObject({ article_id: "a2", props: { pos: 1, decision: "high_feed", section: "important" } });

    track("screen_view", { path: "/results" });
    win.document.visibilityState = "hidden";
    fire("doc:visibilitychange");
    events = send.mock.calls.flatMap(([body]) => body.events);
    expect(events.at(-1)).toMatchObject({ type: "screen_view", path: "/results" });
    expect(send.mock.calls.at(-1)[1]).toEqual({ keepalive: true });

    stop();
    expect(isTracking()).toBe(false);
    expect(listeners.size).toBe(0);
    send.mockClear();
    track("screen_view", { path: "/" });
    expect(send).not.toHaveBeenCalled();
  });
});
