"""PAD-UFES-20 – Smartphone-Fotos von Hautläsionen (Pacheco et al., Mendeley Data 2020, CC BY 4.0).

Herkunft der Bilder
-------------------
Einzige Bezugsquelle: der öffentliche ZIP-Endpunkt von Mendeley Data
    https://data.mendeley.com/public-api/zip/zr7vgbcyr2/download/1
(302-Weiterleitung auf eine signierte, Range-fähige S3-URL; ``kt.remote_zip`` folgt der
Weiterleitung bei jeder Anfrage neu). Die Einzeldatei-Links („file_downloaded“) liegen hinter
einer Cloudflare-Bot-Prüfung und werden bewusst NICHT verwendet.

Aufbau des äußeren ZIP:
    images/imgs_part_1.zip, images/imgs_part_2.zip, images/imgs_part_3.zip  (je ~1,2 GB, DEFLATE)
    metadata.csv  (patient_id, lesion_id, age, gender, region, diameter_1/2, diagnostic,
                   itch, grew, hurt, changed, bleed, elevation, img_id, biopsed, fitspatrick …)
Weil die inneren ZIPs im äußeren ZIP komprimiert sind, kann man in ihnen nicht springen:
sie werden einzeln sequentiell nach raw/ gestreamt, die gewünschten PNGs werden gezielt
(nur über den Basisnamen, kein blindes Entpacken) herausgeholt, danach wird das Teil-ZIP gelöscht.

Lizenz: CC BY 4.0, verifiziert über
    https://data.mendeley.com/public-api/datasets/zr7vgbcyr2?version=1  (Feld data_licence)

Aufruf (immer mit -I, da heruntergeladene Daten nicht vertrauenswürdig sind):
    python3 -I PAD-UFES-20.py kandidaten   # Metadaten laden, Kandidaten wählen, PNGs extrahieren,
                                           # Kontaktbögen nach staging/PAD-UFES-20/_intern/
    python3 -I PAD-UFES-20.py staging      # finale Auswahl (AUSWAHL unten) -> Staging + manifest.jsonl
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401,E702

import json
import zipfile
import shutil
from pathlib import Path

import pandas as pd
from PIL import Image

KEY = "PAD-UFES-20"
ZIP_URL = "https://data.mendeley.com/public-api/zip/zr7vgbcyr2/download/1"
META_URL = "https://data.mendeley.com/public-api/datasets/zr7vgbcyr2?version=1"
DATASET_URL = "https://doi.org/10.17632/zr7vgbcyr2.1"
PARTS = ["images/imgs_part_1.zip", "images/imgs_part_2.zip", "images/imgs_part_3.zip"]

RAW = kt.raw_dir(KEY)
KAND = RAW / "kandidaten"
STAGING = kt.staging_dir(KEY)
INTERN = STAGING / "_intern"

ZITATION = ("Pacheco AGC, Lima GR, Salomão AS, Krohling B, Biral IP, de Angelo GG, Alves FCR Jr, "
            "Esgario JGM, Simora AC, Castro PBC, Rodrigues FB, Frasson PHL, Krohling RA, Knidel H, "
            "Santos MCS, Espírito Santo RB, Macedo TLSG, Canuto TRP, de Barros LFS. PAD-UFES-20: "
            "A skin lesion dataset composed of patient data and clinical images collected from "
            "smartphones. Data Brief 2020;32:106221. doi:10.1016/j.dib.2020.106221. "
            "Datensatz: Mendeley Data, V1, doi:10.17632/zr7vgbcyr2.1")
URHEBER = ("Pacheco AGC et al., Programa de Assistência Dermatológica e Cirúrgica (PAD), "
           "Universidade Federal do Espírito Santo (UFES), Brasilien")

DX_DE = {
    "BCC": "Basalzellkarzinom",
    "SCC": "Plattenepithelkarzinom der Haut (inkl. M. Bowen)",
    "ACK": "Aktinische Keratose",
    "SEK": "Seborrhoische Keratose",
    "MEL": "Malignes Melanom",
    "NEV": "Melanozytärer Nävus",
}
REGION_DE = {
    "FACE": "Gesicht", "FOREARM": "Unterarm", "CHEST": "Brust", "BACK": "Rücken", "ARM": "Oberarm/Arm",
    "NOSE": "Nase", "HAND": "Hand", "NECK": "Hals", "THIGH": "Oberschenkel", "EAR": "Ohr",
    "ABDOMEN": "Bauch", "LIP": "Lippe", "SCALP": "Kopfhaut", "FOOT": "Fuß",
}


# --------------------------------------------------------------------------- Metadaten
def load_meta() -> pd.DataFrame:
    p = RAW / "metadata.csv"
    if not p.exists():
        z = kt.remote_zip(ZIP_URL)
        p.write_bytes(z.read("metadata.csv"))
    return pd.read_csv(p)


def choose_candidates(df: pd.DataFrame) -> pd.DataFrame:
    """Breite Vorauswahl (je Läsion nur ein Bild), anschließend visuelle Sichtung per Kontaktbogen.

    Bevorzugt histologisch gesicherte Läsionen (biopsed=True) mit vollständigen Patientendaten
    und verteilt die Auswahl über verschiedene Körperregionen.
    """
    df = df.copy()
    df["complete"] = df.gender.notna()
    one = df.sort_values("img_id").drop_duplicates("lesion_id")
    picks = []
    for dx, n_per_region, extra_unbiopsied in [
        ("MEL", 99, False), ("NEV", 4, False), ("SEK", 99, True),
        ("BCC", 2, False), ("SCC", 2, False), ("ACK", 2, False),
    ]:
        s = one[(one.diagnostic == dx) & one.biopsed & one.complete]
        s = s.groupby("region", group_keys=False).apply(lambda g: g.sample(min(len(g), n_per_region), random_state=20))
        picks.append(s)
        if extra_unbiopsied:
            picks.append(one[(one.diagnostic == dx) & ~one.biopsed & one.complete])
    return pd.concat(picks)


# --------------------------------------------------------------------------- Extraktion
def extract(img_ids: set[str]) -> dict:
    """Streamt die inneren ZIPs nacheinander nach raw/, holt gezielt die gewünschten PNGs heraus."""
    KAND.mkdir(parents=True, exist_ok=True)
    index_path = RAW / "part_index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    missing = {i for i in img_ids if not (KAND / i).exists()}
    if not missing:
        return index
    outer = kt.remote_zip(ZIP_URL)
    for part in PARTS:
        part_indexed = any(v.startswith(part + "#") for v in index.values())
        if part_indexed and not any(index.get(i, "").startswith(part + "#") for i in missing):
            continue  # Teil schon bekannt und enthält keines der fehlenden Bilder
        local = RAW / Path(part).name
        print("streame", part, "->", local, flush=True)
        with outer.open(part) as src, open(local, "wb") as dst:
            while True:
                b = src.read(16 << 20)
                if not b:
                    break
                dst.write(b)

        with zipfile.ZipFile(local) as inner:
            for zi in inner.infolist():
                base = Path(zi.filename).name
                if not base.lower().endswith(".png"):
                    continue
                index[base] = part + "#" + zi.filename
                if base in missing:
                    (KAND / base).write_bytes(inner.read(zi))  # nur Basisname -> kein Pfad-Traversal
                    missing.discard(base)
        local.unlink()  # ~1,2 GB Rohdatei sofort wieder löschen
        index_path.write_text(json.dumps(index, indent=0))
        print("  extrahiert, noch fehlend:", len(missing), flush=True)
        if not missing:
            break
    return index


def cmd_kandidaten():
    df = load_meta()
    cand = choose_candidates(df)
    cand.to_csv(RAW / "kandidaten.csv", index=False)
    print(cand.diagnostic.value_counts())
    extract(set(cand.img_id))
    INTERN.mkdir(parents=True, exist_ok=True)
    for dx, g in cand.groupby("diagnostic"):
        rows = g.to_dict("records")
        for k in range(0, len(rows), 20):
            chunk = rows[k:k + 20]
            paths = [KAND / r["img_id"] for r in chunk]
            labels = [f"{r['img_id'][4:-4]} {r['region']} {r['gender'] or ''} {r['age']}" for r in chunk]
            kt.contact_sheet(paths, INTERN / f"kontakt_{dx}_{k // 20}.jpg", cols=5, cell=300, labels=labels)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "staging"
    if cmd == "kandidaten":
        cmd_kandidaten()
    elif cmd == "staging":
        cmd_staging()  # noqa: F821  (wird nach der Sichtung ergänzt)
