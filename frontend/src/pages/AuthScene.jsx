import React from "react";
import { Link } from "react-router-dom";
import { Moon, Sun } from "lucide-react";
import SignalWordmark from "@/components/signal-ui/SignalWordmark";
import { GroundProvider, useGround } from "@/components/signal-ui/useGround";
import "./account-auth.css";

// Utility routes own their Signal scope; they stay outside both app shells.
// They follow the ground the reader picked in the shell (stored per device,
// read before the first paint), white when nothing is stored (#504).
export default function AuthScene(props) {
  return <GroundProvider><AuthSceneContent {...props} /></GroundProvider>;
}

function AuthSceneContent({ kicker = null, title, children }) {
  const { ground, setGround } = useGround();
  const dark = ground === "dark";
  return (
    <div dir="rtl" className="signal-ui sg-auth-scene" data-ground={ground}>
      <div className="sg-auth-scene__bar" aria-hidden="true" />
      <header className="sg-auth-scene__masthead">
        <Link to="/" aria-label="סיגנל, לפיד" className="sg-auth-scene__brand">
          <SignalWordmark />
        </Link>
        {/* #658: signed-out visitors have no account menu, so the sign-in
            screens carry their own dark switch. It writes the shell's ground
            key; the account menu keeps the full white/soft/dark choice. */}
        <button
          type="button"
          className="sg-auth-ground"
          aria-label="מצב כהה"
          aria-pressed={dark}
          onClick={() => setGround(dark ? "light" : "dark")}
        >
          {dark ? <Sun size={20} aria-hidden="true" /> : <Moon size={20} aria-hidden="true" />}
        </button>
      </header>
      <main className="sg-auth-scene__column">
        <header className="sg-auth-scene__heading">
          {kicker && <p className="sg-auth-scene__kicker">{kicker}</p>}
          <h1>{title}</h1>
        </header>
        {children}
      </main>
    </div>
  );
}
