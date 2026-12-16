// Owner analytics (#673, docs/ANALYTICS.md): what a signed-in reader does in
// the app, for the owner's dashboard. Product app only: never imported by the
// public demo (the demo bundle guard forbids the /api/ path it posts to) and
// never started for an admin view-as. No screen recording, no text the reader
// types, no IP (the server keeps none either).
//
// Events queue in memory and leave in small batches: every FLUSH_MS, when the
// queue grows, and when the page is hidden (keepalive). Losing a batch is
// acceptable; breaking the app is not, so every path here swallows errors.

export const FLUSH_MS = 15_000;
export const HEARTBEAT_MS = 15_000;
export const MAX_QUEUE = 30;
const SESSION_KEY = "sg_analytics_session";

/** A random visit id, kept for the tab's life (sessionStorage).
 * @param {any} [storage]
 * @param {any} [random]
 */
export function visitId(storage = globalThis.sessionStorage, random = globalThis.crypto) {
  try {
    const existing = storage?.getItem(SESSION_KEY);
    if (existing && /^[A-Za-z0-9_-]{8,64}$/.test(existing)) return existing;
  } catch {
    // storage blocked: a fresh id per load is fine
  }
  const bytes = new Uint8Array(16);
  if (random?.getRandomValues) random.getRandomValues(bytes);
  else for (let i = 0; i < bytes.length; i += 1) bytes[i] = Math.floor(Math.random() * 256);
  const id = `v${Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")}`;
  try {
    storage?.setItem(SESSION_KEY, id);
  } catch {
    // ignore
  }
  return id;
}

/** Feed section of a card, from the layout it sits in (SignalFeedView).
 * @param {any} el
 */
export function sectionOf(el) {
  if (!el?.closest) return undefined;
  if (el.closest(".sg-lead")) return "lead";
  if (el.closest(".sg-important")) return "important";
  if (el.closest(".sg-latest")) return "latest";
  if (el.closest(".sg-brief")) return "brief";
  if (el.closest(".sg-members")) return "member";
  if (el.closest(".sg-stream, .sg-main")) return "stream";
  if (el.closest(".sg-strip, .results-strip")) return "results";
  return undefined;
}

/** 1-based position of a card among the page's tracked cards (DOM order).
 * @param {any} el
 * @param {any} [root]
 */
export function positionOf(el, root = globalThis.document) {
  const cards = Array.from(root?.querySelectorAll?.("[data-aid]:not([data-aid-member])") ?? []);
  const index = cards.indexOf(el);
  return index >= 0 ? index + 1 : undefined;
}

/** @param {any} el @param {any} [root] */
export function cardProps(el, root) {
  const props = {};
  const pos = positionOf(el, root);
  if (pos !== undefined) props.pos = pos;
  const decision = el.getAttribute?.("data-decision");
  if (decision) props.decision = decision;
  const section = sectionOf(el);
  if (section) props.section = section;
  return props;
}

export function referrerHost(referrer, ownHost) {
  try {
    if (!referrer) return undefined;
    const host = new URL(referrer).host;
    return host && host !== ownHost ? host.slice(0, 60) : undefined;
  } catch {
    return undefined;
  }
}

/**
 * @param {{ send: (body: {session_id: string, events: object[]}, opts: {keepalive: boolean}) => Promise<unknown>,
 *           now?: () => number, sessionId?: string }} deps
 */
export function createTracker({ send, now = () => Date.now(), sessionId = visitId() }) {
  let queue = [];
  let inflight = false;

  function track(type, fields = {}) {
    try {
      queue.push({ type, t: now(), ...fields });
      if (queue.length >= MAX_QUEUE) flush();
    } catch {
      // never break the app
    }
  }

  function flush({ keepalive = false } = {}) {
    if (queue.length === 0 || (inflight && !keepalive)) return;
    const events = queue.slice(0, 100);
    queue = queue.slice(100);
    inflight = true;
    try {
      Promise.resolve(send({ session_id: sessionId, events }, { keepalive }))
        .catch(() => {})
        .finally(() => {
          inflight = false;
        });
    } catch {
      inflight = false;
    }
  }

  return { track, flush, sessionId, pending: () => queue.length };
}

// ── Module singleton: a no-op until the product shell starts it ─────────────

let active = null;

export function track(type, fields) {
  active?.track(type, fields);
}

export function isTracking() {
  return active !== null;
}

/**
 * Start tracking in the browser: session start, active-time heartbeats,
 * card impressions, card clicks, flush on hide. Returns a stop function.
 * @param {{ send: any, win?: any }} opts
 */
export function startTracking({ send, win = globalThis.window }) {
  if (active || !win?.document) return () => {};
  const doc = win.document;
  const tracker = createTracker({ send });
  active = tracker;

  tracker.track("session_start", {
    props: {
      screen: `${win.screen?.width ?? 0}x${win.screen?.height ?? 0}`,
      standalone: Boolean(win.matchMedia?.("(display-mode: standalone)")?.matches || win.navigator?.standalone),
      referrer: referrerHost(doc.referrer, win.location?.host),
    },
  });

  // Active time: counted only while the page is visible.
  let lastBeat = Date.now();
  let carried = 0;
  const beat = () => {
    const t = Date.now();
    if (doc.visibilityState === "visible") carried += Math.min(60, Math.round((t - lastBeat) / 1000));
    lastBeat = t;
    if (carried >= 30) {
      tracker.track("heartbeat", { props: { s: Math.min(60, carried) } });
      carried = 0;
    }
  };
  const beatTimer = win.setInterval(beat, HEARTBEAT_MS);
  const flushTimer = win.setInterval(() => tracker.flush(), FLUSH_MS);

  const onVisibility = () => {
    if (doc.visibilityState === "hidden") {
      beat();
      if (carried > 0) {
        tracker.track("heartbeat", { props: { s: Math.min(60, carried) } });
        carried = 0;
      }
      tracker.flush({ keepalive: true });
    } else {
      lastBeat = Date.now();
    }
  };
  doc.addEventListener("visibilitychange", onVisibility);
  win.addEventListener("pagehide", onVisibility);

  // Impressions: a card counts as seen when half of it is on screen.
  const seen = new WeakSet();
  let observer = null;
  if (typeof win.IntersectionObserver === "function") {
    observer = new win.IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting || seen.has(entry.target)) continue;
        seen.add(entry.target);
        tracker.track("impression", {
          article_id: entry.target.getAttribute("data-aid"),
          props: cardProps(entry.target, doc),
        });
      }
    }, { threshold: 0.5 });
  }
  const observeAll = () => {
    if (!observer) return;
    for (const el of Array.from(doc.querySelectorAll("[data-aid]:not([data-aid-member])"))) {
      if (!seen.has(el)) observer.observe(el);
    }
  };
  observeAll();
  // New cards (another page of the stream, a refreshed feed) are picked up
  // after the DOM settles, not on every mutation.
  let rescan = 0;
  const scheduleScan = () => {
    if (rescan) return;
    rescan = win.setTimeout(() => {
      rescan = 0;
      observeAll();
    }, 500);
  };
  const mutations = typeof win.MutationObserver === "function" ? new win.MutationObserver(scheduleScan) : null;
  mutations?.observe(doc.body, { childList: true, subtree: true });

  // Clicks: article links and "show more" buttons.
  const onClick = (event) => {
    const target = /** @type {Element | null} */ (event.target);
    const link = target?.closest?.("[data-aid]");
    if (link) {
      tracker.track("article_open", { article_id: link.getAttribute("data-aid"), props: cardProps(link, doc) });
      tracker.flush({ keepalive: true });
      return;
    }
    const more = target?.closest?.(".sg-more");
    if (more) tracker.track("more_shown", { props: { section: sectionOf(more) } });
  };
  doc.addEventListener("click", onClick, true);

  return () => {
    win.clearInterval(beatTimer);
    win.clearInterval(flushTimer);
    if (rescan) win.clearTimeout(rescan);
    doc.removeEventListener("visibilitychange", onVisibility);
    win.removeEventListener("pagehide", onVisibility);
    doc.removeEventListener("click", onClick, true);
    observer?.disconnect();
    mutations?.disconnect();
    tracker.flush({ keepalive: true });
    active = null;
  };
}
