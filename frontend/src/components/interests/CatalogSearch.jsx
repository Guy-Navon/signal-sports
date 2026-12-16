import React, { useId, useMemo, useState } from "react";
import { Search } from "lucide-react";
import { searchCatalog, isFollowed, sportDisplayName } from "@/components/interests/interestsModel";

const SCOPE_LABELS = { sport: "ענף", competition: "ליגה/טורניר", team: "קבוצה", player: "שחקן" };

// Teams and players carry their sport (#660): "קבוצה · כדורסל".
function scopeLabel(catalog, scope, item) {
  const sport = (scope === "team" || scope === "player") ? sportDisplayName(catalog, item.sport) : "";
  return sport ? `${SCOPE_LABELS[scope]} · ${sport}` : SCOPE_LABELS[scope];
}

// Global search across ALL selectable catalog items — independent of the
// disclosure state. Picking a result adds ONLY that scope (no implicit
// parents; suggestions are the picker's job). includePeople=false (onboarding)
// leaves players out while people are "בקרוב" (#661).
export default function CatalogSearch({ catalog, follows, onPick, includePeople = true }) {
  const inputId = useId();
  const [query, setQuery] = useState("");
  const results = useMemo(
    () => searchCatalog(catalog, query, { includePeople }),
    [catalog, query, includePeople],
  );

  return (
    <div className="sg-catalog-search">
      <label htmlFor={inputId}>{includePeople ? "חיפוש קבוצה, ליגה או שחקן" : "חיפוש קבוצה או ליגה"}</label>
      <div className="sg-catalog-search__input">
        <Search size={18} aria-hidden="true" />
        <input
          id={inputId}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="בעברית או באנגלית"
        />
      </div>
      {results.length > 0 && (
        <div className="sg-catalog-search__results" aria-label="תוצאות חיפוש">
          {results.map(({ scope, item }) => {
            const followed = isFollowed(follows, scope, item.id);
            return (
              <button
                key={`${scope}:${item.id}`}
                type="button"
                disabled={followed}
                onClick={() => {
                  onPick(scope, item.id);
                  setQuery("");
                }}
                className="sg-catalog-search__result"
              >
                <bdi dir="auto">{item.display_he}</bdi>
                <small>
                  {followed ? "במעקב" : scopeLabel(catalog, scope, item)}
                </small>
              </button>
            );
          })}
        </div>
      )}
      {query.trim().length >= 2 && results.length === 0 && <p className="sg-form-note" role="status">לא נמצאו תוצאות. נסו שם אחר בעברית או באנגלית.</p>}
    </div>
  );
}
