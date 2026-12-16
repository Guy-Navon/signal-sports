import React from "react";
import { Link } from "react-router-dom";

// The reader is told, at the door, that usage is measured (#673,
// docs/ANALYTICS.md). One line under the sign-up/sign-in buttons.
export default function PrivacyNote() {
  return (
    <p className="mt-4 text-xs sg-auth-muted text-center" data-testid="privacy-note">
      אנחנו מודדים את השימוש באפליקציה כדי לשפר את הפיד.{" "}
      <Link to="/privacy" className="sg-auth-ink underline underline-offset-4">
        פרטיות
      </Link>
    </p>
  );
}
