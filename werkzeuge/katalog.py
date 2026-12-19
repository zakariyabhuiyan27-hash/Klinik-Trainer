#!/usr/bin/env python3
"""Vollständige Bildkataloge je Quelle – nur aus Metadaten, es werden keine Bilder gespeichert.

Aufruf (aus /home/user/Klinik-Trainer):
    python3 -I werkzeuge/katalog.py <key> [<key> ...]   # z. B. NIH-CXR14 PTB-XL
    python3 -I werkzeuge/katalog.py alle                 # alle Quellen in Nutzen-Reihenfolge
    python3 -I werkzeuge/katalog.py listen               # nur fehlende Verzeichnislisten nachladen
    python3 -I werkzeuge/katalog.py readme               # Bilder/katalog/README.md neu erzeugen

Ergebnis: Bilder/katalog/<Nr>_<key>_katalog.csv (UTF-8 mit BOM, Trennzeichen ";"), eine Zeile je Bild; sehr große
Kataloge zusätzlich als gzip-Teilkatalog <Nr>_<key>_<Teil>_katalog.csv.gz (ISIC: TBP-Kacheln). Spalten:
    quelle_key; bild_id; patient_id; diagnose_original; diagnose_de; merkmale; lizenz; download; im_archiv
"download" ist ein Pfad im jeweiligen Archiv (erste Pfadkomponente = Archivdatei, siehe README) oder eine URL.
"im_archiv" nennt die KT-ID(s), wenn das Bild schon im Bildarchiv liegt (Abgleich über die Original-ID in
Bilder/bildindex.csv).

Rohdaten (Metadaten-CSV, ZIP-Verzeichnislisten) liegen unter scratchpad/raw/<key>/ (kt.raw_dir).
Fehlende Verzeichnislisten werden per HTTP-Range-Request (ZIP-Zentralverzeichnis) bzw. als Datenstrom
(tar.gz, inneres DEFLATE-ZIP) gelesen und dort als Textliste zwischengespeichert. Bilddaten werden dabei
nicht aufbewahrt (das innere PBC-ZIP liegt nur kurz als Temporärdatei vor).
ISIC: der erste Aufruf lädt die Metadaten aller CC-0/CC-BY-Bilder über die ISIC-API v2 (rund 3 300 Seiten à 100,
sequenziell mit Pause, ca. 1 h) nach scratchpad/raw/ISIC/katalog/; ein Abbruch wird beim nächsten Aufruf fortgesetzt.
Heruntergeladene Dateien gelten als nicht vertrauenswürdig: nur als Daten lesen, immer python3 -I.
"""
import ast
import collections
import csv
import gzip
import io
import json
import os
import re
import shutil
import sys
import tarfile
import time
import urllib.parse
import zipfile
from pathlib import Path

sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E402,E702

ROOT = Path("/home/user/Klinik-Trainer")
KAT = ROOT / "Bilder" / "katalog"
BILDINDEX = ROOT / "Bilder" / "bildindex.csv"
SPALTEN = ["quelle_key", "bild_id", "patient_id", "diagnose_original", "diagnose_de", "merkmale",
           "lizenz", "download", "im_archiv"]
NR = {"NIH-CXR14": "01", "TCIA": "02", "TotalSegmentator": "03", "FracAtlas": "04", "OpenNeuro": "05",
      "MSD": "06", "Kermany": "07", "FetalPlanes": "08", "HC18": "09", "PAD-UFES-20": "10", "SCIN": "11",
      "ISIC": "12", "CAMELYON": "14", "NCT-CRC": "15", "PBC": "16", "HyperKvasir": "17", "PTB-XL": "18",
      "MIT-BIH": "19", "CirCor": "20", "CHB-MIT": "21", "VisibleHuman": "22", "Servier": "23",
      "OpenStax": "24", "BioArt": "25", "CDC-PHIL": "26", "PMC-OA": "27", "Wikimedia": "29",
      "PhysioNet": "30", "GRAZPEDWRI-DX": "32"}
CC = "CC BY 4.0"
ODC = "ODC-BY 1.0"
csv.field_size_limit(1 << 24)

# Original-ID im bildindex.csv -> Abgleichschlüssel (eine Gruppe je Treffer)
ARCHIV_RX = {
    "NIH-CXR14": r"(\d{8}_\d{3}\.png)", "PAD-UFES-20": r"(PAT_\d+_\d+_\d+\.png)", "FracAtlas": r"(IMG\d{7}\.jpg)",
    "GRAZPEDWRI-DX": r"(\d{4}_\d+_\d+_WRI-[LR]\d_[MF]\d{3})", "HyperKvasir": r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",
    "FetalPlanes": r"(Patient\d+_Plane\d+_\d+_of_\d+)", "HC18": r"((?:training|test)_set/\d+_\d*HC\.png)",
    "PTB-XL": r"ecg_id (\d+)", "Kermany": r"([\w\-]+\.jpeg)", "PBC": r"([A-Za-z]+_\d+\.jpg)",
    "NCT-CRC": r"\b([A-Z]{3,4}-(?:TCGA-)?[A-Z]{8})\b", "SCIN": r"\((-?\d+\.png)\)", "ISIC": r"(ISIC_\d{7})",
    "CirCor": r"(\d+_[A-Za-z]+(?:_\d+)?\.wav)", "MIT-BIH": r"Record (\d{3})", "CHB-MIT": r"(chb\d+[a-z]?_\d+\+?\.edf)",
    "TotalSegmentator": r"(s\d{4})/ct", "MSD": r"(Task\d\d_\w+/images(?:Tr|Ts)/[\w\-]+\.nii\.gz)",
}
_ARCHIV = None


def archiv(key):
    global _ARCHIV
    if _ARCHIV is None:
        _ARCHIV = collections.defaultdict(lambda: collections.defaultdict(list))
        with open(BILDINDEX, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f, delimiter=";"):
                rx = ARCHIV_RX.get(r["Quellen-Schlüssel"])
                for m in re.findall(rx, r["Original-ID"]) if rx else []:
                    lst = _ARCHIV[r["Quellen-Schlüssel"]][m]
                    if r["KT-ID"] not in lst:
                        lst.append(r["KT-ID"])
    return _ARCHIV[key]


def raw(key):
    return kt.raw_dir(key)


def j(*teile):
    return ", ".join(t for t in teile if t)


def zahl(x):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return ""
    if f != f:
        return ""
    return f"{f:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def ja(v):
    return str(v).strip().lower() in ("1", "1.0", "true", "yes", "y")


def lese_csv(p, delim=",", enc="utf-8-sig"):
    with open(p, encoding=enc, newline="") as f:
        return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f, delimiter=delim)]


def katalog_datei(key, teil=""):
    """Hauptkatalog <Nr>_<key>_katalog.csv bzw. gzip-Teilkatalog <Nr>_<key>_<teil>_katalog.csv.gz."""
    return KAT / (f"{NR[key]}_{key}_{teil}_katalog.csv.gz" if teil else f"{NR[key]}_{key}_katalog.csv")


def katalog_dateien(key):
    """Vorhandene Katalogdateien einer Quelle: Hauptdatei zuerst, danach die gzip-Teilkataloge."""
    haupt = katalog_datei(key)
    return ([haupt] if haupt.exists() else []) + sorted(KAT.glob(f"{NR[key]}_{key}_*_katalog.csv.gz"))


def lies_katalog(p):
    with (gzip.open(p, "rt", encoding="utf-8-sig", newline="") if p.name.endswith(".gz")
          else open(p, encoding="utf-8-sig", newline="")) as f:
        return list(csv.DictReader(f, delimiter=";"))


def _entpackt(p):
    """Größe einer .gz-Datei nach dem Entpacken (gzip-Trailer ISIZE, < 4 GB)."""
    with open(p, "rb") as f:
        f.seek(-4, 2)
        return int.from_bytes(f.read(4), "little")


def _oeffne(p):
    """Schreibdatei (UTF-8 mit BOM) über <name>.tmp; .gz reproduzierbar: mtime 0, im gzip-Kopf der CSV-Name."""
    tmp = p.with_name(p.name + ".tmp")
    if not p.name.endswith(".gz"):
        return tmp, open(tmp, "w", encoding="utf-8-sig", newline=""), None
    roh = open(tmp, "wb")
    gz = gzip.GzipFile(filename=p.name[:-3], mode="wb", compresslevel=9, fileobj=roh, mtime=0)
    return tmp, io.TextIOWrapper(gz, encoding="utf-8-sig", newline=""), roh


def schreibe(key, zeilen):
    """zeilen: Iterable von (bild_id, patient_id, diag_orig, diag_de, merkmale, lizenz, download, abgleich[, teil]).
    Zeilen ohne "teil" -> Hauptkatalog, mit "teil" -> gzip-Teilkatalog (katalog_datei); der Archiv-Abgleich
    (Spalte im_archiv) gilt für alle Dateien der Quelle."""
    arch = archiv(key)
    KAT.mkdir(parents=True, exist_ok=True)
    offen, kts = {}, set()  # teil -> [Pfad, tmp, Textdatei, Rohdatei, writer, Zeilen, Diagnosen]
    try:
        for b, pid, do, dd, mm, liz, dl, ab, *teil in zeilen:
            t = teil[0] if teil else ""
            if t not in offen:
                p = katalog_datei(key, t)
                tmp, f, roh = _oeffne(p)
                w = csv.writer(f, delimiter=";", lineterminator="\n")
                w.writerow(SPALTEN)
                offen[t] = [p, tmp, f, roh, w, 0, collections.Counter()]
            o = offen[t]
            ia = arch.get(ab, []) if ab else []
            kts.update(ia)
            o[4].writerow([key, b, pid, do, dd, mm, liz, dl, ",".join(ia)])
            o[5] += 1
            o[6][dd] += 1
    except BaseException:
        for _, tmp, f, roh, *_ in offen.values():
            f.close()
            if roh:
                roh.close()
            tmp.unlink(missing_ok=True)
        raise
    n = 0
    for p, tmp, f, roh, _, k, diag in offen.values():
        f.close()  # bei .gz: schreibt den gzip-Trailer
        if roh:
            roh.close()
        tmp.replace(p)
        n += k
        print(f"{p.name}: {k} Zeilen, {p.stat().st_size / 1e6:.1f} MB"
              + (f" (entpackt {_entpackt(p) / 1e6:.1f} MB)" if p.name.endswith(".gz") else "")
              + f", {len(diag)} Diagnosen", flush=True)
    alle_kt = {k for v in arch.values() for k in v}
    print(f"  Archiv-Abgleich {len(kts)}/{len(alle_kt)} KT-IDs", flush=True)
    if alle_kt - kts:
        print("  ohne Katalogtreffer:", ", ".join(sorted(alle_kt - kts)[:12]))
    return n


# =========================================================================== NIH ChestX-ray14
NIH_DE = {"Atelectasis": "Atelektase", "Cardiomegaly": "Kardiomegalie", "Consolidation": "Konsolidierung",
          "Edema": "Lungenödem", "Effusion": "Pleuraerguss", "Emphysema": "Lungenemphysem",
          "Fibrosis": "Lungenfibrose", "Hernia": "Hernie (meist Hiatushernie)", "Infiltration": "Infiltrat",
          "Infiltrate": "Infiltrat", "Mass": "Raumforderung (> 3 cm)", "Nodule": "Rundherd (≤ 3 cm)",
          "Pleural_Thickening": "Pleuraverdickung", "Pneumonia": "Pneumonie", "Pneumothorax": "Pneumothorax",
          "No Finding": "ohne Befund (laut Label)"}
NIH_DUPL = {"00005681_024.png", "00027864_003.png", "00012388_000.png", "00017214_007.png", "00027864_000.png",
            "00028328_000.png", "00012388_001.png", "00005403_024.png", "00005537_011.png", "00007108_008.png",
            "00027864_002.png", "00008182_001.png", "00011504_008.png", "00027864_001.png", "00028591_002.png",
            "00029402_001.png", "00029476_004.png"}


def nih():
    r = raw("NIH-CXR14")
    rows = sorted(lese_csv(r / "Data_Entry_2017_v2020.csv"), key=lambda x: x["Image Index"])
    box = collections.defaultdict(set)
    with open(r / "BBox_List_2017.csv", encoding="utf-8-sig", newline="") as f:
        for b in csv.reader(f):
            if b and b[0].endswith(".png"):
                box[b[0]].add(NIH_DE.get(b[1], b[1]))
    for i, x in enumerate(rows):  # Archivteil: Teil 1 = erste 4999 Bilder (sortiert), danach je 10 000
        img = x["Image Index"]
        teil = 1 if i < 4999 else 2 + (i - 4999) // 10000
        de = " + ".join(NIH_DE.get(lb, lb) for lb in x["Finding Labels"].split("|"))
        mm = j(f"{x['Patient Age']} J.", {"M": "m", "F": "w"}.get(x["Patient Sex"], ""),
               x["View Position"], f"Follow-up {x['Follow-up #']}",
               ("Box: " + "/".join(sorted(box[img]))) if img in box else "",
               "Duplikat laut LOG_CHESTXRAY" if img in NIH_DUPL else "")
        yield (img, x["Patient ID"], x["Finding Labels"], de, mm, "frei (NIH CC)",
               f"images_{teil:03d}.tar.gz", img)  # Datei im Archiv: images/<bild_id>


# =========================================================================== PAD-UFES-20
PAD_DE = {"ACK": "Aktinische Keratose", "BCC": "Basalzellkarzinom", "MEL": "Malignes Melanom",
          "NEV": "Melanozytärer Nävus", "SCC": "Plattenepithelkarzinom (inkl. Morbus Bowen)",
          "SEK": "Seborrhoische Keratose"}
PAD_REG = {"FACE": "Gesicht", "FOREARM": "Unterarm", "CHEST": "Brust", "BACK": "Rücken", "ARM": "Arm",
           "NOSE": "Nase", "HAND": "Hand", "NECK": "Hals", "THIGH": "Oberschenkel", "EAR": "Ohr",
           "ABDOMEN": "Bauch", "LIP": "Lippe", "SCALP": "Kopfhaut", "FOOT": "Fuß"}
PAD_KOPF = {"FACE", "NOSE", "EAR", "LIP", "NECK", "SCALP"}
PAD_SYM = [("itch", "Juckreiz"), ("grew", "Wachstum"), ("hurt", "Schmerz"), ("changed", "Veränderung"),
           ("bleed", "Blutung"), ("elevation", "erhaben")]


def pad():
    r = raw("PAD-UFES-20")
    teile = json.loads((r / "part_index.json").read_text())
    for x in lese_csv(r / "metadata.csv"):
        img, reg = x["img_id"], x["region"]
        sym = [d for k, d in PAD_SYM if x.get(k) == "True"]
        fz = zahl(x["fitspatrick"])
        mm = j(f"{x['age']} J." if x["age"] else "", {"MALE": "m", "FEMALE": "w"}.get(x["gender"], ""),
               f"Fitzpatrick {fz}" if fz else "", PAD_REG.get(reg, reg.lower()),
               f"Durchmesser {zahl(x['diameter_1'])}×{zahl(x['diameter_2'])} mm" if zahl(x["diameter_1"]) else "",
               ("Symptome: " + "/".join(sym)) if sym else "",
               "histologisch gesichert" if x["biopsed"] == "True" else "klinische Diagnose",
               f"Läsion {x['lesion_id']}",
               "ACHTUNG Kopf/Gesicht: vor Nutzung prüfen, ggf. verpixeln" if reg in PAD_KOPF else "")
        yield (img, x["patient_id"], x["diagnostic"], PAD_DE.get(x["diagnostic"], x["diagnostic"]), mm, CC,
               teile.get(img, f"images/imgs_part_3.zip#imgs_part_3/{img}"), img)  # Teile 1–2 vollständig indiziert -> Rest in Teil 3


# =========================================================================== FracAtlas
def fracatlas():
    r = raw("FracAtlas")
    pfad = {n.rsplit("/", 1)[-1]: n for n in (r / "zip_namelist.txt").read_text().splitlines()
            if n.lower().endswith(".jpg") and "/images/" in n}
    for x in lese_csv(r / "dataset.csv"):
        img, fx, n = x["image_id"], x["fractured"] == "1", x["fracture_count"]
        reg = [d for k, d in (("hand", "Hand"), ("leg", "Bein"), ("hip", "Hüfte"), ("shoulder", "Schulter"))
               if x[k] == "1"]
        proj = [d for k, d in (("frontal", "frontal"), ("lateral", "seitlich"), ("oblique", "schräg")) if x[k] == "1"]
        de = (f"Fraktur ({n} Frakturbereich{'' if n == '1' else 'e'} annotiert)" if fx
              else "keine Fraktur (laut Label)")
        mm = j(("Region " + "/".join(reg)) if reg else "", "mehrere Regionen" if x["mixed"] == "1" else "",
               ("Projektion " + "/".join(proj)) if proj else "",
               "Osteosynthesematerial/Implantat" if x["hardware"] == "1" else "",
               "mehrere Aufnahmen in einem Bild" if x["multiscan"] == "1" else "")
        dl = pfad.get(img, f"FracAtlas/images/{'Fractured' if fx else 'Non_fractured'}/{img}")
        yield (img, "", f"fractured={x['fractured']}, fracture_count={n}", de, mm, CC, "FracAtlas.zip/" + dl, img)


# =========================================================================== GRAZPEDWRI-DX
GRAZ_OBJ = {"fracture": "Fraktur", "periostealreaction": "Periostreaktion", "metal": "Metall",
            "pronatorsign": "Pronatorzeichen", "softtissue": "Weichteilbefund", "boneanomaly": "Knochenanomalie",
            "bonelesion": "Knochenläsion", "foreignbody": "Fremdkörper"}
AO_TYP = {"E1": "Epiphysenlösung (Salter-Harris I)", "E2": "Epiphysenfraktur Salter-Harris II",
          "E3": "Epiphysenfraktur Salter-Harris III", "E4": "Epiphysenfraktur Salter-Harris IV",
          "E5": "Tillaux-Fraktur", "E6": "Triplane-Fraktur", "E7": "Ausrissfraktur", "E8": "Flake-Fraktur",
          "M2": "inkomplette metaphysäre Fraktur (Wulst-/Grünholzfraktur)", "M3": "komplette metaphysäre Fraktur",
          "M7": "metaphysäre Ausrissfraktur", "D1": "Bowing-Fraktur (plastische Verbiegung)",
          "D2": "Grünholzfraktur des Schafts", "D3": "Schaftfraktur (Sonderform D/3)",
          "D4": "komplette Querfraktur des Schafts", "D5": "komplette Schräg-/Spiralfraktur des Schafts",
          "D6": "Monteggia-Verletzung", "D7": "Galeazzi-Verletzung"}


def ao_de(code):
    """Kinder-AO-Klassifikation (AO PCCF, Unterarm) bzw. AO/OTA-Handcodes ins Deutsche."""
    c = code.strip().replace(" ", "")
    m = re.match(r"^(2[123])([ru]?)[-/]?([EMD])/?(\d)\.?(\d)?$", c)
    if m:
        seg, kn, sub, typ, sev = m.groups()
        if seg == "23" and kn == "u" and sub + typ == "E7":
            return "Ausrissfraktur des Processus styloideus ulnae"
        ort = {"21": "proximaler Unterarm", "22": "Unterarmschaft", "23": "distaler Unterarm"}[seg]
        kno = {"r": "Radius", "u": "Ulna", "": "Radius und Ulna"}[kn]
        return f"{AO_TYP.get(sub + typ, f'Frakturtyp {sub}/{typ}')} – {kno}, {ort}" + (
            ", mehrfragmentär" if sev == "2" else "")
    if c.startswith("72"):
        return "Skaphoidfraktur (AO/OTA 72)"
    if c.startswith("76"):
        return "Fraktur eines sonstigen Handwurzelknochens (AO/OTA 76)"
    if c.startswith("77"):
        return "Mittelhandknochenfraktur (AO/OTA 77)"
    return f"AO-Code {c}"


def graz():
    r = raw("GRAZPEDWRI-DX")
    orte = json.loads((r / "bild_orte.json").read_text())
    yolo = json.loads((r / "yolo_labels.json").read_text())
    for x in lese_csv(r / "dataset.csv"):
        st = x["filestem"]
        codes = [c.strip() for c in re.split(r"[;,]", x["ao_classification"]) if c.strip()]
        de = " + ".join(dict.fromkeys(ao_de(c) for c in codes)) or "keine Fraktur klassifiziert (laut Datensatz)"
        obj = collections.Counter(GRAZ_OBJ[o[0]] for o in yolo.get(st, []) if o and o[0] in GRAZ_OBJ)
        mm = j(f"{zahl(x['age'])} J." if x["age"] else "", {"M": "m", "F": "w"}.get(x["gender"], ""),
               {"L": "links", "R": "rechts"}.get(x["laterality"], ""),
               {"1": "a.p./p.a.", "2": "seitlich", "3": "schräg"}.get(x["projection"], ""),
               {"1": "Erstuntersuchung", "0": "Folgeuntersuchung"}.get(x["initial_exam"], ""),
               "Gips" if ja(x["cast"]) else "", "Osteopenie" if ja(x["osteopenia"]) else "",
               "Metall" if ja(x["metal"]) else "", "Diagnose unsicher" if ja(x["diagnosis_uncertain"]) else "",
               "Fraktur sichtbar" if ja(x["fracture_visible"]) else "",
               ("Boxen: " + "/".join(k + (f"×{v}" if v > 1 else "") for k, v in obj.items())) if obj else "",
               x["device_manufacturer"])
        o = orte.get(st)
        yield (st + ".png", x["patient_id"], x["ao_classification"], de, mm, CC,
               f"{o[0]}/{o[1]}" if o else st + ".png", st)


# =========================================================================== HyperKvasir
HK_DE = {"cecum": "Zäkum (Landmarke)", "ileum": "terminales Ileum (Landmarke)",
         "retroflex-rectum": "Rektum in Retroflexion (Landmarke)", "hemorrhoids": "Hämorrhoiden",
         "polyps": "Kolonpolyp", "ulcerative-colitis-grade-0-1": "Colitis ulcerosa, Grad 0–1",
         "ulcerative-colitis-grade-1": "Colitis ulcerosa, Grad 1",
         "ulcerative-colitis-grade-1-2": "Colitis ulcerosa, Grad 1–2",
         "ulcerative-colitis-grade-2": "Colitis ulcerosa, Grad 2",
         "ulcerative-colitis-grade-2-3": "Colitis ulcerosa, Grad 2–3",
         "ulcerative-colitis-grade-3": "Colitis ulcerosa, Grad 3",
         "bbps-0-1": "unzureichende Darmvorbereitung (BBPS 0–1)", "bbps-2-3": "gute Darmvorbereitung (BBPS 2–3)",
         "impacted-stool": "impaktierter Stuhl", "dyed-lifted-polyps": "angefärbter, unterspritzter Polyp",
         "dyed-resection-margins": "angefärbte Resektionsränder nach Polypektomie",
         "pylorus": "Pylorus (Landmarke)", "retroflex-stomach": "Magen in Retroflexion (Landmarke)",
         "z-line": "Z-Linie (Landmarke)", "barretts": "Barrett-Ösophagus",
         "barretts-short-segment": "Kurzstrecken-Barrett-Ösophagus",
         "esophagitis-a": "Refluxösophagitis LA-Grad A", "esophagitis-b-d": "Refluxösophagitis LA-Grad B–D"}
HK_KAT = {"anatomical-landmarks": "anatomische Landmarke", "pathological-findings": "pathologischer Befund",
          "quality-of-mucosal-views": "Qualität der Schleimhautsicht",
          "therapeutic-interventions": "therapeutische Intervention"}


def hyperkvasir():
    for x in lese_csv(raw("HyperKvasir") / "image-labels.csv"):
        uid, org, fd, cl = x["Video file"], x["Organ"], x["Finding"], x["Classification"]
        ordner = "lower-gi-tract" if org.lower().startswith("lower") else "upper-gi-tract"
        mm = j("unterer GI-Trakt (Koloskopie)" if ordner[0] == "l" else "oberer GI-Trakt (Gastroskopie)",
               HK_KAT.get(cl, cl))
        yield (uid + ".jpg", "", f"{org}/{cl}/{fd}", HK_DE.get(fd, fd), mm, CC,
               f"hyper-kvasir-labeled-images.zip/labeled-images/{ordner}/{cl}/{fd}/{uid}.jpg", uid)


# =========================================================================== FETAL_PLANES_DB
FP_DE = {"Fetal abdomen": "Fetales Abdomen (Standardebene)", "Fetal brain": "Fetales Gehirn",
         "Fetal femur": "Fetaler Femur (Standardebene)", "Fetal thorax": "Fetaler Thorax (Standardebene)",
         "Maternal cervix": "Mütterliche Zervix", "Other": "Sonstige Ebene"}
FP_HIRN = {"Trans-thalamic": "transthalamische Ebene", "Trans-cerebellum": "transzerebelläre Ebene",
           "Trans-ventricular": "transventrikuläre Ebene", "Other": "sonstige Hirnebene"}


def fetalplanes():
    for x in lese_csv(raw("FetalPlanes") / "FETAL_PLANES_DB_data.csv", ";"):
        pl, bp, name = x["Plane"], x["Brain_plane"], x["Image_name"]
        hirn = pl == "Fetal brain"
        yield (name + ".png", x["Patient_num"], pl + (f" / {bp}" if hirn else ""),
               FP_DE.get(pl, pl) + (f" – {FP_HIRN.get(bp, bp)}" if hirn else ""),
               j(f"Untersucher {x['Operator']}", f"Gerät {x['US_Machine']}",
                 "Trainingsteil" if x["Train"] == "1" else "Testteil"),
               CC, f"FETAL_PLANES_ZENODO.zip/Images/{name}.png", name)


# =========================================================================== HC18
HC18_URL = "https://zenodo.org/api/records/1327317/files/{}/content"


def _hc18_test():
    p = raw("HC18") / "test_set_pixel_size.csv"
    if not p.exists():
        kt.download(HC18_URL.format("test_set_pixel_size.csv"), p)
    return p


def hc18():
    r = raw("HC18")
    for teil, f in (("training_set", r / "training_set_pixel_size_and_HC.csv"), ("test_set", _hc18_test())):
        with open(f, encoding="utf-8-sig", newline="") as fh:
            for x in csv.reader(fh):
                if not x or not x[0].strip().endswith(".png"):
                    continue
                fn, px = x[0].strip(), zahl(x[1])
                hc = x[2].strip() if len(x) > 2 else ""
                yield (fn, f"{teil.split('_')[0]}-{fn.split('_')[0]}", f"HC {hc} mm" if hc else "HC (Testteil)",
                       "Fetaler Kopf – Messebene Kopfumfang",
                       j(f"Kopfumfang {zahl(hc)} mm (Referenzellipse vorhanden)" if hc
                         else "Testteil ohne veröffentlichte Referenz", f"Pixelgröße {px} mm"),
                       CC, f"{teil}.zip/{teil}/{fn}", f"{teil}/{fn}")


# =========================================================================== PTB-XL
PTB_DE = {
    "NORM": "Normal-EKG", "IMI": "inferiorer Myokardinfarkt", "ASMI": "anteroseptaler Myokardinfarkt",
    "ILMI": "inferolateraler Myokardinfarkt", "AMI": "anteriorer Myokardinfarkt",
    "ALMI": "anterolateraler Myokardinfarkt", "LMI": "lateraler Myokardinfarkt",
    "IPLMI": "inferoposterolateraler Myokardinfarkt", "IPMI": "inferoposteriorer Myokardinfarkt",
    "PMI": "posteriorer Myokardinfarkt", "LVH": "linksventrikuläre Hypertrophie",
    "RVH": "rechtsventrikuläre Hypertrophie", "SEHYP": "septale Hypertrophie",
    "LAO/LAE": "linksatriale Vergrößerung", "RAO/RAE": "rechtsatriale Vergrößerung",
    "LAFB": "linksanteriorer Hemiblock", "LPFB": "linksposteriorer Hemiblock",
    "IRBBB": "inkompletter Rechtsschenkelblock", "CRBBB": "kompletter Rechtsschenkelblock",
    "ILBBB": "inkompletter Linksschenkelblock", "CLBBB": "kompletter Linksschenkelblock",
    "IVCD": "unspezifische intraventrikuläre Leitungsstörung", "WPW": "Wolff-Parkinson-White-Syndrom",
    "1AVB": "AV-Block I°", "2AVB": "AV-Block II°", "3AVB": "AV-Block III°",
    "NDT": "unspezifische T-Veränderungen", "NST_": "unspezifische ST-Veränderungen",
    "DIG": "Digitaliseffekt", "LNGQT": "verlängertes QT-Intervall", "ISC_": "unspezifische Ischämie",
    "ISCAL": "Ischämie anterolateral", "ISCIN": "Ischämie inferior", "ISCIL": "Ischämie inferolateral",
    "ISCAS": "Ischämie anteroseptal", "ISCLA": "Ischämie lateral", "ISCAN": "Ischämie anterior",
    "INJAS": "subendokardiale Schädigung anteroseptal", "INJAL": "subendokardiale Schädigung anterolateral",
    "INJIN": "subendokardiale Schädigung inferior", "INJLA": "subendokardiale Schädigung lateral",
    "INJIL": "subendokardiale Schädigung inferolateral", "ANEUR": "ST-T-Bild wie bei Ventrikelaneurysma",
    "EL": "Elektrolytstörung/Medikamenteneffekt",
    "ABQRS": "abnormer QRS-Komplex", "PVC": "ventrikuläre Extrasystole(n)", "STD_": "unspezifische ST-Senkung",
    "VCLVH": "Spannungskriterien der LVH", "QWAVE": "Q-Zacken", "LOWT": "niedrige T-Wellen",
    "NT_": "unspezifische T-Veränderungen", "PAC": "supraventrikuläre Extrasystole(n)",
    "LPR": "verlängertes PR-Intervall", "INVT": "invertierte T-Wellen", "LVOLT": "Niedervoltage",
    "HVOLT": "hohe QRS-Amplituden", "TAB_": "T-Wellen-Abnormität", "STE_": "unspezifische ST-Hebung",
    "PRC(S)": "Extrasystole(n), n. n. bez.",
    "SR": "Sinusrhythmus", "AFIB": "Vorhofflimmern", "STACH": "Sinustachykardie", "SARRH": "Sinusarrhythmie",
    "SBRAD": "Sinusbradykardie", "PACE": "Schrittmacher-EKG", "SVARR": "supraventrikuläre Arrhythmie",
    "BIGU": "Bigeminus", "AFLT": "Vorhofflattern", "SVTAC": "supraventrikuläre Tachykardie",
    "PSVT": "paroxysmale supraventrikuläre Tachykardie", "TRIGU": "Trigeminus"}
PTB_ACHSE = {"MID": "Lagetyp normal", "LAD": "Linkstyp", "ALAD": "überdrehter Linkstyp", "RAD": "Rechtstyp",
             "ARAD": "überdrehter Rechtstyp", "AXL": "Achse links", "AXR": "Achse rechts", "SAB": "Sagittaltyp"}


def ptbxl():
    for x in lese_csv(raw("PTB-XL") / "ptbxl_database.csv"):
        codes = ast.literal_eval(x["scp_codes"]) if x["scp_codes"] else {}
        age, ecg = zahl(x["age"]), str(int(float(x["ecg_id"])))
        art = [d for k, d in (("baseline_drift", "Grundliniendrift"), ("static_noise", "Rauschen"),
                              ("burst_noise", "Burst-Rauschen"), ("electrodes_problems", "Elektrodenproblem"))
               if x.get(k)]
        rep = " ".join(x["report"].split())
        mm = j(">89 J." if age == "300" else (f"{age} J." if age else ""), {"0": "m", "1": "w"}.get(zahl(x["sex"]), ""),
               f"{zahl(x['height'])} cm" if zahl(x["height"]) else "",
               f"{zahl(x['weight'])} kg" if zahl(x["weight"]) else "",
               PTB_ACHSE.get(x["heart_axis"], x["heart_axis"]),
               f"Infarkt {x['infarction_stadium1']}" if x["infarction_stadium1"] else "",
               "Schrittmacher" if x["pacemaker"] else "",
               f"Extraschläge {x['extra_beats']}" if x["extra_beats"] else "",
               ("Artefakte: " + "/".join(art)) if art else "",
               "ärztlich validiert" if x["validated_by_human"] == "True" else "nur automatisch befundet",
               ("Gerät " + " ".join(x["device"].split())) if x["device"] else "",
               f"Befundtext: {rep[:110]}{'…' if len(rep) > 110 else ''}" if rep else "")
        yield (f"{int(ecg):05d}", zahl(x["patient_id"]), " ".join(f"{k}({zahl(v) or 0})" for k, v in codes.items()),
               " + ".join(PTB_DE.get(k, k) + (" (fraglich)" if 0 < float(v or 0) < 50 else "")
                          for k, v in codes.items()),
               mm, CC, x["filename_hr"] + ".dat/.hea", ecg)


# =========================================================================== Kermany v2 (OCT + Kinder-Thorax)
KERMANY_ZIP = "https://data.mendeley.com/public-api/zip/rscbjbr9sj/download/2"
OCT_DE = {"CNV": "Choroidale Neovaskularisation (feuchte AMD)", "DME": "Diabetisches Makulaödem",
          "DRUSEN": "Drusen (frühe AMD)", "NORMAL": "Normalbefund (Makula)"}


def _oct_namen():
    p = raw("Kermany") / "oct_namelist.txt"
    if not p.exists():
        z = kt.remote_zip(KERMANY_ZIP, block_size=8 << 20, max_blocks=4)
        namen = []
        with z.open("OCT2017.tar.gz") as src, tarfile.open(fileobj=src, mode="r|gz") as tf:
            for m in tf:
                if m.isfile() and m.name.lower().endswith((".jpeg", ".jpg", ".png")):
                    namen.append(m.name)
        tmp = p.with_suffix(".tmp")
        tmp.write_text("\n".join(namen))
        tmp.replace(p)
    return p.read_text().splitlines()


def kermany():
    r = raw("Kermany")
    for n in (r / "chestxray_namelist.txt").read_text().splitlines():
        t = n.split("/")
        fn = t[-1]
        if fn.startswith(".") or not fn.lower().endswith((".jpeg", ".jpg", ".png")):
            continue
        kl, split = t[-2], (t[-3] if len(t) >= 3 else "")
        mp, mn = re.match(r"(person\d+)_(bacteria|virus)", fn), re.match(r"(.*?IM-\d+)-\d+", fn)
        pid = mp.group(1) if mp else (mn.group(1) if mn else "")
        if kl == "PNEUMONIA":
            a = mp.group(2) if mp else ""
            do, de = "PNEUMONIA" + (f"/{a}" if a else ""), {"bacteria": "bakterielle Pneumonie",
                                                            "virus": "virale Pneumonie"}.get(a, "Pneumonie")
        else:
            do, de = kl, "Normalbefund (Thorax)"
        yield (fn, pid, do, de, j("Röntgen-Thorax a.p., Kinder 1–5 J. (laut Datensatz)", f"Split {split}"), CC,
               "ChestXRay2017.zip/" + n, fn)
    if (r / "oct_namelist.txt").exists():
        octn = _oct_namen()
    else:  # Liste wird nur über "listen" erzeugt (5,8-GB-Strom), hier nicht automatisch
        print("  OCT-Liste fehlt – zuerst: python3 -I werkzeuge/katalog.py listen")
        octn = []
    for n in octn:
        t = n.split("/")
        fn, kl, split = t[-1], t[-2], (t[-3] if len(t) >= 3 else "")
        if fn.startswith("."):
            continue
        m = re.match(r"([A-Z]+-\d+)-\d+", fn)
        yield (fn, m.group(1) if m else "", kl, OCT_DE.get(kl, kl), f"Split {split}",
               CC, "OCT2017.tar.gz", fn)  # Pfad im Archiv: OCT2017/<Split>/<Klasse>/<bild_id>


# =========================================================================== PBC (Blutzellen)
PBC_ZIP = "https://data.mendeley.com/public-api/zip/snkd93bnjr/download/1"
PBC_INNER = ("A dataset for microscopic peripheral blood cell images for development of automatic "
             "recognition systems/PBC_dataset_normal_DIB.zip")
PBC_DE = {"basophil": "Basophiler Granulozyt", "eosinophil": "Eosinophiler Granulozyt",
          "erythroblast": "Erythroblast", "ig": "Unreifer Granulozyt", "lymphocyte": "Lymphozyt",
          "monocyte": "Monozyt", "neutrophil": "Neutrophiler Granulozyt", "platelet": "Thrombozyt"}
PBC_SUB = {"MY": "Myelozyt", "MMY": "Metamyelozyt", "PMY": "Promyelozyt", "BNE": "stabkernig",
           "SNE": "segmentkernig"}


def _pbc_namen():
    p = raw("PBC") / "namelist.txt"
    if not p.exists():
        tmp = raw("PBC") / "_inner_tmp.zip"
        z = kt.remote_zip(PBC_ZIP, block_size=8 << 20, max_blocks=4)
        with z.open(PBC_INNER) as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        with zipfile.ZipFile(tmp) as iz:
            namen = [n for n in iz.namelist() if n.lower().endswith((".jpg", ".jpeg", ".png"))]
        tmp.unlink()
        p.write_text("\n".join(namen))
    return p.read_text().splitlines()


def pbc():
    for n in _pbc_namen():
        t = n.split("/")
        fn, kl = t[-1], (t[-2] if len(t) > 1 else "")
        if fn.startswith("."):
            continue
        pre = fn.split("_")[0].upper()
        de = PBC_DE.get(kl, kl) + (f" ({PBC_SUB[pre]})" if pre in PBC_SUB else "")
        yield (fn, "", f"{kl}/{pre}", de, "CellaVision DM96, MGG, 360×363 px", CC,
               "PBC_dataset_normal_DIB.zip/" + n, fn)


# =========================================================================== NCT-CRC-HE-100K + CRC-VAL-HE-7K
NCT_VAL_URL = "https://zenodo.org/api/records/1214456/files/CRC-VAL-HE-7K.zip/content"
NCT_DE = {"ADI": "Fettgewebe", "BACK": "Hintergrund", "DEB": "Debris/Nekrose", "LYM": "Lymphozyten",
          "MUC": "Schleim (Muzin)", "MUS": "glatte Muskulatur", "NORM": "normale Kolonschleimhaut",
          "STR": "tumorassoziiertes Stroma", "TUM": "Adenokarzinom-Epithel"}


def _nct_val_namen():
    p = raw("NCT-CRC") / "namelist_val7k.txt"
    if not p.exists():
        p.write_text("\n".join(n for n in kt.remote_zip(NCT_VAL_URL).namelist() if n.lower().endswith(".tif")))
    return p.read_text().splitlines()


def nct():
    for datei, liste, s in (("NCT-CRC-HE-100K.zip", (raw("NCT-CRC") / "namelist.txt").read_text().splitlines(), "100K"),
                            ("CRC-VAL-HE-7K.zip", _nct_val_namen(), "VAL-7K")):
        for n in liste:
            if not n.lower().endswith(".tif"):
                continue
            t = n.split("/")
            fn, kl = t[-1], t[-2]
            yield (fn, "", kl, NCT_DE.get(kl, kl), f"Set {s}", CC, datei, fn[:-4])  # Pfad im ZIP: <Set>/<Klasse>/<bild_id>


# =========================================================================== SCIN
SCIN_DE = {
    "Eczema": "Ekzem", "Allergic Contact Dermatitis": "allergische Kontaktdermatitis", "Urticaria": "Urtikaria",
    "Insect Bite": "Insektenstich", "Folliculitis": "Follikulitis", "Psoriasis": "Psoriasis",
    "Tinea": "Tinea (Dermatophytose)", "Impetigo": "Impetigo contagiosa", "Herpes Zoster": "Herpes zoster",
    "Pigmented purpuric eruption": "pigmentierte purpurische Dermatose", "Acne": "Akne",
    "Drug Rash": "Arzneimittelexanthem", "Herpes Simplex": "Herpes simplex",
    "Acute dermatitis, NOS": "akute Dermatitis o. n. A.", "Pityriasis rosea": "Pityriasis rosea",
    "Irritant Contact Dermatitis": "irritative Kontaktdermatitis", "Tinea Versicolor": "Pityriasis versicolor",
    "CD - Contact dermatitis": "Kontaktdermatitis", "Keratosis pilaris": "Keratosis pilaris",
    "Lichen Simplex Chronicus": "Lichen simplex chronicus", "Rosacea": "Rosazea", "Viral Exanthem": "virales Exanthem",
    "Lichen planus/lichenoid eruption": "Lichen planus/lichenoide Dermatitis",
    "O/E - ecchymoses present": "Ekchymosen", "Granuloma annulare": "Granuloma anulare",
    "Leukocytoclastic Vasculitis": "leukozytoklastische Vaskulitis", "Hypersensitivity": "Überempfindlichkeitsreaktion",
    "Photodermatitis": "Photodermatitis", "Abrasion, scrape, or scab": "Schürfwunde/Kruste",
    "Prurigo nodularis": "Prurigo nodularis", "Purpura": "Purpura", "Stasis Dermatitis": "Stauungsdermatitis",
    "Scabies": "Skabies", "Verruca vulgaris": "Verruca vulgaris",
    "Acute and chronic dermatitis": "akute und chronische Dermatitis", "Intertrigo": "Intertrigo",
    "Molluscum Contagiosum": "Mollusca contagiosa", "Scar Condition": "Narbe",
    "Chronic dermatitis, NOS": "chronische Dermatitis o. n. A.", "Abscess": "Abszess",
    "Cellulitis": "Phlegmone (Zellulitis)", "Miliaria": "Miliaria", "Perioral Dermatitis": "periorale Dermatitis",
    "Seborrheic Dermatitis": "seborrhoische Dermatitis", "Actinic Keratosis": "aktinische Keratose",
    "Inflicted skin lesions": "selbst zugefügte Hautläsionen", "Cutaneous lupus": "kutaner Lupus erythematodes",
    "Xerosis": "Xerosis cutis", "Lichen nitidus": "Lichen nitidus", "Hemangioma": "Hämangiom",
    "Infected eczema": "superinfiziertes Ekzem", "Ecthyma": "Ecthyma", "SCC/SCCIS": "Plattenepithelkarzinom/in situ",
    "Erythema multiforme": "Erythema multiforme", "Livedo reticularis": "Livedo reticularis",
    "Pityriasis lichenoides": "Pityriasis lichenoides", "SK/ISK": "seborrhoische Keratose",
    "Basal Cell Carcinoma": "Basalzellkarzinom",
    "Confluent and reticulate papillomatosis": "konfluierende und retikuläre Papillomatose",
    "Dermatofibroma": "Dermatofibrom", "Post-Inflammatory hyperpigmentation": "postinflammatorische Hyperpigmentierung",
    "Hidradenitis": "Hidradenitis suppurativa", "Cutaneous sarcoidosis": "kutane Sarkoidose",
    "Superficial wound of body region": "oberflächliche Wunde", "Erythema ab igne": "Erythema ab igne",
    "Cutaneous T Cell Lymphoma": "kutanes T-Zell-Lymphom", "Skin infection": "Hautinfektion", "Cyst": "Zyste",
    "Onychomycosis": "Onychomykose", "Traumatic petechiae": "traumatische Petechien", "Burn of skin": "Verbrennung",
    "Melanocytic Nevus": "melanozytärer Nävus", "Geographic tongue": "Lingua geographica",
    "Cutaneous larva migrans": "Larva migrans cutanea",
    "Lichenified eczematous dermatitis": "lichenifizierte ekzematöse Dermatitis", "Keratosis": "Keratose",
    "Candida intertrigo": "Candida-Intertrigo", "Acanthosis nigricans": "Acanthosis nigricans",
    "Lichen spinulosus": "Lichen spinulosus", "O/E - petechiae on skin": "Petechien", "Melasma": "Melasma",
    "Paronychia": "Paronychie", "Contact purpura": "Kontaktpurpura", "Pityriasis alba": "Pityriasis alba",
    "Lichen striatus": "Lichen striatus", "Porokeratosis": "Porokeratose", "Bullous Pemphigoid": "bullöses Pemphigoid",
    "O/E - pustules": "Pusteln", "Animal bite - wound": "Tierbisswunde",
    "Perforating dermatosis": "perforierende Dermatose", "O/E - petechiae present": "Petechien",
    "Skin and soft tissue atypical mycobacterial infection": "atypische Mykobakteriose der Haut",
    "Grover's disease": "Morbus Grover", "Foot ulcer": "Fußulkus", "Deep fungal infection": "tiefe Mykose",
    "Hematoma of skin": "Hämatom", "Koebner phenomenon": "Köbner-Phänomen", "Milia": "Milien",
    "Idiopathic guttate hypomelanosis": "idiopathische guttate Hypomelanose",
    "Venous Stasis Ulcer": "Ulcus cruris venosum", "Kaposi's sarcoma of skin": "Kaposi-Sarkom",
    "Erythema nodosum": "Erythema nodosum", "Morphea/Scleroderma": "zirkumskripte Sklerodermie (Morphea)",
    "Dermatitis herpetiformis": "Dermatitis herpetiformis Duhring",
    "Erythema gyratum repens": "Erythema gyratum repens", "Clavus": "Clavus (Hühnerauge)",
    "Chilblain": "Perniones (Frostbeulen)", "Annular erythema": "anuläres Erythem",
    "Remove from labeling tool": "vom Labeling ausgeschlossen"}
SCIN_BASE = "https://storage.googleapis.com/dx-scin-public-data/"
SCIN_KOERPER = {"head_or_neck": "Kopf/Hals", "arm": "Arm", "palm": "Handfläche", "back_of_hand": "Handrücken",
                "torso_front": "Rumpf vorn", "torso_back": "Rücken", "genitalia_or_groin": "Genital/Leiste",
                "buttocks": "Gesäß", "leg": "Bein", "foot_top_or_side": "Fußrücken/-seite", "foot_sole": "Fußsohle",
                "other": "sonstige Region"}
SCIN_TEXTUR = {"raised_or_bumpy": "erhaben", "flat": "flach", "rough_or_flaky": "rau/schuppend",
               "fluid_filled": "flüssigkeitsgefüllt"}
SCIN_SYM = {"condition_symptoms_itching": "Juckreiz", "condition_symptoms_burning": "Brennen",
            "condition_symptoms_pain": "Schmerz", "condition_symptoms_bleeding": "Blutung",
            "condition_symptoms_increasing_size": "Größenzunahme", "condition_symptoms_darkening": "Dunkelfärbung",
            "other_symptoms_fever": "Fieber", "other_symptoms_chills": "Schüttelfrost",
            "other_symptoms_fatigue": "Müdigkeit", "other_symptoms_joint_pain": "Gelenkschmerz",
            "other_symptoms_mouth_sores": "Mundläsionen", "other_symptoms_shortness_of_breath": "Atemnot"}
SCIN_DAUER = {"ONE_DAY": "1 Tag", "LESS_THAN_ONE_WEEK": "< 1 Woche", "ONE_TO_FOUR_WEEKS": "1–4 Wochen",
              "ONE_TO_THREE_MONTHS": "1–3 Monate", "THREE_TO_TWELVE_MONTHS": "3–12 Monate",
              "MORE_THAN_ONE_YEAR": "> 1 Jahr", "MORE_THAN_FIVE_YEARS": "> 5 Jahre",
              "SINCE_CHILDHOOD": "seit Kindheit"}
SCIN_SHOT = {"CLOSE_UP": "Nahaufnahme", "AT_AN_ANGLE": "schräg", "AT_DISTANCE": "Übersicht"}
ROEM = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI"}


def _fst(v):
    m = re.search(r"(\d)", v or "")
    return ROEM.get(m.group(1), "") if m else ""


def scin():
    r = raw("SCIN")
    lab = {x["case_id"]: x for x in lese_csv(r / "scin_labels.csv", enc="utf-8")}
    for x in lese_csv(r / "scin_cases.csv", enc="utf-8"):
        cid = x["case_id"]
        lb = lab.get(cid, {})
        w = ast.literal_eval(lb["weighted_skin_condition_label"]) if lb.get("weighted_skin_condition_label") else {}
        top = sorted(w.items(), key=lambda kv: -kv[1])
        do = " | ".join(f"{k} {v:.2f}" for k, v in top[:3])
        de = (SCIN_DE.get(top[0][0], f"{top[0][0]} (engl.)") + (f" (Gewicht {top[0][1]:.2f})" if top[0][1] < 0.5 else "")
              if top else "ohne dermatologisches Label")
        koerper = [d for k, d in SCIN_KOERPER.items() if x.get(f"body_parts_{k}") == "YES"]
        textur = [d for k, d in SCIN_TEXTUR.items() if x.get(f"textures_{k}") == "YES"]
        sym = [d for k, d in SCIN_SYM.items() if x.get(k) == "YES"]
        ag = x["age_group"].replace("AGE_", "").replace("_TO_", "–").replace("_AND_OVER", "+").replace("_", " ")
        basis = j("Alter unbekannt" if "UNKNOWN" in ag else f"{ag} J.",
                  {"MALE": "m", "FEMALE": "w"}.get(x["sex_at_birth"], ""),
                  f"FST selbst {_fst(x['fitzpatrick_skin_type'])}" if _fst(x["fitzpatrick_skin_type"]) else "",
                  f"FST Derm. {_fst(lb.get('dermatologist_fitzpatrick_skin_type_label_1'))}"
                  if _fst(lb.get("dermatologist_fitzpatrick_skin_type_label_1")) else "",
                  f"Monk US {lb['monk_skin_tone_label_us']}" if lb.get("monk_skin_tone_label_us") else "",
                  ("Region " + "/".join(koerper)) if koerper else "", ("Textur " + "/".join(textur)) if textur else "",
                  ("Symptome " + "/".join(sym)) if sym else "",
                  f"Dauer {SCIN_DAUER[x['condition_duration']]}" if x["condition_duration"] in SCIN_DAUER else "")
        for i in (1, 2, 3):
            pfad = x.get(f"image_{i}_path", "")
            if not pfad:
                continue
            gr = lb.get(f"dermatologist_gradable_for_skin_condition_{i}", "")
            mm = j(basis, f"Bild {i}", SCIN_SHOT.get(x.get(f"image_{i}_shot_type", ""), ""),
                   "laut Dermatologen nicht beurteilbar" if gr.startswith("DEFAULT_NO") or gr.startswith("NO") else "",
                   "ACHTUNG Kopf/Hals: Gesicht evtl. erkennbar, vor Nutzung prüfen/verpixeln"
                   if x.get("body_parts_head_or_neck") == "YES" else "")
            fn = pfad.rsplit("/", 1)[-1]
            yield (fn, cid, do, de, mm, "SCIN Data Use License", SCIN_BASE + pfad, fn)


# =========================================================================== CirCor (Herztöne)
CC_ORT = {"AV": "Aortenklappe", "PV": "Pulmonalklappe", "TV": "Trikuspidalklappe", "MV": "Mitralklappe",
          "Phc": "sonstige Stelle"}
CC_ALTER = {"Neonate": "Neugeborenes", "Infant": "Säugling", "Child": "Kind", "Adolescent": "Jugendliche(r)",
            "Young Adult": "junge(r) Erwachsene(r)"}
CC_T = {"Early-systolic": "frühsystolisch", "Mid-systolic": "mesosystolisch", "Late-systolic": "spätsystolisch",
        "Holosystolic": "holosystolisch", "Early-diastolic": "frühdiastolisch", "Mid-diastolic": "mesodiastolisch",
        "Holodiastolic": "holodiastolisch", "Crescendo": "Crescendo", "Decrescendo": "Decrescendo",
        "Diamond": "spindelförmig", "Plateau": "bandförmig", "Low": "tieffrequent", "Medium": "mittelfrequent",
        "High": "hochfrequent", "Blowing": "blasend", "Harsh": "rau", "Musical": "musikalisch"}


def _cc(x, pre):
    v = [x.get(f"{pre} murmur {k}", "") for k in ("timing", "shape", "grading", "pitch", "quality")]
    return " ".join(CC_T.get(t, t) for t in v if t and t != "nan")


def circor():
    r = raw("CirCor")
    pat = {x["Patient ID"]: x for x in lese_csv(r / "training_data.csv")}
    wavs = sorted({ln.split()[-1] for ln in (r / "SHA256SUMS.txt").read_text().splitlines()
                   if ln.strip().endswith(".wav")})
    for w in wavs:
        fn = w.rsplit("/", 1)[-1]
        pid, ort = fn[:-4].split("_")[:2]
        x = pat.get(pid, {})
        mur = x.get("Murmur", "")
        orte = (x.get("Murmur locations", "") or "").split("+")
        syst, dia = _cc(x, "Systolic"), _cc(x, "Diastolic")
        if mur == "Present" and ort in orte:
            de = "Herzgeräusch hörbar" + (f": systolisch {syst}" if syst else "") + (f"; diastolisch {dia}" if dia else "")
        elif mur == "Present":
            de = "Herzgeräusch an anderer Stelle (hier laut Label nicht hörbar)"
        elif mur == "Absent":
            de = "kein Herzgeräusch"
        else:
            de = "Herzgeräusch unklar (laut Label)"
        mm = j(CC_ALTER.get(x.get("Age", ""), ""), {"Female": "w", "Male": "m"}.get(x.get("Sex", ""), ""),
               f"{zahl(x.get('Height'))} cm" if zahl(x.get("Height")) else "",
               f"{zahl(x.get('Weight'))} kg" if zahl(x.get("Weight")) else "",
               "schwanger" if x.get("Pregnancy status") == "True" else "",
               f"Auskultation {CC_ORT.get(ort, ort)}",
               f"lautester Ort {CC_ORT.get(x.get('Most audible location'), '')}"
               if x.get("Most audible location") in CC_ORT else "",
               f"Gesamturteil {x.get('Outcome', '')}", x.get("Campaign", ""))
        yield (fn, pid, f"Murmur {mur}; Outcome {x.get('Outcome', '')}" + (f"; Murmur locations {x['Murmur locations']}" if x.get("Murmur locations", "nan") != "nan" else ""),
               de, mm, ODC, f"circor-heart-sound/1.0.3/{w}", fn)


# =========================================================================== MIT-BIH
ATR_SYM = {1: "N", 2: "L", 3: "R", 4: "a", 5: "V", 6: "F", 7: "J", 8: "A", 9: "S", 10: "E", 11: "j", 12: "/",
           13: "Q", 31: "!", 34: "e", 35: "n", 37: "x", 38: "f"}
BEAT_DE = {"L": "LSB-Schläge", "R": "RSB-Schläge", "A": "SVES", "a": "aberrante SVES", "J": "junktionale ES",
           "S": "SVES", "V": "VES", "F": "Fusionsschläge", "e": "atriale Ersatzschläge",
           "j": "junktionale Ersatzschläge", "E": "ventrikuläre Ersatzschläge", "/": "Schrittmacherschläge",
           "f": "Schrittmacher-Fusionsschläge", "Q": "unklassifizierbar", "!": "Flatterwellen",
           "x": "blockierte SVES", "n": "SV-Ersatzschläge"}
RHY_DE = {"(AB": "atrialer Bigeminus", "(AFIB": "Vorhofflimmern", "(AFL": "Vorhofflattern",
          "(B": "ventrikulärer Bigeminus", "(BII": "AV-Block II°", "(IVR": "idioventrikulärer Rhythmus",
          "(N": "Sinusrhythmus", "(NOD": "AV-Knotenrhythmus", "(P": "Schrittmacherrhythmus",
          "(PREX": "Präexzitation (WPW)", "(SBR": "Sinusbradykardie", "(SVTA": "supraventrikuläre Tachyarrhythmie",
          "(T": "ventrikulärer Trigeminus", "(VFL": "Kammerflattern", "(VT": "ventrikuläre Tachykardie"}


def lies_atr(p):
    """WFDB-Annotationsdatei (MIT-Format) lesen: Schlagzählung und Rhythmuswechsel (Sample, Label)."""
    b = p.read_bytes()
    i = t = 0
    letzt = (0, 0)
    beats, rhy = collections.Counter(), []
    while i + 1 < len(b):
        w = b[i] | (b[i + 1] << 8)
        i += 2
        a, iv = w >> 10, w & 0x3FF
        if a == 0 and iv == 0:
            break
        if a == 59:  # SKIP: 32-bit-Intervall, höheres 16-bit-Wort zuerst
            v = ((b[i] | (b[i + 1] << 8)) << 16) | (b[i + 2] | (b[i + 3] << 8))
            t += v - (1 << 32) if v >= 1 << 31 else v
            i += 4
            continue
        if a == 63:  # AUX gehört zur vorigen Annotation
            aux = b[i:i + iv].split(b"\0")[0].decode("latin-1").strip()
            i += iv + (iv & 1)
            if letzt[0] == 28 and aux:
                rhy.append((letzt[1], aux))
            continue
        if a in (60, 61, 62):
            continue
        t += iv
        letzt = (a, t)
        if a in ATR_SYM:
            beats[ATR_SYM[a]] += 1
    return beats, rhy


def mitbih():
    r = raw("MIT-BIH")
    for hea in sorted(r.glob("*.hea")):
        rec = hea.stem
        zeilen = hea.read_text(errors="replace").splitlines()
        kopf = zeilen[0].split()
        fs, n = float(kopf[2].split("/")[0]), int(kopf[3])
        leads = [z.split()[-1] for z in zeilen[1:1 + int(kopf[1])]]
        kom = [z.lstrip("#").strip() for z in zeilen if z.startswith("#")]
        alter, sex = (kom[0].split() + ["", ""])[:2] if kom else ("", "")
        beats, rhy = lies_atr(r / f"{rec}.atr") if (r / f"{rec}.atr").exists() else (collections.Counter(), [])
        dauer = collections.Counter()
        for k, (t0, lab) in enumerate(rhy):
            t1 = rhy[k + 1][0] if k + 1 < len(rhy) else n
            dauer[lab] += max(0, t1 - t0)
        ges = sum(dauer.values()) or 1
        rtxt = [(lab, 100 * d / ges) for lab, d in dauer.most_common()]
        do = "Rhythmen: " + ", ".join(f"{lab} {p:.0f}%" for lab, p in rtxt) + "; Schläge: " + ", ".join(
            f"{k} {v}" for k, v in beats.most_common())
        de = " + ".join(f"{RHY_DE.get(lab, lab)} {p:.0f} %" for lab, p in rtxt if p >= 0.5)
        auff = [f"{v} {BEAT_DE[k]}" for k, v in beats.most_common() if k != "N" and k in BEAT_DE]
        if auff:
            de += " · " + ", ".join(auff[:5])
        med = kom[1] if len(kom) > 1 else ""
        mm = j(f"{alter} J." if alter.isdigit() else "", {"M": "m", "F": "w"}.get(sex, ""),
               "Ableitungen " + "+".join(leads), f"{n / fs / 60:.0f} min, {fs:.0f} Hz",
               f"Medikation: {med}" if med and med not in ("None", "none") else "")
        yield (rec, rec, do, de, mm, ODC, f"mitdb/1.0.0/{rec}.dat/.hea/.atr", rec)


# =========================================================================== CHB-MIT
def chbmit():
    r = raw("CHB-MIT")
    info = {}
    for z in (r / "SUBJECT-INFO").read_text(errors="replace").splitlines():
        p = z.split()
        if len(p) >= 3 and p[0].startswith("chb"):
            info[p[0]] = ({"F": "w", "M": "m"}.get(p[1], p[1]), p[2])
    info.setdefault("chb21", info.get("chb01", ("", "")))
    for sd in sorted(r.glob("chb*/chb*-summary.txt")):
        case = sd.parent.name
        sex, alter = info.get(case, ("", ""))
        for blk in re.split(r"(?=File Name:)", sd.read_text(errors="replace"))[1:]:
            fn = re.search(r"File Name:\s*(\S+)", blk).group(1)
            st, en = re.search(r"File Start Time:\s*(\S+)", blk), re.search(r"File End Time:\s*(\S+)", blk)
            s = [int(v) for v in re.findall(r"Seizure\s*\d*\s*Start Time:\s*(\d+)", blk)]
            e = [int(v) for v in re.findall(r"Seizure\s*\d*\s*End Time:\s*(\d+)", blk)]
            anf = [f"{a}–{b} s" for a, b in zip(s, e)]
            de = (f"epileptische Anfälle im EEG ({len(anf)}): " + ", ".join(anf) if len(anf) > 1 else
                  f"epileptischer Anfall im EEG: {anf[0]}" if anf else "kein Anfall (interiktal)")
            mm = j(sex, f"{alter} J." if alter else "", "dieselbe Person wie chb01" if case == "chb21" else "",
                   f"Aufnahme {st.group(1)}–{en.group(1)}" if st and en else "", "256 Hz, Skalp-EEG 10-20 bipolar")
            yield (fn, case, f"{len(anf)} seizure(s)" + (": " + ", ".join(anf) if anf else ""), de, mm, ODC,
                   f"chbmit/1.0.0/{case}/{fn}", fn)


# =========================================================================== TotalSegmentator
TS_PATH = {"no_pathology": "ohne Pathologie", "tumor": "Tumor", "unclear": "unklarer Befund",
           "vascular": "vaskuläre Pathologie", "trauma": "Trauma", "inflammation": "Entzündung",
           "other": "andere Pathologie", "bleeding": "Blutung", "": "keine Angabe zur Pathologie"}


def totalseg():
    r = raw("TotalSegmentator")
    namen = {e[0] for e in json.loads((r / "v300_namelist.json").read_text())}
    for x in lese_csv(r / "meta.csv", ";"):
        sid = x["image_id"]
        pfad = f"Totalsegmentator_dataset_v300/{sid}/ct.nii.gz"
        loc = x["pathology_location"]
        mm = j(f"{zahl(x['age'])} J." if zahl(x["age"]) else "", {"m": "m", "f": "w"}.get(x["gender"], ""),
               ("CT " + x["study_type"][3:]) if x["study_type"].startswith("ct ") else x["study_type"],
               " ".join(v for v in (x["manufacturer"], x["scanner_model"]) if v),
               f"{x['kvp']} kV" if x["kvp"] else "", f"Kernel {x['convolution_kernel']}" if x["convolution_kernel"] else "",
               f"Schicht {zahl(x['slice_thickness'])} mm" if zahl(x["slice_thickness"]) else "",
               f"Klinik {x['institute']}" if x["institute"] else "", f"Split {x['split']}" if x["split"] else "",
               "" if pfad in namen else "ct.nii.gz nicht in ZIP-Liste")
        yield (sid + "/ct.nii.gz", sid, f"{x['pathology']} @ {loc}" if loc else x["pathology"],
               TS_PATH.get(x["pathology"], x["pathology"]) + (f" ({loc})" if loc and loc != "unclear" else ""),
               mm, CC, "Totalsegmentator_dataset_v300.zip/" + pfad, sid)


# =========================================================================== Medical Segmentation Decathlon
MSD_INFO = {
    "Task01_BrainTumour": ("Hirntumor (Gliom: Glioblastom/niedriggradiges Gliom)", "MRT FLAIR+T1+T1-KM+T2"),
    "Task02_Heart": ("Linker Vorhof (Segmentierung)", "MRT"),
    "Task03_Liver": ("Leber und Lebertumoren", "CT"),
    "Task04_Hippocampus": ("Hippocampus (Segmentierung)", "MRT T1"),
    "Task05_Prostate": ("Prostata (periphere Zone/Transitionszone)", "MRT T2+ADC"),
    "Task06_Lung": ("Lungentumor (nicht-kleinzelliges Bronchialkarzinom)", "CT"),
    "Task07_Pancreas": ("Pankreas und Pankreas-Raumforderung", "CT"),
    "Task08_HepaticVessel": ("Lebergefäße und Lebertumoren", "CT"),
    "Task09_Spleen": ("Milz (Segmentierung)", "CT"),
    "Task10_Colon": ("Kolonkarzinom", "CT")}


def msd():
    r = raw("MSD")
    for task, (de, mod) in MSD_INFO.items():
        f = r / f"{task}_members.json"
        if not f.exists():
            print("  fehlt:", f.name)
            continue
        for e in json.loads(f.read_text()):
            n = e["name"]
            fn = n.rsplit("/", 1)[-1]
            if fn.startswith(".") or not fn.endswith(".nii.gz") or "/images" not in n:
                continue
            tr = "/imagesTr/" in n
            yield (fn, fn[:-7], task, de, j(mod, "Training mit Segmentierung" if tr else "Test ohne Label",
                                          f"{e.get('size', 0) / 1e6:.1f} MB".replace(".", ",")),
                   "CC BY-SA 4.0", f"{task}.tar/{n}", n)


# =========================================================================== ISIC-Archiv
# API v2: GET /api/v2/images/search/?query=<DSL>&limit=100[&cursor=…] – Cursor-Paginierung, höchstens 100 Bilder
# je Seite ("limit" darüber wird gekappt), "count" nur auf Seite 1. Der Lizenzfilter steht in der Such-DSL.
# Jede Rohseite wird gzip-komprimiert unter scratchpad/raw/ISIC/katalog/seiten/ abgelegt, der nächste Cursor in
# stand.json -> ein Abbruch wird beim nächsten Aufruf fortgesetzt. Neu laden: Ordner katalog/ löschen.
ISIC_SUCHE = "https://api.isic-archive.com/api/v2/images/search/"
ISIC_Q = "copyright_license:CC-0 OR copyright_license:CC-BY"
ISIC_OK = ("CC-0", "CC-BY")
ISIC_SEITE = "https://api.isic-archive.com/images/{}/"  # stabile Bildseite (keine ablaufenden S3-Links)
ISIC_TBP_TEIL = "TBP-Kacheln"  # TBP-Kacheln/-Übersichtskacheln -> 12_ISIC_TBP-Kacheln_katalog.csv.gz (Dateigröße)


def _isic_ordner():
    d = raw("ISIC") / "katalog"
    (d / "seiten").mkdir(parents=True, exist_ok=True)
    return d


def _json_atomar(p, obj):
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def _isic_get(sess, params, versuche=7):
    fehler = ""
    for i in range(versuche):
        warte = 0
        try:
            r = sess.get(ISIC_SUCHE, params=params, timeout=90)
            if r.status_code == 200:
                return r.json()
            fehler = f"HTTP {r.status_code}"
            if r.status_code in (400, 401, 403, 404, 407):  # Sperre/Fehlbedienung: nicht wiederholen, keine Umwege
                raise RuntimeError(f"ISIC-API {fehler}: {r.text[:200]!r} – Stand gespeichert, Abruf angehalten")
            if r.status_code == 429:
                ra = str(r.headers.get("Retry-After", "")).strip()
                warte = int(ra) if ra.isdigit() else 0
        except RuntimeError:
            raise
        except Exception as e:  # noqa: BLE001 – Netzfehler/JSON-Fehler: später erneut
            fehler = repr(e)[:200]
        warte = max(warte, min(300, 10 * 2 ** i))
        print(f"  ISIC-Abruf: {fehler}, neuer Versuch in {warte} s", flush=True)
        time.sleep(warte)
    raise RuntimeError(f"ISIC-API antwortet nicht ({fehler}) – Stand gespeichert, später fortsetzen")


def _isic_abruf(pause=0.8):
    """Lädt die Metadaten aller CC-0/CC-BY-Bilder seitenweise (sequenziell, Pause je Seite; fortsetzbar)."""
    d = _isic_ordner()
    sp = d / "stand.json"
    st = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    if st.get("query") != ISIC_Q:
        st = {"query": ISIC_Q, "limit": 100, "seiten": 0, "cursor": None, "count": None, "fertig": False,
              "begonnen": time.strftime("%Y-%m-%d %H:%M:%S")}
    if st["fertig"]:
        return st
    sperre = d / "abruf.lock"  # verhindert zwei gleichzeitige Abrufe (z. B. Hintergrundlauf + "alle")
    try:
        fd = os.open(sperre, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        pid = sperre.read_text().strip()
        if pid.isdigit() and Path(f"/proc/{pid}").exists():
            raise RuntimeError(f"ISIC-Abruf läuft bereits (PID {pid})") from None
        sperre.unlink()
        fd = os.open(sperre, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    sess, t0, n0 = kt.session(), time.time(), st["seiten"]
    try:
        while not st["fertig"]:
            params = {"query": ISIC_Q, "limit": 100}
            if st["cursor"]:
                params["cursor"] = st["cursor"]
            antwort = _isic_get(sess, params)
            nr = st["seiten"] + 1
            ziel = d / "seiten" / f"s{nr:05d}.json.gz"
            tmp = ziel.with_name(ziel.name + ".tmp")
            tmp.write_bytes(gzip.compress(json.dumps(antwort, ensure_ascii=False).encode("utf-8"), 6))
            tmp.replace(ziel)
            nxt = antwort.get("next") or ""  # nur den Cursor übernehmen, URL selbst bauen (Antwort nicht vertrauenswürdig)
            cur = urllib.parse.parse_qs(urllib.parse.urlsplit(nxt).query).get("cursor", [None])[0] if nxt else None
            if antwort.get("count") is not None:
                st["count"] = antwort["count"]
            st.update(seiten=nr, cursor=cur, fertig=cur is None, bilder_letzte_seite=len(antwort.get("results") or []),
                      stand=time.strftime("%Y-%m-%d %H:%M:%S"))
            _json_atomar(sp, st)
            if nr % 100 == 0 or st["fertig"] or nr == n0 + 1:
                ges = -(-(st["count"] or 0) // 100) or "?"
                print(f"  ISIC: Seite {nr}/{ges} ({(time.time() - t0) / max(1, nr - n0):.2f} s/Seite)", flush=True)
            if not st["fertig"]:
                time.sleep(pause)
    finally:
        sperre.unlink(missing_ok=True)
    return st


# Feste Zuordnung der ISIC-Diagnose-Hierarchie (diagnosis_1…5, Werte wörtlich wie in der API) -> deutsch.
# Unbekannte neue Werte erscheinen als "<Original> (engl.)" und sollten hier ergänzt werden.
ISIC_DIGNITAET = {"Benign", "Malignant", "Indeterminate"}
ISIC_DX_DE = {
    # diagnosis_1 – Dignität
    "Benign": "benigne", "Malignant": "maligne", "Indeterminate": "unklare Dignität",
    # diagnosis_2 – Gruppe
    "Benign melanocytic proliferations": "benigne melanozytäre Proliferation",
    "Benign epidermal proliferations": "benigne epidermale Proliferation",
    "Benign adnexal epithelial proliferations - Apocrine or Eccrine": "benigner Adnextumor (apokrin/ekkrin)",
    "Benign adnexal epithelial proliferations - Follicular": "benigner Adnextumor (follikulär)",
    "Benign adnexal epithelial proliferations - Sebaceous": "benigner Adnextumor (Talgdrüse)",
    "Benign soft tissue proliferations - Fibro-histiocytic": "benigne Weichgewebsproliferation (fibrohistiozytär)",
    "Benign soft tissue proliferations - Vascular": "benigne Gefäßproliferation",
    "Benign soft tissue proliferations - Neural": "benigne Weichgewebsproliferation (neural)",
    "Collision - Only benign proliferations": "Kollisionsläsion (nur benigne Anteile)",
    "Collision - At least one malignant proliferation": "Kollisionsläsion (mind. ein maligner Anteil)",
    "Exogenous": "exogene Veränderung",
    "Flat melanotic pigmentations - not melanocytic nevus": "flache melanotische Pigmentierung (kein Nävus)",
    "Hemorrhagic lesions": "hämorrhagische Läsion (Einblutung)",
    "Inflammatory or infectious diseases": "entzündliche oder infektiöse Dermatose",
    "Indeterminate epidermal proliferations": "epidermale Proliferation unklarer Dignität",
    "Indeterminate melanocytic proliferations": "melanozytäre Proliferation unklarer Dignität",
    "Malignant adnexal epithelial proliferations - Follicular": "maligner Adnextumor (follikulär)",
    "Malignant epidermal proliferations": "maligne epidermale Proliferation",
    "Malignant melanocytic proliferations (Melanoma)": "maligne melanozytäre Proliferation (Melanom)",
    "Malignant adnexal epithelial proliferations - Apocrine or Eccrine": "maligner Adnextumor (apokrin/ekkrin)",
    "Malignant soft tissue proliferations - Vascular": "maligne Gefäßproliferation",
    "Malignant soft tissue proliferations - Fibro-histiocytic": "maligne Weichgewebsproliferation (fibrohistiozytär)",
    "Benign - Other": "sonstige benigne Läsion", "Cysts": "Zyste",
    # diagnosis_3 – Diagnose
    "Nevus": "melanozytärer Nävus",
    "Melanoma Invasive": "invasives Melanom", "Melanoma in situ": "Melanoma in situ",
    "Melanoma, NOS": "Melanom o. n. A.", "Melanoma metastasis": "Melanommetastase",
    "Basal cell carcinoma": "Basalzellkarzinom", "Baso-squamous carcinoma": "basosquamöses Karzinom",
    "Squamous cell carcinoma in situ": "Plattenepithelkarzinom in situ",
    "Squamous cell carcinoma, Invasive": "invasives Plattenepithelkarzinom",
    "Squamous cell carcinoma, NOS": "Plattenepithelkarzinom o. n. A.",
    "Solar or actinic keratosis": "aktinische Keratose", "Seborrheic keratosis": "seborrhoische Keratose",
    "Lichen planus like keratosis": "lichenoide Keratose (LPLK)", "Solar lentigo": "Lentigo solaris",
    "Lentigo NOS": "Lentigo o. n. A.", "Lentigo simplex": "Lentigo simplex",
    "Ink-spot lentigo": "Ink-spot-Lentigo (retikuläre schwarze Lentigo)",
    "Mucosal melanotic macule": "melanotische Schleimhautmakula",
    "Atypical intraepithelial melanocytic proliferation": "atypische intraepitheliale melanozytäre Proliferation (AIMP)",
    "Atypical melanocytic neoplasm": "atypische melanozytäre Neoplasie", "Atypical Spitz tumor": "atypischer Spitz-Tumor",
    "Atypical proliferative nodules in congenital melanocytic nevus":
        "atypische proliferative Knoten in kongenitalem melanozytärem Nävus",
    "Fibroepithelial polyp": "fibroepithelialer Polyp (Fibroma pendulans)", "Dermatofibroma": "Dermatofibrom",
    "Verruca": "Verruca (Warze)", "Clear cell acanthoma": "Klarzellakanthom", "Large cell acanthoma": "Großzellakanthom",
    "Epidermal nevus": "epidermaler Nävus", "Scar": "Narbe", "Neurofibroma": "Neurofibrom",
    "Hemangioma": "Hämangiom", "Angiokeratoma": "Angiokeratom", "Angiofibroma": "Angiofibrom",
    "Pyogenic granuloma": "Granuloma pyogenicum", "Hemorrhage": "Einblutung (Hämorrhagie)",
    "Sebaceous hyperplasia": "Talgdrüsenhyperplasie", "Sebaceous adenoma": "Talgdrüsenadenom",
    "Tattoo": "Tätowierung", "Foreign body granuloma": "Fremdkörpergranulom",
    "Lymphangioma": "Lymphangiom", "Vascular spider": "Spider-Nävus (Naevus araneus)",
    "Kaposi sarcoma": "Kaposi-Sarkom", "Dermatofibrosarcoma protuberans": "Dermatofibrosarcoma protuberans",
    "Paget disease": "Morbus Paget der Haut (mammär/extramammär)",
    "Pigmented benign keratosis": "pigmentierte benigne Keratose", "Warty dyskeratoma": "warziges Dyskeratom",
    "Tricholemmoma": "Trichilemmom", "Porokeratosis": "Porokeratose",
    "Cafe au lait macule or patch": "Café-au-lait-Fleck",
    # diagnosis_4/5 – Subtyp
    "Nevus, Atypical, Dysplastic, or Clark": "atypischer/dysplastischer Nävus (Clark-Nävus)",
    "Nevus, Dysplastic": "dysplastischer Nävus", "Nevus, Clark": "Clark-Nävus", "Nevus, Atypical": "atypischer Nävus",
    "Nevus, NOS, Compound": "Compound-Nävus", "Nevus, NOS, Dermal": "dermaler Nävus",
    "Nevus, NOS, Junctional": "Junktionsnävus", "Nevus, Congenital": "kongenitaler Nävus",
    "Nevus, Congenital, by histopathological pattern": "kongenitaler Nävus (nach histologischem Muster)",
    "Nevus, Lentiginous": "lentiginöser Nävus", "Nevus, Recurrent or persistent": "Rezidivnävus (persistierender Nävus)",
    "Nevus, Combined": "kombinierter Nävus", "Nevus, Spitz": "Spitz-Nävus",
    "Nevus, Reed": "Reed-Nävus (pigmentierter Spindelzellnävus)", "Nevus, Halo": "Halo-Nävus",
    "Nevus, Acral": "akraler Nävus", "Nevus, Spilus": "Naevus spilus",
    "Blue nevus": "blauer Nävus (Naevus caeruleus)", "Blue nevus, Common": "gewöhnlicher blauer Nävus",
    "Melanoma Invasive, Superficial spreading": "superfiziell spreitendes Melanom (SSM)",
    "Melanoma Invasive, Nodular": "noduläres Melanom (NM)",
    "Melanoma Invasive, On chronically sun-exposed skin or lentigo maligna melanoma":
        "Lentigo-maligna-Melanom bzw. Melanom auf chronisch lichtgeschädigter Haut",
    "Melanoma Invasive, Acral or Acral-lentiginous": "akrales/akrolentiginöses Melanom (ALM)",
    "Melanoma Invasive, Associated with a nevus": "invasives Melanom, nävusassoziiert",
    "Melanoma Invasive, Arising in a congenital nevus": "invasives Melanom auf kongenitalem Nävus",
    "Melanoma Invasive, Nevoid": "nävoides Melanom",
    "Melanoma in situ, Lentigo maligna type": "Lentigo maligna (Melanoma in situ vom Lentigo-maligna-Typ)",
    "Melanoma in situ, Superficial spreading": "Melanoma in situ, superfiziell spreitend",
    "Melanoma in situ, associated with a nevus": "Melanoma in situ, nävusassoziiert",
    "Melanoma in situ, Recurrent or persistent": "Melanoma in situ, Rezidiv/persistierend",
    "Basal cell carcinoma, Superficial": "superfizielles Basalzellkarzinom",
    "Basal cell carcinoma, Nodular": "noduläres Basalzellkarzinom",
    "Basal cell carcinoma, Infiltrating": "infiltratives Basalzellkarzinom",
    "Basal cell carcinoma, Sclerosing or morpheaform": "sklerodermiformes Basalzellkarzinom",
    "Basal cell carcinoma, Fibroeipthelial": "fibroepitheliales Basalzellkarzinom (Pinkus-Tumor)",  # sic (API)
    "Basal cell carcinoma, Combined subtypes": "Basalzellkarzinom, Mischtyp",
    "Squamous cell carcinoma in situ, Bowens disease": "Morbus Bowen",
    "Squamous cell carcinoma, Invasive, Keratoacanthoma-type": "Plattenepithelkarzinom vom Keratoakanthom-Typ",
    "Actinic keratosis, Hypertrophic": "hypertrophe aktinische Keratose",
    "Actinic keratosis, Lichenoid": "lichenoide aktinische Keratose",
    "Actinic keratosis, Bowenoid": "bowenoide aktinische Keratose",
    "Actinic keratosis, Acantholytic": "akantholytische aktinische Keratose",
    "Dermatofibroma, Cellular": "zelluläres Dermatofibrom", "Hemangioma, Cherry": "seniles Angiom (Cherry-Angiom)",
    "Subcorneal and intracorneal hemorrhage": "subkorneale/intrakorneale Einblutung",
    "Seborrheic keratosis, Clonal": "klonale seborrhoische Keratose", "Paget disease, Mammary": "Morbus Paget der Mamille",
    "Melanoma in situ, Acral or acral-lentiginous": "Melanoma in situ, akral/akrolentiginös",
    "Angiofibroma, Facial": "faziales Angiofibrom",
    "Squamous cell carcinoma, Invasive, NOS, well differentiated":
        "invasives Plattenepithelkarzinom o. n. A., gut differenziert",
    "Nevus, Of special anatomic site": "Nävus an besonderer Lokalisation",
    "Nevus, Deep penetrating": "tief penetrierender Nävus",
}
ISIC_ORT_DE = {
    # anatom_site_1
    "Head and neck": "Kopf/Hals", "Trunk": "Rumpf", "Upper extremity": "obere Extremität",
    "Lower extremity": "untere Extremität", "Anogenital region": "Anogenitalregion",
    # anatom_site_2
    "Head": "Kopf", "Neck": "Hals", "Anterior trunk": "Rumpf vorn", "Posterior trunk": "Rücken",
    "Lateral trunk": "Rumpf seitlich (Flanke)", "Shoulder": "Schulter", "Upper arm": "Oberarm", "Elbow": "Ellenbogen",
    "Forearm": "Unterarm", "Wrist": "Handgelenk", "Hand": "Hand", "Buttock": "Gesäß", "Thigh": "Oberschenkel",
    "Knee": "Knie", "Lower leg": "Unterschenkel", "Ankle": "Sprunggelenk/Knöchel", "Foot": "Fuß",
    "Genital region": "Genitalregion",
    # anatom_site_3
    "Face": "Gesicht", "Scalp": "Kopfhaut", "Ear": "Ohr", "Nape of neck": "Nacken", "Front of neck": "Hals vorn",
    "Side of neck": "Hals seitlich", "Supraclavicular region": "Supraklavikularregion",
    "Anterior chest": "Brustwand vorn", "Lateral chest": "Brustwand seitlich", "Anterior abdomen": "Bauchwand vorn",
    "Lateral abdomen": "Bauchwand seitlich", "Axilla": "Achselhöhle", "Upper back": "oberer Rücken",
    "Mid back": "mittlerer Rücken", "Lower back": "unterer Rücken", "Anterior shoulder": "Schulter vorn",
    "Posterior shoulder": "Schulter hinten", "Lateral shoulder": "Schulter seitlich",
    "Posterior upper arm": "Oberarm hinten (Streckseite)", "Antecubital fossa": "Ellenbeuge",
    "Anterior upper arm": "Oberarm vorn", "Lateral elbow": "Ellenbogen außen",
    "Dorsal forearm": "Unterarm dorsal (Streckseite)", "Dorsal wrist": "Handgelenk dorsal",
    "Volar wrist": "Handgelenk volar", "Dorsum of hand": "Handrücken",
    "Palm of hand": "Handfläche", "Fingers and thumb": "Finger/Daumen", "Anterior thigh": "Oberschenkel vorn",
    "Posterior thigh": "Oberschenkel hinten", "Lateral thigh": "Oberschenkel außen", "Medial thigh": "Oberschenkel innen",
    "Lateral knee": "Knie außen", "Medial knee": "Knie innen", "Popliteal fossa": "Kniekehle",
    "Shin": "Schienbeinregion", "Calf": "Wade", "Anterior ankle": "Sprunggelenk vorn",
    "Lateral ankle": "Außenknöchel", "Medial ankle": "Innenknöchel", "Achilles region": "Achillessehnenregion",
    "Dorsum of foot": "Fußrücken", "Sole of foot": "Fußsohle", "Toes": "Zehen",
    "Perigenital region": "Perigenitalregion", "Scrotum": "Skrotum",
    # anatom_site_4
    "Forehead": "Stirn", "Temple": "Schläfe", "Cheek": "Wange", "Nose": "Nase", "Chin": "Kinn",
    "Oral region": "Mundregion", "Orbital region": "Augenregion", "Pinna": "Ohrmuschel",
    "Frontal scalp": "Kopfhaut frontal", "Parietal scalp": "Kopfhaut parietal", "Vertex of scalp": "Scheitel (Vertex)",
    "Occipital scalp": "Kopfhaut okzipital", "Upper anterior chest": "obere Brustwand vorn",
    "Lower anterior chest": "untere Brustwand vorn", "Breast": "Brust (Mamma)",
    "Upper anterior abdomen": "Oberbauch", "Mid anterior abdomen": "Mittelbauch",
    "Lower anterior abdomen": "Unterbauch", "Periumbilical region": "Periumbilikalregion",
    "Suprapubic region": "Suprapubisch", "Paraspinal upper back": "oberer Rücken paravertebral",
    "Lateral upper back": "oberer Rücken seitlich", "Lateral mid back": "mittlerer Rücken seitlich",
    "Paraspinal lower back": "unterer Rücken paravertebral", "Lateral lower back": "unterer Rücken seitlich",
    "Hip": "Hüfte", "Upper medial thigh": "Oberschenkel innen proximal", "Posterior calf": "Wade hinten",
    "Lateral calf": "Wade außen", "Medial calf": "Wade innen", "Heel": "Ferse",
    "Plantar surface of forefoot": "Vorfußsohle", "Thumb": "Daumen", "Index finger": "Zeigefinger",
    "Middle finger": "Mittelfinger", "Great toe": "Großzehe", "Fourth toe": "4. Zehe", "Fifth toe": "Kleinzehe",
    # anatom_site_5
    "Upper cheek": "Wange oben", "Central cheek": "Wange Mitte", "Lower cheek": "Wange unten",
    "Lateral cheek": "Wange seitlich", "Dorsum of nose": "Nasenrücken", "Tip of nose": "Nasenspitze",
    "Ala nasi": "Nasenflügel", "Lateral side wall of nose": "Nasenseitenwand", "Perinasal region": "Perinasalregion",
    "Nasolabial fold": "Nasolabialfalte", "Lip": "Lippe", "Upper lip": "Oberlippe", "Lower lip": "Unterlippe",
    "Eyelid": "Augenlid", "Periorbital region": "Periorbitalregion", "Helix of pinna": "Helix (Ohrmuschelrand)",
    "Clavicle": "Schlüsselbeinregion", "Infraclavicular region": "Infraklavikularregion",
    "Presternal region": "Prästernalregion", "Areola": "Areola (Warzenhof)",
    "Inframammary flexure": "Submammärfalte", "Axillary tail of breast": "axillärer Ausläufer der Brustdrüse",
    "Mons pubis": "Mons pubis", "Inguinal region": "Leistenregion",
    # anatom_site_special
    "acral NOS": "akral o. n. A.", "acral palms or soles": "akral (Handfläche/Fußsohle)",
    "oral or genital": "oral/genital",
    # älteres Schema anatom_site_general
    "head/neck": "Kopf/Hals", "anterior torso": "Rumpf vorn", "posterior torso": "Rücken",
    "lateral torso": "Rumpf seitlich", "upper extremity": "obere Extremität", "lower extremity": "untere Extremität",
    "palms/soles": "Handfläche/Fußsohle", "oral/genital": "oral/genital",
}
ISIC_KOPF = {"Head and neck", "head/neck"}
ISIC_UEBERSICHT = {"clinical: overview"}  # immer ACHTUNG; andere Übersichten nur bei unbekannter Lokalisation
ISIC_BILDTYP = {"dermoscopic": "dermatoskopisch", "clinical: close-up": "klinisch (Nahaufnahme)",
                "clinical: overview": "klinisch (Übersicht)", "TBP tile: close-up": "TBP-Kachel",
                "TBP tile: overview": "TBP-Übersichtskachel", "RCM: tile": "RCM-Einzelbild (konfokale Mikroskopie)",
                "RCM: mosaic": "RCM-Mosaik (konfokale Mikroskopie)", "RCM: macroscopic": "RCM-Makrofoto"}
ISIC_DERMTYP = {"contact non-polarized": "Kontakt, unpolarisiert", "contact polarized": "Kontakt, polarisiert",
                "non-contact polarized": "kontaktfrei, polarisiert"}
ISIC_TBP = {"3D: white": "Weißlicht", "3D: XP": "kreuzpolarisiert", "2D": "2D"}
ISIC_SICHERUNG = {"histopathology": "histologisch gesichert", "single image expert consensus": "Expertenkonsens",
                  "serial imaging showing no change": "Verlauf unverändert",
                  "single contributor clinical assessment": "klinische Einschätzung"}
ISIC_BEARB = {"altered": "nachbearbeitet"}  # "instrument only" (nur geräteseitig) = Normalfall, nicht vermerkt
ISIC_BEITRAG = {  # lange attribution -> Kurzform (Volltext in der README); alle übrigen wörtlich
    "Memorial Sloan Kettering Cancer Center": "MSKCC",
    "Frazer Institute, The University of Queensland, Dermatology Research Centre": "UQ Frazer",
    "The University of Queensland Diamantina Institute, The University of Queensland, Dermatology Research Centre":
        "UQ Diamantina",
    "Department of Dermatology, Hospital Clínic de Barcelona and Frazer Institute, The University of Queensland, "
    "Dermatology Research Centre": "Clínic Barcelona + UQ Frazer",
    "Department of Dermatology, University of Athens, Andreas Syggros Hospital of Skin and Venereal Diseases, "
    "Alexander Stratigos, Konstantinos Liopyris": "Univ. Athen/Syggros",
    "MEL-SELF Trial, https://www.sydney.edu.au/medicine-health/our-research/research-centres/melself-project.html":
        "MEL-SELF",
    "Federal University of Espírito Santo (UFES)": "UFES",
}


def _isic_dx(c):
    """(diagnose_original, diagnose_de) aus der Diagnose-Hierarchie diagnosis_1…5."""
    ebenen = [str(c[f"diagnosis_{i}"]).strip() for i in range(1, 6) if c.get(f"diagnosis_{i}") not in (None, "")]
    if not ebenen and c.get("diagnosis"):  # älteres Metadatenschema
        ebenen = [str(c["diagnosis"]).strip()]
    if not ebenen:
        return "", "ohne Diagnose"

    def de(t):
        return ISIC_DX_DE.get(t) or f"{t} (engl.)"
    if c.get("diagnosis_3"):
        haupt = de(str(c["diagnosis_3"]).strip())
    elif c.get("diagnosis_2"):
        haupt = de(str(c["diagnosis_2"]).strip()) + " o. n. A."
    else:
        haupt = de(ebenen[0]) + (" o. n. A." if ebenen[0] in ISIC_DIGNITAET else "")
    fein = next((str(c[f"diagnosis_{i}"]).strip() for i in (5, 4) if c.get(f"diagnosis_{i}")), "")
    return " > ".join(ebenen), haupt + (f" – {de(fein)}" if fein else "")


def _isic_ort(c):
    teile = [str(c[f"anatom_site_{i}"]).strip() for i in range(1, 6) if c.get(f"anatom_site_{i}")]
    if not teile and c.get("anatom_site_general"):  # älteres Metadatenschema
        teile = [str(c["anatom_site_general"]).strip()]
    ort = " > ".join(ISIC_ORT_DE.get(t) or f"{t} (engl.)" for t in teile)
    sp = c.get("anatom_site_special")
    if sp:
        ort = j(ort, ISIC_ORT_DE.get(str(sp)) or f"{sp} (engl.)")
    return ort, teile


def _isic_zeile(r):
    iid = r["isic_id"]
    md = r.get("metadata") or {}
    c, a = md.get("clinical") or {}, md.get("acquisition") or {}
    do, dd = _isic_dx(c)
    ort, teile = _isic_ort(c)
    bt, dt, tt = (str(x or "") for x in (a.get("image_type"), a.get("dermoscopic_type"), c.get("tbp_tile_type")))
    bild = ISIC_BILDTYP.get(bt, f"{bt} (engl.)" if bt else "Bildtyp k. A.")
    if dt:
        bild += f" ({ISIC_DERMTYP.get(dt, dt)})"
    if tt:
        bild += f" ({ISIC_TBP.get(tt, tt)})"
    kopf = any(t in ISIC_KOPF for t in teile)
    sicherung = str(c.get("diagnosis_confirm_type") or "")
    alter, dicke = c.get("age_approx"), zahl(c.get("mel_thick_mm"))
    attr = str(r.get("attribution") or "").strip()
    mm = j(f"{alter} J." if alter not in (None, "") else "",
           {"male": "m", "female": "w"}.get(str(c.get("sex", "")).lower(), ""),
           f"Fitzpatrick {c['fitzpatrick_skin_type']}" if c.get("fitzpatrick_skin_type") else "",
           ort or "Lokalisation k. A.", bild,
           f"{a['pixels_x']}×{a['pixels_y']} px" if a.get("pixels_x") and a.get("pixels_y") else "",
           ISIC_SICHERUNG.get(sicherung, f"Sicherung: {sicherung}") if sicherung else "",
           f"Ø {zahl(c['clin_size_long_diam_mm'])} mm" if zahl(c.get("clin_size_long_diam_mm")) else "",
           f"Breslow {dicke} mm" if dicke else "",
           "ulzeriert" if c.get("mel_ulcer") is True else "",
           f"Mitosen {str(c['mel_mitotic_index']).replace('^2', '²')}" if c.get("mel_mitotic_index") else "",
           "Melanom in Eigenanamnese" if c.get("personal_hx_mm") is True else "",
           "Melanom in Familienanamnese" if c.get("family_hx_mm") is True else "",
           f"Aufnahmetag {c['acquisition_day']}" if c.get("acquisition_day") not in (None, "") else "",
           ISIC_BEARB.get(str(a.get("image_manipulation") or ""), ""),
           f"Läsion {c['lesion_id']}" if c.get("lesion_id") else "",
           f"RCM-Fall {c['rcm_case_id']}" if c.get("rcm_case_id") else "",
           f"Beitrag: {ISIC_BEITRAG.get(attr, attr)}" if attr else "",
           "vermutlich Dublette zu PAD-UFES-20" if "Espírito Santo" in attr or "UFES" in attr else "",
           ("ACHTUNG Kopf/Hals – vor Nutzung prüfen/verpixeln" + ("" if kopf else " (Übersichtsaufnahme)"))
           if kopf or bt in ISIC_UEBERSICHT or (not teile and "overview" in bt) else "")
    return (iid, str(c.get("patient_id") or ""), do, dd, mm, str(r.get("copyright_license") or ""),
            ISIC_SEITE.format(iid), iid, ISIC_TBP_TEIL if bt.startswith("TBP") else "")


def _isic_zeilen(d=None):
    """Alle Zeilen aus den Rohseiten (ohne Netz). Dubletten über isic_id entfernt, sortiert nach isic_id."""
    d = d or _isic_ordner()
    zeilen, n, fremd = {}, 0, collections.Counter()
    for p in sorted((d / "seiten").glob("s*.json.gz")):
        for r in json.loads(gzip.decompress(p.read_bytes())).get("results") or []:
            n += 1
            if r.get("copyright_license") not in ISIC_OK:  # Lizenz je Bild erneut prüfen (kein NC)
                fremd[r.get("copyright_license")] += 1
                continue
            zeilen[r["isic_id"]] = _isic_zeile(r)
    print(f"  ISIC: {n} Datensätze gelesen, {len(zeilen)} eindeutige Bilder, "
          f"{n - len(zeilen) - sum(fremd.values())} Dubletten, verworfen (Lizenz): {dict(fremd) or 0}", flush=True)
    return [zeilen[k] for k in sorted(zeilen)]


def isic():
    st = _isic_abruf()
    zeilen = _isic_zeilen()
    if st.get("count") and st["count"] != len(zeilen):
        print(f"  Hinweis: API meldete {st['count']} Treffer, Katalog enthält {len(zeilen)}", flush=True)
    yield from zeilen


# =========================================================================== README
DL = {  # Downloadweg je Quelle: (Archiv/Ort, Größe, Hinweis)
    "NIH-CXR14": ("https://nihcc.app.box.com/v/ChestXray-NIHCC – images_001…012.tar.gz (Ordner images/)", "ca. 42 GB",
                  "Box-Direktlinks auch in batch_download_zips.py (scratchpad raw/NIH-CXR14)"),
    "PAD-UFES-20": ("https://data.mendeley.com/public-api/zip/zr7vgbcyr2/download/1 – darin images/imgs_part_1…3.zip",
                    "3 × ca. 1,2 GB", "„#“ trennt inneres ZIP und Datei"),
    "FracAtlas": ("https://doi.org/10.6084/m9.figshare.22363012 (ZIP: ndownloader.figshare.com/files/65518038)", "s. Figshare", ""),
    "GRAZPEDWRI-DX": ("https://doi.org/10.6084/m9.figshare.14825193 – images_part1…4.zip", "s. Figshare", ""),
    "HyperKvasir": ("https://osf.io/mh9sj/ – hyper-kvasir-labeled-images.zip", "s. OSF",
                    "zusätzlich ca. 99 000 unbeschriftete Bilder, Videos und 1 000 Polyp-Segmentierungen (nicht katalogisiert)"),
    "FetalPlanes": ("https://zenodo.org/records/3904280 – FETAL_PLANES_ZENODO.zip", "s. Zenodo", ""),
    "HC18": ("https://zenodo.org/records/1327317 – training_set.zip, test_set.zip", "s. Zenodo", "Trainingsteil mit Ellipsen-Annotation"),
    "PTB-XL": ("https://physionet.org/content/ptb-xl/1.0.3/ (S3: physionet-open/ptb-xl/1.0.3/) – WFDB-Signale, als EKG gerendert",
               "ca. 3 GB entpackt", "Bild = gerendertes 12-Kanal-EKG (wie im Archiv)"),
    "Kermany": ("https://data.mendeley.com/datasets/rscbjbr9sj/2 – ChestXRay2017.zip, OCT2017.tar.gz", "1,2 GB + 5,8 GB", ""),
    "PBC": ("https://data.mendeley.com/datasets/snkd93bnjr/1 – PBC_dataset_normal_DIB.zip", "s. Mendeley", ""),
    "NCT-CRC": ("https://zenodo.org/records/1214456 – NCT-CRC-HE-100K.zip, CRC-VAL-HE-7K.zip", "11,7 GB + ca. 0,8 GB", ""),
    "SCIN": ("öffentlicher GCS-Bucket gs://dx-scin-public-data/dataset/images/ (URL in Spalte download)", "ca. 10 400 PNG",
             "z. B. gsutil -m cp -r gs://dx-scin-public-data/dataset ."),
    "CirCor": ("https://physionet.org/content/circor-heart-sound/1.0.3/ – training_data/*.wav (+ .hea/.tsv)", "ca. 0,5 GB", "Bild = gerendertes Phonokardiogramm"),
    "MIT-BIH": ("https://physionet.org/content/mitdb/1.0.0/", "ca. 0,1 GB", "Bild = gerenderter EKG-Ausschnitt"),
    "CHB-MIT": ("https://physionet.org/content/chbmit/1.0.0/", "ca. 43 GB", "Bild = gerenderter EEG-Ausschnitt"),
    "TotalSegmentator": ("https://zenodo.org/records/22688904 – Totalsegmentator_dataset_v300.zip", "s. Zenodo", "je Fall ct.nii.gz + Segmentierungen"),
    "MSD": ("https://msd-for-monai.s3-us-west-2.amazonaws.com/<Task>.tar (http://medicaldecathlon.com/)", "zusammen ca. 50 GB",
            "CC BY-SA 4.0 = Weitergabe unter gleicher Lizenz"),
    "ISIC": ("Bildseite https://api.isic-archive.com/images/<bild_id>/ (Spalte download); Bilddatei laut "
             "https://api.isic-archive.com/api/v2/images/<bild_id>/ → files.full.url (Stand 12/2026 meist "
             "https://isic-archive.s3.us-east-1.amazonaws.com/images/<bild_id>.jpg, vereinzelt .png/.tif)",
             "zusammen ca. 106 GB (dermatoskopisch 85 GB, 85 RCM-Mosaike 17 GB, TBP-Kacheln 1,7 GB)",
             f"Massendownload mit dem offiziellen isic-cli, Suche `{ISIC_Q}`"),
}
UEBERSICHT = """| Quelle | Umfang (ca.) | Zugang | Lizenz |
|---|---|---|---|
| TCIA | > 200 Sammlungen, viele TB | NBIA Data Retriever / TCIA-REST-API je Sammlung | je Sammlung (CC BY 4.0, CC BY-NC, eingeschränkt) – einzeln prüfen |
| OpenNeuro | > 1 000 Datensätze (BIDS, MRT/EEG) | openneuro CLI oder `s3://openneuro.org/<ds>` | überwiegend CC0 |
| CAMELYON16/17 | 399 + 1 000 Ganzschnitte (WSI), mehrere 100 GB | AWS Open Data `s3://camelyon-dataset` | CC0 |
| Visible Human | Mann/Frau: Kryoschnitte, CT, MRT (mehrere 10 GB) | NLM-Server (https://www.nlm.nih.gov/research/visible/) | NLM-Nutzungsbedingungen |
| Wikimedia Commons | Millionen Dateien, Kategorien „Medical images“ u. a. | Kategorie-/Such-API | je Datei (CC0/CC BY/CC BY-SA …) |
| PMC Open Access | Millionen Abbildungen | OA-Web-Service/FTP, nur „commercial use“-Teilmenge (CC0/CC BY) | je Artikel |
| CDC PHIL | > 20 000 Bilder | https://phil.cdc.gov (Suche je Thema) | meist gemeinfrei, einzeln prüfen |
| Servier Medical Art | > 3 000 Illustrationen | https://smart.servier.com | CC BY 4.0 |
| OpenStax Anatomy & Physiology 2e | ca. 1 300 Abbildungen | GitHub-Repository des Buchs (media/) | CC BY 4.0 (Einzelabbildungen prüfen) |
| NIH BioArt | > 2 000 Illustrationen | https://bioart.niaid.nih.gov | gemeinfrei (Namensnennung erbeten) |
| PhysioNet (weitere) | > 300 Datensätze | https://physionet.org | je Datensatz (ODC-BY, CC BY, eingeschränkt) |
"""


def _isic_dateien(z):
    """README-Absatz zu den beiden ISIC-Dateien (Zeilen, Größe, Inhalt, Öffnen der .gz)."""
    if not z:
        return ""
    t = ["- Zwei Dateien (wegen der Dateigröße geteilt, gleiches Format, Archiv-Abgleich `im_archiv` in beiden):\n"]
    for d in z["teile"]:
        was = ("nur Kacheln aus der 3D-Ganzkörperfotografie (TBP-Kacheln und TBP-Übersichtskacheln), je Bild nur "
               "ca. 100–150 px – für Lehrfälle meist zu klein" if d["roh"] else
               "dermatoskopische, klinische (Nahaufnahme/Übersicht) und RCM-Bilder")
        t.append(f"  - `{d['name']}`: {d['n']:,} Bilder, {d['mb']:.1f} MB"
                 + (f" (gzip, entpackt {d['roh']:.1f} MB)" if d["roh"] else "") + f" – {was}; häufigste Diagnosen: "
                 + "; ".join(f"{a} ({b:,})" for a, b in d["top"]) + ".\n")
    t.append("  Die `.gz`-Datei vor dem Öffnen entpacken (Mac: Doppelklick im Finder oder `gunzip -k <datei>.csv.gz`; "
             "Windows: 7-Zip), dann die `.csv` in Excel öffnen.\n")
    return "".join(t)


def readme():
    zeilen = []
    for k, _ in QUELLEN:
        dateien = katalog_dateien(k)  # Hauptkatalog + ggf. gzip-Teilkataloge (ISIC: TBP-Kacheln)
        if not dateien:
            zeilen.append((k, None))
            continue
        teile = [(p, lies_katalog(p)) for p in dateien]
        rs = [r for _, tr in teile for r in tr]
        diag = collections.Counter(r["diagnose_de"] for r in rs)
        if k in ("NIH-CXR14",):
            diag = collections.Counter(t for r in rs for t in r["diagnose_de"].split(" + "))
        if k == "PTB-XL":
            diag = collections.Counter(t.replace(" (fraglich)", "") for r in rs for t in r["diagnose_de"].split(" + "))
        if k == "GRAZPEDWRI-DX":
            diag = collections.Counter(t for r in rs for t in r["diagnose_de"].split(" + "))
        if k == "MIT-BIH":
            diag = collections.Counter(re.sub(r" \d+ %", "", t) for r in rs for t in r["diagnose_de"].split(" · ")[0].split(" + "))
        if k == "CHB-MIT":
            diag = collections.Counter("kein Anfall" if "kein" in r["diagnose_de"] else "mit Anfall" for r in rs)
        if k == "ISIC":  # Hauptdiagnose (Ebene diagnosis_3) ohne Subtyp
            diag = collections.Counter(r["diagnose_de"].split(" – ")[0] for r in rs)
        pats = {r["patient_id"] for r in rs if r["patient_id"]}
        lz = collections.Counter(r["lizenz"] for r in rs)  # Lizenz je Bild (ISIC) -> Verteilung angeben
        liz = lz.most_common(1)[0][0] if len(lz) == 1 else " / ".join(f"{a} {b:,}" for a, b in lz.most_common())
        info = [dict(name=p.name, n=len(tr), mb=p.stat().st_size / 1e6,
                     roh=_entpackt(p) / 1e6 if p.name.endswith(".gz") else None,
                     top=collections.Counter(r["diagnose_de"].split(" – ")[0] for r in tr).most_common(3)) for p, tr in teile]
        datei = (f"`{info[0]['name']}`" if len(info) == 1 else " + ".join(
            f"`{d['name']}` ({d['n']:,} Z., {d['mb']:.1f} MB{' gzip' if d['roh'] else ''})" for d in info))
        zeilen.append((k, dict(n=len(rs), mb=sum(d["mb"] for d in info), pat=len(pats), arch=sum(1 for r in rs if r["im_archiv"]),
                               top=diag.most_common(10 if k == "ISIC" else 6), datei=datei, liz=liz, teile=info)))
    gesamt = sum(z["n"] for _, z in zeilen if z)
    mb = sum(z["mb"] for _, z in zeilen if z)
    t = [f"""# Bildkataloge – alle zugänglichen Bilder je Datenbank

Stand: {time.strftime('%d.%m.%Y')} · erzeugt mit `python3 -I werkzeuge/katalog.py alle` und `… readme`.
Die Kataloge listen **jedes verfügbare Bild** der Datensätze aus deren Metadaten – es wurden dafür **keine Bilder
geladen**. Sie dienen dazu, gezielt weitere Patientinnen/Patienten derselben Diagnose (Vielfalt) auszuwählen und die
Bilder bei Bedarf vollständig herunterzuladen. Insgesamt **{gesamt:,} Zeilen** in {sum(len(z['teile']) for _, z in zeilen if z)} Dateien
({mb:.1f} MB, .gz-Dateien komprimiert gezählt).

## Dateiformat
`<Nr>_<key>_katalog.csv` (Nr = Ordnernummer im Bildarchiv), UTF-8 mit BOM, Trennzeichen `;`, eine Zeile je Bild.
Sehr große Kataloge sind geteilt: der Teilkatalog `<Nr>_<key>_<Teil>_katalog.csv.gz` hat dasselbe Format, ist aber
gzip-komprimiert – erst entpacken (Mac: Doppelklick im Finder oder `gunzip -k <datei>.csv.gz`; Windows: 7-Zip
„Hier entpacken“), dann die `.csv` wie gewohnt in Excel öffnen; in Python/Colab direkt lesbar mit
`pandas.read_csv("<datei>.csv.gz", sep=";")`. Spalten:

| Spalte | Inhalt |
|---|---|
| quelle_key | Quellen-Schlüssel wie in `bildindex.csv` |
| bild_id | Dateiname/ID im Datensatz |
| patient_id | Patienten-/Fall-ID laut Datensatz (leer = vom Datensatz nicht angegeben) |
| diagnose_original | Original-Label(s) des Datensatzes |
| diagnose_de | deutsche Übertragung (feste Zuordnungstabelle je Quelle in `katalog.py`) |
| merkmale | was der Datensatz hergibt: Alter, Geschlecht, Seite/Region, Projektion/Ansicht, Hauttyp, Gerät, Symptome … |
| lizenz | Lizenz laut Datensatz |
| download | Pfad im Archiv (erste Komponente = Archivdatei, s. u.) oder direkte URL |
| im_archiv | KT-ID(s), falls das Bild schon im Bildarchiv liegt (Abgleich über die Original-ID in `bildindex.csv`) |

Zeilen mit **„ACHTUNG“** in `merkmale` (SCIN: Kopf/Hals; PAD-UFES-20: Gesicht, Nase, Ohr, Lippe, Hals, Kopfhaut;
ISIC: Lokalisation Kopf/Hals sowie klinische Übersichtsaufnahmen) können Gesichtsanteile zeigen – vor Nutzung prüfen
und ggf. verpixeln. Alters­angaben < 18 J. kennzeichnen Kinder (bei
Gesichtsbildern ausschließen).

## Umfang je Quelle
| Nr | Quelle | Datei | Bilder | Patienten/Fälle | im Archiv | MB | Lizenz |
|---|---|---|---:|---:|---:|---:|---|
"""]
    for k, z in zeilen:
        if z:
            t.append(f"| {NR[k]} | {k} | {z['datei']} | {z['n']:,} | {z['pat'] or '–'} | {z['arch']} | {z['mb']:.1f} | {z['liz']} |\n")
        else:
            t.append(f"| {NR[k]} | {k} | – | noch nicht erstellt | | | | |\n")
    t.append("\n## Häufigste Diagnosen (diagnose_de)\n")
    for k, z in zeilen:
        if z:
            t.append(f"- **{k}**: " + "; ".join(f"{d} ({n:,})" for d, n in z["top"]) + "\n")
    t.append("\n(NIH, GRAZPEDWRI-DX, PTB-XL: Mehrfach-Labels einzeln gezählt; MIT-BIH: Rhythmen je Aufnahme; "
             "CHB-MIT: EDF-Dateien mit/ohne Anfall; ISIC: Hauptdiagnose ohne Subtyp – in `diagnose_de` folgt der Subtyp "
             "nach „–“; „benigne o. n. A.“ = im Archiv nur als benigne eingestuft, ohne nähere Diagnose.)\n\n"
             "## Alle Bilder in voller Zahl laden\n"
             "Spalte `download` = Pfad innerhalb der unten genannten Archivdatei (bzw. URL); aus Platzgründen steht bei NIH nur das Archiv (Datei `images/<bild_id>`), bei NCT-CRC nur das ZIP (Pfad `<Set-Ordner>/<Klasse>/<bild_id>`, Klasse = diagnose_original) und bei Kermany-OCT nur `OCT2017.tar.gz` (Pfad `OCT2017/<Split>/<Klasse>/<bild_id>`; Spectralis-OCT der Makula). Große Archive am besten "
             "auf dem Mac (Google Drive for desktop o. ä.) laden und nur benötigte Dateien entpacken, z. B. "
             "`unzip archiv.zip 'pfad/datei.png'` bzw. `tar -xzf images_001.tar.gz images/00000001_000.png`.\n\n"
             "| Quelle | Downloadweg | Größe | Hinweis |\n|---|---|---|---|\n")
    for k, _ in QUELLEN:
        a, g, h = DL[k]
        t.append(f"| {k} | {a} | {g} | {h} |\n")
    t.append("""
## Lizenzhinweise
- CC BY 4.0 / ODC-BY 1.0: kommerzielle Nutzung erlaubt, **Namensnennung** (Datensatz + Zitation) auf jeder Fallseite.
- NIH ChestX-ray14: keine Nutzungsbeschränkung laut NIH Clinical Center (FAQ); Zitation erbeten.
- MSD: **CC BY-SA 4.0** – abgeleitete Bilder unter gleicher Lizenz weitergeben.
- SCIN: SCIN Data Use License – kommerziell erlaubt, Namensnennung; umfasst **keine** Persönlichkeits-/Bildrechte,
  Re-Identifikation verboten → Gesichtsanteile verpixeln.
- ISIC: Lizenz **je Bild** (Spalte `lizenz` wörtlich aus dem API-Feld `copyright_license`: `CC-0` = CC0 1.0,
  `CC-BY` = CC BY 4.0). Katalogisiert sind nur diese beiden; Bilder mit `CC-BY-NC` sind ausgeschlossen. Namensnennung:
  `attribution` (in `merkmale` als „Beitrag: …“, lange Angaben gekürzt – Volltext unten) + „ISIC Archive“ + Bild-ID;
  vor Übernahme Lizenz und attribution über die API erneut abrufen.
- Labels stammen aus den Datensätzen (teils automatisch/NLP, z. B. NIH) – vor Lehreinsatz ärztlich prüfen.

## ISIC – Lesehilfe
""" + _isic_dateien(dict(zeilen).get("ISIC")) + """- Bildtyp: dermatoskopisch (mit Kontakt/Polarisation, falls angegeben), klinisch (Nahaufnahme/Übersicht),
  **TBP-Kachel** = Ausschnitt aus einer 3D-Ganzkörperfotografie (Total Body Photography, ca. 100–150 px, Weißlicht oder
  kreuzpolarisiert; Übersichtskachel = größerer Ausschnitt), RCM = konfokale Reflexionsmikroskopie.
- Alter = `age_approx` (auf 5 Jahre gerundet). „Aufnahmetag“ = `acquisition_day` (Bezugspunkt im Archiv nicht
  angegeben, teils fünfstellig) – nur als Abstand zwischen Bildern derselben Person/Läsion verwenden (Verlaufsserien).
  „Ø“ = größter klinischer Durchmesser, „Breslow“ = Tumordicke, „Sicherung“ = `diagnosis_confirm_type`.
- „vermutlich Dublette zu PAD-UFES-20“: Bilder der Universidade Federal do Espírito Santo (2 298 – genau so viele wie
  Katalog 10, PAD-UFES-20; nicht bildweise abgeglichen) – nur aus einer der beiden Quellen verwenden.
- Kurzformen in „Beitrag: …“ (für die Namensnennung den Volltext verwenden):
""" + "".join(f"  - {kurz} = „{voll}“\n" for voll, kurz in ISIC_BEITRAG.items()) + """
## Weitere Quellen ohne Einzelbild-Katalog (Übersicht)
""" + UEBERSICHT)
    (KAT / "README.md").write_text("".join(t), encoding="utf-8")
    print("README.md geschrieben:", gesamt, "Zeilen,", f"{mb:.1f} MB")

# =========================================================================== Steuerung
QUELLEN = [("NIH-CXR14", nih), ("PAD-UFES-20", pad), ("FracAtlas", fracatlas), ("GRAZPEDWRI-DX", graz),
           ("HyperKvasir", hyperkvasir), ("FetalPlanes", fetalplanes), ("HC18", hc18), ("PTB-XL", ptbxl),
           ("Kermany", kermany), ("PBC", pbc), ("NCT-CRC", nct), ("SCIN", scin), ("ISIC", isic), ("CirCor", circor),
           ("MIT-BIH", mitbih), ("CHB-MIT", chbmit), ("TotalSegmentator", totalseg), ("MSD", msd)]


def listen():
    for name, fn in (("HC18-Test", _hc18_test), ("NCT-VAL-7K", _nct_val_namen), ("PBC", _pbc_namen),
                     ("Kermany-OCT", _oct_namen)):
        t0 = time.time()
        try:
            out = fn()
            print(f"{name}: ok ({len(out) if isinstance(out, list) else out}) in {time.time() - t0:.0f} s", flush=True)
        except Exception as e:
            print(f"{name}: FEHLER {e!r}", flush=True)


def main(argv):
    if not argv:
        print(__doc__)
        return
    if argv == ["listen"]:
        return listen()
    if argv == ["readme"]:
        return readme()
    keys = [k for k, _ in QUELLEN] if argv == ["alle"] else argv
    fn = dict(QUELLEN)
    for k in keys:
        if k not in fn:
            print("unbekannte Quelle:", k)
            continue
        t0 = time.time()
        try:
            schreibe(k, fn[k]())
        except Exception as e:
            print(f"{k}: FEHLER {e!r}", flush=True)
        print(f"  ({time.time() - t0:.0f} s)", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
