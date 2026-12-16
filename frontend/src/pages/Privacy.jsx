import React from "react";
import { Link } from "react-router-dom";
import AuthScene from "@/pages/AuthScene";

// Short privacy page (#673). What is measured, what is not, who sees it.
// Keep it in step with docs/ANALYTICS.md.
export const PRIVACY_SECTIONS = [
  {
    title: "מה נשמר",
    items: [
      "פרטי החשבון: כתובת מייל ושם תצוגה.",
      "מה שבחרתם לעקוב אחריו: קבוצות, שחקנים, ליגות וענפים.",
      "שימוש באפליקציה: מתי נכנסתם וכמה זמן, אילו מסכים פתחתם, אילו כתבות הוצגו לכם ואילו פתחתם, ולחיצות על כפתורי המשוב.",
      "סוג המכשיר, מערכת ההפעלה, הדפדפן וגודל המסך.",
    ],
  },
  {
    title: "מה לא נשמר",
    items: [
      "אין הקלטת מסך ואין מעקב אחרי מה שאתם מקלידים.",
      "כתובת ה-IP לא נשמרת עם נתוני השימוש.",
      "אין פרסומות ואין מכירה או מסירה של נתונים לאף אחד.",
    ],
  },
  {
    title: "למה ומי רואה",
    items: [
      "כדי לשפר את הפיד: להבין מה מעניין אתכם ומה לא.",
      "רק מפעיל השירות רואה את הנתונים. הם שמורים בשרת של השירות.",
      "מיילים (אימות, אישור הצטרפות) נשלחים דרך ספק דואר. התחברות עם Google עוברת דרך Google.",
    ],
  },
  {
    title: "מחיקה",
    items: ["מחיקת החשבון (בהגדרות החשבון) מוחקת גם את כל נתוני השימוש שלכם."],
  },
];

export default function Privacy() {
  return (
    <AuthScene title="פרטיות">
      <div className="space-y-5 text-sm leading-6" data-testid="privacy-page">
        {PRIVACY_SECTIONS.map((section) => (
          <section key={section.title}>
            <h2 className="font-semibold mb-1">{section.title}</h2>
            <ul className="list-disc pr-5 space-y-1">
              {section.items.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      <p className="mt-6 text-sm sg-auth-muted text-center">
        <Link to="/" className="sg-auth-ink underline underline-offset-4">
          חזרה
        </Link>
      </p>
    </AuthScene>
  );
}
