#!/usr/bin/env python3
"""PMC Open Access (über Open-i) – Abbildungen aus Fallberichten mit CC-BY-/CC0-Lizenz.

Ablauf
------
1. Kandidatensuche über die Open-i-API (NLM), **nur Sammlung „pmc“** (die Sammlungen „cxr“ = Indiana
   und „mpx“ = MedPix werden nie verwendet):
   ``https://openi.nlm.nih.gov/api/search?query=<begriffe>&coll=pmc&m=1&n=30``.
   Der API-Parameter ``lic`` filtert nicht zuverlässig, daher wird clientseitig vorgefiltert
   (Open-i-Feld ``ccLicense`` = by / bysa / cc0) und anschließend **jede Lizenz am Original geprüft**.
2. Lizenzprüfung je Artikel im offiziellen PMC-Open-Access-Bestand auf AWS (Registry of Open Data,
   ``https://pmc-oa-opendata.s3.amazonaws.com/``): Metadaten ``PMCxxxx.N.json`` (``license_code``) und
   JATS-XML ``PMCxxxx.N.xml`` (``<license>``-Text und -URL). Akzeptiert: CC BY, CC BY-SA, CC0.
   Zusätzlich: Abbildungslegende/Attribution der Abbildung darf keinen Hinweis auf Fremdrechte
   („reproduced/adapted with permission“, „courtesy of“, „©“, „copyright“) enthalten.
   Ergänzend wurde der Urheberrechtsstatus per PubMed-Werkzeug (get_copyright_status) abgefragt
   (Ergebnis je Bild in ``hinweise``).
   Ergänzung 19.12.2026: Da Open-i zeitweise nur eine HTML-Wartungsseite lieferte, wurden weitere Kandidaten
   über die PubMed-Suche (MCP-Werkzeug: Titel-/Journalsuche, PMID→PMCID) ermittelt; Lizenz- und Legendenprüfung
   unverändert am S3-Bestand. Abbildungen, die dort nur als WebP vorliegen, werden nicht verarbeitet.
3. Originalabbildung (JPG aus dem S3-Bestand) laden; ggf. ein Einzelpanel ausschneiden (nur bei
   Lizenzen, die Bearbeitung erlauben), auf max. 2048 px; Röntgen/CT/Sonografie als PNG.
4. Manifest mit vollständiger Zitation (Autoren, Titel, Journal, Jahr, Abbildungsnummer, DOI, PMCID).

Aufruf: ``python3 -I /home/user/Klinik-Trainer/werkzeuge/quellen/PMC-OA.py [--suchen ...|--pruefen ...]``
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401,E702

import html
import json
import re
import shutil
import time
from pathlib import Path

from PIL import Image

KEY = "PMC-OA"
OPENI = "https://openi.nlm.nih.gov"
S3 = "https://pmc-oa-opendata.s3.amazonaws.com"
RAW = kt.raw_dir(KEY)
STAGING = kt.staging_dir(KEY)
INTERN = STAGING / "_intern"

OK_OPENI = {"by", "bysa", "cc0"}
FREMDRECHTE = re.compile(r"with permission|reproduced from|adapted from|reprinted|courtesy of|copyright|©|"
                         r"all rights reserved", re.I)
LIZENZ_S3 = {"CC BY": "CC BY", "CC BY-SA": "CC BY-SA", "CC0": "CC0 1.0"}


def _text(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


# --------------------------------------------------------------------------- Open-i (Vorauswahl)
def openi_suche(query: str, n: int = 30, it: str | None = None) -> list[dict]:
    params = {"query": query, "coll": "pmc", "m": "1", "n": str(n)}
    if it:
        params["it"] = it
    d = kt.get_json(OPENI + "/api/search", params)
    time.sleep(1)
    out = []
    for e in d.get("list", []):
        img = e.get("image") or {}
        out.append({"uid": e.get("uid"), "pmid": e.get("pmid"), "lic": e.get("ccLicense"),
                    "lic_url": e.get("licenseURL"), "titel": _text(e.get("title")), "autoren": e.get("authors"),
                    "journal": e.get("journal_title"), "jahr": (e.get("journal_date") or {}).get("year"),
                    "fig_id": img.get("id"), "caption": _text(img.get("caption")),
                    "modalitaet": img.get("modalityMajor"), "img512": OPENI + e.get("imgLarge", "")})
    return out


def suchen(begriffe: list[str], it: str | None = None):
    (RAW / "suche").mkdir(parents=True, exist_ok=True)
    for b in begriffe:
        res = [e for e in openi_suche(b, 40, it) if (e["lic"] or "").lower() in OK_OPENI]
        (RAW / "suche" / f"{kt.slug(b)}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
        print(f"== {b}: {len(res)} Kandidaten mit CC-BY/BY-SA/CC0 laut Open-i")
        paths, labels = [], []
        for i, e in enumerate(res):
            print(f"  {i:2} {e['uid']:12} {e['lic']:5} {e['jahr']} {e['journal'][:30]:30} | {e['fig_id']} | "
                  f"{e['caption'][:220]}")
            p = RAW / "openi" / f"{e['uid']}_{kt.slug(e['fig_id'] or str(i), 40)}.png"
            try:
                kt.download(e["img512"], p)
                paths.append(p)
                labels.append(f"{i} {e['uid']}")
            except Exception as ex:  # noqa: BLE001
                print("   Vorschau fehlt", ex)
            time.sleep(0.3)
        if paths:
            kt.contact_sheet(paths, INTERN / f"suche_{kt.slug(b)}.jpg", cols=4, cell=360, labels=labels)


# --------------------------------------------------------------------------- PMC-OA-Bestand (S3)
def s3_liste(pmcid: str) -> list[str]:
    r = kt._sess().get(S3 + "/", params={"list-type": "2", "prefix": pmcid + "."}, timeout=60)
    r.raise_for_status()
    return re.findall(r"<Key>([^<]+)</Key>", r.text)


def artikel(pmcid: str) -> dict:
    """Metadaten, Lizenz und Abbildungen eines PMC-OA-Artikels aus dem S3-Bestand (neueste Version)."""
    keys = s3_liste(pmcid)
    if not keys:
        raise RuntimeError(f"{pmcid} nicht im PMC-OA-Bestand")
    versionen = sorted({k.split("/")[0] for k in keys}, key=lambda v: int(v.split(".")[1]))
    v = versionen[-1]
    ziel = RAW / pmcid
    meta = json.loads(kt.download(f"{S3}/{v}/{v}.json", ziel / f"{v}.json").read_text())
    xml = kt.download(f"{S3}/{v}/{v}.xml", ziel / f"{v}.xml").read_text(encoding="utf-8", errors="replace")
    lic = re.search(r"<license\b([^>]*)>(.*?)</license>", xml, re.S)
    lic_href = ""
    if lic:
        m = re.search(r'xlink:href="([^"]+)"', lic.group(1)) or re.search(r'xlink:href="([^"]+)"', lic.group(2))
        lic_href = m.group(1) if m else ""
    ali = re.search(r"<ali:license_ref[^>]*>([^<]+)</ali:license_ref>", xml)
    if ali and not lic_href:
        lic_href = ali.group(1)
    figs = []
    for fm in re.finditer(r"<fig\b([^>]*)>(.*?)</fig>", xml, re.S):
        fid = re.search(r'\bid="([^"]+)"', fm.group(1))
        body = fm.group(2)
        label = re.search(r"<label>(.*?)</label>", body, re.S)
        cap = re.search(r"<caption>(.*?)</caption>", body, re.S)
        attrib = re.search(r"<attrib>(.*?)</attrib>", body, re.S)
        perm = re.search(r"<permissions>(.*?)</permissions>", body, re.S)
        gr = re.findall(r'<graphic\b[^>]*xlink:href="([^"]+)"', body)
        figs.append({"id": fid.group(1) if fid else "", "label": _text(label.group(1)) if label else "",
                     "caption": _text(cap.group(1)) if cap else "",
                     "attrib": _text(attrib.group(1)) if attrib else "",
                     "permissions": _text(perm.group(1)) if perm else "", "graphics": gr})
    autoren = []
    for c in re.finditer(r'<contrib\b[^>]*contrib-type="author"[^>]*>(.*?)</contrib>', xml, re.S):
        sn = re.search(r"<surname>(.*?)</surname>", c.group(1))
        gn = re.search(r"<given-names[^>]*>(.*?)</given-names>", c.group(1))
        coll = re.search(r"<collab>(.*?)</collab>", c.group(1))
        if sn:
            autoren.append((_text(sn.group(1)), _text(gn.group(1)) if gn else ""))
        elif coll:
            autoren.append((_text(coll.group(1)), ""))
    jt = re.search(r"<journal-title>(.*?)</journal-title>", xml, re.S)
    am = re.search(r"<article-meta>(.*?)</article-meta>", xml, re.S)
    meta_xml = am.group(1) if am else xml
    at = re.search(r"<article-title>(.*?)</article-title>", meta_xml, re.S)
    jahr = re.search(r'<pub-date[^>]*>.*?<year>(\d{4})</year>', meta_xml, re.S)
    vol = re.search(r"<volume>(.*?)</volume>", meta_xml)
    elo = re.search(r"<elocation-id>(.*?)</elocation-id>", meta_xml)
    fp = re.search(r"<fpage>(.*?)</fpage>", meta_xml)
    lp = re.search(r"<lpage>(.*?)</lpage>", meta_xml)
    return {"pmcid": pmcid, "version": v, "keys": keys, "meta": meta,
            "license_code": meta.get("license_code", ""), "license_text": _text(lic.group(2)) if lic else "",
            "license_href": lic_href, "figs": figs, "autoren": autoren,
            "journal": _text(jt.group(1)) if jt else "", "titel": _text(at.group(1)) if at else "",
            "jahr": jahr.group(1) if jahr else "", "volume": _text(vol.group(1)) if vol else "",
            "seite": _text(elo.group(1)) if elo else (_text(fp.group(1)) + ("–" + _text(lp.group(1)) if lp else "")
                                                       if fp else ""),
            "doi": meta.get("doi", ""), "pmid": str(meta.get("pmid", ""))}


def lizenz(a: dict) -> tuple[str | None, str]:
    """Lizenz des Artikels -> (Manifest-Lizenz | None, Begründung)."""
    code = (a["license_code"] or "").strip()
    href = a["license_href"]
    basis = LIZENZ_S3.get(code)
    if not basis:
        return None, f"license_code nicht zulässig: {code!r}"
    if re.search(r"by-nc|by-nd|/nc|/nd", href, re.I) or re.search(r"non-?commercial|no ?deriv", a["license_text"], re.I):
        return None, f"Lizenztext/URL widerspricht: {href}"
    if basis == "CC0 1.0":
        return ("CC0 1.0", "ok") if "publicdomain/zero" in href or "CC0" in a["license_text"] else (None, "CC0 unklar")
    m = re.search(r"licenses/(by(?:-sa)?)/(\d\.\d)", href)
    if not m:
        return None, f"Lizenzversion nicht aus URL ablesbar: {href!r}"
    art = "CC BY-SA" if m.group(1) == "by-sa" else "CC BY"
    if art != basis:
        return None, f"license_code {code} passt nicht zu URL {href}"
    return f"{art} {m.group(2)}", "ok"


def abbildung(a: dict, fig_id: str) -> dict:
    """Abbildung über JATS-id, Label (z. B. „FIGURE 1“) oder Dateinamen der Grafik finden."""
    for f in a["figs"]:
        if f["id"] == fig_id:
            return f
    for f in a["figs"]:
        if f["label"] == fig_id or any(Path(g).stem == Path(fig_id).stem for g in f["graphics"]):
            return f
    raise KeyError(f"{a['pmcid']}: Abbildung {fig_id} nicht gefunden ({[f['id'] for f in a['figs']]})")


def fig_datei(a: dict, f: dict) -> Path:
    """Lädt die Abbildungsdatei (JPG/PNG/GIF/TIF) der Abbildung aus dem S3-Bestand."""
    for g in f["graphics"]:
        stem = Path(g).stem if Path(g).suffix.lower() in (".jpg", ".gif", ".tif", ".png", ".jpeg") else g
        for k in a["keys"]:
            if Path(k).stem == stem and Path(k).suffix.lower() in (".jpg", ".jpeg", ".png", ".gif", ".tif", ".tiff"):
                return kt.download(f"{S3}/{k}", RAW / a["pmcid"] / Path(k).name)
    raise FileNotFoundError(f"{a['pmcid']} {f['id']}: keine Bilddatei für {f['graphics']}")


def pruefen(ids: list[str]):
    for pid in ids:
        a = artikel(pid)
        liz, grund = lizenz(a)
        print(f"== {pid} {a['version']} | license_code={a['license_code']!r} -> {liz} ({grund})")
        print(f"   {a['license_href']} | {a['license_text'][:300]}")
        print(f"   {a['titel'][:150]} | {a['journal']} {a['jahr']} | doi {a['doi']} | pmid {a['pmid']}")
        print(f"   Autoren: {'; '.join(s + ' ' + g for s, g in a['autoren'][:8])}")
        for f in a["figs"]:
            flag = " !FREMDRECHTE?" if FREMDRECHTE.search(f["caption"] + " " + f["attrib"] + " " + f["permissions"]) else ""
            print(f"   - {f['id']} [{f['label']}] {f['graphics']}{flag}: {f['caption'][:400]}")
            if f["attrib"] or f["permissions"]:
                print(f"     attrib/permissions: {f['attrib']} {f['permissions']}")
        time.sleep(0.5)


def vorschau(spec: list[str]):
    """PMCID:FIGID -> Originalabbildung laden und verkleinerte Prüfansicht in _intern/ ablegen."""
    for s in spec:
        pid, fid = s.split(":", 1)
        a = artikel(pid)
        f = abbildung(a, fid)
        p = fig_datei(a, f)
        with Image.open(p) as im:
            print(pid, fid, im.format, im.size, im.mode)
            im2 = kt.fit_max(im.convert("RGB"), 1600)
            INTERN.mkdir(parents=True, exist_ok=True)
            im2.save(INTERN / f"pruef_{pid}_{kt.slug(fid, 30)}.jpg", quality=90)


# --------------------------------------------------------------------------- Aufbereitung + Manifest
def aufbereiten(src: Path, stem: str, art: str, crop=None, schwaerzen=None) -> tuple[Path, str]:
    """art 'roentgen' -> PNG, 'foto' -> JPEG. Ohne Zuschnitt/Verkleinerung bleibt die Datei bitgleich.
    ``schwaerzen``: Liste von Boxen (x0, y0, x1, y1) im Original, die schwarz gefüllt werden (Beschriftungen)."""
    with Image.open(src) as im:
        fmt, (w, h) = im.format, im.size
        if not crop and not schwaerzen and max(w, h) <= 2048 and fmt in ("JPEG", "PNG"):
            dst = STAGING / f"{stem}{'.jpg' if fmt == 'JPEG' else '.png'}"
            shutil.copyfile(src, dst)
            return dst, f"unverändert (Original-{fmt} der Abbildung, {w}×{h} px)"
        im.load()
        notiz = [f"Original-{fmt} {w}×{h} px"]
        img = im.convert("RGB")
        if schwaerzen:
            from PIL import ImageDraw
            dr = ImageDraw.Draw(img)
            for box in schwaerzen:
                dr.rectangle(box, fill=(0, 0, 0))
            notiz.append("Beschriftung im Bild geschwärzt (Bereich " + ", ".join(f"x {b[0]}–{b[2]}, y {b[1]}–{b[3]} px" for b in schwaerzen) + ")")
        if crop:
            img = img.crop(crop)
            notiz.append(f"Einzelpanel ausgeschnitten ({crop[2] - crop[0]}×{crop[3] - crop[1]} px ab x={crop[0]}, "
                         f"y={crop[1]})")
        img2 = kt.fit_max(img, 2048)
        if img2.size != img.size:
            notiz.append(f"auf {img2.size[0]}×{img2.size[1]} px verkleinert")
        if art == "foto":
            dst = STAGING / f"{stem}.jpg"
            img2.save(dst, "JPEG", quality=92, optimize=True)
            notiz.append("als JPEG (Qualität 92) gespeichert")
        else:
            r_, g_, b_ = img2.split()
            grau = r_.tobytes() == g_.tobytes() == b_.tobytes()
            dst = STAGING / f"{stem}.png"
            (img2.convert("L") if grau else img2).save(dst, "PNG", optimize=True)
            notiz.append("als PNG gespeichert" + (" (Graustufen)" if grau else ""))
    return dst, "; ".join(notiz)


# --------------------------------------------------------------------------- Feste Auswahl (Dezember 2026)
# Kernbilder einzeln gesichtet (geprueft="einzeln"), Vielfaltsbilder über Kontaktbögen (geprueft="bogen").
# fig = JATS-id oder Label der Abbildung; art: "roentgen" -> PNG, "foto" -> JPEG.
G_EINZELN = "Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
G_BOGEN = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"
KIND = "Kind: radiologisches Bild ohne identifizierende Merkmale (kein Foto)."

AUSWAHL: list[dict] = [
    dict(pmcid="PMC10204108", fig="F4", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Radiologie; Kardiologie; Gefäßchirurgie; Notfallmedizin; Neurologie",
         modalitaet="CT-Angiographie des Thorax, schräg-sagittale Rekonstruktion, Weichteilfenster",
         modalitaet_kurz="CT-Thorax", koerperregion="Thorax (Aortenbogen und Aorta descendens)",
         befund_kurz="Aortendissektion",
         titel="Aortendissektion: Dissektionsmembran in der Aorta descendens (CT-Angiographie, sagittal)",
         diagnose="Akute Aortendissektion (Fallbericht: Aortendissektion mit Schlaganfall-Symptomatik)",
         beschreibung=(
             "Schräg-sagittale Rekonstruktion einer kontrastmittelverstärkten CT-Angiographie des Thorax im "
             "Weichteilfenster (ventral im Bild links, Wirbelsäule rechts). Die Aorta descendens verläuft als kräftig "
             "kontrastierte, gebogene Röhre vor der Wirbelsäule; in ihrem Lumen zieht eine feine, lineare hypodense "
             "Membran (Dissektionsmembran, „intimal flap“) längs durch das Gefäß und trennt zwei unterschiedlich stark "
             "kontrastierte Lumina. Oben ist der kontrastierte Aortenbogen angeschnitten, ventral die Herzhöhlen mit "
             "inhomogener Kontrastmittelmischung, dorsal davon luftgefüllte Lunge (schwarz). Am vorderen Bildrand "
             "kleine helle Punkte außerhalb des Körpers (am ehesten Elektroden bzw. Kabel)."),
         lernhinweise=(
             "Die Membran mit „Doppellumen“ ist das Leitzeichen der Aortendissektion in der CT-Angiographie; für die "
             "Therapie entscheidet die Beteiligung der Aorta ascendens (Stanford A: Notfalloperation, Stanford B: "
             "meist konservativ/endovaskulär). Neurologische Ausfälle können das Erstsymptom sein – vor einer Lyse "
             "beim Schlaganfall an eine Dissektion denken."),
         patient="unbekannt",
         vielfalt=("Sagittale Darstellung mit längs verlaufender Membran in der Aorta descendens; ergänzt die axialen "
                   "Schnitte PMC5831732 und PMC8929270 (drei verschiedene Patienten).")),
    dict(pmcid="PMC5831732", fig="Fig3", art="roentgen", geprueft=G_BOGEN,
         fachgebiet="Radiologie; Kardiologie; Herz- und Gefäßchirurgie; Intensivmedizin",
         modalitaet="CT des Thorax mit Kontrastmittel, axial, Weichteilfenster",
         modalitaet_kurz="CT-Thorax", koerperregion="Thorax (Aorta ascendens und descendens)",
         befund_kurz="Aortendissektion-wahres-falsches-Lumen",
         titel="Akute Aortendissektion: wahres und falsches Lumen in Aorta ascendens und descendens (CT axial)",
         diagnose="Akute Aortendissektion mit Beteiligung von Aorta ascendens und descendens",
         beschreibung=(
             "Axiale kontrastverstärkte CT des Thorax im Weichteilfenster (radiologische Konvention: Patient rechts = "
             "Bild links). Sowohl die Aorta ascendens (ventral in der Bildmitte) als auch die Aorta descendens "
             "(links paravertebral, im Bild rechts neben der Wirbelsäule) sind durch eine feine Dissektionsmembran in "
             "zwei Lumina geteilt. Laut Legende markieren die gelben Pfeile das wahre Lumen, die blauen Pfeilspitzen "
             "das falsche Lumen. Daneben Pulmonalarterie und Trachea, beidseits belüftete Lungen (schwarz)."),
         lernhinweise=(
             "Das falsche Lumen ist meist größer, langsamer kontrastiert und umgreift das wahre Lumen halbmondförmig. "
             "Eine Beteiligung der Aorta ascendens (Stanford A) erfordert die sofortige herzchirurgische Versorgung."),
         patient="unbekannt (Übersichtsarbeit)",
         vielfalt=("Axialer Schnitt mit farbig markiertem wahrem (gelbe Pfeile) und falschem Lumen (blaue "
                   "Pfeilspitzen) in beiden Aortenabschnitten; anderer Patient als PMC10204108 und PMC8929270.")),
    dict(pmcid="PMC8929270", fig="ccr35625-fig-0002", art="roentgen", geprueft=G_BOGEN,
         fachgebiet="Radiologie; Kardiologie; Herz- und Gefäßchirurgie; Notfallmedizin",
         modalitaet="CT des Thorax mit Kontrastmittel (CT-Angiographie), axial, Weichteilfenster",
         modalitaet_kurz="CT-Thorax", koerperregion="Thorax (Aorta ascendens und descendens)",
         befund_kurz="Aortendissektion-Stanford-A",
         titel="Stanford-A-Dissektion: Membran in Aorta ascendens und descendens (CT axial)",
         diagnose="Akute Aortendissektion Stanford Typ A",
         beschreibung=(
             "Axiale kontrastverstärkte CT des Thorax im Weichteilfenster (radiologische Konvention). In der "
             "erweiterten Aorta ascendens (ventral) und in der Aorta descendens (dorsal, links neben der Wirbelsäule) "
             "liegt jeweils eine feine, bogige Dissektionsmembran; kleine schwarze Pfeile der Originalpublikation "
             "markieren die Membran. Die Lungen erscheinen im Weichteilfenster schwarz, dorsal Wirbelkörper und "
             "Rippen; unten im Bild die Kontur der Untersuchungsliege."),
         lernhinweise=(
             "Typische Fallkonstellation: akuter, reißender Thoraxschmerz mit Ausstrahlung in den Rücken, "
             "Blutdruck- oder Pulsdifferenz zwischen den Armen. Diagnostik der Wahl ist die CT-Angiographie; "
             "Stanford A = Aorta ascendens beteiligt."),
         patient="unbekannt",
         vielfalt=("Dritter Patient mit Aortendissektion: axialer Standardschnitt mit Membran in beiden "
                   "Aortenabschnitten (schwarze Pfeile). Aus einem Fallbericht zum Frank-Zeichen (Ohrläppchenfalte); "
                   "das Ohrfoto wurde bewusst nicht übernommen.")),
    dict(pmcid="PMC11212439", fig="Fig2", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Radiologie; Pneumologie; Notfallmedizin; HNO",
         modalitaet="CT des Thorax, axial, Lungenfenster", modalitaet_kurz="CT-Thorax",
         koerperregion="Oberes Mediastinum/obere Thoraxapertur", befund_kurz="Pneumomediastinum",
         titel="Spontanes Pneumomediastinum (CT Thorax, Lungenfenster)",
         diagnose="Spontanes Pneumomediastinum mit geringem Pneumoperikard (laut Legende) und Weichteilemphysem "
                  "(laut Artikeltitel)",
         beschreibung=(
             "Axiale CT des oberen Thorax im Lungenfenster mit Trachea, supraaortalen Gefäßen, Ösophagus und beiden "
             "Lungenoberlappen. Im oberen Mediastinum schmale, streifige und bläschenförmige Luftansammlungen (schwarz) "
             "zwischen den Gefäßen und um Trachea und Ösophagus. Der gelbe Pfeil der Originalpublikation zeigt auf "
             "Luft neben den großen Gefäßen; laut Legende liegt das Pneumomediastinum im linken oberen Mediastinum. "
             "Beide Lungen ohne Pneumothorax oder Infiltrate; unten im Bild der CT-Tisch."),
         lernhinweise=(
             "Spontanes Pneumomediastinum betrifft typischerweise junge Menschen nach Valsalva-Manövern (Erbrechen, "
             "Husten, Drogenkonsum, Sport); Leitsymptome sind Thoraxschmerz, Halsschwellung mit Hautknistern und "
             "Stimmveränderung. Wichtigste Differenzialdiagnose ist die Ösophagusruptur (Boerhaave-Syndrom)."),
         patient="unbekannt",
         extra=("Seitenangabe der Legende („left superior mediastinum“) passt nicht eindeutig zur Pfeilposition "
                "(bei radiologischer Konvention rechts paratracheal) – bitte ärztlich prüfen."),
         vielfalt=("Pneumomediastinum beim Erwachsenen im CT; Gegenstück zum Neugeborenen mit "
                   "„Spinnaker-Segel“-Zeichen (PMC7066360).")),
    dict(pmcid="PMC12422764", fig="F1", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Radiologie; Gastroenterologie; Viszeralchirurgie",
         modalitaet="CT Abdomen/Becken mit Kontrastmittel, koronar (A) und axial (B), Weichteilfenster",
         modalitaet_kurz="CT-Abdomen", koerperregion="Abdomen (Magen, Dünn- und Dickdarm)",
         befund_kurz="Pneumatosis-intestinalis",
         titel="Pneumatosis intestinalis und Magendistension nach Psyllium-Überdosierung (CT)",
         diagnose="Pneumatosis intestinalis mit ausgeprägter Magendistension nach Psyllium-Überdosierung bei der "
                  "Darmvorbereitung",
         beschreibung=(
             "Zweiteilige Abbildung einer kontrastverstärkten CT von Abdomen und Becken: A koronare Rekonstruktion, "
             "B axialer Schnitt (radiologische Konvention), jeweils mit Maßstab am rechten Rand. In A ist der Magen im "
             "linken Oberbauch stark flüssigkeitsgefüllt und aufgeweitet (oberer roter Pfeil); darunter im linken "
             "Mittelbauch Darmschlingen mit feinen, linear und perlschnurartig in der Darmwand liegenden Luftbläschen "
             "(untere rote Pfeile). B zeigt die wandständige Luft in Darmschlingen des linken Abdomens (rote Pfeile); "
             "Nieren und Wirbelsäule dienen als Orientierung."),
         lernhinweise=(
             "Pneumatosis intestinalis = Gas in der Darmwand; das Spektrum reicht von harmlos (medikamentös, nach "
             "Endoskopie) bis lebensbedrohlich (Darmischämie). Entscheidend ist die Klinik: Laktaterhöhung, "
             "Peritonismus und Gas in der Pfortader sprechen für eine Ischämie."),
         patient="unbekannt",
         vielfalt="Typischer Fall einer nicht-ischämischen Pneumatosis mit Magendistension, zwei Ebenen mit Pfeilen."),
    dict(pmcid="PMC4317068", fig="F0001", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Radiologie; Viszeralchirurgie; Gastroenterologie; Notfallmedizin",
         modalitaet="Röntgen Abdomen a.p. (A) sowie CT Abdomen axial (B) und sagittal (C)",
         modalitaet_kurz="Roentgen-CT-Abdomen", koerperregion="Abdomen/Becken (Sigma)", befund_kurz="Sigmavolvulus",
         titel="Sigmavolvulus: Kaffeebohnen-, Wirbel- und Vogelschnabelzeichen",
         diagnose="Sigmavolvulus",
         beschreibung=(
             "Dreiteilige Abbildung. A: Abdomenübersicht a.p. mit massiv luftgefüllter, umgekehrt U-förmiger "
             "Sigmaschlinge, die aus dem Becken bis in den Oberbauch reicht und als „Kaffeebohne“ mit zentraler "
             "Doppelwand erscheint (offene Pfeile); diagonal verläuft eine schlauchartige Linie (am ehesten Sonde), im "
             "kleinen Becken zwei kleine röntgendichte Fremdkörper. B: axiale CT mit spiralförmig verdrehtem "
             "Mesenterium vor der Wirbelsäule („whirl sign“, Pfeil) und stark distendierten Darmschlingen. C: sagittale "
             "CT mit spitz zulaufendem Darmlumen an der Torsionsstelle („bird's beak“, Pfeil)."),
         lernhinweise=(
             "Kaffeebohnen-, Wirbel- und Vogelschnabelzeichen sind die drei klassischen Bildzeichen des Volvulus; "
             "typisch sind ältere, immobile Patienten mit chronischer Obstipation. Ohne Ischämiezeichen endoskopische "
             "Detorquierung, sonst Operation."),
         patient="unbekannt",
         vielfalt=("Typischer Fall mit allen drei Zeichen in einer Abbildung (Röntgen und CT); weitere Patienten: "
                   "PMC7562879 (CT-Topogramm mit Kaffeebohnen-Vergleich) und PMC5674852 (13-jähriges Mädchen).")),
    dict(pmcid="PMC7562879", fig="FIGURE 1", art="roentgen", geprueft=G_BOGEN,
         fachgebiet="Radiologie; Viszeralchirurgie; Notfallmedizin",
         modalitaet="CT-Topogramm (A) und koronare CT (B) des Abdomens, dazu Foto einer Kaffeebohne (C)",
         modalitaet_kurz="CT-Abdomen", koerperregion="Abdomen (Sigma)", befund_kurz="Sigmavolvulus-Kaffeebohne",
         titel="Kaffeebohnenzeichen beim Sigmavolvulus (CT-Topogramm, koronare CT, Kaffeebohne zum Vergleich)",
         diagnose="Sigmavolvulus (Kaffeebohnenzeichen)",
         beschreibung=(
             "Dreiteilige Lehrabbildung. A: CT-Übersichtsaufnahme (Topogramm) des Abdomens mit einer riesigen, "
             "gasgefüllten, ovalen Darmschlinge, die fast das gesamte Abdomen einnimmt; B: koronare CT-Rekonstruktion "
             "derselben Schlinge (Luft schwarz). Pfeilspitzen markieren laut Legende die beiden gasgefüllten Schenkel, "
             "kleine Pfeile die zentrale Linie aus den aneinanderliegenden Darmwänden. C: Foto einer gerösteten "
             "Kaffeebohne mit entsprechenden Markierungen zum Formvergleich."),
         lernhinweise=(
             "Die zentrale „Kerbe“ der Kaffeebohne entspricht den doppelt aneinanderliegenden Darmwänden der beiden "
             "Schenkel; die Schlinge zeigt typischerweise vom Becken zum rechten Oberbauch."),
         patient="unbekannt",
         vielfalt=("Anderer Patient als PMC4317068: extrem ausgeprägte Schlinge im CT-Topogramm mit direktem "
                   "Formvergleich zur Kaffeebohne.")),
    dict(pmcid="PMC5674852", fig="Fig4", art="roentgen", geprueft=G_BOGEN,
         fachgebiet="Radiologie; Kinderchirurgie; Pädiatrie",
         modalitaet="Röntgen Abdomen im Stehen (a) und Kontrasteinlauf (b)",
         modalitaet_kurz="Roentgen-Abdomen", koerperregion="Abdomen (Sigma)", befund_kurz="Sigmavolvulus-Jugendliche",
         titel="Sigmavolvulus bei einer 13-Jährigen: Abdomenübersicht und Kontrasteinlauf",
         diagnose="Sigmavolvulus im Kindesalter",
         beschreibung=(
             "Zweiteilige Abbildung. a: Abdomenübersicht im Stehen mit massiv dilatiertem Sigma in Form einer "
             "Kaffeebohne und Luft-Flüssigkeits-Spiegel (offener Pfeil der Originalpublikation). b: Kontrasteinlauf: "
             "Das Kontrastmittel füllt Rektum und distales Sigma und bricht an der Torsionsstelle spitz zulaufend ab "
             "(offener Pfeil). Seitenmarker in Teilbild a."),
         lernhinweise=(
             "Ein Sigmavolvulus ist im Kindesalter selten (häufiger: Malrotation mit Mitteldarmvolvulus). Der "
             "Kontrasteinlauf zeigt die Torsionsstelle als „Vogelschnabel“."),
         patient="weiblich, 13 Jahre (laut Legende)", extra=KIND,
         vielfalt=("Jugendliche Patientin (13 Jahre) mit Kontrasteinlauf – im Unterschied zu den CT-basierten "
                   "Bildern PMC4317068 und PMC7562879 (andere Patienten).")),
    dict(pmcid="PMC4631867", fig="fig1", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Radiologie; Neurochirurgie; Neurologie; Hämatologie; Notfallmedizin",
         modalitaet="Kraniale CT nativ, axial, Hirnfenster", modalitaet_kurz="CT-Kopf",
         koerperregion="Kopf (rechts frontoparietal)", befund_kurz="Epiduralhaematom-rechts",
         titel="Großes Epiduralhämatom rechts mit Mittellinienverlagerung (CCT nativ)",
         diagnose="Spontanes Epiduralhämatom rechts bei HbSC-Sichelzellkrankheit (laut Artikel), "
                  "Mittellinienverlagerung",
         beschreibung=(
             "Axiale native Computertomographie des Kopfes im Hirnfenster (radiologische Konvention: Patient rechts = "
             "Bild links). Rechts frontoparietal liegt zwischen Kalotte und Gehirn eine große, bikonvexe "
             "(linsenförmige), scharf begrenzte hyperdense Raumforderung mit inhomogenen, teils hypodensen Anteilen. "
             "Das Gehirn ist nach links verdrängt: Falx und Mittellinie sind verschoben, der rechte Seitenventrikel ist "
             "komprimiert, der linke Seitenventrikel abgrenzbar. Am Bildrand graue Flächen (entfernte Beschriftungen)."),
         lernhinweise=(
             "Epiduralhämatom: bikonvex, überschreitet die Schädelnähte nicht; klassisch nach Schläfentrauma mit "
             "Ruptur der A. meningea media und „freiem Intervall“. Hypodense Areale im Hämatom („swirl sign“) sprechen "
             "für aktive Blutung. Hier nichttraumatisch bei Sichelzellkrankheit – seltene Ursache."),
         patient="unbekannt (laut Artikel Patient mit HbSC-Krankheit)",
         vielfalt=("Typischer Fall eines großen, linsenförmigen Epiduralhämatoms mit Mittellinienverlagerung; "
                   "ungewöhnlich ist die nichttraumatische Ursache.")),
    dict(pmcid="PMC4773536", fig="fig1", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Radiologie; Neurochirurgie; Neurologie; Geburtshilfe; Notfallmedizin",
         modalitaet="Kraniale CT nativ, axial, Hirnfenster (mit Messlinie)", modalitaet_kurz="CT-Kopf",
         koerperregion="Kopf (rechte Großhirnkonvexität)", befund_kurz="Subduralhaematom-rechts",
         titel="Subduralhämatom rechts mit 15 mm Mittellinienverlagerung (CCT nativ)",
         diagnose="Atraumatisches Subduralhämatom rechts bei einer Schwangeren im 3. Trimenon (laut Artikel)",
         beschreibung=(
             "Axiale native CT des Kopfes (radiologische Konvention). Entlang der rechten Großhirnkonvexität eine "
             "sichelförmige, der Kalotte anliegende, hyper- bis isodense Ansammlung (Subduralhämatom), die sich über "
             "mehrere Hirnlappen erstreckt. Deutliche Mittellinienverlagerung nach links; eine gelbe Messlinie mit der "
             "Originalbeschriftung „15.22mm“ zeigt das Ausmaß. Der rechte Seitenventrikel ist komprimiert, das linke "
             "Hinterhorn erweitert; Plexusverkalkung als heller Punkt, links am Bildrand die Kopfhalterung."),
         lernhinweise=(
             "Subduralhämatom: sichelförmig, überschreitet Schädelnähte, nicht aber die Falx; meist Brückenvenenriss. "
             "Dicke > 10 mm oder Mittellinienverlagerung > 5 mm sprechen für eine operative Entlastung."),
         patient="weiblich, schwanger im 3. Trimenon (laut Artikel), Alter unbekannt",
         vielfalt=("Großes rechtsseitiges Subduralhämatom mit eingezeichneter Mittellinienverlagerung (15,2 mm); "
                   "zweite Patientin PMC9983347 mit kleinem frontalem Subduralhämatom.")),
    dict(pmcid="PMC9983347", fig="f1-cpcem-07-039", art="roentgen", geprueft=G_BOGEN,
         fachgebiet="Radiologie; Neurologie; Neurochirurgie; Geburtshilfe; Notfallmedizin",
         modalitaet="Kraniale CT nativ, axial, Hirnfenster", modalitaet_kurz="CT-Kopf",
         koerperregion="Kopf (linke frontale Konvexität)", befund_kurz="Subduralhaematom-frontal-links",
         titel="Akutes Subduralhämatom links frontal bei postpartalem Kopfschmerz (CCT)",
         diagnose="Akutes Subduralhämatom entlang der linken frontalen Konvexität (postpartal, laut Artikel)",
         beschreibung=(
             "Axiale native CT des Kopfes auf Höhe der Großhirnhemisphären (radiologische Konvention). Links frontal "
             "(im Bild rechts oben) eine schmale, hyperdense Ansammlung an der Konvexität nahe der Mittellinie, auf "
             "die ein weißer Pfeil der Originalpublikation zeigt. Keine wesentliche Mittellinienverlagerung; das "
             "übrige Hirnparenchym ist unauffällig. Bild leicht körnig."),
         lernhinweise=(
             "Kopfschmerz im Wochenbett: neben postpunktionellem Kopfschmerz an Sinusvenenthrombose, "
             "Präeklampsie/PRES und intrakranielle Blutung denken."),
         patient="weiblich, postpartal (laut Artikel), Alter unbekannt",
         vielfalt=("Kleines, schmales Subduralhämatom ohne relevante Mittellinienverlagerung – Gegenstück zum "
                   "großen raumfordernden Hämatom in PMC4773536 (andere Patientin).")),
    dict(pmcid="PMC5424401", fig="Fig1", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Gynäkologie und Geburtshilfe; Sonographie; Notfallmedizin",
         modalitaet="Transvaginale Sonographie (B-Bild)", modalitaet_kurz="Sono-Transvaginal",
         koerperregion="Adnexregion (Eileiter)", befund_kurz="Tubargraviditaet-Tubarring",
         titel="Tubargravidität: „Bagel“- bzw. Tubarring-Zeichen im transvaginalen Ultraschall",
         diagnose="Tubare Extrauteringravidität",
         beschreibung=(
             "Transvaginales B-Bild-Sonogramm (Schallkopf oben). In der Adnexregion eine kleine, rundliche echofreie "
             "(schwarze) Fruchthöhle, umgeben von einem echoreichen (hellen) Ring – dem „Bagel“- bzw. "
             "Tubarring-Zeichen; zwei gelbe Messkreuze begrenzen den Ring, ein weißer Pfeil der Originalpublikation "
             "zeigt von unten auf den Befund. Ein Embryo ist nicht erkennbar; das umgebende Gewebe ist inhomogen "
             "echogen."),
         lernhinweise=(
             "Bei positivem β-hCG und leerem Uterus gezielt die Adnexe absuchen: echoreicher Ring neben dem Ovar = "
             "Tubarring. Ab einem β-hCG von ca. 1500–2000 IE/l sollte eine intrauterine Fruchthöhle sichtbar sein "
             "(Diskriminierungszone)."),
         patient="weiblich, Alter unbekannt",
         vielfalt=("B-Bild mit Tubarring; dieselbe Übersichtsarbeit zeigt in Fig. 2 die farbdopplersonographische "
                   "Variante („ring of fire“) – ob es derselbe Fall ist, gibt die Legende nicht an.")),
    dict(pmcid="PMC5424401", fig="Fig2", art="foto", geprueft=G_BOGEN,
         fachgebiet="Gynäkologie und Geburtshilfe; Sonographie; Notfallmedizin",
         modalitaet="Transvaginale Farbdopplersonographie", modalitaet_kurz="Sono-Doppler-Transvaginal",
         koerperregion="Adnexregion (Eileiter)", befund_kurz="Tubargraviditaet-Ring-of-fire",
         titel="Tubargravidität: „Ring of Fire“ in der Farbdopplersonographie",
         diagnose="Tubare Extrauteringravidität",
         beschreibung=(
             "Transvaginales Sonogramm mit Farbdoppler-Fenster (gelb umrandet). In der Adnexregion eine rundliche "
             "Struktur mit echoarmem Zentrum, umgeben von zirkulären roten und blauen Flusssignalen – „ring of fire“; "
             "ein weißer Pfeil der Originalpublikation zeigt von oben auf den Befund. Daneben einzelne "
             "Gefäßanschnitte."),
         lernhinweise=(
             "Der „ring of fire“ ist nicht spezifisch: Auch ein Corpus luteum zeigt zirkulären Fluss – entscheidend "
             "sind die Lage (getrennt vom Ovar) und der β-hCG-Verlauf."),
         patient="weiblich, Alter unbekannt",
         vielfalt="Farbdoppler-Darstellung mit zirkulärem Fluss – Gegenstück zum B-Bild-Tubarring (Fig. 1)."),
    dict(pmcid="PMC5965224", fig="f1-cpcem-01-395", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Pädiatrie; Kinderchirurgie; Sonographie; Notfallmedizin",
         modalitaet="Abdomensonographie (Point-of-Care), zwei Längsschnitte durch den Pylorus mit Messungen",
         modalitaet_kurz="Sono-Abdomen", koerperregion="Oberbauch (Pylorus)", befund_kurz="Hypertrophe-Pylorusstenose",
         titel="Hypertrophe Pylorusstenose im Ultraschall: verdickter, verlängerter Pyloruskanal",
         diagnose="Hypertrophe Pylorusstenose",
         beschreibung=(
             "Zwei sonographische Längsschnitte durch den Pylorus (A und B, schräge Schnittführung; „LS“ = linke "
             "Schulter, „RH“ = rechte Hüfte als Orientierung). Der Pyloruskanal (PC) ist verlängert und zieht "
             "bogenförmig vom Magenantrum (GA) nach rechts; die Messungen ergeben eine Kanallänge von 1,72 bzw. "
             "1,69 cm. Der Pylorusmuskel (PM) ist echoarm verdickt (gemessen 0,30 cm bzw. 0,30/0,40 cm). "
             "Orientierung: Gallenblase (GB) und Leber; Beschriftungen und Messwerte aus der Originalpublikation "
             "(englisch)."),
         lernhinweise=(
             "Typisch: Säugling in der 2.–8. Lebenswoche mit schwallartigem, nicht galligem Erbrechen und "
             "hypochlorämischer metabolischer Alkalose. Sonographische Kriterien: Muskeldicke ≥ 3 mm, Kanallänge "
             "≥ 15–17 mm; Therapie Pyloromyotomie nach Elektrolytausgleich."),
         patient="Säugling (Krankheitsbild des Säuglingsalters; Alter nicht in der Legende)", extra=KIND,
         vielfalt="Typischer Fall mit vollständigen Messungen (Muskeldicke und Kanallänge) in zwei Längsschnitten."),
    dict(pmcid="PMC7066360", fig="Fig15", art="roentgen", geprueft=G_BOGEN,
         fachgebiet="Radiologie; Neonatologie; Pädiatrie; Intensivmedizin",
         modalitaet="Röntgen-Thorax a.p. im Liegen (A) und koronare CT (B)", modalitaet_kurz="Roentgen-CT-Thorax",
         koerperregion="Thorax (Mediastinum, Perikard)", befund_kurz="Pneumomediastinum-Spinnaker-Segel",
         titel="Pneumomediastinum mit „Spinnaker-Segel“-Zeichen und Pneumoperikard beim Neugeborenen",
         diagnose="Pneumomediastinum und Pneumoperikard bei einem 3 Tage alten Mädchen mit Pulmonalatresie (beatmet)",
         beschreibung=(
             "Zweiteilige Abbildung. A: Thoraxaufnahme a.p. im Liegen eines Neugeborenen: Die Thymuslappen sind "
             "beidseits durch Luft vom Herzen abgehoben und nach oben-außen verlagert (Sternchen) – "
             "„Spinnaker-Segel“-Zeichen; Pfeile markieren die mediastinale Luft, Pfeilspitzen eine Luftsichel um das "
             "Herz (Pneumoperikard). B: koronare CT mit Luft im Mediastinum (Pfeile) um den angehobenen Thymus "
             "(Sternchen) und Luft im Herzbeutel (Pfeilspitzen)."),
         lernhinweise=(
             "Spinnaker-Segel-Zeichen = durch Luft angehobene Thymuslappen, typisch beim Neugeborenen. "
             "Pneumoperikard umgibt das Herz und endet oben an der Perikardumschlagfalte, Pneumomediastinum steigt "
             "weiter nach kranial auf."),
         patient="weiblich, 3 Tage (laut Legende)", extra=KIND,
         vielfalt=("Neugeborenes unter Beatmung mit dem kindlichen Zeichen des Pneumomediastinums (angehobener "
                   "Thymus) – im Unterschied zum Erwachsenen in PMC11212439.")),
    dict(pmcid="PMC7478451", fig="F2", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Radiologie; Kardiologie",
         modalitaet="Röntgen-Thorax p.a. (Seitenmarker L)", modalitaet_kurz="Roentgen-Thorax",
         koerperregion="Thorax", befund_kurz="Dextrokardie",
         titel="Dextrokardie im Röntgen-Thorax",
         diagnose="Dextrokardie (Fallbericht: Katheterablation bei Dextrokardie mit persistierender linker oberer "
                  "Hohlvene)",
         beschreibung=(
             "Frontale (p.a.) Thoraxaufnahme mit Seitenmarker „L“ rechts oben (Patient links = Bild rechts). Der "
             "Herzschatten liegt überwiegend rechts der Wirbelsäule (im Bild links), die Herzspitze weist nach "
             "rechts; links der Wirbelsäule sind nur Mediastinal- und Gefäßschatten abgrenzbar. Die Magenblase liegt "
             "unter dem linken Zwerchfell (im Bild rechts), was für einen Situs solitus spricht. Lungen ohne größere "
             "Infiltrate; die Aufnahme ist insgesamt kontrastarm."),
         lernhinweise=(
             "Zuerst den Seitenmarker prüfen: Ein „Herz rechts“ kann auch eine seitenverkehrt aufgelegte Aufnahme "
             "sein. Dextrokardie bei Situs inversus totalis ist meist harmlos, isolierte Dextrokardie bei Situs "
             "solitus geht häufig mit Herzfehlern einher; Kartagener-Syndrom = Situs inversus + Bronchiektasen + "
             "Sinusitis."),
         patient="unbekannt",
         vielfalt="Typischer Fall einer Dextrokardie im p.a.-Bild; Magenblase links (Situs solitus wahrscheinlich)."),
    dict(pmcid="PMC7824127", fig="medicina-57-00032-f016", art="roentgen", geprueft=G_EINZELN,
         schwaerzen=[(9, 8, 24, 16)],
         fachgebiet="Radiologie; Urologie; Nephrologie; Infektiologie; Diabetologie",
         modalitaet="CT Abdomen/Becken nativ, axial (a, b) und koronar (c)", modalitaet_kurz="CT-Abdomen",
         koerperregion="Rechte Niere und Harnblase", befund_kurz="Emphysematoese-Pyelonephritis",
         titel="Emphysematöse Pyelonephritis rechts mit emphysematöser Zystitis (CT nativ)",
         diagnose="Emphysematöse Pyelonephritis rechts mit emphysematöser Zystitis",
         beschreibung=(
             "Dreiteilige native CT (radiologische Konvention). a: axialer Schnitt durch die Nieren – die rechte Niere "
             "(im Bild links) ist vergrößert, Parenchym und Nierenbecken enthalten zahlreiche blasige und streifige "
             "Gasansammlungen (schwarz), das perirenale Fett ist streifig verdichtet; die linke Niere ist unauffällig. "
             "b: axialer Schnitt durch das Becken mit Gas in der Harnblase. c: koronare Rekonstruktion mit Gas in der "
             "rechten Niere und in der Harnblase. Eine Originalbeschriftung links oben in Teilbild a wurde geschwärzt."),
         lernhinweise=(
             "Emphysematöse Pyelonephritis ist eine nekrotisierende Infektion durch gasbildende Erreger (meist E. "
             "coli, Klebsiellen), typischerweise bei schlecht eingestelltem Diabetes mellitus; CT ist Diagnostik der "
             "Wahl, Therapie Antibiose plus Drainage, ggf. Nephrektomie."),
         patient="unbekannt (Übersichtsarbeit)",
         vielfalt="Typischer Fall mit Gas in Niere und Harnblase in drei Schnitten."),
    # ---- Ergänzung 19.12.2026: bewusst Nicht-Radiologie (EKG, klinische Zeichen, Endoskopie, Fundus, Histologie,
    # Dermatologie ohne Gesicht). Kandidaten aus Open-i (PMC8022430, PMC10324147, PMC5925210) bzw. – weil Open-i am
    # 19.12.2026 „under maintenance“ war – aus einer PubMed-Suche; Lizenz je Artikel live am PMC-OA-Bestand (S3) geprüft.
    # Alle Kernbilder einzeln gesichtet (werk/oc2/sicht). Verworfen: PMC7220012/PMC5070073/PMC2836895/PMC11309627
    # (Kinder bzw. Jugendliche), PMC5965119 (Datum/Auftragsnummer im EKG eingebrannt, unscharf), PMC8830129
    # (abfotografiertes, schlecht lesbares EKG), PMC3432362 (Endoskopie-Einblendungen mit Datum), PMC6861040/
    # PMC4289324 (Fundus zu klein bzw. abfotografiert), PMC5538076/PMC10160420/PMC7069841 (Lizenz CC BY-NC[-ND]).
    dict(pmcid="PMC8022430", fig="Fig1", art="foto", geprueft=G_EINZELN,
         fachgebiet="Kardiologie; Notfallmedizin; Intensivmedizin",
         modalitaet="12-Kanal-EKG (Standardformat 3 × 4 Ableitungen mit Rhythmusstreifen II, rosa Millimeterpapier)",
         modalitaet_kurz="EKG-12-Kanal", koerperregion="Herz", befund_kurz="Wellens-Muster",
         titel="Wellens-Muster: tiefe symmetrische T-Negativierungen in V1–V4 (Pseudo-Wellens bei Sepsis)",
         diagnose="Wellens-Muster (Typ B) – hier Pseudo-Wellens-Syndrom bei sepsisinduzierter Kardiomyopathie mit "
                  "offenen Koronararterien (Fallbericht)",
         beschreibung=(
             "12-Kanal-EKG im Standardformat (drei Zeilen mit je vier Ableitungsgruppen, darunter ein Rhythmusstreifen "
             "II) auf rosa Millimeterpapier mit Eichzacken am Zeilenanfang. Sinusrhythmus mit leicht wechselnden "
             "RR-Abständen (laut Legende Sinusarrhythmie) und schmalen QRS-Komplexen. In den Brustwandableitungen V1–V3 "
             "tiefe, symmetrische, spitz negative T-Wellen, am ausgeprägtesten in V2; laut Legende reichen die "
             "T-Negativierungen bis V4. Keine ST-Hebungen und keine pathologischen Q-Zacken; Extremitätenableitungen "
             "ohne wesentliche Veränderungen, leichte Grundlinienunruhe in III. Am Ende von V4–V6 und des "
             "Rhythmusstreifens ein einzelner breiter, deformierter Komplex (am ehesten ventrikuläre Extrasystole)."),
         lernhinweise=(
             "Wellens-Muster = tiefe, symmetrische T-Negativierungen (Typ B) oder biphasische T-Wellen (Typ A) in V2–V3 "
             "im schmerzfreien Intervall – klassisch Hinweis auf eine kritische proximale LAD-Stenose mit drohendem "
             "Vorderwandinfarkt: kein Belastungstest, zeitnahe Koronarangiographie. Pseudo-Wellens-Bilder ohne "
             "Stenose kommen u. a. bei Sepsis (wie hier), Takotsubo, Lungenembolie, Hirnblutung und Kokainkonsum vor."),
         patient="weiblich, 62 Jahre (laut Fallbericht)",
         extra="Ableitungsbeschriftungen aus der Originalpublikation; Diagnose laut Legende und Fallbericht.",
         vielfalt=("Typischer Fall eines Wellens-Musters Typ B (tiefe symmetrische T-Negativierungen V1–V4); "
                   "Besonderheit: Pseudo-Wellens ohne Koronarstenose bei septischer Kardiomyopathie.")),
    dict(pmcid="PMC5925210", fig="fig1", art="foto", geprueft=G_EINZELN,
         fachgebiet="Kardiologie; Notfallmedizin; Toxikologie",
         modalitaet=("Zwei 12-Kanal-EKGs desselben Patienten übereinander: (a) bei Aufnahme, (b) am Folgemorgen; "
                     "Standardformat 3 × 4 Ableitungen mit Rhythmusstreifen V1 und II"),
         modalitaet_kurz="EKG-12-Kanal", koerperregion="Herz", befund_kurz="Brugada-Muster-Phaenokopie",
         titel="Brugada-Muster in V1–V2 nach Drogenkonsum und Normalisierung am Folgetag (Brugada-Phänokopie)",
         diagnose="Brugada-Phänokopie: passageres Brugada-Muster nach Kokain-, Opioid- und Cannabiskonsum (Fallbericht)",
         beschreibung=(
             "Zwei übereinander angeordnete 12-Kanal-EKGs desselben Patienten auf rosa Millimeterpapier, jeweils drei "
             "Zeilen à vier Ableitungen und zwei Rhythmusstreifen (V1, II), schmale QRS-Komplexe. Im oberen EKG (a, bei "
             "Aufnahme) in V1 und V2 eine vom J-Punkt ausgehende, gewölbt (coved) absteigende ST-Hebung mit Übergang in "
             "eine flache bis negative T-Welle; schwarze Pfeile markieren die Veränderung in V1 und V2. Im unteren EKG "
             "(b, am Folgemorgen) ist der Befund verschwunden: V1 ohne ST-Hebung, V2 mit regelrechter positiver T-Welle. "
             "Die übrigen Ableitungen beider EKGs zeigen keine wesentlichen Erregungsrückbildungsstörungen."),
         lernhinweise=(
             "Brugada-Typ-1-Muster = gewölbte ST-Hebung ≥ 2 mm mit negativer T-Welle in V1–V2; nur dieses Muster ist "
             "diagnostisch, die Sattelform (Typ 2) nicht. Eine Brugada-Phänokopie hat einen reversiblen Auslöser "
             "(Kokain, Hyperkaliämie, Fieber, Natriumkanalblocker, Ischämie) und verschwindet nach dessen Beseitigung – "
             "daher Kontroll-EKG und Ursachensuche, bevor die Diagnose Brugada-Syndrom gestellt wird."),
         patient="männlich, 49 Jahre (laut Fallbericht)",
         extra=("Pfeile und Ableitungsbeschriftungen aus der Originalpublikation. Zwei EKGs desselben Patienten in einer "
                "Abbildung – der Verlauf (Rückbildung) ist das Lernziel."),
         vielfalt=("Vorher-nachher-Vergleich desselben Patienten (Lernziel: Reversibilität der Phänokopie); Auslöser "
                   "Drogenkonsum statt Fieber oder Hyperkaliämie.")),
    dict(pmcid="PMC10324147", fig="Fig1", art="foto", geprueft=G_EINZELN,
         fachgebiet="Infektiologie; Kardiologie; Nephrologie; Dermatologie",
         modalitaet=("Klinische Farbfotos, Collage A–D: beide Handflächen, Ausschnittvergrößerung des linken "
                     "Daumenballens, Daumennägel im Seitenvergleich"),
         modalitaet_kurz="Hautfoto", koerperregion="Hände beidseits (Handflächen, Daumenballen, Daumennägel)",
         befund_kurz="Osler-Knoetchen-Janeway-Splitterblutungen",
         titel="Osler-Knötchen, Janeway-Läsionen und Splitterblutungen an der linken Hand (Seitenvergleich)",
         diagnose=("Einseitige Osler-Knötchen, Janeway-Läsionen und Splitterblutungen durch septische Embolien bei "
                   "infizierter arteriovenöser Dialysefistel links (Fallbericht)"),
         beschreibung=(
             "Vierteilige Fotocollage auf grünem Abdecktuch, Patientin mit dunkler Haut. A: rechte Handfläche "
             "unauffällig, am Handgelenksansatz bläulich durchscheinende Venen. B: linke Handfläche mit mehreren "
             "kleinen, rötlich-violetten Flecken und Knötchen über Daumen- und Kleinfingerballen (weißer Pfeil); ein "
             "schwarzer Rahmen markiert den vergrößerten Ausschnitt. C: Vergrößerung des Daumenballens mit leicht "
             "erhabenen, livide-roten Knötchen (Osler-Knötchen, Pfeil) und flachen, unregelmäßigen rötlichen Flecken "
             "(Janeway-Läsionen, Pfeilspitze). D: Daumennägel im Vergleich – rechts unauffällig, links kleine "
             "rotbraune Einblutungen im distalen Nagelbett (Splitterblutungen, Pfeil)."),
         lernhinweise=(
             "Osler-Knötchen sind schmerzhafte, erhabene Knötchen an Finger- und Zehenkuppen bzw. Ballen, "
             "Janeway-Läsionen schmerzlose, flache hämorrhagische Flecken an Handflächen und Fußsohlen, "
             "Splitterblutungen längs verlaufende Einblutungen unter dem Nagel. Klassische, aber seltene Zeichen der "
             "infektiösen Endokarditis – hier ausnahmsweise einseitig distal einer infizierten AV-Fistel; immer "
             "Blutkulturen und Echokardiographie."),
         patient="weiblich, 52 Jahre, Hämodialysepatientin (laut Fallbericht)",
         extra="Pfeile, Rahmen und Beschriftungen („Right“, „Left“, A–D) aus der Originalabbildung.",
         vielfalt=("Typischer Fall der embolischen Hautzeichen auf dunkler Haut; didaktisch wertvoller Seitenvergleich "
                   "gesunde/betroffene Hand in einem Bild.")),
    dict(pmcid="PMC3407736", fig="F3", art="foto", geprueft=G_EINZELN,
         fachgebiet="Gastroenterologie; Infektiologie; Chirurgie",
         modalitaet="Koloskopie, Weißlicht-Endoskopie (Endoskop mit transparenter Aufsatzkappe)",
         modalitaet_kurz="Endoskopie-Kolon", koerperregion="Kolon", befund_kurz="Pseudomembranoese-Kolitis",
         titel="Pseudomembranöse Kolitis: dicke gelblich-weiße Beläge in der Koloskopie",
         diagnose=("Fulminante pseudomembranöse Kolitis (Clostridioides-difficile-Infektion) nach "
                   "Ileostoma-Rückverlagerung (Fallbericht)"),
         beschreibung=(
             "Endoskopisches Weißlichtbild mit Blick in das Kolonlumen; am Bildrand zieht der Ring einer transparenten "
             "Aufsatzkappe des Endoskops entlang. Die Schleimhaut ist großflächig von dicken, gelblich-weißen, teils "
             "konfluierenden, plaqueartigen Belägen (Pseudomembranen) bedeckt, besonders links im Bild und am unteren "
             "Bildrand. Dazwischen ist die Mukosa fleckig gerötet und ödematös, eine normale Gefäßzeichnung ist nicht "
             "erkennbar. Im Hintergrund das dunkle, weiterführende Lumen; keine Einblendungen im Bild."),
         lernhinweise=(
             "Pseudomembranen (gelblich-weiße Plaques auf entzündeter Schleimhaut) sind typisch für eine schwere "
             "Clostridioides-difficile-Infektion, meist nach Antibiotikagabe. Diagnose primär über den Stuhltest "
             "(GDH/Toxin, PCR); bei fulminantem Verlauf (toxisches Megakolon, Schock) kann eine Kolektomie nötig werden."),
         patient="männlich, 69 Jahre (laut Fallbericht)",
         vielfalt="Typischer Fall mit ausgedehnten, konfluierenden Pseudomembranen bei fulminanter Kolitis."),
    dict(pmcid="PMC6749648", fig="Fig2", art="foto", geprueft=G_EINZELN,
         fachgebiet="Ophthalmologie; Neurologie; Infektiologie",
         modalitaet="Fundusfotografie beider Augen (Farbaufnahmen nebeneinander)",
         modalitaet_kurz="Fundusfoto", koerperregion="Augenhintergrund beidseits (Papille)",
         befund_kurz="Stauungspapille-beidseits",
         titel="Beidseitige Stauungspapille mit peripapillären Blutungen am linken Auge",
         diagnose="Beidseitige Stauungspapille bei erhöhtem Hirndruck durch disseminierte Neurozystizerkose (Fallbericht)",
         beschreibung=(
             "Zwei Fundusfotos nebeneinander: links das rechte Auge (Papille rechts, Makula links im Bild), rechts das "
             "linke Auge (Papille links im Bild); blaue Pfeile zeigen auf die Papillen. Beide Papillen sind deutlich "
             "geschwollen, prominent und randunscharf, das Papillengewebe wirkt blass-weißlich ödematös und überdeckt "
             "die Gefäße am Papillenrand; die Venen sind gestaut und geschlängelt. Am linken Auge zusätzlich zwei "
             "dunkelrote peripapilläre Blutungen oberhalb und unterhalb der Papille. Die Aufnahmen sind etwas unscharf "
             "und haben dunkle bzw. graue Ränder."),
         lernhinweise=(
             "Stauungspapille = beidseitige Papillenschwellung durch erhöhten Hirndruck: Randunschärfe, Prominenz, "
             "gestaute Venen, peripapilläre Blutungen; der Visus bleibt anfangs oft erhalten. Vor einer Lumbalpunktion "
             "immer Bildgebung (Raumforderung, Sinusvenenthrombose); Differenzialdiagnosen: Optikusneuritis (meist "
             "einseitig, früher Visusverlust), Pseudopapillenödem (Drusen)."),
         patient="männlich, 22 Jahre (laut Fallbericht)",
         extra="Pfeile aus der Originalpublikation. Kleines Original (709 × 289 px), Bildqualität mäßig.",
         vielfalt=("Typischer Fall einer beidseitigen Stauungspapille im ausgeprägten Stadium (Blutungen links); "
                   "Seitenvergleich beider Augen in einem Bild.")),
    dict(pmcid="PMC10172450", fig="ccr37339-fig-0003", art="foto", geprueft=G_EINZELN,
         fachgebiet="Pathologie; Pneumologie",
         modalitaet="Histologie, HE-Färbung, Stanzbiopsie eines thorakalen Lymphknotens; links Übersicht, rechts stärkere "
                    "Vergrößerung",
         modalitaet_kurz="Histologie-HE", koerperregion="Lymphknoten (thorakal, Stanzbiopsie)",
         befund_kurz="Sarkoidose-Granulome",
         titel="Nicht verkäsende epitheloidzellige Granulome bei Sarkoidose (Lymphknoten, HE)",
         diagnose="Sarkoidose: nicht nekrotisierende epitheloidzellige Granulome im Lymphknoten (Fallbericht: "
                  "Lungensarkoidose nach COVID-19)",
         beschreibung=(
             "Zweiteiliges histologisches Bild in HE-Färbung. Links in Übersichtsvergrößerung ein schmaler "
             "Stanzzylinder, dessen Lymphknotengewebe fast vollständig durch dicht gelagerte, scharf begrenzte, "
             "rundliche Knötchen ersetzt ist, daneben ein kleineres Fragment. Rechts in stärkerer Vergrößerung mehrere "
             "solcher Granulome aus blass-eosinophilen Epitheloidzellen mit länglichen, hellen Kernen, umgeben von einem "
             "schmalen Saum kleiner, dunkler Lymphozyten; rote Pfeile markieren laut Legende Langhans-Riesenzellen bzw. "
             "Lymphozyten am Granulomrand. Keine zentrale Nekrose (nicht verkäsend)."),
         lernhinweise=(
             "Sarkoidose-Granulome sind klein, kompakt, zahlreich und nicht verkäsend; Abgrenzung zur Tuberkulose "
             "(zentrale verkäsende Nekrose, Erregernachweis), zu Pilzinfektionen, Fremdkörper- und "
             "Berylliose-Granulomen. Die Diagnose Sarkoidose ist eine Zusammenschau aus Klinik, Bildgebung (bihiläre "
             "Lymphadenopathie) und Histologie nach Ausschluss anderer Ursachen."),
         patient="weiblich, 47 Jahre (laut Fallbericht)",
         extra="Rote Pfeile aus der Originalpublikation.",
         vielfalt="Typischer Fall: dicht gelagerte, nicht verkäsende Granulome in Übersicht und Detail."),
    dict(pmcid="PMC6186885", fig="ccr31752-fig-0003", art="foto", geprueft=G_EINZELN,
         fachgebiet="Dermatologie; Allergologie; Gynäkologie und Geburtshilfe",
         modalitaet="Klinisches Farbfoto (Schulter, Oberarm und oberer Rücken von hinten)",
         modalitaet_kurz="Hautfoto", koerperregion="Schulter, Oberarm und oberer Rücken",
         befund_kurz="Erythema-multiforme",
         titel="Erythema multiforme mit schießscheibenartigen Herden an Schulter und Oberarm",
         diagnose="Erythema multiforme, ausgelöst durch Enoxaparin (postpartal; Fallbericht)",
         beschreibung=(
             "Klinisches Farbfoto einer Schulter mit Oberarm und angrenzendem oberem Rücken von hinten; am Rücken ein "
             "schwarzes Unterwäscheband, kein Gesicht im Bild. Auf heller Haut zahlreiche rundliche, scharf begrenzte, "
             "teils polyzyklisch konfluierende erythematöse Plaques; mehrere Herde zeigen ein blasseres Zentrum mit "
             "kräftig rotem Randsaum (schießscheibenartig, „targetoid“). Die Läsionen verteilen sich über Schulterhöhe, "
             "Deltaregion und Oberarm, am Oberarm stellenweise feine weißliche Schuppung; Blasen oder Erosionen sind "
             "nicht zu erkennen."),
         lernhinweise=(
             "Erythema multiforme zeigt fixe Kokarden mit drei Zonen (typische Targets) oder erhabene atypische "
             "Targets, bevorzugt akral und an den Streckseiten; Auslöser meist Herpes-simplex-Virus oder Mykoplasmen, "
             "seltener Medikamente. Abgrenzung zur Urtikaria (Quaddeln wechseln binnen 24 h den Ort) und zum "
             "Stevens-Johnson-Syndrom (flache atypische Targets, Schleimhautbefall, Epidermisablösung)."),
         patient="weiblich, 27 Jahre, postpartal (laut Fallbericht)",
         extra="Kein Gesicht im Bild; nur Hals-/Haaransatz am oberen Rand angeschnitten (nicht identifizierend).",
         vielfalt=("Medikamentös ausgelöstes Erythema multiforme mit ausgedehnten, teils konfluierenden Herden an "
                   "Schulter und Oberarm bei heller Haut – nicht die klassische akrale Verteilung.")),
    dict(pmcid="PMC7981773", fig="1", label="Figure 1", art="foto", geprueft=G_EINZELN,
         fachgebiet="Dermatologie; Diabetologie; Endokrinologie",
         modalitaet="Klinische Farbfotos (Collage A/B): rechter und linker Unterschenkel",
         modalitaet_kurz="Hautfoto", koerperregion="Unterschenkel beidseits (prätibial)",
         befund_kurz="Necrobiosis-lipoidica",
         titel="Necrobiosis lipoidica: wachsartig glänzende Plaques an beiden Schienbeinen",
         diagnose="Necrobiosis lipoidica (Patientin ohne Diabetes mellitus; Fallbericht)",
         beschreibung=(
             "Zweiteilige Fotocollage beider Unterschenkel bei hell-bräunlicher Haut; Beschriftungen „(A)“, „(B)“ und "
             "„Fig. 1“ aus der Originalabbildung. A: am Schienbein eine unregelmäßig begrenzte Plaque (laut Fallbericht "
             "5 × 4 cm) mit glänzendem, gelblich-weißlichem, atrophem Zentrum und erythematös-violettem, leicht "
             "erhabenem Randsaum. B: am anderen Schienbein eine längliche, ovale Plaque (laut Fallbericht 5 × 2 cm) mit "
             "wachsartig glänzender, rötlich-gelber Oberfläche, daneben eine kleinere rundliche Plaque. Keine "
             "Ulzeration oder Krusten erkennbar."),
         lernhinweise=(
             "Necrobiosis lipoidica: scharf begrenzte, gelblich-braune, atrophe, wachsartig glänzende Plaques mit "
             "Teleangiektasien und rot-violettem Randsaum, fast immer prätibial; Assoziation mit Diabetes mellitus "
             "(HbA1c prüfen), kommt aber auch ohne Diabetes vor. Ulzerationsgefahr nach Bagatelltrauma; "
             "Differenzialdiagnosen: Granuloma anulare, Sarkoidose, Morphea."),
         patient="weiblich, 55 Jahre (laut Fallbericht)",
         vielfalt="Typischer Fall mit beidseits prätibialen Plaques bei hell-bräunlicher Haut; Patientin ohne Diabetes."),
    # ------------------------------------------------------------------ Ergänzung 19.12.2026 (Zielliste Krankheitsabdeckung)
    # Kandidaten über Open-i (Sammlung pmc) gesucht; Lizenz und Abbildung je Artikel live im PMC-OA-Bestand (S3) geprüft;
    # jedes Bild einzeln gesichtet (Originaldatei, bei feinen Befunden vergrößerter Ausschnitt).
    dict(pmcid="PMC5299177", fig="fig2", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Radiologie; Pneumologie; Kardiologie; Notfallmedizin",
         modalitaet="CT-Pulmonalisangiographie (CTPA), axial, Mediastinalfenster, mit eingeblendetem Topogramm",
         modalitaet_kurz="CT-Thorax", koerperregion="Thorax (Truncus pulmonalis und Pulmonalarterien)",
         befund_kurz="Lungenembolie-reitender-Embolus",
         titel="Reitende Lungenembolie: Thrombus in der rechten Pulmonalarterie (CT-Angiographie)",
         diagnose=("Akute zentrale („reitende“) Lungenembolie mit massiver Thrombuslast und Thrombus in transit durch "
                   "ein offenes Foramen ovale (Fallbericht)"),
         beschreibung=(
             "Axiale CT-Pulmonalisangiographie in Höhe der Pulmonalisbifurkation im Mediastinalfenster (radiologische "
             "Konvention: Patient rechts = Bild links). Truncus pulmonalis und linke Pulmonalarterie sind kräftig "
             "kontrastiert; die rechte Pulmonalarterie, die hinter Aorta ascendens und V. cava superior nach rechts zieht, "
             "ist dagegen fast vollständig von hypodensem, grauem Material (Thrombus) ausgefüllt. Laut Legende reicht der "
             "Embolus von der Bifurkation („reitend“) bis in Lappen- und Segmentarterien beider Seiten. Die Lungen "
             "erscheinen im Weichteilfenster schwarz; rechts unten ist das Topogramm eingeblendet, links unten steht "
             "unleserliche technische Kleinschrift."),
         lernhinweise=(
             "Leitbefund der akuten Lungenembolie in der CT-Angiographie ist der Füllungsdefekt im kontrastierten "
             "Pulmonalarterienlumen; ein reitender Embolus auf der Bifurkation zeigt eine hohe Thrombuslast an. "
             "Vorab klinische Wahrscheinlichkeit (Wells-Score) und D-Dimer; Risikostratifizierung über Hämodynamik, "
             "Rechtsherzbelastung (RV/LV-Quotient > 1) und Troponin."),
         patient="männlich, 25 Jahre, adipös (laut Fallbericht)",
         extra=("Zum selben Fall gehört das EKG (Figure 1, eigener Eintrag). Topogramm-Einblendung und unleserliche "
                "technische Kleinschrift aus der Originalabbildung; keine Patientendaten erkennbar."),
         vielfalt=("Typischer Fall einer zentralen Lungenembolie bei einem jungen, adipösen Mann nach Immobilisation; "
                   "CT und EKG (S1Q3T3) desselben Falls liegen als zwei Bilder vor – Lernziel ist der Zusammenhang.")),
    dict(pmcid="PMC5299177", fig="fig1", art="foto", geprueft=G_EINZELN,
         fachgebiet="Kardiologie; Pneumologie; Notfallmedizin",
         modalitaet=("12-Kanal-EKG (3 × 4 Ableitungen plus Rhythmusstreifen V1, II, V5) auf rosa Millimeterpapier"),
         modalitaet_kurz="EKG-12-Kanal", koerperregion="Herz", befund_kurz="S1Q3T3-Lungenembolie",
         titel="EKG bei Lungenembolie: Sinustachykardie mit S1Q3T3-Muster",
         diagnose="Akute zentrale Lungenembolie – EKG mit Sinustachykardie und Rechtsherzbelastungszeichen S1Q3T3 (Fallbericht)",
         beschreibung=(
             "12-Kanal-EKG auf rosa Millimeterpapier mit drei Zeilen à vier Ableitungen (I–III, aVR–aVF, V1–V6) und drei "
             "durchlaufenden Rhythmusstreifen (V1, II, V5); am Zeilenanfang die Eichzacken. Regelmäßiger, schneller "
             "Rhythmus mit P-Welle vor jedem schmalen QRS-Komplex (Sinustachykardie, nach Auszählung ca. 130/min). In "
             "Ableitung I ist eine tiefe S-Zacke zu erkennen; laut Legende liegen in Ableitung III eine Q-Zacke und eine "
             "negative T-Welle vor (S1Q3T3-Muster). Keine eindeutigen ST-Hebungen, keine Patientendaten im Bild."),
         lernhinweise=(
             "S1Q3T3 (McGinn-White-Zeichen), neuer Rechtsschenkelblock, Rechtsdrehung und T-Negativierungen in V1–V3 "
             "sprechen für eine akute Rechtsherzbelastung, sind aber wenig sensitiv – häufigster EKG-Befund der "
             "Lungenembolie ist die Sinustachykardie. Ein normales EKG schließt eine Lungenembolie nicht aus; das EKG "
             "dient vor allem der Abgrenzung zum Myokardinfarkt."),
         patient="männlich, 25 Jahre, adipös (laut Fallbericht)",
         extra=("Gehört zum selben Fall wie die CT-Angiographie (Figure 2). Q-Zacke und T-Negativierung in III sind bei "
                "748 × 419 px nur eingeschränkt beurteilbar – Befund laut Legende."),
         vielfalt=("EKG desselben Patienten wie die CT-Angiographie PMC5299177 (Figure 2): typisches Rechtsherz-"
                   "belastungsmuster bei Sinustachykardie, ergänzt die EKG-Sammlung um die Lungenembolie.")),
    dict(pmcid="PMC8555127", fig="Fig3", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Kardiologie; Onkologie; Notfallmedizin",
         modalitaet="Transthorakale Echokardiographie (TTE), apikaler Vierkammerblick, B-Bild",
         modalitaet_kurz="Echokardiographie", koerperregion="Herz und Perikard", befund_kurz="Perikarderguss",
         titel="Großer Perikarderguss im apikalen Vierkammerblick (Echokardiographie)",
         diagnose="Maligner Perikarderguss als Erstmanifestation eines metastasierten Kolonkarzinoms (Fallbericht)",
         beschreibung=(
             "Transthorakales Echokardiogramm im apikalen Vierkammerblick (Schallkopf an der Sektorspitze oben). Das Herz "
             "mit den vier Herzhöhlen ist von einem breiten, echofreien (schwarzen) Saum umgeben, am breitesten zwischen "
             "Schallkopf und Herzspitze sowie lateral; apikal ist der Erguss mit zwei Messkreuzen auf 2,31 cm vermessen "
             "(Einblendung „Dist 2.31 cm“). Das Perikard bildet die helle Linie außen am Erguss, die Herzhöhlen sind nicht "
             "erweitert. Rechts am Sektorrand Maßstab („X2“) und Tiefenpunkte; keine Patientendaten im Bild."),
         lernhinweise=(
             "Perikarderguss = echofreier Raum zwischen Epi- und Perikard; diastolisch messen (klein < 10 mm, mittel "
             "10–20 mm, groß > 20 mm). Entscheidend ist die Hämodynamik: diastolischer Kollaps von rechtem Vorhof/Ventrikel, "
             "gestaute V. cava inferior und Pulsus paradoxus sprechen für eine Tamponade (Perikardpunktion). Ursachen u. a. "
             "Malignome, Perikarditis, Urämie, Hypothyreose, nach Herzoperation."),
         patient="männlich, 44 Jahre (laut Fallbericht)",
         extra="Messkreuze und Messwert aus der Originalabbildung.",
         vielfalt=("Typischer großer Perikarderguss (> 2 cm) im apikalen Vierkammerblick bei maligner Ursache; das EKG einer "
                   "akuten Perikarditis eines anderen Patienten liegt als PMC9798999 vor.")),
    dict(pmcid="PMC9798999", fig="fig04", art="foto", geprueft=G_EINZELN,
         fachgebiet="Kardiologie; Notfallmedizin; Innere Medizin",
         modalitaet="12-Kanal-EKG (25 mm/s, 10 mm/mV), Extremitäten- und Brustwandableitungen, rosa Millimeterpapier",
         modalitaet_kurz="EKG-12-Kanal", koerperregion="Herz", befund_kurz="Perikarditis-diffuse-ST-Hebungen",
         titel="Akute Perikarditis: diffuse konkave ST-Hebungen bei Sinustachykardie (12-Kanal-EKG)",
         diagnose="Akute Perikarditis mit Perikarderguss, klinisch zunächst als Cholezystitis verkannt (Fallbericht)",
         beschreibung=(
             "12-Kanal-EKG auf rosa Millimeterpapier mit technischer Kopfzeile („10 mm/mV 25 mm/s Filter: H50 d 100 Hz“) "
             "und Frequenzangabe 127 bpm; oben die Extremitäten-, unten die Brustwandableitungen, jeweils mit Eichzacken. "
             "Regelmäßige Sinustachykardie mit schmalen QRS-Komplexen. Vor allem in V2–V6 sind die ST-Strecken leicht "
             "konkav (sattelförmig) angehoben; laut Legende diffuse ST-Hebungen. Die Ableitungen II und III zeigen deutliche "
             "Grundlinienschwankungen (Artefakte); keine pathologischen Q-Zacken, keine Patientendaten im Bild."),
         lernhinweise=(
             "Typisch für die akute Perikarditis sind konkave ST-Hebungen in vielen Ableitungen ohne Bezug zu einem "
             "Koronarstromgebiet, oft mit PR-Senkung (in aVR PR-Hebung) und ohne spiegelbildliche ST-Senkungen. Diagnose bei "
             "2 von 4 Kriterien (perikarditischer Schmerz, Perikardreiben, typisches EKG, Erguss); Therapie NSAR plus "
             "Colchicin. Differenzialdiagnosen: STEMI, frühe Repolarisation."),
         patient="männlich, 41 Jahre (laut Fallbericht)",
         extra="Kopfzeile, Frequenzangabe und Ableitungsbeschriftungen aus dem Originalausdruck (englisch/technisch).",
         vielfalt=("Typischer Fall eines jungen Mannes mit Thorax- und Oberbauchschmerz; realistisches EKG mit "
                   "Sinustachykardie und Artefakten in II/III.")),
    dict(pmcid="PMC11477956", fig="jcm-13-05839-f001", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Radiologie; Gefäßchirurgie; Innere Medizin – Angiologie",
         modalitaet="CT des Abdomens mit Kontrastmittel, axial, Weichteilfenster",
         modalitaet_kurz="CT-Abdomen", koerperregion="Abdomen (infrarenale Aorta)", befund_kurz="Bauchaortenaneurysma",
         titel="Infrarenales Bauchaortenaneurysma mit wandständigem Thrombus (CT axial)",
         diagnose="Großes Bauchaortenaneurysma (Fallbericht: Aneurysmaoperation bei Glanzmann-Thrombasthenie)",
         beschreibung=(
             "Axiale kontrastverstärkte CT des Abdomens auf Höhe der unteren Lendenwirbelsäule (radiologische Konvention, "
             "Seitenmarker R/L, 10-cm-Maßstab rechts). Vor der Wirbelsäule liegt die stark erweiterte Aorta (am Maßstab "
             "geschätzt etwa 5–6 cm) mit verkalktem, hellem Wandsaum; nur zentral ist ein unregelmäßig geformtes, hell "
             "kontrastiertes Restlumen erhalten, ringsum füllt ein breiter, grauer, wandständiger Thrombus das Aneurysma. "
             "Ein weißer Pfeil zeigt auf das Aneurysma. Daneben Dünn- und Dickdarmschlingen mit Luft und Stuhl, beidseits "
             "Psoas- und Rückenmuskulatur; kein retroperitoneales Hämatom erkennbar."),
         lernhinweise=(
             "Ein Bauchaortenaneurysma liegt ab 3 cm Durchmesser vor; Therapieindikation (offene OP oder EVAR) bei Männern "
             "ab etwa 5,5 cm, bei Frauen ab 5,0 cm oder bei Wachstum > 1 cm/Jahr. Meist asymptomatischer Zufallsbefund – "
             "Ultraschall-Screening für Männer ab 65 Jahren; Rupturtrias: Bauch-/Rückenschmerz, pulsierender Tumor, Schock."),
         patient="männlich, 75 Jahre (laut Fallbericht)",
         extra="Pfeil, Seitenmarker und Maßstab aus der Originalabbildung.",
         vielfalt="Typischer Fall: großes infrarenales Aneurysma mit ausgedehntem Wandthrombus und Wandverkalkung bei einem älteren Mann."),
    dict(pmcid="PMC12197081", fig="reports-08-00095-f002", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Radiologie; Gastroenterologie; Viszeralchirurgie; Notfallmedizin",
         modalitaet="CT des Oberbauchs, axial, Weichteilfenster (Kontrastphase nicht angegeben)",
         modalitaet_kurz="CT-Abdomen", koerperregion="Oberbauch (Pankreas)", befund_kurz="Akute-Pankreatitis",
         titel="Akute Pankreatitis mit peripankreatischen Flüssigkeitsansammlungen (CT axial)",
         diagnose=("Akute Pankreatitis (moderat nach modifiziertem CT-Severity-Index) bei diabetischer Ketoazidose "
                   "(Fallbericht)"),
         beschreibung=(
             "Axiale CT des Oberbauchs im Weichteilfenster (radiologische Konvention). Das Pankreas liegt vor Aorta und "
             "Nierengefäßen als verbreitertes, unscharf begrenztes und inhomogenes Organ; das umgebende Fettgewebe ist "
             "streifig verdichtet und von flüssigkeitsdichten Säumen durchsetzt (peripankreatische Flüssigkeit), zwei "
             "orangefarbene Pfeile der Originalpublikation zeigen darauf. Ventral der luftgefüllte Magen, rechts die Leber, "
             "beidseits die Nieren mit Fettkapsel; keine Gasbläschen im Pankreasbett erkennbar."),
         lernhinweise=(
             "Diagnose der akuten Pankreatitis bei 2 von 3 Kriterien: typischer Oberbauchschmerz, Lipase > 3-fach erhöht, "
             "typische Bildgebung. Die CT ist meist erst nach 72–96 h zur Suche nach Nekrosen und Komplikationen nötig "
             "(Balthazar-Score/CTSI). Häufigste Ursachen Gallensteine und Alkohol; hier zusätzlich Gallenblasenstein und "
             "diabetische Ketoazidose."),
         patient="weiblich, 60 Jahre (laut Fallbericht)",
         extra="Pfeile aus der Originalpublikation.",
         vielfalt=("Typischer Fall einer ödematös-interstitiellen Pankreatitis mit peripankreatischer Flüssigkeit; im "
                   "Fallbericht zusätzlich Pneumomediastinum und diabetische Ketoazidose.")),
    dict(pmcid="PMC8761870", fig="Fig1", art="foto", geprueft=G_EINZELN,
         fachgebiet="Gastroenterologie; Viszeralchirurgie; Notfallmedizin; Onkologie",
         modalitaet="Ösophagogastroduodenoskopie (Weißlicht), Notfallendoskopie (a) und Kontrollendoskopie (b)",
         modalitaet_kurz="Endoskopie-Magen", koerperregion="Magen (Antrum, kleine Kurvatur)", befund_kurz="Blutendes-Magenulkus",
         titel="Blutendes Ulkus an der kleinen Kurvatur des Antrums – in der Kontrolle Magenkarzinom",
         diagnose=("Blutendes Ulcus ventriculi an der kleinen Kurvatur des Antrums; in der Kontrollendoskopie tumorartige Läsion, "
                   "bioptisch gut differenziertes Adenokarzinom (Fallbericht)"),
         beschreibung=(
             "Zwei endoskopische Weißlichtaufnahmen des Magens nebeneinander. a (Notfallendoskopie): tiefes, scharf begrenztes "
             "Ulkus mit weißlich-gelbem Fibrinbelag am Grund und gerötetem, aufgeworfenem Randwall; am linken unteren Ulkusrand "
             "ein dunkelroter bis schwarzer, knopfartiger Gefäßstumpf bzw. Koagel, daneben frische Blutspuren. b "
             "(Kontrollendoskopie): an gleicher Stelle eine flache, unregelmäßig begrenzte, weißlich belegte Läsion mit leicht "
             "erhabener, geröteter Umgebung (laut Legende tumorartige Läsion, bioptisch gut differenziertes Adenokarzinom); rechts "
             "unten der Pylorus. Keine Einblendungen im Bild."),
         lernhinweise=(
             "Forrest-Klassifikation der Ulkusblutung: Ia spritzend, Ib sickernd, IIa sichtbarer Gefäßstumpf, IIb Koagel, IIc "
             "Hämatin, III fibrinbelegt; ab IIa endoskopische Blutstillung plus hochdosierter PPI. Magenulzera immer biopsieren "
             "und endoskopisch kontrollieren – wie hier kann sich ein Karzinom dahinter verbergen; H.-pylori-Status und "
             "NSAR-Anamnese klären."),
         patient="männlich, 86 Jahre (laut Fallbericht)",
         extra="Bezeichnungen a/b aus der Originalabbildung; Forrest-Stadium in der Legende nicht angegeben.",
         vielfalt=("Erstes Bild zum Ulcus ventriculi: blutendes Ulkus mit Gefäßstumpf und Kontrollbild desselben Patienten "
                   "(Verlauf ist Lernziel: Malignität hinter einem Ulkus).")),
    dict(pmcid="PMC6386757", fig="Fig11", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Radiologie; Viszeralchirurgie; Gastroenterologie",
         modalitaet="CT des Abdomens ohne Kontrastmittel, axial, Weichteilfenster",
         modalitaet_kurz="CT-Abdomen", koerperregion="Abdomen (Colon descendens, linker Mittelbauch)",
         befund_kurz="Divertikulitis-Colon-descendens",
         titel="Akute Divertikulitis des Colon descendens: Wandverdickung und Fettgewebsimbibierung (CT)",
         diagnose=("Akute Divertikulitis des Colon descendens (Abbildung aus einer Übersichtsarbeit zur Appendicitis epiploica, "
                   "dort als Differenzialdiagnose)"),
         beschreibung=(
             "Axiale native CT des Abdomens im Weichteilfenster (radiologische Konvention). Im linken Mittelbauch (Bild rechts) "
             "ist das Colon descendens segmental wandverdickt, das umgebende perikolische Fettgewebe streifig verdichtet "
             "(Fettgewebsimbibierung, weißer Pfeil); an der Vorderwand liegt laut Legende ein entzündetes Divertikel "
             "(Pfeilspitze). Übrige Darmschlingen mit Luft und Stuhl, rechte Niere mit Nierenbecken, Aorta und V. cava vor der "
             "Lendenwirbelsäule. Keine freie Luft und kein Abszess abgrenzbar."),
         lernhinweise=(
             "Die akute Divertikulitis betrifft meist Sigma bzw. Colon descendens („Linksappendizitis“): Schmerz im linken "
             "Unterbauch, Fieber, CRP-Anstieg. Die CT sichert die Diagnose und zeigt Komplikationen (Abszess, Perforation, "
             "freie Luft) für die Klassifikation; DD Appendicitis epiploica (fettdichter ovaler Herd mit Randsaum), "
             "Kolonkarzinom, ischämische Kolitis."),
         patient="männlich, 55 Jahre (laut Legende)", extra="Pfeil und Pfeilspitze aus der Originalpublikation.",
         vielfalt="Typischer Fall einer unkomplizierten linksseitigen Divertikulitis in der nativen CT."),
    dict(pmcid="PMC6944718", fig="Fig1", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Radiologie; Viszeralchirurgie; Notfallmedizin",
         modalitaet="Röntgen-Thorax p.a. im Stehen", modalitaet_kurz="Roentgen-Thorax",
         koerperregion="Thorax und Oberbauch (Zwerchfellkuppeln)", befund_kurz="Pneumoperitoneum-freie-Luft",
         titel="Freie Luft unter der rechten Zwerchfellkuppel (Röntgen-Thorax im Stehen)",
         diagnose="Spontanes Pneumoperitoneum bei Duodenaldivertikulose, konservativ behandelt (Fallbericht)",
         beschreibung=(
             "Posterior-anteriore Thoraxaufnahme im Stehen. Unter der rechten Zwerchfellkuppel zeichnet sich eine schmale, "
             "sichelförmige Aufhellung zwischen Zwerchfell und Leberoberkante ab (freie intraperitoneale Luft), sodass das "
             "Zwerchfell als feine Linie erscheint. Links unter dem Zwerchfell Magenblase und lufthaltiges Kolon (normal). Lungen "
             "ohne Infiltrate, kleiner kalkdichter Herd links hilär, Herz nicht vergrößert, Aorta elongiert; schlanker Thorax "
             "eines älteren Patienten."),
         lernhinweise=(
             "Freie Luft sammelt sich im Stehen unter den Zwerchfellkuppeln – rechts gut sichtbar zwischen Zwerchfell und Leber, "
             "links leicht mit Magenblase oder Kolon zu verwechseln; sensitiver ist die CT. Häufigste Ursache ist eine "
             "Hohlorganperforation (Ulkus, Divertikel) – hier ausnahmsweise ein spontanes, konservativ behandeltes "
             "Pneumoperitoneum; nach Laparotomie/Laparoskopie ist freie Luft einige Tage normal. DD Chilaiditi-Syndrom."),
         patient="männlich, 83 Jahre (laut Fallbericht)",
         extra="Die freie Luft ist schmal – für Quizfragen ggf. vergrößerten Ausschnitt anbieten.",
         vielfalt="Erstes Bild zum Pneumoperitoneum: typische Luftsichel rechts subphrenisch, ungewöhnliche (spontane) Ursache."),
    dict(pmcid="PMC6626877", fig="fig0005", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Pädiatrie; Kinderchirurgie; Radiologie",
         modalitaet=("Röntgen Abdomen a.p. im Liegen (A) und im Stehen (B) sowie Sonographie des linken Oberbauchs im "
                     "Längsschnitt (C)"),
         modalitaet_kurz="Roentgen-Sono-Abdomen", koerperregion="Abdomen", befund_kurz="Duenndarmileus-Invagination-Kind",
         titel="Mechanischer Dünndarmileus mit Spiegeln und Invaginat im Ultraschall (Kind)",
         diagnose=("Hochgradiger mechanischer Dünndarmileus durch Dünndarm-Dünndarm-Invagination mit submukösem "
                   "Ileumhamartom als Leitstruktur (Fallbericht)"),
         beschreibung=(
             "Dreiteilige Abbildung. A: Abdomenübersicht a.p. im Liegen (Marker „R“, „Supine“) mit zahlreichen stark "
             "gasgeblähten, zentral gelegenen Dünndarmschlingen mit Kerckring-Falten, im Becken kaum Darmgas. B: Aufnahme im "
             "Stehen mit vielen unterschiedlich hohen Flüssigkeitsspiegeln in den geblähten Schlingen („Stufenleiter“). C: "
             "Sonographie des linken Oberbauchs (Beschriftung „LONG LT“, „LUQ LAT-MED“) mit einem rundlichen Darmquerschnitt aus "
             "mehreren Wandschichten (Darm-in-Darm, Kokardenbild) neben flüssigkeitsgefüllten Schlingen; laut Legende das "
             "Invaginat. Nur technische Beschriftungen, keine Patientendaten."),
         lernhinweise=(
             "Mechanischer Dünndarmileus im Röntgen: zentral geblähte Dünndarmschlingen mit Kerckring-Falten, Spiegel im "
             "Stehen, wenig Gas im Kolon. Beim Kind ist die Invagination eine typische Ileusursache (meist ileokolisch, 6 Monate "
             "bis 3 Jahre); Methode der Wahl ist die Sonographie (Kokarden-/Pseudokidney-Zeichen). Jenseits des Kleinkindalters "
             "an eine Leitstruktur denken (Meckel-Divertikel, Polyp, Lymphom, hier Hamartom) – dann meist Operation."),
         patient="männlich, 5 Jahre (laut Fallbericht)",
         extra=KIND + " Panelbuchstaben, Seitenmarker und Ultraschall-Einblendungen aus der Originalabbildung.",
         vielfalt=("Erstes Ileus- und Invaginationsbild im Archiv: Kind mit Dünndarm-Dünndarm-Invagination (nicht die "
                   "klassische ileokolische Form); Röntgen liegend/stehend und Sonographie in einer Abbildung.")),
    dict(pmcid="PMC4864560", fig="fig1", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Neurologie; Neurochirurgie; Radiologie; Intensivmedizin",
         modalitaet="CT des Schädels nativ, axial, Hirnfenster, sechs Schichten von kaudal nach kranial",
         modalitaet_kurz="CT-Kopf", koerperregion="Gehirn (rechter Frontallappen)", befund_kurz="Intrazerebrale-Blutung-frontal-rechts",
         titel="Große intrazerebrale Blutung rechts frontal mit Ödem und Mittellinienverlagerung (CT)",
         diagnose=("Intrazerebrale Blutung rechts frontal mit Hirnödem, Mittellinienverlagerung und Ventrikeleinbruch bei "
                   "Thrombozytopenie/DIC im Rahmen einer MERS-Coronavirus-Infektion (Fallbericht)"),
         beschreibung=(
             "Sechs axiale native CT-Schichten des Schädels im Hirnfenster (oben links kaudal, unten rechts kranial; "
             "radiologische Konvention). Im rechten Frontallappen (Bild links) eine große, lobulierte, hyperdense Blutung mit "
             "schmalem hypodensem Ödemsaum; sie komprimiert das rechte Vorderhorn und verlagert die Mittellinie nach links, laut "
             "Legende mit Einbruch in das Ventrikelsystem. Frontal in der Mittellinie ein kleiner metalldichter Punkt (am ehesten "
             "Fremdmaterial). In den obersten Schichten nur noch Randanteile der Blutung bzw. regelrechtes Hirnparenchym."),
         lernhinweise=(
             "Frische Blutung ist im nativen CT hyperdens, das umgebende Ödem hypodens. Lobärblutungen bei jüngeren Patienten "
             "sprechen gegen eine hypertensive Ursache – an Gerinnungsstörung, Gefäßmalformation, Tumor oder "
             "Sinusvenenthrombose denken. Akut: Blutdrucksenkung, Gerinnung normalisieren, neurochirurgische Beurteilung bei "
             "Raumforderung und Ventrikeleinbruch."),
         patient="weiblich, 34 Jahre (laut Fallbericht)",
         extra="Kleiner metalldichter Punkt frontal in der Legende nicht erklärt.",
         vielfalt="Erstes Bild zur intrazerebralen Blutung: atypische Lobärblutung bei junger Frau mit Gerinnungsstörung, Schichtserie."),
    dict(pmcid="PMC8456642", fig="Fig3", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Neurologie; Orthopädie; Neurochirurgie; Radiologie",
         modalitaet="MRT der Lendenwirbelsäule, T2-gewichtet, sagittal (links) und axial (rechts)",
         modalitaet_kurz="MRT-LWS", koerperregion="Lendenwirbelsäule (Segment L5/S1)", befund_kurz="Bandscheibenvorfall-L5-S1",
         titel="Bandscheibenvorfall L5/S1 mit Kompression der rechten S1-Wurzel (MRT T2)",
         diagnose="Lumbaler Bandscheibenvorfall L5/S1 mit Kompression der rechten Nervenwurzel S1 (Abbildung aus einer Ischialgie-Studie)",
         beschreibung=(
             "Zweiteilige T2-gewichtete MRT der Lendenwirbelsäule. Links sagittal: die unteren Bandscheiben sind signalgemindert "
             "(dehydriert); im Segment L5/S1 wölbt sich Bandscheibengewebe nach dorsal in den Spinalkanal und engt den hellen "
             "Liquorraum ein. Rechts axial in Höhe L5/S1: dunkle Bandscheibe mit dorsalem Vorfall, der den Duralsack mit den hellen "
             "Nervenwurzeln verdrängt; laut Legende wird die rechte S1-Wurzel komprimiert. Keine Beschriftungen im Bild."),
         lernhinweise=(
             "Ein Vorfall L5/S1 komprimiert meist die Wurzel S1: Schmerz und Hypästhesie an Fußaußenrand/Fußsohle, Schwäche der "
             "Plantarflexion (Zehenspitzengang), abgeschwächter Achillessehnenreflex, positives Lasègue-Zeichen. Bildgebung nur "
             "bei Warnzeichen (Parese, Kauda-Syndrom, Tumor-/Infektverdacht) oder Therapieversagen nach etwa 6 Wochen; ein "
             "Kauda-Syndrom ist ein Notfall."),
         patient="unbekannt",
         vielfalt="Typischer Fall eines Vorfalls L5/S1 in zwei Ebenen (sagittal und axial)."),
    dict(pmcid="PMC4653233", fig="Fig5", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Rheumatologie; Orthopädie; Radiologie",
         modalitaet="Röntgen der Halswirbelsäule seitlich (links) und Beckenübersicht a.p. (rechts)",
         modalitaet_kurz="Roentgen-HWS-Becken", koerperregion="Halswirbelsäule und Becken (Iliosakralgelenke)",
         befund_kurz="Bambusstab-HWS-Sakroiliitis",
         titel="Spondylitis ankylosans: Bambusstab-HWS und ankylosierte Iliosakralgelenke (Röntgen)",
         diagnose="Axiale Spondyloarthritis (Spondylitis ankylosans, Morbus Bechterew) mit Bambusstabwirbelsäule (Fallserie)",
         beschreibung=(
             "Zweiteilige Röntgenabbildung. Links Halswirbelsäule seitlich: die Wirbelkörper sind über durchgehende, schlanke "
             "Knochenspangen an den Vorderkanten verbunden (Syndesmophyten), Zwischenwirbelräume und Wirbelgelenke erscheinen "
             "knöchern überbrückt – die HWS wirkt wie ein starrer „Bambusstab“. Rechts Beckenübersicht a.p.: beide "
             "Iliosakralgelenke sind nicht mehr als Gelenkspalt abgrenzbar (knöcherne Ankylose), die Hüftgelenke sind erhalten. "
             "Unten rechts ein angeschnittener Abbildungsbuchstabe; keine Patientendaten."),
         lernhinweise=(
             "Leitsymptom der axialen Spondyloarthritis ist der entzündliche Rückenschmerz junger Erwachsener (Beginn < 45 Jahre, "
             "nächtlich, Besserung bei Bewegung); HLA-B27 in etwa 90 %. Frühzeichen ist die Sakroiliitis (MRT: Knochenmarködem), "
             "spät folgen Syndesmophyten und Bambusstab. Komplikationen: Wirbelsäulenfrakturen nach Bagatelltrauma, Uveitis "
             "anterior; Therapie Bewegung, NSAR, TNF- bzw. IL-17-Blocker."),
         patient="männlich, 52 Jahre (laut Fallserie)",
         vielfalt="Typischer Spätbefund mit Ankylose von HWS und Iliosakralgelenken nach über 20 Jahren Krankheitsdauer."),
    dict(pmcid="PMC6791616", fig="F3", art="foto", geprueft=G_EINZELN,
         fachgebiet="Pathologie; Gastroenterologie; Onkologie",
         modalitaet="Histologie, HE-Färbung, Duodenalbiopsie (mittlere Vergrößerung)",
         modalitaet_kurz="Histologie-HE", koerperregion="Duodenum (Schleimhaut)", befund_kurz="Zottenatrophie-Zoeliakie",
         titel="Zottenatrophie mit intraepithelialer Lymphozytose (Duodenalbiopsie, HE)",
         diagnose=("Zöliakie-Phänotyp nach Immuncheckpoint-Inhibitor-Therapie (Pembrolizumab) bei bis dahin unbekannter "
                   "Zöliakie-Anamnese (Fallbericht)"),
         beschreibung=(
             "Histologischer Schnitt einer Duodenalbiopsie in HE-Färbung. Statt schlanker, fingerförmiger Zotten zeigt die "
             "Oberfläche nur plumpe, verkürzte und verbreiterte Zottenreste (Zottenatrophie). Die Lamina propria ist dicht von "
             "Lymphozyten und Plasmazellen durchsetzt und verbreitert; im Oberflächenepithel liegen auffallend viele kleine, "
             "dunkle Kerne intraepithelialer Lymphozyten. In der Tiefe angeschnittene Krypten mit Becherzellen; oben weißer "
             "Hintergrund."),
         lernhinweise=(
             "Histologische Trias der Zöliakie: intraepitheliale Lymphozytose (> 25/100 Epithelzellen), Kryptenhyperplasie, "
             "Zottenatrophie (Marsh-Oberhuber 3). Diagnostik unter glutenhaltiger Kost: Transglutaminase-IgA plus Gesamt-IgA, "
             "dann Duodenalbiopsien. DD der Zottenatrophie: Medikamente (Olmesartan, Checkpoint-Inhibitoren), Lambliasis, CVID, "
             "tropische Sprue, Morbus Whipple."),
         patient="männlich, 79 Jahre (laut Fallbericht)",
         vielfalt="Erstes Histologiebild zur Zöliakie; Besonderheit: Manifestation unter Immuntherapie (DD medikamentöse Enteropathie)."),
    dict(pmcid="PMC10463833", fig="Fig1", art="foto", geprueft=G_EINZELN,
         fachgebiet="Nephrologie; Pathologie; Rheumatologie",
         modalitaet="Histologie, PAS-Färbung, Nierenbiopsie (Glomerulus, starke Vergrößerung, Maßstab 50 µm)",
         modalitaet_kurz="Histologie-PAS", koerperregion="Niere (Glomerulus)", befund_kurz="Halbmond-Glomerulonephritis-ANCA",
         titel="Rasch progrediente Glomerulonephritis: zellulärer Halbmond im Glomerulus (PAS)",
         diagnose="Nekrotisierende Halbmond-Glomerulonephritis bei MPO-ANCA-assoziierter Vaskulitis nach COVID-19 (Fallbericht)",
         beschreibung=(
             "PAS-gefärbter Schnitt einer Nierenbiopsie mit einem großen Glomerulus in der Bildmitte (Maßstab 50 µm rechts "
             "unten). Der Kapselraum ist großenteils von einem zellreichen, halbmondförmigen Proliferat aus Epithelzellen und "
             "Fasermaterial ausgefüllt (Halbmond), das das Kapillarkonvolut nach links oben drängt; der schwarze Pfeil weist laut "
             "Legende auf den Befund. Die Bowman-Kapsel ist als kräftig PAS-positive, magentafarbene Linie zu sehen. Ringsum "
             "Tubuli, links oben einer mit PAS-positivem Zylinder, und ein lymphozytäres interstitielles Infiltrat."),
         lernhinweise=(
             "Halbmonde in > 50 % der Glomeruli kennzeichnen die rasch progrediente Glomerulonephritis (RPGN): "
             "Nierenfunktionsverlust in Tagen bis Wochen, nephritisches Sediment (Akanthozyten, Erythrozytenzylinder). "
             "Immunfluoreszenz: linear (Anti-GBM), granulär (Immunkomplex, z. B. Lupus, IgA) oder pauci-immun (ANCA-Vaskulitis). "
             "Notfall: Steroidstoß plus Rituximab bzw. Cyclophosphamid, ggf. Plasmapherese."),
         patient="weiblich, 67 Jahre (laut Fallbericht)",
         vielfalt="Erstes Bild zur Glomerulonephritis: typischer zellulärer Halbmond bei pauci-immuner (MPO-ANCA-)Vaskulitis."),
    dict(pmcid="PMC10594721", fig="Fig1", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Endokrinologie; Neurochirurgie; Radiologie; Hämatologie",
         modalitaet="MRT der Sellaregion, T1-gewichtet nach Kontrastmittel, koronar (A) und sagittal (B)",
         modalitaet_kurz="MRT-Kopf", koerperregion="Sellaregion (Hypophyse)", befund_kurz="Hypophysenmakroadenom",
         titel="Hypophysenmakroadenom mit suprasellärer Ausdehnung (MRT T1 mit Kontrastmittel)",
         diagnose=("Hypophysenmakroadenom (2 × 1,9 × 1,5 cm); später Hypophysenapoplexie unter BTK-Inhibitor-Therapie einer CLL "
                   "(Fallbericht; Bild vor der Apoplexie)"),
         beschreibung=(
             "Kontrastverstärkte T1-gewichtete MRT in zwei Ebenen. A (koronar): in der Sella turcica eine rundliche, mäßig "
             "kontrastmittelaufnehmende Raumforderung (roter Pfeil), die nach oben über das Diaphragma sellae hinaus in Richtung "
             "Chiasma opticum reicht; darüber Seitenventrikel und Großhirn. B (sagittal): dieselbe Raumforderung in der "
             "erweiterten Sella mit suprasellärem Anteil unter dem dritten Ventrikel (roter Pfeil), davor die Keilbeinhöhle. Laut "
             "Legende 2 × 1,9 × 1,5 cm; im Bild nur Orientierungsbuchstaben."),
         lernhinweise=(
             "Makroadenom = Hypophysenadenom ≥ 1 cm: Symptome durch Raumforderung (bitemporale Hemianopsie, Kopfschmerz), "
             "Hormonausfall (Hypopituitarismus) oder Hormonexzess (Prolaktin, GH, ACTH). Basisdiagnostik: Gesichtsfeld, "
             "Prolaktin, IGF-1, Kortisol, TSH/fT4, Gonadotropine. Die Hypophysenapoplexie (Einblutung) ist ein Notfall mit "
             "plötzlichem Kopfschmerz, Sehstörung und Nebenniereninsuffizienz – sofort Hydrocortison."),
         patient="unbekannt",
         vielfalt="Erstes Bild zum Hypophysenadenom: typisches Makroadenom mit suprasellärer Ausdehnung in zwei Ebenen."),
    dict(pmcid="PMC8540565", fig="medicina-57-01080-f001", art="foto", geprueft=G_EINZELN,
         fachgebiet="Dermatologie; Immunologie",
         modalitaet="Klinisches Farbfoto (Rücken)", modalitaet_kurz="Hautfoto", koerperregion="Rücken",
         befund_kurz="Pemphigus-vulgaris",
         titel="Pemphigus vulgaris: schlaffe Blasen und verkrustete Erosionen am Rücken",
         diagnose="Pemphigus vulgaris (Abbildung aus einer Übersichtsarbeit)",
         beschreibung=(
             "Klinisches Farbfoto eines Rückenausschnitts bei mittelbraunem Hauttyp. Zentral und unten großflächige, "
             "unregelmäßig begrenzte, teils konfluierende Erosionen mit hellrotem, nässendem Grund, bedeckt von braun-schwarzen, "
             "hämorrhagischen Krusten; am Rand weißliche Epidermisfetzen als Reste eingerissener, schlaffer Blasen. Verstreut "
             "weitere kleine verkrustete Läsionen, rechts oben einzelne dunkle Papeln bzw. Krusten. Übrige Haut intakt, einzelne "
             "Haare im Bild, kein Gesicht."),
         lernhinweise=(
             "Pemphigus vulgaris: intraepidermale Blasen durch Autoantikörper gegen Desmoglein 3 (und 1) – schlaffe, leicht "
             "platzende Blasen, großflächige Erosionen, positives Nikolski-Zeichen, fast immer Mundschleimhautbefall. Abgrenzung "
             "zum bullösen Pemphigoid (subepidermal, pralle Blasen, Juckreiz, ältere Patienten). Diagnose: Histologie plus "
             "direkte Immunfluoreszenz; Therapie systemische Steroide und Rituximab."),
         patient="unbekannt",
         vielfalt="Erstes Bild zu blasenbildenden Autoimmundermatosen: Erosionen und Krusten am Rücken bei dunklerem Hauttyp."),
    dict(pmcid="PMC6142763", fig="fig1", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Geburtshilfe; Gynäkologie; Radiologie",
         modalitaet="Transabdominale Sonographie, Sagittalschnitte (a, b) in der 19. Schwangerschaftswoche",
         modalitaet_kurz="Sono-Schwangerschaft", koerperregion="Unterbauch (Uterus, Zervix, Harnblase)",
         befund_kurz="Placenta-praevia-totalis",
         titel="Placenta praevia totalis im transabdominalen Ultraschall (19. SSW)",
         diagnose="Placenta praevia totalis (Fallbericht: inkarzerierter Uterus mit scheinbar kurzer Zervix)",
         beschreibung=(
             "Zwei transabdominale sagittale Ultraschallbilder mit englischen Beschriftungen. a: links oben der Fet, rechts oben "
             "die Harnblase; die Plazenta („PLACENTA“) liegt als homogen echoreiches Gewebe am unteren Uterinsegment und bedeckt "
             "den Bereich des inneren Muttermunds (Orientierung „Superior“/„Inferior“). b: Harnblase oben, darunter die Plazenta "
             "(gelber Pfeil) vor dem Untersucherfinger in der Vagina („finger“, Pfeilspitzen) und dem äußeren Muttermund "
             "(„external os“). Keine Patientendaten im Bild."),
         lernhinweise=(
             "Placenta praevia: Plazenta liegt ganz oder teilweise über dem inneren Muttermund; Leitsymptom ist die schmerzlose "
             "vaginale Blutung im 3. Trimenon – keine digitale Untersuchung vor Ausschluss per Ultraschall (transvaginal sicher). "
             "Eine tiefe Lage im 2. Trimenon wandert oft noch nach kranial (Kontrolle um 32 SSW); bei persistierender Praevia "
             "Sectio, an Plazenta accreta denken (Zustand nach Sectio)."),
         patient="weiblich, 26 Jahre, 19. SSW (laut Fallbericht)",
         extra="Englische Beschriftungen, Pfeil und Pfeilspitzen aus der Originalabbildung.",
         vielfalt="Erstes Bild zur Placenta praevia: frühe Schwangerschaft (19. SSW), Besonderheit inkarzerierter Uterus."),
    dict(pmcid="PMC4549350", fig="Fig1", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Pädiatrie; Kinderorthopädie; Radiologie",
         modalitaet="Röntgen Becken a.p. (a) und Lauenstein-/Froschaufnahme (b)", modalitaet_kurz="Roentgen-Becken",
         koerperregion="Becken und Hüftgelenke", befund_kurz="Morbus-Perthes",
         titel="Morbus Perthes: abgeflachter, fragmentierter Hüftkopf (Röntgen a.p. und Lauenstein)",
         diagnose="Morbus Perthes (Legg-Calvé-Perthes-Erkrankung) bei einem Mädchen, Fragmentationsstadium (Abbildung aus einer Fallserie)",
         beschreibung=(
             "Zwei Röntgenaufnahmen eines kindlichen Beckens mit offenen Wachstumsfugen; über dem kleinen Becken projiziert sich "
             "jeweils ein runder, metalldichter Gonadenschutz. a (a.p.): der Hüftkopf links (Bild rechts) ist im Vergleich zur "
             "Gegenseite abgeflacht, verdichtet und unregelmäßig fragmentiert, die Epiphyse niedriger; der rechte Hüftkopf ist "
             "rund. b (Froschstellung): Femora abduziert und außenrotiert, Abflachung und Fragmentation der linken "
             "Femurkopfepiphyse ebenfalls sichtbar. Am rechten Rand von a ein Messmaßstab; laut Legende Fragmentation und "
             "Höhenverlust des lateralen Pfeilers."),
         lernhinweise=(
             "Morbus Perthes = idiopathische avaskuläre Hüftkopfnekrose im Kindesalter (meist 4–8 Jahre, Jungen häufiger): "
             "Hinken, Leisten- oder Knieschmerz, eingeschränkte Abduktion und Innenrotation. Stadien nach Waldenström "
             "(Initial-, Kondensations-, Fragmentations-, Reparationsstadium); prognostisch wichtig sind die Höhe des lateralen "
             "Pfeilers und das Erkrankungsalter. DD Coxitis fugax, Epiphyseolysis capitis femoris, septische Arthritis."),
         patient="weiblich, Kind (Alter nicht angegeben)",
         extra=KIND + (" Seitenangabe beruht auf der Bildsichtung (Legende ohne Seite) – bitte ärztlich prüfen. Gonadenschutz "
                       "im Bild."),
         vielfalt="Erstes Bild zum Morbus Perthes: Mädchen (seltener betroffen), Fragmentationsstadium in zwei Projektionen."),
    dict(pmcid="PMC11098208", fig="F5", art="foto", geprueft=G_EINZELN,
         fachgebiet="Rheumatologie; Innere Medizin; Orthopädie",
         modalitaet="Klinische Farbfotos (Collage A/B): rechter Fuß von dorsal, vor und nach Therapie",
         modalitaet_kurz="Hautfoto", koerperregion="Rechter Fuß (Großzehengrundgelenk)", befund_kurz="Gicht-Podagra-Tophus",
         titel="Podagra mit Tophus am rechten Großzehengrundgelenk – vor und nach einem Jahr Therapie",
         diagnose="Chronische Gicht mit Podagra und Tophus am rechten Großzehengrundgelenk (Fallserie; B nach 1 Jahr Therapie)",
         beschreibung=(
             "Zweiteilige Fotocollage des rechten Fußes von oben, aufgenommen in häuslicher Umgebung (Boden, Hausschuh, "
             "Sitzbezug). A: das Großzehengrundgelenk ist medial deutlich geschwollen und vorgewölbt, darüber eine kräftige, "
             "livide-rote, glänzende Rötung, die auf den Fußrücken ausstrahlt (laut Legende sichtbare Tophusablagerung). B: "
             "derselbe Fuß nach einem Jahr medikamentöser Therapie – Schwellung und Rötung zurückgebildet, nur noch leichte "
             "Prominenz und kleine rötliche Punkte; der Fuß steht auf einem Hausschuh. Keine Gesichter, nur die Buchstaben A/B."),
         lernhinweise=(
             "Der akute Gichtanfall (Podagra) beginnt oft nachts mit stärksten Schmerzen, Schwellung und Rötung des "
             "Großzehengrundgelenks; Auslöser Alkohol, purinreiche Kost, Diuretika. Diagnose: negativ doppelbrechende "
             "Uratnadeln im Punktat, Harnsäure im Anfall oft normal. Anfall: NSAR, Colchicin oder Steroide; langfristig "
             "Harnsäuresenkung (Ziel < 6 mg/dl) bei Tophi oder häufigen Anfällen. DD septische Arthritis, Erysipel."),
         patient="unbekannt (Fallserie zu Gichttophi)",
         extra="Verlaufsbild desselben Patienten (A/B) – der Therapieverlauf ist Lernziel. Private Umgebung im Hintergrund, nicht identifizierend.",
         vielfalt="Erstes Bild zur Gicht: klinisches Podagra mit Verlauf nach Harnsäuresenkung."),
    dict(pmcid="PMC7490313", fig="Fig2", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Angiologie; Intensivmedizin; Radiologie",
         modalitaet="Ultraschall (B-Bild) im Querschnitt der rechten Leiste, Kompressionssonographie-Protokoll",
         modalitaet_kurz="Sono-Gefaesse", koerperregion="Rechte Leiste (V. femoralis, A. femoralis superficialis)",
         befund_kurz="Tiefe-Beinvenenthrombose-V-femoralis",
         titel="Tiefe Beinvenenthrombose: Thrombus in der V. femoralis (Ultraschall quer)",
         diagnose="Tiefe Beinvenenthrombose der rechten V. femoralis bei einem Traumapatienten auf der Intensivstation (Studienabbildung)",
         beschreibung=(
             "Ultraschall-B-Bild im Querschnitt der rechten Leiste im Hochformat, ohne Geräteeinblendungen. In der Bildmitte die "
             "rundliche, echoarme V. femoralis („a“), in deren Lumen wandständiges, etwas echoreicheres Material liegt "
             "(Thrombus, zwei weiße Pfeile); links daneben die A. femoralis superficialis („b“). Oberhalb Haut, Subkutis und "
             "Faszien als helle Linien. Die Kompressionsprüfung selbst ist nicht dokumentiert (Einzelbild)."),
         lernhinweise=(
             "Hauptkriterium der TVT in der Kompressionssonographie ist die fehlende Komprimierbarkeit der Vene unter "
             "Schallkopfdruck (die Arterie bleibt rund); frische Thromben sind oft echoarm, die Vene ist erweitert. Vorgehen nach "
             "Wells-Score und D-Dimer; Therapie Antikoagulation (DOAK oder niedermolekulares Heparin) für mindestens 3 Monate. "
             "Komplikationen: Lungenembolie, postthrombotisches Syndrom."),
         patient="unbekannt (Traumapatient auf der Intensivstation)",
         extra="Beschriftungen a/b und Pfeile aus der Originalabbildung.",
         vielfalt="Erstes Bild zur tiefen Beinvenenthrombose: Querschnitt mit wandständigem Thrombus (keine Kompressionsserie)."),
    dict(pmcid="PMC9421948", fig="1", label="Figure 1", art="foto", geprueft=G_EINZELN,
         fachgebiet="Hämatologie; Onkologie; Labormedizin",
         modalitaet=("Collage A–F: Blut- bzw. Knochenmarkausstriche (panoptische Färbung, Ölimmersion) und "
                     "Knochenmarkhistologie in HE (E)"),
         modalitaet_kurz="Blutausstrich", koerperregion="Blut und Knochenmark", befund_kurz="AML-Auerstaebchen",
         titel="Akute myeloische Leukämie: Blasten mit Auerstäbchen (Ausstrich und Knochenmark)",
         diagnose="Akute myeloische Leukämie (AML) mit CSF3R-Mutation; Auerstäbchen in Blasten, Neutrophilen und Monozyten (Fallbericht)",
         beschreibung=(
             "Sechsteilige Collage. A–C: große unreife Zellen (Blasten) mit hohem Kern-Plasma-Verhältnis, feinem Chromatin, teils "
             "Nukleolen und blau-grauem Zytoplasma; Sternchen und Pfeile markieren feine, rötliche, stäbchenförmige Einschlüsse "
             "im Zytoplasma (Auerstäbchen). D: segmentkernige Granulozyten, einer (Sternchen) laut Legende mit Auerstäbchen. E: "
             "Knochenmarkhistologie in HE mit dichtem, monotonem Zellinfiltrat und zwei Fettvakuolen. F: Übersicht mit "
             "zahlreichen Blasten zwischen Erythrozyten. Im Bild nur Buchstaben und Markierungen."),
         lernhinweise=(
             "Auerstäbchen (Kondensate azurophiler, MPO-positiver Granula) beweisen die myeloische Linie einer akuten Leukämie; "
             "AML ab 20 % Blasten in Blut oder Knochenmark (bei definierenden genetischen Veränderungen auch darunter). Bündel "
             "von Auerstäbchen (Faggot-Zellen) sprechen für eine Promyelozytenleukämie – Notfall wegen DIC. Klinik: Anämie, "
             "Infekte, Blutungen; Diagnostik mit Zytologie, Immunphänotypisierung, Zyto- und Molekulargenetik."),
         patient="unbekannt",
         extra="Sternchen, Pfeile und Buchstaben aus der Originalabbildung; Auerstäbchen sind fein – für Quizfragen ggf. Ausschnittvergrößerung.",
         vielfalt="Erstes Bild zur akuten Leukämie; ergänzt die PBC-Normalzellen und unreifen Granulozyten um Blasten mit Auerstäbchen."),
    dict(pmcid="PMC9234059", fig="1", label="Figure 1", art="foto", geprueft=G_EINZELN, schwaerzen=[(395, 0, 709, 20)],
         fachgebiet="Gynäkologie und Geburtshilfe; Radiologie; Notfallmedizin",
         modalitaet="Sonographie mit Power-Doppler (Foto des Gerätebildschirms), Adnexregion",
         modalitaet_kurz="Sono-Doppler", koerperregion="Unterbauch (Adnexe)", befund_kurz="Ovarialtorsion-Whirlpool-Zeichen",
         titel="Ovarialtorsion: Whirlpool-Zeichen des verdrehten Gefäßstiels (Doppler-Sonographie)",
         diagnose="Akute Ovarialtorsion bei Ovarialthekom in der Schwangerschaft (Fallbericht)",
         beschreibung=(
             "Foto eines Ultraschallbildschirms (leichtes Moiré) mit Geräte-Einblendungen am linken und rechten Rand; die "
             "Kopfzeile mit Klinikname und Datum wurde geschwärzt. Im konvexen Schallfenster liegt eine Adnexraumforderung; im "
             "Doppler-Fenster (Kasten) stellt sich der Gefäßstiel als runde, spiralig eingedrehte Struktur mit kreisförmigem "
             "Doppler-Signal dar („Whirlpool-Zeichen“, rosa Pfeil). Umgebend echoarmes, inhomogenes Gewebe; Bildqualität mäßig."),
         lernhinweise=(
             "Ovarialtorsion: plötzlicher, einseitiger Unterbauchschmerz mit Übelkeit, meist bei vergrößertem Ovar (Zyste, "
             "Tumor, Stimulation, Schwangerschaft). Das Whirlpool-Zeichen ist spezifisch; erhaltener Doppler-Fluss schließt eine "
             "Torsion nicht aus. Notfall-Laparoskopie mit organerhaltender Detorquierung; DD Extrauteringravidität, "
             "Appendizitis, rupturierte Zyste."),
         patient="weiblich, 35 Jahre, schwanger (laut Fallbericht)",
         extra=("Kopfzeile mit Klinikname und Untersuchungsdatum geschwärzt (eingebrannte Daten). Foto eines Bildschirms mit "
                "Moiré; übrige Einblendungen sind technische Geräteparameter."),
         vielfalt="Erstes Bild zur Ovarialtorsion: Whirlpool-Zeichen im Doppler bei einer Schwangeren mit Ovarialtumor."),
    # Weitere Kandidaten über die PubMed-Suche (MCP) gefunden, da Open-i am 19.12. zeitweise nur eine HTML-Wartungsseite
    # lieferte; Lizenz und Abbildung wie oben live im PMC-OA-Bestand (S3) geprüft.
    dict(pmcid="PMC9250664", fig="F1", art="roentgen", geprueft=G_EINZELN,
         fachgebiet="Gastroenterologie; Viszeralchirurgie; Radiologie",
         modalitaet="Abdomensonographie (B-Bild), Gallenblase im Quer- und Längsschnitt (zwei Bilder)",
         modalitaet_kurz="Sono-Abdomen", koerperregion="Rechter Oberbauch (Gallenblase)", befund_kurz="Akute-Cholezystitis-Wandverdickung",
         titel="Akute Cholezystitis: verdickte Gallenblasenwand ohne Steine (Ultraschall)",
         diagnose="Akute akalkulöse Cholezystitis nach COVID-19-Impfung (Fallbericht)",
         beschreibung=(
             "Zwei Ultraschallbilder des rechten Oberbauchs mit grünlichem Farbstich (Beschriftung „GALLBLADDER“). Links die "
             "Gallenblase im Querschnitt mit deutlich verdickter, echoreicher, geschichteter Wand; die Wanddicke ist mit "
             "Messkreuzen auf 0,77 cm vermessen (Einblendung unten links). Rechts die Gallenblase im Längsschnitt unter der Leber, "
             "ebenfalls mit verdickter Wand und echofreiem Lumen. Konkremente mit Schallschatten sind nicht zu erkennen. Am Rand "
             "nur technische Geräteeinblendungen."),
         lernhinweise=(
             "Sonographische Zeichen der akuten Cholezystitis: Wandverdickung > 3 mm (oft geschichtet), "
             "Gallenblasenhydrops, pericholezystische Flüssigkeit, sonographisches Murphy-Zeichen; meist mit Steinen (Steine "
             "mit dorsalem Schallschatten). Die akalkulöse Form tritt bei Schwerkranken (Intensivstation, Sepsis, Verbrennung) "
             "auf und hat eine höhere Komplikationsrate. Therapie: Antibiose und frühe Cholezystektomie bzw. Drainage."),
         patient="männlich, 29 Jahre (laut Fallbericht)",
         extra="Messkreuze, Beschriftungen und grünlicher Farbstich aus der Originalabbildung.",
         vielfalt="Erstes Bild zur akuten Cholezystitis: akalkulöse Form mit Wandverdickung (ohne Gallensteine)."),
    dict(pmcid="PMC4198260", fig="F0001", art="foto", geprueft=G_EINZELN,
         fachgebiet="Urologie; Nephrologie; Radiologie",
         modalitaet="A: Röntgen-Abdomenübersicht (Leeraufnahme, abfotografiert); B: Foto der operativ entfernten Steine",
         modalitaet_kurz="Roentgen-Abdomen", koerperregion="Nieren beidseits", befund_kurz="Ausgusssteine-beidseits",
         titel="Beidseitige Nierenbeckenausgusssteine (Röntgen-Leeraufnahme und Steinpräparat)",
         diagnose="Beidseitige komplette Nierenbeckenausgusssteine (Korallensteine) (Fallbericht)",
         beschreibung=(
             "Zweiteilige Abbildung. A: Abdomen-Leeraufnahme (vom Leuchtkasten abfotografiert, bläulicher Farbton) mit "
             "beidseits großen, verzweigten, kalkdichten Konkrementen, die Nierenbecken und Kelche wie ein Ausguss füllen "
             "(Korallen- bzw. Ausgusssteine); dazwischen die Lendenwirbelsäule, darunter Darmgas. B: auf grünem OP-Tuch mehrere "
             "braune, korallenartig verzweigte Steinfragmente nach offener Operation neben einem metallenen Wundhaken als "
             "Größenvergleich. Keine Patientendaten im Bild."),
         lernhinweise=(
             "Ausgusssteine bestehen meist aus Struvit (Magnesium-Ammonium-Phosphat) und entstehen bei chronischen Infektionen "
             "mit ureasebildenden Keimen (Proteus, Klebsiella); sie verursachen oft nur Flankenschmerz, Hämaturie und "
             "rezidivierende Harnwegsinfekte. Standarddiagnostik bei Koliken ist die Low-Dose-Nativ-CT; Therapie bei "
             "Ausgusssteinen perkutane Nephrolithotomie, Infektsanierung und Steinanalyse."),
         patient="weiblich, 50 Jahre (laut Fallbericht)",
         extra="Röntgenbild vom Leuchtkasten abfotografiert (Farbstich, Spiegelungen); Buchstaben A/B aus der Originalabbildung.",
         vielfalt="Erstes Bild zur Urolithiasis: ausgeprägter beidseitiger Befund (Ausgusssteine) statt Harnleiterstein."),
    dict(pmcid="PMC11543994", fig="F1", art="foto", geprueft=G_EINZELN, schwaerzen=[(478, 14, 537, 62), (693, 14, 772, 62)],
         fachgebiet="Neurochirurgie; Neurologie; Radiologie",
         modalitaet="MRT des Kopfes, T1-gewichtet nach Kontrastmittel, axial (A), sagittal (B) und koronar (C)",
         modalitaet_kurz="MRT-Kopf", koerperregion="Gehirn (Konvexität, frontoparietal)", befund_kurz="Meningeom-Konvexitaet",
         titel="Riesiges Konvexitätsmeningeom: homogen kontrastmittelaufnehmender Tumor (MRT T1 mit Kontrastmittel)",
         diagnose="Riesiges Konvexitätsmeningeom, präoperativ embolisiert und reseziert (Fallbericht)",
         beschreibung=(
             "Drei kontrastverstärkte T1-gewichtete MRT-Schnitte (A axial, B sagittal, C koronar). Unter der Schädelkalotte liegt "
             "ein sehr großer, breitbasig der Dura anliegender, scharf begrenzter Tumor, der kräftig und weitgehend homogen "
             "Kontrastmittel aufnimmt; er verdrängt das Hirngewebe deutlich und komprimiert das Ventrikelsystem. Die Grenzfläche "
             "zwischen Tumor und Hirn ist glatt (extraaxiale Lage). Technische Beschriftungen bzw. Klinikname oben rechts in B "
             "und C wurden geschwärzt; ein grauer Balken oben in B stammt aus der Originalabbildung."),
         lernhinweise=(
             "Meningeome sind die häufigsten primären intrakraniellen Tumoren (meist benigne, Frauen häufiger): extraaxial, "
             "breitbasig an der Dura, homogen kontrastmittelaufnehmend, oft mit „dural tail“ und Hyperostose der Kalotte. "
             "Kleine asymptomatische Meningeome werden beobachtet, symptomatische (Kopfschmerz, Krampfanfall, Sehstörung) "
             "operiert; sehr gefäßreiche Tumoren können vorher embolisiert werden."),
         patient="weiblich, 24 Jahre (laut Fallbericht)",
         extra=("Beschriftungen (u. a. Klinikname) oben rechts in Panel B und C geschwärzt; grauer Balken oben in B bereits in "
                "der Originalabbildung (dort unkenntlich gemacht)."),
         vielfalt="Erstes Bild zum Meningeom: Extrembeispiel (Riesenmeningeom bei junger Frau) in drei Ebenen."),
    dict(pmcid="PMC11399459", fig="F1", art="foto", geprueft=G_EINZELN,
         fachgebiet="Rheumatologie; Innere Medizin; Orthopädie",
         modalitaet="Klinische Farbfotos (Collage A/B): beide Hände von palmar (A) und dorsal (B)",
         modalitaet_kurz="Hautfoto", koerperregion="Beide Hände", befund_kurz="Ulnardeviation-rheumatoide-Arthritis",
         titel="Rheumatoide Arthritis: Ulnardeviation der Finger beider Hände",
         diagnose="Chronische rheumatoide Arthritis mit Ulnardeviation (ulnarem Drift) der Finger beidseits (Fallbericht)",
         beschreibung=(
             "Zweiteilige Fotocollage beider Hände einer älteren Frau auf dunkelblauer Unterlage, kein Gesicht im Bild (rote "
             "Armreifen, bunte Kleidung). A (palmar): die Finger beider Hände weichen in den Fingergrundgelenken deutlich nach "
             "ulnar (zur Kleinfingerseite) ab, die Hohlhände wirken abgeflacht. B (dorsal): ausgeprägte Ulnardeviation der "
             "Langfinger beidseits mit prominenten Fingergrundgelenken, eingesunkenen Zwischenknochenräumen "
             "(Interosseus-Atrophie) und hervortretenden Strecksehnen; faltige, dünne Haut. Akute Rötung oder Schwellung ist "
             "nicht zu erkennen."),
         lernhinweise=(
             "Die Ulnardeviation in den Fingergrundgelenken ist eine typische Spätdeformität der rheumatoiden Arthritis, neben "
             "Schwanenhals- und Knopflochdeformität; früh zeigt sich eine symmetrische Polyarthritis der Grund- und Mittelgelenke "
             "mit Morgensteifigkeit > 30 min. Diagnostik: Rheumafaktor, Anti-CCP, CRP/BSG, Röntgen/Sono (Erosionen); früher "
             "Therapiebeginn mit Methotrexat soll Deformitäten verhindern. DD: Fingerpolyarthrose (Heberden-/Bouchard-Knoten), "
             "Psoriasis-Arthritis, Jaccoud-Arthropathie beim SLE (reponibel)."),
         patient="weiblich, 62 Jahre (laut Fallbericht)",
         extra="Schmuck und Kleidung im Bild, nicht identifizierend; Buchstaben A/B aus der Originalabbildung.",
         vielfalt="Erstes Bild zur rheumatoiden Arthritis: fortgeschrittene Handdeformität (Ulnardeviation) bei dunklerem Hauttyp."),
    dict(pmcid="PMC8378418", fig="FIG1", art="foto", geprueft=G_EINZELN, schwaerzen=[(0, 0, 750, 5)],
         fachgebiet="Kardiologie; Nephrologie; Notfallmedizin",
         modalitaet="12-Kanal-EKG (3 × 4 Ableitungen plus Rhythmusstreifen V1, II, V5) auf rosa Millimeterpapier",
         modalitaet_kurz="EKG-12-Kanal", koerperregion="Herz", befund_kurz="Hyperkaliaemie-zeltfoermige-T-Wellen",
         titel="Hyperkaliämie: zeltförmige T-Wellen, AV-Block I° und breite QRS-Komplexe (12-Kanal-EKG)",
         diagnose=("Schwere Hyperkaliämie (Serumkalium initial über 8 mmol/l) mit AV-Block I. Grades, passagerem "
                   "Linksschenkelblock und zeltförmigen T-Wellen (Fallbericht)"),
         beschreibung=(
             "12-Kanal-EKG auf rosa Millimeterpapier mit drei Zeilen à vier Ableitungen und drei Rhythmusstreifen (V1, II, V5); "
             "am Zeilenanfang die Eichzacken. Sinusrhythmus um 100/min mit P-Wellen vor den QRS-Komplexen; die QRS-Komplexe "
             "sind deutlich verbreitert (Linksschenkelblock-Konfiguration mit tiefen S-Zacken in V1–V3). Auffallend sind sehr "
             "hohe, spitze, schmalbasige und symmetrische T-Wellen vor allem in V2–V4 („zeltförmig“). Laut Legende PQ-Zeit "
             "222 ms (AV-Block I°) und QRS 174 ms. Ein abgeschnittener Kopfzeilenrest am oberen Rand wurde geschwärzt."),
         lernhinweise=(
             "EKG-Stufen der Hyperkaliämie: hohe, spitze T-Wellen → PQ-Verlängerung und P-Abflachung → QRS-Verbreiterung → "
             "Sinuswellen-Muster, Kammerflimmern oder Asystolie; das EKG korreliert nur grob mit dem Kaliumwert. Bei EKG-"
             "Veränderungen sofort Calciumgluconat i. v. (Membranstabilisierung), dann Insulin-Glukose, β2-Mimetika, "
             "Kaliumelimination (Diuretika, Binder, Dialyse). Pseudohyperkaliämie (Hämolyse) ausschließen."),
         patient="weiblich, 48 Jahre (laut Fallbericht)",
         extra="Oberer Bildrand (abgeschnittene, unleserliche Kopfzeile) 5 px hoch geschwärzt.",
         vielfalt="Erstes EKG zur Hyperkaliämie: ausgeprägtes Bild mit zeltförmigen T-Wellen plus Leitungsstörungen (AV-Block I°, LSB)."),
    dict(pmcid="PMC13349365", fig="FIG1", art="foto", geprueft=G_EINZELN,
         fachgebiet="Hämatologie; Innere Medizin; Infektiologie",
         modalitaet="Peripherer Blutausstrich, Wright-Giemsa-Färbung, 1000× (Foto des Mikroskopbildes)",
         modalitaet_kurz="Blutausstrich", koerperregion="Peripheres Blut", befund_kurz="Sichelzellen-HbSS",
         titel="Sichelzellkrankheit: zahlreiche Sichelzellen im Blutausstrich",
         diagnose=("Sichelzellkrankheit (HbSS) bei einem jungen Mann mit Zustand nach Splenektomie; aplastische Krise durch "
                   "Parvovirus B19 (Fallbericht)"),
         beschreibung=(
             "Peripherer Blutausstrich in Wright-Giemsa-Färbung, offenbar vom Bildschirm bzw. Okular abfotografiert (leichte "
             "Unschärfe, Randabschattung). Zwischen vielen runden, blassrosa Erythrozyten liegen zahlreiche langgestreckte, "
             "sichel- bis spindelförmige, kräftiger gefärbte Erythrozyten (Sichelzellen, Drepanozyten). Links oben ein "
             "Leukozyt mit bohnenförmigem, violettem Kern; verstreut kleine violette Punkte (Thrombozyten). Laut Legende keine "
             "Fragmentozyten."),
         lernhinweise=(
             "Sichelzellen entstehen durch Polymerisation von HbS bei Sauerstoffmangel; folgen Vaso-Okklusion (Schmerzkrisen, "
             "akutes Thoraxsyndrom, Milzinfarkte bis zur Autosplenektomie) und chronische Hämolyse. Diagnose: "
             "Hb-Elektrophorese/HPLC. Plötzlicher Hb-Abfall mit fehlenden Retikulozyten spricht für eine aparegenerative "
             "(aplastische) Krise durch Parvovirus B19; bei Asplenie Impfungen und Infektprophylaxe beachten."),
         patient="männlich, 22 Jahre (laut Fallbericht)",
         extra="Foto eines Mikroskop- bzw. Bildschirmbildes mit eingeschränkter Schärfe.",
         vielfalt="Erstes Bild zur Sichelzellkrankheit: typischer HbSS-Ausstrich mit vielen Sichelzellen."),
]


def _autoren_kurz(a: dict) -> str:
    au = [f"{s} {''.join(w[0] for w in re.split(r'[ .-]+', g) if w)}".strip() for s, g in a["autoren"]]
    return (", ".join(au[:6]) + (", et al." if len(au) > 6 else "")) if au else "unbekannt"


def main(alle: bool = False):
    """AUSWAHL verarbeiten. Einträge, deren Staging-Datei schon im Manifest steht, bleiben unverändert (sonst würden
    Abrufdatum in ``hinweise`` und die Reihenfolge neu geschrieben); ``--alle`` prüft und schreibt alle neu."""
    datum = time.strftime("%d.%m.%Y")
    m = kt.Manifest(KEY)
    vorhanden = {r["staging_datei"] for r in m.entries() if Path(r["staging_datei"]).exists()}
    n = 0
    for e in AUSWAHL:
        a = artikel(e["pmcid"])                      # Lizenz des Artikels live prüfen
        liz, grund = lizenz(a)
        f = abbildung(a, e["fig"])
        stem = f"{e['pmcid']}_{kt.slug(f['label'] or f['id'], 20)}"
        if not alle and any(str(STAGING / f"{stem}{x}") in vorhanden for x in (".jpg", ".png")):
            print(f"{stem}: bereits im Manifest – unverändert")
            continue
        if not liz or FREMDRECHTE.search(f["caption"] + " " + f["attrib"] + " " + f["permissions"]):
            print(f"{stem}: VERWORFEN – {grund if not liz else 'Hinweis auf Fremdrechte'}")
            for ext in (".png", ".jpg"):
                m.remove(str(STAGING / f"{stem}{ext}"))
            continue
        src = fig_datei(a, f)
        key = next(k for k in a["keys"] if Path(k).name == src.name)
        dst, notiz = aufbereiten(src, stem, e["art"], schwaerzen=e.get("schwaerzen"))
        lab = e.get("label") or f["label"] or f["id"]   # optional lesbares Label für Textfelder (z. B. „Figure 1“)
        erster = a["autoren"][0][0] if a["autoren"] else "unbekannt"
        etal = " et al." if len(a["autoren"]) > 1 else ""
        bearb = not notiz.startswith("unverändert")
        hinweise = [
            f"Lizenz des Artikels einzeln geprüft (PMC-OA-Bestand auf AWS, abgerufen {datum}): license_code "
            f"„{a['license_code']}“, JATS-<license> {a['license_href']} – „{a['license_text'][:220]}“.",
            "Legende/Attribution ohne Hinweis auf Fremdrechte; Pfeile/Beschriftungen stammen aus der "
            "Originalpublikation (englisch).",
            "Datenschutz geprüft: kein Gesicht, keine Namen/Daten/IDs im Bild."]
        if e.get("extra"):
            hinweise.append(e["extra"])
        if liz.startswith("CC BY-SA"):
            hinweise.append("CC BY-SA: Bearbeitungen wieder unter CC BY-SA.")
        zit = (f"{_autoren_kurz(a).rstrip('.')}. {a['titel']}. {a['journal']}. {a['jahr']}"   # kein „et al..“
               f"{';' + a['volume'] if a['volume'] else ''}{':' + a['seite'] if a['seite'] else ''}. "
               f"doi:{a['doi']}. PMID {a['pmid']}; {e['pmcid']}. {lab}.")
        zusatz = {k: e[k] for k in ("vielfalt", "achtung") if e.get(k)}
        m.add(**zusatz,
              staging_datei=str(dst), fachgebiet=e["fachgebiet"], modalitaet=e["modalitaet"],
              modalitaet_kurz=e["modalitaet_kurz"], koerperregion=e["koerperregion"], befund_kurz=e["befund_kurz"],
              titel=e["titel"], diagnose=e["diagnose"], beschreibung=e["beschreibung"],
              lernhinweise=e["lernhinweise"], patient=e["patient"],
              label_original=f"{f['label']}: {f['caption']}".strip(": "),
              original_id=f"{e['pmcid']}, {lab} (Datei {src.name})",
              original_url=f"{S3}/{key}", datensatz_url=f"https://pmc.ncbi.nlm.nih.gov/articles/{e['pmcid']}/",
              lizenz=liz, lizenz_url=kt.LIZENZ_URLS[liz], urheber="; ".join(f"{s} {g}".strip() for s, g in a["autoren"]),
              namensnennung=(f"Bild: {erster}{etal}, {a['journal']} ({a['jahr']}), {lab}, "
                             f"{liz}{', bearbeitet' if bearb else ''}"),
              zitation=zit, bearbeitung=notiz, hinweise=" ".join(hinweise), geprueft=e["geprueft"])
        n += 1
        time.sleep(0.5)
    print(f"{n} Einträge geschrieben; Manifest {m.path}: {len(m.entries())} Einträge")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--suchen":
        suchen(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "--pruefen":
        pruefen(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "--vorschau":
        vorschau(sys.argv[2:])
    else:
        main(alle="--alle" in sys.argv[1:])
