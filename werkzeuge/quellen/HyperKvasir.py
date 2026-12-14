#!/usr/bin/env python3
"""HyperKvasir – kuratierte Endoskopie-Einzelbilder (ÖGD/Koloskopie) für Klinik Trainer.

Quelle
    HyperKvasir (Borgli et al., Sci Data 2020;7:283), offizieller OSF-Spiegel
    https://osf.io/mh9sj/ (DOI 10.17605/OSF.IO/MH9SJ). datasets.simula.no ist wegen
    defekter TLS-Kette nicht nutzbar, daher ausschließlich die OSF-API.
    Ordner: labeled-images/<upper|lower>-gi-tract/<kategorie>/<befund>/<uuid>.jpg
Lizenz
    license.txt im OSF-Projekt (https://osf.io/download/dqam3/):
    "The license for the Hyper-Kvasir dataset is Creative Commons Attribution 4.0
    International (CC BY 4.0)".

Ablauf (immer mit ``python3 -I`` starten, Downloads gelten als nicht vertrauenswürdig)
    python3 -I HyperKvasir.py kandidaten    # OSF-Listing je Klasse, Stichprobe nach raw/,
                                            # Kontaktbögen nach staging/HyperKvasir/_intern/
    python3 -I HyperKvasir.py finalisieren  # gewählte JPEGs byte-identisch nach staging/,
                                            # manifest.jsonl schreiben

Die Bildauswahl (AUSWAHL unten) wurde nach visueller Sichtung der Kontaktbögen und
jedes Einzelbilds getroffen; die Texte beschreiben, was im jeweiligen Bild zu sehen ist.
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E702

import argparse
import hashlib
import json
import random
import shutil
from pathlib import Path

KEY = "HyperKvasir"
API = "https://api.osf.io/v2/nodes/mh9sj/files/osfstorage/{fid}/"
DATENSATZ_URL = "https://osf.io/mh9sj/"
LABELS_CSV = "https://osf.io/download/67y5h/"   # image-labels.csv
LICENSE_TXT = "https://osf.io/download/dqam3/"  # license.txt

# OSF-Ordner-IDs der Befundklassen (aus der OSF-API, Ordner labeled-images)
KLASSEN = {
    # obere GI-Trakt
    "pylorus": ("upper-gi-tract/anatomical-landmarks/pylorus", "5dfb5b8ba95d73000a3a1d8e"),
    "z-line": ("upper-gi-tract/anatomical-landmarks/z-line", "5dfb5b9bfad251000a69ef75"),
    "retroflex-stomach": ("upper-gi-tract/anatomical-landmarks/retroflex-stomach", "5dfb5bc50236b8000b73e4df"),
    "barretts": ("upper-gi-tract/pathological-findings/barretts", "5dfb5a740236b8000b73e2c0"),
    "barretts-short-segment": ("upper-gi-tract/pathological-findings/barretts-short-segment", "5dfb5c03fad251000969db9d"),
    "esophagitis-a": ("upper-gi-tract/pathological-findings/esophagitis-a", "5dfb5b05fad251000a69ee79"),
    "esophagitis-b-d": ("upper-gi-tract/pathological-findings/esophagitis-b-d", "5dfb5b140236b8000a73911a"),
    # unterer GI-Trakt
    "cecum": ("lower-gi-tract/anatomical-landmarks/cecum", "5dfb5b530236b8000c746a8e"),
    "ileum": ("lower-gi-tract/anatomical-landmarks/ileum", "5dfb5b75a95d73000c3ac2fa"),
    "retroflex-rectum": ("lower-gi-tract/anatomical-landmarks/retroflex-rectum", "5dfb5bb70236b8000c746b70"),
    "hemorrhoids": ("lower-gi-tract/pathological-findings/hemorrhoids", "5dfb5b300236b8000973737c"),
    "polyps": ("lower-gi-tract/pathological-findings/polyps", "5dfb5ba6fad251000c6a3034"),
    "ulcerative-colitis-grade-0-1": ("lower-gi-tract/pathological-findings/ulcerative-colitis-grade-0-1", "5dfb5c34a95d73000b3a4d52"),
    "ulcerative-colitis-grade-1": ("lower-gi-tract/pathological-findings/ulcerative-colitis-grade-1", "5dfb5c6bfad251000b6a9b80"),
    "ulcerative-colitis-grade-1-2": ("lower-gi-tract/pathological-findings/ulcerative-colitis-grade-1-2", "5dfb5c4afad251000a69f06a"),
    "ulcerative-colitis-grade-2": ("lower-gi-tract/pathological-findings/ulcerative-colitis-grade-2", "5dfb5c740236b8000c746d21"),
    "ulcerative-colitis-grade-2-3": ("lower-gi-tract/pathological-findings/ulcerative-colitis-grade-2-3", "5dfb5c560236b8000c746cba"),
    "ulcerative-colitis-grade-3": ("lower-gi-tract/pathological-findings/ulcerative-colitis-grade-3", "5dfb5c7b0236b8000b73e5fd"),
    "dyed-lifted-polyps": ("lower-gi-tract/therapeutic-interventions/dyed-lifted-polyps", "5dfb5ad80236b8000c746995"),
    "dyed-resection-margins": ("lower-gi-tract/therapeutic-interventions/dyed-resection-margins", "5dfb5aedfad251000b6a9843"),
    "bbps-0-1": ("lower-gi-tract/quality-of-mucosal-views/bbps-0-1", "5dfb5a890236b8000c7468b9"),
    "bbps-2-3": ("lower-gi-tract/quality-of-mucosal-views/bbps-2-3", "5dfb5a9cfad251000c6a2e8d"),
    "impacted-stool": ("lower-gi-tract/quality-of-mucosal-views/impacted-stool", "5dfb5b41a95d73000939ff91"),
}
# Kandidaten je Klasse (Stichprobe aus der ersten Listing-Seite; Dateinamen sind
# Zufalls-UUIDs, die erste Seite ist damit eine Zufallsstichprobe der Klasse)
N_KANDIDATEN = {"polyps": 16, "ulcerative-colitis-grade-1": 12, "ulcerative-colitis-grade-2": 12,
                "ulcerative-colitis-grade-3": 12}
N_STANDARD = 12

RAW = kt.raw_dir(KEY)
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"


def listing(klasse: str, seiten: int = 1) -> list[dict]:
    """Die ersten ``seiten`` Listing-Seiten (je 100 Einträge) des OSF-Ordners einer Klasse,
    zwischengespeichert in raw/ (Seite 1: listing_<klasse>.json, weitere: listing_<klasse>_p<n>.json)."""
    _, fid = KLASSEN[klasse]
    items = []
    for seite in range(1, seiten + 1):
        if items and len(items) >= items[0]["total_in_class"]:
            break                       # keine weitere Seite vorhanden
        cache = RAW / (f"listing_{klasse}.json" if seite == 1 else f"listing_{klasse}_p{seite}.json")
        if cache.exists():
            items += json.loads(cache.read_text())
            continue
        d = kt.get_json(API.format(fid=fid), params={"page[size]": 100, "page": seite})
        part = [{"name": it["attributes"]["name"], "size": it["attributes"]["size"],
                 "md5": it["attributes"]["extra"]["hashes"]["md5"],
                 "download": it["links"]["download"],
                 "path": it["attributes"]["materialized_path"],
                 "total_in_class": d["links"]["meta"]["total"]}
                for it in d["data"] if it["attributes"]["kind"] == "file"]
        cache.write_text(json.dumps(part, indent=1))
        items += part
        if not d["links"].get("next"):
            break
    return items


def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def kandidaten():
    kt.download(LABELS_CSV, RAW / "image-labels.csv")
    kt.download(LICENSE_TXT, RAW / "license.txt")
    for klasse in KLASSEN:
        items = listing(klasse)
        rnd = random.Random(f"kt-{klasse}")
        wahl = rnd.sample(items, min(N_KANDIDATEN.get(klasse, N_STANDARD), len(items)))
        paths = []
        for it in wahl:
            dest = RAW / klasse / it["name"]
            kt.download(it["download"], dest)
            if md5(dest) != it["md5"]:
                dest.unlink()
                raise RuntimeError(f"MD5 stimmt nicht: {it['name']}")
            paths.append(dest)
        labels = [f"{i}: {p.name[:13]}" for i, p in enumerate(paths)]
        kt.contact_sheet(paths, INTERN / f"ks_{klasse}.jpg", cols=4, cell=400, labels=labels)
        print(klasse, len(paths), "Kandidaten; Klasse gesamt:", items[0]["total_in_class"], flush=True)


# --------------------------------------------------------------------------- Overlay-Text
# Viele Koloskopie-Bilder enthalten eingeblendete Untersuchungsdaten (Datum, Uhrzeit, leere
# Felder ID/Name/Sex/Age/D.O.B.). Solche Bilder werden NICHT verwendet (Persönlichkeitsrechte).
# Vorfilter: Zahl der Bildzeilen im linken Bilddrittel mit vielen scharfen Hell-Dunkel-Sprüngen
# (Schriftstriche). Endgültig entscheidet die Sichtprüfung jedes gewählten Bilds.
def text_zeilen(path: Path, x1=0.30, y0=0.08, y1=0.70, thr=45, min_edges=10) -> int:
    import numpy as np
    from PIL import Image
    im = Image.open(path).convert("RGB")
    w, h = im.size
    im = im.resize((640, max(1, round(h * 640.0 / w))), Image.BILINEAR)
    a = np.asarray(im).astype(float)
    H, W, _ = a.shape
    L = a.mean(2)[int(H * y0): int(H * y1), : int(W * x1)]
    gx = np.abs(np.diff(L, axis=1))
    e = (gx > thr) & (np.maximum(L[:, 1:], L[:, :-1]) > 140)
    return int(((e.sum(1)) >= min_edges).sum())


# Klassen, in denen die erste Stichprobe (fast) nur Bilder mit eingeblendetem Datum enthielt:
# weitere Kandidaten laden (Anzahl; kleine Klassen vollständig) und nur textfreie sichten.
ERWEITERN = {"polyps": 48, "cecum": 36, "retroflex-rectum": 36, "dyed-lifted-polyps": 48,
             "dyed-resection-margins": 48, "ulcerative-colitis-grade-1": 48,
             "ulcerative-colitis-grade-0-1": 35, "ulcerative-colitis-grade-1-2": 11,
             "ulcerative-colitis-grade-2-3": 28, "ulcerative-colitis-grade-2": 24,
             "ulcerative-colitis-grade-3": 24}


def erweitern():
    import time
    for klasse, n in ERWEITERN.items():
        _, fid = KLASSEN[klasse]
        seiten = 1 + n // 25          # genug Namen für eine Zufallsauswahl
        items = listing(klasse, seiten)
        vorhanden = {p.name for p in (RAW / klasse).glob("*.jpg")}
        ziel = min(items[0]["total_in_class"], N_KANDIDATEN.get(klasse, N_STANDARD) + n)
        rest = [it for it in items if it["name"] not in vorhanden]
        # idempotent: nur nachladen, solange das Ziel (Erstauswahl + n) nicht erreicht ist
        wahl = random.Random(f"kt2-{klasse}").sample(rest, max(0, min(ziel - len(vorhanden), len(rest))))
        for it in wahl:
            dest = RAW / klasse / it["name"]
            kt.download(it["download"], dest)
            if md5(dest) != it["md5"]:
                dest.unlink()
                raise RuntimeError(f"MD5 stimmt nicht: {it['name']}")
            time.sleep(0.2)
        sauber = []
        for p in sorted((RAW / klasse).glob("*.jpg")):
            if text_zeilen(p) <= 2:
                sauber.append(p)
        if sauber:
            kt.contact_sheet(sauber[:24], INTERN / f"ks2_{klasse}.jpg", cols=6, cell=300,
                             labels=[f"{i}: {p.name[:13]}" for i, p in enumerate(sauber[:24])])
        print(klasse, "geladen:", len(list((RAW / klasse).glob('*.jpg'))), "textfrei:", len(sauber), flush=True)


# --------------------------------------------------------------------------- Auswahl
# Wird nach der visuellen Sichtung befüllt (siehe finalisieren()).
AUSWAHL: list[dict] = []


def finalisieren():
    raise SystemExit("Auswahl noch nicht festgelegt")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("schritt", choices=["kandidaten", "erweitern", "finalisieren"])
    a = ap.parse_args()
    {"kandidaten": kandidaten, "erweitern": erweitern, "finalisieren": finalisieren}[a.schritt]()
