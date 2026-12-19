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
    # utf-8-sig: participants.tsv von ds004199 beginnt mit einem BOM (19.12.2026)
    return {r["participant_id"]: r for r in csv.DictReader(p.open(encoding="utf-8-sig"), delimiter="\t")}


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


# =========================================================================== Manifest
GEPRUEFT = ("Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung, Kontaktbogen in nahezu Originalauflösung), "
            "ärztliche Freigabe empfohlen")
NAME = {ARC: "Aphasia Recovery Cohort (ARC)", SOOP: "Stroke Outcome Optimization Project (SOOP)",
        GBM: "Multi-Institutional Glioblastoma MRI Dataset", MS: "MS cognitive impairment imaging dataset"}
FACH = {ARC: "Radiologie; Neuroradiologie; Neurologie", SOOP: "Radiologie; Neuroradiologie; Neurologie; Notfallmedizin",
        GBM: "Radiologie; Neuroradiologie; Neurochirurgie; Onkologie", MS: "Neurologie; Neuroradiologie; Radiologie"}
HINW = {
    ARC: ("Läsionsmaske des Datensatzes (manuell, auf T2w) nur zur Schichtwahl genutzt (Schicht mit größter "
          "Läsionsfläche); Bild ohne Markierung. Anatomische Daten im Datensatz gesichtsbereinigt (Defacing); Schicht "
          "oberhalb der Orbitae ohne Gesichtsprofil."),
    SOOP: ("Akute Läsionsmaske des Datensatzes nur zur Schichtwahl genutzt; Bild ohne Markierung. Schichtdicke 5 mm, "
           "geringe Ortsauflösung typisch für DWI; Schicht ohne Gesichtsprofil."),
    GBM: ("Bild aus der vorverarbeiteten Ableitung des Datensatzes (MNI152-registriert, Schädel entfernt, "
          "N4-Bias-korrigiert): Hirnform an den Atlas angeglichen, Kalotte und Gesicht nicht enthalten. Tumormaske "
          "(MNI-Raum) nur zur Schichtwahl genutzt."),
    MS: ("Keine Läsionsmasken im Datensatz; Herde durch KI-Sichtung identifiziert. Schicht oberhalb der Orbitae ohne "
         "Gesichtsprofil (Daten im Datensatz gesichtsbereinigt)."),
}
T = {}
T["ARC_sub-M2260_t2_axial"] = dict(
    befund_kurz="Hirninfarkt-chronisch-links-frontoparietal", koerperregion="Gehirn, Höhe der Seitenventrikel",
    titel="Chronischer Mediainfarkt links frontoparietal – MRT T2",
    diagnose="Chronischer ischämischer Infarkt der linken Hemisphäre (Mediastromgebiet) mit Broca-Aphasie",
    beschreibung=(
        "Axiale T2-gewichtete MRT (3D-TSE, axial rekonstruiert) auf Höhe der Seitenventrikelkörper, radiologische "
        "Darstellung (Patient rechts = Bild links). In der linken Hemisphäre frontoparietal an der lateralen "
        "Konvexität ein ausgedehnter, liquorisointens heller Gewebedefekt (Enzephalomalazie) von Rinde und "
        "subkortikalem Marklager mit erweiterten Sulci und gliotischen Randsäumen. Der linke Seitenventrikel ist "
        "geringfügig weiter als der rechte (Ex-vacuo-Effekt). Rechte Hemisphäre unauffällig."),
    lernhinweise=(
        "Chronische Infarkte zeigen in T2 liquorähnliches Signal mit Volumenminderung und Ex-vacuo-Erweiterung "
        "benachbarter Liquorräume – im Gegensatz zum akuten Infarkt ohne Raumforderung. Läsionen der linken "
        "perisylvischen Region erklären die Broca-Aphasie (nicht-flüssige Sprachproduktion)."),
    vielfalt=("Mann, 46 Jahre bei Schlaganfall, Broca-Aphasie (WAB-AQ 40,1); großer frontoparietaler Defekt an der "
              "Konvexität (ca. 260 ml laut Maske) – Gegenstück zu den kleineren bzw. weiter dorsal gelegenen "
              "ARC-Infarkten."))
T["ARC_sub-M2268_t2_axial"] = dict(
    befund_kurz="Hirninfarkt-chronisch-links-Haemosiderin", koerperregion="Gehirn, Höhe der Seitenventrikel",
    titel="Chronischer Infarkt links frontoinsulär mit Hämosiderin – MRT T2",
    diagnose="Chronischer ischämischer Infarkt links frontal/insulär (Mediastromgebiet) mit Broca-Aphasie",
    beschreibung=(
        "Axiale T2-gewichtete MRT auf Höhe der Seitenventrikelkörper, radiologische Darstellung. Links frontal und "
        "insulär ein großer, überwiegend liquorisointenser Defekt mit erweiterten Sulci; entlang der Defektränder "
        "streifige, sehr dunkle (hypointense) Signalanteile, vereinbar mit Hämosiderinablagerungen nach "
        "hämorrhagischer Transformation. Der linke Seitenventrikel ist durch Volumenverlust erweitert. Rechts "
        "unauffällige Hemisphäre mit regelrechter Rinden-Mark-Differenzierung."),
    lernhinweise=(
        "Dunkle T2-Säume in einem alten Infarkt sprechen für Hämosiderin nach Einblutung; am empfindlichsten sind "
        "T2*- bzw. SWI-Sequenzen. Für die Sekundärprophylaxe (z. B. Antikoagulation) ist eine frühere Einblutung "
        "relevant."),
    vielfalt=("Mann, 67 Jahre bei Schlaganfall, Broca-Aphasie (WAB-AQ 31,5); im Unterschied zu den anderen "
              "ARC-Bildern mit Hämosiderin-Säumen."))
T["ARC_sub-M2001_t2_axial"] = dict(
    befund_kurz="Hirninfarkt-chronisch-links-temporoparietal", koerperregion="Gehirn, Höhe der Seitenventrikel",
    titel="Chronischer Infarkt links temporoparietal mit Ventrikelerweiterung – MRT T2",
    diagnose="Chronischer ischämischer Infarkt links temporoparietal (hinteres Mediastromgebiet) mit amnestischer Aphasie",
    beschreibung=(
        "Axiale T2-gewichtete MRT auf Höhe der Seitenventrikel, radiologische Darstellung. Links temporoparietal ein "
        "großer, homogen liquorisointenser zystischer Defekt (Enzephalomalazie), der bis an die Kalotte reicht. Der "
        "linke Seitenventrikel ist deutlich weiter als der rechte (Ex-vacuo-Erweiterung) und zum Defekt hin "
        "verzogen. Die rechte Hemisphäre zeigt eine regelrechte Rinden-Mark-Differenzierung."),
    lernhinweise=(
        "Die Ex-vacuo-Erweiterung zieht den Ventrikel zur Läsion hin – anders als ein Tumor oder ein akuter Infarkt, "
        "die ihn verdrängen. Läsionen des hinteren linken Mediastromgebiets führen häufig zu flüssigen Aphasien mit "
        "Wortfindungsstörungen."),
    vielfalt=("Frau, 38 Jahre bei Schlaganfall, amnestische Aphasie (WAB-AQ 87,1); weiter dorsal gelegener "
              "temporoparietaler Defekt mit ausgeprägter Ex-vacuo-Erweiterung."))
T["ARC_sub-M2156_t2_axial"] = dict(
    befund_kurz="Hirninfarkt-chronisch-links-parietal", koerperregion="Gehirn, hochparietale Schicht (Centrum semiovale)",
    titel="Chronischer Infarkt links parietal – MRT T2",
    diagnose="Chronischer ischämischer Infarkt links parietal (laut Datensatz ohne Aphasie im Test)",
    beschreibung=(
        "Axiale T2-gewichtete MRT einer hochparietalen Schicht oberhalb der Seitenventrikel, radiologische "
        "Darstellung. Links parietal ein umschriebener, keilförmig bis zur Rinde reichender, liquorisointenser "
        "Defekt von Rinde und subkortikalem Marklager mit glatter Begrenzung. Das übrige Marklager beider "
        "Hemisphären ist unauffällig; Bild leicht unscharf (Bewegung bzw. Rekonstruktion)."),
    lernhinweise=(
        "Kortikale Keilinfarkte entsprechen meist einem embolischen Astverschluss. Bei jungen Schlaganfallpatientinnen "
        "an seltene Ursachen denken (z. B. Dissektion, offenes Foramen ovale, Gerinnungsstörung)."),
    vielfalt=("Frau, 31 Jahre bei Schlaganfall, ohne Aphasie im WAB (AQ 96,7); kleiner, hochparietaler kortikaler Defekt "
              "– jüngste Person der ARC-Auswahl."))
T["SOOP_sub-33_dwi_axial"] = dict(
    befund_kurz="Hirninfarkt-akut-rechts-Media-DWI", koerperregion="Gehirn, Höhe Basalganglien/Inselrinde",
    titel="Akuter Mediainfarkt rechts – MRT Diffusionswichtung (DWI)",
    diagnose="Akuter ischämischer Schlaganfall im rechten Mediastromgebiet (Ätiologie laut Datensatz kryptogen)",
    beschreibung=(
        "Axiale diffusionsgewichtete MRT (Trace-Bild, b = 1000 s/mm²) auf Höhe der Basalganglien, radiologische "
        "Darstellung. Rechts insulär, im frontalen Operkulum und im angrenzenden Marklager eine ausgedehnte, "
        "gyriform-kortikale und subkortikale Hyperintensität (Diffusionsrestriktion) im Mediastromgebiet. Linke "
        "Hemisphäre und Seitenventrikel unauffällig, keine wesentliche Mittellinienverlagerung. Typische DWI-Auflösung "
        "(5-mm-Schichten)."),
    lernhinweise=(
        "Die DWI zeigt einen Infarkt schon Minuten nach Beginn; zur Bestätigung gehört eine erniedrigte ADC "
        "(Abgrenzung vom T2-Durchscheineffekt). Inselrinde und Operkulum sind früh betroffene Areale bei "
        "Media-Verschluss („insular ribbon sign“ im CT)."),
    vielfalt=("Mann, 41 Jahre, NIHSS 14, laut Datensatz kryptogener Schlaganfall; akuter Infarkt (DWI) rechts – "
              "Gegenstück zu den chronischen linksseitigen ARC-Infarkten (T2)."))
T["SOOP_sub-2_dwi_axial"] = dict(
    befund_kurz="Hirninfarkte-akut-embolisch-posterior-DWI", koerperregion="Gehirn, Höhe der Seitenventrikel (okzipital)",
    titel="Akute embolische Infarkte okzipital beidseits – MRT Diffusionswichtung (DWI)",
    diagnose=("Akute ischämische Infarkte in mehreren Gefäßterritorien (rechts parietookzipital, links okzipital), "
              "Ätiologie laut Datensatz kardioembolisch"),
    beschreibung=(
        "Axiale diffusionsgewichtete MRT (Trace-Bild, b = 1000 s/mm²), radiologische Darstellung. Rechts "
        "parietookzipital eine große, kortikal betonte Diffusionsrestriktion, zusätzlich links am Okzipitalpol ein "
        "kleinerer hyperintenser Herd. Die Seitenventrikel und die äußeren Liquorräume sind altersentsprechend "
        "erweitert (Hirnvolumenminderung). Frontale Hirnanteile ohne frische Läsion."),
    lernhinweise=(
        "Gleichzeitige Infarkte in mehreren Gefäßterritorien (hier beide Hemisphären) sprechen für eine "
        "kardiale Embolie, z. B. bei Vorhofflimmern – Diagnostik mit Langzeit-EKG und Echokardiographie. Okzipitale "
        "Infarkte verursachen Gesichtsfeldausfälle (homonyme Hemianopsie)."),
    vielfalt=("Mann, 78 Jahre, NIHSS 17, kardioembolische Ätiologie laut Datensatz; posteriore, beidseitige Infarkte "
              "statt eines einzelnen Mediainfarkts."))
T["GBM_sub-KA44_t1km_axial"] = dict(
    befund_kurz="Glioblastom-rechts-frontoparietal", koerperregion="Gehirn, Höhe Centrum semiovale",
    titel="Glioblastom rechts frontoparietal mit Ringanreicherung – MRT T1 mit Kontrastmittel",
    diagnose="Glioblastom (laut Datensatz), rechts frontoparietal",
    beschreibung=(
        "Axiale T1-gewichtete MRT nach Kontrastmittelgabe aus der vorverarbeiteten Ableitung (Atlas-registriert, "
        "Schädel entfernt), radiologische Darstellung. Rechts frontoparietal an der lateralen Konvexität eine "
        "ovale Raumforderung mit kräftiger, unregelmäßig dicker, girlandenförmiger Randanreicherung um ein zentral "
        "nicht anreicherndes, nekrotisches Areal. Umgebend hypointenses perifokales Ödem im Marklager. Linke "
        "Hemisphäre unauffällig; kortikale Gefäße und Falx als feine helle Linien."),
    lernhinweise=(
        "Unregelmäßig dicke Ringanreicherung mit zentraler Nekrose ist typisch für das Glioblastom; "
        "Differenzialdiagnosen sind Metastase (oft mehrere, glattere Ringe), Abszess (Diffusionsrestriktion im "
        "Zentrum) und Lymphom."),
    vielfalt=("Frau, 71 Jahre, MGMT unmethyliert (laut Datensatz); einzelner, peripher gelegener Ringtumor rechts – "
              "Gegenstück zu den linksseitigen Tumoren."))
T["GBM_sub-KA106_t1km_axial"] = dict(
    befund_kurz="Glioblastom-links-frontal-multilobuliert", koerperregion="Gehirn, Höhe Seitenventrikel",
    titel="Multilobuliertes Glioblastom links frontal – MRT T1 mit Kontrastmittel",
    diagnose="Glioblastom (laut Datensatz), links frontal",
    beschreibung=(
        "Axiale T1-gewichtete MRT nach Kontrastmittelgabe (Atlas-registriert, Schädel entfernt), radiologische "
        "Darstellung. Links frontal eine multilobulierte Raumforderung aus mehreren aneinanderliegenden, "
        "ringförmig anreichernden Anteilen mit zentralen Nekrosen sowie einem nodulären Anreicherungsherd nach "
        "medial zum Vorderhorn hin. Ausgedehntes hypointenses Umgebungsödem, Kompression des linken Vorderhorns und "
        "leichte Verlagerung der Mittellinie nach rechts."),
    lernhinweise=(
        "Ausdehnung nach medial Richtung Balken bzw. Ventrikel ist für die Operabilität entscheidend "
        "(„Schmetterlingsgliom“ bei Balkenbefall). Die MGMT-Promotormethylierung ist prognostisch günstig und sagt "
        "ein besseres Ansprechen auf Temozolomid voraus."),
    vielfalt=("Mann, 73 Jahre, MGMT methyliert (laut Datensatz); multilobulierter Tumor mit mehreren Ringen und "
              "Raumforderungseffekt – im Gegensatz zum solitären Ringtumor von sub-KA44."))
T["GBM_sub-BO160_flair_axial"] = dict(
    befund_kurz="Glioblastom-links-temporookzipital-FLAIR", koerperregion="Gehirn, Höhe Basalganglien/Thalamus",
    titel="Glioblastom links temporookzipital mit Ödem – MRT FLAIR",
    diagnose="Glioblastom (laut Datensatz), links temporookzipital",
    beschreibung=(
        "Axiale FLAIR-Aufnahme (Atlas-registriert, Schädel entfernt) auf Höhe von Basalganglien und Thalamus, "
        "radiologische Darstellung. Links temporookzipital eine rundliche Raumforderung mit inhomogenem, zentral "
        "gemischtem Signal, umgeben von einer ausgedehnten FLAIR-Hyperintensität des temporalen und okzipitalen "
        "Marklagers bis zur Inselregion (Ödem bzw. infiltrierender Tumor). Das linke Hinterhorn ist komprimiert, die "
        "rechte Hemisphäre ist unauffällig."),
    lernhinweise=(
        "FLAIR zeigt Ödem und nicht anreichernde Tumorinfiltration jenseits der Kontrastmittelanreicherung – "
        "wichtig für die Bestrahlungsplanung und die Verlaufsbeurteilung (RANO-Kriterien). Die Anreicherung selbst "
        "ist nur in T1 mit Kontrastmittel beurteilbar."),
    vielfalt=("Mann, 62 Jahre, MGMT methyliert, 1,5-Tesla-Gerät (laut Datensatz); FLAIR statt T1-KM – zeigt das "
              "Ödem; Tumor posterior temporookzipital."))
T["MS_sub-0620_flair_axial"] = dict(
    befund_kurz="Multiple-Sklerose-Marklagerherde", koerperregion="Gehirn, Höhe Centrum semiovale",
    titel="Multiple Sklerose mit Marklagerherden – MRT FLAIR",
    diagnose="Multiple Sklerose (Patientengruppe des Datensatzes)",
    beschreibung=(
        "Axiale 3D-FLAIR-Aufnahme (fettgesättigt, axial rekonstruiert) auf Höhe des Centrum semiovale knapp oberhalb "
        "der Seitenventrikel, radiologische Darstellung. Im tiefen und periventrikulären Marklager beider "
        "Hemisphären mehrere ovale bis streifige, scharf begrenzte Hyperintensitäten, rechts betont und teils "
        "senkrecht zur Ventrikelwand ausgerichtet; links frontal zusätzlich ein kleiner rindennaher Herd. Rinde und "
        "Liquorräume unauffällig."),
    lernhinweise=(
        "Ovale, senkrecht zu den Ventrikeln stehende Herde („Dawson-Finger“) sind typisch für MS. Für die räumliche "
        "Dissemination (McDonald-Kriterien) zählen periventrikuläre, juxtakortikale/kortikale, infratentorielle und "
        "spinale Läsionen."),
    vielfalt="Frau, 48 Jahre; mehrere deutliche Marklagerherde auf Höhe des Centrum semiovale (ausgeprägtestes MS-Bild der Auswahl).")
T["MS_sub-0040_flair_axial"] = dict(
    befund_kurz="Multiple-Sklerose-periventrikulaere-Herde", koerperregion="Gehirn, Höhe der Seitenventrikelkörper",
    titel="Multiple Sklerose mit periventrikulären Herden – MRT FLAIR",
    diagnose="Multiple Sklerose (Patientengruppe des Datensatzes)",
    beschreibung=(
        "Axiale 3D-FLAIR-Aufnahme auf Höhe der Seitenventrikelkörper, radiologische Darstellung. Unmittelbar "
        "periventrikulär entlang des rechten Seitenventrikels ein streifiger hyperintenser Herd, lateral des linken "
        "Seitenventrikels ein ovaler hyperintenser Herd sowie einzelne kleine punktförmige Herde im tiefen "
        "Marklager. Ventrikel normal weit, Rinde unauffällig."),
    lernhinweise=(
        "Periventrikuläre Herde, die direkt an die Ventrikelwand grenzen, sind ein Kernkriterium der MS. "
        "Differenzialdiagnostisch sind vaskuläre Marklagerläsionen (eher subkortikal, nicht ventrikelständig) "
        "abzugrenzen."),
    vielfalt="Frau, 58 Jahre; wenige, typisch ventrikelständige Herde auf Höhe der Seitenventrikelkörper.")
T["MS_sub-0708_flair_axial"] = dict(
    befund_kurz="Multiple-Sklerose-dezente-Herde", koerperregion="Gehirn, Höhe Vorderhörner und Hinterhörner",
    titel="Multiple Sklerose mit dezenten periventrikulären Veränderungen – MRT FLAIR",
    diagnose="Multiple Sklerose (Patientengruppe des Datensatzes)",
    beschreibung=(
        "Axiale 3D-FLAIR-Aufnahme auf Höhe der Vorder- und Hinterhörner, radiologische Darstellung. Saumartige "
        "periventrikuläre Hyperintensitäten an beiden Hinterhörnern und diskret an den Vorderhörnern; links "
        "parietookzipital nahe dem Hinterhorn ein kleiner rundlicher Herd mit hellem Randsaum. Übriges Marklager "
        "und Rinde ohne sichere weitere Läsion; die Befunde sind insgesamt dezent."),
    lernhinweise=(
        "Feine periventrikuläre Säume („caps“) kommen auch altersbedingt vor; MS-typisch sind ovale, scharf "
        "begrenzte Herde. Leichte Befunde immer im Gesamtbild (Klinik, Liquor, weitere Läsionen, Verlauf) "
        "bewerten."),
    vielfalt="Frau, 39 Jahre; dezente Läsionslast – Gegenpol zu den deutlicheren Herden von sub-0620 und sub-0040.",
    hinweis_extra="Herde dezent; Zuordnung durch KI-Sichtung – ärztliche Prüfung besonders empfohlen.")

MODAL = {
    ARC: "MRT Kopf axial, T2-gewichtet (3D-TSE/SPACE, 1 mm isotrop, axial rekonstruiert), {B} T",
    SOOP: "MRT Kopf axial, diffusionsgewichtet (DWI, Trace-Bild b = 1000 s/mm², Schichtdicke 5 mm), {B} T",
    GBM: "MRT Kopf axial, {S} (MNI152-registriert, Schädel entfernt, N4-korrigiert), {B} T",
    MS: "MRT Kopf axial, 3D-FLAIR (SPACE, fettgesättigt, 0,8 mm, axial rekonstruiert), {B} T",
}


def sidecar_key(b, key):
    if b["ds"] == GBM:
        return f"{GBM}/{b['sub']}/anat/{b['sub']}_" + ("run-02_T1w.json" if b["seq"] == "t1ce" else "FLAIR.json")
    return key.replace(".nii.gz", ".json")


def cmd_render():
    man = kt.Manifest(KEY)
    for b in BILDER:
        ds = b["ds"]
        dd = beschreibung_json(ds)
        if str(dd.get("License", "")).strip().upper() != "CC0":
            raise SystemExit(f"{ds}: Lizenz nicht CC0: {dd.get('License')}")
        img, txt, key = render_bild(b)
        p = kt.save_png(img, STAGE / f"OpenNeuro_{b['id']}.png")
        sc = json.loads(hole(sidecar_key(b, key)).read_text())
        tn = teilnehmer(ds).get(b["sub"], {})
        t = dict(T[b["id"]])
        extra = t.pop("hinweis_extra", "")
        feld = str(sc.get("MagneticFieldStrength", "?")).replace(".", ",")
        seqname = "T1-gewichtet nach Kontrastmittel (T1-KM)" if b["seq"] == "t1ce" else "FLAIR"
        autoren = dd.get("Authors") or []
        aut = ", ".join(autoren[:3]) + (" et al." if len(autoren) > 3 else "")
        doi = str(dd.get("DatasetDOI", "")).replace("doi:", "").strip()
        if ds == ARC:
            pat = f"{ {'M': 'männlich', 'F': 'weiblich'}[tn['sex']] }, {tn['age_at_stroke']} Jahre beim Schlaganfall".replace("{ ", "").replace(" }", "")
            lab = (f"participants.tsv: sex {tn['sex']}, age_at_stroke {tn['age_at_stroke']}, wab_type {tn['wab_type']}, "
                   f"wab_aq {tn['wab_aq']}; Läsionsmaske {arc_paar(b['sub'])[1].split('/')[-1]}")
        elif ds == SOOP:
            pat = f"{'männlich' if tn['sex'] == 'M' else 'weiblich'}, {tn['age']} Jahre"
            lab = (f"participants.tsv: acuteischaemicstroke {tn['acuteischaemicstroke']}, nihss {tn['nihss']}, "
                   f"etiology „{tn['etiology']}“; Maske {b['sub']}_space-TRACE_desc-lesionAcute_mask.nii.gz")
        elif ds == GBM:
            pat = f"{'männlich' if tn['sex'] == '1' else 'weiblich'}, {tn['age']} Jahre"
            lab = (f"Glioblastom-Kollektion; participants.tsv: sex {tn['sex']} (1 = male, 0 = female), age {tn['age']}, "
                   f"MGMT {tn['MGMT']} (1 = methyliert), field_strength {tn.get('field_strength')}; "
                   f"Tumormaske {b['sub']}_MNI152_tumor-mask.nii.gz")
        else:
            pat = f"{'männlich' if tn['sex'] == 'M' else 'weiblich'}, {tn['age']} Jahre"
            lab = f"participants.tsv: group {tn['group']} (Multiple Sklerose), age {tn['age']}, sex {tn['sex']}"
        man.add(
            quelle_key=KEY, staging_datei=str(p), fachgebiet=FACH[ds],
            modalitaet=MODAL[ds].format(B=feld, S=seqname), modalitaet_kurz="MRT-Kopf", **t,
            patient=pat, label_original=lab,
            original_id=f"{key} ({txt.split('(')[1].split(',')[0]})",
            original_url=S3 + key, datensatz_url=f"https://doi.org/{doi}" if doi else f"https://openneuro.org/datasets/{ds}",
            lizenz="CC0 1.0", lizenz_url=kt.LIZENZ_URLS["CC0 1.0"],
            urheber=f"{aut} ({dd.get('Name', NAME[ds])}, OpenNeuro {ds})",
            namensnennung=f"Bild: {NAME[ds]}, OpenNeuro {ds} ({aut}), CC0 1.0, bearbeitet",
            zitation=(f"{aut.rstrip('.')}. {dd.get('Name')}. OpenNeuro [Datensatz] {ds}. doi:{doi}"
                      + (f". – {str(dd.get('HowToAcknowledge')).strip()}" if dd.get("HowToAcknowledge") else "")),
            bearbeitung=txt + "; als 8-bit-PNG gespeichert",
            hinweise=("CC0 1.0 (gemeinfrei; Quellenangabe empfohlen). " + HINW[ds] + (" " + extra if extra else "")),
            geprueft=GEPRUEFT,
        )
        print("ok", p.name, img.size, flush=True)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "render":
    cmd_render()


# =========================================================================== VIELFALT 19.12.2026
# Sechs weitere Bilder aus drei CC0-Datensätzen (Lizenz je Datensatz aus dataset_description.json geprüft, beim
# Rendern erneut): ds004199 fokale kortikale Dysplasie Typ II (FLAIR + ROI), ds005096 Royal Brisbane TOF-MRA
# (Aneurysmen mit klinischer Annotation in der XLSX-Tabelle, Slicer-Segmentierung als NRRD), ds003949 Lausanne
# TOF-MRA (Aneurysma-Masken in derivatives/manual_masks). ds005602 (IDEAS) bewusst nicht verwendet: auf OpenNeuro
# nur Roh-T1/FLAIR ohne Diagnosen/Masken (diese laut README nur über Figshare-Privatlinks).
# Auswahl FCD: Erwachsene (Altersklasse >= 21 Jahre), MRT-Verdacht, histologisch gesichert, große ROI auf Schichten
# weit oberhalb der Orbitae; Sichtung von 4 Kandidaten (staging/OpenNeuro/_intern/fcd_1912/).
# Aneurysmen: axiale Dünnschicht-MIP (16 mm) auf Höhe des Aneurysmas, zentraler Ausschnitt um die Mittellinie
# (ohne Kopfhaut, Orbitae und Gesicht); Kandidaten in staging/OpenNeuro/_intern/aneurysma_1912/ (verworfen u. a.
# ds005096 sub-040 – Lage der NRRD-Segmentierung um ca. 10 mm verschoben, ds003949 sub-081 – Aneurysma unauffällig).
# Aufruf: python3 -I OpenNeuro.py vorschau_1912 | render_1912
FCD = "ds004199"
LAUS = "ds003949"
BRIS = "ds005096"
BRIS_XLSX = f"{BRIS}/Clinical Annotations_MR Specifications_Demographics_Image Quality Analysis.xlsx"
NAME.update({FCD: "Open presurgery MRI dataset of people with epilepsy and focal cortical dysplasia type II",
             LAUS: "Lausanne TOF-MRA Aneurysm Cohort", BRIS: "Royal Brisbane TOF-MRA Intracranial Aneurysm Database"})
FACH.update({FCD: "Neurologie; Epileptologie; Neuroradiologie; Radiologie",
             LAUS: "Radiologie; Neuroradiologie; Neurochirurgie; Neurologie",
             BRIS: "Radiologie; Neuroradiologie; Neurochirurgie; Neurologie"})
HINW.update({
    FCD: ("ROI (Läsionsmaske des Datensatzes auf FLAIR) zur Schichtwahl genutzt (Schicht mit größter ROI-Fläche). Alter "
          "im Datensatz nur als Altersklasse angegeben. Hohe axiale Schicht weit oberhalb der Orbitae, kein "
          "Gesichtsprofil."),
    LAUS: ("Aneurysma-Maske des Datensatzes (manuell, annähernd kugelförmige Markierung) nur zur Lagebestimmung genutzt; "
           "Bild ohne Markierung. Alter und Geschlecht im Datensatz nicht angegeben; Lokalisation aus der Bildsichtung "
           "(KI), nicht aus dem Datensatz. Zentraler Ausschnitt ohne Kopfhaut, Orbitae und Gesicht."),
    BRIS: ("Lokalisation und Größe laut klinischer Annotation des Datensatzes (XLSX-Tabelle); Slicer-Segmentierung nur zur "
           "Höhenbestimmung der Dünnschicht-MIP genutzt. Bild ohne Markierung. Zentraler Ausschnitt ohne Kopfhaut, "
           "Orbitae und Gesicht."),
})
MODAL.update({
    FCD: "MRT Kopf axial, FLAIR (3D, 1 mm isotrop, axial rekonstruiert), {B} T",
    LAUS: "TOF-MR-Angiographie (3D-Time-of-Flight), axiale Dünnschicht-MIP über 16 mm, {B} T",
    BRIS: "TOF-MR-Angiographie (3D-Time-of-Flight), axiale Dünnschicht-MIP über 16 mm, {B} T",
})
BILDER_1912 = [
    dict(id="FCD_sub-00077_flair_axial", ds=FCD, sub="sub-00077", k=210),
    dict(id="FCD_sub-00077_flair_axial_markiert", ds=FCD, sub="sub-00077", k=210, markiert=True),
    dict(id="FCD_sub-00131_flair_axial", ds=FCD, sub="sub-00131", k=168),
    dict(id="Aneurysma_BRIS_sub-050_tof_mip_axial", ds=BRIS, sub="sub-050", ses="20210715",
         label="Slicer/Segmentation-Aneurysm-label.nrrd", breite=120, vorn=None),
    dict(id="Aneurysma_BRIS_sub-017_tof_mip_axial", ds=BRIS, sub="sub-017", ses="20210330",
         label="Slicer/Segmentation-AneurysmwithParent-label.nrrd", breite=120, vorn=45),
    dict(id="Aneurysma_LAUS_sub-132_tof_mip_axial", ds=LAUS, sub="sub-132", ses="20111218",
         label="desc-Lesion_1", breite=110, vorn=35),
]
SLAB_MM = 16.0
FCD_BESCHR_77 = (
    "Axiale FLAIR-Aufnahme (3D, 1 mm isotrop) auf einer hohen Schicht nahe der Mantelkante, radiologische Darstellung "
    "(Patient rechts = Bild links). In der rechten Hemisphäre parietal, nahe der Mittellinie, ist ein Gyrus deutlich "
    "signalreicher und plumper als die übrigen Windungen; der Rinden-Mark-Übergang ist dort verwaschen, das subkortikale "
    "Marklager hyperintens. Die Läsion ist rundlich-lappig, etwa 2 cm groß, ohne Raumforderung oder Ödem. Die übrigen "
    "Windungen beider Hemisphären zeigen eine regelrechte Rinden-Mark-Differenzierung; Kalotte und Kopfhaut randständig "
    "angeschnitten.")
FCD_LERN = (
    "Typische FLAIR-Zeichen der FCD Typ II: umschriebene Signalanhebung des subkortikalen Marklagers, unscharfer "
    "Rinden-Mark-Übergang, verdickte Rinde und – vor allem beim Typ IIb – ein trichterförmig zum Ventrikel ziehendes "
    "Signal (Transmantelzeichen). FCD sind eine häufige Ursache pharmakoresistenter fokaler Epilepsien; die vollständige "
    "Resektion führt oft zur Anfallsfreiheit.")
ANEU_REGION = "Gehirn, basale Hirnarterien (Circulus arteriosus Willisii)"
T.update({
    "FCD_sub-00077_flair_axial": dict(
        befund_kurz="Fokale-kortikale-Dysplasie-rechts-parietal", koerperregion="Gehirn, hochparietale Schicht (Konvexität)",
        titel="Fokale kortikale Dysplasie Typ IIb rechts parietal – MRT FLAIR",
        diagnose=("Fokale kortikale Dysplasie (FCD) Typ IIb rechts parietal bei pharmakoresistenter fokaler Epilepsie "
                  "(histologisch gesichert laut Datensatz)"),
        beschreibung=FCD_BESCHR_77, lernhinweise=FCD_LERN,
        vielfalt=("Typischer Fall einer gut sichtbaren FCD (Frau, 21–25 Jahre, rechts parietal, Typ IIb) – Gegenstück zur "
                  "subtilen frontalen Dysplasie von sub-00131; dazu eine markierte Fassung mit der ROI des Datensatzes."),
        geprueft="Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung, Einzelbild), ärztliche Freigabe empfohlen"),
    "FCD_sub-00077_flair_axial_markiert": dict(
        befund_kurz="Fokale-kortikale-Dysplasie-rechts-parietal-markiert", koerperregion="Gehirn, hochparietale Schicht (Konvexität)",
        titel="Fokale kortikale Dysplasie Typ IIb rechts parietal – MRT FLAIR (markiert)",
        diagnose=("Fokale kortikale Dysplasie (FCD) Typ IIb rechts parietal bei pharmakoresistenter fokaler Epilepsie "
                  "(histologisch gesichert laut Datensatz)"),
        beschreibung=FCD_BESCHR_77 + " Die Läsion ist mit der roten Kontur der ROI des Datensatzes umrandet.",
        lernhinweise=FCD_LERN,
        vielfalt=("Markierte Fassung desselben Bildes (gleiche Patientin, gleiche Schicht) mit der ROI des Datensatzes als "
                  "rote Kontur – zur Auflösung des Quizbildes."),
        geprueft="Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung, Einzelbild), ärztliche Freigabe empfohlen"),
    "FCD_sub-00131_flair_axial": dict(
        befund_kurz="Fokale-kortikale-Dysplasie-rechts-frontal", koerperregion="Gehirn, hochfrontale Schicht oberhalb der Seitenventrikel",
        titel="Fokale kortikale Dysplasie Typ IIb rechts frontal (subtil) – MRT FLAIR",
        diagnose="Fokale kortikale Dysplasie (FCD) Typ IIb rechts frontal (histologisch gesichert laut Datensatz)",
        beschreibung=(
            "Axiale FLAIR-Aufnahme (3D, 1 mm isotrop) oberhalb der Seitenventrikel, radiologische Darstellung. Rechts frontal "
            "(im Bild links, vorderes Drittel) ein Windungsabschnitt mit leicht erhöhtem FLAIR-Signal des subkortikalen "
            "Marklagers und unscharfem Rinden-Mark-Übergang in der Tiefe einer tiefen, unregelmäßig konfigurierten Furche. "
            "Der Befund ist subtil und erst im Seitenvergleich bzw. in der Vergrößerung erkennbar; keine Raumforderung, kein "
            "Ödem."),
        lernhinweise=(
            "Viele FCD sind im MRT nur diskret: auf Dysplasien am Grund einer Furche („bottom-of-sulcus“) mit "
            "Signalanhebung und Unschärfe achten; Seitenvergleich, dünne Schichten und Nachverarbeitung helfen. EEG und "
            "Anfallssemiologie lenken den Blick auf die richtige Region."),
        vielfalt=("Zweite Patientin (21–25 Jahre) mit FCD Typ IIb, hier rechts frontal und deutlich subtiler als die "
                  "parietale Dysplasie von sub-00077 – Beispiel für einen schwer erkennbaren Befund."),
        geprueft="Ja – Befund im vergrößerten Ausschnitt visuell nachvollzogen (KI-Sichtung; subtil), ärztliche Freigabe empfohlen",
        hinweis_extra="Befund subtil; Lage mithilfe der ROI des Datensatzes zugeordnet – ärztliche Prüfung besonders empfohlen."),
    "Aneurysma_BRIS_sub-050_tof_mip_axial": dict(
        befund_kurz="Aneurysma-A-cerebri-media-rechts", koerperregion=ANEU_REGION,
        titel="Aneurysma der rechten A. cerebri media – TOF-MRA, axiale MIP",
        diagnose=("Intrakranielles Aneurysma der rechten A. cerebri media an der Aufzweigung, max. Durchmesser 9 mm "
                  "(Lage und Größe laut Datensatz), unbehandelt"),
        beschreibung=(
            "Axiale Maximumintensitätsprojektion (MIP) einer 3D-TOF-MR-Angiographie über 16 mm auf Höhe des Circulus "
            "Willisii, radiologische Darstellung (anterior oben, Patient rechts = Bild links). Beide Mediahauptstämme (M1) "
            "ziehen symmetrisch nach lateral; am Ende des rechten M1-Segments, an der Aufzweigung in die M2-Äste, sitzt "
            "ein lobuliertes, helles, sackförmiges Aneurysma, aus dessen Basis die M2-Äste abgehen. Zentral die Karotis-T "
            "mit den A1-Segmenten und dem vorderen Verbindungskomplex, nach vorn die Aa. cerebri anteriores; dorsal der "
            "Basilariskopf mit den P1-Segmenten und den nach hinten ziehenden Aa. cerebri posteriores. Linke "
            "Mediaaufzweigung unauffällig."),
        lernhinweise=(
            "Häufigste Lokalisationen intrakranieller Aneurysmen: R. communicans anterior, Mediabifurkation, Abgang der A. "
            "communicans posterior und Basilariskopf. In der MIP auf Aussackungen an Gefäßaufzweigungen achten; Größe, Form "
            "(lobuliert, Tochteraneurysma) und Lage bestimmen das Rupturrisiko (z. B. PHASES-Score). Klinisch: "
            "Zufallsbefund oder Subarachnoidalblutung („Vernichtungskopfschmerz“)."),
        vielfalt=("Mann, 45 Jahre; typischer Fall eines Mediabifurkationsaneurysmas (9 mm laut Datensatz) – im Unterschied "
                  "zum Aneurysma des R. communicans anterior (sub-017) und zum Basilariskopfaneurysma (Lausanne sub-132)."),
        geprueft="Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung, Einzelbild), ärztliche Freigabe empfohlen"),
    "Aneurysma_BRIS_sub-017_tof_mip_axial": dict(
        befund_kurz="Aneurysma-R-communicans-anterior", koerperregion=ANEU_REGION,
        titel="Aneurysma des Ramus communicans anterior – TOF-MRA, axiale MIP",
        diagnose=("Intrakranielles Aneurysma des R. communicans anterior (ACom), max. Durchmesser 11 mm (Lage und Größe laut "
                  "Datensatz), unbehandelt"),
        beschreibung=(
            "Axiale MIP einer 3D-TOF-MR-Angiographie über 16 mm auf Höhe des Circulus Willisii, radiologische Darstellung. "
            "In der Mittellinie vorn, am Übergang der A1- in die A2-Segmente, eine rundliche, gelappte Aussackung mit etwas "
            "geringerem Signal als die großen Arterien, umgeben von den Schlingen der vorderen Hirnarterien. Beidseits die "
            "kräftigen distalen Aa. carotides internae bzw. M1-Segmente mit den nach lateral abgehenden Mediaästen; weiter "
            "dorsal Anteile des hinteren Kreislaufs mit den Aa. cerebri posteriores."),
        lernhinweise=(
            "Das ACom-Aneurysma ist die häufigste Lokalisation intrakranieller Aneurysmen; bei Ruptur typisch Blut im "
            "Interhemisphärenspalt und frontobasal. In der MIP können Gefäßschlingen ein Aneurysma vortäuschen oder "
            "verdecken – Quellbilder und 3D-Rekonstruktionen prüfen; langsamer Fluss im Sack mindert das TOF-Signal."),
        vielfalt=("Mann, 66 Jahre; Aneurysma in der Mittellinie vorn (ACom, 11 mm laut Datensatz) statt lateral an der "
                  "Mediabifurkation (sub-050); geringeres Signal im Sack als Hinweis auf langsamen Fluss."),
        geprueft="Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"),
    "Aneurysma_LAUS_sub-132_tof_mip_axial": dict(
        befund_kurz="Aneurysma-Basilariskopf", koerperregion=ANEU_REGION,
        titel="Basilariskopfaneurysma – TOF-MRA, axiale MIP",
        diagnose=("Intrakranielles Aneurysma am Basilariskopf (Lage aus der Bildsichtung; laut Datensatz Patient mit "
                  "Aneurysma, Maske ohne Lokalisationsangabe)"),
        beschreibung=(
            "Axiale MIP einer 3D-TOF-MR-Angiographie über 16 mm auf Höhe der Schädelbasis, radiologische Darstellung. "
            "Zentral, am oberen Ende der A. basilaris zwischen den Abgängen der beiden Aa. cerebri posteriores, ein rundes, "
            "homogen helles Aneurysma; die P1-Segmente gehen seitlich von seiner Basis ab und ziehen als Aa. cerebri "
            "posteriores nach dorsal. Vorn beidseits die schleifenförmigen Siphons der Aa. carotides internae mit den "
            "abgehenden Mediastämmen. Ausschnitt nach vorn begrenzt (keine Orbitae)."),
        lernhinweise=(
            "Aneurysmen des hinteren Kreislaufs, v. a. am Basilariskopf, haben ein höheres Rupturrisiko als vordere "
            "(PHASES-Score) und werden meist endovaskulär behandelt. In der axialen MIP liegt der Basilariskopf zwischen den "
            "P1-Segmenten hinter den Karotissiphons; die Abgrenzung von einer Gefäßschlinge gelingt in Quellbildern."),
        vielfalt=("Aneurysma im hinteren Kreislauf (Basilariskopf) aus einem zweiten Datensatz (Lausanne) – im Unterschied "
                  "zu den beiden Aneurysmen des vorderen Kreislaufs (Mediabifurkation sub-050, R. communicans anterior "
                  "sub-017); Alter und Geschlecht nicht angegeben."),
        geprueft="Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen",
        hinweis_extra="Lokalisation (Basilariskopf) durch KI-Sichtung bestimmt – ärztliche Prüfung empfohlen."),
})


def nrrd_ras_punkte(pfad):
    """Voxel > 0 eines NRRD-Labels (Slicer) als RAS-Weltkoordinaten (mm)."""
    import gzip
    roh = Path(pfad).read_bytes()
    i = roh.index(b"\n\n")
    kopf = roh[:i].decode("latin-1").splitlines()
    h = {z.split(":", 1)[0].strip(): z.split(":", 1)[1].strip() for z in kopf[1:] if ":" in z and not z.startswith("#")}
    groesse = [int(v) for v in h["sizes"].split()]
    typ = {"unsigned char": np.uint8, "uchar": np.uint8, "uint8": np.uint8, "short": np.int16, "int16": np.int16,
           "unsigned short": np.uint16, "int": np.int32}[h["type"]]
    daten = gzip.decompress(roh[i + 2:]) if h.get("encoding") in ("gzip", "gz") else roh[i + 2:]
    arr = np.frombuffer(daten, dtype=typ).reshape(groesse, order="F")
    richt = [d for d in h["space directions"].replace("none", "").split(")") if d.strip()]
    D = np.array([[float(x) for x in d.strip(" (").split(",")] for d in richt]).T
    org = np.array([float(x) for x in h["space origin"].strip("()").split(",")])
    welt = org[:, None] + D @ np.argwhere(arr > 0).T
    if h.get("space", "").startswith("left-posterior"):
        welt[:2] *= -1                                   # LPS -> RAS
    return welt.T


def mip_axial(a, zooms, z0, z1, cx, cy, breite_mm, vorn_mm=None, hinten_mm=None, ziel=900, p_lo=50.0, p_hi=99.9):
    """Axiale Dünnschicht-MIP (Maximum über z0..z1), Ausschnitt um (cx, cy); radiologische Darstellung."""
    sl = a[:, :, z0:z1 + 1].max(axis=2)
    hx = breite_mm / 2 / zooms[0]
    vy = (vorn_mm if vorn_mm is not None else breite_mm / 2) / zooms[1]
    hy = (hinten_mm if hinten_mm is not None else breite_mm / 2) / zooms[1]
    x0, x1 = int(max(0, cx - hx)), int(min(a.shape[0], cx + hx))
    y0, y1 = int(max(0, cy - hy)), int(min(a.shape[1], cy + vy))
    g = kt.to_uint8(sl[x0:x1, y0:y1], p_lo, p_hi)[::-1, ::-1].T
    h_mm, w_mm = g.shape[0] * zooms[1], g.shape[1] * zooms[0]
    s = ziel / max(h_mm, w_mm)
    W, H = round(w_mm * s), round(h_mm * s)
    return Image.fromarray(g).resize((W, H), Image.LANCZOS), (x0, x1, y0, y1), (w_mm, h_mm)


def aneurysma_tof(b):
    """-> (TOF-Key, kanonisches NIfTI-Bild, Aneurysma-Zentrum in Voxeln, Masken-Key)."""
    import nibabel as nib
    if b["ds"] == BRIS:
        key = [k for k, _ in s3_liste(f"{BRIS}/{b['sub']}/ses-{b['ses']}/anat/") if k.endswith("_angio.nii.gz")][0]
        img = nib.as_closest_canonical(nib.load(str(hole(key))))
        mk = f"{BRIS}/derivatives/{b['sub']}/ses-{b['ses']}/anat/{b['label']}"
        ras = nrrd_ras_punkte(hole(mk))
        vox = (np.linalg.inv(img.affine) @ np.c_[ras, np.ones(len(ras))].T)[:3].T
    else:
        key = f"{LAUS}/{b['sub']}/ses-{b['ses']}/anat/{b['sub']}_ses-{b['ses']}_angio.nii.gz"
        img = nib.as_closest_canonical(nib.load(str(hole(key))))
        mk = f"{LAUS}/derivatives/manual_masks/{b['sub']}/ses-{b['ses']}/anat/{b['sub']}_ses-{b['ses']}_{b['label']}_mask.nii.gz"
        mi = nib.as_closest_canonical(nib.load(str(hole(mk))))
        assert np.allclose(mi.affine, img.affine, atol=1e-3) and mi.shape == img.shape
        vox = np.argwhere(np.asarray(mi.dataobj) > 0).astype(float)
    return key, img, vox.mean(axis=0), mk


def render_bild_1912(b):
    if b["ds"] == FCD:
        key = f"{FCD}/{b['sub']}/anat/{b['sub']}_acq-T2sel_FLAIR.nii.gz"
        a, z, _ = lade(key)
        m = lade(f"{FCD}/{b['sub']}/anat/{b['sub']}_acq-T2sel_FLAIR_roi.nii.gz")[0] if b.get("markiert") else None
        img, txt = render_schnitt(a, z, "axial", b["k"], maske=m)
        if m is not None:
            txt = txt.replace("Kontur der Original-Läsionsmaske eingezeichnet",
                              "Kontur der ROI des Datensatzes (…_FLAIR_roi.nii.gz) rot eingezeichnet (2 px)")
        return img, txt, key
    key, nimg, c, _ = aneurysma_tof(b)
    a = np.asarray(nimg.dataobj, dtype=np.float32)
    z = [float(v) for v in nimg.header.get_zooms()[:3]]
    k = SLAB_MM / 2 / z[2]
    z0, z1 = max(0, int(round(c[2] - k))), min(a.shape[2] - 1, int(round(c[2] + k)))
    img, box, (w_mm, h_mm) = mip_axial(a, z, z0, z1, a.shape[0] / 2, c[1], b["breite"], vorn_mm=b.get("vorn"))
    txt = (f"aus NIfTI gerendert: axiale Dünnschicht-MIP (Maximumintensitätsprojektion) über {dez_on(SLAB_MM)} mm "
           f"(Schichten {z0 + 1}–{z1 + 1} von {a.shape[2]}) auf Höhe des Aneurysmas, zentraler Ausschnitt ca. "
           f"{w_mm:.0f} × {h_mm:.0f} mm um die Mittellinie (ohne Kopfhaut, Orbitae und Gesicht), Grauwerte linear "
           f"zwischen 50. und 99,9. Perzentil, radiologische Darstellung (anterior oben, Patient rechts = Bild links), "
           f"auf {img.size[0]} × {img.size[1]} px skaliert (Lanczos, Pixel isotrop)")
    return img, txt, key


def dez_on(x):
    return f"{x:g}".replace(".", ",")


def brisbane_tabelle():
    """Aneurysma-Annotationen und Demografie aus der XLSX-Tabelle (verbundene Zellen werden aufgefüllt)."""
    import openpyxl
    wb = openpyxl.load_workbook(str(hole(BRIS_XLSX)), read_only=True, data_only=True)
    blatt = {ws.title.strip(): ws for ws in wb.worksheets}

    def zeilen(name, fuell=(0,)):
        rows = list(blatt[name].iter_rows(values_only=True))
        kopf = [str(k).strip() if k else k for k in rows[0]]
        out, vor = [], {}
        for r in rows[1:]:
            r = list(r)
            if not any(c is not None for c in r):
                continue
            for i in fuell:
                if r[i] is None:
                    r[i] = vor.get(i)
                else:
                    vor[i] = r[i]
            out.append(dict(zip(kopf, r)))
        return out
    return zeilen("Aneurysm Annotations", (0, 1)), {d["BIDS Name"]: d for d in zeilen("Patient Demographics")}


def cmd_1912(nur_vorschau: bool):
    man = kt.Manifest(KEY)
    pfade, labels = [], []
    for b in BILDER_1912:
        ds = b["ds"]
        dd = beschreibung_json(ds)
        if str(dd.get("License", "")).strip().upper() != "CC0":
            raise SystemExit(f"{ds}: Lizenz nicht CC0: {dd.get('License')}")
        img, txt, key = render_bild_1912(b)
        p = kt.save_png(img, STAGE / f"OpenNeuro_{b['id']}.png")
        pfade.append(p)
        labels.append(b["id"])
        print(p.name, img.size, flush=True)
        if nur_vorschau:
            continue
        sc = json.loads(hole(key.replace(".nii.gz", ".json")).read_text())
        feld = str(sc.get("MagneticFieldStrength", "?")).replace(".", ",")
        t = dict(T[b["id"]])
        extra = t.pop("hinweis_extra", "")
        geprueft = t.pop("geprueft", GEPRUEFT)
        if ds == FCD:
            tn = teilnehmer(FCD)[b["sub"]]
            stufen = json.loads(hole(f"{FCD}/participants.json").read_text(encoding="utf-8-sig"))["age_scan"]["Levels"]
            pat = (f"{'männlich' if tn['sex'] == 'M' else 'weiblich'}, {stufen[tn['age_scan']].replace(' years', '').replace('-', '–')} "
                   "Jahre (Altersklasse bei der MRT laut Datensatz)")
            lab = (f"participants.tsv: group {tn['group']}, sex {tn['sex']}, age_scan {tn['age_scan']} ({stufen[tn['age_scan']]}), "
                   f"mri_diagnosis {tn['mri_diagnosis']}, histopathology {tn['histopathology']}, hemisphere {tn['hemisphere']}, "
                   f"lobe {tn['lobe']}, op {tn['op']}, 1year_outcome {tn['1year_outcome']}; ROI {b['sub']}_acq-T2sel_FLAIR_roi.nii.gz")
        elif ds == BRIS:
            an, dem = brisbane_tabelle()
            zeilen = [a for a in an if a["BIDS Name"] == b["sub"] and str(a["Session"]) == b["ses"]]
            d = dem[b["sub"]]
            pat = f"{'männlich' if d['Gender'] == 'M' else 'weiblich'}, {d['Age at First Scan']} Jahre (bei der ersten Untersuchung)"
            lab = (f"{BRIS_XLSX.split('/')[-1]}: " + "; ".join(
                f"Aneurysm Location „{a.get('Aneurysm Location')}“, Aneurysm Size (mm) {a.get('Aneurysm Size (mm)')}, "
                f"Max. Diameter (mm) {a.get('Max. Diameter (mm)')}, Treated? {a.get('Treated?')}" for a in zeilen)
                + f"; Patient Demographics: Gender {d['Gender']}, Age at First Scan {d['Age at First Scan']}; "
                f"Segmentierung derivatives/{b['sub']}/ses-{b['ses']}/anat/{b['label']}")
        else:
            tn = teilnehmer(LAUS)[b["sub"]]
            pat = "Alter und Geschlecht im Datensatz nicht angegeben"
            lab = (f"participants.tsv: group {tn['group']}; Aneurysma-Maske derivatives/manual_masks/{b['sub']}/ses-{b['ses']}/"
                   f"anat/{b['sub']}_ses-{b['ses']}_{b['label']}_mask.nii.gz")
        autoren = dd.get("Authors") or []
        aut = ", ".join(autoren[:3]) + (" et al." if len(autoren) > 3 else "")
        doi = str(dd.get("DatasetDOI", "")).replace("doi:", "").strip()
        zit_extra = {LAUS: (" – Di Noto T et al. Towards automated brain aneurysm detection in TOF-MRA: open data, weak "
                            "labels, and anatomical knowledge. Neuroinformatics 2023;21:21–34 (arXiv:2103.06168)")}.get(ds, "")
        man.add(
            quelle_key=KEY, staging_datei=str(p), fachgebiet=FACH[ds],
            modalitaet=MODAL[ds].format(B=feld), modalitaet_kurz="MRT-Kopf" if ds == FCD else "MR-Angiographie", **t,
            patient=pat, label_original=lab,
            original_id=(f"{key} ({txt.split('(')[1].split(',')[0]})" if ds == FCD else
                         f"{key} (Dünnschicht-MIP, Schichten {txt.split('(Schichten ')[1].split(')')[0]})"),
            original_url=S3 + key, datensatz_url=f"https://doi.org/{doi}" if doi else f"https://openneuro.org/datasets/{ds}",
            lizenz="CC0 1.0", lizenz_url=kt.LIZENZ_URLS["CC0 1.0"],
            urheber=f"{aut} ({dd.get('Name', NAME[ds])}, OpenNeuro {ds})",
            namensnennung=f"Bild: {NAME[ds]}, OpenNeuro {ds} ({aut}), CC0 1.0, bearbeitet",
            zitation=(f"{aut.rstrip('.')}. {dd.get('Name')}. OpenNeuro [Datensatz] {ds}. doi:{doi}" + zit_extra
                      + (f". – {str(dd.get('HowToAcknowledge')).strip()}" if dd.get("HowToAcknowledge") else "")),
            bearbeitung=txt + "; als 8-bit-PNG gespeichert",
            hinweise=("CC0 1.0 (gemeinfrei; Quellenangabe empfohlen). " + HINW[ds] + (" " + extra if extra else "")),
            geprueft=geprueft,
        )
        print("Manifest:", p.name, flush=True)
    if nur_vorschau:
        kt.contact_sheet(pfade, INTERN / "k_1912.jpg", cols=3, cell=450, labels=labels)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] in ("vorschau_1912", "render_1912"):
    cmd_1912(nur_vorschau=sys.argv[1] == "vorschau_1912")
