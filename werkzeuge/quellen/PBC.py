#!/usr/bin/env python3
"""PBC (Acevedo et al.) – kuratierte Einzelzell-Bilder aus peripheren Blutausstrichen.

Quelle
    Acevedo A, Merino A, Alférez S, Molina Á, Boldú L, Rodellar J. A dataset of microscopic
    peripheral blood cell images for development of automatic recognition systems.
    Mendeley Data, V1 (2020), doi:10.17632/snkd93bnjr.1; Data Brief 2020;30:105474.
    17.092 JPEG-Bilder (360×363 px) normaler Blutzellen, aufgenommen mit CellaVision DM96
    (Hospital Clinic Barcelona), May-Grünwald-Giemsa-gefärbte Ausstriche.
Zugang
    Ausschließlich der öffentliche ZIP-Endpunkt der Mendeley-API
    https://data.mendeley.com/public-api/zip/snkd93bnjr/download/1 (302 auf signierte,
    Range-fähige S3-URL). Die Einzeldatei-Links ("file_downloaded") liegen hinter einer
    Bot-Prüfung und werden NICHT verwendet. Im äußeren ZIP liegt
    ".../PBC_dataset_normal_DIB.zip" (DEFLATE-komprimiert) – es wird per Range-Requests
    gestreamt und lokal gespeichert, danach werden nur einzelne Mitglieder gelesen.
Lizenz
    Mendeley-API https://data.mendeley.com/public-api/datasets/snkd93bnjr?version=1,
    Feld data_licence: short_name "CC BY 4.0", url http://creativecommons.org/licenses/by/4.0

Ablauf (immer ``python3 -I``)
    python3 -I PBC.py holen         # inneres ZIP nach raw/PBC/ streamen
    python3 -I PBC.py kandidaten    # Stichprobe je Klasse + Kontaktbögen (staging/PBC/_intern)
    python3 -I PBC.py finalisieren  # gewählte JPEGs byte-identisch nach staging/PBC + Manifest
    python3 -I PBC.py aufraeumen    # großes ZIP in raw/ löschen
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E702

import argparse
import io
import json
import random
import shutil
import zipfile
from collections import defaultdict
from pathlib import Path

KEY = "PBC"
ZIP_URL = "https://data.mendeley.com/public-api/zip/snkd93bnjr/download/1"
META_URL = "https://data.mendeley.com/public-api/datasets/snkd93bnjr?version=1"
INNER = ("A dataset for microscopic peripheral blood cell images for development of automatic "
         "recognition systems/PBC_dataset_normal_DIB.zip")
DATENSATZ_URL = "https://doi.org/10.17632/snkd93bnjr.1"

RAW = kt.raw_dir(KEY)
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"
INNER_LOCAL = RAW / "PBC_dataset_normal_DIB.zip"


def holen():
    """Lizenz-Metadaten sichern und das innere ZIP aus dem äußeren (remote) ZIP streamen."""
    meta = kt.get_json(META_URL)
    (RAW / "dataset_meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
    print("Lizenz laut API:", meta["data_licence"]["short_name"], meta["data_licence"]["url"])
    if INNER_LOCAL.exists():
        print("schon vorhanden:", INNER_LOCAL)
        return
    # Große Blöcke (8 MB): wenige Anfragen; jede Anfrage folgt der Umleitung neu
    # (die signierte S3-URL ist nur 300 s gültig).
    raw = kt.HttpRangeFile(ZIP_URL, block_size=8 << 20, max_blocks=4)
    outer = zipfile.ZipFile(io.BufferedReader(raw, buffer_size=1 << 20))
    for zi in outer.infolist():
        print("äußeres ZIP:", zi.filename, zi.file_size, zi.compress_type)
    tmp = INNER_LOCAL.with_suffix(".part")
    with outer.open(INNER) as src, open(tmp, "wb") as dst:  # CRC wird beim Lesen geprüft
        shutil.copyfileobj(src, dst, 1 << 20)
    tmp.replace(INNER_LOCAL)
    print("gespeichert:", INNER_LOCAL, INNER_LOCAL.stat().st_size)


def _members() -> dict[str, list[str]]:
    z = zipfile.ZipFile(INNER_LOCAL)
    by = defaultdict(list)
    for n in z.namelist():
        if n.lower().endswith((".jpg", ".jpeg", ".png")) and "/." not in n and "__MACOSX" not in n:
            by[n.split("/")[-2]].append(n)
    return by


def kandidaten():
    z = zipfile.ZipFile(INNER_LOCAL)
    by = _members()
    for k, v in sorted(by.items()):
        praef = defaultdict(int)
        for n in v:
            praef[Path(n).name.split("_")[0]] += 1
        print(k, len(v), dict(praef))
    for klasse, namen in sorted(by.items()):
        rnd = random.Random(f"kt-{klasse}")
        # je Präfix (z. B. BNE/SNE, PMY/MY/MMY) gleichmäßig ziehen, damit Unterformen sichtbar sind
        gruppen = defaultdict(list)
        for n in sorted(namen):
            gruppen[Path(n).name.split("_")[0]].append(n)
        wahl = []
        per = max(3, 12 // len(gruppen))
        for g in sorted(gruppen):
            wahl += rnd.sample(gruppen[g], min(per, len(gruppen[g])))
        paths = []
        for n in wahl[:16]:
            dest = RAW / "kandidaten" / klasse / Path(n).name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                dest.write_bytes(z.read(n))
            paths.append(dest)
        kt.contact_sheet(paths, INTERN / f"ks_{klasse}.jpg", cols=4, cell=363,
                         labels=[f"{i}: {p.name}" for i, p in enumerate(paths)])


AUSWAHL: list[dict] = []


def finalisieren():
    raise SystemExit("Auswahl noch nicht festgelegt")


def aufraeumen():
    if INNER_LOCAL.exists():
        INNER_LOCAL.unlink()
        print("gelöscht:", INNER_LOCAL)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("schritt", choices=["holen", "kandidaten", "finalisieren", "aufraeumen"])
    a = ap.parse_args()
    {"holen": holen, "kandidaten": kandidaten, "finalisieren": finalisieren,
     "aufraeumen": aufraeumen}[a.schritt]()
