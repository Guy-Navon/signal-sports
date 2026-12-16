# Followable people, first batch (#661) — evidence

Date: 2026-12-16. Corpus: the frozen PC copy of the real corpus (14,315 articles,
2026-05-30 → 2026-12-14), read through a scratch copy. Nothing was written to any database.

## Why these people

Two demand signals, both read-only:

1. **LLM `rejected_llm_mentions`** in `classification_trace`: names the LLM saw that the
   taxonomy does not know. Mostly clubs (Real Madrid 131, Manchester United 127), but people
   stand out: Ran Ben Shimon, Alcaraz, Ronaldo, Messi, Manor Solomon, Mourinho, Mbappé…
2. **Headline substring counts** (title + subtitle; all / since 2026-09-15). Rough: some names
   are also words; the resolver check below is the real one.

| Group | Names (hits all / recent) |
|---|---|
| Israelis abroad | Solomon 130/102 · Gloukh 120/90 · Daniel Peretz 98/66 · Danny Wolf 85/61 · Ben Saraf 70/47 · Liel Abada 27/15 · Anan Khalaili 81 (resolver) |
| Football | Messi ~455 · Ronaldo 169/137 · Mbappé 128/72 · Yamal 134/59 · Vinícius 102/57 · Bellingham 83/23 · Kane 44/25 |
| Basketball | Dončić 93/64 · Wembanyama 82/43 · Giannis 78/33 · Jokić 49/36 |
| Tennis | Alcaraz 61/49 · Zverev 46/29 · Sinner 38/16 · Nadal 23/16 · Djokovic 17/13 |

Owner decision (2026-12-16): the list is approved; add Anan Khalaili (and Deni Avdija, already
followable). Ran Ben Shimon is Maccabi Haifa's coach, not the national coach: coaches go in a
separate change, because a coach mention is stored as his club, not himself (following
`coach:oded_kattash` matched 0 of 81 Kattash headlines since 2026-11-01).

Dropped by the facts: Michael Carrick (fired by Manchester United 2026-11-12). Coaches
Mourinho (Real Madrid) and Pochettino (Manchester United) wait for the coach change.

## Current clubs (December headlines)

`team_id` only when the club is in the taxonomy: Danny Wolf and Ben Saraf → Brooklyn Nets
(Saraf also plays in the G League, Long Island); Dončić → Lakers; Wembanyama → Spurs;
Giannis → **Miami Heat** ("יאניס להט במיאמי"); Jokić → Nuggets. Football players abroad and
tennis players carry no team (their clubs are not in the taxonomy).

## Alias safety (resolver over every corpus headline)

All aliases are word-bounded (#259 practice). Full name only: "דניאל פרץ" (Dor Peretz; the
word), "ליאל עבדה" ("עבדה" = "worked"), "דני וולף", "בן שרף", Giannis ("יאניס" alone is also
Yannis Sfairopoulos; so recall is low: 4 hits).

Resolver headline hits (a sample of the hits without the full name was read for each):
Messi 209 · Ronaldo 145 · Solomon 106 · Gloukh 97 · Khalaili 81 · Mbappé 81 · Wembanyama 76 ·
Daniel Peretz 74 · Yamal 73 · Alcaraz 72 · Dončić 70 · Danny Wolf 63 · Ben Saraf 50 ·
Vinícius 50 · Kane 48 · Jokić 39 · Bellingham 33 · Zverev 33 · Sinner 26 · Liel Abada 16 ·
Nadal 15 · Djokovic 15 · Giannis 4.

Known strays (accepted, a handful): "מייקל קיין" (the actor, 2) → Kane; "הסינר השני" (a
metaphor, 1) → Sinner; "טוני נדאל" (the uncle, 1) → Nadal; "מג'די חלאילי" (a coach, 1) →
Khalaili; "כריסטיאנו ג'וניור" (the son) → Ronaldo.

## Effect

- **Census rerun gate** (`feed_ground_truth.py gate --census --facts rerun`): verdict and
  directional drift **identical to main** (main itself fails two checks on the stale
  baseline, #583). No rated row moves.
- **Whole-corpus rerun** (`corpus_rerun_diff.py`, 14,308 rows): 1,649 rows gain a person;
  380 rows gain a sport (unknown → football/tennis/basketball); 32 decision flips, all on
  unrated rows. Golden cases C5ynet/C5walla (Khalaili transfer) and C7 (Messi) now resolve
  the person; decisions unchanged (hidden for both profiles); C5walla no longer needs the LLM.
- **Side effect → #663:** about 24 guy stories go feed → hidden, mostly NBA game roundups
  and Danny Wolf / Ben Saraf game stories. Their clubs used to come from the subtitle (the
  title had no entity); now the title names the player, the subtitle is not read for
  entities, and two players are not participants (#40). Following the person brings them
  back. Two fixes were tried and dropped (they break golden C1 and the #40 contract).
- Stored rows keep their facts: the batch reaches articles ingested after deploy only.

## #663 fix (2026-12-16)

A game-result title (competition-anchored event) that names only people takes the
subtitle's clubs; subtitle people stay out; other events unchanged (golden C1 holds).
Measured against the pre-#661 rerun (14,308 rows):

- The ~24 lost guy stories come back (NBA roundups, Danny Wolf / Ben Saraf games). Left
  hidden: "במשחק הראשון בלי ליונל מסי" (football, correct for guy) and one Ben Saraf
  news story (not a game result).
- New: 16 Deni game stories gain their clubs from the subtitle (e.g. Portland and
  Sacramento, the real game) and go feed → high_feed for guy only, through guy's own Portland
  follow. The Deni fan does not move. No push appears.
- Census rerun gate: verdict and directional drift identical to main.
- Dropped variant: requiring two or more people in the title recovered almost nothing.

