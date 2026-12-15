"""Klinik Trainer – Bildarchiv finalisieren.

Liest die Manifeste aller Quellen (staging/<key>/manifest.jsonl), vergibt stabile
Klinik-Trainer-IDs (KT-0001 …), kopiert die Bilder einheitlich benannt nach ``Bilder/``,
bettet Quelle, Lizenz und Beschreibung verlustfrei in die Bild-Metadaten ein und erstellt
das Glossar ``Klinik Trainer – Bildglossar.xlsx`` sowie ``Bilder/bildindex.csv``.

Aufruf:  python3 -I werkzeuge/finalize_bildarchiv.py
"""
from __future__ import annotations

import csv
from collections import Counter
import io
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge")
import kt_common as kt  # noqa: E402
import kt_metadaten as km  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402
from openpyxl.drawing.image import Image as XLImage  # noqa: E402
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor  # noqa: E402
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402
from openpyxl.utils.units import pixels_to_EMU  # noqa: E402
from PIL import Image  # noqa: E402

REPO = kt.REPO
BILDER = REPO / "Bilder"
GLOSSAR = REPO / "Klinik Trainer – Bildglossar.xlsx"
QUELLLISTE = REPO / "Klinik Trainer – Frei nutzbare medizinische Datenbanken.xlsx"
REGISTER = REPO / "werkzeuge" / "kt_id_register.json"
STATUS = REPO / "werkzeuge" / "quellen_status.json"
FREIGABE = REPO / "werkzeuge" / "freigegebene_quellen.json"  # nur diese Quellen kommen ins Archiv
NUR_FREIGEGEBENE = True  # im Probelauf False: dann alle Staging-Quellen
THUMBS = kt.SCRATCH / "thumbs"
STAND = date.today().strftime("%d.%m.%Y")

ORDNER = {
    "NIH-CXR14": "01_NIH-ChestX-ray14", "TCIA": "02_TCIA", "TotalSegmentator": "03_TotalSegmentator",
    "FracAtlas": "04_FracAtlas", "OpenNeuro": "05_OpenNeuro", "MSD": "06_Medical-Segmentation-Decathlon",
    "Kermany": "07_Kermany-OCT-Kinderroentgen", "FetalPlanes": "08_FETAL-PLANES-DB", "HC18": "09_HC18",
    "PAD-UFES-20": "10_PAD-UFES-20", "SCIN": "11_SCIN", "ISIC": "12_ISIC-Archive", "IDRiD": "13_IDRiD",
    "CAMELYON": "14_CAMELYON", "NCT-CRC": "15_NCT-CRC-HE-100K", "PBC": "16_PBC-Blutzellen",
    "HyperKvasir": "17_HyperKvasir", "PTB-XL": "18_PTB-XL", "MIT-BIH": "19_MIT-BIH-Arrhythmia",
    "CirCor": "20_CirCor-Herztoene", "CHB-MIT": "21_CHB-MIT-EEG", "VisibleHuman": "22_Visible-Human",
    "Servier": "23_Servier-Medical-Art", "OpenStax": "24_OpenStax-Anatomie-Physiologie",
    "BioArt": "25_NIH-BioArt", "CDC-PHIL": "26_CDC-PHIL", "PMC-OA": "27_PMC-Open-Access",
    "Wikimedia": "29_Wikimedia-Commons", "PhysioNet": "30_PhysioNet", "GRAZPEDWRI-DX": "32_GRAZPEDWRI-DX",
}

# (Kopf, Feld, Breite)
SPALTEN = [
    ("KT-ID", "kt_id", 10), ("Vorschau", None, 19), ("ACHTUNG (vor Nutzung beachten)", "achtung", 24),
    ("Dateiname", "dateiname", 44),
    ("Ordner", "ordner", 26), ("Fachgebiet", "fachgebiet", 24), ("Modalität", "modalitaet", 28),
    ("Modalität (kurz)", "modalitaet_kurz", 18), ("Körperregion", "koerperregion", 20),
    ("Titel", "titel", 30), ("Diagnose / Thema", "diagnose", 30),
    ("Was ist zu sehen? (detaillierte Beschreibung)", "beschreibung", 72),
    ("Lernhinweise", "lernhinweise", 50),
    ("Unterschiede zu ähnlichen Bildern (Vielfalt)", "vielfalt", 46), ("Patient", "patient", 16),
    ("Original-Label im Datensatz", "label_original", 26), ("Datenbank", "datenbank", 28),
    ("Quellen-Schlüssel", "quelle_key", 16), ("Original-ID", "original_id", 26),
    ("Lizenz", "lizenz", 20), ("Bildnachweis (für jede Fallseite)", "namensnennung", 42),
    ("Urheber / Rechteinhaber", "urheber", 26), ("Zitation", "zitation", 50),
    ("Bearbeitung", "bearbeitung", 32), ("Hinweise", "hinweise", 42), ("Prüfstatus", "geprueft", 30),
    ("Bildgröße (px)", "bildgroesse", 13), ("Dateigröße (KB)", "kb", 11),
    ("Original-URL", "original_url", 48), ("Datensatz-Link", "datensatz_url", 40),
    ("Lizenz-Link", "lizenz_url", 36),
]
URL_FELDER = {"original_url", "datensatz_url", "lizenz_url"}

FONT = "Arial"
F_TITEL = Font(name=FONT, size=14, bold=True)
F_NORMAL = Font(name=FONT, size=10)
F_KLEIN = Font(name=FONT, size=9, italic=True, color="444444")
F_KOPF = Font(name=FONT, size=10, bold=True, color="FFFFFF")
F_LINK = Font(name=FONT, size=10, color="0563C1", underline="single")
FILL_KOPF = PatternFill("solid", fgColor="1F4E78")
FILL_ZEBRA = PatternFill("solid", fgColor="F2F6FA")
FILL_ACHTUNG = PatternFill("solid", fgColor="FFC7CE")
RAND = Border(bottom=Side(style="thin", color="D0D7DE"))
WRAP_TOP = Alignment(wrap_text=True, vertical="top")


# --------------------------------------------------------------------------- Fachgebiete
# Einheitliche Fachgebiete fürs Glossar: Klammerzusätze entfallen, Kombinationen mit „/“ werden
# getrennt, Synonyme und Unterbereiche auf die übliche Fachgebiets-Bezeichnung abgebildet.
FACH_SYNONYME = {
    "HNO-Heilkunde": ["HNO"], "Hals-Nasen-Ohren-Heilkunde": ["HNO"],
    "Ophthalmologie": ["Augenheilkunde"],
    "Venerologie": ["Dermatologie"], "Dermatoonkologie": ["Dermatologie", "Onkologie"],
    "Neuroanatomie": ["Anatomie", "Neurologie"], "Neuroradiologie": ["Radiologie"],
    "Kindertraumatologie": ["Kinderchirurgie"],
    "Unfallchirurgie": ["Orthopädie und Unfallchirurgie"], "Orthopädie": ["Orthopädie und Unfallchirurgie"],
    "Reisemedizin": ["Tropenmedizin"], "Entomologie": ["Tropenmedizin"],
    "Parasitologie": ["Mikrobiologie"], "Bakteriologie": ["Mikrobiologie"], "Virologie": ["Mikrobiologie"],
    "Mykologie": ["Mikrobiologie"],
    "Klinische Untersuchung": ["Klinische Fertigkeiten"], "Praktische Fertigkeiten": ["Klinische Fertigkeiten"],
    "Klinische Pharmakologie": ["Pharmakologie"],
    "Endoskopie": ["Gastroenterologie"], "Hepatologie": ["Gastroenterologie"],
    "Andrologie": ["Urologie"],
    "Gynäkologie": ["Gynäkologie und Geburtshilfe"], "Geburtshilfe": ["Gynäkologie und Geburtshilfe"],
    "Pränatalmedizin": ["Gynäkologie und Geburtshilfe"], "Pränataldiagnostik": ["Gynäkologie und Geburtshilfe"],
    "Senologie": ["Gynäkologie und Geburtshilfe"],
    "Mammadiagnostik": ["Radiologie", "Gynäkologie und Geburtshilfe"],
    "Hämatologie und Onkologie": ["Hämatologie", "Onkologie"], "Uroonkologie": ["Urologie", "Onkologie"],
    "Kinder- und Jugendmedizin": ["Pädiatrie"], "Neonatologie": ["Pädiatrie"],
    "Neuropädiatrie": ["Pädiatrie", "Neurologie"], "Kinderkardiologie": ["Pädiatrie", "Kardiologie"],
    "Kinderradiologie": ["Radiologie", "Pädiatrie"],
    "Epileptologie": ["Neurologie"], "Neurophysiologie": ["Neurologie"], "Klinische Neurophysiologie": ["Neurologie"],
    "Pulmologie": ["Pneumologie"], "Pneumonologie": ["Pneumologie"],
    "Gastroenterologie und Hepatologie": ["Gastroenterologie"],
    "Unfallchirurgie und Orthopädie": ["Orthopädie und Unfallchirurgie"],
    "Krankenhaushygiene": ["Hygiene"],
}


def normiere_fachgebiete(text: str) -> str:
    ergebnis: list[str] = []
    for teil in str(text).split(";"):
        teil = re.sub(r"\([^)]*\)", "", teil)
        for t in teil.split("/"):
            t = re.sub(r"\s+", " ", t).strip()
            for n in FACH_SYNONYME.get(t, [t] if t else []):
                if n not in ergebnis:
                    ergebnis.append(n)
    return "; ".join(ergebnis)


# --------------------------------------------------------------------------- Manifeste
def lade_eintraege() -> list[dict]:
    eintraege = []
    frei = set(json.loads(FREIGABE.read_text(encoding="utf-8"))) if NUR_FREIGEGEBENE and FREIGABE.exists() else None
    for key, (nr, name) in sorted(kt.QUELLEN.items(), key=lambda kv: kv[1][0]):
        mpath = kt.STAGING_ROOT / key / "manifest.jsonl"
        if not mpath.exists() or (frei is not None and key not in frei):
            continue
        for i, line in enumerate(mpath.read_text(encoding="utf-8").splitlines()):
            if not line.strip():
                continue
            e = json.loads(line)
            e["quelle_key"] = key
            e["datenbank"] = name
            e["fachgebiet"] = normiere_fachgebiete(e["fachgebiet"])
            e["_nr"] = nr
            e["_pos"] = i
            if not Path(e["staging_datei"]).exists():
                print(f"WARNUNG: Datei fehlt, übersprungen: {e['staging_datei']}")
                continue
            eintraege.append(e)
    eintraege.sort(key=lambda e: (e["_nr"], e["_pos"]))
    return eintraege


def vergebe_ids(eintraege: list[dict]) -> None:
    reg = json.loads(REGISTER.read_text(encoding="utf-8")) if REGISTER.exists() else {}
    naechste = max([int(v[3:]) for v in reg.values()] + [0]) + 1
    for e in eintraege:
        schluessel = f"{e['quelle_key']}|{Path(e['staging_datei']).name}"
        if schluessel not in reg:
            reg[schluessel] = f"KT-{naechste:04d}"
            naechste += 1
        e["kt_id"] = reg[schluessel]
    REGISTER.write_text(json.dumps(reg, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


# --------------------------------------------------------------------------- Bilder
def ziel_format(src: Path) -> str:
    with Image.open(src) as im:
        fmt = (im.format or "").upper()
    return "JPEG" if fmt in ("JPEG", "MPO") else "PNG"


def schreibe_bild(e: dict) -> None:
    src = Path(e["staging_datei"])
    fmt = ziel_format(src)
    ext = ".jpg" if fmt == "JPEG" else ".png"
    ordner = ORDNER[e["quelle_key"]]
    name = f"{e['kt_id']}_{e['modalitaet_kurz']}_{e['befund_kurz']}_{kt.slug(e['quelle_key'], 20)}{ext}"
    name = re.sub(r"_+", "_", name)
    ziel = BILDER / ordner / name
    ziel.parent.mkdir(parents=True, exist_ok=True)

    with Image.open(src) as im:
        orig_fmt = (im.format or "").upper()
        orientation = im.getexif().get(0x0112) if orig_fmt in ("JPEG", "MPO") else None
        if orig_fmt in ("JPEG", "MPO"):
            needs_conv = False
        elif orig_fmt == "PNG":
            needs_conv = im.mode not in ("1", "L", "LA", "P", "RGB", "RGBA")  # z. B. 16-bit-PNG
        else:
            needs_conv = True  # TIFF, WEBP, BMP … -> PNG
        if needs_conv:
            buf = io.BytesIO()
            conv = im
            if im.mode in ("I;16", "I;16B", "I"):
                import numpy as np
                conv = Image.fromarray(kt.to_uint8(np.array(im), 0.5, 99.5))
            elif im.mode not in ("L", "RGB", "RGBA", "P"):
                conv = im.convert("RGB")
            conv.save(buf, "PNG", optimize=True)
            daten = buf.getvalue()
            e["bearbeitung"] = (e["bearbeitung"] + "; " if e["bearbeitung"] != "unverändert" else "") + "für das Archiv in 8-bit-PNG umgewandelt"
        else:
            daten = src.read_bytes()

    meta = {k: str(e.get(k, "")) for k in ("kt_id", "titel", "beschreibung", "urheber", "lizenz", "lizenz_url",
                                             "namensnennung", "datensatz_url", "datenbank", "fachgebiet",
                                             "modalitaet", "diagnose", "original_id", "bearbeitung")}
    if e.get("achtung"):
        meta["titel"] = f"ACHTUNG: {e['achtung']} – {meta['titel']}"
        meta["beschreibung"] = f"ACHTUNG: {e['achtung']}. {meta['beschreibung']}"
    daten = km.embed_jpeg(daten, meta, orientation) if fmt == "JPEG" else km.embed_png(daten, meta)
    ziel.write_bytes(daten)
    with Image.open(ziel) as chk:
        chk.load()
        e["bildgroesse"] = f"{chk.width} × {chk.height}"
    e["kb"] = round(ziel.stat().st_size / 1024)
    e["dateiname"] = name
    e["ordner"] = f"Bilder/{ordner}"
    e["_ziel"] = ziel


def thumbnail(e: dict, max_w: int = 132, max_h: int = 104) -> tuple[Path, int, int]:
    THUMBS.mkdir(parents=True, exist_ok=True)
    out = THUMBS / f"{e['kt_id']}.jpg"  # JPEG hält das Glossar klein (Drive-Grenze ~7 MB)
    with Image.open(e["_ziel"]) as im:
        im.load()
        if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
            # transparente Illustrationen auf Weiß setzen (sonst schwarzer Grund in der Vorschau)
            rgba = im.convert("RGBA")
            vorschau = Image.new("RGB", rgba.size, (255, 255, 255))
            vorschau.paste(rgba, mask=rgba.getchannel("A"))
        else:
            vorschau = im.convert("RGB")
        vorschau.info.pop("icc_profile", None)  # Vorschau ohne (teils fehlerhafte) ICC-Profile
        vorschau.thumbnail((max_w, max_h), Image.LANCZOS)
        vorschau.save(out, "JPEG", quality=85, optimize=True)
        return out, vorschau.width, vorschau.height


# --------------------------------------------------------------------------- Excel
def zeilenhoehe(e: dict) -> float:
    def zeilen(text: str, breite: int) -> int:
        zeichen_pro_zeile = max(10, int(breite * 1.15))
        return sum(max(1, -(-len(absatz) // zeichen_pro_zeile)) for absatz in str(text).split("\n"))
    n = max(zeilen(e.get("beschreibung", ""), 72), zeilen(e.get("lernhinweise", ""), 50),
            zeilen(e.get("hinweise", ""), 42), zeilen(e.get("zitation", ""), 50))
    return max(84.0, min(409.0, 12.75 * n + 6))


def kopfzeilen(ws, titel: str, hinweis: str, ncols: int) -> None:
    ws["A1"] = titel
    ws["A1"].font = F_TITEL
    ws["A2"] = hinweis
    ws["A2"].font = F_KLEIN
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=min(ncols, 12))
    ws.row_dimensions[2].height = 54


def blatt_glossar(wb: Workbook, eintraege: list[dict]) -> None:
    ws = wb.active
    ws.title = "Bildglossar"
    kopfzeilen(
        ws, f"Klinik Trainer – Bildglossar (Stand {STAND})",
        "Ein Eintrag pro Bild im Ordner „Bilder“. Alle Bilder stammen aus Quellen, deren Lizenz kommerzielle Nutzung erlaubt "
        "(Prüfung je Quelle bzw. je Datei, siehe Blatt „Quellen-Übersicht“). Pflicht: Spalte „Bildnachweis“ auf jeder Fallseite "
        "anzeigen, Bearbeitungen kennzeichnen, bei CC BY-SA Bearbeitungen wieder unter CC BY-SA. Beschreibungen sind KI-gestützt "
        "erstellt und visuell geprüft – vor Veröffentlichung ärztlich gegenlesen. Keine Rechtsberatung.",
        len(SPALTEN))
    kopf_zeile = 4
    for c, (kopf, _, breite) in enumerate(SPALTEN, start=1):
        cell = ws.cell(row=kopf_zeile, column=c, value=kopf)
        cell.font = F_KOPF
        cell.fill = FILL_KOPF
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.column_dimensions[get_column_letter(c)].width = breite
    ws.row_dimensions[kopf_zeile].height = 32

    for i, e in enumerate(eintraege):
        r = kopf_zeile + 1 + i
        for c, (_, feld, _) in enumerate(SPALTEN, start=1):
            if feld is None:
                continue
            wert = e.get(feld, "")
            if feld in ("achtung", "vielfalt") and not wert:
                wert = "–"
            cell = ws.cell(row=r, column=c, value=wert)
            cell.font = F_NORMAL
            cell.alignment = WRAP_TOP
            cell.border = RAND
            if feld in URL_FELDER and str(wert).startswith("http"):
                url = str(wert).split("#")[0] if feld == "original_url" and ".zip#" in str(wert) else str(wert)
                cell.hyperlink = url[:2000]
                cell.font = F_LINK
            if i % 2 == 1:
                cell.fill = FILL_ZEBRA
        ws.cell(row=r, column=1).font = Font(name=FONT, size=10, bold=True)
        if e.get("achtung"):
            spalte_a = [f for _, f, _ in SPALTEN].index("achtung") + 1
            for c in (1, spalte_a):
                ws.cell(row=r, column=c).fill = FILL_ACHTUNG
                ws.cell(row=r, column=c).font = Font(name=FONT, size=10, bold=True, color="9C0006")
        if i % 2 == 1:
            ws.cell(row=r, column=2).fill = FILL_ZEBRA
        ws.row_dimensions[r].height = zeilenhoehe(e)
        tpath, w, h = thumbnail(e)
        img = XLImage(str(tpath))
        img.width, img.height = w, h
        img.anchor = TwoCellAnchor(
            editAs="twoCell",
            _from=AnchorMarker(col=1, colOff=pixels_to_EMU(4), row=r - 1, rowOff=pixels_to_EMU(4)),
            to=AnchorMarker(col=1, colOff=pixels_to_EMU(4 + w), row=r - 1, rowOff=pixels_to_EMU(4 + h)),
        )
        ws.add_image(img)

    letzte = kopf_zeile + len(eintraege)
    ws.auto_filter.ref = f"A{kopf_zeile}:{get_column_letter(len(SPALTEN))}{max(letzte, kopf_zeile + 1)}"
    ws.freeze_panes = ws.cell(row=kopf_zeile + 1, column=3)
    ws.sheet_view.zoomScale = 90


def blatt_quellen(wb: Workbook, eintraege: list[dict]) -> None:
    ws = wb.create_sheet("Quellen-Übersicht")
    status = json.loads(STATUS.read_text(encoding="utf-8")) if STATUS.exists() else {}
    src = load_workbook(QUELLLISTE, data_only=True)["Datenbanken"]
    kopfe = [("Nr.", 6), ("Fachgebiet", 24), ("Datenbank", 30), ("Einstufung in der Ausgangsliste", 16),
             ("Ergebnis der Prüfung", 22), ("Begründung / Lizenznachweis (Fundstelle)", 70),
             ("Quellen-Schlüssel", 16), ("Anzahl Bilder", 10), ("Ordner im Archiv", 30),
             ("Pflichten bei Nutzung", 50), ("Link", 26)]
    kopfzeilen(
        ws, f"Quellen-Übersicht: Prüfergebnis und Bildanzahl je Datenbank (Stand {STAND})",
        "Alle Datenbanken der Ausgangsliste. „Anzahl Bilder“ zählt per Formel die Einträge im Blatt „Bildglossar“. "
        "Bei „Je Datei prüfen“-Quellen wurde die Lizenz jedes einzelnen Bildes geprüft (siehe Spalte „Lizenz“ im Glossar).",
        len(kopfe))
    kz = 4
    for c, (k, b) in enumerate(kopfe, start=1):
        cell = ws.cell(row=kz, column=c, value=k)
        cell.font, cell.fill = F_KOPF, FILL_KOPF
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.column_dimensions[get_column_letter(c)].width = b
    ws.row_dimensions[kz].height = 32
    gl_letzte = 4 + len(eintraege)
    key_col = get_column_letter([f for _, f, _ in SPALTEN].index("quelle_key") + 1)
    r = kz
    nr = 0
    for row in src.iter_rows(min_row=5, values_only=True):
        if not row or not row[1]:
            continue
        nr += 1
        r += 1
        fach, db, komm, _inhalt, _liz, pflichten, _nutzen, link = (list(row) + [None] * 8)[:8]
        st = status.get(db, {})
        key = st.get("quelle_key", "")
        werte = [nr, fach, db, komm, st.get("ergebnis", "nicht geprüft"), st.get("begruendung", ""), key,
                 None, f"Bilder/{ORDNER[key]}" if key in ORDNER and any(e["quelle_key"] == key for e in eintraege) else "–",
                 pflichten or "–", link]
        for c, v in enumerate(werte, start=1):
            cell = ws.cell(row=r, column=c, value=v)
            cell.font = F_NORMAL
            cell.alignment = WRAP_TOP
            cell.border = RAND
        cnt = ws.cell(row=r, column=8)
        cnt.value = f'=IF(G{r}="","–",COUNTIF(Bildglossar!${key_col}$5:${key_col}${gl_letzte},G{r}))'
        cnt.alignment = Alignment(horizontal="center", vertical="top")
        ergebnis = str(werte[4])
        # grün = genutzt, gelb = genutzt mit Vorbehalt (rechtlich klären) oder offen, rot = nicht genutzt
        if "Vorbehalt" in ergebnis:
            farbe = "FFF2CC"
        elif ergebnis.startswith("genutzt"):
            farbe = "E2F0D9"
        elif ergebnis.startswith("nicht"):
            farbe = "FCE4D6"
        else:
            farbe = "FFF2CC"
        ws.cell(row=r, column=5).fill = PatternFill("solid", fgColor=farbe)
        ws.row_dimensions[r].height = max(30, 12.75 * (len(str(werte[5])) // 80 + 1) + 6)
    r += 1
    ws.cell(row=r, column=7, value="Summe").font = Font(name=FONT, size=10, bold=True)
    s = ws.cell(row=r, column=8, value=f"=SUM(H{kz + 1}:H{r - 1})")
    s.font = Font(name=FONT, size=10, bold=True)
    s.alignment = Alignment(horizontal="center")
    ws.auto_filter.ref = f"A{kz}:{get_column_letter(len(kopfe))}{r - 1}"
    ws.freeze_panes = ws.cell(row=kz + 1, column=4)


def blatt_fachgebiete(wb: Workbook, eintraege: list[dict]) -> None:
    ws = wb.create_sheet("Fachgebiete & Modalitäten")
    kopfzeilen(ws, "Bildanzahl nach Fachgebiet und Modalität",
               "Zählung per Formel aus dem Blatt „Bildglossar“. Ein Bild kann mehreren Fachgebieten zugeordnet sein, "
               "deshalb ergibt die Fachgebiets-Spalte keine Summe. Fachgebiete sind vereinheitlicht (Unterbereiche wie "
               "Neuroradiologie oder Dermatoonkologie zählen beim Hauptfach).", 5)
    gl_letzte = 4 + len(eintraege)
    col_f = get_column_letter([f for _, f, _ in SPALTEN].index("fachgebiet") + 1)
    col_m = get_column_letter([f for _, f, _ in SPALTEN].index("modalitaet_kurz") + 1)
    zf = Counter(t for e in eintraege for t in e["fachgebiet"].split("; ") if t)
    zm = Counter(e["modalitaet_kurz"] for e in eintraege)
    fach = sorted(zf, key=lambda f: (-zf[f], f.lower()))
    moda = sorted(zm, key=lambda m: (-zm[m], m.lower()))
    for c, (k, b) in enumerate([("Fachgebiet", 34), ("Anzahl Bilder", 14), ("", 4), ("Modalität (kurz)", 30), ("Anzahl Bilder", 14)], start=1):
        ws.column_dimensions[get_column_letter(c)].width = b
        if k:
            cell = ws.cell(row=4, column=c, value=k)
            cell.font, cell.fill = F_KOPF, FILL_KOPF
    rf = f"Bildglossar!${col_f}$5:${col_f}${gl_letzte}"
    for i, f in enumerate(fach):
        r = 5 + i
        ws.cell(row=r, column=1, value=f).font = F_NORMAL
        # exakter Treffer in der „; “-getrennten Liste (allein, am Anfang, am Ende, in der Mitte)
        c = ws.cell(row=r, column=2, value=(f'=COUNTIF({rf},A{r})+COUNTIF({rf},A{r}&"; *")'
                                            f'+COUNTIF({rf},"*; "&A{r})+COUNTIF({rf},"*; "&A{r}&"; *")'))
        c.font = F_NORMAL
    for i, m in enumerate(moda):
        r = 5 + i
        ws.cell(row=r, column=4, value=m).font = F_NORMAL
        c = ws.cell(row=r, column=5, value=f'=COUNTIF(Bildglossar!${col_m}$5:${col_m}${gl_letzte},D{r})')
        c.font = F_NORMAL
    r = 5 + len(moda)
    ws.cell(row=r, column=4, value="Summe").font = Font(name=FONT, size=10, bold=True)
    s = ws.cell(row=r, column=5, value=f"=SUM(E5:E{r - 1})")
    s.font = Font(name=FONT, size=10, bold=True)
    ws.freeze_panes = "A5"


def blatt_legende(wb: Workbook) -> None:
    ws = wb.create_sheet("Legende")
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 110
    ws["A1"] = "Legende und Hinweise"
    ws["A1"].font = F_TITEL
    zeilen = [
        ("Dateiname", "KT-<Nummer>_<Modalität>_<Befund>_<Quelle>.<png|jpg>, z. B. „KT-0001_Roentgen-Thorax_Pneumothorax_NIH-CXR14.png“. "
                      "Die KT-Nummer ist die feste Bild-ID im Klinik Trainer (Register: werkzeuge/kt_id_register.json); sie bleibt bei "
                      "späteren Ergänzungen gleich."),
        ("Ordner", "Bilder/<Nr>_<Datenbank> – die Nummer entspricht der Zeile in der Ausgangsliste „Frei nutzbare medizinische Datenbanken“."),
        ("Eingebettete Metadaten", "Jede Bilddatei enthält KT-ID, Titel, Beschreibung, Urheber, Lizenz, Bildnachweis und Quelle "
                                   "(PNG: iTXt + XMP; JPEG: EXIF + XMP). Ursprüngliche Kamera-/GPS-Metadaten wurden entfernt. "
                                   "Pixeldaten wurden dabei nicht verändert."),
        ("Bildnachweis", "Spalte „Bildnachweis“ ist die fertige Zeile für die Fallseite. Bei bearbeiteten Bildern (Spalte "
                         "„Bearbeitung“ ≠ „unverändert“) muss die Änderung genannt werden (z. B. „bearbeitet: Kontur ergänzt“)."),
        ("CC BY-SA", "Bearbeitete Fassungen müssen wieder unter CC BY-SA veröffentlicht werden (z. B. Medical Segmentation Decathlon, "
                     "Wikimedia-Dateien mit BY-SA)."),
        ("CC BY-ND", "Keine Bearbeitung erlaubt (keine Pfeile, kein Zuschnitt)."),
        ("NLM Terms and Conditions", "Visible Human: Hinweis „Courtesy of the U.S. National Library of Medicine“ deutlich sichtbar anzeigen; "
                                     "nicht den Eindruck erwecken, die NLM unterstütze Klinik Trainer."),
        ("Prüfstatus", "Jedes Bild wurde KI-gestützt angesehen und mit Datensatz-Label/Annotation abgeglichen. Das ersetzt keine "
                       "ärztliche Freigabe: Befunde und Beschreibungen vor Veröffentlichung fachärztlich gegenlesen. Labels mancher "
                       "Datensätze (z. B. NIH ChestX-ray14) sind automatisch erzeugt und können falsch sein."),
        ("Persönlichkeitsrechte", "Bilder mit erkennbaren Gesichtern, Tattoos oder Patientendaten wurden ausgeschlossen. "
                                  "Re-Identifizierung ist bei mehreren Datensätzen ausdrücklich verboten."),
        ("Quiz-Tauglichkeit", "Gerenderte Bilder (EKG, EEG, CT/MRT-Schichten) enthalten keine Diagnose im Bild. "
                              "„markiert“-Fassungen zeigen den Befund (Box/Kontur) und eignen sich als Lösungsbild."),
        ("Werkzeuge", "Die Skripte in „werkzeuge/quellen/“ dokumentieren je Quelle, woher jedes Bild stammt, und können weitere "
                      "Bilder nachladen. „werkzeuge/finalize_bildarchiv.py“ erzeugt Archiv und Glossar neu."),
        ("Rechtlicher Hinweis", "Lizenzangaben nach bestem Wissen am Original geprüft (Stand siehe Titel). Keine Rechtsberatung; "
                                "Lizenzen können sich ändern."),
    ]
    for i, (a, b) in enumerate(zeilen, start=3):
        ws.cell(row=i, column=1, value=a).font = Font(name=FONT, size=10, bold=True)
        cb = ws.cell(row=i, column=2, value=b)
        cb.font = F_NORMAL
        cb.alignment = WRAP_TOP
        ws.cell(row=i, column=1).alignment = WRAP_TOP
        ws.row_dimensions[i].height = 12.75 * (len(b) // 100 + 1) + 6


def schreibe_csv(eintraege: list[dict]) -> None:
    felder = [f for _, f, _ in SPALTEN if f]
    with open(BILDER / "bildindex.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow([k for k, f, _ in SPALTEN if f])
        for e in eintraege:
            w.writerow([e.get(f, "") for f in felder])


def main() -> None:
    # Probelauf: python3 -I werkzeuge/finalize_bildarchiv.py --probe <ordner>
    # schreibt Bilder, Glossar und ID-Register in <ordner> statt ins Repository.
    global BILDER, GLOSSAR, REGISTER, NUR_FREIGEGEBENE
    if len(sys.argv) == 3 and sys.argv[1] == "--probe":
        NUR_FREIGEGEBENE = False
        probe = Path(sys.argv[2]).resolve()
        if probe == REPO or REPO in probe.parents:
            sys.exit("Probelauf-Ordner muss außerhalb des Repositorys liegen.")
        probe.mkdir(parents=True, exist_ok=True)
        BILDER, GLOSSAR, REGISTER = probe / "Bilder", probe / GLOSSAR.name, probe / "kt_id_register.json"
    elif len(sys.argv) != 1:
        sys.exit("Aufruf: finalize_bildarchiv.py [--probe <ordner>]")
    eintraege = lade_eintraege()
    if not eintraege:
        sys.exit("Keine Manifest-Einträge gefunden.")
    vergebe_ids(eintraege)
    eintraege.sort(key=lambda e: e["kt_id"])
    if BILDER.exists():
        # nur die eigenen Quellordner und den Index neu schreiben; katalog/, README.md usw. bleiben erhalten
        for p in BILDER.iterdir():
            if p.is_dir() and p.name in ORDNER.values():
                shutil.rmtree(p)
            elif p.is_file() and p.name == "bildindex.csv":
                p.unlink()
    BILDER.mkdir(exist_ok=True)
    for e in eintraege:
        schreibe_bild(e)
    wb = Workbook()
    blatt_glossar(wb, eintraege)
    blatt_quellen(wb, eintraege)
    blatt_fachgebiete(wb, eintraege)
    blatt_legende(wb)
    wb.save(GLOSSAR)
    schreibe_csv(eintraege)
    print(f"{len(eintraege)} Bilder geschrieben, Glossar: {GLOSSAR}")


if __name__ == "__main__":
    main()
