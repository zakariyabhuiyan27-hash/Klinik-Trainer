#!/usr/bin/env python3
"""TCIA (The Cancer Imaging Archive) über NCI Imaging Data Commons (IDC, Version v25).

Zugriff: Python-Paket ``idc-index`` (Metadaten-Index aller IDC-Serien inkl. Lizenz,
Kollektions-DOI, Klinikdaten-Tabellen, SEG-/RTSTRUCT-Index); Download einzelner
DICOM-Serien mit ``IDCClient.download_from_selection`` (s5cmd, s3://idc-open-data).

Lizenzregel: Es werden NUR Serien verwendet, deren IDC-Feld ``license_short_name``
„CC BY 3.0“ oder „CC BY 4.0“ ist (nie CC BY-NC). Die Lizenz wird je Serie beim
Abruf erneut geprüft und genau so ins Manifest geschrieben.

Ablauf (Downloads gelten als nicht vertrauenswürdig -> immer ``python3 -I``):
    python3 -I TCIA.py plan      # Serien je Fall aus dem IDC-Index auflösen (UIDs, Größe, Lizenz)
    python3 -I TCIA.py fetch     # nur diese Serien nach raw/TCIA/<fall>/ laden
    python3 -I TCIA.py explore <fall>   # Kandidatenschichten -> staging/TCIA/_intern/
    python3 -I TCIA.py render    # finale PNGs + manifest.jsonl (Texte in BILDER unten)
Jedes Bild wurde vor der Aufnahme ins Manifest visuell geprüft (Read-Tool).
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

KEY = "TCIA"
RAW = kt.raw_dir(KEY)
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"
ERLAUBT = {"CC BY 3.0", "CC BY 4.0"}

# Zitationen (Pflicht laut TCIA/IDC-Nutzungsbedingungen)
ZIT_TCIA = ("Clark K, Vendt B, Smith K, et al. The Cancer Imaging Archive (TCIA): Maintaining and "
            "Operating a Public Information Repository. J Digit Imaging 2013;26:1045-1057. "
            "doi:10.1007/s10278-013-9622-7")
ZIT_IDC = ("Fedorov A, Longabaugh WJR, Pot D, et al. National Cancer Institute Imaging Data Commons: "
           "Toward Transparency, Reproducibility, and Scalability in Imaging Artificial Intelligence. "
           "Radiographics 2023;43:e230180. doi:10.1148/rg.230180")

# --------------------------------------------------------------------------- Fälle
# Jeder Fall: IDC-Kollektion, PatientID und Regeln, welche Serien geladen werden.
# Regel = (Rolle, Modality, Regex auf SeriesDescription oder None, Zusatzfilter)
FAELLE = {
    # Lungenkarzinom-Rundherde (LIDC-IDRI; Diagnose laut lidc_idri_clinical:
    # 2 = maligne, primäres Lungenkarzinom; Methode 3 = chirurgische Resektion)
    "lidc0377": dict(col="lidc_idri", pat="LIDC-IDRI-0377",
                     regeln=[("ct", "CT", None), ("seg", "SEG", r"Segmentation of Nodule")]),
    "lidc0493": dict(col="lidc_idri", pat="LIDC-IDRI-0493",
                     regeln=[("ct", "CT", None), ("seg", "SEG", r"Segmentation of Nodule")]),
    # Glioblastom (ReMIND, präoperative MRT, manuelle Tumorsegmentierung)
    "remind113": dict(col="remind", pat="ReMIND-113",
                      regeln=[("t1km", "MR", r"^3D_AX_T1_postcontrast$"), ("flair", "MR", r"^2D_AX_T2_FLAIR$"),
                              ("t2", "MR", r"^2D_AX_T2$"), ("seg", "SEG", r"^tumor seg")]),
    "remind066": dict(col="remind", pat="ReMIND-066",
                      regeln=[("t1km", "MR", r"^3D_AX_T1_postcontrast$"), ("flair", "MR", r"^3D_SAG_T2_FLAIR$"),
                              ("seg", "SEG", r"^tumor seg - MR ref: 3D_AX_T2_SPACE"), ("t2", "MR", r"^3D_AX_T2_SPACE$")]),
    # Vestibularisschwannom (Gamma-Knife-Planungs-MRT, RTSTRUCT "tv" = Tumorvolumen)
    "vs010": dict(col="vestibular_schwannoma_seg", pat="VS-SEG-010",
                  regeln=[("t1km", "MR", r"t1_fl3d"), ("t2", "MR", r"t2_ci3d"), ("rt", "RTSTRUCT", None)]),
    # Hepatozelluläres Karzinom (mehrphasige CT, Segmentierung Leber/Tumor)
    "hcc013": dict(col="hcc_tace_seg", pat="HCC_013", datum="1998-08-16",
                   regeln=[("ct", "CT", r"LIVER 3 PHASE"), ("pre", "CT", r"PRE LIVER"), ("seg", "SEG", r"^Segmentation$")]),
    # Kolorektale Lebermetastasen (portalvenöse CT, manuelle Segmentierung)
    "crlm1113": dict(col="colorectal_liver_metastases", pat="CRLM-CT-1113",
                     regeln=[("ct", "CT", None), ("seg", "SEG", r"^Segmentation$")]),
    # Nierenzellkarzinom (C4KC-KiTS, arterielle Phase, Segmentierung Niere/Tumor)
    "kits026": dict(col="c4kc_kits", pat="KiTS-00026",
                    regeln=[("ct", "CT", r"^arterial$"), ("seg", "SEG", r"^Segmentation$")]),
    # Nebennierenrindenkarzinom
    "acc042": dict(col="adrenal_acc_ki67_seg", pat="Adrenal_Ki67_Seg_042",
                   regeln=[("ct", "CT", r"No series description"), ("seg", "SEG", r"^Segmentation$")]),
    # weitere HCC-Kandidaten (Auswahl nach Kontrastverhalten Tumor vs. Leber in beiden Phasen)
    "hcc038": dict(col="hcc_tace_seg", pat="HCC_038", datum="2000-06-11",
                   regeln=[("ct", "CT", r"LIVER 3 PHASE"), ("seg", "SEG", r"^Segmentation$")]),
    "hcc045": dict(col="hcc_tace_seg", pat="HCC_045", datum="2001-03-25",
                   regeln=[("ct", "CT", r"LIVER 2 PHASE"), ("seg", "SEG", r"^Segmentation$")]),
    "hcc059": dict(col="hcc_tace_seg", pat="HCC_059", datum="2002-05-10",
                   regeln=[("ct", "CT", r"LIVER 2PHASE"), ("seg", "SEG", r"^Segmentation$")]),
    "hcc052": dict(col="hcc_tace_seg", pat="HCC_052", datum="2001-12-14",
                   regeln=[("ct", "CT", r"LIVER 3 PHASE"), ("seg", "SEG", r"^Segmentation$")]),
    # Osteoblastische Wirbelsäulenmetastasen (Prostatakarzinom)
    "spine10543": dict(col="spine_mets_ct_seg", pat="10543",
                       regeln=[("ct", "CT", None), ("seg", "SEG", None)]),
    # Mammographie (CBIS-DDSM): Herdbefund bzw. Mikrokalk; Vollbild + Datensatz-Ausschnitt/ROI-Maske
    "cbis_m039": dict(col="cbis_ddsm", pat=["Mass-Training_P_00039_RIGHT_CC", "Mass-Training_P_00039_RIGHT_CC_1",
                                            "Mass-Training_P_00039_RIGHT_MLO", "Mass-Training_P_00039_RIGHT_MLO_1"],
                      regeln=[("mg", "MG", r"full mammogram"), ("roi", "MG", r"cropped|ROI")]),
    "cbis_c445": dict(col="cbis_ddsm", pat=r"^Calc-(?:Training|Test)_P_00445_LEFT_MLO",
                      regeln=[("mg", "MG", r"full mammogram"), ("roi", "MG", r"cropped|ROI")]),
    # Prostatakarzinom (PROSTATEx, Läsionskoordinaten aus prostatex_findings)
    "prostatex0000": dict(col="prostatex", pat="ProstateX-0000",
                          regeln=[("t2", "MR", r"^t2_tse_tra$"), ("adc", "MR", r"_ADC$"),
                                  ("bval", "MR", r"CALC_BVAL$")]),
    # FDG-PET/CT Lymphom (zunächst nur PET + Läsions-SEG für die Auswahl)
    "fdg_ea6c": dict(col="fdg_pet_ct_lesions", pat="PETCT_ea6c621616",
                     regeln=[("pet", "PT", None), ("seg", "SEG", None)]),
    "fdg_ad7c": dict(col="fdg_pet_ct_lesions", pat="PETCT_ad7cd4a9d2",   # ausgewählt (koronare MIP)
                     regeln=[("pet", "PT", None), ("seg", "SEG", None), ("ct", "CT", None)]),
    "fdg_db3d": dict(col="fdg_pet_ct_lesions", pat="PETCT_db3daf78d2",
                     regeln=[("pet", "PT", None), ("seg", "SEG", None)]),
    "fdg_9ffd": dict(col="fdg_pet_ct_lesions", pat="PETCT_9ffd8409b3",
                     regeln=[("pet", "PT", None), ("seg", "SEG", None)]),
}


@lru_cache(maxsize=1)
def idc():
    from idc_index import IDCClient
    return IDCClient()


def serien_aufloesen(fall: str):
    """Löst die Regeln eines Falls im IDC-Index zu konkreten Serien auf."""
    f = FAELLE[fall]
    ix = idc().index
    if isinstance(f["pat"], list):
        s = ix[(ix.collection_id == f["col"]) & ix.PatientID.isin(f["pat"])]
    elif f["pat"].startswith("^"):
        s = ix[(ix.collection_id == f["col"]) & ix.PatientID.str.contains(f["pat"], regex=True)]
    else:
        s = ix[(ix.collection_id == f["col"]) & (ix.PatientID == f["pat"])]
    if "datum" in f:
        s = s[s.StudyDate.astype(str) == f["datum"]]
    out = {}
    for rolle, mod, rx in f["regeln"]:
        t = s[s.Modality == mod]
        if rx:
            t = t[t.SeriesDescription.fillna("").str.contains(rx, regex=True)]
        if t.empty:
            raise RuntimeError(f"{fall}: keine Serie für {rolle}")
        out[rolle] = t
    return out


def cmd_plan(faelle):
    for fall in faelle:
        for rolle, t in serien_aufloesen(fall).items():
            for _, r in t.iterrows():
                print(f"{fall:10s} {rolle:6s} {r.Modality:8s} {str(r.SeriesDescription)[:38]:38s} "
                      f"n={r.instanceCount:4d} {r.series_size_MB:7.1f} MB {r.license_short_name} {r.source_DOI} "
                      f"{r.SeriesInstanceUID}")


def cmd_fetch(faelle):
    for fall in faelle:
        uids = []
        for rolle, t in serien_aufloesen(fall).items():
            bad = set(t.license_short_name) - ERLAUBT
            if bad:
                raise RuntimeError(f"{fall}/{rolle}: Lizenz nicht erlaubt: {bad}")
            uids += list(t.SeriesInstanceUID)
        d = RAW / fall
        d.mkdir(parents=True, exist_ok=True)
        idc().download_from_selection(seriesInstanceUID=uids, downloadDir=str(d),
                                      dirTemplate="%SeriesInstanceUID", quiet=True)
        print(fall, len(uids), "Serien geladen", flush=True)


# --------------------------------------------------------------------------- DICOM laden
def serien_ordner(fall: str, uid: str) -> Path:
    p = RAW / fall / uid
    if not p.exists():
        hits = list((RAW / fall).rglob(uid))
        if not hits:
            raise FileNotFoundError(f"{fall}: Serie {uid} nicht geladen")
        p = hits[0]
    return p


def lade_volumen(ordner: Path):
    """Liest eine Schnittbildserie -> (vol[z,y,x] float32, meta). Sortiert nach Position entlang der
    Schichtnormalen (ImagePositionPatient), wendet RescaleSlope/Intercept an."""
    import pydicom
    dss = [pydicom.dcmread(p) for p in sorted(ordner.glob("*.dcm"))]
    dss = [d for d in dss if hasattr(d, "ImagePositionPatient") and "PixelData" in d]
    iop = np.array(dss[0].ImageOrientationPatient, float)
    normal = np.cross(iop[:3], iop[3:])
    dss.sort(key=lambda d: float(np.dot(normal, np.array(d.ImagePositionPatient, float))))
    vol = np.stack([d.pixel_array.astype(np.float32) * float(getattr(d, "RescaleSlope", 1) or 1)
                    + float(getattr(d, "RescaleIntercept", 0) or 0) for d in dss])
    pos = np.array([np.dot(normal, np.array(d.ImagePositionPatient, float)) for d in dss])
    meta = dict(iop=iop, normal=normal, pos=pos, ipp=np.array([d.ImagePositionPatient for d in dss], float),
                spacing=[float(x) for x in dss[0].PixelSpacing],
                dz=float(np.median(np.diff(pos))) if len(pos) > 1 else 1.0,
                sop=[d.SOPInstanceUID for d in dss], inst=[int(getattr(d, "InstanceNumber", 0) or 0) for d in dss],
                ds0=dss[0])
    return vol, meta


def lade_seg(seg_datei: Path, meta) -> dict:
    """DICOM-SEG (BINARY/FRACTIONAL/LABELMAP) -> {Segmentname: Maske[z,y,x] bool} im Raster von meta.

    Geometrie-unabhängig: Jedes Pixel der Zielschichten wird über Patientenkoordinaten
    (ImagePositionPatient/ImageOrientationPatient/PixelSpacing) in das SEG-Raster abgebildet
    (nächster Nachbar). Funktioniert auch, wenn die SEG eine andere Serie/Auflösung referenziert."""
    import pydicom
    ds = pydicom.dcmread(seg_datei)
    px = ds.pixel_array
    if px.ndim == 2:
        px = px[None]
    sfg = ds.SharedFunctionalGroupsSequence[0]
    iop = np.array(sfg.PlaneOrientationSequence[0].ImageOrientationPatient, float)
    sp_r, sp_c = [float(x) for x in sfg.PixelMeasuresSequence[0].PixelSpacing]
    rd, cd = iop[:3], iop[3:]
    nrm = np.cross(rd, cd)
    namen = {int(s.SegmentNumber): f"{s.SegmentNumber}:{s.SegmentLabel}" for s in ds.SegmentSequence}
    labelmap = str(getattr(ds, "SegmentationType", "")).upper() == "LABELMAP"
    frames = {}
    for i, fg in enumerate(ds.PerFrameFunctionalGroupsSequence):
        ipp = np.array(fg.PlanePositionSequence[0].ImagePositionPatient, float)
        if labelmap:
            for v in np.unique(px[i]):
                if v:
                    frames.setdefault(namen.get(int(v), str(v)), []).append((ipp, px[i] == v))
        else:
            segnr = int(fg.SegmentIdentificationSequence[0].ReferencedSegmentNumber)
            frames.setdefault(namen.get(segnr, str(segnr)), []).append((ipp, px[i] > 0))
    alle_pos = sorted({round(float(np.dot(nrm, ipp)), 3) for lst in frames.values() for ipp, _ in lst})
    dz = float(np.median(np.diff(alle_pos))) if len(alle_pos) > 1 else 1.0
    p0 = alle_pos[0]
    ipp0 = next(ipp for lst in frames.values() for ipp, _ in lst)
    ipp0 = ipp0 - nrm * (np.dot(nrm, ipp0) - p0)       # Ursprung auf die unterste Ebene schieben
    nk = int(round((alle_pos[-1] - p0) / dz)) + 1
    rows_t, cols_t = int(meta["ds0"].Rows), int(meta["ds0"].Columns)
    sr, sc = meta["spacing"]
    rdir_t, cdir_t = meta["iop"][:3], meta["iop"][3:]
    rr, cc = np.mgrid[0:rows_t, 0:cols_t]
    out = {}
    for name, lst in frames.items():
        stapel = np.zeros((nk,) + px.shape[1:], bool)
        for ipp, f in lst:
            k = int(round((np.dot(nrm, ipp) - p0) / dz))
            stapel[k] |= f
        maske = np.zeros((len(meta["pos"]), rows_t, cols_t), bool)
        for z in range(len(meta["pos"])):
            ecken = np.array([meta["ipp"][z] + a * sc * rdir_t + b * sr * cdir_t
                              for a in (0, cols_t) for b in (0, rows_t)])
            pz = (ecken @ nrm - p0) / dz
            if pz.max() < -0.5 or pz.min() > nk - 0.5:
                continue
            w = meta["ipp"][z] + cc[..., None] * sc * rdir_t + rr[..., None] * sr * cdir_t - ipp0
            k = np.rint(w @ nrm / dz).astype(int)
            i = np.rint(w @ cd / sp_r).astype(int)
            j = np.rint(w @ rd / sp_c).astype(int)
            ok = (k >= 0) & (k < nk) & (i >= 0) & (i < stapel.shape[1]) & (j >= 0) & (j < stapel.shape[2])
            maske[z][ok] = stapel[k[ok], i[ok], j[ok]]
        out[name] = maske
    return out


def lade_rtstruct(rt_datei: Path, meta, nur=None) -> dict:
    """RTSTRUCT-Konturen -> {ROI-Name: Maske[z,y,x]} (Polygone je Schicht gefüllt)."""
    import pydicom
    ds = pydicom.dcmread(rt_datei)
    namen = {int(r.ROINumber): str(r.ROIName) for r in ds.StructureSetROISequence}
    rows, cols = int(meta["ds0"].Rows), int(meta["ds0"].Columns)
    rdir, cdir = meta["iop"][:3], meta["iop"][3:]
    sr, sc = meta["spacing"]   # PixelSpacing = [Zeilenabstand, Spaltenabstand]
    out = {}
    for rc in ds.ROIContourSequence:
        name = namen.get(int(rc.ReferencedROINumber), "?")
        if nur and name not in nur:
            continue
        m = np.zeros((len(meta["pos"]), rows, cols), bool)
        for c in getattr(rc, "ContourSequence", []):
            pts = np.array(c.ContourData, float).reshape(-1, 3)
            z = int(np.argmin(np.abs(meta["pos"] - np.dot(meta["normal"], pts[0]))))
            d = pts - meta["ipp"][z]
            xs = d @ rdir / sc
            ys = d @ cdir / sr
            im = Image.new("1", (cols, rows), 0)
            ImageDraw.Draw(im).polygon(list(zip(xs, ys)), outline=1, fill=1)
            m[z] ^= np.array(im, bool)
        out[name] = m
    return out


# --------------------------------------------------------------------------- Darstellung
def radiologisch(img2d: np.ndarray, meta) -> np.ndarray:
    """Axiale Schicht in radiologische Konvention bringen: Patient rechts = Bild links
    (Spaltenrichtung zeigt nach Patient-links, +x in LPS), ventral oben (+y = dorsal nach unten)."""
    rdir, cdir = meta["iop"][:3], meta["iop"][3:]
    if rdir[np.argmax(np.abs(rdir))] < 0 and np.argmax(np.abs(rdir)) == 0:
        img2d = img2d[:, ::-1]
    if cdir[np.argmax(np.abs(cdir))] < 0 and np.argmax(np.abs(cdir)) == 1:
        img2d = img2d[::-1, :]
    return img2d


def konturen(gray: np.ndarray, masken, dicke: int = 2) -> Image.Image:
    """Graubild (uint8) + Liste (Maske2d, (r,g,b)) -> RGB mit Konturlinien."""
    from skimage.segmentation import find_boundaries
    from scipy.ndimage import binary_dilation
    rgb = np.stack([gray] * 3, -1).copy()
    for m, col in masken:
        if not m.any():
            continue
        b = find_boundaries(m, mode="outer")
        if dicke > 1:
            b = binary_dilation(b, iterations=dicke - 1)
        rgb[b] = col
    return Image.fromarray(rgb)


def skaliere(img: Image.Image, faktor: float) -> Image.Image:
    if abs(faktor - 1) < 1e-3:
        return img
    return img.resize((round(img.width * faktor), round(img.height * faktor)), Image.LANCZOS)


def info(fall: str):
    """Hilfsausgabe: Volumen + Segmente + Schicht mit größter Läsionsfläche."""
    rollen = serien_aufloesen(fall)
    vols = {}
    for rolle, t in rollen.items():
        for _, r in t.iterrows():
            if r.Modality in ("CT", "MR", "PT"):
                v, m = lade_volumen(serien_ordner(fall, r.SeriesInstanceUID))
                vols.setdefault(rolle, []).append((r, v, m))
                print(rolle, r.SeriesDescription, v.shape, "spacing", m["spacing"], "dz", round(m["dz"], 2),
                      "iop", np.round(m["iop"], 2), "HU-Bereich", v.min(), v.max())
    return rollen, vols


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "render"
    args = sys.argv[2:] or list(FAELLE)
    if cmd == "plan":
        cmd_plan(args)
    elif cmd == "fetch":
        cmd_fetch(args)
