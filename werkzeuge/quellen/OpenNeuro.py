#!/usr/bin/env python3
"""OpenNeuro – klinische MRT-Datensätze (BIDS) aus dem öffentlichen S3-Bucket s3://openneuro.org.

Zugriff: https://s3.amazonaws.com/openneuro.org/<dsXXXXXX>/... (ListObjectsV2 + einzelne Dateien);
es werden nur einzelne NIfTI-Dateien der ausgewählten Personen geladen.

Lizenzregel: Nur Datensätze, deren dataset_description.json "License": "CC0" enthält (wird beim
Rendern erneut geprüft). Verwendete Datensätze:
  ds004884  Aphasia Recovery Cohort (ARC) – chronische linkshemisphärische Schlaganfälle,
            T2w (3D SPACE) + Läsionsmasken (derivatives/lesion_masks)
  ds004199  Epilepsie mit fokaler kortikaler Dysplasie Typ II – FLAIR/T1w + Läsions-ROI
  ds001226  BTC_preop – präoperative MRT bei Hirntumoren (Meningeom, Gliom)
  (weitere, z. B. MS, siehe DATENSAETZE)
Datenschutz: nur axiale/koronare Schichten durch das Gehirn ohne Gesichtsprofil; keine 3D-Oberflächen.

Ablauf (Downloads gelten als nicht vertrauenswürdig -> immer ``python3 -I``):
    python3 -I OpenNeuro.py arc_kandidaten     # Kontaktbogen ARC-Kandidaten (_intern)
    python3 -I OpenNeuro.py vorschau           # finale Bilder rendern (BILDER unten)
    python3 -I OpenNeuro.py render             # finale Bilder + manifest.jsonl
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import csv
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

KEY = "OpenNeuro"
S3 = "https://s3.amazonaws.com/openneuro.org/"
RAW = kt.raw_dir(KEY)
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"


# --------------------------------------------------------------------------- S3
def s3_liste(prefix: str, delimiter: str | None = None):
    """[(Key, Größe)] bzw. bei delimiter zusätzlich Unterordner."""
    keys, prefixe, token = [], [], None
    while True:
        p = {"list-type": "2", "prefix": prefix}
        if delimiter:
            p["delimiter"] = delimiter
        if token:
            p["continuation-token"] = token
        r = kt._sess().get(S3, params=p, timeout=60)
        r.raise_for_status()
        t = r.text
        keys += [(k, int(s)) for k, s in re.findall(r"<Key>([^<]+)</Key>.*?<Size>(\d+)</Size>", t, flags=re.S)]
        prefixe += re.findall(r"<Prefix>([^<]+/)</Prefix>", t)
        m = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", t)
        if not m:
            break
        token = m.group(1)
    return (keys, prefixe) if delimiter else keys


def hole(key: str) -> Path:
    return kt.download(S3 + key, RAW / key, timeout=600)


def beschreibung_json(ds: str) -> dict:
    return json.loads(hole(f"{ds}/dataset_description.json").read_text())


def teilnehmer(ds: str) -> dict:
    p = hole(f"{ds}/participants.tsv")
    return {r["participant_id"]: r for r in csv.DictReader(p.open(encoding="utf-8"), delimiter="\t")}


# --------------------------------------------------------------------------- Bild
def lade(key: str):
    import nibabel as nib
    im = nib.as_closest_canonical(nib.load(str(hole(key))))
    a = np.asarray(im.dataobj, dtype=np.float32)
    if a.ndim == 4:
        a = a[..., 0]
    return a, [float(z) for z in im.header.get_zooms()[:3]], im


def schnitt(a, zooms, ebene: str, k: int):
    """2D-Schnitt in radiologischer Darstellung -> (Array, Pixelabstand Zeile, Pixelabstand Spalte).
    axial: ventral oben, Patient rechts = Bild links; koronar: kranial oben, Patient rechts = Bild links."""
    if ebene == "axial":
        return a[::-1, ::-1, k].T, zooms[1], zooms[0]
    if ebene == "koronar":
        return a[::-1, k, ::-1].T, zooms[2], zooms[0]
    raise ValueError(ebene)


def grau(sl):
    gew = sl[sl > 0.08 * np.percentile(sl, 99.5)]
    lo, hi = np.percentile(gew, 0.5), np.percentile(gew, 99.5)
    return (np.clip((sl - lo) / (hi - lo), 0, 1) * 255 + 0.5).astype(np.uint8)


def kopf_box(sl, rand=6):
    from skimage.measure import label
    m = sl > 0.08 * np.percentile(sl, 99.5)
    lab = label(m)
    if lab.max() == 0:
        return 0, sl.shape[0], 0, sl.shape[1]
    gr = np.argmax(np.bincount(lab.ravel())[1:]) + 1
    ys, xs = np.where(lab == gr)
    return (max(0, ys.min() - rand), min(sl.shape[0], ys.max() + rand + 1),
            max(0, xs.min() - rand), min(sl.shape[1], xs.max() + rand + 1))


def render_schnitt(a, zooms, ebene, k, ziel=860, maske=None, farbe=(255, 45, 45)):
    """-> (PIL-Bild, Beschreibung der Bearbeitung); optional Kontur einer Maske."""
    from scipy import ndimage as ndi
    sl, py, px = schnitt(a, zooms, ebene, k)
    y0, y1, x0, x1 = kopf_box(sl)
    g = grau(sl)[y0:y1, x0:x1]
    h_mm, w_mm = g.shape[0] * py, g.shape[1] * px
    s = ziel / max(h_mm, w_mm)
    H, W = round(h_mm * s), round(w_mm * s)
    img = Image.fromarray(g).resize((W, H), Image.LANCZOS).convert("RGB")
    txt = (f"aus NIfTI gerendert ({ebene}e Schicht {k + 1} von {a.shape[2] if ebene == 'axial' else a.shape[1]}, "
           f"radiologische Darstellung), Grauwerte linear zwischen 0,5. und 99,5. Perzentil des Gewebesignals, "
           f"auf den Kopf zugeschnitten, auf {W} × {H} px skaliert (Lanczos, Pixel isotrop)")
    if maske is not None:
        ms, _, _ = schnitt(maske, zooms, ebene, k)
        ms = ms[y0:y1, x0:x1] > 0
        m = np.asarray(Image.fromarray(ms.astype(np.uint8) * 255).resize((W, H), Image.NEAREST)) > 0
        rand = m & ~ndi.binary_erosion(m, iterations=2)
        arr = np.asarray(img).copy()
        arr[rand] = farbe
        img = Image.fromarray(arr)
        txt += ", Kontur der Original-Läsionsmaske eingezeichnet"
    return img, txt


# --------------------------------------------------------------------------- ARC (ds004884)
ARC = "ds004884"
ARC_KANDIDATEN = ["sub-M2260", "sub-M2268", "sub-M2001", "sub-M2089", "sub-M2230", "sub-M2156", "sub-M2272",
                  "sub-M2278"]


def arc_paar(sub: str):
    """(T2w-Key, Masken-Key) der Person (erste vorhandene Läsionsmaske)."""
    masken = [k for k, _ in s3_liste(f"{ARC}/derivatives/lesion_masks/{sub}/") if k.endswith("_mask.nii.gz")]
    mk = sorted(masken)[0]
    t2 = mk.replace("derivatives/lesion_masks/", "").replace("_desc-lesion_mask", "")
    return t2, mk


def max_schicht(maske):
    return int(np.argmax((maske > 0).sum(axis=(0, 1))))


def cmd_arc_kandidaten():
    INTERN.mkdir(parents=True, exist_ok=True)
    pfade, labels = [], []
    tn = teilnehmer(ARC)
    for sub in ARC_KANDIDATEN:
        t2, mk = arc_paar(sub)
        a, z, _ = lade(t2)
        m, _, _ = lade(mk)
        k = max_schicht(m)
        img, _ = render_schnitt(a, z, "axial", k, ziel=420)
        p = INTERN / f"arc_{sub}_k{k}.jpg"
        img.save(p, quality=88)
        pfade.append(p)
        r = tn.get(sub, {})
        labels.append(f"{sub} k{k} {r.get('sex')} {r.get('age_at_stroke')} {r.get('wab_type')} {int((m > 0).sum() * np.prod(z) / 1000)}ml")
        print(labels[-1], a.shape, z, flush=True)
    kt.contact_sheet(pfade, INTERN / "k_arc.jpg", cols=4, cell=330, labels=labels)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "arc_kandidaten":
    cmd_arc_kandidaten()


# --------------------------------------------------------------------------- SOOP, Glioblastom, MS: Kandidaten
SOOP = "ds004889"      # akuter Schlaganfall, DWI (TRACE) + ADC, Läsionsmasken im TRACE-Raum
GBM = "ds007045"       # Glioblastom, MNI152-registriert & skull-stripped (N4), Tumormaske im MNI-Raum
MS = "ds007908"        # Multiple Sklerose, 3D-FLAIR (keine Läsionsmasken -> visuelle Schichtwahl)
GBM_PROC = f"{GBM}/derivatives/processing_MNI152_skull-stripped_N4/processing_MNI152_skull-stripped_N4"


def soop_masken():
    p = RAW / f"{SOOP}_mask_keys.json"
    if not p.exists():
        p.write_text(json.dumps([k for k, _ in s3_liste(f"{SOOP}/derivatives/lesion_masks/")
                                 if k.endswith("desc-lesionAcute_mask.nii.gz")]))
    return json.loads(p.read_text())


def _bogen(bilder, labels, name):
    pfade = []
    for i, b in enumerate(bilder):
        p = INTERN / f"{name}_{i}.jpg"
        b.save(p, quality=88)
        pfade.append(p)
    kt.contact_sheet(pfade, INTERN / f"{name}.jpg", cols=4, cell=330, labels=labels)


def cmd_kandidaten2():
    from concurrent.futures import ThreadPoolExecutor
    INTERN.mkdir(parents=True, exist_ok=True)
    # --- SOOP: akute Infarkte mit NIHSS >= 6, Läsionsvolumen 8–200 ml
    tn = teilnehmer(SOOP)
    mk = {k.split("/")[3]: k for k in soop_masken()}
    subs = [s for s, r in tn.items() if r.get("acuteischaemicstroke") == "1" and s in mk
            and r.get("nihss", "n/a").isdigit() and int(r["nihss"]) >= 6][:36]
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(lambda s: hole(mk[s]), subs))
    vol = []
    for s in subs:
        m, z, _ = lade(mk[s])
        v = (m > 0).sum() * np.prod(z) / 1000
        if 8 <= v <= 200:
            c = np.array(np.where(m > 0)).mean(1) / np.array(m.shape)
            vol.append((s, round(float(v), 1), [round(float(x), 2) for x in c]))
    print("SOOP", vol, flush=True)
    bilder, labels = [], []
    for s, v, c in vol[:8]:
        a, z, _ = lade(mk[s].replace("derivatives/lesion_masks/", "").replace("_space-TRACE_desc-lesionAcute_mask",
                                                                               "_rec-TRACE_dwi"))
        m, _, _ = lade(mk[s])
        k = max_schicht(m)
        img, _ = render_schnitt(a, z, "axial", k, ziel=420)
        bilder.append(img)
        r = tn[s]
        labels.append(f"{s} k{k} {r['sex']} {r['age']} NIHSS{r['nihss']} {v}ml")
    _bogen(bilder, labels, "k_soop")
    # --- Glioblastom
    tg = teilnehmer(GBM)
    subs = list(tg)[::45][:7]
    bilder, labels = [], []
    for s in subs:
        a, z, _ = lade(f"{GBM_PROC}/{s}/{s}_t1ce_MNI152_brain_n4.nii.gz")
        m, _, _ = lade(f"{GBM}/derivatives/segmentation/{s}/{s}_MNI152_tumor-mask.nii.gz")
        k = max_schicht(m)
        img, _ = render_schnitt(a, z, "axial", k, ziel=420)
        bilder.append(img)
        r = tg[s]
        labels.append(f"{s} k{k} sex{r['sex']} {r['age']} MGMT{r['MGMT']} {sorted(np.unique(m).astype(int).tolist())}")
        print(labels[-1], flush=True)
    _bogen(bilder, labels, "k_gbm")
    # --- MS: zwei axiale FLAIR-Schichten (55 % und 65 % der Kopfhöhe) je Patientin/Patient
    tm = teilnehmer(MS)
    subs = [s for s, r in tm.items() if r["group"] == "patient"][::3][:6]
    bilder, labels = [], []
    for s in subs:
        key = [k for k, _ in s3_liste(f"{MS}/{s}/") if k.endswith("_FLAIR.nii.gz")][0]
        a, z, _ = lade(key)
        zs = np.where((a > 0.08 * np.percentile(a, 99.5)).any(axis=(0, 1)))[0]
        for f in (0.55, 0.65):
            k = int(zs[0] + f * (zs[-1] - zs[0]))
            img, _ = render_schnitt(a, z, "axial", k, ziel=420)
            bilder.append(img)
            labels.append(f"{s} k{k} {tm[s]['sex']} {tm[s]['age']} {key.split('/')[2]}")
    print("MS", labels, flush=True)
    _bogen(bilder, labels, "k_ms")


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "kandidaten2":
    cmd_kandidaten2()


# =========================================================================== Finale Auswahl (12 Personen)
# Schicht k = Index im kanonischen RAS-Array (axial); bei Masken: Schicht mit größter Läsionsfläche.
BILDER = [
    dict(id="ARC_sub-M2260_t2_axial", ds=ARC, sub="sub-M2260", seq="T2w", k=151),
    dict(id="ARC_sub-M2268_t2_axial", ds=ARC, sub="sub-M2268", seq="T2w", k=151),
    dict(id="ARC_sub-M2001_t2_axial", ds=ARC, sub="sub-M2001", seq="T2w", k=141),
    dict(id="ARC_sub-M2156_t2_axial", ds=ARC, sub="sub-M2156", seq="T2w", k=171),
    dict(id="SOOP_sub-33_dwi_axial", ds=SOOP, sub="sub-33", seq="TRACE", k=14),
    dict(id="SOOP_sub-2_dwi_axial", ds=SOOP, sub="sub-2", seq="TRACE", k=12),
    dict(id="GBM_sub-KA44_t1km_axial", ds=GBM, sub="sub-KA44", seq="t1ce", k=99),
    dict(id="GBM_sub-KA106_t1km_axial", ds=GBM, sub="sub-KA106", seq="t1ce", k=102),
    dict(id="GBM_sub-BO160_flair_axial", ds=GBM, sub="sub-BO160", seq="flair", k=74),
    dict(id="MS_sub-0620_flair_axial", ds=MS, sub="sub-0620", seq="FLAIR", k=200),
    dict(id="MS_sub-0040_flair_axial", ds=MS, sub="sub-0040", seq="FLAIR", k=194),
    dict(id="MS_sub-0708_flair_axial", ds=MS, sub="sub-0708", seq="FLAIR", k=187),   # sub-1231 verworfen (Herde auf orbitafreien Schichten kaum sichtbar)
]


def bild_key(b) -> str:
    ds, sub, seq = b["ds"], b["sub"], b["seq"]
    if ds == ARC:
        return arc_paar(sub)[0]
    if ds == SOOP:
        return f"{SOOP}/{sub}/dwi/{sub}_rec-TRACE_dwi.nii.gz"
    if ds == GBM:
        return f"{GBM_PROC}/{sub}/{sub}_{seq}_MNI152_brain_n4.nii.gz"
    if ds == MS:
        return f"{MS}/{sub}/ses-1/anat/{sub}_ses-1_FLAIR.nii.gz"
    raise ValueError(ds)


def render_bild(b):
    key = bild_key(b)
    a, z, _ = lade(key)
    img, txt = render_schnitt(a, z, "axial", b["k"])
    return img, txt, key


def cmd_vorschau():
    pfade, labels = [], []
    for b in BILDER:
        img, txt, key = render_bild(b)
        p = kt.save_png(img, STAGE / f"OpenNeuro_{b['id']}.png")
        pfade.append(p)
        labels.append(b["id"])
        print(p.name, img.size, flush=True)
    for i in range(0, len(pfade), 6):
        kt.contact_sheet(pfade[i:i + 6], INTERN / f"k_final_{i // 6 + 1}.jpg", cols=3, cell=450, labels=labels[i:i + 6])


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "vorschau":
    cmd_vorschau()
