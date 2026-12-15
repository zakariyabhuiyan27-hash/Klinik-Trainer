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


# --------------------------------------------------------------------------- 3. Rendern
# Auswahl: je Task ein typischer Fall (kleine Datei, Pathologie gut sichtbar), Schicht mit
# maximaler Läsionsfläche (bzw. anatomisch passender Ebene); alle Bilder visuell geprüft.
FARBEN = {"gelb": (255, 215, 0), "rot": (255, 45, 45), "cyan": (0, 215, 255), "gruen": (70, 235, 90)}

# id: Dateistamm; ebene axial|sagittal (Task02: Erfassungsebene, siehe unten); k = Schichtindex
# im kanonischen RAS-Array; kanal bei 4D-Daten; fenster: (L, W) für CT oder "mrt" (Perzentile)
BILDER = [
    dict(id="BRATS_449_t1km_axial", task="Task01_BrainTumour", fall="BRATS_449", ebene="axial", k=83, kanal=2, fenster="mrt"),
    dict(id="BRATS_449_flair_axial", task="Task01_BrainTumour", fall="BRATS_449", ebene="axial", k=83, kanal=0, fenster="mrt"),
    dict(id="BRATS_449_flair_axial_markiert", task="Task01_BrainTumour", fall="BRATS_449", ebene="axial", k=83, kanal=0,
         fenster="mrt", labels=[(1, "gelb"), (2, "rot"), (3, "cyan")]),
    dict(id="la_004_sagittal", task="Task02_Heart", fall="la_004", ebene="sagittal_la", k=None, fenster="mrt"),
    dict(id="la_004_sagittal_markiert", task="Task02_Heart", fall="la_004", ebene="sagittal_la", k=None, fenster="mrt",
         labels=[(1, "gelb")]),
    dict(id="liver_74_axial", task="Task03_Liver", fall="liver_74", ebene="axial", k=79, fenster=(40, 400)),
    dict(id="liver_74_axial_markiert", task="Task03_Liver", fall="liver_74", ebene="axial", k=79, fenster=(40, 400),
         labels=[(1, "gelb"), (2, "rot")]),
    dict(id="prostate_47_t2_axial", task="Task05_Prostate", fall="prostate_47", ebene="axial", k=9, kanal=0, fenster="mrt", fokus_mm=90),
    dict(id="prostate_47_t2_axial_markiert", task="Task05_Prostate", fall="prostate_47", ebene="axial", k=9, kanal=0,
         fenster="mrt", fokus_mm=90, labels=[(1, "gelb"), (2, "cyan")]),
    dict(id="lung_065_axial", task="Task06_Lung", fall="lung_065", ebene="axial", k=83, fenster=(-600, 1500)),
    dict(id="lung_065_axial_markiert", task="Task06_Lung", fall="lung_065", ebene="axial", k=83, fenster=(-600, 1500),
         labels=[(1, "rot")]),
    dict(id="pancreas_385_axial", task="Task07_Pancreas", fall="pancreas_385", ebene="axial", k=21, fenster=(40, 400)),
    dict(id="pancreas_385_axial_markiert", task="Task07_Pancreas", fall="pancreas_385", ebene="axial", k=21,
         fenster=(40, 400), labels=[(1, "gelb"), (2, "rot")]),
    dict(id="hepaticvessel_246_axial", task="Task08_HepaticVessel", fall="hepaticvessel_246", ebene="axial", k=8,
         fenster=(40, 400)),
    dict(id="hepaticvessel_246_axial_markiert", task="Task08_HepaticVessel", fall="hepaticvessel_246", ebene="axial",
         k=8, fenster=(40, 400), labels=[(1, "cyan"), (2, "rot")]),
    dict(id="spleen_8_axial", task="Task09_Spleen", fall="spleen_8", ebene="axial", k=17, fenster=(40, 400)),
    dict(id="spleen_8_axial_markiert", task="Task09_Spleen", fall="spleen_8", ebene="axial", k=17, fenster=(40, 400),
         labels=[(1, "gruen")]),
    dict(id="colon_027_axial", task="Task10_Colon", fall="colon_027", ebene="axial", k=20, fenster=(40, 400)),
    dict(id="colon_027_axial_markiert", task="Task10_Colon", fall="colon_027", ebene="axial", k=20, fenster=(40, 400),
         labels=[(1, "rot")]),
    # --- Vielfalt (Nachtrag 15.12.2026): weitere Fälle je Task; k = Schicht mit größter Läsionsfläche
    dict(id="BRATS_433_t1km_axial", task="Task01_BrainTumour", fall="BRATS_433", ebene="axial", k=48, kanal=2, fenster="mrt"),
    dict(id="liver_72_axial", task="Task03_Liver", fall="liver_72", ebene="axial", k=71, fenster=(40, 400)),
    dict(id="liver_77_axial", task="Task03_Liver", fall="liver_77", ebene="axial", k=77, fenster=(40, 400)),
    dict(id="liver_77_axial_markiert", task="Task03_Liver", fall="liver_77", ebene="axial", k=77, fenster=(40, 400),
         labels=[(2, "rot")]),
    dict(id="lung_026_axial", task="Task06_Lung", fall="lung_026", ebene="axial", k=176, fenster=(-600, 1500)),
    dict(id="lung_051_axial", task="Task06_Lung", fall="lung_051", ebene="axial", k=96, fenster=(-600, 1500)),
    dict(id="pancreas_099_axial", task="Task07_Pancreas", fall="pancreas_099", ebene="axial", k=24, fenster=(40, 400)),
    dict(id="pancreas_099_axial_markiert", task="Task07_Pancreas", fall="pancreas_099", ebene="axial", k=24,
         fenster=(40, 400), labels=[(1, "gelb"), (2, "rot")]),
    dict(id="pancreas_045_axial", task="Task07_Pancreas", fall="pancreas_045", ebene="axial", k=23, fenster=(40, 400)),
    dict(id="pancreas_045_axial_markiert", task="Task07_Pancreas", fall="pancreas_045", ebene="axial", k=23,
         fenster=(40, 400), labels=[(1, "gelb"), (2, "rot")]),
    dict(id="hepaticvessel_049_axial", task="Task08_HepaticVessel", fall="hepaticvessel_049", ebene="axial", k=18,
         fenster=(40, 400)),
    dict(id="hepaticvessel_049_axial_markiert", task="Task08_HepaticVessel", fall="hepaticvessel_049", ebene="axial",
         k=18, fenster=(40, 400), labels=[(2, "rot")]),
    dict(id="colon_157_axial", task="Task10_Colon", fall="colon_157", ebene="axial", k=7, fenster=(40, 400)),
    dict(id="colon_111_axial", task="Task10_Colon", fall="colon_111", ebene="axial", k=17, fenster=(40, 400)),
    dict(id="colon_111_axial_markiert", task="Task10_Colon", fall="colon_111", ebene="axial", k=17, fenster=(40, 400),
         labels=[(1, "rot")]),
]


def lade_fall(task, fall):
    """Bild + Label als kanonisches RAS-Array (nibabel.as_closest_canonical)."""
    import nibabel as nib
    import numpy as np
    im = nib.as_closest_canonical(nib.load(str(RAW / task / "imagesTr" / f"{fall}.nii.gz")))
    lb = nib.as_closest_canonical(nib.load(str(RAW / task / "labelsTr" / f"{fall}.nii.gz")))
    return (np.asarray(im.dataobj, dtype=np.float32), np.asarray(lb.dataobj).astype(np.int16),
            [float(z) for z in im.header.get_zooms()[:3]])


def schicht(b, a, lab, zooms):
    """2D-Schicht (Bild, Label, Pixelabstand y/x in mm, Beschreibung der Schichtlage)."""
    import numpy as np
    if a.ndim == 4:
        a = a[..., b.get("kanal", 0)]
    if b["ebene"] == "axial":
        # RAS: radiologische Darstellung = Patient rechts links im Bild, ventral oben
        k = b["k"]
        return (a[::-1, ::-1, k].T, lab[::-1, ::-1, k].T, (zooms[1], zooms[0]),
                f"axiale Schicht k={k} (Schicht {k + 1} von {a.shape[2]}), radiologische Darstellung gemäß NIfTI-Header")
    if b["ebene"] == "sagittal_la":
        # Task02: Header ohne Orientierung (Einheitsmatrix). Anatomisch geprüft (Wirbelsäule,
        # Aortenbogen, Leber): 3. Array-Achse = links-rechts (sagittale Erfassungsschichten),
        # 2. Achse = kranial(+), 1. Achse = ventral(+). Darstellung: kranial oben, ventral links.
        k = int(np.argmax((lab == 1).sum(axis=(0, 1))))
        return (a[::-1, ::-1, k].T, lab[::-1, ::-1, k].T, (zooms[1], zooms[0]),
                f"sagittale Erfassungsschicht k={k} (Schicht {k + 1} von {a.shape[2]}, Ebene mit größter Vorhoffläche)")
    raise ValueError(b["ebene"])


def zuschnitt(sl, ist_ct):
    """Bounding-Box des Körpers (größte Komponente) + Rand; entfernt Tisch/Leerraum."""
    import numpy as np
    from skimage.measure import label as cc
    maske = sl > -500 if ist_ct else sl > np.percentile(sl, 60) * 0.25
    lab = cc(maske)
    if lab.max() == 0:
        return 0, sl.shape[0], 0, sl.shape[1]
    groesste = np.argmax(np.bincount(lab.ravel())[1:]) + 1
    ys, xs = np.where(lab == groesste)
    r = 8
    return (max(0, ys.min() - r), min(sl.shape[0], ys.max() + r + 1),
            max(0, xs.min() - r), min(sl.shape[1], xs.max() + r + 1))


def render_bild(b):
    import numpy as np
    from PIL import Image
    from scipy import ndimage as ndi
    a, lab, zooms = lade_fall(b["task"], b["fall"])
    sl, ls, (py, px), lage = schicht(b, a, lab, zooms)
    ist_ct = b["fenster"] != "mrt"
    if b.get("fokus_mm"):
        # quadratischer Ausschnitt um den Schwerpunkt der Organ-/Läsionsmaske (z. B. Prostata)
        cy, cx = [int(v.mean()) for v in np.where(ls > 0)]
        hy, hx = int(b["fokus_mm"] / 2 / py), int(b["fokus_mm"] / 2 / px)
        y0, y1, x0, x1 = max(0, cy - hy), min(sl.shape[0], cy + hy), max(0, cx - hx), min(sl.shape[1], cx + hx)
        zuschnitt_txt = f"Ausschnitt {b['fokus_mm']} × {b['fokus_mm']} mm um das Organ"
    else:
        y0, y1, x0, x1 = zuschnitt(sl, ist_ct)
        zuschnitt_txt = "auf die Körperkontur zugeschnitten"
    sl, ls = sl[y0:y1, x0:x1], ls[y0:y1, x0:x1]
    if ist_ct:
        L, W = b["fenster"]
        g = kt.window(sl, L, W)
        fenster_txt = f"Fenster W{W}/L{L}"
    else:
        # MRT: lineare Grauwertskala zwischen 0,5. und 99,5. Perzentil der Signale oberhalb des Hintergrunds
        gewebe = sl[sl > 0.05 * np.percentile(sl, 99)]
        lo, hi = np.percentile(gewebe, 0.5), np.percentile(gewebe, 99.5)
        g = (np.clip((sl - lo) / (hi - lo), 0, 1) * 255).astype(np.uint8)
        fenster_txt = "Grauwerte linear zwischen 0,5. und 99,5. Perzentil (Signal oberhalb des Hintergrunds)"
    # Vergrößerung auf ca. 800–1000 px (Lanczos), anisotrope Pixel werden dabei korrigiert
    f = max(1, min(4, round(900 / max(g.shape[0] * py / px, g.shape[1]))))
    h, w = round(g.shape[0] * f * py / px), g.shape[1] * f
    img = Image.fromarray(g).resize((w, h), Image.LANCZOS).convert("RGB")
    schritte = [f"aus NIfTI gerendert, {fenster_txt}", lage, zuschnitt_txt]
    schritte.append(f"{f}-fach vergrößert (Lanczos)" if (f > 1 or h != g.shape[0]) else "Originalauflösung")
    if b.get("labels"):
        arr = np.asarray(img).astype(np.float32)
        for wert, farbe in b["labels"]:
            m = np.asarray(Image.fromarray(((ls == wert) * 255).astype(np.uint8)).resize((w, h), Image.NEAREST)) > 0
            rand = m & ~ndi.binary_erosion(m, iterations=2)
            c = np.array(FARBEN[farbe], np.float32)
            arr[m] = arr[m] * 0.78 + c * 0.22
            arr[rand] = c
        img = Image.fromarray(arr.astype(np.uint8))
        schritte.append("Konturen und halbtransparente Flächen der Original-Segmentierung eingezeichnet (" +
                        ", ".join(f"{farbe} = Label {wert}" for wert, farbe in b["labels"]) + ")")
    out = kt.staging_dir(KEY) / f"MSD_{b['id']}.png"
    kt.save_png(img, out)
    return out, "; ".join(schritte), img.size


def cmd_vorschau():
    pfade = []
    for b in BILDER:
        p, bearb, size = render_bild(b)
        print(p.name, size, "|", bearb, flush=True)
        pfade.append(p)
    intern = kt.staging_dir(KEY) / "_intern"
    intern.mkdir(parents=True, exist_ok=True)
    kt.contact_sheet(pfade, intern / "k_final.jpg", cols=4, cell=420)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "vorschau":
    cmd_vorschau()


# --------------------------------------------------------------------------- 4. Manifest
ZIT_MSD = ("Antonelli M, Reinke A, Bakas S, et al. The Medical Segmentation Decathlon. Nat Commun "
           "2022;13:4128. doi:10.1038/s41467-022-30695-9. – Simpson AL, Antonelli M, Bakas S, et al. A large "
           "annotated medical image dataset for the development and evaluation of segmentation algorithms. "
           "arXiv:1902.09063 (2019).")
ZIT_TASK = {
    "Task01_BrainTumour": (" – Originaldaten BraTS: Menze BH, Jakab A, Bauer S, et al. The Multimodal Brain Tumor "
                           "Image Segmentation Benchmark (BRATS). IEEE Trans Med Imaging 2015;34:1993-2024; Bakas S, "
                           "Akbari H, Sotiras A, et al. Advancing The Cancer Genome Atlas glioma MRI collections with "
                           "expert segmentation labels and radiomic features. Sci Data 2017;4:170117."),
    "Task02_Heart": (" – Originaldaten: Tobon-Gomez C, Geers AJ, Peters J, et al. Benchmark for Algorithms Segmenting "
                     "the Left Atrium From 3D CT and MRI Datasets. IEEE Trans Med Imaging 2015;34:1460-1473."),
    "Task03_Liver": (" – Originaldaten LiTS: Bilic P, Christ P, Li HB, et al. The Liver Tumor Segmentation Benchmark "
                     "(LiTS). Med Image Anal 2023;84:102680."),
}
HINWEIS_SA = ("Lizenz CC BY-SA 4.0 (Weitergabe unter gleichen Bedingungen): Diese gerenderte Fassung und jede "
              "weitere Bearbeitung sind ebenfalls unter CC BY-SA 4.0 weiterzugeben.")
HINWEIS_OV = (" Markierung = Original-Segmentierung des Datensatzes (Expertenannotation), Ränder können um "
              "1–2 Voxel abweichen; Farbzuordnung siehe Beschreibung, keine Beschriftung im Bild.")
GEPRUEFT = "Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"

# Texte je Fall (unmarkierte Fassung); die markierte Fassung ergänzt den Farbschlüssel.
T = {}
T["BRATS_449_t1km_axial"] = dict(
    fachgebiet="Radiologie; Neuroradiologie; Neurochirurgie",
    modalitaet="MRT Kopf, T1-gewichtet nach Gadolinium (T1-KM), axial",
    modalitaet_kurz="MRT-Kopf",
    koerperregion="Gehirn, Großhirn auf Höhe der Vorderhörner der Seitenventrikel",
    befund_kurz="Hochgradiges Gliom",
    titel="Hochgradiges Gliom frontal – MRT T1 mit Kontrastmittel",
    diagnose=("Gliom (BraTS-Kollektiv, WHO-Grad im Datensatz nicht angegeben); bildmorphologisch hochgradig "
              "(Glioblastom-typisches Muster)"),
    beschreibung=(
        "Axiale T1-gewichtete MRT nach Gadoliniumgabe (Datensatz: Schädel digital entfernt, Sequenzen koregistriert, "
        "1 mm isotrop) auf Höhe der Vorderhörner der Seitenventrikel. Frontal in der Hemisphäre der linken Bildhälfte "
        "liegt eine etwa 5 × 5 cm große, unregelmäßig begrenzte Raumforderung mit dicker, girlandenförmiger "
        "Kontrastmittelanreicherung und zentral nicht anreichernden, hypointensen Nekroseanteilen. Das ipsilaterale "
        "Vorderhorn ist komprimiert, die Mittellinienstrukturen sind gering zur Gegenseite verlagert. Das angrenzende "
        "Marklager ist T1-hypointens (Ödem bzw. Tumorinfiltration); die Gegenseite ist unauffällig."),
    lernhinweise=(
        "Girlandenförmige Randanreicherung mit zentraler Nekrose und perifokalem Ödem ist das klassische Bild des "
        "Glioblastoms; wichtigste Differenzialdiagnosen sind Metastase und Hirnabszess (Diffusionsrestriktion im "
        "Abszesszentrum). Raumforderungszeichen – Ventrikelkompression, Mittellinienverlagerung, drohende Herniation – "
        "immer mitbeurteilen."))
T["BRATS_449_flair_axial"] = dict(
    T["BRATS_449_t1km_axial"],
    modalitaet="MRT Kopf, FLAIR, axial",
    titel="Hochgradiges Gliom frontal – MRT FLAIR mit perifokalem Ödem",
    beschreibung=(
        "Axiale FLAIR-Aufnahme derselben Schichtposition (Datensatz: Schädel digital entfernt, 1 mm isotrop). Die "
        "frontale Raumforderung in der linken Bildhälfte zeigt ein inhomogenes, überwiegend hyperintenses Signal. Um "
        "sie herum, vor allem dorsal und lateral im frontalen Marklager, erstreckt sich eine ausgedehnte, "
        "fingerförmig in das Marklager reichende FLAIR-Hyperintensität (perifokales vasogenes Ödem bzw. nicht "
        "anreichernde Tumorinfiltration). Raumforderungseffekt mit Kompression des ipsilateralen Vorderhorns. Rinde "
        "und Marklager der Gegenseite zeigen ein normales Signal."),
    lernhinweise=(
        "FLAIR unterdrückt das Liquorsignal und macht Ödem und infiltrierende Gliomanteile sichtbar; die "
        "FLAIR-Veränderung reicht beim Glioblastom typischerweise weit über den anreichernden Tumor hinaus. Für "
        "Resektions- und Bestrahlungsplanung sowie die Verlaufsbeurteilung (RANO-Kriterien) werden T1-KM und FLAIR "
        "gemeinsam ausgewertet."))
T["BRATS_449_flair_axial_markiert"] = dict(
    T["BRATS_449_flair_axial"],
    titel="Hochgradiges Gliom – Tumorsubregionen farbig markiert (FLAIR)",
    farbschluessel=("gelb = peritumorales Ödem (Label 1 „edema“, Gesamtvolumen ca. 59 ml), rot = nicht anreichernder "
                    "Tumoranteil/Nekrose (Label 2 „non-enhancing tumor“, ca. 18 ml), cyan = kontrastmittelanreichernder "
                    "Tumor (Label 3 „enhancing tumour“, ca. 54 ml)"),
    lernhinweise=(
        "Die BraTS-Subregionen entsprechen klinischen Zielvolumina: „Tumorkern“ (anreichernder + nekrotischer/nicht "
        "anreichernder Anteil) für die Resektion, „Gesamttumor“ einschließlich FLAIR-Veränderung für die "
        "Strahlentherapieplanung. Zum Selbsttest zuerst die unmarkierte Fassung beurteilen."))
T["la_004_sagittal"] = dict(
    fachgebiet="Radiologie; Kardiologie; Anatomie",
    modalitaet="Kardio-MRT, 3D-Gesamtherz-Sequenz (helles Blut), paramediane sagittale Schicht",
    modalitaet_kurz="MRT-Herz",
    koerperregion="Herz und Mediastinum, Sagittalschicht durch den linken Vorhof",
    befund_kurz="Linker Vorhof",
    titel="Linker Vorhof in der Kardio-MRT – sagittale Schicht",
    diagnose="Kein Befund angegeben – Datensatz zur Segmentierung des linken Vorhofs (Label „left atrium“)",
    beschreibung=(
        "Paramediane, annähernd sagittale Schicht einer 3D-Kardio-MRT mit hellem Blutsignal (Darstellung: kranial "
        "oben, ventral links, dorsal rechts). Der linke Vorhof liegt als glatt begrenzter, ovaler, signalreicher "
        "Hohlraum im dorsalen Abschnitt des Herzens und grenzt nach dorsal an das hintere Mediastinum und die "
        "Wirbelsäule. Kranial zieht der Aortenbogen über den Vorhof nach dorsal; ventral sind Aortenwurzel und "
        "rechtsventrikuläre Ausflussbahn mit hellem Blutsignal angeschnitten. Kaudal schließen sich Zwerchfell und "
        "Oberbauch an."),
    lernhinweise=(
        "Der linke Vorhof ist die am weitesten dorsal gelegene Herzhöhle und liegt dem Ösophagus direkt an – "
        "Grundlage der transösophagealen Echokardiographie; ein stark vergrößerter Vorhof kann den Ösophagus "
        "einengen (Dysphagia megalatriensis). Vorhofsegmentierungen werden u. a. zur Planung von Katheterablationen "
        "bei Vorhofflimmern genutzt."))
T["la_004_sagittal_markiert"] = dict(
    T["la_004_sagittal"], titel="Linker Vorhof in der Kardio-MRT – Segmentierung markiert",
    farbschluessel="gelb = linker Vorhof (Label 1 „left atrium“)")
T["liver_74_axial"] = dict(
    fachgebiet="Radiologie; Gastroenterologie; Onkologie",
    modalitaet="CT Abdomen, kontrastverstärkt (venöse Phase), axial, Weichteilfenster W400/L40",
    modalitaet_kurz="CT-Abdomen",
    koerperregion="Oberbauch, kranialer Leberanteil (Höhe Magenfundus und Milz)",
    befund_kurz="Lebertumor",
    titel="Hypodenser Lebertumor im linken Leberlappen – CT",
    diagnose=("Lebertumor (Label „cancer“; Kollektiv aus primären und sekundären Lebertumoren, Entität nicht "
              "angegeben)"),
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs im Weichteilfenster, radiologische Darstellung (Patient rechts = "
        "Bildseite links). Im linkslateralen Leberabschnitt (Segment II/III) liegt eine rundliche, glatt begrenzte, "
        "etwa 7 × 7 cm große Raumforderung, die gegenüber dem kontrastierten Leberparenchym hypodens ist (Median ca. "
        "67 HU gegenüber ca. 98 HU) und die Leberkontur nach links vorwölbt. Am ventralen Rand des rechten "
        "Leberlappens eine glatt begrenzte, deutlich hypodense ovale Struktur außerhalb der Lebersegmentierung (am "
        "ehesten Gallenblase). Die Leber ist insgesamt groß (segmentiertes Lebervolumen ca. 2,4 l). Magen, Milz und "
        "Aorta sind angeschnitten, dorsal beidseits die Lungenbasen."),
    lernhinweise=(
        "Hypodense Leberherde in der venösen Phase: Differenzialdiagnosen sind Metastase, hepatozelluläres Karzinom "
        "(arterielle Hypervaskularisation mit Washout), Zyste (wasseräquivalent, keine Anreicherung) und Hämangiom "
        "(noduläre periphere Anreicherung mit Irisblendenphänomen); zur Charakterisierung ist eine mehrphasige CT "
        "oder MRT nötig. Die Lage wird nach Couinaud-Segmenten angegeben."))
T["liver_74_axial_markiert"] = dict(
    T["liver_74_axial"], titel="Lebertumor im linken Leberlappen – Leber und Tumor markiert",
    farbschluessel="gelb = Leber (Label 1 „liver“), rot = Tumor (Label 2 „cancer“, Gesamtvolumen ca. 127 ml)")
T["prostate_47_t2_axial"] = dict(
    fachgebiet="Radiologie; Urologie",
    modalitaet="MRT Prostata, T2-gewichtet, axial",
    modalitaet_kurz="MRT-Prostata",
    koerperregion="Becken, Prostata auf Höhe der Mittdrüse",
    befund_kurz="Benigne Prostatahyperplasie",
    titel="Zonale Anatomie der Prostata mit vergrößerter Transitionalzone – MRT T2",
    diagnose=("Zonale Prostataanatomie (Labels periphere Zone und Transitionalzone); vergrößerte, knotig umgebaute "
              "Transitionalzone im Sinne einer benignen Prostatahyperplasie (Drüsenvolumen laut Segmentierung "
              "ca. 72 ml); kein Tumorlabel im Datensatz"),
    beschreibung=(
        "Axiale T2-gewichtete MRT der Prostata (Ausschnitt 9 × 9 cm) auf Höhe der Mittdrüse. Die zentral gelegene "
        "Transitionalzone ist deutlich vergrößert und inhomogen-knotig strukturiert mit gemischt hypo- und "
        "hyperintensen Knoten („organisiertes Chaos“) – typisch für eine benigne Prostatahyperplasie. Die periphere "
        "Zone wird dadurch dorsal und dorsolateral zu einem schmalen Saum ausgezogen. Die Drüse misst auf dieser "
        "Schicht etwa 5 × 5,4 cm; dorsal liegt das Rektum mit signalfreiem Luftinhalt, ventral und lateral "
        "periprostatisches Fett mit Venenplexus."),
    lernhinweise=(
        "Rund 70 % der Prostatakarzinome entstehen in der peripheren Zone, die benigne Hyperplasie in der "
        "Transitionalzone. Nach PI-RADS v2.1 wird die periphere Zone primär in der Diffusionsbildgebung, die "
        "Transitionalzone primär in T2 beurteilt; ein Karzinom der peripheren Zone zeigt sich als umschriebener "
        "T2-hypointenser Herd mit Diffusionsrestriktion."))
T["prostate_47_t2_axial_markiert"] = dict(
    T["prostate_47_t2_axial"], titel="Zonale Anatomie der Prostata – periphere Zone und Transitionalzone markiert",
    farbschluessel=("gelb = periphere Zone (Label 1 „PZ“, ca. 21 ml), cyan = Transitionalzone (Label 2 „TZ“, "
                    "ca. 52 ml)"))
T["lung_065_axial"] = dict(
    fachgebiet="Radiologie; Pneumologie; Onkologie",
    modalitaet="CT Thorax, axial, Lungenfenster W1500/L-600",
    modalitaet_kurz="CT-Thorax",
    koerperregion="Thorax, oberes Mediastinum oberhalb der Trachealbifurkation",
    befund_kurz="Lungenkarzinom",
    titel="Lungentumor im linken Oberlappen – CT im Lungenfenster",
    diagnose="Lungenkarzinom (Label „cancer“; MSD-Lungenkollektiv: nicht-kleinzelliges Lungenkarzinom)",
    beschreibung=(
        "Axiale CT des Thorax im Lungenfenster, radiologische Darstellung. Im linken Oberlappen lateral des Hilus "
        "liegt eine etwa 5 × 5 cm große, lobulierte, solide Raumforderung mit unregelmäßigen, teils spikulierten "
        "Rändern; medial schließt sich ein rundlicher, etwa 1,5 cm großer hilusnaher Anteil an. Das übrige "
        "Lungenparenchym ist beidseits regelrecht belüftet, ohne Infiltrate oder Pleuraerguss. Trachea, Aorta "
        "ascendens und Aorta descendens sind angeschnitten; außerhalb des runden Rekonstruktionsfelds erscheint "
        "der Hintergrund grau."),
    lernhinweise=(
        "Malignitätskriterien pulmonaler Herde: Größe (ab 3 cm „Raumforderung“), lobulierter oder spikulierter Rand, "
        "solide Komponente und Wachstum im Verlauf. Für das TNM-Staging zusätzlich das Weichteilfenster "
        "(Mediastinum, Lymphknoten, Gefäß- und Brustwandinfiltration) und die PET-CT heranziehen."))
T["lung_065_axial_markiert"] = dict(
    T["lung_065_axial"], titel="Lungentumor im linken Oberlappen – Tumor markiert",
    farbschluessel="rot = Tumor (Label 1 „cancer“, Tumorvolumen laut Segmentierung ca. 41 ml)")
T["pancreas_385_axial"] = dict(
    fachgebiet="Radiologie; Gastroenterologie; Viszeralchirurgie",
    modalitaet="CT Abdomen, kontrastverstärkt (frühe, pankreatische Phase), axial, Weichteilfenster W400/L40",
    modalitaet_kurz="CT-Abdomen",
    koerperregion="Oberbauch, Höhe Pankreaskorpus und Nierenhili",
    befund_kurz="Pankreastumor",
    titel="Rundliche, kräftig anreichernde Raumforderung im Pankreaskorpus – CT",
    diagnose=("Pankreastumor (Label „cancer“; Entität nicht angegeben – Kollektiv aus resezierten "
              "Pankreasraumforderungen: duktale Adenokarzinome, IPMN, neuroendokrine Tumoren)"),
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs in früher Kontrastmittelphase (kräftig kontrastierte Arterien, "
        "kortikomedulläre Differenzierung der Nieren), radiologische Darstellung. Im Pankreaskorpus links der "
        "A. mesenterica superior und ventral der linken Niere liegt eine rundliche, scharf begrenzte Raumforderung "
        "von etwa 4,4 × 4,3 cm, die kräftig und leicht inhomogen Kontrastmittel aufnimmt (Median ca. 179 HU, "
        "Pankreasparenchym ca. 166 HU). Das übrige angeschnittene Pankreasparenchym ist regelrecht kontrastiert. "
        "Leber, Nieren, Aorta, V. cava inferior und Darmschlingen im Bild ohne weitere Auffälligkeiten."),
    lernhinweise=(
        "Das duktale Adenokarzinom ist typischerweise hypodens, unscharf begrenzt und führt zu Gangaufstau und "
        "Gefäßummauerung; eine scharf begrenzte, früh kräftig anreichernde Raumforderung spricht eher für einen "
        "neuroendokrinen Tumor. Für die Resektabilität entscheidend ist die Lagebeziehung zu A. mesenterica superior, "
        "Truncus coeliacus und Pfortader/V. mesenterica superior."))
T["pancreas_385_axial_markiert"] = dict(
    T["pancreas_385_axial"], titel="Raumforderung im Pankreaskorpus – Pankreas und Tumor markiert",
    farbschluessel="gelb = Pankreas (Label 1 „pancreas“), rot = Tumor (Label 2 „cancer“, Volumen ca. 45 ml)")
T["hepaticvessel_246_axial"] = dict(
    fachgebiet="Radiologie; Gastroenterologie; Onkologie",
    modalitaet="CT Abdomen, kontrastverstärkt (portalvenöse Phase), axial, Weichteilfenster W400/L40",
    modalitaet_kurz="CT-Abdomen",
    koerperregion="Oberbauch, kranialer Leberanteil mit Magen und Milz",
    befund_kurz="Lebertumor",
    titel="Großer hypodenser Tumor im linken Leberlappen – CT",
    diagnose=("Lebertumor (Label „Tumour“; Kollektiv aus primären und sekundären Lebertumoren vor Resektion, "
              "Entität nicht angegeben)"),
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs in portalvenöser Phase, radiologische Darstellung. Im linken "
        "Leberlappen (Segment IV mit Übergreifen auf Segment II/III) liegt eine große, unscharf begrenzte, "
        "inhomogen hypodense Raumforderung von etwa 10 × 7 cm mit fleckig minderkontrastierten Arealen. Im übrigen, "
        "homogen kontrastierten Leberparenchym sind Pfortader- und Lebervenenäste angeschnitten. Magen (luftgefüllt), "
        "Milz, Aorta und Zwerchfellschenkel sind regelrecht abgebildet."),
    lernhinweise=(
        "Große, unscharf begrenzte hypodense Leberherde in der portalvenösen Phase: an Metastasen (häufigste maligne "
        "Leberläsion), intrahepatisches cholangiozelluläres Karzinom oder hepatozelluläres Karzinom denken. Für die "
        "Resektionsplanung ist die Lagebeziehung zu Lebervenen und Pfortaderästen entscheidend – diese Gefäße sind "
        "im Datensatz zusätzlich segmentiert."))
T["hepaticvessel_246_axial_markiert"] = dict(
    T["hepaticvessel_246_axial"], titel="Großer Lebertumor – Tumor und Lebergefäße markiert",
    farbschluessel=("cyan = intrahepatische Gefäße (Label 1 „Vessel“: Pfortader- und Lebervenenäste), rot = Tumor "
                    "(Label 2 „Tumour“, Gesamtvolumen ca. 266 ml)"))
T["spleen_8_axial"] = dict(
    fachgebiet="Radiologie; Anatomie; Innere Medizin",
    modalitaet="CT Abdomen, kontrastverstärkt (portalvenöse Phase), axial, Weichteilfenster W400/L40",
    modalitaet_kurz="CT-Abdomen",
    koerperregion="Oberbauch, Höhe Leberpforte und Milzhilus",
    befund_kurz="Splenomegalie",
    titel="Leicht vergrößerte Milz – CT Oberbauch",
    diagnose=("Milz (Label „spleen“); laut Segmentierung Volumen ca. 500 ml und kraniokaudale Ausdehnung ca. 14 cm – "
              "leichte Splenomegalie (Kollektiv: Patienten unter Chemotherapie bei Lebermetastasen)"),
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs in portalvenöser Phase, radiologische Darstellung. Die Milz liegt "
        "dorsolateral im linken Oberbauch, ist homogen kontrastiert und glatt begrenzt; auf dieser Schicht misst sie "
        "etwa 12 × 8 cm, ihre kraniokaudale Ausdehnung über alle Schichten beträgt ca. 14 cm (Volumen laut "
        "Segmentierung ca. 500 ml) – Befund einer leichten Splenomegalie. Der Magen ist mit positivem oralem "
        "Kontrastmittel gefüllt; Leber mit kontrastierter Pfortader, V. cava inferior, Aorta und Zwerchfellschenkel "
        "sind regelrecht angeschnitten. Fokale Milz- oder Leberläsionen sind auf dieser Schicht nicht abgrenzbar."),
    lernhinweise=(
        "Faustregel für die Milzgröße „4 × 7 × 11 cm“ (Dicke × Breite × Länge); eine Länge über ca. 12–13 cm bzw. "
        "ein Volumen über ca. 300 ml gilt als vergrößert. Ursachen einer Splenomegalie sind u. a. portale "
        "Hypertension, hämatologische und infektiöse Erkrankungen sowie eine sinusoidale Leberschädigung nach "
        "oxaliplatinhaltiger Chemotherapie."))
T["spleen_8_axial_markiert"] = dict(
    T["spleen_8_axial"], titel="Leicht vergrößerte Milz – Milz markiert",
    farbschluessel="grün = Milz (Label 1 „spleen“)")
T["colon_027_axial"] = dict(
    fachgebiet="Radiologie; Gastroenterologie; Viszeralchirurgie; Onkologie",
    modalitaet="CT Abdomen/Becken, kontrastverstärkt (portalvenöse Phase), axial, Weichteilfenster W400/L40",
    modalitaet_kurz="CT-Becken",
    koerperregion="Becken, Höhe der Darmbeinschaufeln (Colon sigmoideum)",
    befund_kurz="Kolonkarzinom",
    titel="Sigmakarzinom mit zirkulärer Wandverdickung – CT",
    diagnose="Primäres Kolonkarzinom des Colon sigmoideum (Label „colon cancer primaries“)",
    beschreibung=(
        "Axiale kontrastverstärkte CT des Beckens auf Höhe der Darmbeinschaufeln, radiologische Darstellung, "
        "Dünndarmschlingen mit positivem oralem Kontrastmittel. Ein vor dem Os sacrum quer verlaufender Abschnitt "
        "des Colon sigmoideum zeigt eine deutliche zirkuläre, unregelmäßige Wandverdickung mit eingeengtem, nur "
        "noch spaltförmig luftgefülltem Lumen; die verdickte Darmwand reicht auf dieser Schicht über etwa 9 cm und "
        "erstreckt sich über ca. 6 cm in kraniokaudaler Richtung. Das umgebende Fettgewebe ist weitgehend "
        "abgrenzbar. Iliakalgefäße, Psoasmuskulatur und Darmbeinschaufeln sind regelrecht angeschnitten."),
    lernhinweise=(
        "Das Kolonkarzinom zeigt sich in der CT als kurzstreckige, asymmetrische oder zirkuläre Wandverdickung mit "
        "Lumeneinengung (im Kontrasteinlauf „Apfelbiss“-Stenose). Für das Staging perikolisches Fett (T3/T4), "
        "regionäre Lymphknoten und Lebermetastasen beurteilen; gesichert wird die Diagnose endoskopisch-bioptisch."))
T["colon_027_axial_markiert"] = dict(
    T["colon_027_axial"], titel="Sigmakarzinom – Tumor markiert",
    farbschluessel="rot = Tumor (Label 1 „colon cancer primaries“, Volumen ca. 55 ml)")

# dataset.json von Task03 nennt als Referenz nur Platzhalter „xxxx“; Herkunft laut MSD-Publikation: LiTS
URHEBER_TASK = {"Task01_BrainTumour": "BraTS 2016/2017 (https://www.med.upenn.edu/sbia/brats2017.html)",
                "Task03_Liver": "LiTS – Liver Tumor Segmentation Challenge (Bilic et al., mehrere klinische Zentren)"}

HINWEIS_TASK = {
    "Task01_BrainTumour": ("BraTS-Vorverarbeitung: Schädel digital entfernt, Sequenzen koregistriert und auf 1 mm "
                           "isotrop resampelt. Seitenangabe nicht gesichert: Die MSD-NIfTI-Dateien dieses Tasks "
                           "enthalten keine verlässliche Orientierung (Einheitsmatrix); Darstellung gemäß Datei-Header, "
                           "der Tumor liegt in der linken Bildhälfte."),
    "Task02_Heart": ("Datei ohne Orientierungsinformation (Einheitsmatrix): kranial/kaudal und ventral/dorsal anhand "
                     "der Anatomie (Aortenbogen, Wirbelsäule, Oberbauch) festgelegt, Seitenlage der Schicht nicht "
                     "bestimmbar; Schicht leicht schräg zur exakten Sagittalebene."),
    "Task03_Liver": "Originaldaten aus dem LiTS-Datensatz (dataset.json: reference „xxxx“).",
    "Task05_Prostate": ("Datensatz enthält T2 und ADC; die ADC-Karte ist für Lehrzwecke zu grob aufgelöst und wurde "
                        "nicht verwendet."),
    "Task06_Lung": "Rekonstruktionsfeld kreisförmig; Bereich außerhalb grau.",
    "Task07_Pancreas": "",
    "Task08_HepaticVessel": "Schichtdicke 7 mm.",
    "Task09_Spleen": "Schichtdicke 7,5 mm; Splenomegalie aus der Segmentierung berechnet (nicht im Datensatz befundet).",
    "Task10_Colon": "",
}


def cmd_render(ids=None):
    import numpy as np  # noqa: F401  (render_bild nutzt numpy)
    man = kt.Manifest(KEY)
    for b in BILDER:
        if ids and b["id"] not in ids:
            continue
        task, fall = b["task"], b["fall"]
        dj = dataset_json(task)
        if dj.get("licence") != "CC-BY-SA 4.0":
            raise SystemExit(f"Lizenz in {task}/dataset.json unerwartet: {dj.get('licence')}")
        p, bearb, size = render_bild(b)
        t = dict(T[b["id"]])
        farbschluessel = t.pop("farbschluessel", None)
        beschreibung = t.pop("beschreibung")
        if farbschluessel:
            beschreibung += (" In dieser Fassung ist die Original-Segmentierung des Datensatzes als Kontur mit "
                             "halbtransparenter Fläche eingezeichnet: " + farbschluessel + ".")
        bild = f"{task}/imagesTr/{fall}.nii.gz"
        url = f"{BASE}{task}.tar#{bild}"
        if farbschluessel:
            url += f" (Labels: {BASE}{task}.tar#{task}/labelsTr/{fall}.nii.gz)"
        man.add(
            quelle_key=KEY,
            staging_datei=str(p),
            **t,
            beschreibung=beschreibung,
            patient="keine Angaben im Datensatz (anonymisiert)",
            label_original=(f"dataset.json labels {json.dumps(dj.get('labels'), ensure_ascii=False)}; "
                            f"modality {json.dumps(dj.get('modality'), ensure_ascii=False)}; "
                            f"Fall {fall} (labelsTr/{fall}.nii.gz)"),
            original_id=f"{bild}, {bearb.split('; ')[1]}",
            original_url=url,
            datensatz_url="http://medicaldecathlon.com/",
            lizenz="CC BY-SA 4.0",
            lizenz_url=kt.LIZENZ_URLS["CC BY-SA 4.0"],
            urheber=(f"Medical Segmentation Decathlon (Antonelli M, Simpson AL et al.); Bilddaten: "
                     f"{URHEBER_TASK.get(task, str(dj.get('reference', '')).strip())} ({task})"),
            namensnennung=(f"Bild: Medical Segmentation Decathlon ({task}), CC BY-SA 4.0, bearbeitet"
                           + (" (Segmentierung farbig eingezeichnet)" if farbschluessel else "")),
            zitation=ZIT_MSD + ZIT_TASK.get(task, ""),
            bearbeitung=bearb + "; als 8-bit-PNG gespeichert",
            hinweise=(HINWEIS_SA + (" " + HINWEIS_TASK[task] if HINWEIS_TASK.get(task) else "")
                      + (HINWEIS_OV if farbschluessel else "")),
            geprueft=GEPRUEFT_KB if b["id"] in KONTAKTBOGEN else GEPRUEFT,
        )
        print("ok", p.name, size, flush=True)


# --------------------------------------------------------------------------- Vielfalt (Nachtrag 15.12.2026)
def _wie(kern, **neu):
    """Übernimmt Fach-/Modalitäts-/Diagnosefelder des Kernbilds desselben Tasks."""
    basis = {k: v for k, v in T[kern].items() if k in ("fachgebiet", "modalitaet", "modalitaet_kurz", "befund_kurz",
                                                       "diagnose")}
    basis.update(neu)
    return basis


T["BRATS_433_t1km_axial"] = _wie(
    "BRATS_449_t1km_axial", koerperregion="Gehirn, Höhe Temporallappen/Mittelhirn",
    titel="Hochgradiges Gliom temporal – MRT T1 mit Kontrastmittel",
    beschreibung=(
        "Axiale T1-gewichtete MRT nach Gadoliniumgabe (Datensatz: Schädel digital entfernt, koregistriert, 1 mm "
        "isotrop) auf Höhe von Temporallappen und Mittelhirn. Im Temporallappen der Hemisphäre der rechten Bildhälfte "
        "eine rundliche Raumforderung mit kräftiger, unregelmäßiger Randanreicherung und zentral hypointenser, nicht "
        "anreichernder Nekrose, umgeben von hypointensem Ödem. Mittelhirn und Gegenseite ohne Anreicherung."),
    lernhinweise=(
        "Temporale Glioblastome fallen oft durch Krampfanfälle oder Sprachstörungen (dominante Hemisphäre) auf. "
        "Hinweis: Im BraTS-Teil des MSD ist die Seitenzuordnung des Headers nicht gesichert – Seitenangaben nur als "
        "Bildhälfte verwenden."),
    vielfalt=("Weiterer BraTS-Fall: temporaler statt frontaler Tumor, tiefere Schicht; im Datensatz bildidentisch mit "
              "BRATS_145 (Duplikat), deshalb nur einmal aufgenommen."))
T["liver_72_axial"] = _wie(
    "liver_74_axial", koerperregion="Oberbauch, Leber kranial",
    titel="Lebertumor im rechten Leberlappen – CT portalvenös",
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs im Weichteilfenster, radiologische Orientierung. Im ventralen "
        "rechten Leberlappen ein rundlicher, etwa 3 cm großer hypodenser Herd mit etwas dichterem Randsaum; übriges "
        "Leberparenchym homogen. Auf dieser kranialen Schicht sind Magenfundus, Milzpol, Aorta und basale "
        "Lungenabschnitte angeschnitten."),
    lernhinweise=(
        "Hypodense Leberherde mit Randsaum sind typisch für Metastasen; die Differenzialdiagnose (Zyste, Hämangiom, "
        "HCC) gelingt über Dichte und Kontrastverhalten in mehreren Phasen."),
    vielfalt="Einzelner, mittelgroßer Herd (ca. 26 ml laut Segmentierung) – kleiner und kranialer als der Tumor von liver_74.")
T["liver_77_axial"] = _wie(
    "liver_74_axial", koerperregion="Oberbauch, Höhe Leberhilus",
    titel="Kleiner, dezenter Lebertumor nahe dem Leberhilus – CT",
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs, radiologische Orientierung. Im rechten Leberlappen nahe dem "
        "Leberhilus ein kleiner, nur gering hypodenser, unscharf begrenzter Herd von etwa 2,5 cm. Magen mit positivem "
        "oralem Kontrastmittel, Milz und Aorta regelrecht; links basal etwas Lunge angeschnitten."),
    lernhinweise=(
        "Kleine, nur leicht hypodense Herde werden im Weichteilfenster leicht übersehen – enges Fenster und "
        "Vergleich mehrerer Kontrastphasen erhöhen die Sensitivität."),
    vielfalt="Dezenter Befund (ca. 13 ml laut Segmentierung) als Suchaufgabe; markierte Fassung separat.")
T["liver_77_axial_markiert"] = dict(T["liver_77_axial"], titel="Kleiner Lebertumor nahe dem Leberhilus – Tumor markiert",
                                   farbschluessel="rot = Lebertumor (Label 2)")
T["lung_026_axial"] = _wie(
    "lung_065_axial", koerperregion="Thorax, Lungenspitzen/obere Thoraxapertur",
    titel="Lungentumor im rechten Oberlappen paramediastinal – CT",
    beschreibung=(
        "Axiale CT des oberen Thorax im Lungenfenster, radiologische Orientierung. Im rechten Oberlappen "
        "paramediastinal, der Trachea anliegend, eine solide, etwa 3 cm große Raumforderung mit lobulierter Kontur. "
        "Die übrigen Lungenabschnitte sind regelrecht belüftet; Trachea frei."),
    lernhinweise=(
        "Apikale, paramediastinale Tumoren können Trachea, V. cava superior oder den Plexus brachialis "
        "(Pancoast-Tumor) infiltrieren – Weichteilfenster und Kontrastmittel klären die Beziehung zu den Gefäßen."),
    vielfalt="Zentral-apikale Lage rechts (ca. 22 ml laut Segmentierung) – im Gegensatz zum peripheren Tumor von lung_051.")
T["lung_051_axial"] = _wie(
    "lung_065_axial", koerperregion="Thorax, Höhe Lungenhili",
    titel="Peripherer Lungentumor links an der Thoraxwand – CT",
    beschreibung=(
        "Axiale CT des Thorax im Lungenfenster auf Hilusebene, radiologische Orientierung. Links lateral in der Lunge "
        "eine solide, etwa 2,5 cm große, der Thoraxwand breitbasig anliegende Raumforderung. Hili und Mediastinum "
        "mit kontrastierten Gefäßen, übrige Lunge regelrecht belüftet."),
    lernhinweise=(
        "Bei pleuraständigen Tumoren entscheidet die Beziehung zur Brustwand (Infiltration, Rippendestruktion) "
        "über T-Stadium und Operationsverfahren."),
    vielfalt="Peripherer, pleuraständiger Tumor links (ca. 12 ml laut Segmentierung).")
T["pancreas_099_axial"] = _wie(
    "pancreas_385_axial", koerperregion="Oberbauch, Höhe Pankreas/Nieren",
    titel="Hypodenser Tumor im Pankreaskopf – CT portalvenös",
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs, radiologische Orientierung. Im Pankreaskopf ein rundlicher, "
        "scharf begrenzter, deutlich hypodenser Herd von etwa 3 cm; Pankreaskorpus und -schwanz ziehen bogenförmig "
        "nach links. Der Magen ist flüssigkeitsgefüllt; beide Nieren, Aorta und V. cava kontrastiert."),
    lernhinweise=(
        "Hypodense Pankreasläsionen: solide (z. B. duktales Adenokarzinom) von zystischen Läsionen (IPMN, seröse "
        "Zystadenome) unterscheiden; Gangerweiterung und Gefäßkontakt (A. mesenterica superior) sind entscheidend."),
    vielfalt="Pankreaskopf statt Korpus/Schwanz; gut abgrenzbarer, hypodenser Herd (ca. 13 ml laut Segmentierung).")
T["pancreas_099_axial_markiert"] = dict(T["pancreas_099_axial"], titel="Pankreaskopftumor – Pankreas und Tumor markiert",
                                       farbschluessel="gelb = Pankreas (Label 1), rot = Tumor (Label 2)")
T["pancreas_045_axial"] = _wie(
    "pancreas_385_axial", koerperregion="Oberbauch, Höhe Pankreaskorpus",
    titel="Kleiner Tumor im Pankreaskorpus – CT",
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs, radiologische Orientierung. Im Übergang von Pankreaskorpus zu "
        "-schwanz ein kleiner, rundlicher, gering hypodenser Herd von etwa 1,5–2 cm nahe den Milzgefäßen. Leber mit "
        "kontrastierten Pfortaderästen, linke Niere angeschnitten; übriges Pankreas ohne Gangerweiterung erkennbar."),
    lernhinweise=(
        "Kleine Pankreasläsionen sind im CT leicht zu übersehen; Endosonographie und MRT ergänzen die Abklärung. "
        "Gut begrenzte, kleine Herde können auch neuroendokrine Tumoren sein (typisch arteriell hyperdens)."),
    vielfalt="Kleinster Pankreastumor der Auswahl (ca. 10 ml laut Segmentierung) als Suchaufgabe; markierte Fassung separat.")
T["pancreas_045_axial_markiert"] = dict(T["pancreas_045_axial"], titel="Kleiner Pankreastumor – Pankreas und Tumor markiert",
                                       farbschluessel="gelb = Pankreas (Label 1), rot = Tumor (Label 2)")
T["hepaticvessel_049_axial"] = _wie(
    "hepaticvessel_246_axial", koerperregion="Oberbauch, Leberkuppel",
    titel="Großer Lebertumor im rechten Leberlappen – CT portalvenös",
    beschreibung=(
        "Axiale kontrastverstärkte CT auf Höhe der Leberkuppel, radiologische Orientierung. Im dorsalen rechten "
        "Leberlappen ein großer, unscharf begrenzter, inhomogen hypodenser Tumor von etwa 7 cm. Lebervenen bzw. "
        "Pfortaderäste kontrastiert; Herz, Aorta und Milz angeschnitten."),
    lernhinweise=(
        "Große, unscharf begrenzte Lebertumoren: Lagebeziehung zu Lebervenen und Pfortader bestimmt die "
        "Resektabilität (Segmentanatomie nach Couinaud)."),
    vielfalt="Großer Tumor (ca. 210 ml laut Segmentierung) mit unscharfer Begrenzung – anders als der kleine Herd von hepaticvessel_246.")
T["hepaticvessel_049_axial_markiert"] = dict(T["hepaticvessel_049_axial"], titel="Großer Lebertumor – Tumor markiert",
                                            farbschluessel="rot = Tumor (Label 2)")
T["colon_157_axial"] = _wie(
    "colon_027_axial", koerperregion="Mittelbauch",
    titel="Kolonkarzinom als Raumforderung im Mittelbauch – CT",
    beschreibung=(
        "Axiale kontrastverstärkte CT des Mittelbauchs, radiologische Orientierung. Ventral im Mittelbauch eine "
        "rundliche, inhomogene Weichteilraumforderung von etwa 5 cm (laut Segmentierung Kolonkarzinom), umgeben von "
        "Dünn- und Dickdarmschlingen. Beide Nieren mit Kontrastmittelausscheidung, Aorta und V. cava regelrecht."),
    lernhinweise=(
        "Große Kolontumoren können als Raumforderung imponieren; wichtig sind Wandbezug, Stenose mit prästenotischer "
        "Dilatation, Lymphknoten und Lebermetastasen (Staging)."),
    vielfalt="Großer, rundlicher Tumor (ca. 79 ml laut Segmentierung) – voluminösester Kolontumor der Auswahl.")
T["colon_111_axial"] = _wie(
    "colon_027_axial", koerperregion="Oberbauch, Höhe rechte Kolonflexur",
    titel="Kolonkarzinom an der rechten Flexur – CT",
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs, radiologische Orientierung. Ventral rechts im Bereich der "
        "rechten Kolonflexur eine unregelmäßige, wandständige Weichteilverdickung (Tumor) mit eingeengtem, teils "
        "lufthaltigem Lumen. Daneben eine große, flüssigkeitsgefüllte Gallenblase; beide Nieren mit "
        "Kontrastmittelausscheidung."),
    lernhinweise=(
        "Rechtsseitige Kolonkarzinome bleiben lange stumm und fallen oft durch Anämie auf. Asymmetrische, "
        "unregelmäßige Wandverdickung spricht für Tumor, glatte zirkuläre eher für Entzündung."),
    vielfalt="Tumor an der rechten Flexur (ca. 36 ml laut Segmentierung); markierte Fassung separat.")
T["colon_111_axial_markiert"] = dict(T["colon_111_axial"], titel="Kolonkarzinom an der rechten Flexur – Tumor markiert",
                                    farbschluessel="rot = Kolontumor (Label 1)")
for _id, _v in {
    "BRATS_449_t1km_axial": "Typischer Fall der Gliom-Reihe: großer frontaler Tumor mit Nekrose; Sequenzvergleich mit der FLAIR derselben Schicht.",
    "BRATS_449_flair_axial": "Gleiche Schicht wie BRATS_449_t1km_axial (Sequenzvergleich T1-KM ↔ FLAIR).",
    "BRATS_449_flair_axial_markiert": "Markierte Fassung zu BRATS_449_flair_axial.",
    "liver_74_axial": "Typischer Fall der Lebertumor-Reihe: großer Tumor (ca. 127 ml laut Segmentierung).",
    "liver_74_axial_markiert": "Markierte Fassung zu liver_74_axial.",
    "lung_065_axial": "Typischer Fall der Lungentumor-Reihe; Vergleich mit lung_026 (apikal) und lung_051 (pleuraständig).",
    "lung_065_axial_markiert": "Markierte Fassung zu lung_065_axial.",
    "pancreas_385_axial": "Typischer Fall der Pankreastumor-Reihe; weitere Fälle: Kopf (pancreas_099), kleiner Herd (pancreas_045).",
    "pancreas_385_axial_markiert": "Markierte Fassung zu pancreas_385_axial.",
    "hepaticvessel_246_axial": "Typischer Fall der Reihe Lebergefäße/-tumor; großer Tumor zum Vergleich: hepaticvessel_049.",
    "hepaticvessel_246_axial_markiert": "Markierte Fassung zu hepaticvessel_246_axial.",
    "colon_027_axial": "Typischer Fall der Kolonkarzinom-Reihe; weitere Fälle: colon_157 (groß), colon_111 (rechte Flexur).",
    "colon_027_axial_markiert": "Markierte Fassung zu colon_027_axial.",
}.items():
    T[_id]["vielfalt"] = _v


# Vielfaltsbilder: Sichtprüfung über Kontaktbögen (Nachtrag §3)
GEPRUEFT_KB = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"
KONTAKTBOGEN = set(['BRATS_433_t1km_axial', 'liver_72_axial', 'liver_77_axial', 'liver_77_axial_markiert', 'lung_026_axial', 'lung_051_axial', 'pancreas_099_axial', 'pancreas_099_axial_markiert', 'pancreas_045_axial', 'pancreas_045_axial_markiert', 'hepaticvessel_049_axial', 'hepaticvessel_049_axial_markiert', 'colon_157_axial', 'colon_111_axial', 'colon_111_axial_markiert'])


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "render":
    cmd_render(sys.argv[2:])   # optional: nur bestimmte Bild-IDs rendern
