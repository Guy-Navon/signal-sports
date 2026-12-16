import React from "react";
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import InterestPicker from "./InterestPicker";

// Two same-named clubs in different sports — the #660 confusion.
const catalog = {
  taxonomy_version: 1,
  sports: [
    { id: "basketball", display_he: "כדורסל", display_en: "Basketball", selectable: true,
      competitions: [{ id: "comp:ibl", kind: "league", display_he: "ליגת ווינר סל",
        display_en: "IBL", selectable: true }] },
    { id: "football", display_he: "כדורגל", display_en: "Football", selectable: true,
      competitions: [{ id: "comp:ligat_haal", kind: "league", display_he: "ליגת העל",
        display_en: "Ligat HaAl", selectable: true }] },
  ],
  teams: [
    { id: "team:maccabi_tlv_bb", sport: "basketball", display_he: "מכבי תל אביב",
      display_en: "Maccabi Tel Aviv", aliases: [], domestic_competition: "comp:ibl",
      memberships: ["comp:ibl"], selectable: true },
    { id: "team:maccabi_tlv_fc", sport: "football", display_he: "מכבי תל אביב",
      display_en: "Maccabi Tel Aviv", aliases: [], domestic_competition: "comp:ligat_haal",
      memberships: ["comp:ligat_haal"], selectable: true },
  ],
  people: [
    { id: "player:deni_avdija", kind: "player", sport: "basketball", display_he: "דני אבדיה",
      display_en: "Deni Avdija", aliases: [], team_id: null, selectable: true },
  ],
};
const follows = [
  { scope: "sport", target_id: "basketball", starred: false },
  { scope: "sport", target_id: "football", starred: false },
];

function render(props) {
  return renderToStaticMarkup(
    <InterestPicker catalog={catalog} follows={follows} onFollowsChange={() => {}} {...props} />,
  );
}

describe("InterestPicker team sport label (#660)", () => {
  it("every team chip names its sport and carries that sport's glyph", () => {
    const html = render({ variant: "onboarding", step: "teams" });
    expect(html).toContain('data-sport="basketball"');
    expect(html).toContain('data-sport="football"');
    expect(html.match(/מכבי תל אביב/g)).toHaveLength(2);
    expect(html).toContain("כדורסל");
    expect(html).toContain("כדורגל");
  });

  it("onboarding shows people as בקרוב, with no person to pick", () => {
    const html = render({ variant: "onboarding", step: "teams" });
    expect(html).toContain("שחקנים ואנשים");
    expect(html).toContain("בקרוב");
    expect(html).not.toContain("דני אבדיה");
  });

  it("the manage page keeps people selectable (existing follows stay editable)", () => {
    const html = render({ variant: "manage" });
    expect(html).toContain("דני אבדיה");
  });
});
