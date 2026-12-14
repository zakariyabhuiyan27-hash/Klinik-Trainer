#!/usr/bin/env python3
"""MSD – Medical Segmentation Decathlon (Antonelli et al. 2022).

Quelle: unkomprimierte TAR-Archive je Task im öffentlichen S3-Bucket
    https://msd-for-monai.s3-us-west-2.amazonaws.com/TaskXX_Name.tar
Die Archive sind 0,03–29 GB groß. Es wird NICHTS komplett geladen:
  1. ``index``  – die 512-Byte-Tar-Header werden per HTTP-Range-Request
                  abgelaufen (Datenblöcke werden übersprungen) und die
                  Mitgliederliste (Name, Daten-Offset, Größe) als JSON in
                  raw/MSD/<task>_members.json gespeichert.
  2. ``fetch``  – dataset.json und wenige ausgewählte imagesTr/labelsTr-
                  Dateien (.nii.gz) werden gezielt per Range-Request aus dem
                  Archiv nach raw/MSD/<task>/ geschrieben.
  3. ``render`` – repräsentative Schicht durch die Pathologie als 8-bit-PNG
                  (radiologische Orientierung) + Fassung mit Label-Konturen;
                  Manifest-Einträge (deutsch) über kt.Manifest("MSD").

Aufruf (Downloads sind nicht vertrauenswürdig -> immer isoliert):
    python3 -I /home/user/Klinik-Trainer/werkzeuge/quellen/MSD.py index [Task..]
    python3 -I /home/user/Klinik-Trainer/werkzeuge/quellen/MSD.py fetch
    python3 -I /home/user/Klinik-Trainer/werkzeuge/quellen/MSD.py render
Lizenz: dataset.json jedes Tasks enthält "licence": "CC-BY-SA 4.0" (wird beim
Rendern erneut geprüft).
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import json
from pathlib import Path

KEY = "MSD"
BASE = "https://msd-for-monai.s3-us-west-2.amazonaws.com/"
TASKS = ["Task01_BrainTumour", "Task02_Heart", "Task03_Liver", "Task04_Hippocampus",
         "Task05_Prostate", "Task06_Lung", "Task07_Pancreas", "Task08_HepaticVessel",
         "Task09_Spleen", "Task10_Colon"]
RAW = kt.raw_dir(KEY)


# --------------------------------------------------------------------------- 1. Tar-Index
def _parse_size(field: bytes) -> int:
    if field[0] & 0x80:  # GNU base-256
        return int.from_bytes(field[1:], "big")
    s = field.rstrip(b"\0 ").strip()
    return int(s, 8) if s else 0


def _pax_records(data: bytes) -> dict:
    out, i = {}, 0
    while i < len(data):
        sp = data.index(b" ", i)
        ln = int(data[i:sp])
        rec = data[sp + 1: i + ln - 1].decode("utf-8", "replace")
        k, _, v = rec.partition("=")
        out[k] = v
        i += ln
    return out


def walk_tar(task: str) -> list[dict]:
    """Läuft die Tar-Header per Range-Request ab (Datenblöcke werden übersprungen)."""
    out_json = RAW / f"{task}_members.json"
    if out_json.exists():
        return json.loads(out_json.read_text())
    f = kt.HttpRangeFile(BASE + task + ".tar", block_size=32768, max_blocks=8)
    members, off, pax, longname = [], 0, {}, None
    while off + 512 <= f.length:
        f.seek(off)
        hdr = f.read(512)
        if hdr == b"\0" * 512:
            break
        name = hdr[0:100].rstrip(b"\0").decode("utf-8", "replace")
        prefix = hdr[345:500].rstrip(b"\0").decode("utf-8", "replace") if hdr[257:262] == b"ustar" else ""
        if prefix:
            name = prefix + "/" + name
        size = _parse_size(hdr[124:136])
        typ = hdr[156:157]
        data_off = off + 512
        nxt = data_off + ((size + 511) // 512) * 512
        if typ in (b"x", b"g"):          # PAX-Header: Name/Größe des nächsten Mitglieds
            f.seek(data_off)
            pax = _pax_records(f.read(size))
        elif typ == b"L":                # GNU-Langname
            f.seek(data_off)
            longname = f.read(size).rstrip(b"\0").decode("utf-8", "replace")
        else:
            if longname:
                name, longname = longname, None
            if "path" in pax:
                name = pax["path"]
            if "size" in pax:
                size = int(pax["size"])
                nxt = data_off + ((size + 511) // 512) * 512
            pax = {}
            base = name.rsplit("/", 1)[-1]
            if typ in (b"0", b"\0") and not base.startswith("._") and base != ".DS_Store":
                members.append({"name": name, "offset": data_off, "size": size})
        off = nxt
    out_json.write_text(json.dumps(members, indent=0))
    return members


def cmd_index(tasks):
    for t in tasks:
        m = walk_tar(t)
        print(t, len(m), "Mitglieder", flush=True)


# --------------------------------------------------------------------------- 2. Gezielter Abruf
def fetch_member(task: str, name: str) -> Path:
    """Holt ein einzelnes Tar-Mitglied per Range-Request nach raw/MSD/<task>/."""
    members = {m["name"].lstrip("./"): m for m in walk_tar(task)}
    m = members[name.lstrip("./")]
    # Bilder und Labels tragen denselben Dateinamen -> Unterordner (imagesTr/labelsTr) beibehalten
    teile = Path(name.lstrip("./")).parts[1:]          # ohne führenden TaskXX-Ordner
    dest = RAW / task / Path(*teile)
    if dest.exists() and dest.stat().st_size == m["size"]:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    end = m["offset"] + m["size"] - 1
    kt.download(BASE + task + ".tar", dest, headers={"Range": f"bytes={m['offset']}-{end}"},
                timeout=600)
    if dest.stat().st_size != m["size"]:
        dest.unlink()
        raise RuntimeError(f"Größe stimmt nicht: {name}")
    return dest


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "index":
        cmd_index(sys.argv[2:] or TASKS)


# --------------------------------------------------------------------------- 2b. Kandidatenauswahl
def mitglieder(task):
    return {m["name"].split("/", 1)[1]: m for m in walk_tar(task)}


def dataset_json(task) -> dict:
    p = fetch_member(task, f"{task}/dataset.json")
    return json.loads(p.read_text())


def label_statistik(task, n=12, pathologie_labels=None):
    """Lädt die Labels der n kleinsten Trainingsbilder und misst die Voxelzahl je Label."""
    import nibabel as nib
    import numpy as np
    ms = mitglieder(task)
    bilder = sorted((m for k, m in ms.items() if k.startswith("imagesTr/") and k.endswith(".nii.gz")),
                    key=lambda m: m["size"])[:n]
    out = []
    for m in bilder:
        fn = m["name"].rsplit("/", 1)[1]
        lp = fetch_member(task, f"{task}/labelsTr/{fn}")
        im = nib.load(str(lp))
        a = np.asarray(im.dataobj)
        vox = float(np.prod(im.header.get_zooms()[:3]))
        werte = {int(v): round(int((a == v).sum()) * vox / 1000, 1) for v in np.unique(a) if v}
        out.append(dict(datei=fn, bild_MB=round(m["size"] / 1e6, 1), shape=a.shape,
                        zooms=[round(float(z), 2) for z in im.header.get_zooms()[:3]], ml=werte))
    (RAW / f"{task}_labelstat.json").write_text(json.dumps(out, indent=1))
    return out


def cmd_kandidaten(tasks):
    for t in tasks:
        dj = dataset_json(t)
        print("==", t, "| licence:", dj.get("licence"), "| labels:", dj.get("labels"), "| modality:",
              dj.get("modality"), "| reference:", str(dj.get("reference"))[:80], flush=True)
        for r in label_statistik(t):
            print("  ", r["datei"], r["bild_MB"], "MB", r["shape"], r["zooms"], r["ml"], flush=True)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "kandidaten":
    cmd_kandidaten(sys.argv[2:] or [t for t in TASKS if t != "Task04_Hippocampus"])
