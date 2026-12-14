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
def aufbereiten(src: Path, stem: str, art: str, crop=None) -> tuple[Path, str]:
    """art 'roentgen' -> PNG, 'foto' -> JPEG. Ohne Zuschnitt/Verkleinerung bleibt die Datei bitgleich."""
    with Image.open(src) as im:
        fmt, (w, h) = im.format, im.size
        if not crop and max(w, h) <= 2048 and fmt in ("JPEG", "PNG"):
            dst = STAGING / f"{stem}{'.jpg' if fmt == 'JPEG' else '.png'}"
            shutil.copyfile(src, dst)
            return dst, f"unverändert (Original-{fmt} der Abbildung, {w}×{h} px)"
        im.load()
        notiz = [f"Original-{fmt} {w}×{h} px"]
        img = im.convert("RGB")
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


AUSWAHL: list[dict] = []


def main():
    raise SystemExit("AUSWAHL noch leer")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--suchen":
        suchen(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "--pruefen":
        pruefen(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "--vorschau":
        vorschau(sys.argv[2:])
    else:
        main()
