#!/usr/bin/env python3
"""Rebuild lean data/tatbestaende.json: vehicle tags, Streifenbuddy-style Verstoß-Kategorien, auswahlbaum."""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FULL_CANDIDATES = [
    Path("/cursor/stores/bc-b30c805e-9fbe-4cff-97cb-d4f637f1103a/docs/tatbestaende.json"),
    Path("/cursor/stores/self/docs/tatbestaende.json"),
]
OUT = ROOT / "data" / "tatbestaende.json"

MAX_LEAF_SIBLINGS = 12

# Streifenbuddy-aligned Verstoß-Kategorien (L1) plus Oberkategorie Verkehrsunfall.
# Order = tile order at root. Verkehrsunfall gathers all TBs whose text involves Unfall;
# under it, drill-down continues via the same Verstoß-Kategorien as L2.
VERSTOSS_ORDER = [
    ("verkehrsunfall", "Verkehrsunfall"),
    ("geschwindigkeit", "Geschwindigkeit"),
    ("abstand-ueberholen", "Abstand & Überholen"),
    ("vorfahrt-abbiegen", "Vorfahrt & Abbiegen"),
    ("fahrbahn-fahrweise", "Fahrbahn & Fahrweise"),
    ("zeichen-weisungen", "Zeichen & Weisungen"),
    ("halten-parken", "Halten & Parken"),
    ("autobahn-bahnuebergang", "Autobahn & Bahnübergang"),
    ("elektronische-geraete", "Elektronische Geräte"),
    ("alkohol-drogen", "Alkohol & Drogen"),
    ("personen-haltestellen", "Personen & Haltestellen"),
    ("ladung-sicherung", "Ladung & Sicherung"),
    ("fahrzeug-technik", "Fahrzeug & Technik"),
    ("zulassung-fahrerlaubnis", "Zulassung & Fahrerlaubnis"),
    ("unfall-hindernisse", "Unfall & Hindernisse"),
]
VERSTOSS_LABEL = {k: v for k, v in VERSTOSS_ORDER}
VERKEHRSUNFALL_ID = "verkehrsunfall"
VERKEHRSUNFALL_LABEL = "Verkehrsunfall"

# Old L2 theme slug → (verstoß-id, keep_theme_as_l2?)
# keep_theme=True → path becomes [Verstoß, Theme, …rest]; False → [Verstoß, …rest] (theme was the category itself)
THEME_TO_VERSTOSS: dict[str, tuple[str, bool]] = {
    # Geschwindigkeit
    "geschwindigkeit": ("geschwindigkeit", False),
    # Abstand & Überholen
    "abstand": ("abstand-ueberholen", True),
    "ueberholen": ("abstand-ueberholen", True),
    "vorbeifahren": ("abstand-ueberholen", True),
    # Vorfahrt & Abbiegen
    "vorfahrt": ("vorfahrt-abbiegen", True),
    "abbiegen": ("vorfahrt-abbiegen", True),
    "einfahren": ("vorfahrt-abbiegen", True),
    # Fahrbahn & Fahrweise
    "strassenbenutzung": ("fahrbahn-fahrweise", True),
    "fahrstreifen": ("fahrbahn-fahrweise", True),
    "grundregeln": ("fahrbahn-fahrweise", True),
    "besondere-verkehrslagen": ("fahrbahn-fahrweise", True),
    "sport-spiel": ("fahrbahn-fahrweise", True),
    "verbaende": ("fahrbahn-fahrweise", True),
    "tiere": ("fahrbahn-fahrweise", True),
    "umweltschutz": ("fahrbahn-fahrweise", True),
    "uebermaessige-benutzung": ("fahrbahn-fahrweise", True),
    "sonderrechte": ("fahrbahn-fahrweise", True),
    "ausnahmegenehmigung": ("fahrbahn-fahrweise", True),
    "verkehrsunterricht": ("fahrbahn-fahrweise", True),
    "ferien-fahrverbot": ("fahrbahn-fahrweise", True),
    "ferien-ausnahme": ("fahrbahn-fahrweise", True),
    # Zeichen & Weisungen (catalog slug for Vorschriftzeichen is verkehrszeichen)
    "verkehrszeichen": ("zeichen-weisungen", True),
    "richtzeichen": ("zeichen-weisungen", True),
    "rotlicht": ("zeichen-weisungen", True),
    "polizeizeichen": ("zeichen-weisungen", True),
    "blaulicht": ("zeichen-weisungen", True),
    "verkehrseinrichtungen": ("zeichen-weisungen", True),
    "verkehrsbeschraenkungen": ("zeichen-weisungen", True),
    # Halten & Parken
    "halten-parken": ("halten-parken", False),
    "parkzeit": ("halten-parken", True),
    # Autobahn & Bahnübergang
    "autobahn": ("autobahn-bahnuebergang", True),
    "bahnuebergang": ("autobahn-bahnuebergang", True),
    # Elektronische Geräte
    "handy-ablenkung": ("elektronische-geraete", False),
    # Alkohol & Drogen
    "alkohol-drogen": ("alkohol-drogen", False),
    # Personen & Haltestellen
    "oepnv": ("personen-haltestellen", True),
    "personenbefoerderung": ("personen-haltestellen", True),
    "ein-aussteigen": ("personen-haltestellen", True),
    "fussgaenger": ("personen-haltestellen", True),
    "fussgaengerueberweg": ("personen-haltestellen", True),
    # Ladung & Sicherung
    "ladung": ("ladung-sicherung", True),
    "gefahrgut-befoerderer": ("ladung-sicherung", True),
    "gefahrgut-verlader": ("ladung-sicherung", True),
    # Fahrzeug & Technik
    "beleuchtung-stvo": ("fahrzeug-technik", True),
    "halter-inbetriebnahme": ("fahrzeug-technik", True),
    "gewichte": ("fahrzeug-technik", True),
    "licht-stvzo": ("fahrzeug-technik", True),
    "hu-maengel": ("fahrzeug-technik", True),
    "warneinrichtungen": ("fahrzeug-technik", True),
    "schallzeichen": ("fahrzeug-technik", True),
    "beschaffenheit": ("fahrzeug-technik", True),
    "lenkung": ("fahrzeug-technik", True),
    "bremsen": ("fahrzeug-technik", True),
    "bereifung": ("fahrzeug-technik", True),
    "be-mitfuehren": ("fahrzeug-technik", True),
    "gurte": ("fahrzeug-technik", True),
    "geraeusch": ("fahrzeug-technik", True),
    "begrenzungsleuchten": ("fahrzeug-technik", True),
    "zusatz-scheinwerfer": ("fahrzeug-technik", True),
    # Unfall & Hindernisse
    "warnzeichen": ("unfall-hindernisse", True),
    "liegenbleiben": ("unfall-hindernisse", True),
    "unfall": ("unfall-hindernisse", True),
    "verkehrshindernisse": ("unfall-hindernisse", True),
    "verkehrsbeeintraechtigungen": ("unfall-hindernisse", True),
    # Zulassung leftovers
    "ferien-papiere": ("zulassung-fahrerlaubnis", True),
}

# Fallback by L1 vorschrift when theme unknown / missing
VORSCHRIFT_DEFAULT: dict[str, str] = {
    "stvo": "fahrbahn-fahrweise",
    "stvzo": "fahrzeug-technik",
    "fzv": "zulassung-fahrerlaubnis",
    "fev": "zulassung-fahrerlaubnis",
    "stvg": "alkohol-drogen",
    "ekfv": "fahrbahn-fahrweise",
    "sonstige": "ladung-sicherung",
}

# Theme id aliases → keys in THEME_TO_VERSTOSS
THEME_ALIASES: dict[str, str] = {
    "vorschriftzeichen": "verkehrszeichen",
    "handy": "handy-ablenkung",
    "elektronische-geraete": "handy-ablenkung",
    "uebermaessige-strassenbenutzung": "uebermaessige-benutzung",
    "beleuchtung": "beleuchtung-stvo",
    "licht": "licht-stvzo",
    "lenkeinrichtung": "lenkung",
    "be-bauart": "be-mitfuehren",
    "zusaetzliche-scheinwerfer": "zusatz-scheinwerfer",
}


def slugify(label: str) -> str:
    s = unicodedata.normalize("NFKD", label)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower()
    s = s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "x"


def blob(t: dict) -> str:
    parts = [
        t.get("text") or "",
        t.get("textDruck") or "",
        t.get("rechtsgrundlage") or "",
        t.get("rechtsgrundlageDruck") or "",
        t.get("bkat") or "",
        " ".join(t.get("schlagworte") or []),
        " ".join(t.get("pfad") or []),
        t.get("pfadLabel") or "",
        t.get("kategorie") or "",
    ]
    return " ".join(parts).lower()


# Streifenbuddy Frage-1 Fahrzeug-/Bezugskacheln (order = tile order).
FAHRZEUG_ORDER = [
    ("pkw", "Pkw"),
    ("lkw", "Lkw"),
    ("bus", "Bus"),
    ("fahrrad", "Fahrrad"),
    ("e-scooter", "E-Scooter"),
    ("motorrad", "Motorrad, Roller & Mofa"),
    ("fussgaenger", "Fußgänger"),
    ("reiter", "Reiter / Tierführer"),
    ("inline", "Inline-Skates / Rollschuhe"),
    ("unterricht", "Verkehrsbeeinträchtigung & Unterricht"),
]
FAHRZEUG_LABEL = {k: v for k, v in FAHRZEUG_ORDER}
FAHRZEUG_KFZ = ["pkw", "lkw", "bus", "motorrad"]
FAHRZEUG_STRASSE = ["pkw", "lkw", "bus", "motorrad", "fahrrad", "e-scooter"]


def classify_fahrzeug(t: dict) -> tuple[str, list[str]]:
    """Return (primaryTag, appliesToIds) for Streifenbuddy Frage-1 tiles.

    Specific offender texts get narrow tags; general rules apply to the matching
    vehicle set (Kfz-only vs. Straße inkl. Rad/E-Scooter).
    """
    pfad = t.get("pfad") or []
    pfad_l = [p.lower() for p in pfad]
    text = ((t.get("text") or "") + " " + (t.get("textDruck") or "")).lower()
    bkat = str(t.get("bkat") or "")
    kid = str(t.get("kategorieId") or "")

    def result(primary: str, ids: list[str]) -> tuple[str, list[str]]:
        # stable unique order following FAHRZEUG_ORDER
        order = {k: i for i, (k, _) in enumerate(FAHRZEUG_ORDER)}
        uniq = sorted(set(ids), key=lambda x: order.get(x, 99))
        return primary, uniq

    # --- narrow / special participants ---
    if re.search(r"inline-?skates|rollschuh", text):
        return result("inline", ["inline"])

    if kid in ("stvo-33", "stvo-48"):
        return result("unterricht", ["unterricht"])

    if kid == "stvo-28" or re.search(
        r"als verantwortlicher tiere|führten ein tier|tierführer|\breiter\b|"
        r"führer von tieren|mit .*pferd",
        text,
    ):
        return result("reiter", ["reiter"])

    if re.search(r"\bals fu[sß]gänger\b", text) or (
        kid == "stvo-25"
        and re.search(r"\bfu[sß]gänger\b", text)
        and not re.search(r"führer eines|kraftfahrzeug|fahrrad|radfahrer|pkw|lkw|motorrad", text)
    ):
        return result("fussgaenger", ["fussgaenger"])

    # E-Scooter / Elektrokleinstfahrzeuge / MobHV
    if kid.startswith(("ekfv", "mobhv")) or re.search(
        r"elektrokleinstfahrzeug|e-?scooter|elektronische mobilitätshilfe|\bekf\b",
        text,
    ):
        return result("e-scooter", ["e-scooter"])

    # Path vehicle facets (speed tables etc.)
    if any("pkw" in p and "motorrad" in p for p in pfad_l) or any(
        "pkw/motorrad" in p for p in pfad_l
    ):
        return result("pkw", ["pkw", "motorrad"])
    if any(re.search(r"\bpkw\b", p) for p in pfad_l) and not any("lkw" in p for p in pfad_l):
        return result("pkw", ["pkw"])
    if any("motorrad" in p and "pkw" not in p for p in pfad_l):
        return result("motorrad", ["motorrad"])
    if any(p == "lkw/bus" or "lkw/bus" in p or p.startswith("lkw/") for p in pfad_l):
        return result("lkw", ["lkw", "bus"])
    if any("kraftomnibus" in p or re.search(r"\bbus\b", p) for p in pfad_l):
        if any("lkw" in p or "lastkraft" in p for p in pfad_l):
            return result("lkw", ["lkw", "bus"])
        return result("bus", ["bus"])
    if any(
        "fahrrad" in p
        or p in ("rad/ekf", "rad/fußverkehr", "rad/fussverkehr")
        or "radfahrer" in p
        for p in pfad_l
    ):
        if "ekf" in " ".join(pfad_l) or "e-scooter" in " ".join(pfad_l):
            return result("fahrrad", ["fahrrad", "e-scooter"])
        return result("fahrrad", ["fahrrad"])

    # BKat speed bands: 11.1 / 9.1 Pkw·Motorrad, 11.2 / 9.2 Lkw·Bus
    if re.match(r"^(11\.1|9\.1)\b", bkat):
        return result("pkw", ["pkw", "motorrad"])
    if re.match(r"^(11\.2|9\.2)\b", bkat):
        return result("lkw", ["lkw", "bus"])

    # Fahrrad / nichtmotorisiert as offender
    if re.search(
        r"als führer eines nichtmotorisierten|"
        r"nichtmotorisierten fahrzeugs|"
        r"\bals radfahrer\b|\bmit dem fahrrad\b|\bauf dem fahrrad\b|"
        r"\bfahrrad\b.*\b(ohne|nicht|führten|benutzten)\b|"
        r"\b(führten|benutzten)\b.*\bfahrrad\b",
        text,
    ):
        return result("fahrrad", ["fahrrad"])

    # Bus-only (Kraftomnibus without Lkw alternative in placeholders)
    bus_hit = bool(
        re.search(
            r"kraftomnibus|omnibus des linienverkehrs|schulbusses|"
            r"als führer eines (busses|omnibus)",
            text,
        )
    )
    lkw_hit = bool(
        re.search(
            r"\b(lkw|lastkraftwagen|lastzug|sattelzug)\b|"
            r"gefährliche[rn]? güter|gefahrgut|"
            r"zulässigen gesamtmasse von mehr als 3[,.]5",
            text,
        )
    )
    if bus_hit and lkw_hit:
        return result("lkw", ["lkw", "bus"])
    if bus_hit and not lkw_hit:
        return result("bus", ["bus"])
    if lkw_hit or re.search(
        r"als führer eines (lkw|lastkraftwagens)|"
        r"\bmit einem (lkw|lastkraftwagen)\b|"
        r"führten (einen )?kraftomnibus",
        text,
    ):
        return result("lkw", ["lkw"])

    # Motorrad / Roller / Mofa (without shared Pkw band already handled)
    if re.search(r"\b(motorrad|kraftrad|kraftroller|mofa)\b", text) and not re.search(
        r"\b(pkw|personenkraftwagen)\b", text
    ):
        return result("motorrad", ["motorrad"])

    if re.search(r"\b(pkw|personenkraftwagen)\b|pkw/?motorrad", text):
        if "motorrad" in text or "pkw/motorrad" in text:
            return result("pkw", ["pkw", "motorrad"])
        return result("pkw", ["pkw"])

    # --- general rules: which tiles they appear under ---
    if kid.startswith(("stvzo", "fzv")):
        return result("allgemein", list(FAHRZEUG_KFZ))
    if kid.startswith("fev"):
        # Mofa / beschränkte Kfz → Motorrad tile; otherwise Kfz
        if re.search(r"\bmofa\b|beschränkte", text):
            return result("motorrad", ["motorrad"])
        return result("allgemein", list(FAHRZEUG_KFZ))
    if kid.startswith("stvg"):
        return result("allgemein", list(FAHRZEUG_KFZ))
    # StVO and remaining: typically all street users except Fuß/Reiter/Inline/Unterricht
    return result("allgemein", list(FAHRZEUG_STRASSE))


# --- Path enrichment rules (append subclasses; do not drop existing prefix) ---

def enrich_polizeizeichen(t: dict, pfad: list[str], ids: list[str]) -> tuple[list[str], list[str]]:
    if len(ids) < 2 or ids[1] not in ("polizeizeichen", "polizeizeichen-weisungen"):
        # also after remapping: … zeichen-weisungen / polizeizeichen
        if not (len(ids) >= 2 and "polizeizeichen" in ids[1]):
            if not (len(ids) >= 3 and ids[1] == "zeichen-weisungen" and ids[2].startswith("polizei")):
                if ids[:2] != ["stvo", "polizeizeichen"] and not (
                    len(ids) >= 2 and ids[0] == "stvo" and "polizei" in ids[1]
                ):
                    return pfad, ids
    # Operate on the segment starting at polizeizeichen theme
    try:
        base_idx = next(i for i, x in enumerate(ids) if "polizei" in x)
    except StopIteration:
        return pfad, ids
    if len(ids) > base_idx + 2:
        return pfad, ids  # already enriched deeply

    text = (t.get("text") or "").lower()
    base_p, base_i = pfad[: base_idx + 1], ids[: base_idx + 1]
    qual = None
    person = None

    if "transportbegleiter" in text:
        qual = ("Transportbegleiter", "transportbegleiter")
        if "weisung" in text:
            person = ("Weisung", "weisung")
        elif "zeichen" in text:
            person = ("Zeichen", "zeichen")
    elif "verkehrskontrolle" in text or "verkehrserhebung" in text:
        qual = ("Verkehrskontrolle/-erhebung", "verkehrskontrolle")
        if "anweisung" in text:
            person = ("Anweisung", "anweisung")
        elif "haltgebot" in text:
            person = ("Haltgebot", "haltgebot")
        else:
            person = ("Sonstiges", "sonstiges")
    elif "haltgebot" in text:
        qual = ("Haltgebot", "haltgebot")
    elif "weisung" in text:
        qual = ("Weisung", "weisung")
        if "verkehrsregelnde" in text:
            person = ("verkehrsregelnd", "verkehrsregelnd")
        else:
            person = ("allgemein", "allgemein")
    elif "zeichen" in text:
        qual = ("Zeichen", "zeichen")
    else:
        qual = ("Sonstiges", "sonstiges")

    if qual[0] in ("Haltgebot", "Zeichen") and person is None:
        if "fußgänger" in text or "fussgaenger" in text:
            person = ("Fußgänger", "fussgaenger")
        elif "nichtmotorisiert" in text:
            person = ("nichtmotorisiert", "nichtmotorisiert")
        elif "unfall" in text:
            person = ("mit Unfall", "mit-unfall")
        else:
            person = ("allgemein", "allgemein")

    if "unfall" in text and (not person or person[1] != "mit-unfall"):
        if qual and qual[0] == "Haltgebot":
            person = ("mit Unfall", "mit-unfall")

    out_p, out_i = list(base_p), list(base_i)
    if qual:
        out_p.append(qual[0])
        out_i.append(qual[1])
    if person:
        out_p.append(person[0])
        out_i.append(person[1])
    return out_p, out_i


def enrich_grundregeln(t: dict, pfad: list[str], ids: list[str]) -> tuple[list[str], list[str]]:
    # Match …/grundregeln as last theme before enrichment
    if "grundregeln" not in ids:
        return pfad, ids
    idx = ids.index("grundregeln")
    if len(ids) > idx + 1:
        return pfad, ids
    text = (t.get("text") or "").lower()
    if "sachschaden" in text or "streiften" in text or "schleudern" in text or "fahrbahn ab" in text:
        return pfad + ["Sachschaden/Fahrfehler"], ids + ["sachschaden"]
    if "beschmutzt" in text or "belästig" in text:
        return pfad + ["Belästigung/Beschmutzung"], ids + ["belaestigung"]
    if "nicht wegfahren" in text or "ab, dass ein anderes" in text or "stellten das fahrzeug" in text:
        return pfad + ["Absperren/Behindern"], ids + ["absperren"]
    if "fahrbahnverengung" in text or "kreuzungsbereich" in text or "einmündungsbereich" in text:
        return pfad + ["Kreuzung/Verengung"], ids + ["kreuzung"]
    if "schädigten" in text or "sorgfalt" in text:
        return pfad + ["Sorgfaltspflicht"], ids + ["sorgfalt"]
    return pfad + ["Sonstiges"], ids + ["sonstiges"]


def enrich_unfall(t: dict, pfad: list[str], ids: list[str]) -> tuple[list[str], list[str]]:
    if "unfall" not in ids:
        return pfad, ids
    idx = ids.index("unfall")
    if len(ids) > idx + 1:
        return pfad, ids
    text = (t.get("text") or "").lower()
    if "sicherten" in text:
        return pfad + ["Verkehr sichern"], ids + ["sichern"]
    if "unfallspuren" in text:
        return pfad + ["Spuren"], ids + ["spuren"]
    if "geringfügigem schaden" in text or "beiseite" in text:
        return pfad + ["Beiseitefahren"], ids + ["beiseite"]
    if "feststellungen" in text or "angaben" in text or "beteilig" in text:
        return pfad + ["Feststellungen/Angaben"], ids + ["feststellungen"]
    return pfad + ["Sonstiges"], ids + ["sonstiges"]


def enrich_ueberholter(t: dict, pfad: list[str], ids: list[str]) -> tuple[list[str], list[str]]:
    if "verhalten-ueberholt" not in ids:
        return pfad, ids
    idx = ids.index("verhalten-ueberholt")
    if len(ids) > idx + 1:
        return pfad, ids
    text = (t.get("text") or "").lower()
    if "schienenfahrzeug" in text:
        return pfad + ["Schienenfahrzeug"], ids + ["schiene"]
    if "rechts" in text and "überholten" in text:
        return pfad + ["Rechts überholen"], ids + ["rechts"]
    if "bahnübergang" in text:
        return pfad + ["am Bahnübergang"], ids + ["bahnuebergang"]
    if "unklarer verkehrslage" in text or "unklare verkehrslage" in text:
        return pfad + ["unklare Verkehrslage"], ids + ["unklar"]
    if "geschwindigkeit nicht wesentlich höher" in text:
        return pfad + ["zu geringe Differenzgeschwindigkeit"], ids + ["differenz"]
    if "nicht übersehen" in text or "überholvorgang" in text:
        return pfad + ["Sicht/Überholvorgang"], ids + ["sicht"]
    return pfad + ["Sonstiges"], ids + ["sonstiges"]


def enrich_abbiegen(t: dict, pfad: list[str], ids: list[str]) -> tuple[list[str], list[str]]:
    if "abbiegen" not in ids and "abbiegen-wenden" not in ids:
        return pfad, ids
    idx = next(i for i, x in enumerate(ids) if x.startswith("abbiegen"))
    if len(ids) > idx + 1:
        return pfad, ids
    text = (t.get("text") or "").lower()
    if "wendeten" in text or "wenden" in text:
        return pfad + ["Wenden"], ids + ["wenden"]
    if "links" in text:
        return pfad + ["Linksabbiegen"], ids + ["links"]
    if "rechts" in text:
        return pfad + ["Rechtsabbiegen"], ids + ["rechts"]
    return pfad + ["Allgemein"], ids + ["allgemein"]


def enrich_bahnuebergang(t: dict, pfad: list[str], ids: list[str]) -> tuple[list[str], list[str]]:
    theme = None
    for cand in ("bahnuebergang", "bahnuebergaenge"):
        if cand in ids:
            theme = cand
            break
    if not theme:
        return pfad, ids
    idx = ids.index(theme)
    if len(ids) > idx + 1:
        return pfad, ids
    text = (t.get("text") or "").lower()
    if "wartepflicht" in text:
        return pfad + ["Wartepflicht"], ids + ["wartepflicht"]
    if "überquerten" in text:
        return pfad + ["Überqueren"], ids + ["ueberqueren"]
    return pfad + ["Sonstiges"], ids + ["sonstiges"]


ENRICHERS = [
    enrich_polizeizeichen,
    enrich_grundregeln,
    enrich_unfall,
    enrich_ueberholter,
    enrich_abbiegen,
    enrich_bahnuebergang,
]


# --- Kurzbezeichnungen: replace truncated Tatbestand-text snippets as path tiles ---

SNIPPET_VERB_RE = re.compile(
    r"^(führten|unterließen|benutzten|ließen|fuhren|waren|hatten|stellten|gaben|"
    r"nahmen|unterhielten|betrieben|setzten|beförderten|blendeten|behoben|bewahrten|"
    r"brachten|missachteten|sorgten|wiesen|verwendeten|trugen|zogen|ließen)\b",
    re.I,
)
TBNR_LEAF_RE = re.compile(r"^(tbnr\s+\d+|tb-\d+)$", re.I)


def is_snippet_label(label: str) -> bool:
    """True for truncated Tatbestand-text starts used as path tiles (not prägnant)."""
    if not label:
        return False
    lab = label.strip()
    if "…" in lab or "..." in lab:
        return True
    if TBNR_LEAF_RE.match(lab):
        return True
    if SNIPPET_VERB_RE.match(lab):
        return True
    # Path-gen snippets often start lowercase with a conjugated verb + 2–4 words
    if lab[:1].islower() and len(lab.split()) >= 2 and re.match(
        r"^[a-zäöüß]+(ten|eten|elten|anden|iesen|ahren|assen|oben)\b", lab, re.I
    ):
        return True
    return False


def tb_text(t: dict) -> str:
    return ((t.get("text") or "") + " " + (t.get("textDruck") or "")).lower()


def role_kurz(text: str) -> tuple[str, str]:
    """Fahrer/Halter × Gefahrgut/Bus – police-usable role tiles under weights etc."""
    is_halter = "als halter" in text
    is_gefahrgut = "gefährlichen gütern" in text or "kennzeichnungspflichtig" in text
    is_bus = "kraftomnibus" in text and "fahrgästen" in text
    if is_halter and is_gefahrgut:
        return "Halter · Gefahrgut", "halter-gefahrgut"
    if is_halter and is_bus:
        return "Halter · Bus mit Fahrgästen", "halter-bus"
    if is_halter:
        return "Halter", "halter"
    if is_gefahrgut:
        return "Gefahrgut", "gefahrgut"
    if is_bus:
        return "Bus mit Fahrgästen", "bus-fahrgaeste"
    return "Fahrer", "fahrer"


def kurz_ladung(text: str) -> tuple[str, str]:
    if "lärm" in text:
        return "Lärmsicherung", "laermsicherung"
    if "verkehrssicher zu verstauen" in text or "gegen verrutschen" in text or "herabfallen" in text:
        return "Ladungssicherung", "ladungssicherung"
    if "landoder forstwirtschaftliche" in text or "land- oder forstwirtschaftliche" in text:
        return "Land-/Forst – Überbreite", "land-forst-ueberbreite"
    if "höher als" in text:
        return "Überhöhe", "ueberhoehe"
    if "breiter als" in text:
        return "Überbreite", "ueberbreite"
    if "länger als" in text:
        return "Überlänge", "ueberlaenge"
    if "nach vorne hinaus" in text:
        return "Überstehende Ladung (vorne)", "ueberstehend-vorne"
    if "nach hinten hinaus" in text:
        return "Überstehende Ladung (hinten)", "ueberstehend-hinten"
    if "seitlich über die leuchten" in text or "seitlich hinaus" in text:
        return "Überstehende Ladung (seitlich)", "ueberstehend-seitlich"
    if "schlecht erkennbare" in text:
        return "Schlecht erkennbare Gegenstände", "schlecht-erkennbar"
    if "über 1 m hinausragenden" in text or (
        "hinausragenden ladung" in text and "sicherungsmittel" in text
    ):
        return "Kennzeichnung überstehender Ladung", "kennzeichnung-ueberstehend"
    if "sicherungsmittel" in text and ("ohne" in text or "unterließen" in text):
        return "Sicherungsmittel fehlend", "sicherungsmittel-fehlend"
    if "mit gefährdung" in text or "gefährdung" in text:
        return "mit Gefährdung", "mit-gefaehrdung"
    return "Ladung – Sonstiges", "ladung-sonstiges"


def kurz_beleuchtung(text: str) -> tuple[str, str]:
    if "radfahrer" in text:
        return "Rad – Beleuchtungspflicht", "rad-beleuchtungspflicht"
    if "verdeckt" in text or "verschmutzt" in text:
        return "Beleuchtung verdeckt/verschmutzt", "beleuchtung-verdeckt"
    if "blendeten" in text or "nicht rechtzeitig ab" in text:
        return "Nicht rechtzeitig abgeblendet", "nicht-abgeblendet"
    if "begrenzungsleuchten" in text or "standlicht" in text:
        return "Nur Standlicht", "nur-standlicht"
    if "fernlicht" in text:
        return "Fernlicht unzulässig", "fernlicht"
    if "kraftrad" in text and ("tage" in text or "tagfahr" in text or "abblendlicht" in text):
        return "Kraftrad – Tagfahrlicht", "kraftrad-tagfahrlicht"
    if "nebelscheinwerfer" in text:
        return "Nebelscheinwerfer missbräuchlich", "nebel-scheinwerfer"
    if "nebelschlussleuchte" in text:
        return "Nebelschlussleuchte", "nebelschlussleuchte"
    if "suchscheinwerfer" in text:
        return "Suchscheinwerfer missbräuchlich", "suchscheinwerfer"
    if "innerhalb" in text and ("nebel" in text or "schneefall" in text or "regen" in text):
        return "Tag Innerorts ohne Licht", "tag-innerorts-ohne-licht"
    if "außerhalb" in text and ("nebel" in text or "schneefall" in text or "regen" in text):
        return "Tag Außerorts ohne Licht", "tag-ausserorts-ohne-licht"
    if "unbeleuchtet" in text or "stellten außerhalb" in text:
        return "Unbeleuchtet abgestellt", "unbeleuchtet-abgestellt"
    if "beleuchtungseinrichtungen zu benutzen" in text or "vorgeschriebenen beleuchtung" in text:
        return "Beleuchtungspflicht", "beleuchtungspflicht"
    return "Beleuchtung – Sonstiges", "beleuchtung-sonstiges"


def kurz_hu(text: str) -> tuple[str, str]:
    if "prüfbuch" in text and "bewahrten" in text:
        return "Prüfbuch nicht aufbewahrt", "pruefbuch-aufbewahren"
    if "prüfbuch" in text:
        return "Prüfbuch fehlend", "pruefbuch"
    if "nachprüfung" in text:
        return "Nachprüfung nicht vorgeführt", "nachpruefung"
    if "fälligen sicherheitsprüfung" in text or "zur fälligen" in text:
        return "Sicherheitsprüfung überfällig", "sp-ueberfaellig"
    if "sicherheitsprüfung" in text or "anlage viii" in text:
        return "Sicherheitsprüfung unterlassen", "sp-unterlassen"
    if "wiesen den monat" in text or "spätestens zur hauptuntersuchung" in text:
        return "HU-Monat nicht ausgewiesen", "hu-monat"
    if "behoben nicht" in text or "festgestellten mängel" in text:
        return "Mängel nicht behoben", "maengel-nicht-behoben"
    if "prüfplakette" in text or "prüfmarke" in text:
        if "verbotswidrig" in text or "verwechslungen" in text:
            return "Prüfplakette – Verwechslungseinrichtung", "pruefplakette-verwechslung"
        return "Prüfplakette/Prüfmarke", "pruefplakette"
    if "betriebsverbot" in text or "beschränkung für den betrieb" in text:
        return "Betriebsverbot/Beschränkung missachtet", "betriebsverbot"
    if "hauptuntersuchung" in text or re.search(r"\bhu\b", text):
        return "HU-Pflicht", "hu-pflicht"
    return "HU/Mängel – Sonstiges", "hu-sonstiges"


def kurz_personen(text: str) -> tuple[str, str]:
    if "kind" in text and ("sicherung" in text or "ohne jede" in text or "kraftfahrzeugführer" in text):
        return "Kindersicherung", "kindersicherung"
    if "trugen" in text and ("helm" in text or "schutzhelm" in text):
        return "Schutzhelm nicht getragen", "schutzhelm"
    if "sicherheitsgurt" in text:
        return "Gurtpflicht", "gurtpflicht"
    if "rollstuhl" in text:
        return "Rollstuhl-Rückhalt", "rollstuhl-rueckhalt"
    if "ladefläche" in text or "laderäumen" in text:
        return "Personen auf Ladefläche", "personen-ladefaeche"
    if "mehr personen" in text and "sicherheitsgurten" in text:
        return "Mehr Personen als Gurte", "mehr-personen-als-gurte"
    if "fahrrad" in text and "anhänger" in text and "kind" in text:
        return "Kind im Fahrradanhänger", "kind-fahrradanhaenger"
    if "fahrrad" in text and "kind" in text:
        return "Kind auf Fahrrad", "kind-fahrrad"
    if "fahrrad" in text and ("person" in text or "einsitzigen" in text):
        return "Person auf Fahrrad", "person-fahrrad"
    if "kraftrad" in text and "kind" in text:
        return "Kind auf Kraftrad", "kind-kraftrad"
    if "kraftrad" in text:
        return "Person auf Kraftrad", "person-kraftrad"
    if "zugmaschine" in text:
        return "Personen auf Zugmaschine", "personen-zugmaschine"
    if "wohnwagen" in text:
        return "Personen im Wohnwagen", "personen-wohnwagen"
    if "schutzhelm" in text:
        return "Schutzhelm Kind", "schutzhelm-kind"
    return "Personenbeförderung – Sonstiges", "personen-sonstiges"


def kurz_ekf_inbetrieb(text: str) -> tuple[str, str]:
    if "lichttechnisch" in text:
        return "Lichttechnik mangelhaft", "ekf-licht"
    if "schalleinrichtung" in text:
        return "Schalleinrichtung mangelhaft", "ekf-schall"
    if "verzöger" in text or "bremse" in text:
        return "Bremsen/Verzögerung mangelhaft", "ekf-bremse"
    if "kennzeichen" in text or "versicherungsplakette" in text:
        return "Kennzeichnung/Plakette", "ekf-kennzeichnung"
    if "nicht mit" in text:
        return "Pflichtausrüstung fehlend", "ekf-ausruestung"
    return "Inbetriebnahme mangelhaft", "ekf-inbetrieb-mangel"


def kurz_ablenkung_sonst(text: str) -> tuple[str, str]:
    if "freihändig" in text:
        return "Freihändig fahren", "freihändig"
    if "gesicht verdeckt" in text or "verhüllt" in text:
        return "Gesicht verdeckt/verhüllt", "gesicht-verdeckt"
    if "sicht beeinträchtigt" in text:
        return "Sicht beeinträchtigt", "sicht-beeintraechtigt"
    if "nicht vorschriftsmäßige" in text:
        return "Fahrzeug nicht vorschriftsmäßig", "nicht-vorschriftsmaessig"
    if "ladung/besetzung" in text or "besetzung" in text:
        return "Ladung/Besetzung unzulässig", "ladung-besetzung"
    if "verkehrssicherheit" in text and "ladung" in text:
        return "Ladung gefährdet Verkehrssicherheit", "ladung-vs"
    if "beleuchtungseinrichtung" in text:
        return "Beleuchtung an Kfz/Anhänger", "beleuchtung-kfz-anhaenger"
    if "zogen" in text and "verkehr" in text:
        return "Nicht aus dem Verkehr gezogen", "nicht-aus-verkehr"
    if "obwohl" in text:
        return "Fahren trotz Mangel/Verbot", "fahren-trotz-mangel"
    return "Sonstige Pflicht", "sonst-pflicht"


def kurz_ausruestung(text: str) -> tuple[str, str]:
    """Gurte-theme leftovers + related equipment duties."""
    if "kraftrad" in text and "kind" in text:
        return "Kind auf Kraftrad", "kind-kraftrad"
    if "sicherheitsgurt" in text or "rückhaltesystem" in text or "rückhalteeinrichtung" in text:
        if "airbag" in text:
            return "Kindersitz entgegen Airbag", "kindersitz-airbag"
        if "nach hinten gerichtet" in text:
            return "Rückwärts-Kindersitz / Airbag", "rueckwaerts-kindersitz"
        if "15 monat" in text or "alter von 15" in text:
            return "Kinderrückhalt bis 15 Monate", "kinderrueckhalt"
        if "ohne" in text:
            return "Gurte/Rückhalt fehlend", "gurte-fehlend"
        return "Gurte/Rückhaltesysteme", "gurte"
    if "sichtfeld" in text:
        return "Sichtfeld unzureichend", "sichtfeld"
    if "feuerlöscher" in text:
        return "Feuerlöscher", "feuerloescher"
    if "erste-hilfe" in text or "erste hilfe" in text:
        return "Erste-Hilfe-Material", "erste-hilfe"
    if "rollstuhl" in text:
        return "Rollstuhlstellplatz/-rückhalt", "rollstuhl-platz"
    return "Ausrüstung – Sonstiges", "ausruestung-sonstiges"


def kurz_begrenzer(text: str) -> tuple[str, str]:
    is_halter = "als halter" in text
    is_gefahrgut = "gefährlichen gütern" in text or "kennzeichnungspflichtig" in text
    is_bus = "fahrgästen" in text or "kom mit" in text
    if "einbauschild" in text:
        return "Einbauschild nicht vorschriftsmäßig", "einbauschild"
    if "prüfen zu lassen" in text or ("prüfung" in text and "halter" in text):
        return "Begrenzer – Prüfung unterlassen", "begrenzer-pruefung"
    if is_halter and is_gefahrgut:
        return "Halter · Gefahrgut", "halter-gefahrgut"
    if is_halter and is_bus:
        return "Halter · Bus/Gefahrgut", "halter-bus-gefahrgut"
    if is_halter:
        return "Halter", "halter"
    if is_gefahrgut and is_bus:
        return "Bus/Gefahrgut", "bus-gefahrgut"
    if is_gefahrgut:
        return "Gefahrgut", "gefahrgut"
    if is_bus:
        return "Bus/Lkw/Zugmaschine", "bus-lkw-zug"
    return "Geschwindigkeitsbegrenzer", "geschwindigkeitsbegrenzer"


def strip_tbnr_segments(pfad: list[str], ids: list[str]) -> tuple[list[str], list[str]]:
    out_p, out_i = [], []
    for p, i in zip(pfad, ids):
        if TBNR_LEAF_RE.match((p or "").strip()) or TBNR_LEAF_RE.match((i or "").strip()):
            continue
        if (i or "").startswith("tb-") and re.match(r"tb-\d+$", i or ""):
            continue
        out_p.append(p)
        out_i.append(i)
    return out_p, out_i


def sanitize_kurzbezeichnungen(t: dict, pfad: list[str], ids: list[str]) -> tuple[list[str], list[str]]:
    """Replace truncated text-start path tiles with prägnante Kurzbezeichnungen.

    Keeps Frage1 Fahrzeug (UI facet) and Frage2 Verstoß intact; only rewrites
    deeper snippet segments. Counts stay aligned because membership is unchanged.
    """
    if not pfad or not ids or len(pfad) != len(ids):
        return pfad, ids

    pfad, ids = strip_tbnr_segments(pfad, ids)
    if not pfad:
        return pfad, ids

    text = tb_text(t)
    out_p: list[str] = []
    out_i: list[str] = []
    i = 0
    while i < len(pfad):
        lab, sid = pfad[i], ids[i]
        parent_ids = out_i
        parent_labs = out_p

        # Anhängelast / verbotswidriger Anhänger wrongly under Lichttechnische Einrichtungen
        licht_parent = any(
            x in parent_ids for x in ("licht-stvzo", "lichttechnische-einrichtungen", "licht")
        )
        anhaenger_licht = licht_parent and (
            "anhängelast" in text
            or ("anhänger" in text and ("verbotswidrig" in text or "mit einem anhänger" in text))
        )
        if (
            sid in ("sonst-licht", "sonstiges", "licht-stvzo", "lichttechnische-einrichtungen")
            or lab.lower() in ("sonstiges", "lichttechnische einrichtungen")
        ) and anhaenger_licht:
            # replace Licht…[/Sonstiges] with Gewichte/Achslasten › Anhängelast › Rolle
            while out_i and out_i[-1] in (
                "licht-stvzo",
                "lichttechnische-einrichtungen",
                "licht",
                "sonst-licht",
                "sonstiges",
            ):
                out_p.pop()
                out_i.pop()
            # If current node IS the licht theme itself, don't also keep it
            out_p.extend(["Gewichte/Achslasten", "Anhängelast"])
            out_i.extend(["gewichte", "anhaengelast"])
            i += 1
            # skip nested Sonstiges if present
            if i < len(pfad) and (
                ids[i] in ("sonst-licht", "sonstiges") or pfad[i].lower() == "sonstiges"
            ):
                i += 1
            if i < len(pfad) and is_snippet_label(pfad[i]):
                i += 1
            role_l, role_i = role_kurz(text)
            if "verbotswidrig" in text:
                role_l, role_i = "Verbotswidrig mitgeführt", "verbotswidrig"
            out_p.append(role_l)
            out_i.append(role_i)
            continue

        # Geschwindigkeitsbegrenzer / Einbauschild texts under Schallzeichen → rename theme
        if sid in ("schallzeichen",) and (
            "geschwindigkeitsbegrenzer" in text
            or "begrenzer" in text
            or "einbauschild" in text
        ):
            out_p.append("Geschwindigkeitsbegrenzer")
            out_i.append("geschwindigkeitsbegrenzer")
            i += 1
            continue

        # Gewichte: collapse „als Fahrer“ + snippet into Rolle
        if sid == "fahrer" or lab.lower() == "als fahrer":
            # peek: replace this + optional snippet with role
            out_p.append("Rolle")  # placeholder, overwrite below
            out_i.append("rolle")
            # actually use role label directly instead of intermediate "Rolle"
            out_p.pop()
            out_i.pop()
            role_l, role_i = role_kurz(text)
            out_p.append(role_l)
            out_i.append(role_i)
            i += 1
            if i < len(pfad) and is_snippet_label(pfad[i]):
                i += 1  # drop snippet; role already encodes it
            continue

        if is_snippet_label(lab):
            # Context-aware Kurzbezeichnung
            if "ladung" in parent_ids or (parent_labs and parent_labs[-1] == "Ladung"):
                k_l, k_i = kurz_ladung(text)
            elif any(x.startswith("beleuchtung") or x == "beleuchtung-stvo" for x in parent_ids):
                k_l, k_i = kurz_beleuchtung(text)
            elif "hu-maengel" in parent_ids or any("hu" in x for x in parent_ids):
                k_l, k_i = kurz_hu(text)
            elif "personenbefoerderung" in parent_ids:
                k_l, k_i = kurz_personen(text)
            elif any("ekf" in x or "inbetriebnahme" in x for x in parent_ids):
                k_l, k_i = kurz_ekf_inbetrieb(text)
            elif "gurte" in parent_ids:
                k_l, k_i = kurz_ausruestung(text)
            elif "geschwindigkeitsbegrenzer" in parent_ids or "schallzeichen" in parent_ids:
                k_l, k_i = kurz_begrenzer(text)
            elif "anhaengelast" in parent_ids or "gewichte" in parent_ids:
                k_l, k_i = role_kurz(text)
                if "verbotswidrig" in text:
                    k_l, k_i = "Verbotswidrig mitgeführt", "verbotswidrig"
            elif any(
                x in parent_ids
                for x in ("sonst-pflicht", "handy-ablenkung", "elektronische-geraete")
            ) or (parent_labs and "Sonstige Pflicht" in parent_labs[-1]):
                k_l, k_i = kurz_ablenkung_sonst(text)
            else:
                # Generic fallbacks from text
                if "obwohl" in text and ("mangel" in text or "nicht" in text or "ohne" in text):
                    k_l, k_i = "Fahren trotz Mangel/Verbot", "fahren-trotz-mangel"
                elif "unterließen" in text:
                    k_l, k_i = "Pflicht unterlassen", "pflicht-unterlassen"
                else:
                    k_l, k_i = "Sonstiges", "sonstiges"
            out_p.append(k_l)
            out_i.append(k_i)
            i += 1
            continue

        out_p.append(lab)
        out_i.append(sid)
        i += 1

    # Drop redundant identical consecutive segments
    clean_p, clean_i = [], []
    for p, sid in zip(out_p, out_i):
        if clean_i and clean_i[-1] == sid and clean_p[-1] == p:
            continue
        clean_p.append(p)
        clean_i.append(sid)
    return clean_p, clean_i


def normalize_theme_id(tid: str) -> str:
    tid = tid or ""
    if tid in THEME_TO_VERSTOSS:
        return tid
    if tid in THEME_ALIASES:
        return THEME_ALIASES[tid]
    # fuzzy: strip common suffixes / try startswith
    for key in list(THEME_TO_VERSTOSS.keys()) + list(THEME_ALIASES.keys()):
        if tid.startswith(key) or key.startswith(tid):
            return THEME_ALIASES.get(key, key)
    return tid


def resolve_theme_mapping(theme_id: str) -> tuple[str, bool] | None:
    norm = normalize_theme_id(theme_id)
    if norm in THEME_TO_VERSTOSS:
        return THEME_TO_VERSTOSS[norm]
    if theme_id in THEME_TO_VERSTOSS:
        return THEME_TO_VERSTOSS[theme_id]
    # partial contains
    for key, val in THEME_TO_VERSTOSS.items():
        if key in theme_id or theme_id in key:
            return val
    return None


def remap_to_verstoss(pfad: list[str], ids: list[str], t: dict) -> tuple[list[str], list[str]]:
    """Replace Vorschrift›Thema with Streifenbuddy-style Verstoß-Kategorie as L1."""
    if not ids:
        return pfad, ids

    # Already remapped?
    if ids[0] in VERSTOSS_LABEL:
        return pfad, ids

    vorschrift = ids[0]
    theme_id = ids[1] if len(ids) >= 2 else None
    theme_label = pfad[1] if len(pfad) >= 2 else theme_id
    rest_p = pfad[2:] if len(pfad) >= 2 else []
    rest_i = ids[2:] if len(ids) >= 2 else []

    mapping = resolve_theme_mapping(theme_id) if theme_id else None

    # Vorschrift-only / FeV / FZV / StVZO fallbacks by group
    if mapping is None:
        # FeV / FZV always Zulassung
        if vorschrift in ("fev", "fzv"):
            vid = "zulassung-fahrerlaubnis"
            keep = True
            # use old L2 as L2 if present, else vorschrift label
            if theme_id:
                return (
                    [VERSTOSS_LABEL[vid], theme_label or theme_id] + rest_p,
                    [vid, theme_id] + rest_i,
                )
            return (
                [VERSTOSS_LABEL[vid], pfad[0] if pfad else vorschrift] + pfad[1:],
                [vid, vorschrift] + ids[1:],
            )
        if vorschrift == "stvzo":
            vid = "fahrzeug-technik"
            if theme_id:
                return (
                    [VERSTOSS_LABEL[vid], theme_label or theme_id] + rest_p,
                    [vid, theme_id] + rest_i,
                )
            return ([VERSTOSS_LABEL[vid]] + pfad[1:], [vid] + ids[1:])
        if vorschrift == "stvg":
            vid = "alkohol-drogen"
            return ([VERSTOSS_LABEL[vid]] + (rest_p if theme_id else pfad[1:]),
                    [vid] + (rest_i if theme_id else ids[1:]))
        if vorschrift == "ekfv":
            vid = "fahrbahn-fahrweise"
            lab = theme_label or "Elektrokleinstfahrzeuge"
            tid = theme_id or "ekfv"
            return ([VERSTOSS_LABEL[vid], lab] + rest_p, [vid, tid] + rest_i)
        if vorschrift == "sonstige":
            text = blob(t)
            if "gefahrgut" in text or "ggvseb" in text or "adr" in text:
                vid = "ladung-sicherung"
            elif "ferien" in text:
                vid = "fahrbahn-fahrweise"
            else:
                vid = VORSCHRIFT_DEFAULT.get(vorschrift, "fahrbahn-fahrweise")
            if theme_id:
                return (
                    [VERSTOSS_LABEL[vid], theme_label or theme_id] + rest_p,
                    [vid, theme_id] + rest_i,
                )
            return ([VERSTOSS_LABEL[vid]] + pfad[1:], [vid] + ids[1:])

        vid = VORSCHRIFT_DEFAULT.get(vorschrift, "fahrbahn-fahrweise")
        if theme_id:
            return (
                [VERSTOSS_LABEL[vid], theme_label or theme_id] + rest_p,
                [vid, theme_id] + rest_i,
            )
        return ([VERSTOSS_LABEL[vid]] + pfad[1:], [vid] + ids[1:])

    vid, keep_theme = mapping
    vlabel = VERSTOSS_LABEL[vid]
    if keep_theme and theme_id:
        return [vlabel, theme_label or theme_id] + rest_p, [vid, theme_id] + rest_i
    # theme becomes the category itself – drop theme level
    return [vlabel] + rest_p, [vid] + rest_i


def involves_unfall(t: dict) -> bool:
    """True when the Tatbestand text refers to an Unfall (VU / mit Unfall / § 34 …)."""
    text = ((t.get("text") or "") + " " + (t.get("textDruck") or "")).lower()
    return "unfall" in text


def wrap_verkehrsunfall(t: dict, pfad: list[str], ids: list[str]) -> tuple[list[str], list[str]]:
    """Move Unfall-TBs under L1 Verkehrsunfall; keep Verstoß path as finer drill-down.

    Trailing ``mit Unfall`` is dropped (already implied by the Oberkategorie).
    """
    if not involves_unfall(t):
        return pfad, ids
    if ids and ids[0] == VERKEHRSUNFALL_ID:
        return pfad, ids
    if ids and ids[-1] == "mit-unfall":
        pfad = pfad[:-1]
        ids = ids[:-1]
    if not pfad or not ids:
        return [VERKEHRSUNFALL_LABEL], [VERKEHRSUNFALL_ID]
    return [VERKEHRSUNFALL_LABEL] + list(pfad), [VERKEHRSUNFALL_ID] + list(ids)


def apply_enrichment(t: dict) -> tuple[list[str], list[str]]:
    pfad = list(t.get("pfad") or [])
    ids = list(t.get("pfadIds") or [])
    if not pfad or not ids or len(pfad) != len(ids):
        if pfad and (not ids or len(ids) != len(pfad)):
            ids = [slugify(p) for p in pfad]
    # 1) thematic remap first (Vorschrift → Verstoß)
    pfad, ids = remap_to_verstoss(pfad, ids, t)
    # 2) subclass enrichers on remapped paths
    for fn in ENRICHERS:
        pfad, ids = fn(t, pfad, ids)
    # 3) prägnante Kurzbezeichnungen statt Text-Snippet-Kacheln
    pfad, ids = sanitize_kurzbezeichnungen(t, pfad, ids)
    # 4) Oberkategorie Verkehrsunfall for all Unfall-TBs
    pfad, ids = wrap_verkehrsunfall(t, pfad, ids)
    return pfad, ids


def rebuild_suche(t: dict, pfad: list[str], ids: list[str], fahrzeug: str, fahrzeug_ids: list[str]) -> str:
    base = t.get("suche") or ""
    if "|pfad|" in base:
        base = base.split("|pfad|", 1)[0].rstrip()
    path_terms = " ".join(pfad + ids).lower()
    fz_terms = " ".join(fahrzeug_ids)
    return f"{base} |pfad| {path_terms} fahrzeug:{fahrzeug} {fz_terms}".strip()


def build_auswahlbaum(tatbestaende: list[dict]) -> dict:
    """Build tree from aktiv TBs' pfad/pfadIds; counts = aktiv under prefix."""
    aktiv = [t for t in tatbestaende if t.get("aktiv")]

    children_map: dict[tuple, dict[str, str]] = defaultdict(dict)
    exact: dict[tuple, list[str]] = defaultdict(list)
    labels_at: dict[tuple, str] = {}

    for t in aktiv:
        ids = tuple(t.get("pfadIds") or [])
        labs = t.get("pfad") or []
        if not ids:
            continue
        exact[ids].append(str(t["tbnr"]))
        for i in range(len(ids)):
            prefix = ids[:i]
            nid = ids[i]
            lab = labs[i] if i < len(labs) else nid
            children_map[prefix][nid] = lab
            labels_at[ids[: i + 1]] = lab

    prefix_count: dict[tuple, int] = defaultdict(int)
    for t in aktiv:
        ids = tuple(t.get("pfadIds") or [])
        for i in range(len(ids) + 1):
            prefix_count[ids[:i]] += 1

    l1_order = [k for k, _ in VERSTOSS_ORDER]
    # Under Verkehrsunfall, next tiles are the same Verstoß-Kategorien → keep that order.
    verstoss_only_order = [k for k, _ in VERSTOSS_ORDER if k != VERKEHRSUNFALL_ID]

    def make_node(prefix: tuple) -> dict:
        kids = children_map.get(prefix, {})
        node = {
            "id": prefix[-1] if prefix else "root",
            "label": labels_at.get(prefix, "Tatbestände") if prefix else "Tatbestände",
            "count": prefix_count.get(prefix, 0) if prefix else prefix_count.get((), 0),
        }
        child_nodes = []

        def sort_key(item):
            cid, clab = item
            if not prefix and cid in l1_order:
                return (0, l1_order.index(cid), clab.lower())
            if prefix == (VERKEHRSUNFALL_ID,) and cid in verstoss_only_order:
                return (0, verstoss_only_order.index(cid), clab.lower())
            return (1, clab.lower(), cid)

        for cid, clab in sorted(kids.items(), key=sort_key):
            child_nodes.append(make_node(prefix + (cid,)))
        leaves = sorted(set(exact.get(prefix, [])))
        if child_nodes:
            node["children"] = child_nodes
            if leaves:
                node["tbnrs"] = leaves
        else:
            if len(leaves) == 1:
                node["tbnr"] = leaves[0]
            elif leaves:
                node["tbnrs"] = leaves
        return node

    root = make_node(())
    root["id"] = "root"
    root["label"] = "Tatbestände"
    return root


def lean_record(t: dict, pfad: list[str], ids: list[str], fahrzeug: str, fahrzeug_ids: list[str]) -> dict:
    return {
        "tbnr": t.get("tbnr") or t.get("id"),
        "text": t.get("text"),
        "rechtsgrundlage": t.get("rechtsgrundlage"),
        "betragEuro": t.get("betragEuro"),
        "punkte": t.get("punkte"),
        "faerKlasse": t.get("faerKlasse"),
        "aktiv": t.get("aktiv"),
        "pfad": pfad,
        "pfadIds": ids,
        "pfadLabel": " › ".join(pfad),
        "fahrzeug": fahrzeug,
        "fahrzeugIds": fahrzeug_ids,
        "schlagworte": t.get("schlagworte") or [],
        "suche": rebuild_suche(t, pfad, ids, fahrzeug, fahrzeug_ids),
        "kategorieId": t.get("kategorieId"),
        "kategorie": t.get("kategorie"),
        "gueltigVon": t.get("gueltigVon"),
        "gueltigBis": t.get("gueltigBis"),
        "bkat": t.get("bkat"),
    }


def main() -> None:
    src = next((p for p in FULL_CANDIDATES if p.exists()), None)
    if not src:
        raise SystemExit("Full catalog not found")
    with src.open() as f:
        full = json.load(f)

    # Discover actual L2 ids for mapping gaps
    unknown_themes: dict[str, int] = defaultdict(int)
    for t in full["tatbestaende"]:
        if not t.get("aktiv"):
            continue
        ids = t.get("pfadIds") or []
        if len(ids) >= 2 and ids[0] not in VERSTOSS_LABEL:
            theme = ids[1]
            if resolve_theme_mapping(theme) is None and ids[0] == "stvo":
                unknown_themes[theme] += 1

    if unknown_themes:
        print("Unmapped StVO themes (will use vorschrift default):")
        for k, v in sorted(unknown_themes.items(), key=lambda x: -x[1]):
            print(f"  {k}: {v}")

    out_tbs = []
    fahrzeug_primary = defaultdict(int)
    fahrzeug_tile = defaultdict(int)
    verstoss_counts = defaultdict(int)
    for t in full["tatbestaende"]:
        pfad, ids = apply_enrichment(t)
        if len(pfad) != len(ids):
            ids = [slugify(p) for p in pfad]
        # Classify from original catalog text/path (before Verstoß remap labels confuse vehicle words)
        fahrzeug, fahrzeug_ids = classify_fahrzeug(t)
        if t.get("aktiv"):
            fahrzeug_primary[fahrzeug] += 1
            for fid in fahrzeug_ids:
                fahrzeug_tile[fid] += 1
            if ids:
                verstoss_counts[ids[0]] += 1
        out_tbs.append(lean_record(t, pfad, ids, fahrzeug, fahrzeug_ids))

    baum = build_auswahlbaum(out_tbs)

    print("Verstoß-Kategorien (aktiv):")
    for kid, label in VERSTOSS_ORDER:
        print(f"  {label}: {verstoss_counts.get(kid, 0)}")
    extra = set(verstoss_counts) - {k for k, _ in VERSTOSS_ORDER}
    if extra:
        print("  EXTRA L1:", {k: verstoss_counts[k] for k in extra})

    pol = [
        t
        for t in out_tbs
        if t.get("aktiv")
        and "polizei" in " ".join(t.get("pfadIds") or [])
    ]
    print(f"Polizeizeichen-ish aktiv: {len(pol)}")
    for t in sorted(pol, key=lambda x: x["tbnr"])[:20]:
        print(f"  {t['tbnr']}  {t['pfadLabel']}  [{t['fahrzeug']}|{','.join(t.get('fahrzeugIds') or [])}]")

    print("Fahrzeug primary (aktiv):", dict(fahrzeug_primary))
    print("Fahrzeug tile coverage (aktiv):")
    for kid, label in FAHRZEUG_ORDER:
        print(f"  {label}: {fahrzeug_tile.get(kid, 0)}")

    def walk_check(node, prefix):
        kids = node.get("children") or []
        declared = ([] if not node.get("tbnr") else [node["tbnr"]]) + list(node.get("tbnrs") or [])
        child_sum = sum(c.get("count") or 0 for c in kids)
        expected = child_sum + len(set(declared))
        if prefix and kids and node.get("count") != child_sum + len(set(declared) - set()):
            # exact leaves at this node are rare; count should equal sum of child counts + exact
            if node.get("count") != expected:
                # only warn when children exist
                if abs((node.get("count") or 0) - expected) > 0:
                    print("COUNT NOTE", "/".join(prefix), "count", node.get("count"), "expected", expected)
        for c in kids:
            walk_check(c, prefix + [c["id"]])

    walk_check(baum, [])

    # Root children must be the 14 categories (or subset with data)
    root_kids = [c["id"] for c in (baum.get("children") or [])]
    print("Root tiles:", root_kids)
    print("Root sum:", sum(c["count"] for c in baum.get("children") or []), "vs active", baum.get("count"))

    lean = {
        "meta": {
            **(full.get("meta") or {}),
            "leanGeneratedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "fahrzeugFacets": [k for k, _ in FAHRZEUG_ORDER],
            "fahrzeugKategorien": [{"id": k, "label": v} for k, v in FAHRZEUG_ORDER],
            "pathEnrichment": "fahrzeug-v2+verkehrsunfall+verstoss-kategorien-v3+kurzbezeichnungen-v1+polizeizeichen+grundregeln+unfall+ueberholter+abbiegen+bahnuebergang",
            "verstossKategorien": [{"id": k, "label": v} for k, v in VERSTOSS_ORDER],
            "activeCount": sum(1 for t in out_tbs if t.get("aktiv")),
            "recordCount": len(out_tbs),
        },
        "categories": full.get("categories") or [],
        "auswahlbaum": baum,
        "auswahlbaumQuelle": "streifenbuddy-fahrzeug-verstoss-v6-kurzbezeichnungen",
        "tatbestaende": out_tbs,
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w") as f:
        json.dump(lean, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
