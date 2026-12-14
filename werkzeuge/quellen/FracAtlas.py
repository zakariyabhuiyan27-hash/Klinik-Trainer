"""FracAtlas – Röntgenbilder von Frakturen (Hand, Bein, Hüfte, Schulter) für Klinik Trainer.

Quelle: Abedeen I, Rahman MA, Prottyasha FZ, Ahmed T, Chowdhury TM, Shatabda S.
    FracAtlas: A Dataset for Fracture Classification, Localization and Segmentation of
    Musculoskeletal Radiographs. Sci Data 2023;10:521. doi:10.1038/s41597-023-02432-4
    Daten: figshare, doi:10.6084/m9.figshare.22363012 (aktuell Version 7)
    Datei: https://ndownloader.figshare.com/files/65518038 (FracAtlas.zip, 338 MB)

Lizenz (verifiziert, das strukturierte Lizenzfeld der figshare-API ist LEER):
    - Sci Data 2023, Abschnitt "Usage Notes" (PMC10404222): "The dataset FracAtlas is made freely
      available for any purpose. The data provided within this work are free to copy, share or
      redistribute in any medium or format. The data might be adapted, remixed, transformed, and
      built upon. The dataset is licensed under a Creative Commons “Attribution 4.0 International”
      license (https://creativecommons.org/licenses/by/4.0/)."
    - figshare-Beschreibung (Version 7): "... The dataset is licensed under a CC-BY 4.0 license."
    Im ZIP liegt keine eigene Lizenz-/Readme-Datei.

Hinweis der Autoren: "Some of the images in our dataset contain logos and texts which have not been
removed." -> jedes ausgewählte Bild wird auf eingebrannte Texte/Logos geprüft.
Die Notebooks im Ordner Utilities werden NICHT ausgeführt (nur dataset.csv + YOLO-Textdateien gelesen).

Aufruf (immer ``python3 -I``):
    python3 -I FracAtlas.py meta        # dataset.csv + YOLO-Labels lesen (Range-Requests)
    python3 -I FracAtlas.py kandidaten  # Kandidatenbilder gezielt aus dem ZIP holen
    python3 -I FracAtlas.py sheets      # Kontaktbögen mit eingezeichneten Boxen (staging/_intern)
    python3 -I FracAtlas.py build       # Auswahl -> staging + manifest.jsonl
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import csv
import io
import json
import random
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

KEY = "FracAtlas"
ZIP_URL = "https://ndownloader.figshare.com/files/65518038"
DATENSATZ_URL = "https://doi.org/10.6084/m9.figshare.22363012"
RAW = kt.raw_dir(KEY)
KAND = RAW / "kandidaten"
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"
REGIONEN = ("hand", "leg", "hip", "shoulder")


def zipf():
    return kt.remote_zip(ZIP_URL, block_size=1 << 20, max_blocks=32)


# --------------------------------------------------------------------------- Metadaten
def meta():
    z = zipf()
    (RAW / "dataset.csv").write_bytes(z.read("FracAtlas/dataset.csv"))
    rows = list(csv.DictReader(io.StringIO((RAW / "dataset.csv").read_text())))
    print("Spalten:", list(rows[0].keys()), "Zeilen:", len(rows))
    yolo = {}
    for r in rows:
        if r["fractured"] != "1":
            continue
        stem = Path(r["image_id"]).stem
        try:
            txt = z.read(f"FracAtlas/Annotations/YOLO/{stem}.txt").decode("ascii", "replace")
        except KeyError:
            continue
        boxes = []
        for line in txt.splitlines():
            p = line.split()
            if len(p) == 5:
                boxes.append([float(v) for v in p[1:]])       # cx, cy, w, h (normiert)
        yolo[r["image_id"]] = boxes
    (RAW / "yolo_boxes.json").write_text(json.dumps(yolo))
    print("YOLO-Boxen für", len(yolo), "Frakturbilder")
    # Dateigrößen aus dem zentralen Verzeichnis: >90 % der Bilder sind kleine Exporte (~373 x 454 px),
    # für die Lehre werden die hochaufgelösten (große Dateien) bevorzugt.
    sizes = {i.filename.split("/")[-1]: i.file_size for i in z.infolist()
             if i.filename.startswith("FracAtlas/images/") and i.filename.endswith(".jpg")}
    (RAW / "zip_sizes.json").write_text(json.dumps(sizes))


def tabelle():
    rows = list(csv.DictReader(io.StringIO((RAW / "dataset.csv").read_text())))
    yolo = json.loads((RAW / "yolo_boxes.json").read_text())
    return rows, yolo


def region(r):
    return [k for k in REGIONEN if r[k] == "1"]


# --------------------------------------------------------------------------- Kandidaten
def kandidaten():
    rows, yolo = tabelle()
    sizes = json.loads((RAW / "zip_sizes.json").read_text())
    KAND.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(5)
    wahl = []
    for reg in REGIONEN:
        # Frakturen: Region markiert (bei Hüfte/Schulter ist oft zusätzlich "leg"/"hand" gesetzt),
        # hochaufgelöst (Datei > 250 kB), mit YOLO-Box
        fr = [r for r in rows if r["fractured"] == "1" and r[reg] == "1" and r["image_id"] in yolo
              and sizes.get(r["image_id"], 0) > 250_000]
        fr.sort(key=lambda r: -sizes[r["image_id"]])
        nf = [r for r in rows if r["fractured"] == "0" and region(r) == [reg] and r["mixed"] == "0"
              and r["hardware"] == "0" and sizes.get(r["image_id"], 0) > 400_000]
        wahl += [("Fractured", r) for r in fr[:20]]
        wahl += [("Non_fractured", r) for r in rnd.sample(nf, min(8, len(nf)))]
        print(reg, "Fraktur (hochaufgelöst):", len(fr), "normal (hochaufgelöst):", len(nf))
    z = zipf()
    for ordner, r in wahl:
        out = KAND / f"{ordner}__{r['image_id']}"
        if not out.exists():
            out.write_bytes(z.read(f"FracAtlas/images/{ordner}/{r['image_id']}"))
    print("Kandidaten:", len(list(KAND.iterdir())))


def boxes_px(image_id, size):
    _, yolo = tabelle()
    w, h = size
    out = []
    for cx, cy, bw, bh in yolo.get(image_id, []):
        out.append((round((cx - bw / 2) * w), round((cy - bh / 2) * h),
                    round((cx + bw / 2) * w), round((cy + bh / 2) * h)))
    return out


def mit_box(img, boxes, width):
    rgb = img.convert("RGB")
    d = ImageDraw.Draw(rgb)
    for b in boxes:
        d.rectangle(b, outline=(255, 210, 0), width=width)
    return rgb


# --------------------------------------------------------------------------- Kontaktbögen
def sheets():
    rows, yolo = tabelle()
    info = {r["image_id"]: r for r in rows}
    tmp = INTERN / "tmp_box"
    tmp.mkdir(parents=True, exist_ok=True)
    for reg in REGIONEN:
        files, labels = [], []
        for p in sorted(KAND.iterdir()):
            ordner, iid = p.name.split("__", 1)
            r = info[iid]
            if r[reg] != "1":
                continue
            im = Image.open(p)
            if ordner == "Fractured":
                t = tmp / (p.stem + ".jpg")
                mit_box(im, boxes_px(iid, im.size), max(3, im.size[0] // 200)).save(t, quality=85)
                files.append(t)
            else:
                files.append(p)
            views = "/".join(v for v in ("frontal", "lateral", "oblique") if r[v] == "1")
            labels.append(f"{iid[3:10]} {ordner[:4]} {views} hw{r['hardware']} n{r['fracture_count']} {im.size}")
        for k in range(0, len(files), 16):
            out = INTERN / f"sheet_{reg}_{k // 16}.jpg"
            kt.contact_sheet(files[k:k + 16], out, cols=4, cell=320, labels=labels[k:k + 16])
            print(out)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    {"meta": meta, "kandidaten": kandidaten, "sheets": sheets}[cmd]()
