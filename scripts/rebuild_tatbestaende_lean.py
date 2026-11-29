#!/usr/bin/env python3
"""Rebuild lean data/tatbestaende.json: vehicle tags, path subclasses, auswahlbaum."""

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

# Max siblings before forced split in rebuilt tree (informational; splits are rule-based).
MAX_LEAF_SIBLINGS = 12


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


def classify_fahrzeug(t: dict) -> str:
    """Primary vehicle facet: alle | pkw | lkw | fahrrad | fussgaenger.

    Tags the *offending* traffic participant where clearly vehicle-specific.
    Mentions of other parties (e.g. speed past a bus stop) stay ``alle``.
    """
    pfad = t.get("pfad") or []
    pfad_l = [p.lower() for p in pfad]
    text = ((t.get("text") or "") + " " + (t.get("textDruck") or "")).lower()
    bkat = str(t.get("bkat") or "")

    # Path vehicle leaves from speed tables / explicit path facets
    if any("pkw" in p or "motorrad" in p for p in pfad_l):
        return "pkw"
    if any(p == "lkw/bus" or p.startswith("lkw/") for p in pfad_l):
        return "lkw"
    if any("führten kraftomnibus" in p or "halter kraftomnibus" in p for p in pfad_l):
        return "lkw"
    if any(
        "fahrrad" in p
        or p in ("rad/ekf", "rad/fußverkehr", "rad/fussverkehr")
        or "radfahrer" in p
        for p in pfad_l
    ):
        return "fahrrad"

    # BKat speed bands: 11.1 / 9.1 Pkw·Motorrad, 11.2 / 9.2 Lkw·Bus
    if re.match(r"^(11\.1|9\.1)\b", bkat):
        return "pkw"
    if re.match(r"^(11\.2|9\.2)\b", bkat):
        return "lkw"

    # Fußgänger as offender
    if re.search(r"\bals fu[sß]gänger\b", text) or (
        re.search(r"\bfu[sß]gänger\b", text)
        and not re.search(r"führer|kraftfahrzeug|fahrrad|radfahrer|pkw|lkw|motorrad", text)
    ):
        return "fussgaenger"

    # Fahrrad / nichtmotorisiert as offender
    if re.search(
        r"als führer eines nichtmotorisierten|"
        r"nichtmotorisierten fahrzeugs|"
        r"\bals radfahrer\b|\bmit dem fahrrad\b|\bauf dem fahrrad\b|"
        r"\bfahrrad\b.*\b(ohne|nicht|führten|benutzten)\b|"
        r"\b(führten|benutzten)\b.*\bfahrrad\b",
        text,
    ):
        return "fahrrad"

    # LKW / Bus as offender (not merely "an einem Omnibus / Haltestelle")
    if re.search(
        r"als führer eines (lkw|lastkraftwagens|kraftomnibus|busses)|"
        r"\bmit einem (lkw|lastkraftwagen|kraftomnibus|bus)\b|"
        r"\b(lkw|lastkraftwagen|lastzug|sattelzug)\b|"
        r"führten (einen )?kraftomnibus|"
        r"gefährliche[rn]? güter|"
        r"gefahrgut|"
        r"zulässigen gesamtmasse von mehr als 3[,.]5",
        text,
    ):
        return "lkw"

    # PKW / Motorrad as offender
    if re.search(
        r"\b(pkw|personenkraftwagen)\b|"
        r"\b(motorrad|kraftrad|kraftroller)\b|"
        r"pkw/?motorrad",
        text,
    ):
        return "pkw"

    return "alle"


# --- Path enrichment rules (append subclasses; do not drop existing prefix) ---

def enrich_polizeizeichen(t: dict, pfad: list[str], ids: list[str]) -> tuple[list[str], list[str]]:
    if ids[:2] != ["stvo", "polizeizeichen"]:
        return pfad, ids
    # Already deeper than base+one qual – keep if meaningful beyond mit-unfall alone
    text = (t.get("text") or "").lower()
    # Rebuild from base
    base_p, base_i = pfad[:2], ids[:2]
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

    # Preserve mit Unfall as deepest when present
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
    if ids[:2] != ["stvo", "grundregeln"] or len(ids) > 2:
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
    if ids[:2] != ["stvo", "unfall"] or len(ids) > 2:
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
    if len(ids) < 3 or ids[:3] != ["stvo", "ueberholen", "verhalten-ueberholt"]:
        return pfad, ids
    if len(ids) > 3:
        return pfad, ids  # already has mit Unfall etc.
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
    if ids[:2] != ["stvo", "abbiegen"] or len(ids) > 2:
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
    if ids[:2] != ["stvo", "bahnuebergang"] or len(ids) > 2:
        return pfad, ids
    text = (t.get("text") or "").lower()
    if "wartepflicht" in text:
        return pfad + ["Wartepflicht"], ids + ["wartepflicht"]
    if "überquerten" in text:
        return pfad + ["Überqueren"], ids + ["ueberqueren"]
    return pfad + ["Sonstiges"], ids + ["sonstiges"]


def enrich_generic_leaf_dump(t: dict, pfad: list[str], ids: list[str], key: tuple[str, ...], rules: list) -> tuple[list[str], list[str]]:
    if tuple(ids[: len(key)]) != key or len(ids) > len(key):
        return pfad, ids
    text = (t.get("text") or "").lower()
    for label, sid, pattern in rules:
        if re.search(pattern, text):
            return pfad + [label], ids + [sid]
    return pfad + ["Sonstiges"], ids + ["sonstiges"]


ENRICHERS = [
    enrich_polizeizeichen,
    enrich_grundregeln,
    enrich_unfall,
    enrich_ueberholter,
    enrich_abbiegen,
    enrich_bahnuebergang,
]


def apply_enrichment(t: dict) -> tuple[list[str], list[str]]:
    pfad = list(t.get("pfad") or [])
    ids = list(t.get("pfadIds") or [])
    if not pfad or not ids or len(pfad) != len(ids):
        # repair ids from labels if needed
        if pfad and (not ids or len(ids) != len(pfad)):
            ids = [slugify(p) for p in pfad]
    for fn in ENRICHERS:
        pfad, ids = fn(t, pfad, ids)
    return pfad, ids


def rebuild_suche(t: dict, pfad: list[str], ids: list[str], fahrzeug: str) -> str:
    base = t.get("suche") or ""
    # strip old |pfad| tail if present
    if "|pfad|" in base:
        base = base.split("|pfad|", 1)[0].rstrip()
    path_terms = " ".join(pfad + ids).lower()
    return f"{base} |pfad| {path_terms} fahrzeug:{fahrzeug} {fahrzeug}".strip()


def build_auswahlbaum(tatbestaende: list[dict]) -> dict:
    """Build tree from aktiv TBs' pfad/pfadIds; attach exact-path tbnrs; counts = aktiv under prefix."""
    aktiv = [t for t in tatbestaende if t.get("aktiv")]

    # node key = tuple of ids
    children_map: dict[tuple, dict[str, tuple]] = defaultdict(dict)  # prefix -> id -> (label,)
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

    def make_node(prefix: tuple) -> dict:
        kids = children_map.get(prefix, {})
        node = {
            "id": prefix[-1] if prefix else "root",
            "label": labels_at.get(prefix, "Tatbestände") if prefix else "Tatbestände",
            "count": prefix_count.get(prefix, 0) if prefix else prefix_count.get((), 0),
        }
        child_nodes = []
        # Preferred L1 order for police workflow; deeper levels A–Z (de).
        l1_order = ["stvo", "fev", "stvzo", "fzv", "stvg", "ekfv", "sonstige"]

        def sort_key(item):
            cid, clab = item
            if not prefix and cid in l1_order:
                return (0, l1_order.index(cid), clab.lower())
            return (1, clab.lower(), cid)

        for cid, clab in sorted(kids.items(), key=sort_key):
            child_nodes.append(make_node(prefix + (cid,)))
        leaves = sorted(set(exact.get(prefix, [])))
        if child_nodes:
            node["children"] = child_nodes
            if leaves:
                if len(leaves) == 1:
                    node["tbnrs"] = leaves
                else:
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


def lean_record(t: dict, pfad: list[str], ids: list[str], fahrzeug: str) -> dict:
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
        "schlagworte": t.get("schlagworte") or [],
        "suche": rebuild_suche(t, pfad, ids, fahrzeug),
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

    out_tbs = []
    fahrzeug_counts = defaultdict(int)
    for t in full["tatbestaende"]:
        pfad, ids = apply_enrichment(t)
        # ensure parallel lengths
        if len(pfad) != len(ids):
            ids = [slugify(p) for p in pfad]
        fahrzeug = classify_fahrzeug({**t, "pfad": pfad, "pfadIds": ids})
        fahrzeug_counts[fahrzeug] += 1 if t.get("aktiv") else 0
        out_tbs.append(lean_record(t, pfad, ids, fahrzeug))

    baum = build_auswahlbaum(out_tbs)

    # Verify Polizeizeichen coverage
    pol = [t for t in out_tbs if t.get("aktiv") and (t.get("pfadIds") or [])[:2] == ["stvo", "polizeizeichen"]]
    print(f"Polizeizeichen aktiv: {len(pol)}")
    for t in sorted(pol, key=lambda x: x["tbnr"]):
        print(f"  {t['tbnr']}  {t['pfadLabel']}  [{t['fahrzeug']}]")

    print("Fahrzeug (aktiv):", dict(fahrzeug_counts))

    # Coverage invariant on tree
    def walk_check(node, prefix):
        kids = node.get("children") or []
        declared = ([] if not node.get("tbnr") else [node["tbnr"]]) + list(node.get("tbnrs") or [])
        child_sum = sum(c.get("count") or 0 for c in kids)
        expected = child_sum + len(set(declared))
        if prefix and node.get("count") != expected:
            # count is prefix total; declared are exact; child counts are disjoint → should match
            if node.get("count") != expected:
                print("COUNT MISMATCH", "/".join(prefix), node.get("count"), expected, "kids", child_sum, "decl", len(declared))
        for c in kids:
            walk_check(c, prefix + [c["id"]])

    walk_check(baum, [])

    lean = {
        "meta": {
            **(full.get("meta") or {}),
            "leanGeneratedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "fahrzeugFacets": ["alle", "pkw", "lkw", "fahrrad", "fussgaenger"],
            "pathEnrichment": "polizeizeichen+grundregeln+unfall+ueberholter+abbiegen+bahnuebergang",
            "activeCount": sum(1 for t in out_tbs if t.get("aktiv")),
            "recordCount": len(out_tbs),
        },
        "categories": full.get("categories") or [],
        "auswahlbaum": baum,
        "auswahlbaumQuelle": "pfad-enriched-v2",
        "tatbestaende": out_tbs,
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w") as f:
        json.dump(lean, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
