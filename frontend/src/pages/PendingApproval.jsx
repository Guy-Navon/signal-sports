import React, { useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw, LogOut } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import SignalWordmark from "@/components/signal-ui/SignalWordmark";
import { GroundProvider, useGround } from "@/components/signal-ui/useGround";
import "@/components/signal-ui/signal-ui.css";
import "@/components/preferences/personalization.css";
import "./onboarding.css";

// Owner approval (#653). A new self-service account is signed in but waits
// here until the owner approves it; every product route answers 403 until
// then. The router (onboardingFlow) sends a waiting account here and an
// approved one away. Standalone like the welcome screen: no AppShell, so no
// product fetches fire.
export default function PendingApproval() {
  return <GroundProvider><Pending /></GroundProvider>;
}

export function pendingCopy(status) {
  if (status === "rejected") {
    return {
      eyebrow: "הבקשה לא אושרה",
      title: "החשבון לא אושר",
      body: "בעל האתר לא אישר את החשבון הזה. אם נראה לך שזו טעות, אפשר לפנות למי ששלח לך את הקישור.",
    };
  }
  return {
    eyebrow: "כמעט שם",
    title: "החשבון ממתין לאישור",
    body:
      "סיגנל נמצא כרגע בגרסת ניסיון סגורה, וכל חשבון חדש מאושר ידנית. " +
      "ברגע שהחשבון יאושר אפשר יהיה להיכנס ולבחור אחרי מה עוקבים.",
  };
}

function Pending() {
  const { ground } = useGround();
  const auth = useAuth();
  const [checking, setChecking] = useState(false);
  const copy = pendingCopy(auth.user?.approval_status);

  async function checkAgain() {
    setChecking(true);
    try {
      // An approved account is redirected away by the router on refresh.
      await auth.refreshSession();
    } finally {
      setChecking(false);
    }
  }

  return (
    <main className="signal-ui sg-welcome" data-ground={ground}>
      <header className="sg-welcome__masthead"><Link to="/" aria-label="סיגנל"><SignalWordmark /></Link></header>
      <div className="sg-welcome__body">
        <p className="sg-personalization__eyebrow">{copy.eyebrow}</p>
        <h1>{copy.title}</h1>
        <p className="sg-welcome__intro">{copy.body}</p>
        {auth.user?.email && (
          <p className="sg-form-note">
            נרשמת עם <bdi dir="ltr">{auth.user.email}</bdi>
          </p>
        )}
        <div className="sg-welcome__actions">
          {auth.user?.approval_status !== "rejected" && (
            <button
              type="button"
              className="sg-form-button sg-form-button--primary"
              onClick={checkAgain}
              disabled={checking}
              data-testid="pending-check"
            >
              <RefreshCw size={15} aria-hidden="true" />
              {checking ? "בודקים…" : "בדיקה שוב"}
            </button>
          )}
          <button type="button" className="sg-form-link" onClick={() => auth.logout()}>
            <LogOut size={15} aria-hidden="true" />
            התנתקות
          </button>
        </div>
      </div>
    </main>
  );
}
