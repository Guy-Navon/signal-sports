"""
Canonical entity registry — teams, players, coaches.

Data rules:
- ``aliases`` are full, specific name forms (Hebrew + English), lowercase-matched.
  A club FAMILY name alone ("מכבי", "הפועל", "עירוני", 'בית"ר') is never an alias.
- Entities of different sports may share an alias (e.g. "מכבי תל אביב"). The
  resolver treats such a mention as ambiguous unless sport evidence picks a side.
- ``guarded=True`` marks basketball entities whose bare name usually means the
  football club in Israeli coverage (European multi-sport clubs). They resolve
  only with basketball evidence. Israeli multi-sport clubs are instead modeled
  as two explicit entities (basketball + football) sharing aliases.
- ``legacy_name`` is the display string used across Article.entities, profiles,
  and the relevance engine today. PR 1 emits legacy names; canonical IDs become
  persistable article facts in PR 2.
- ``memberships`` = competitions the entity currently participates in
  (competition_id, season). ``season=None`` means "current". The season slot
  exists so temporal membership can be added later without changing the schema.
"""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class TaxonomyEntity:
    id: str
    kind: str                                   # team | player | coach | executive
    sport: str                                  # basketball | football | tennis
    display_he: str
    display_en: str
    legacy_name: str
    aliases: tuple[str, ...]
    family: Optional[str] = None                # club family name (מכבי / הפועל / …)
    domestic_competition: Optional[str] = None  # comp:* id
    memberships: tuple[tuple[str, Optional[str]], ...] = ()
    guarded: bool = False                       # resolve only with matching sport evidence
    # Only meaningful together with `guarded` (#190). True means the other-sport
    # club sharing this club's SHORT name has a DIFFERENT full name, so the full
    # canonical name is sport-safe on its own and may resolve without sport
    # evidence. False (the default) is the safe case: European multi-sport clubs
    # like Real Madrid or Bayern Munich share their full name across sports, so
    # nothing about the name proves the sport and evidence stays mandatory.
    full_name_disambiguates: bool = False
    team_id: Optional[str] = None               # for players/coaches/executives: current team
    # Aliases that match only as a standalone Hebrew word (#229). The resolver is a raw
    # substring scanner; a short bare surname like "דיץ" sits inside Slavic names
    # ("מלאדיץ'"). Opt-in per alias, so every existing alias behaves exactly as before.
    word_bounded_aliases: tuple[str, ...] = ()
    # #259: a mention implies the club (``team_id``), like a coach or an executive: the
    # classifier emits the TEAM, not the person, and the person is not followable on their
    # own (they ride on their club). For roster players whose own follow is not offered.
    implies_team: bool = False
    # #415: aliases that are a bare city or nickname ("קינגס", "שיקגו", "מילווקי") and
    # collide with people, places and other sports. They resolve only with basketball
    # evidence (see the resolver): an explicit basketball sport context, an NBA/basketball
    # word in the text, or another basketball entity named beside them.
    context_aliases: tuple[str, ...] = ()


def _team(
    id: str,
    sport: str,
    display_he: str,
    display_en: str,
    legacy_name: str,
    aliases: tuple[str, ...],
    family: Optional[str] = None,
    domestic: Optional[str] = None,
    extra_memberships: tuple[str, ...] = (),
    guarded: bool = False,
    full_name_disambiguates: bool = False,
    context_aliases: tuple[str, ...] = (),
    word_bounded_aliases: tuple[str, ...] = (),
) -> TaxonomyEntity:
    memberships = tuple(
        (comp, None) for comp in ((domestic,) if domestic else ()) + extra_memberships
    )
    return TaxonomyEntity(
        id=id, kind="team", sport=sport,
        display_he=display_he, display_en=display_en, legacy_name=legacy_name,
        aliases=aliases, family=family,
        full_name_disambiguates=full_name_disambiguates,
        domestic_competition=domestic, memberships=memberships, guarded=guarded,
        context_aliases=context_aliases, word_bounded_aliases=word_bounded_aliases,
    )


# Club family names — never aliases of a specific team. A bare family mention
# is recorded by the resolver as a family_mention and resolves to no entity.
FAMILY_NAMES: tuple[str, ...] = (
    "מכבי", "הפועל", "עירוני", 'בית"ר', "בית״ר",
    "maccabi", "hapoel", "ironi", "beitar",
)


def _geresh_variants(*aliases: str) -> tuple[str, ...]:
    """Each alias plus its geresh spellings (' ׳ `): Israeli sites write all three, and the
    resolver matches characters exactly ("ג`ייקוב טופין", "ואסה מיציץ`" in the corpus)."""
    out: list[str] = []
    for a in aliases:
        for g in ("'", "׳", "`"):
            v = a.replace("'", g)
            if v not in out:
                out.append(v)
    return tuple(out)


def _club_person(id: str, kind: str, display_he: str, display_en: str, team_id: str,
                 aliases: tuple[str, ...]) -> TaxonomyEntity:
    """#259: an Israeli-league basketball person whose mention implies the club. Every alias
    is word-bounded (a raw substring scan finds "בריסט" in "בריסטול" and "מדר" in "מדריד")."""
    all_aliases = _geresh_variants(*aliases)
    return TaxonomyEntity(
        id=id, kind=kind, sport="basketball", display_he=display_he, display_en=display_en,
        legacy_name=display_en, aliases=all_aliases, team_id=team_id,
        word_bounded_aliases=all_aliases, implies_team=True,
    )


def _person(id: str, sport: str, display_he: str, display_en: str, aliases: tuple[str, ...],
            team_id: Optional[str] = None,
            memberships: tuple[tuple[str, Optional[str]], ...] = ()) -> TaxonomyEntity:
    """#661: a followable person (not ``implies_team``). Every alias is word-bounded, as in
    #259: a raw substring scan finds "מסי" in "מסיבה" and "קיין" in "דוקיין". ``team_id``
    only when the club is in the taxonomy (abstention otherwise); it is not emitted as an
    entity, it feeds results and display."""
    all_aliases = _geresh_variants(*aliases)
    return TaxonomyEntity(
        id=id, kind="player", sport=sport, display_he=display_he, display_en=display_en,
        legacy_name=display_en, aliases=all_aliases, team_id=team_id,
        memberships=memberships, word_bounded_aliases=all_aliases,
    )


_ALL_ENTITIES: tuple[TaxonomyEntity, ...] = (
    # ══ Israeli basketball — Winner League ═══════════════════════════════════
    _team("team:maccabi_tlv_bb", "basketball", "מכבי תל אביב", "Maccabi Tel Aviv",
          "Maccabi Tel Aviv Basketball",
          ("מכבי תל אביב", 'מכבי ת"א', "מכבי ת״א", "מכבי תא",
           "maccabi tel aviv", "maccabi tlv", "maccabi t.a."),
          family="מכבי", domestic="comp:ibl", extra_memberships=("comp:euroleague",)),
    _team("team:hapoel_tlv_bb", "basketball", "הפועל תל אביב", "Hapoel Tel Aviv",
          "Hapoel Tel Aviv Basketball",
          ("הפועל תל אביב", 'הפועל ת"א', "הפועל ת״א", "הפועל תא",
           "hapoel tel aviv", "hapoel tlv", "hapoel t.a."),
          family="הפועל", domestic="comp:ibl", extra_memberships=("comp:euroleague",)),
    _team("team:hapoel_jlm_bb", "basketball", "הפועל ירושלים", "Hapoel Jerusalem",
          "Hapoel Jerusalem Basketball",
          ("הפועל ירושלים", "hapoel jerusalem"),
          family="הפועל", domestic="comp:ibl", extra_memberships=("comp:eurocup",)),
    _team("team:hapoel_holon", "basketball", "הפועל חולון", "Hapoel Holon",
          "Hapoel Holon",
          ("הפועל חולון", "hapoel holon"),
          family="הפועל", domestic="comp:ibl"),
    _team("team:bnei_herzliya", "basketball", "בני הרצליה", "Bnei Herzliya",
          "Bnei Herzliya",
          ("בני הרצליה", "bnei herzliya", "bney herzliya"),
          domestic="comp:ibl"),
    # Bare "אילת" added in #190: nine corpus articles mention it and all nine are
    # basketball — the city's name carries no competing club in this registry.
    _team("team:hapoel_eilat", "basketball", "הפועל אילת", "Hapoel Eilat",
          "Hapoel Eilat",
          ("הפועל אילת", "אילת", "hapoel eilat", "eilat"),
          family="הפועל", domestic="comp:ibl"),
    _team("team:hapoel_galil_gilboa", "basketball", "הפועל גלבוע גליל", "Hapoel Galil Gilboa",
          "Hapoel Galil Gilboa",
          ("הפועל גלבוע גליל", "גלבוע גליל", "גליל גלבוע", "גלבוע עליון",
           "hapoel gilboa galil", "gilboa galil", "hapoel galil gilboa"),
          family="הפועל", domestic="comp:ibl"),
    # Hapoel HaEmek — the merger of Hapoel Afula and the former Hapoel Gilboa/Galil,
    # now in the Israeli top league (owner-confirmed, 2026-09-16; it is NOT
    # `team:emek_yizrael_bb`, the open question in docs/TAXONOMY.md's #190 audit).
    # Bare "העמק": 7 corpus mentions, all basketball, all stored entities=[] — the
    # same evidence bar as bare "אילת" above. No football club in this registry
    # carries the form, and it is not a substring of "עמק יזרעאל" (no ה prefix).
    # `team:hapoel_galil_gilboa` stays for historical coverage of the predecessor.
    _team("team:hapoel_haemek", "basketball", "הפועל העמק", "Hapoel HaEmek",
          "Hapoel HaEmek",
          ("הפועל העמק", "העמק", "hapoel haemek", "hapoel ha'emek", "haemek"),
          family="הפועל", domestic="comp:ibl"),
    _team("team:ironi_ramat_gan", "basketball", "עירוני רמת גן", "Ironi Ramat Gan",
          "Ironi Ramat Gan",
          ("עירוני רמת גן", "ironi ramat gan"),
          family="עירוני", domestic="comp:ibl"),
    # Sektzia Ness Ziona (football) shares the bare "נס ציונה" form → guarded.
    _team("team:ironi_ness_ziona", "basketball", "עירוני נס ציונה", "Ironi Ness Ziona",
          "Ironi Ness Ziona",
          ("עירוני נס ציונה", "נס ציונה", "ironi ness ziona", "ness ziona"),
          family="עירוני", domestic="comp:ibl", guarded=True,
          # The football club is SEKTZIA Ness Ziona — only the bare town form
          # collides, so the full club name resolves without sport evidence.
          full_name_disambiguates=True),
    _team("team:emek_yizrael_bb", "basketball", "עמק יזרעאל", "Emek Yizrael",
          "Emek Yizrael Basketball",
          ("עמק יזרעאל", "emek yizrael"),
          domestic="comp:ibl"),
    # ── #190 — clubs the ground truth proved missing (docs/qa/N05_FEED_GROUND_TRUTH.md).
    #    Each one hid articles Guy rated as wanted. Season-volatile roster; see
    #    docs/TAXONOMY.md audit table. ─────────────────────────────────────────
    #
    # Maccabi Ashdod is GUARDED: bare "אשדוד" also names M.S. Ashdod, the football
    # club, which is not in this registry — measured in the corpus (7 mentions:
    # 4 basketball, 1 football, 2 unknown including "מ.ס אשדוד"). Guarding means the
    # bare form resolves only with basketball evidence, which both hidden articles
    # already carry, while the football mentions keep abstaining.
    # NAME NOT VERIFIED: every corpus mention of the basketball club is the bare
    # town form ("אשדוד"); no article names it in full, so the display name below
    # is a reasonable assumption, NOT evidence. It therefore does NOT declare
    # full_name_disambiguates — the guard plus basketball evidence is what
    # actually resolves these rows, and that part IS evidence-backed. Confirm the
    # club's real name before relying on the full form anywhere.
    _team("team:maccabi_ashdod", "basketball", "מכבי אשדוד", "Maccabi Ashdod",
          "Maccabi Ashdod",
          ("מכבי אשדוד", "אשדוד", "maccabi ashdod", "ashdod"),
          family="מכבי", domestic="comp:ibl", guarded=True),
    # Hapoel Galil ELYON is a DIFFERENT club from Hapoel Galil Gilboa above — the
    # registry had only the latter, so "גליל עליון" resolved to nothing. All ten
    # corpus mentions are basketball, so no guard is warranted.
    _team("team:hapoel_galil_elyon", "basketball", "הפועל גליל עליון", "Hapoel Galil Elyon",
          "Hapoel Galil Elyon",
          ("הפועל גליל עליון", "גליל עליון", "hapoel galil elyon", "galil elyon"),
          family="הפועל", domestic="comp:ibl"),
    # ── The two clubs from the screenshot regressions — previously absent, the
    #    root cause of "Maccabi" contamination (Cases 1–2). ────────────────────
    _team("team:maccabi_ramat_gan", "basketball", "מכבי רמת גן", "Maccabi Ramat Gan",
          "Maccabi Ramat Gan",
          ("מכבי רמת גן", "maccabi ramat gan"),
          family="מכבי", domestic="comp:ibl"),
    _team("team:maccabi_kiryat_gat", "basketball", "מכבי קריית גת", "Maccabi Kiryat Gat",
          "Maccabi Kiryat Gat",
          ("מכבי קריית גת", "מכבי קרית גת", "maccabi kiryat gat"),
          family="מכבי", domestic="comp:ibl"),
    # ── #40 Part A — evidence-based IBL additions (real-DB coverage / established
    #    top-flight clubs). Roster is season-volatile; see docs/TAXONOMY.md audit. ──
    _team("team:ironi_kiryat_ata", "basketball", "עירוני קריית אתא", "Ironi Kiryat Ata",
          "Ironi Kiryat Ata",
          ("עירוני קריית אתא", "עירוני קרית אתא", "קריית אתא", "קרית אתא",
           "ironi kiryat ata", "kiryat ata"),
          family="עירוני", domestic="comp:ibl"),
    # Shares the bare "הפועל באר שבע" forms with the football club — the resolver's
    # cross-sport ambiguity mechanism handles it (like Maccabi/Hapoel Tel Aviv).
    _team("team:hapoel_beer_sheva_bb", "basketball", "הפועל באר שבע", "Hapoel Beer Sheva BC",
          "Hapoel Beer Sheva Basketball",
          ("הפועל באר שבע", 'הפועל ב"ש', "hapoel beer sheva",
           "הפועל באר שבע/דימונה", "באר שבע/דימונה"),
          family="הפועל", domestic="comp:ibl"),
    _team("team:hapoel_haifa_bb", "basketball", "הפועל חיפה", "Hapoel Haifa BC",
          "Hapoel Haifa Basketball",
          ("הפועל חיפה", "hapoel haifa"),
          family="הפועל", domestic="comp:ibl"),

    # ══ Israeli football (family-name clubs — the contamination sources) ═════
    _team("team:maccabi_tlv_fc", "football", "מכבי תל אביב", "Maccabi Tel Aviv FC",
          "Maccabi Tel Aviv Football",
          ("מכבי תל אביב", 'מכבי ת"א', "מכבי ת״א", "מכבי תא",
           "maccabi tel aviv", "maccabi tlv", "maccabi t.a."),
          family="מכבי", domestic="comp:ligat_haal"),
    _team("team:hapoel_tlv_fc", "football", "הפועל תל אביב", "Hapoel Tel Aviv FC",
          "Hapoel Tel Aviv Football",
          ("הפועל תל אביב", 'הפועל ת"א', "הפועל ת״א", "הפועל תא",
           "hapoel tel aviv", "hapoel tlv", "hapoel t.a."),
          family="הפועל", domestic="comp:ligat_haal"),
    _team("team:hapoel_jlm_fc", "football", "הפועל ירושלים", "Hapoel Jerusalem FC",
          "Hapoel Jerusalem Football",
          ("הפועל ירושלים", "hapoel jerusalem"),
          family="הפועל", domestic="comp:ligat_haal"),
    _team("team:maccabi_haifa_fc", "football", "מכבי חיפה", "Maccabi Haifa",
          "Maccabi Haifa",
          ("מכבי חיפה", "maccabi haifa"),
          family="מכבי", domestic="comp:ligat_haal"),
    _team("team:maccabi_netanya_fc", "football", "מכבי נתניה", "Maccabi Netanya",
          "Maccabi Netanya",
          ("מכבי נתניה", "maccabi netanya"),
          family="מכבי", domestic="comp:ligat_haal"),
    _team("team:maccabi_petah_tikva_fc", "football", "מכבי פתח תקווה", "Maccabi Petah Tikva",
          "Maccabi Petah Tikva",
          ("מכבי פתח תקווה", 'מכבי פ"ת', "מכבי פ״ת", "maccabi petah tikva"),
          family="מכבי", domestic="comp:ligat_haal"),
    _team("team:maccabi_jaffa_fc", "football", "מכבי יפו", "Maccabi Jaffa",
          "Maccabi Jaffa",
          ("מכבי יפו", "maccabi jaffa"),
          family="מכבי", domestic="comp:leumit_fc"),
    _team("team:maccabi_bnei_raina_fc", "football", "מכבי בני ריינה", "Maccabi Bnei Raina",
          "Maccabi Bnei Raina",
          ("מכבי בני ריינה", "בני ריינה", "maccabi bnei raina"),
          family="מכבי", domestic="comp:ligat_haal"),
    _team("team:maccabi_herzliya_fc", "football", "מכבי הרצליה", "Maccabi Herzliya",
          "Maccabi Herzliya",
          ("מכבי הרצליה", "maccabi herzliya"),
          family="מכבי", domestic="comp:leumit_fc"),
    _team("team:beitar_jlm_fc", "football", 'בית"ר ירושלים', "Beitar Jerusalem",
          "Beitar Jerusalem",
          ('בית"ר ירושלים', "בית״ר ירושלים", "beitar jerusalem"),
          family='בית"ר', domestic="comp:ligat_haal"),
    _team("team:hapoel_beer_sheva_fc", "football", "הפועל באר שבע", "Hapoel Beer Sheva",
          "Hapoel Beer Sheva",
          ("הפועל באר שבע", 'הפועל ב"ש', "hapoel beer sheva"),
          family="הפועל", domestic="comp:ligat_haal"),
    # Registered alongside the new basketball club so the shared "הפועל חיפה" forms
    # stay cross-sport ambiguous instead of silently resolving to one sport.
    _team("team:hapoel_haifa_fc", "football", "הפועל חיפה", "Hapoel Haifa",
          "Hapoel Haifa Football",
          ("הפועל חיפה", "hapoel haifa"),
          family="הפועל", domestic="comp:ligat_haal"),

    # ══ EuroLeague / EuroCup clubs (guarded: bare names usually mean football) ═
    _team("team:olympiacos_bb", "basketball", "אולימפיאקוס", "Olympiacos",
          "Olympiacos Basketball",
          ("אולימפיאקוס", "olympiacos", "olympiacos basketball", "olympiacos bc",
           "olympiacos piraeus"),
          domestic="comp:greek_basket", extra_memberships=("comp:euroleague",), guarded=True),
    _team("team:panathinaikos_bb", "basketball", "פנאתינייקוס", "Panathinaikos",
          "Panathinaikos Basketball",
          ("פנאתינייקוס", "פנאתינאיקוס", "panathinaikos", "panathinaikos basketball",
           "panathinaikos bc"),
          domestic="comp:greek_basket", extra_memberships=("comp:euroleague",), guarded=True),
    _team("team:real_madrid_bb", "basketball", "ריאל מדריד", "Real Madrid",
          "Real Madrid Basketball",
          ("ריאל מדריד", "real madrid", "real madrid basketball", "real madrid baloncesto"),
          domestic="comp:acb", extra_memberships=("comp:euroleague",), guarded=True),
    _team("team:barcelona_bb", "basketball", "ברצלונה", "FC Barcelona",
          "FC Barcelona Basketball",
          ("ברצלונה", "barcelona", "fc barcelona", "barca", "barça",
           "barcelona basketball", "fc barcelona basketball"),
          domestic="comp:acb", extra_memberships=("comp:euroleague",), guarded=True),
    _team("team:fenerbahce_bb", "basketball", "פנרבחצ'ה", "Fenerbahce",
          "Fenerbahce Basketball",
          ("פנרבחצ'ה", "פנרבחצה", "fenerbahce", "fenerbahce beko", "fenerbahce basketball"),
          domestic="comp:bsl", extra_memberships=("comp:euroleague",), guarded=True),
    # Bare Hebrew "אפס" intentionally NOT an alias — it means "zero".
    _team("team:anadolu_efes", "basketball", "אנאדולו אפס", "Anadolu Efes",
          "Anadolu Efes",
          ("אנאדולו אפס", "אנדולו אפס", "anadolu efes", "efes"),
          domestic="comp:bsl", extra_memberships=("comp:euroleague",), guarded=True),
    _team("team:partizan_bb", "basketball", "פרטיזן בלגרד", "Partizan Belgrade",
          "Partizan Belgrade",
          ("פרטיזן", "פרטיזן בלגרד", "partizan", "partizan belgrade"),
          extra_memberships=("comp:euroleague",), guarded=True),
    _team("team:crvena_zvezda_bb", "basketball", "הכוכב האדום", "Crvena Zvezda",
          "Crvena Zvezda",
          ("הכוכב האדום", "צרוונה זבזדה", "crvena zvezda", "red star", "red star belgrade"),
          extra_memberships=("comp:euroleague",), guarded=True),
    _team("team:monaco_bb", "basketball", "מונאקו", "AS Monaco",
          "AS Monaco Basketball",
          ("מונאקו", "מונקו", "monaco", "as monaco", "as monaco basketball"),
          domestic="comp:lnb", extra_memberships=("comp:euroleague",), guarded=True),
    _team("team:virtus_bologna", "basketball", "וירטוס בולוניה", "Virtus Bologna",
          "Virtus Bologna",
          ("וירטוס בולוניה", "וירטוס", "virtus bologna", "virtus"),
          domestic="comp:lba", extra_memberships=("comp:euroleague",)),
    # ── #40 Part A — EuroLeague 2025-26 completion (remaining 8 of 20 clubs).
    #    Clubs whose domestic league is untracked (German BBL, Lithuanian LKL,
    #    ABA) carry the EuroLeague membership only, like Partizan/Crvena Zvezda. ──
    _team("team:baskonia", "basketball", "בסקוניה", "Baskonia",
          "Baskonia",
          ("בסקוניה", "baskonia", "saski baskonia"),
          domestic="comp:acb", extra_memberships=("comp:euroleague",)),
    _team("team:valencia_bb", "basketball", "ולנסיה", "Valencia Basket",
          "Valencia Basket",
          ("ולנסיה", "ולנסיה באסקט", "valencia", "valencia basket"),
          domestic="comp:acb", extra_memberships=("comp:euroleague",), guarded=True),
    _team("team:olimpia_milano", "basketball", "אולימפיה מילאנו", "Olimpia Milano",
          "Olimpia Milano",
          ("אולימפיה מילאנו", "מילאנו", "olimpia milano", "ea7 milano",
           "armani milano", "milano"),
          domestic="comp:lba", extra_memberships=("comp:euroleague",), guarded=True),
    _team("team:asvel", "basketball", "אזוול וילרבאן", "ASVEL Villeurbanne",
          "ASVEL Villeurbanne",
          ("אזוול", "וילרבאן", "אזוול וילרבאן", "asvel", "ldlc asvel",
           "asvel villeurbanne"),
          domestic="comp:lnb", extra_memberships=("comp:euroleague",)),
    _team("team:paris_bb", "basketball", "פריז באסקטבול", "Paris Basketball",
          "Paris Basketball",
          ("פריז", "פריז באסקטבול", "paris", "paris basketball"),
          domestic="comp:lnb", extra_memberships=("comp:euroleague",), guarded=True),
    _team("team:bayern_munich_bb", "basketball", "באיירן מינכן", "Bayern Munich",
          "Bayern Munich Basketball",
          ("באיירן מינכן", "באיירן", "bayern munich", "bayern", "fc bayern"),
          extra_memberships=("comp:euroleague",), guarded=True),
    _team("team:zalgiris", "basketball", "ז'לגיריס קובנה", "Zalgiris Kaunas",
          "Zalgiris Kaunas",
          ("ז'לגיריס", "זלגיריס", "ז'לגיריס קובנה", "זלגיריס קובנה",
           "zalgiris", "zalgiris kaunas"),
          extra_memberships=("comp:euroleague",)),
    _team("team:dubai_bb", "basketball", "דובאי", "Dubai Basketball",
          "Dubai Basketball",
          ("דובאי", "dubai", "dubai basketball", "dubai bc"),
          extra_memberships=("comp:euroleague",), guarded=True),
    # ── EuroCup clubs relevant to Israeli coverage (issue #62) ────────────────
    # Budućnost Podgorica — multi-sport club (football side exists) → guarded,
    # consistent with the Partizan/Crvena Zvezda policy. Domestic league (ABA /
    # Montenegrin) untracked; EuroCup membership only. Evidence: golden C15
    # (Justin Smith signing) — the club was previously unresolvable.
    _team("team:buducnost_bb", "basketball", "בודוצ'נוסט", "Buducnost",
          "Buducnost",
          ("בודוצ'נוסט", "בודוצנוסט", "buducnost", "budućnost",
           "buducnost voli", "kk buducnost"),
          extra_memberships=("comp:eurocup",), guarded=True),

    # ══ NBA teams (single-sport in Israeli coverage — unguarded) ══════════════
    _team("team:ny_knicks", "basketball", "ניו יורק ניקס", "New York Knicks",
          "New York Knicks",
          ("ניקס", "ניו יורק ניקס", "new york knicks", "knicks", "ny knicks"),
          domestic="comp:nba"),
    _team("team:la_lakers", "basketball", "לוס אנג'לס לייקרס", "Los Angeles Lakers",
          "Los Angeles Lakers",
          ("לייקרס", "לוס אנג'לס לייקרס", "lakers", "los angeles lakers", "la lakers"),
          domestic="comp:nba"),
    _team("team:boston_celtics", "basketball", "בוסטון סלטיקס", "Boston Celtics",
          "Boston Celtics",
          ("סלטיקס", "בוסטון סלטיקס", "celtics", "boston celtics"),
          domestic="comp:nba"),
    _team("team:portland_blazers", "basketball", "פורטלנד בלייזרס", "Portland Trail Blazers",
          "Portland Trail Blazers",
          ("בלייזרס", "פורטלנד", "פורטלנד בלייזרס", "trail blazers",
           "portland trail blazers", "blazers"),
          domestic="comp:nba"),
    _team("team:washington_wizards", "basketball", "וושינגטון וויזארדס", "Washington Wizards",
          "Washington Wizards",
          ("וויזארדס", "ויזארדס", "וושינגטון וויזארדס", "wizards", "washington wizards"),
          domestic="comp:nba"),
    _team("team:cleveland_cavaliers", "basketball", "קליבלנד קאבלירס", "Cleveland Cavaliers",
          "Cleveland Cavaliers",
          ("קאבלירס", "קאבס", "קליבלנד", "קליבלנד קאבלירס", "cavaliers", "cavs",
           "cleveland cavaliers"),
          domestic="comp:nba"),
    # ── #40 Part A — NBA completion (remaining 24 of 30 teams). Alias safety with
    #    the substring resolver: no bare aliases that are common-word substrings
    #    ("nets"⊂cabinets, "kings"⊂vikings, "heat"⊂wheat/להיט, "suns"⊂sunset,
    #    "bucks"=slang money), none shared with football brands ("spurs"=Tottenham,
    #    "wolves"=Wolverhampton, bare "מיאמי"=Inter Miami), no bare "magic"/"jazz"
    #    (Magic Johnson / common words), no bare LA forms (Lakers↔Clippers same-
    #    sport collision is an integrity violation). Hebrew bare-city aliases follow
    #    the existing פורטלנד/קליבלנד precedent where the city is NBA-unique. ──────
    _team("team:brooklyn_nets", "basketball", "ברוקלין נטס", "Brooklyn Nets",
          "Brooklyn Nets",
          ("נטס", "ברוקלין", "ברוקלין נטס", "brooklyn nets", "brooklyn"),
          domestic="comp:nba"),
    _team("team:sacramento_kings", "basketball", "סקרמנטו קינגס", "Sacramento Kings",
          "Sacramento Kings",
          ("קינגס", "סקרמנטו", "סקרמנטו קינגס", "sacramento kings", "sacramento"),
          domestic="comp:nba", context_aliases=("קינגס",)),  # "קינגס קאנגווה" (#415)
    _team("team:atlanta_hawks", "basketball", "אטלנטה הוקס", "Atlanta Hawks",
          "Atlanta Hawks",
          ("הוקס", "אטלנטה", "אטלנטה הוקס", "atlanta hawks", "atlanta"),
          domestic="comp:nba"),
    _team("team:charlotte_hornets", "basketball", "שארלוט הורנטס", "Charlotte Hornets",
          "Charlotte Hornets",
          ("הורנטס", "שארלוט", "שארלוט הורנטס", "charlotte hornets", "hornets"),
          domestic="comp:nba", context_aliases=("שארלוט",)),  # Princess/Charlotte FC (#415)
    _team("team:chicago_bulls", "basketball", "שיקגו בולס", "Chicago Bulls",
          "Chicago Bulls",
          ("בולס", "שיקגו", "שיקגו בולס", "chicago bulls", "bulls"),
          domestic="comp:nba", context_aliases=("שיקגו",)),  # Chicago marathon (#415)
    _team("team:dallas_mavericks", "basketball", "דאלאס מאבריקס", "Dallas Mavericks",
          "Dallas Mavericks",
          ("מאבריקס", "מאברס", "דאלאס", "דאלאס מאבריקס", "dallas mavericks",
           "mavericks", "mavs", "dallas"),
          domestic="comp:nba"),
    _team("team:denver_nuggets", "basketball", "דנבר נאגטס", "Denver Nuggets",
          "Denver Nuggets",
          ("נאגטס", "דנבר", "דנבר נאגטס", "denver nuggets", "nuggets", "denver"),
          # "דנבר" inside "גולדנברג" (#415)
          domestic="comp:nba", word_bounded_aliases=("דנבר",)),
    _team("team:detroit_pistons", "basketball", "דטרויט פיסטונס", "Detroit Pistons",
          "Detroit Pistons",
          ("פיסטונס", "דטרויט", "דטרויט פיסטונס", "detroit pistons", "pistons",
           "detroit"),
          domestic="comp:nba"),
    _team("team:golden_state_warriors", "basketball", "גולדן סטייט ווריורס",
          "Golden State Warriors",
          "Golden State Warriors",
          ("ווריורס", "גולדן סטייט", "גולדן סטייט ווריורס", "golden state warriors",
           "warriors", "golden state"),
          domestic="comp:nba"),
    _team("team:houston_rockets", "basketball", "יוסטון רוקטס", "Houston Rockets",
          "Houston Rockets",
          ("רוקטס", "יוסטון", "יוסטון רוקטס", "houston rockets", "rockets",
           "houston"),
          domestic="comp:nba"),
    _team("team:indiana_pacers", "basketball", "אינדיאנה פייסרס", "Indiana Pacers",
          "Indiana Pacers",
          ("פייסרס", "אינדיאנה", "אינדיאנה פייסרס", "indiana pacers", "pacers",
           "indiana"),
          domestic="comp:nba"),
    _team("team:la_clippers", "basketball", "לוס אנג'לס קליפרס", "LA Clippers",
          "LA Clippers",
          ("קליפרס", "לוס אנג'לס קליפרס", "la clippers", "los angeles clippers",
           "clippers"),
          domestic="comp:nba"),
    _team("team:memphis_grizzlies", "basketball", "ממפיס גריזליס", "Memphis Grizzlies",
          "Memphis Grizzlies",
          ("גריזליס", "ממפיס", "ממפיס גריזליס", "memphis grizzlies", "grizzlies",
           "memphis"),
          domestic="comp:nba"),
    _team("team:miami_heat", "basketball", "מיאמי היט", "Miami Heat",
          "Miami Heat",
          ("מיאמי היט", "miami heat"),
          domestic="comp:nba"),
    _team("team:milwaukee_bucks", "basketball", "מילווקי באקס", "Milwaukee Bucks",
          "Milwaukee Bucks",
          # Bare "באקס" removed (#415): it is ב+אקס ("באקס ה-NBA"); the prefixed forms stay.
          ("הבאקס", "לבאקס", "בבאקס", "מילווקי", "מילווקי באקס", "milwaukee bucks", "milwaukee"),
          domestic="comp:nba", context_aliases=("מילווקי", "milwaukee")),  # Brewers (#415)
    _team("team:minnesota_timberwolves", "basketball", "מינסוטה טימברוולבס",
          "Minnesota Timberwolves",
          "Minnesota Timberwolves",
          ("טימברוולבס", "מינסוטה", "מינסוטה טימברוולבס", "minnesota timberwolves",
           "timberwolves", "minnesota"),
          domestic="comp:nba"),
    _team("team:new_orleans_pelicans", "basketball", "ניו אורלינס פליקנס",
          "New Orleans Pelicans",
          "New Orleans Pelicans",
          ("פליקנס", "ניו אורלינס", "ניו אורלינס פליקנס", "new orleans pelicans",
           "pelicans", "new orleans"),
          domestic="comp:nba"),
    _team("team:okc_thunder", "basketball", "אוקלהומה סיטי ת'אנדר",
          "Oklahoma City Thunder",
          "Oklahoma City Thunder",
          ("ת'אנדר", "תאנדר", "אוקלהומה", "אוקלהומה סיטי ת'אנדר",
           "oklahoma city thunder", "thunder", "okc", "oklahoma"),
          domestic="comp:nba"),
    _team("team:orlando_magic", "basketball", "אורלנדו מג'יק", "Orlando Magic",
          "Orlando Magic",
          ("אורלנדו", "אורלנדו מג'יק", "orlando magic", "orlando"),
          domestic="comp:nba"),
    _team("team:philadelphia_76ers", "basketball", "פילדלפיה סבנטי סיקסרס",
          "Philadelphia 76ers",
          "Philadelphia 76ers",
          ("סיקסרס", "פילדלפיה", "פילדלפיה סבנטי סיקסרס", "philadelphia 76ers",
           "76ers", "sixers", "philadelphia"),
          domestic="comp:nba"),
    _team("team:phoenix_suns", "basketball", "פיניקס סאנס", "Phoenix Suns",
          "Phoenix Suns",
          ("סאנס", "פיניקס", "פיניקס סאנס", "phoenix suns", "phoenix"),
          domestic="comp:nba"),
    _team("team:san_antonio_spurs", "basketball", "סן אנטוניו ספרס",
          "San Antonio Spurs",
          "San Antonio Spurs",
          ("ספרס", "סן אנטוניו", "סן אנטוניו ספרס", "san antonio spurs",
           "san antonio"),
          domestic="comp:nba"),
    _team("team:toronto_raptors", "basketball", "טורונטו ראפטורס", "Toronto Raptors",
          "Toronto Raptors",
          ("ראפטורס", "טורונטו", "טורונטו ראפטורס", "toronto raptors", "raptors",
           "toronto"),
          domestic="comp:nba"),
    _team("team:utah_jazz", "basketball", "יוטה ג'אז", "Utah Jazz",
          "Utah Jazz",
          ("יוטה ג'אז", "יוטה", "utah jazz", "utah"),
          domestic="comp:nba"),

    # ══ Players & coaches ═════════════════════════════════════════════════════
    TaxonomyEntity(
        id="player:deni_avdija", kind="player", sport="basketball",
        display_he="דני אבדיה", display_en="Deni Avdija", legacy_name="Deni Avdija",
        aliases=("דני אבדיה", "אבדיה", "deni avdija", "avdija", "deni"),
        # "deni" is a whole word only: it sits inside "denied", "Denis", "denim" (#415).
        word_bounded_aliases=("deni",),
        memberships=(("comp:nba", None),), team_id="team:portland_blazers",
    ),
    TaxonomyEntity(
        id="player:lebron_james", kind="player", sport="basketball",
        display_he="לברון ג'יימס", display_en="LeBron James", legacy_name="LeBron James",
        aliases=("לברון", "לברון ג'יימס", "lebron", "lebron james"),
        memberships=(("comp:nba", None),), team_id="team:la_lakers",
    ),
    TaxonomyEntity(
        id="player:jalen_brunson", kind="player", sport="basketball",
        display_he="ג'יילן ברונסון", display_en="Jalen Brunson", legacy_name="Jalen Brunson",
        aliases=("ג'יילן ברונסון", "ברונסון", "jalen brunson", "brunson"),
        memberships=(("comp:nba", None),), team_id="team:ny_knicks",
    ),

    # ── Followable people, first batch (#661) ─────────────────────────────────
    # Chosen from corpus demand (docs/qa/PEOPLE_661.md: headline hits and LLM
    # rejected mentions, 2026-05-30..12-14), owner-approved 2026-12-16. Current
    # clubs checked against December headlines; team_id only for clubs in the
    # taxonomy. Bare names only where the corpus hits are this person; full name
    # only for "דניאל פרץ" (Dor Peretz, the verb), "ליאל עבדה" ("עבדה" = worked),
    # "בן שרף", "דני וולף", and Giannis ("יאניס" is also Sfairopoulos).
    # Israelis abroad (football; clubs not in the taxonomy):
    _person("player:manor_solomon", "football", "מנור סולומון", "Manor Solomon",
            ("מנור סולומון", "סולומון", "manor solomon")),
    _person("player:oscar_gloukh", "football", "אוסקר גלוך", "Oscar Gloukh",
            ("אוסקר גלוך", "גלוך", "oscar gloukh", "gloukh")),
    _person("player:daniel_peretz", "football", "דניאל פרץ", "Daniel Peretz",
            ("דניאל פרץ", "daniel peretz")),
    _person("player:liel_abada", "football", "ליאל עבדה", "Liel Abada",
            ("ליאל עבדה", "liel abada")),
    _person("player:anan_khalaili", "football", "ענאן חלאילי", "Anan Khalaili",
            ("ענאן חלאילי", "חלאילי", "anan khalaili", "khalaili")),
    # Israelis abroad (basketball):
    _person("player:danny_wolf", "basketball", "דני וולף", "Danny Wolf",
            ("דני וולף", "danny wolf"),
            team_id="team:brooklyn_nets", memberships=(("comp:nba", None),)),
    _person("player:ben_saraf", "basketball", "בן שרף", "Ben Saraf",
            ("בן שרף", "ben saraf"),
            team_id="team:brooklyn_nets", memberships=(("comp:nba", None),)),
    # Football stars (clubs not in the taxonomy):
    _person("player:lionel_messi", "football", "ליונל מסי", "Lionel Messi",
            ("ליונל מסי", "מסי", "lionel messi", "messi")),
    _person("player:cristiano_ronaldo", "football", "כריסטיאנו רונאלדו", "Cristiano Ronaldo",
            ("כריסטיאנו רונאלדו", "רונאלדו", "cristiano ronaldo")),
    _person("player:kylian_mbappe", "football", "קיליאן אמבפה", "Kylian Mbappe",
            ("קיליאן אמבפה", "אמבפה", "kylian mbappe", "kylian mbappé", "mbappe", "mbappé")),
    _person("player:lamine_yamal", "football", "לאמין ימאל", "Lamine Yamal",
            ("לאמין ימאל", "ימאל", "lamine yamal", "yamal")),
    _person("player:vinicius_junior", "football", "ויניסיוס ג'וניור", "Vinicius Junior",
            ("ויניסיוס ג'וניור", "ויניסיוס", "vinicius junior", "vinícius júnior",
             "vinicius")),
    _person("player:jude_bellingham", "football", "ג'וד בלינגהאם", "Jude Bellingham",
            ("ג'וד בלינגהאם", "בלינגהאם", "jude bellingham")),
    _person("player:harry_kane", "football", "הארי קיין", "Harry Kane",
            ("הארי קיין", "קיין", "harry kane")),
    # Basketball stars (NBA, all 30 clubs are in the taxonomy):
    _person("player:luka_doncic", "basketball", "לוקה דונצ'יץ'", "Luka Doncic",
            ("לוקה דונצ'יץ'", "דונצ'יץ'", "luka doncic", "luka dončić", "doncic", "dončić"),
            team_id="team:la_lakers", memberships=(("comp:nba", None),)),
    _person("player:victor_wembanyama", "basketball", "ויקטור וומבניאמה", "Victor Wembanyama",
            ("ויקטור וומבניאמה", "וומבניאמה", "וומבי", "victor wembanyama", "wembanyama"),
            team_id="team:san_antonio_spurs", memberships=(("comp:nba", None),)),
    _person("player:giannis_antetokounmpo", "basketball", "יאניס אנטטוקומפו",
            "Giannis Antetokounmpo",
            ("יאניס אנטטוקומפו", "אנטטוקומפו", "giannis antetokounmpo", "antetokounmpo",
             "giannis"),
            team_id="team:miami_heat", memberships=(("comp:nba", None),)),
    _person("player:nikola_jokic", "basketball", "ניקולה יוקיץ'", "Nikola Jokic",
            ("ניקולה יוקיץ'", "יוקיץ'", "nikola jokic", "nikola jokić", "jokic", "jokić"),
            team_id="team:denver_nuggets", memberships=(("comp:nba", None),)),
    # Tennis (no clubs):
    _person("player:carlos_alcaraz", "tennis", "קרלוס אלקראס", "Carlos Alcaraz",
            ("קרלוס אלקראס", "אלקראס", "אלקראז", "אלקאראז", "carlos alcaraz", "alcaraz")),
    _person("player:alexander_zverev", "tennis", "אלכסנדר זברב", "Alexander Zverev",
            ("אלכסנדר זברב", "זברב", "alexander zverev", "zverev")),
    _person("player:jannik_sinner", "tennis", "יאניק סינר", "Jannik Sinner",
            ("יאניק סינר", "סינר", "jannik sinner")),
    _person("player:rafael_nadal", "tennis", "רפאל נדאל", "Rafael Nadal",
            ("רפאל נדאל", "נדאל", "rafael nadal", "nadal")),
    _person("player:novak_djokovic", "tennis", "נובאק ג'וקוביץ'", "Novak Djokovic",
            ("נובאק ג'וקוביץ'", "ג'וקוביץ'", "דג'וקוביץ'", "novak djokovic", "djokovic")),
    # Coach link is a data fact (replaces the hardcoded Kattash→Maccabi code rule).
    TaxonomyEntity(
        id="coach:oded_kattash", kind="coach", sport="basketball",
        display_he="עודד קטש", display_en="Oded Kattash", legacy_name="Oded Katash",
        aliases=("עודד קטש", "קטש", "oded kattash", "kattash"),
        memberships=(("comp:ibl", None), ("comp:euroleague", None)),
        team_id="team:maccabi_tlv_bb",
    ),
    # ── Club executives (#229) ────────────────────────────────────────────────
    # Owners, chairmen and investors. Like a coach, a mention implies the club
    # (the classifier emits the TEAM, not the person), so the Maccabi ownership
    # saga reaches Maccabi followers. Not followable on their own (no `exec:`
    # profile scope; not listed in the interest catalog).
    # Alias safety: full names only where the surname is common — bare "מזרחי"
    # also names ex-player Avi Mizrahi and a Beer Sheva lineup; bare "לוין" is a
    # common surname. Bare "רקנאטי" and "שטילמן": every corpus mention (16 / 9) is this
    # saga. Bare "דיץ" is word-bounded: as a substring it also hit "רטקו מלאדיץ'".
    TaxonomyEntity(
        id="exec:shimon_mizrahi", kind="executive", sport="basketball",
        display_he="שמעון מזרחי", display_en="Shimon Mizrahi", legacy_name="Shimon Mizrahi",
        aliases=("שמעון מזרחי", "shimon mizrahi"),
        team_id="team:maccabi_tlv_bb",
    ),
    TaxonomyEntity(
        id="exec:recanati_family", kind="executive", sport="basketball",
        display_he="משפחת רקנאטי", display_en="Recanati family", legacy_name="Recanati family",
        aliases=("משפחת רקנאטי", "רקנאטי", "recanati"),
        team_id="team:maccabi_tlv_bb",
    ),
    TaxonomyEntity(
        id="exec:richard_dietz", kind="executive", sport="basketball",
        display_he="ריצ'רד דיץ", display_en="Richard Dietz", legacy_name="Richard Dietz",
        aliases=("ריצ'רד דיץ", "ריצ'ארד דיץ", "ריצ`ארד דיץ", "דיץ", "richard dietz"),
        word_bounded_aliases=("דיץ",),  # not inside "מלאדיץ'" (a corpus false hit)
        team_id="team:maccabi_tlv_bb",
    ),
    TaxonomyEntity(
        id="exec:jason_levin", kind="executive", sport="basketball",
        display_he="ג'ייסון לוין", display_en="Jason Levin", legacy_name="Jason Levin",
        aliases=_geresh_variants("ג'ייסון לוין", "jason levin"),
        team_id="team:maccabi_tlv_bb",
    ),
    TaxonomyEntity(
        id="exec:arik_shtilman", kind="executive", sport="basketball",
        display_he="אריק שטילמן", display_en="Arik Shtilman", legacy_name="Arik Shtilman",
        aliases=("אריק שטילמן", "שטילמן", "arik shtilman"),
        team_id="team:maccabi_tlv_bb",
    ),

    # ── Israeli-league basketball people (#259) ───────────────────────────────
    # Maccabi and Hapoel Tel Aviv share their names with football clubs, so a story
    # that names only the club resolves to nothing (#345). A player or the coach does
    # prove the sport, and implies the club (``implies_team``). Not followable.
    # Selection (docs/qa/BASKETBALL_PEOPLE_259.md): on the club's 2026-27 roster on the
    # Israeli league's official site (basket.co.il team pages 2111 Maccabi, 2112 Hapoel;
    # checked 2026-10-26, "inactive" = on the club, not registered domestically) AND named
    # in the corpus. Alias safety: all aliases word-bounded; a bare surname only when every
    # corpus hit is this person. Full name only for "קלארק" (Caitlin Clark), "הורד" (a Hebrew
    # verb), "ליף", "וואלאס", "האנטר", "גינת", "טימור", "בלאט" (David Blatt), "בראיינט"
    # (Kobe), "לידיי" ("לידיים"), "קופי", "קרינגטון", "ג'רמן". Left out: roster names with
    # no corpus mention. In a national-team story a person proves the sport, not the club.
    # Season data: re-check team_id at every roster change (docs/TAXONOMY.md, "Roster
    # maintenance"; scripts/roster_review.py lists this block).
    _club_person("player:yam_madar", "player", "ים מדר", "Yam Madar", "team:maccabi_tlv_bb",
                 ("ים מדר", "מדר", "yam madar")),
    _club_person("player:bonzie_colson", "player", "בונזי קולסון", "Bonzie Colson",
                 "team:maccabi_tlv_bb", ("בונזי קולסון", "קולסון", "bonzie colson")),
    _club_person("player:john_dibartolomeo", "player", "ג'ון דיברתולומאו", "John DiBartolomeo",
                 "team:maccabi_tlv_bb",
                 ("ג'ון דיברתולומאו", "ג'ון דיברתולומיאו", "דיברתולומאו", "דיברתולומיאו",
                  "john dibartolomeo")),
    _club_person("player:jimmy_clark", "player", "ג'ימי קלארק", "Jimmy Clark III",
                 "team:maccabi_tlv_bb", ("ג'ימי קלארק", "jimmy clark")),
    _club_person("player:oshae_brissett", "player", "אושיי בריסט", "Oshae Brissett",
                 "team:maccabi_tlv_bb", ("אושיי בריסט", "בריסט", "oshae brissett")),
    _club_person("player:daniel_theis", "player", "דניאל תייס", "Daniel Theis",
                 "team:maccabi_tlv_bb", ("דניאל תייס", "תייס", "daniel theis")),
    _club_person("player:tj_leaf", "player", "טי ג'יי ליף", "T. J. Leaf", "team:maccabi_tlv_bb",
                 ("טי ג'יי ליף", "טי.ג'יי ליף", "tj leaf")),
    _club_person("player:jaylen_hoard", "player", "ג'יילן הורד", "Jaylen Hoard",
                 "team:maccabi_tlv_bb", ("ג'יילן הורד", "jaylen hoard")),
    _club_person("player:iffe_lundberg", "player", "איפה לונדברג", "Iffe Lundberg",
                 "team:maccabi_tlv_bb", ("איפה לונדברג", "לונדברג", "iffe lundberg")),
    _club_person("player:roman_sorkin", "player", "רומן סורקין", "Roman Sorkin",
                 "team:maccabi_tlv_bb", ("רומן סורקין", "סורקין", "roman sorkin")),
    _club_person("player:will_rayman", "player", "וויל ריימן", "Will Rayman", "team:maccabi_tlv_bb",
                 ("וויל ריימן", "ויל ריימן", "ריימן", "will rayman")),
    _club_person("player:keaton_wallace", "player", "קיטון וואלאס", "Keaton Wallace",
                 "team:maccabi_tlv_bb", ("קיטון וואלאס", "keaton wallace")),
    _club_person("player:shane_hunter", "player", "שיין האנטר", "Shane Hunter",
                 "team:maccabi_tlv_bb", ("שיין האנטר", "shane hunter")),
    _club_person("coach:dimitris_itoudis", "coach", "דימיטריס איטודיס", "Dimitris Itoudis",
                 "team:hapoel_tlv_bb", ("דימיטריס איטודיס", "איטודיס", "dimitris itoudis")),
    _club_person("player:dan_oturu", "player", "דן אוטורו", "Daniel Oturu", "team:hapoel_tlv_bb",
                 ("דן אוטורו", "דניאל אוטורו", "אוטורו", "daniel oturu")),
    _club_person("player:jacob_toppin", "player", "ג'ייקוב טופין", "Jacob Toppin",
                 "team:hapoel_tlv_bb", ("ג'ייקוב טופין", "טופין", "jacob toppin")),
    _club_person("player:vasilije_micic", "player", "ואסיליה מיציץ'", "Vasilije Micic",
                 "team:hapoel_tlv_bb",
                 ("ואסיליה מיציץ'", "ואסה מיציץ'", "מיציץ'", "מיצ'יץ'", "vasilije micic")),
    _club_person("player:antonio_blakeney", "player", "אנטוניו בלייקני", "Antonio Blakeney",
                 "team:hapoel_tlv_bb", ("אנטוניו בלייקני", "בלייקני", "antonio blakeney")),
    _club_person("player:bruno_caboclo", "player", "ברונו קאבוקלו", "Bruno Caboclo",
                 "team:hapoel_tlv_bb", ("ברונו קאבוקלו", "קאבוקלו", "bruno caboclo")),
    _club_person("player:tomer_ginat", "player", "תומר גינת", "Tomer Ginat", "team:hapoel_tlv_bb",
                 ("תומר גינת", "tomer ginat")),
    _club_person("player:bar_timor", "player", "בר טימור", "Bar Timor", "team:hapoel_tlv_bb",
                 ("בר טימור", "bar timor")),
    _club_person("player:ishmail_wainright", "player", "ישמעאל וויינרייט", "Ishmail Wainright",
                 "team:hapoel_tlv_bb", ("וויינרייט", "ishmail wainright")),
    _club_person("player:tomas_satoransky", "player", "תומאש סאטורנסקי", "Tomas Satoransky",
                 "team:hapoel_tlv_bb", ("סאטורנסקי", "סטרונסקי", "tomas satoransky")),
    _club_person("player:tamir_blatt", "player", "תמיר בלאט", "Tamir Blatt", "team:hapoel_tlv_bb",
                 ("תמיר בלאט", "tamir blatt")),
    _club_person("player:elijah_bryant", "player", "אלייז'ה בראיינט", "Elijah Bryant",
                 "team:hapoel_tlv_bb", ("אלייז'ה בראיינט", "אלייז'ה בריאנט", "elijah bryant")),
    _club_person("player:eugene_german", "player", "יוג'ין ג'רמן", "Eugene German",
                 "team:hapoel_tlv_bb", ("יוג'ין ג'רמן", "eugene german")),
    _club_person("player:khadeen_carrington", "player", "קאדין קרינגטון", "Khadeen Carrington",
                 "team:hapoel_tlv_bb", ("קאדין קרינגטון", "קדין קרינגטון", "khadeen carrington")),
    _club_person("player:zach_leday", "player", "זאק לידיי", "Zach LeDay", "team:hapoel_tlv_bb",
                 ("זאק לידיי", "zach leday")),
    _club_person("player:amir_coffey", "player", "אמיר קופי", "Amir Coffey", "team:hapoel_tlv_bb",
                 ("אמיר קופי", "amir coffey")),
)

ENTITIES: dict[str, TaxonomyEntity] = {e.id: e for e in _ALL_ENTITIES}

_BY_LEGACY: dict[str, TaxonomyEntity] = {e.legacy_name: e for e in _ALL_ENTITIES}


def entity_by_id(entity_id: str) -> Optional[TaxonomyEntity]:
    return ENTITIES.get(entity_id)


def entity_by_legacy_name(legacy_name: str) -> Optional[TaxonomyEntity]:
    return _BY_LEGACY.get(legacy_name)


def entities_by_sport(sport: str) -> list[TaxonomyEntity]:
    return [e for e in _ALL_ENTITIES if e.sport == sport]


def legacy_sport(legacy_name: str) -> Optional[str]:
    """Sport of a legacy entity display name, or None if unknown to the taxonomy."""
    e = _BY_LEGACY.get(legacy_name)
    return e.sport if e else None
