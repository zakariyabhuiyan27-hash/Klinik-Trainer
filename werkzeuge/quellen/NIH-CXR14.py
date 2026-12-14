"""NIH ChestX-ray14 (NIH Clinical Center) – kuratierte Auswahl für Klinik Trainer.

Herkunft aller Bilder: Box-Freigabe des NIH Clinical Center
    https://nihcc.app.box.com/v/ChestXray-NIHCC
Einzeldateien werden über den öffentlichen Box-Download-Link geladen:
    https://nihcc.app.box.com/index.php?rm=box_download_shared_file&vanity_name=ChestXray-NIHCC&file_id=f_<ID>
(Weiterleitung auf public.boxcloud.com, Range-fähig).

Lizenz (verifiziert in FAQ_CHESTXRAY.pdf, Q04, file_id f_249502714403):
    "The usage of the data set is unrestricted. But you should provide the link to our
     original download site, acknowledge the NIH Clinical Center and provide a citation
     to our CVPR 2017 paper."

Ablauf (Aufruf immer mit ``python3 -I``):
    python3 -I NIH-CXR14.py meta      # CSV/PDF-Metadaten laden
    python3 -I NIH-CXR14.py extract   # Kandidaten aus images_006 (und ggf. images_001) streamen
    python3 -I NIH-CXR14.py sheets    # Kontaktbögen zur Vorauswahl (staging/_intern)
    python3 -I NIH-CXR14.py build     # ausgewählte Bilder + markierte Fassungen + manifest.jsonl

Die tar.gz-Teile (2–4 GB) werden NICHT gespeichert: sie werden per HTTP gestreamt
(bei Abbruch Fortsetzung per Range-Request) und nur die Kandidaten-PNGs werden
nach raw/NIH-CXR14/kandidaten/ geschrieben.
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import io
import json
import shutil
import tarfile
import time
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw

KEY = "NIH-CXR14"
RAW = kt.raw_dir(KEY)
KAND = RAW / "kandidaten"
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"

BOX = ("https://nihcc.app.box.com/index.php?rm=box_download_shared_file"
       "&vanity_name=ChestXray-NIHCC&file_id=")
DATENSATZ_URL = "https://nihcc.app.box.com/v/ChestXray-NIHCC"
META_FILES = {
    "BBox_List_2017.csv": "f_219760940956",
    "Data_Entry_2017_v2020.csv": "f_219760887468",
    "README_CHESTXRAY.pdf": "f_220660789610",
    "FAQ_CHESTXRAY.pdf": "f_249502714403",
    "LOG_CHESTXRAY.pdf": "f_249505703122",
}
# file_ids der Bildarchive (aus dem JSON der Ordnerseite .../folder/37178474737)
TAR_IDS = {
    1: "f_219764235225", 2: "f_219767703471", 3: "f_219770039352", 4: "f_221185642661",
    5: "f_219776556743", 6: "f_219777758783", 7: "f_220610700915", 8: "f_219776273384",
    9: "f_219782291318", 10: "f_219781375034", 11: "f_219777519815", 12: "f_219778785923",
}
TEILE = [6]  # gestreamte Archivteile (max. 2)

# Laut LOG_CHESTXRAY.pdf (10/09/2026) pixelidentische Duplikate -> meiden
DUPLIKATE = {
    "00005681_024.png", "00027864_003.png", "00012388_000.png", "00017214_007.png",
    "00027864_000.png", "00028328_000.png", "00012388_001.png", "00005403_024.png",
    "00005537_011.png", "00007108_008.png", "00027864_002.png", "00008182_001.png",
    "00011504_008.png", "00027864_001.png", "00028591_002.png", "00029402_001.png",
    "00029476_004.png",
}


def tar_url(part: int) -> str:
    return BOX + TAR_IDS[part]


def tar_teil(sorted_index: int) -> int:
    """Archivteil eines Bildes: Teil 1 = erste 4999 Bilder (sortiert), danach je 10 000."""
    return 1 if sorted_index < 4999 else 2 + (sorted_index - 4999) // 10000


# --------------------------------------------------------------------------- Metadaten
def meta():
    for name, fid in META_FILES.items():
        kt.download(BOX + fid, RAW / name)
    print("Metadaten geladen:", sorted(p.name for p in RAW.iterdir()))


def tabellen():
    de = pd.read_csv(RAW / "Data_Entry_2017_v2020.csv").sort_values("Image Index").reset_index(drop=True)
    de["teil"] = [tar_teil(i) for i in range(len(de))]
    de["nlab"] = de["Finding Labels"].str.count(r"\|") + 1
    bb = pd.read_csv(RAW / "BBox_List_2017.csv")
    bb = bb.iloc[:, :6]
    bb.columns = ["img", "finding", "x", "y", "w", "h"]
    return de, bb


# --------------------------------------------------------------------------- Streaming
class ResumableStream(io.RawIOBase):
    """Liest eine große HTTP-Datei sequenziell; bei Verbindungsabbruch wird per Range fortgesetzt."""

    def __init__(self, url: str, retries: int = 8):
        super().__init__()
        self.url, self.pos, self.retries = url, 0, retries
        self._open()

    def _open(self):
        hdr = {"Range": f"bytes={self.pos}-"} if self.pos else {}
        self.r = kt._sess().get(self.url, stream=True, timeout=120, headers=hdr)
        if self.pos and self.r.status_code != 206:
            raise RuntimeError(f"Fortsetzung nicht möglich (HTTP {self.r.status_code})")
        self.r.raise_for_status()

    def readable(self):
        return True

    def readinto(self, b):
        for attempt in range(self.retries):
            try:
                data = self.r.raw.read(len(b), decode_content=False)
                n = len(data)
                b[:n] = data
                self.pos += n
                return n
            except Exception as e:  # noqa: BLE001
                print(f"  Abbruch bei Byte {self.pos}: {e} -> setze fort", flush=True)
                time.sleep(3 * (attempt + 1))
                self._open()
        raise RuntimeError("Stream mehrfach abgebrochen")


def kandidaten_liste(de: pd.DataFrame, bb: pd.DataFrame, teil: int) -> list[str]:
    """Kandidaten für die visuelle Vorauswahl in einem Archivteil."""
    d = de[de.teil == teil]
    d = d[~d["Image Index"].isin(DUPLIKATE)]
    namen = set(bb[bb.img.isin(d["Image Index"])].img)            # alle Bilder mit Radiologen-Box
    selten = ["Consolidation", "Edema", "Emphysema", "Fibrosis", "Pleural_Thickening", "Hernia"]
    for cls in selten:                                                # Einzel-Label-Bilder seltener Klassen
        s = d[(d["Finding Labels"] == cls)].copy()
        s["pa"] = (s["View Position"] == "PA").astype(int)
        s = s.sort_values(["pa", "Patient Age"], ascending=[False, True])
        namen |= set(s.head(60)["Image Index"])
    nf = d[(d["Finding Labels"] == "No Finding") & (d["View Position"] == "PA")
           & d["Patient Age"].between(20, 65) & (d["Follow-up #"] == 0)]
    namen |= set(nf.sample(30, random_state=1)["Image Index"])
    return sorted(namen)


def extract():
    de, bb = tabellen()
    KAND.mkdir(parents=True, exist_ok=True)
    for teil in TEILE:
        want = {n for n in kandidaten_liste(de, bb, teil) if not (KAND / n).exists()}
        print(f"Teil {teil}: {len(want)} Kandidaten zu extrahieren", flush=True)
        if not want:
            continue
        stream = io.BufferedReader(ResumableStream(tar_url(teil)), buffer_size=1 << 20)
        with tarfile.open(fileobj=stream, mode="r|gz") as tf:
            for m in tf:
                name = Path(m.name).name
                if m.isfile() and name in want:
                    data = tf.extractfile(m).read()
                    (KAND / name).write_bytes(data)   # nur PNG-Bytes, keine tar-Pfade übernommen
                    want.discard(name)
                    if not want:
                        break
        print(f"Teil {teil}: fertig, fehlend: {len(want)}", flush=True)


# --------------------------------------------------------------------------- Kontaktbögen
def mit_box(name: str, boxes: list, width: int = 4) -> Image.Image:
    """RGB-Kopie mit eingezeichneten Radiologen-Boxen (nur Rahmen, keine Beschriftung)."""
    im = Image.open(KAND / name).convert("RGB")
    dr = ImageDraw.Draw(im)
    for (x, y, w, h) in boxes:
        dr.rectangle([x, y, x + w, y + h], outline=(255, 210, 0), width=width)
    return im


def sheets():
    de, bb = tabellen()
    have = {p.name for p in KAND.glob("*.png")}
    d = de[de["Image Index"].isin(have)].set_index("Image Index")
    INTERN.mkdir(parents=True, exist_ok=True)
    tmpdir = INTERN / "tmp_box"
    tmpdir.mkdir(exist_ok=True)
    gruppen = {}
    for f, g in bb[bb.img.isin(have)].groupby("finding"):
        imgs = list(dict.fromkeys(g.img))
        paths = []
        for n in imgs:      # Vorschau mit Box
            p = tmpdir / f"{f}_{n}"
            mit_box(n, bb[(bb.img == n) & (bb.finding == f)][["x", "y", "w", "h"]].values.tolist()).save(p)
            paths.append(p)
        gruppen[f"bbox_{f}"] = (imgs, paths)
    for cls in ["Consolidation", "Edema", "Emphysema", "Fibrosis", "Pleural_Thickening", "Hernia", "No Finding"]:
        s = d[d["Finding Labels"] == cls].copy()
        s["pa"] = (s["View Position"] == "PA").astype(int)
        imgs = list(s.sort_values(["pa", "Patient Age"], ascending=[False, True]).index)
        gruppen[f"single_{cls}"] = (imgs, [KAND / n for n in imgs])
    for gname, (imgs, paths) in gruppen.items():
        for k in range(0, len(imgs), 16):
            chunk = imgs[k:k + 16]
            labels = [f"{n[:12]} {d.loc[n, 'View Position']} {d.loc[n, 'Patient Sex']}{d.loc[n, 'Patient Age']} "
                      f"{d.loc[n, 'Finding Labels'][:22]}" for n in chunk]
            out = INTERN / f"sheet_{kt.slug(gname)}_{k // 16}.jpg"
            kt.contact_sheet(paths[k:k + 16], out, cols=4, cell=300, labels=labels)
            print(out)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    {"meta": meta, "extract": extract, "sheets": sheets}.get(cmd, lambda: globals()[cmd]())()
