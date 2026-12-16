// Default is same-origin: relative paths served through the Vite dev proxy
// (see vite.config.js). Set VITE_API_BASE_URL only to hit a backend directly
// (cross-origin), e.g. http://127.0.0.1:8000 without the proxy.
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";

// Session-expiry signal (User Platform PR 3, issue #51): any authenticated
// API call that comes back 401 means the cookie session is gone — AuthContext
// listens for this event, clears the user, and redirects to /login. Auth
// routes themselves are excluded (a failed login is not an expired session).
export const AUTH_EXPIRED_EVENT = "signal:auth-expired";

function emitAuthExpired(path) {
  if (typeof window === "undefined" || path.startsWith("/api/auth/")) return;
  window.dispatchEvent(new CustomEvent(AUTH_EXPIRED_EVENT, { detail: { path } }));
}

// Every request gets a deadline (AUDIT_REPORT L2): a backend that accepts the
// connection and then hangs (a long SQLite write lock, a stalled tunnel) would
// otherwise leave screens spinning forever. Long-running ops actions pass
// `{ timeoutMs: null }` because they legitimately run for minutes.
export const API_TIMEOUT_MS = 15000;
const NO_TIMEOUT = { timeoutMs: null };

/**
 * @param {string} path
 * @param {RequestInit} [options]
 * @param {{ timeoutMs?: number | null }} [config]
 */
async function apiFetch(path, options = {}, { timeoutMs = API_TIMEOUT_MS } = {}) {
  const url = `${API_BASE_URL}${path}`;
  const method = options.method || "GET";
  /** @type {RequestInit} */
  let fetchOptions = { credentials: "include", ...options };
  let timer;
  let timedOut = false;
  if (timeoutMs) {
    const controller = new AbortController();
    const callerSignal = options.signal;
    if (callerSignal?.aborted) controller.abort(callerSignal.reason);
    callerSignal?.addEventListener("abort", () => controller.abort(callerSignal.reason), { once: true });
    timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeoutMs);
    fetchOptions = { ...fetchOptions, signal: controller.signal };
  }
  const timeoutError = () => new Error(`API ${method} ${path} timed out after ${timeoutMs / 1000}s`);

  try {
    let res;
    try {
      res = await fetch(url, fetchOptions);
    } catch (err) {
      if (timedOut) throw timeoutError();
      if (err?.name === "AbortError") throw err;
      throw new Error(`Cannot reach backend at ${url}: ${err.message}`);
    }
    if (res.status === 401) {
      emitAuthExpired(path);
    }
    if (!res.ok) {
      let detail = "";
      try {
        const body = await res.clone().json();
        detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
      } catch {
        detail = await res.text().catch(() => "");
      }
      throw new Error(`API ${method} ${path} failed (${res.status}): ${detail}`);
    }
    if (res.status === 204 || res.headers?.get("content-length") === "0") {
      return null;
    }
    return await res.json();
  } catch (err) {
    if (timedOut) throw timeoutError();
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

export function getHealth() {
  return apiFetch("/health");
}

export function getProfiles() {
  return apiFetch("/api/profiles");
}

export function getFeed(userId) {
  return apiFetch(`/api/feed/${userId}`);
}

export function getDebugFeed(userId) {
  return apiFetch(`/api/debug/feed/${userId}`);
}

/** Personalized results (issue #178). Consumer surface uses /api/me/results
 * (session identity); getResults(userId) is the admin/QA view-as route. */
export function getMeResults() {
  return apiFetch("/api/me/results");
}

export function getMeResultsGameDetail(gameId) {
  return apiFetch(`/api/me/results/games/${encodeURIComponent(gameId)}/detail`);
}

export function getResultsGameDetail(userId, gameId) {
  return apiFetch(`/api/results/${encodeURIComponent(userId)}/games/${encodeURIComponent(gameId)}/detail`);
}

export function getResults(userId) {
  return apiFetch(`/api/results/${encodeURIComponent(userId)}`);
}

export function getResultsSyncState() {
  return apiFetch("/api/results/sync/state");
}

export function getMeResultsPlayers() {
  return apiFetch("/api/me/results/players");
}

export function getResultsPlayersCatalog() {
  return apiFetch("/api/me/results/players/catalog");
}

export function putMeResultsPlayers(entityIds) {
  return apiFetch("/api/me/results/players", {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ entity_ids: entityIds }),
  });
}

export function submitFeedback(payload) {
  return apiFetch("/api/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getIngestSources() {
  return apiFetch("/api/ingest/sources");
}

export function runIngestion(sourceId) {
  const path = sourceId
    ? `/api/ingest/run?source_id=${encodeURIComponent(sourceId)}`
    : "/api/ingest/run";
  return apiFetch(path, { method: "POST" }, NO_TIMEOUT);
}

export function getIngestRuns(limit = 5) {
  return apiFetch(`/api/ingest/runs?limit=${limit}`);
}

export function getIngestQuality() {
  return apiFetch("/api/ingest/quality");
}

/** Calibration V2 (issue #33) — backend-owned dataset + inference. */
export function getCalibrationItems() {
  return apiFetch("/api/calibration/items");
}

export function previewCalibration(ratings) {
  return apiFetch("/api/calibration/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ratings }),
  });
}

export function applyCalibration(userId, ratings) {
  return apiFetch("/api/calibration/apply", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, ratings }),
  });
}

export function getCalibrationResponses(userId) {
  return apiFetch(`/api/calibration/responses/${encodeURIComponent(userId)}`);
}

/** Feedback learning (issue #34). */
export function getLearningState(userId) {
  return apiFetch(`/api/learning/${encodeURIComponent(userId)}`);
}

export function resetLearning(userId, feature = {}) {
  return apiFetch(`/api/learning/${encodeURIComponent(userId)}/reset`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(feature),
  });
}

export function neverShow(userId, articleId) {
  return apiFetch(`/api/profiles/${encodeURIComponent(userId)}/never_show`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ article_id: articleId }),
  });
}

/** Shadow-mode comparison (issue #32): legacy vs Preference V2 decisions. */
export function getShadowReport(userId) {
  return apiFetch(`/api/debug/shadow/${encodeURIComponent(userId)}`);
}

export function getClassifyStatus() {
  return apiFetch("/api/classify/status");
}

/** @param {{sourceId?: string, limit?: number, dryRun?: boolean, force?: boolean}} options */
export function classifyBackfill({ sourceId, limit, dryRun = false, force = false } = {}) {
  const params = new URLSearchParams();
  if (sourceId) params.set("source_id", sourceId);
  if (limit != null) params.set("limit", String(limit));
  if (dryRun) params.set("dry_run", "true");
  if (force) params.set("force", "true");
  const qs = params.toString();
  return apiFetch(`/api/classify/backfill${qs ? `?${qs}` : ""}`, { method: "POST" }, NO_TIMEOUT);
}

export function resetRssData() {
  return apiFetch("/api/dev/reset-rss-data", { method: "POST" }, NO_TIMEOUT);
}

export function runLlmGatingBenchmark() {
  return apiFetch("/api/dev/benchmark/llm-gating", { method: "POST" }, NO_TIMEOUT);
}

export function getSchedulerStatus() {
  return apiFetch("/api/ingest/scheduler/status");
}

export function runSchedulerNow() {
  return apiFetch("/api/ingest/scheduler/run-now", { method: "POST" }, NO_TIMEOUT);
}

export function getSourceHealth() {
  return apiFetch("/api/ingest/source-health");
}

// ── M7-4/#150 + M7-8/#154: durable scheduler/notification observability ──────

export function getNotificationsHealth() {
  return apiFetch("/api/notifications/health");
}

export function getNotificationEvents(limit = 10) {
  return apiFetch(`/api/notifications/events?limit=${limit}`);
}

// Enable/disable a source at runtime (persisted override; wins over config default).
export function setSourceEnabled(sourceId, enabled) {
  return apiFetch(`/api/ingest/sources/${encodeURIComponent(sourceId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled }),
  });
}

// True when the error came from the shared ingestion lock (HTTP 409).
// apiFetch embeds the status code and the JSON detail in the error message.
export function isIngestionBusyError(err) {
  const msg = err?.message || "";
  return msg.includes("(409)") || msg.includes("ingestion_already_running");
}

/** Auth shell (User Platform PR 3, issue #51). Cookies ride same-origin
 * fetch automatically — no header or token work. */
// ── Owner approval of new accounts (#653), admin only ───────────────────────

export function getAdminSignups(status = "pending") {
  return apiFetch(`/api/admin/signups?status=${encodeURIComponent(status)}`);
}

export function decideSignup(userId, approve) {
  const action = approve ? "approve" : "reject";
  return apiFetch(`/api/admin/signups/${encodeURIComponent(userId)}/${action}`, { method: "POST" });
}

// ── Owner's read-only users screen, admin only ──────────────────────────────

export function getAdminUsers() {
  return apiFetch("/api/admin/users");
}

// ── Owner analytics dashboard (#674, #675), admin only ──────────────────────

export function getAnalyticsPeople(days = 30) {
  return apiFetch(`/api/admin/analytics/people?days=${encodeURIComponent(days)}`);
}

export function getAnalyticsOverview(days = 30) {
  return apiFetch(`/api/admin/analytics/overview?days=${encodeURIComponent(days)}`);
}

export function getAnalyticsPerson(userId, days = 30) {
  return apiFetch(`/api/admin/analytics/people/${encodeURIComponent(userId)}?days=${encodeURIComponent(days)}`);
}

export function getAuthSession() {
  return apiFetch("/api/auth/session");
}

export function authLogin(email, password) {
  return apiFetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
}

export function authSignup({ email, password, displayName }) {
  return apiFetch("/api/auth/signup", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, display_name: displayName || null }),
  });
}

// Email verification (password signups): the signup above only starts a
// pending registration; the emailed link plus the password activates it.
function postAuthJson(path, body) {
  return apiFetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Google sign-in: returns {url}; the caller navigates the whole page there.
export function authGoogleStart() {
  return apiFetch("/api/auth/google/start", { method: "POST" });
}

// The emailed link of a Google sign-up on a non-Gmail address (#329): peek,
// then start the second proof (a Google sign-in; returns {url}).
export function authGoogleVerificationPeek(token) {
  return postAuthJson("/api/auth/verification/google/peek", { token });
}

export function authGoogleVerificationStart(token) {
  return postAuthJson("/api/auth/verification/google/start", { token });
}

// Password reset by email (#200).
export function authForgotPassword(email) {
  return postAuthJson("/api/auth/password/forgot", { email });
}

export function authResetPeek(token) {
  return postAuthJson("/api/auth/password/reset/peek", { token });
}

export function authResetPassword(token, newPassword) {
  return postAuthJson("/api/auth/password/reset", { token, new_password: newPassword });
}

export function authVerificationPeek(token) {
  return postAuthJson("/api/auth/verification/peek", { token });
}

export function authVerificationConfirm(token, password) {
  return postAuthJson("/api/auth/verification/confirm", { token, password });
}

export function authVerificationResend(email, password) {
  return postAuthJson("/api/auth/verification/resend", { email, password });
}

export function authLogout() {
  return apiFetch("/api/auth/logout", { method: "POST" });
}

/** Consumer /api/me/* surface (User Platform PR 5, #53) — session-derived
 * identity; the product uses these under enforcement instead of {user_id}. */
export function getMeProfile() {
  return apiFetch("/api/me/profile");
}

export function getMeFeed() {
  return apiFetch("/api/me/feed");
}

// #249: {last_successful_cycle_at, worker_running} for the feed's age line.
export function getMeFeedFreshness() {
  return apiFetch("/api/me/feed/freshness");
}

export function submitMeFeedback(articleId, action) {
  return apiFetch("/api/me/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ article_id: articleId, action }),
  });
}

// Owner analytics (#673, docs/ANALYTICS.md): a batch of reader usage events.
// keepalive lets the last batch leave while the page is being hidden.
export function postAnalyticsEvents(body, { keepalive = false } = {}) {
  return apiFetch("/api/me/analytics/events", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    keepalive,
  });
}

export function meNeverShow(articleId) {
  return apiFetch("/api/me/never_show", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ article_id: articleId }),
  });
}

export function applyMeCalibration(ratings) {
  return apiFetch("/api/me/calibration/apply", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ratings }),
  });
}

export function getMeCalibrationResponses() {
  return apiFetch("/api/me/calibration/responses");
}

export function getMeLearningState() {
  return apiFetch("/api/me/learning");
}

export function resetMeLearning(feature = {}) {
  return apiFetch("/api/me/learning/reset", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(feature),
  });
}

export function saveMeCalibrationResponses(ratings) {
  return apiFetch("/api/me/calibration/responses", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ratings }),
  });
}

export function completeMeOnboarding() {
  return apiFetch("/api/me/onboarding/complete", { method: "POST" });
}

/** Explicit interests (issues #77/#78/#81/#82, docs/INTERESTS.md). */
export function getTaxonomyCatalog() {
  return apiFetch("/api/taxonomy/catalog");
}

export function getMeInterests() {
  return apiFetch("/api/me/interests");
}

export function putMeInterests({ follows, eventPreferences }) {
  return apiFetch("/api/me/interests", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      follows,
      event_preferences: eventPreferences ?? {},
    }),
  });
}

export function completeMeInterests() {
  return apiFetch("/api/me/interests/complete", { method: "POST" });
}

export function getMeCalibrationItems() {
  return apiFetch("/api/me/calibration/items");
}

/** Account lifecycle (User Platform PR 7, #55). */
export function changeMePassword(currentPassword, newPassword) {
  return apiFetch("/api/me/password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });
}

// Google-only accounts (#331): earn a single-use deletion grant through Google
// (returns {url}; the page navigates there), then delete with it.
export function startMeGoogleDeletion(confirmEmail) {
  return apiFetch("/api/me/account/delete/google/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ confirm_email: confirmEmail }),
  });
}

// Connect / disconnect Google (#330). Connecting returns {url}; the page
// navigates there.
export function startMeGoogleLink(currentPassword) {
  return apiFetch("/api/me/google/link", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ current_password: currentPassword }),
  });
}

export function unlinkMeGoogle(currentPassword) {
  return apiFetch("/api/me/google", {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ current_password: currentPassword }),
  });
}

export function deleteMeAccountWithGrant() {
  return apiFetch("/api/me/account", {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ method: "reauth_grant" }),
  });
}

export function deleteMeAccount(currentPassword) {
  return apiFetch("/api/me/account", {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ current_password: currentPassword }),
  });
}
