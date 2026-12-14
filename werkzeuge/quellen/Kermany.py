"""Kermany et al. (Version 2): OCT der Netzhaut und Kinder-Röntgen-Thorax – Auswahl für Klinik Trainer.

Quelle: Mendeley Data, "Labeled Optical Coherence Tomography (OCT) and Chest X-Ray Images
for Classification", Version 2, doi:10.17632/rscbjbr9sj.2
    Landingpage: https://data.mendeley.com/datasets/rscbjbr9sj/2
    Download (ausschließlich dieser öffentliche Endpunkt, 302 auf signierte S3-URL, Range-fähig):
        https://data.mendeley.com/public-api/zip/rscbjbr9sj/download/2
    Die Einzeldatei-URLs ("file_downloaded") liegen hinter einer Cloudflare-Bot-Prüfung und
    werden NICHT verwendet.

Lizenz (verifiziert über https://data.mendeley.com/public-api/datasets/rscbjbr9sj?version=2):
    data_licence.short_name = "CC BY 4.0", full_name = "Creative Commons Attribution 4.0 International".
    (Version 3 hätte eine andere Lizenz – nicht verwenden.)

Aufbau des äußeren ZIP (Mitglieder DEFLATE-komprimiert, daher nur als Strom lesbar):
    OCT2017.tar.gz (5,8 GB)  -> wird per tarfile "r|gz" gestreamt, Abbruch sobald genug Kandidaten
    ChestXRay2017.zip (1,2 GB) -> wird als Strom auf die Platte geschrieben, lokal geöffnet,
                                  Kandidaten extrahiert, danach gelöscht.

Aufruf (immer ``python3 -I``):
    python3 -I Kermany.py chest    # Röntgen-Kandidaten
    python3 -I Kermany.py oct      # OCT-Kandidaten
    python3 -I Kermany.py sheets   # Kontaktbögen (staging/_intern)
    python3 -I Kermany.py build    # Auswahl -> staging + manifest.jsonl
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import collections
import random
import shutil
import tarfile
import zipfile
from pathlib import Path

from PIL import Image

KEY = "Kermany"
ZIP_URL = "https://data.mendeley.com/public-api/zip/rscbjbr9sj/download/2"
DATENSATZ_URL = "https://doi.org/10.17632/rscbjbr9sj.2"
RAW = kt.raw_dir(KEY)
KAND_CXR = RAW / "kandidaten_cxr"
KAND_OCT = RAW / "kandidaten_oct"
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"

OCT_PRO_KLASSE = 40          # Kandidaten je OCT-Klasse (aus verschiedenen Patienten)
CXR_PRO_KLASSE = 40          # Kandidaten je Röntgen-Klasse


def outer_zip() -> zipfile.ZipFile:
    # 8-MB-Blöcke: jede Anfrage folgt der Mendeley-Weiterleitung neu (signierte URLs laufen ab)
    return kt.remote_zip(ZIP_URL, block_size=8 << 20, max_blocks=4)


# --------------------------------------------------------------------------- Röntgen
def chest():
    local = RAW / "ChestXRay2017.zip"
    if not local.exists():
        z = outer_zip()
        tmp = local.with_suffix(".part")
        with z.open("ChestXRay2017.zip") as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst, length=16 << 20)
        tmp.replace(local)
    KAND_CXR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(local) as cz:
        names = [n for n in cz.namelist() if n.lower().endswith((".jpeg", ".jpg", ".png"))
                 and "__MACOSX" not in n]
        (RAW / "chestxray_namelist.txt").write_text("\n".join(names))
        klassen = collections.defaultdict(list)
        for n in names:
            parts = n.split("/")
            fname = parts[-1].lower()
            if "/NORMAL/" in n:
                k = "NORMAL"
            elif "bacteria" in fname:
                k = "BACTERIA"
            elif "virus" in fname:
                k = "VIRUS"
            else:
                continue
            klassen[(parts[-3] if len(parts) >= 3 else "", k)].append(n)
        print({str(k): len(v) for k, v in klassen.items()})
        rnd = random.Random(7)
        for (split, k), lst in sorted(klassen.items()):
            if split != "test":      # Testsplit ist bereits patientengetrennt und klein genug
                continue
            for n in rnd.sample(lst, min(CXR_PRO_KLASSE, len(lst))):
                out = KAND_CXR / f"{k}__{Path(n).name}"
                if not out.exists():
                    out.write_bytes(cz.read(n))
    print("Röntgen-Kandidaten:", len(list(KAND_CXR.iterdir())))


# --------------------------------------------------------------------------- OCT
def oct_():
    KAND_OCT.mkdir(parents=True, exist_ok=True)
    z = outer_zip()
    count = collections.Counter()
    patients = collections.defaultdict(set)
    seen_dirs = collections.Counter()
    with z.open("OCT2017.tar.gz") as src:
        with tarfile.open(fileobj=src, mode="r|gz") as tf:
            for m in tf:
                if not m.isfile():
                    continue
                parts = m.name.split("/")
                seen_dirs["/".join(parts[:-1])] += 1
                fname = parts[-1]
                if not fname.lower().endswith((".jpeg", ".jpg")):
                    continue
                k = fname.split("-")[0]
                if k not in ("CNV", "DME", "DRUSEN", "NORMAL") or count[k] >= OCT_PRO_KLASSE:
                    continue
                pid = fname.split("-")[1]
                if pid in patients[k]:          # je Patient nur ein Kandidat
                    continue
                patients[k].add(pid)
                split = parts[-3] if len(parts) >= 3 else "x"
                (KAND_OCT / f"{split}__{fname}").write_bytes(tf.extractfile(m).read())
                count[k] += 1
                if all(count[c] >= OCT_PRO_KLASSE for c in ("CNV", "DME", "DRUSEN", "NORMAL")):
                    break
    print("OCT-Kandidaten:", dict(count), "gesehene Ordner:", dict(seen_dirs))


# --------------------------------------------------------------------------- Kontaktbögen
def sheets():
    INTERN.mkdir(parents=True, exist_ok=True)
    for d, prefixes in ((KAND_CXR, ("NORMAL", "BACTERIA", "VIRUS")),
                        (KAND_OCT, ("CNV", "DME", "DRUSEN", "NORMAL"))):
        for pre in prefixes:
            files = sorted(p for p in d.iterdir() if pre in p.name.split("__")[-1].upper().split("-")[0]
                           or p.name.startswith(pre + "__"))
            for k in range(0, len(files), 16):
                chunk = files[k:k + 16]
                out = INTERN / f"sheet_{d.name}_{pre}_{k // 16}.jpg"
                kt.contact_sheet(chunk, out, cols=4, cell=320,
                                 labels=[f"{p.name[:40]} {Image.open(p).size}" for p in chunk])
                print(out)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    {"chest": chest, "oct": oct_, "sheets": sheets}.get(cmd, lambda: globals()[cmd]())()
