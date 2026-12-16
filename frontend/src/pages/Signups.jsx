import React, { useCallback, useEffect, useState } from "react";
import { Check, RefreshCw, UserCheck, X } from "lucide-react";
import { decideSignup, getAdminSignups } from "@/api/client";
import PageHeader from "@/components/shared/PageHeader";
import SectionCard from "@/components/shared/SectionCard";
import { consoleAlert, consoleButton } from "@/components/ops/consoleStyles";
import { formatDateTime } from "@/api/normalizers";

// Owner approval of new accounts (#653). Self-service signups wait here until
// the owner approves them; a rejected account can be approved later. Admin
// only (console route + backend require_admin).

export const SIGNUP_FILTERS = [
  { status: "pending", label: "ממתינים" },
  { status: "rejected", label: "נדחו" },
  { status: "all", label: "הכול" },
];

export const SIGNUP_STATUS_LABELS = {
  pending: "ממתין",
  approved: "אושר",
  rejected: "נדחה",
};

export function signupMethodLabel(item) {
  if (item.google) return "Google";
  return item.email_verified_method === "link" ? "סיסמה + מייל" : "סיסמה";
}

// What the admin learns after a decision about the user's email (#667). The
// decision always stands; the email is a courtesy that can fail.
const DECIDED_LABELS = { approved: "אושר/ה", rejected: "נדחה/תה" };
const NOT_SENT_REASONS = { not_sent: "שגיאת שליחה", no_mailer: "לא מוגדר שירות מייל" };

export function decisionNotice(decided) {
  const who = decided.email || "החשבון";
  const verb = DECIDED_LABELS[decided.approval_status] ?? decided.approval_status;
  if (decided.notification === "sent") return { tone: "info", text: `${who} ${verb} ונשלח מייל.` };
  const reason = NOT_SENT_REASONS[decided.notification];
  if (reason) return { tone: "warn", text: `${who} ${verb}, אבל המייל לא נשלח (${reason}).` };
  return null;
}

export default function Signups() {
  const [status, setStatus] = useState("pending");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [notice, setNotice] = useState(null);

  const load = useCallback(async () => {
    try {
      setData(await getAdminSignups(status));
      setError(null);
    } catch (err) {
      setError(err.message);
    }
  }, [status]);

  useEffect(() => {
    load();
  }, [load]);

  async function decide(item, approve) {
    if (!approve && !window.confirm(`לדחות את ${item.email}?`)) return;
    setBusyId(item.id);
    setNotice(null);
    try {
      setNotice(decisionNotice(await decideSignup(item.id, approve)));
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="max-w-3xl space-y-5">
      <PageHeader
        title="בקשות הצטרפות"
        icon={UserCheck}
        subtitle={data ? `${data.pending} ממתינים לאישור` : "טוען…"}
      />
      <SignupsList
        status={status}
        onStatus={setStatus}
        data={data}
        error={error}
        notice={notice}
        busyId={busyId}
        onRefresh={load}
        onDecide={decide}
      />
    </div>
  );
}

export function SignupsList({ status, onStatus, data, error, notice = null, busyId, onRefresh, onDecide }) {
  const items = data?.items ?? [];
  return (
    <SectionCard
      title="חשבונות חדשים"
      icon={UserCheck}
      actions={
        <button type="button" onClick={onRefresh} className={consoleButton("ghost")} data-testid="signups-refresh">
          <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
          רענון
        </button>
      }
    >
      <div className="flex flex-wrap gap-2 mb-3" role="group" aria-label="סינון">
        {SIGNUP_FILTERS.map((f) => (
          <button
            key={f.status}
            type="button"
            aria-pressed={status === f.status}
            onClick={() => onStatus(f.status)}
            className={consoleButton(status === f.status ? "primary" : "ghost", "min-h-[44px]")}
          >
            {f.label}
          </button>
        ))}
      </div>
      {error && <div className={consoleAlert("error")}>{error}</div>}
      {notice && (
        <div role="status" data-testid="signups-notice" className={consoleAlert(notice.tone, "mb-3")}>
          {notice.text}
        </div>
      )}
      {data && items.length === 0 && (
        <p className="text-sm text-text-dim" data-testid="signups-empty">אין בקשות.</p>
      )}
      <ul className="space-y-2" data-testid="signups-list">
        {items.map((item) => (
          <li key={item.id} className="rounded-lg border border-border p-3 space-y-2">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div className="min-w-0">
                <div className="font-medium truncate">{item.display_name || "—"}</div>
                <bdi dir="ltr" className="text-sm text-text-secondary break-all">{item.email}</bdi>
              </div>
              <span className="text-xs text-text-dim">{SIGNUP_STATUS_LABELS[item.approval_status] ?? item.approval_status}</span>
            </div>
            <div className="text-xs text-text-dim">
              נרשם {formatDateTime(item.created_at)} · {signupMethodLabel(item)}
            </div>
            <div className="flex gap-2">
              {item.approval_status !== "approved" && (
                <button
                  type="button"
                  disabled={busyId === item.id}
                  onClick={() => onDecide(item, true)}
                  className={consoleButton("primary", "min-h-[44px]")}
                >
                  <Check className="w-4 h-4" aria-hidden="true" />
                  אישור
                </button>
              )}
              {item.approval_status !== "rejected" && (
                <button
                  type="button"
                  disabled={busyId === item.id}
                  onClick={() => onDecide(item, false)}
                  className={consoleButton("danger", "min-h-[44px]")}
                >
                  <X className="w-4 h-4" aria-hidden="true" />
                  דחייה
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </SectionCard>
  );
}
