"""GRAZPEDWRI-DX – kindliche Handgelenk-Traumaröntgenbilder (Graz) für Klinik Trainer.

Quelle: Nagy E, Janisch M, Hržić F, Sorantin E, Tschauner S. A pediatric wrist trauma X-ray dataset
    (GRAZPEDWRI-DX) for machine learning. Sci Data 2022;9:222. doi:10.1038/s41597-022-01328-z
    Daten: figshare, doi:10.6084/m9.figshare.14825193 (Version 2)
    API: https://api.figshare.com/v2/articles/14825193 (dataset.csv, folder_structure.zip, images_part1-4.zip)

Lizenz (verifiziert; das strukturierte Lizenzfeld der figshare-API ist LEER):
    Sci Data 2022, Abschnitt "Usage Notes" (PMC9122976): "The dataset is made freely available for any purpose.
    The data provided within this work are free to copy, share or redistribute in any medium or format. The data
    might be adapted, remixed, transformed, and built upon. The dataset is licensed under a Creative Commons
    “Attribution 4.0 International” license (CC BY 4.0) (https://creativecommons.org/licenses/by/4.0/). Users are
    prohibited to attempt re-identification of personal patient information."

Datenschutz: Bilder sind laut Publikation de-identifiziert, eingebrannte Texte wurden mit schwarzen Balken
maskiert; die Objektklasse "text" markiert v. a. Seitenmarker (L/R). Jede Auswahl wird visuell geprüft.
Keine Re-Identifikationsversuche. Die Jupyter-Notebooks im Archiv werden NICHT ausgeführt.

Bilder: 16-bit-PNG -> 8 bit mit Perzentil-Fensterung (kt.to_uint8), sonst unverändert.

Aufruf (immer ``python3 -I``):
    python3 -I GRAZPEDWRI-DX.py meta        # dataset.csv, Annotationen, Inhaltsverzeichnisse der Bild-ZIPs
    python3 -I GRAZPEDWRI-DX.py kandidaten  # Kandidaten je Kategorie gezielt per Range-Request holen
    python3 -I GRAZPEDWRI-DX.py sheets      # Kontaktbögen (8 bit, mit Boxen) nach staging/_intern
    python3 -I GRAZPEDWRI-DX.py build       # Auswahl -> staging + manifest.jsonl
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import csv
import io
import json
import random
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

KEY = "GRAZPEDWRI-DX"
ARTICLE_API = "https://api.figshare.com/v2/articles/14825193"
DATENSATZ_URL = "https://doi.org/10.6084/m9.figshare.14825193"
CSV_URL = "https://ndownloader.figshare.com/files/35026432"
STRUKTUR_URL = "https://ndownloader.figshare.com/files/34268819"
TEILE = {  # images_partN.zip -> Download-URL (aus der figshare-API)
    "images_part1.zip": "https://ndownloader.figshare.com/files/34268828",
    "images_part2.zip": "https://ndownloader.figshare.com/files/34268849",
    "images_part3.zip": "https://ndownloader.figshare.com/files/34268864",
    "images_part4.zip": "https://ndownloader.figshare.com/files/34268891",
}
KLASSEN = ["boneanomaly", "bonelesion", "foreignbody", "fracture", "metal", "periostealreaction",
           "pronatorsign", "softtissue", "text"]      # Reihenfolge aus yolov5/meta.yaml
RAW = kt.raw_dir(KEY)
KAND = RAW / "kandidaten"
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"


# --------------------------------------------------------------------------- Metadaten
def meta():
    kt.download(CSV_URL, RAW / "dataset.csv")
    kt.download(STRUKTUR_URL, RAW / "folder_structure.zip")      # 26 MB: Annotationen, keine Bilder
    z = zipfile.ZipFile(RAW / "folder_structure.zip")
    labels = {}
    for n in z.namelist():
        if n.startswith("yolov5/labels/") and n.endswith(".txt"):
            objs = []
            for line in z.read(n).decode("ascii", "replace").splitlines():
                p = line.split()
                if len(p) == 5:
                    objs.append([KLASSEN[int(p[0])]] + [float(v) for v in p[1:]])   # Klasse, cx, cy, w, h
            labels[Path(n).stem] = objs
    (RAW / "yolo_labels.json").write_text(json.dumps(labels))
    print("YOLO-Label-Dateien:", len(labels))
    # Inhaltsverzeichnisse der vier Bild-ZIPs (nur das zentrale Verzeichnis wird per Range-Request gelesen)
    ort = {}
    for teil, url in TEILE.items():
        zz = kt.remote_zip(url)
        for i in zz.infolist():
            if i.filename.endswith(".png"):
                ort[Path(i.filename).stem] = [teil, i.filename, i.file_size]
        print(teil, "PNG:", sum(1 for v in ort.values() if v[0] == teil))
    (RAW / "bild_orte.json").write_text(json.dumps(ort))


def tabelle():
    rows = list(csv.DictReader(io.StringIO((RAW / "dataset.csv").read_text(encoding="utf-8-sig"))))
    labels = json.loads((RAW / "yolo_labels.json").read_text())
    ort = json.loads((RAW / "bild_orte.json").read_text())
    return rows, labels, ort


def objekte(labels, stem, klasse=None):
    return [o for o in labels.get(stem, []) if klasse is None or o[0] == klasse]


def nur_kleine_texte(labels, stem, max_flaeche=0.01):
    """True, wenn alle 'text'-Objekte klein sind (Seitenmarker) – große Textboxen deuten auf Maskierungen hin."""
    return all(o[3] * o[4] <= max_flaeche for o in objekte(labels, stem, "text"))


# --------------------------------------------------------------------------- Kandidaten
def _studien(rows):
    st = {}
    for r in rows:
        st.setdefault((r["patient_id"], r["study_number"]), []).append(r)
    return st


def kandidaten():
    rows, labels, ort = tabelle()
    rnd = random.Random(7)
    st = _studien(rows)
    sauber = lambda r: (r["diagnosis_uncertain"] == "" and r["metal"] == "" and r["cast"] == ""  # noqa: E731
                        and nur_kleine_texte(labels, r["filestem"]))

    def paare(bed, n):
        """n Studien, deren a.p.- und seitliche Aufnahme beide die Bedingung erfüllen."""
        ok = []
        for key, rs in st.items():
            p = {r["projection"]: r for r in rs}
            if len(rs) == 2 and set(p) == {"1", "2"} and all(bed(r) for r in rs):
                ok.append(rs)
        print("  passende Studien:", len(ok))
        return [r for rs in rnd.sample(ok, min(n, len(ok))) for r in sorted(rs, key=lambda r: r["projection"])]

    def einzel(bed, n):
        ok = [r for r in rows if bed(r)]
        print("  passende Bilder:", len(ok))
        return rnd.sample(ok, min(n, len(ok)))

    fx = lambda r: len(objekte(labels, r["filestem"], "fracture")) > 0          # noqa: E731
    kat = {}
    print("A distale Radiusfraktur komplett + Processus styloideus ulnae (Paar)")
    kat["A_radius_styloid"] = paare(lambda r: r["ao_classification"].strip() == "23r-M/3.1; 23u-E/7"
                                    and r["initial_exam"] == "1" and sauber(r) and fx(r), 4)
    print("B Wulstfraktur (torus) Radius")
    kat["B_torus"] = paare(lambda r: r["ao_classification"].strip() == "23r-M/2.1" and r["initial_exam"] == "1"
                           and sauber(r) and fx(r), 3)
    print("C Epiphysenlösung Salter-Harris II Radius")
    kat["C_salter2"] = paare(lambda r: r["ao_classification"].strip() in ("23r-E/2.1", "23r-E/2.1; 23u-E/7")
                             and r["initial_exam"] == "1" and sauber(r) and fx(r), 3)
    print("D Periostreaktion/Kallus (Verlaufskontrolle ohne Gips)")
    kat["D_periost"] = einzel(lambda r: objekte(labels, r["filestem"], "periostealreaction")
                              and r["initial_exam"] == "" and sauber(r), 6)
    print("E Pronator-quadratus-Zeichen (seitlich)")
    kat["E_pronator"] = einzel(lambda r: objekte(labels, r["filestem"], "pronatorsign") and r["projection"] == "2"
                               and r["initial_exam"] == "1" and sauber(r), 6)
    print("F Weichteilschwellung")
    kat["F_weichteil"] = einzel(lambda r: objekte(labels, r["filestem"], "softtissue")
                                and r["initial_exam"] == "1" and sauber(r), 6)
    print("G Gips")
    kat["G_gips"] = einzel(lambda r: r["cast"] == "1" and fx(r) and r["metal"] == ""
                           and r["diagnosis_uncertain"] == "" and nur_kleine_texte(labels, r["filestem"]), 6)
    print("H Metallimplantat")
    kat["H_metall"] = einzel(lambda r: objekte(labels, r["filestem"], "metal") and r["metal"] == "1"
                             and r["cast"] == "" and r["diagnosis_uncertain"] == ""
                             and nur_kleine_texte(labels, r["filestem"]), 6)
    print("I Normalbefund (Paar)")
    kat["I_normal"] = paare(lambda r: r["ao_classification"].strip() == "" and r["initial_exam"] == "1"
                            and r["osteopenia"] == "" and r["fracture_visible"] == "" and sauber(r)
                            and all(o[0] == "text" for o in labels.get(r["filestem"], [])), 3)
    print("J Distale Unterarmfraktur beider Knochen komplett (Paar)")
    kat["J_beide"] = paare(lambda r: r["ao_classification"].strip() == "23-M/3.1" and r["initial_exam"] == "1"
                           and sauber(r) and fx(r), 2)
    (RAW / "kandidaten.json").write_text(json.dumps({k: [r["filestem"] for r in v] for k, v in kat.items()},
                                                    indent=1))
    KAND.mkdir(parents=True, exist_ok=True)
    zips = {}
    for k, v in kat.items():
        for r in v:
            stem = r["filestem"]
            out = KAND / f"{stem}.png"
            if out.exists():
                continue
            teil, member, _ = ort[stem]
            if teil not in zips:
                zips[teil] = kt.remote_zip(TEILE[teil])
            out.write_bytes(zips[teil].read(member))
        print(k, len(v), "Bilder")


# --------------------------------------------------------------------------- Vorschau / Kontaktbögen
FARBEN = {"fracture": (255, 210, 0), "periostealreaction": (0, 200, 255), "pronatorsign": (0, 255, 120),
          "softtissue": (90, 120, 255), "metal": (255, 0, 255), "text": (255, 255, 255),
          "boneanomaly": (255, 128, 0), "bonelesion": (255, 0, 0), "foreignbody": (255, 0, 0)}


def lade_8bit(stem, p_lo=0.5, p_hi=99.5):
    im = Image.open(KAND / f"{stem}.png")
    arr = np.array(im)
    return Image.fromarray(kt.to_uint8(arr, p_lo, p_hi)), im.mode, arr.dtype, im.size


def boxen_px(labels, stem, size, klasse=None):
    w, h = size
    return [(o[0], (round((o[1] - o[3] / 2) * w), round((o[2] - o[4] / 2) * h),
                    round((o[1] + o[3] / 2) * w), round((o[2] + o[4] / 2) * h)))
            for o in objekte(labels, stem, klasse)]


def sheets():
    rows, labels, _ = tabelle()
    info = {r["filestem"]: r for r in rows}
    kand = json.loads((RAW / "kandidaten.json").read_text())
    prev = INTERN / "prev"
    prev.mkdir(parents=True, exist_ok=True)
    for k, stems in kand.items():
        files, labs = [], []
        for stem in stems:
            img, mode, dt, size = lade_8bit(stem)
            rgb = img.convert("RGB")
            d = ImageDraw.Draw(rgb)
            for kl, b in boxen_px(labels, stem, size):
                d.rectangle(b, outline=FARBEN[kl], width=max(2, size[0] // 250))
            t = prev / f"{stem}.jpg"
            rgb.save(t, quality=88)
            files.append(t)
            r = info[stem]
            labs.append(f"{stem[:4]} {stem[-9:]} {r['ao_classification'][:22]} {size[0]}x{size[1]}")
            print(stem, mode, dt, size)
        kt.contact_sheet(files, INTERN / f"sheet_{k}.jpg", cols=4, cell=360, labels=labs)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    {"meta": meta, "kandidaten": kandidaten, "sheets": sheets}[cmd]()
