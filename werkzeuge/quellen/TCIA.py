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


# =========================================================================== Rendern
# Ausgewählte Bilder (alle visuell geprüft). z/x = Schichtindex im nach Position sortierten Volumen
# (Index 0 = kaudalste Schicht); uid = Endung der SeriesInstanceUID, falls eine Rolle mehrere Serien hat.
BILDER = [
    dict(id="LIDC-IDRI-0377_ct_axial", fall="lidc0377", art="schicht", rolle="ct", z=173, fenster=(-600, 1500)),
    dict(id="LIDC-IDRI-0377_ct_axial_markiert", fall="lidc0377", art="schicht", rolle="ct", z=173,
         fenster=(-600, 1500), marken=[("lidc_konsens", r"Nodule 1 ", (255, 215, 0))]),
    dict(id="ReMIND-113_t1km_axial", fall="remind113", art="schicht", rolle="t1km", uid="1833648226", z=52,
         fenster="mrt"),
    dict(id="ReMIND-113_flair_axial", fall="remind113", art="schicht", rolle="flair", z=9, fenster="mrt"),
    dict(id="VS-SEG-010_t1km_axial", fall="vs010", art="schicht", rolle="t1km", z=34, fenster="mrt",
         box_rel=(0.42, 1.0, 0.0, 1.0)),
    dict(id="VS-SEG-010_t2_axial", fall="vs010", art="schicht", rolle="t2", z=28, fenster="mrt",
         box_rel=(0.42, 1.0, 0.0, 1.0)),
    dict(id="HCC_059_ct_arteriell_axial", fall="hcc059", art="schicht", rolle="ct", uid="7525942303", z=43,
         fenster=(40, 400)),
    dict(id="HCC_059_ct_portalvenoes_axial", fall="hcc059", art="schicht", rolle="ct", uid="0600644613", z=43,
         fenster=(40, 400)),
    dict(id="CRLM-CT-1113_ct_axial", fall="crlm1113", art="schicht", rolle="ct", z=130, fenster=(40, 400)),
    dict(id="CRLM-CT-1113_ct_axial_markiert", fall="crlm1113", art="schicht", rolle="ct", z=130, fenster=(40, 400),
         marken=[("seg", r"Tumor_", (255, 45, 45))]),
    dict(id="KiTS-00026_ct_axial", fall="kits026", art="schicht", rolle="ct", z=117, fenster=(40, 400)),
    dict(id="KiTS-00026_ct_axial_markiert", fall="kits026", art="schicht", rolle="ct", z=117, fenster=(40, 400),
         marken=[("seg", r":Kidney", (255, 215, 0)), ("seg", r":Mass", (255, 45, 45))]),
    dict(id="Adrenal_Ki67_Seg_042_ct_axial", fall="acc042", art="schicht", rolle="ct", z=131, fenster=(40, 400)),
    dict(id="Spine-10543_ct_sagittal", fall="spine10543", art="sagittal", rolle="ct", x=257, fenster=(500, 2000)),
    dict(id="CBIS-DDSM_P00039_rechts_CC", fall="cbis_m039", art="mg", rolle="mg", uid="4096769392"),
    dict(id="CBIS-DDSM_P00039_rechts_MLO", fall="cbis_m039", art="mg", rolle="mg", uid="0711049660"),
    dict(id="CBIS-DDSM_P00445_links_MLO_Ausschnitt", fall="cbis_c445", art="mg_ausschnitt", rolle="roi"),
    dict(id="FDG-PET-CT_ad7cd4a9d2_pet_mip_koronar", fall="fdg_ad7c", art="mip", rolle="pet", suv_max=10.0),
    dict(id="FDG-PET-CT_ad7cd4a9d2_petct_axial", fall="fdg_ad7c", art="fusion", rolle="pet", z_mm=420.0,
         suv_max=8.0),
    # --- Vielfalt (Nachtrag 15.12.2026): weitere Patientinnen/Patienten derselben Diagnosen
    dict(id="HCC_013_ct_arteriell_axial", fall="hcc013", art="schicht", rolle="ct", uid="4761239634", z=59,
         fenster=(40, 400)),
    dict(id="HCC_038_ct_arteriell_axial", fall="hcc038", art="schicht", rolle="ct", uid="5350060780", z=34,
         fenster=(40, 400)),
    dict(id="HCC_052_ct_kontrast_axial", fall="hcc052", art="schicht", rolle="ct", uid="3887778882", z=28,
         fenster=(40, 400)),
    dict(id="FDG-PET-CT_db3daf78d2_pet_mip_koronar", fall="fdg_db3d", art="mip", rolle="pet", suv_max=10.0),
    dict(id="FDG-PET-CT_9ffd8409b3_pet_mip_koronar", fall="fdg_9ffd", art="mip", rolle="pet", suv_max=10.0),
    dict(id="FDG-PET-CT_ea6c621616_pet_mip_koronar", fall="fdg_ea6c", art="mip", rolle="pet", suv_max=10.0),
]


def _serie(fall, rolle, uid=None):
    t = serien_aufloesen(fall)[rolle]
    if uid:
        t = t[t.SeriesInstanceUID.str.endswith(uid)]
    return t.iloc[0]


@lru_cache(maxsize=3)
def _volumen(fall, series_uid):
    return lade_volumen(serien_ordner(fall, series_uid))


def _seg_masken(fall, meta, rx_segment):
    """Alle Segmente (aller SEG-Serien des Falls), deren Name auf rx_segment passt, im Gitter von meta."""
    out = []
    for _, r in serien_aufloesen(fall)["seg"].iterrows():
        f = next(serien_ordner(fall, r.SeriesInstanceUID).glob("*.dcm"))
        out += [(n, m) for n, m in lade_seg(f, meta).items() if re.search(rx_segment, n)]
    return out


def _koerper_box(sl, schwelle, rand=6):
    from skimage.measure import label as cc
    lab = cc(sl > schwelle)
    if lab.max() == 0:
        return 0, sl.shape[0], 0, sl.shape[1]
    g = np.argmax(np.bincount(lab.ravel())[1:]) + 1
    ys, xs = np.where(lab == g)
    return (max(0, ys.min() - rand), min(sl.shape[0], ys.max() + rand + 1),
            max(0, xs.min() - rand), min(sl.shape[1], xs.max() + rand + 1))


def _mr_grau(sl):
    gewebe = sl[sl > 0.05 * np.percentile(sl, 99)]
    lo, hi = np.percentile(gewebe, 0.5), np.percentile(gewebe, 99.5)
    return (np.clip((sl - lo) / (hi - lo), 0, 1) * 255).astype(np.uint8)


def _beschr(r):
    d = r.SeriesDescription
    return "ohne Serienbeschreibung" if d is None or str(d) in ("nan", "None", "") else str(d)


def _faktor(h, w, ziel=900):
    return int(max(1, min(4, round(ziel / max(h, w)))))


def _suv(fall):
    """PET (BQML) -> SUV (Körpergewicht), Zerfallskorrektur auf Serienbeginn (DecayCorrection START)."""
    r = _serie(fall, "pet")
    v, m = _volumen(fall, r.SeriesInstanceUID)
    d = m["ds0"]
    rp = d.RadiopharmaceuticalInformationSequence[0]

    def sek(t):
        t = str(t).split(".")[0]
        return int(t[:2]) * 3600 + int(t[2:4]) * 60 + int(t[4:6])
    dt = sek(d.SeriesTime) - sek(rp.RadiopharmaceuticalStartTime)
    dosis = float(rp.RadionuclideTotalDose) * 2 ** (-dt / float(rp.RadionuclideHalfLife))
    return v * float(d.PatientWeight) * 1000.0 / dosis, m


def render_bild(b):
    """Rendert ein Bild aus BILDER -> (PIL.Image, Bearbeitungstext, Ursprungsangabe)."""
    from scipy import ndimage as ndi
    art = b["art"]
    if art == "schicht":
        r = _serie(b["fall"], b["rolle"], b.get("uid"))
        v, m = _volumen(b["fall"], r.SeriesInstanceUID)
        z = b["z"]
        sl = v[z]
        if b["fenster"] == "mrt":
            g = _mr_grau(sl)
            ftxt = "Grauwerte linear zwischen 0,5. und 99,5. Perzentil des Gewebesignals"
            y0, y1, x0, x1 = _koerper_box(sl, 0.1 * np.percentile(sl, 99))
        else:
            L, W = b["fenster"]
            g = kt.window(sl, L, W)
            ftxt = f"Fenster W{W}/L{L}"
            y0, y1, x0, x1 = _koerper_box(sl, -500)
        if b.get("box_rel"):     # relativer Ausschnitt der Körper-Box (Zeilen/Spalten vor Seitenkorrektur)
            a0, a1, c0, c1 = b["box_rel"]
            h, w = y1 - y0, x1 - x0
            y0, y1, x0, x1 = y0 + int(a0 * h), y0 + int(a1 * h), x0 + int(c0 * w), x0 + int(c1 * w)
        masken = []
        for quelle, rx, farbe in b.get("marken", []):
            if quelle == "lidc_konsens":      # Konsens: Voxel, die ≥ 2 Radiologen markiert haben
                ms = [mm for _, mm in _seg_masken(b["fall"], m, rx)]
                masken.append(((np.sum(ms, axis=0) >= 2)[z], farbe))
            else:
                ms = [mm for _, mm in _seg_masken(b["fall"], m, rx)]
                masken.append((np.any(ms, axis=0)[z], farbe))
        g = radiologisch(g[y0:y1, x0:x1], m)
        masken = [(radiologisch(mm[y0:y1, x0:x1], m), c) for mm, c in masken]
        f = _faktor(*g.shape)
        if masken:
            gross = [(np.asarray(Image.fromarray(mm.astype(np.uint8) * 255).resize(
                (g.shape[1] * f, g.shape[0] * f), Image.NEAREST)) > 0, c) for mm, c in masken]
            basis = np.asarray(Image.fromarray(g).resize((g.shape[1] * f, g.shape[0] * f), Image.LANCZOS))
            img = konturen(basis, gross, dicke=2 if f < 3 else 3)
        else:
            img = Image.fromarray(g).resize((g.shape[1] * f, g.shape[0] * f), Image.LANCZOS)
        bearb = (f"aus DICOM gerendert, {ftxt}, axiale Schicht {z + 1} von {v.shape[0]} (Serie "
                 f"„{_beschr(r)}“), radiologische Orientierung, auf den Körper zugeschnitten"
                 + (" (Ausschnitt)" if b.get("box_rel") else "") + (f", {f}-fach vergrößert (Lanczos)" if f > 1 else ""))
        if masken:
            bearb += ", Konturen der Original-Segmentierung (DICOM SEG) eingezeichnet"
        return img, bearb, r
    if art == "sagittal":
        r = _serie(b["fall"], b["rolle"])
        v, m = _volumen(b["fall"], r.SeriesInstanceUID)
        sl = v[::-1, :, b["x"]]                      # kranial oben, ventral links
        h = round(sl.shape[0] * abs(m["dz"]) / m["spacing"][0])
        L, W = b["fenster"]
        g = kt.window(sl, L, W)
        g = np.asarray(Image.fromarray(g).resize((sl.shape[1], h), Image.LANCZOS))
        sl_r = np.asarray(Image.fromarray(sl.astype(np.float32)).resize((sl.shape[1], h), Image.BILINEAR))
        y0, y1, x0, x1 = _koerper_box(sl_r, -500)
        g = g[y0:y1, x0:x1]
        f = _faktor(*g.shape, ziel=1000)
        img = Image.fromarray(g).resize((g.shape[1] * f, g.shape[0] * f), Image.LANCZOS)
        bearb = (f"aus DICOM (axiale Serie „{r.SeriesDescription}“, {v.shape[0]} Schichten à "
                 f"{abs(m['dz']):.1f} mm) sagittal rekonstruiert, Spalte x={b['x']} (Mittellinie), Fenster "
                 f"W{W}/L{L}, auf isotrope Pixel umgerechnet, auf den Körper zugeschnitten"
                 + (f", {f}-fach vergrößert (Lanczos)" if f > 1 else ""))
        return img, bearb, r
    if art in ("mg", "mg_ausschnitt"):
        import pydicom
        r = _serie(b["fall"], b["rolle"], b.get("uid"))
        dateien = sorted(serien_ordner(b["fall"], r.SeriesInstanceUID).glob("*.dcm"))
        dss = [pydicom.dcmread(p) for p in dateien]
        if art == "mg_ausschnitt":   # Serie enthält ROI-Maske (8 bit) + Ausschnitt (16 bit)
            dss = [d for d in dss if int(d.BitsStored) > 8]
        a = dss[0].pixel_array.astype(np.float32)
        g = kt.to_uint8(a, 0.5, 99.9)
        img = Image.fromarray(g)
        bearb = ("aus DICOM (digitalisierte Film-Mammographie, 16 bit) gerendert, Grauwerte linear zwischen "
                 "0,5. und 99,9. Perzentil, Originalorientierung"
                 + (", vom Datensatz bereitgestellter Ausschnitt um den Befund" if art == "mg_ausschnitt" else ""))
        if max(img.size) > 2048:
            img = kt.fit_max(img, 2048)
            bearb += f", von {a.shape[1]} × {a.shape[0]} px auf {img.size[0]} × {img.size[1]} px verkleinert"
        return img, bearb, r
    if art == "mip":
        suv, m = _suv(b["fall"])
        r = _serie(b["fall"], "pet")
        rand = 3                                       # rauschreiche Randschichten des PET-Sichtfelds weglassen
        mip = suv[rand:-rand].max(axis=1)[::-1]        # koronare MIP (Projektion ventral-dorsal), kranial oben
        if m["iop"][0] < 0:
            mip = mip[:, ::-1]                         # Patient rechts = Bild links
        g = 255 - (np.clip(mip / b["suv_max"], 0, 1) * 255).astype(np.uint8)
        h = round(mip.shape[0] * abs(m["dz"]) / m["spacing"][1])
        g = np.asarray(Image.fromarray(g).resize((mip.shape[1], h), Image.LANCZOS))
        y0, y1, x0, x1 = _koerper_box(255 - g.astype(np.int16), 8)
        g = g[y0:y1, x0:x1]
        f = _faktor(*g.shape, ziel=1000)
        img = Image.fromarray(g).resize((g.shape[1] * f, g.shape[0] * f), Image.LANCZOS)
        bearb = (f"aus DICOM-PET (Serie „{r.SeriesDescription}“) in SUV (Körpergewicht) umgerechnet, koronare "
                 f"Maximumintensitätsprojektion (MIP), invertierte Graustufen SUV 0–{b['suv_max']:g}, auf isotrope "
                 f"Pixel umgerechnet, zugeschnitten" + (f", {f}-fach vergrößert (Lanczos)" if f > 1 else ""))
        return img, bearb, r
    if art == "fusion":
        suv, mp = _suv(b["fall"])
        rc = _serie(b["fall"], "ct")
        ct, mc = _volumen(b["fall"], rc.SeriesInstanceUID)
        zp = np.array(mp["ipp"])[:, 2]
        zc = np.array(mc["ipp"])[:, 2]
        kp = int(np.argmin(np.abs(zp - b["z_mm"])))
        kc = int(np.argmin(np.abs(zc - zp[kp])))
        c = ct[kc]
        yy, xx = np.mgrid[0:c.shape[0], 0:c.shape[1]]
        X = mc["ipp"][kc][0] + xx * mc["spacing"][1]
        Y = mc["ipp"][kc][1] + yy * mc["spacing"][0]
        s = ndi.map_coordinates(suv[kp], [(Y - mp["ipp"][kp][1]) / mp["spacing"][0],
                                          (X - mp["ipp"][kp][0]) / mp["spacing"][1]], order=1, mode="constant")
        grau = kt.window(c, 40, 400).astype(np.float32) / 255
        v = np.clip(s / b["suv_max"], 0, 1)
        farbe = np.stack([np.clip(v * 3, 0, 1), np.clip(v * 3 - 1, 0, 1), np.clip(v * 3 - 2, 0, 1)], -1)
        alpha = (np.clip((s - 1.0) / (b["suv_max"] * 0.5), 0, 1) * 0.6)[..., None]
        rgb = (np.stack([grau] * 3, -1) * (1 - alpha) + farbe * alpha) * 255
        y0, y1, x0, x1 = _koerper_box(c, -500)
        rgb = radiologisch(rgb[y0:y1, x0:x1].astype(np.uint8), mc)
        f = _faktor(*rgb.shape[:2])
        img = Image.fromarray(rgb).resize((rgb.shape[1] * f, rgb.shape[0] * f), Image.LANCZOS)
        bearb = (f"PET/CT-Fusion aus DICOM: CT (Serie „{rc.SeriesDescription}“, axiale Schicht {kc + 1} von "
                 f"{ct.shape[0]}, Fenster W400/L40) mit überlagerter PET (SUV, Körpergewicht; Farbskala "
                 f"schwarz-rot-gelb-weiß, SUV 0–{b['suv_max']:g}, Transparenz ab SUV 1; PET-Schicht {kp + 1} von "
                 f"{suv.shape[0]}, auf das CT-Raster interpoliert), radiologische Orientierung, auf den Körper "
                 f"zugeschnitten" + (f", {f}-fach vergrößert (Lanczos)" if f > 1 else ""))
        return img, bearb, rc
    raise ValueError(art)


def cmd_vorschau(ids=None):
    pfade = []
    for b in BILDER:
        if ids and b["id"] not in ids:
            continue
        img, bearb, r = render_bild(b)
        p = kt.save_png(img, STAGE / f"TCIA_{b['id']}.png")
        print(p.name, img.size, "|", bearb, flush=True)
        pfade.append(p)
    INTERN.mkdir(parents=True, exist_ok=True)
    kt.contact_sheet(pfade, INTERN / "k_final.jpg", cols=4, cell=420)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "vorschau":
    cmd_vorschau(sys.argv[2:])


# =========================================================================== Manifest
KOLLEKTION = {   # IDC collection_id -> (Name, Titel der Datenquelle laut IDC collections_index)
    "lidc_idri": ("LIDC-IDRI", "Data From LIDC-IDRI"),
    "remind": ("ReMIND", "The Brain Resection Multimodal Imaging Database (ReMIND)"),
    "vestibular_schwannoma_seg": ("Vestibular-Schwannoma-SEG", "Segmentation of Vestibular Schwannoma from Magnetic "
                                  "Resonance Imaging: An Open Annotated Dataset and Baseline Algorithm"),
    "hcc_tace_seg": ("HCC-TACE-Seg", "Multimodality annotated HCC cases with and without advanced imaging "
                     "segmentation"),
    "colorectal_liver_metastases": ("Colorectal-Liver-Metastases", "Preoperative CT and Survival Data for Patients "
                                    "Undergoing Resection of Colorectal Liver Metastases"),
    "c4kc_kits": ("C4KC-KiTS", "C4KC KiTS Challenge Kidney Tumor Segmentation Dataset"),
    "adrenal_acc_ki67_seg": ("Adrenal-ACC-Ki67-Seg", "Voxel-level segmentation of pathologically-proven "
                             "Adrenocortical carcinoma with Ki-67 expression (Adrenal-ACC-Ki67-Seg)"),
    "spine_mets_ct_seg": ("Spine-Mets-CT-SEG", "Spine metastatic bone cancer: pre and post radiotherapy CT "
                          "(Spine-Mets-CT-SEG)"),
    "cbis_ddsm": ("CBIS-DDSM", "Curated Breast Imaging Subset of Digital Database for Screening Mammography "
                  "(CBIS-DDSM)"),
    "fdg_pet_ct_lesions": ("FDG-PET-CT-Lesions", "A whole-body FDG-PET/CT dataset with manually annotated tumor "
                           "lesions"),
}
ZIT_LIDC_SEG = (" – Annotationen: Standardized representation of the TCIA LIDC-IDRI annotations using DICOM "
                "[Data set]. The Cancer Imaging Archive. doi:10.7937/TCIA.2018.h7umfurq")
HINWEIS_ALLG = ("Aus DICOM gerendert (8 bit; Fensterung, Zuschnitt und Skalierung durch Klinik Trainer); Serie über "
                "NCI Imaging Data Commons (Datenversion v25) bezogen, Lizenz je Serie laut IDC-Index geprüft.")
GEPRUEFT = "Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"

PATIENT = {
    "lidc0377": "keine Angaben zu Alter und Geschlecht im Datensatz",
    "remind113": "weiblich, 50 Jahre",
    "vs010": "männlich, 70 Jahre",
    "hcc059": "83 Jahre (Geschlecht im Datensatz nur numerisch kodiert); Leberzirrhose, Child-Pugh A",
    "crlm1113": "männlich, 63 Jahre",
    "kits026": "männlich, 56 Jahre (bei Nephrektomie)",
    "acc042": "männlich, 67 Jahre",
    "spine10543": "männlich, 74 Jahre; Prostatakarzinom",
    "cbis_m039": "keine Angaben im Datensatz (Screening-Mammographie)",
    "cbis_c445": "keine Angaben im Datensatz (Screening-Mammographie)",
    "fdg_ad7c": "weiblich, 23 Jahre",
    "hcc013": "61 Jahre (Geschlecht im Datensatz nur numerisch kodiert); Leberzirrhose, Child-Pugh A, keine Virushepatitis",
    "hcc038": "71 Jahre (Geschlecht im Datensatz nur numerisch kodiert); Leberzirrhose, Child-Pugh A, keine Virushepatitis",
    "hcc052": "63 Jahre (Geschlecht im Datensatz nur numerisch kodiert); Leberzirrhose, Child-Pugh A, keine Virushepatitis",
    "fdg_db3d": "männlich, 18 Jahre",
    "fdg_9ffd": "männlich, 40 Jahre",
    "fdg_ea6c": "männlich, 30 Jahre",
}
LABEL = {
    "hcc013": ("HCC-TACE-Seg-Klinikdaten: pathology „Moderately differentiated“, evidence_of_cirh 1, CPS A, BCLC Stage-B, "
               "tr_size 5,5 cm, multinodular, AFP 6,2; SEG: Liver, Mass, Portal vein, Abdominal aorta"),
    "hcc038": ("HCC-TACE-Seg-Klinikdaten: pathology „NOT STATED“, evidence_of_cirh 1, CPS A, BCLC Stage-B, tr_size 7 cm, "
               "multinodular, AFP 7,6; SEG: Liver, Mass, Portal vein, Abdominal aorta"),
    "hcc052": ("HCC-TACE-Seg-Klinikdaten: pathology „Well differentiated“, evidence_of_cirh 1, CPS A, BCLC Stage-C, "
               "tr_size 7,4 cm, multinodular, AFP 61; SEG: Liver, Mass, Portal vein, Abdominal aorta"),
    "fdg_db3d": ("FDG-PET-CT-Lesions-Klinikdaten: diagnosis LYMPHOMA; SEG „Tissue“ = manuell segmentierte Tumorläsionen "
                 "(9 Komponenten, zusammen ca. 90 ml, SUVmax ca. 18)"),
    "fdg_9ffd": ("FDG-PET-CT-Lesions-Klinikdaten: diagnosis LYMPHOMA; SEG „Tissue“ = manuell segmentierte Tumorläsionen "
                 "(13 Komponenten, zusammen ca. 17 ml, SUVmax ca. 24)"),
    "fdg_ea6c": ("FDG-PET-CT-Lesions-Klinikdaten: diagnosis LYMPHOMA; SEG „Tissue“ = manuell segmentierte Tumorläsion "
                 "(eine Läsion von ca. 29 ml im Oberbauch, SUVmax ca. 9)"),
    "lidc0377": ("LIDC-Diagnosedaten (Patientenebene): Diagnose 2 = maligne, primäres Lungenkarzinom; Methode 3 = "
                 "chirurgische Resektion; Anmerkung „LUL adeno CA Stage 1A“. Läsion „Nodule 1“ von 4 Radiologen "
                 "segmentiert (DICOM SEG)"),
    "remind113": ("ReMIND-Klinikdaten: Glioblastom, WHO-Grad 4, rechts frontal, Kontrastmittelanreicherung ja; "
                  "SEG „tumor seg“ (präoperatives Tumorvolumen ca. 71 ml)"),
    "vs010": "Vestibularisschwannom (Kollektion), RTSTRUCT „tv“ = Tumorvolumen (ca. 8 ml)",
    "hcc059": ("HCC-TACE-Seg-Klinikdaten: pathology „Well differentiated“, evidence_of_cirh 1, CPS A, BCLC Stage-B, "
               "tr_size 9,2 cm, uninodular, AFP 5,1; SEG: Liver, Mass, Portal vein, Abdominal aorta"),
    "crlm1113": "Kollektion: kolorektale Lebermetastasen vor Resektion; SEG: Liver, Liver Remnant, Hepatic, Portal, "
                "Tumor_1, Tumor_2, Tumor_3",
    "kits026": ("C4KC-KiTS-Klinikdaten: tumor_histologic_subtype clear_cell_rcc, ISUP-Grad 3, pT2a N0 M0, "
                "tumor_necrosis TRUE, radiographic_size 9,2 cm, pathologic_size 7,9 cm; SEG: Kidney, Mass"),
    "acc042": "Kollektion: histologisch gesichertes adrenokortikales Karzinom (Ki-67); SEG: Mass",
    "spine10543": ("Spine-Mets-CT-SEG-Klinikdaten: Primärtumor Prostata, blastische Läsionen in BWK 3, 4, 5, 7, 8 "
                   "und LWK 2, 3; SEG: Wirbelkörper T1–L3"),
    "cbis_m039": ("CBIS-DDSM mass_case_description: abnormality mass, mass_shape IRREGULAR, mass_margins "
                  "SPICULATED, assessment 5, pathology MALIGNANT, breast_density 2, subtlety 5"),
    "cbis_c445": ("CBIS-DDSM calc_case_description: calc_type FINE_LINEAR_BRANCHING, calc_distribution SEGMENTAL, "
                  "assessment 5, pathology MALIGNANT, breast_density 2, subtlety 5"),
    "fdg_ad7c": ("FDG-PET-CT-Lesions-Klinikdaten: diagnosis LYMPHOMA; SEG „Tissue“ = manuell segmentierte "
                 "Tumorläsionen (74 Komponenten, zusammen ca. 906 ml)"),
}

T = {}
T["LIDC-IDRI-0377_ct_axial"] = dict(
    fachgebiet="Radiologie; Pneumologie; Thoraxchirurgie",
    modalitaet="CT Thorax, kontrastverstärkt, axial, Lungenfenster W1500/L-600",
    modalitaet_kurz="CT-Thorax", koerperregion="Thorax, Höhe des Aortenbogens",
    befund_kurz="Lungenrundherd",
    titel="Lungenrundherd im linken Oberlappen – CT",
    diagnose=("Lungenadenokarzinom im linken Oberlappen, Stadium IA (LIDC-Diagnosedaten: primäres Lungenkarzinom, "
              "durch chirurgische Resektion gesichert)"),
    beschreibung=(
        "Axiale kontrastverstärkte CT des Thorax im Lungenfenster auf Höhe des Aortenbogens, radiologische Darstellung "
        "(Patient rechts = Bildseite links). Im dorsalen linken Oberlappen, an den großen Lappenspalt (Fissura "
        "obliqua) angrenzend, liegt ein solider, lobulierter Rundherd von etwa 1,8 × 1,3 cm mit leicht "
        "unregelmäßiger, feinspikulierter Begrenzung. Das übrige Lungenparenchym ist auf dieser Schicht beidseits "
        "regelrecht belüftet, ohne weitere Herde, Infiltrate oder Pleuraerguss. Trachea frei, mediastinale Gefäße "
        "kontrastiert."),
    lernhinweise=(
        "Ein solider Rundherd über 8 mm mit lobulierter oder spikulierter Kontur ist hochgradig malignitätsverdächtig "
        "(Fleischner-Empfehlungen, Lung-RADS); Abklärung durch PET-CT, Biopsie oder Resektion. Rundherde immer mit "
        "Voraufnahmen auf Wachstum vergleichen und die Lage nach Lappen und Segment angeben."))
T["LIDC-IDRI-0377_ct_axial_markiert"] = dict(
    T["LIDC-IDRI-0377_ct_axial"], titel="Lungenrundherd im linken Oberlappen – Herd markiert",
    farbschluessel=("gelb = Konsenskontur des Rundherds (Voxel, die mindestens 2 der 4 begutachtenden Radiologen im "
                    "LIDC-Leseprozess segmentiert haben)"))
T["ReMIND-113_t1km_axial"] = dict(
    fachgebiet="Radiologie; Neuroradiologie; Neurochirurgie",
    modalitaet="MRT Kopf, T1-gewichtet 3D nach Gadolinium (T1-KM), axial",
    modalitaet_kurz="MRT-Kopf", koerperregion="Gehirn, Höhe der Seitenventrikel und der Inselregion",
    befund_kurz="Glioblastom",
    titel="Glioblastom rechts frontotemporal – MRT T1 mit Kontrastmittel",
    diagnose="Glioblastom, WHO-Grad 4, rechts frontal (ReMIND-Klinikdaten), präoperative MRT",
    beschreibung=(
        "Axiale T1-gewichtete 3D-MRT nach Gadoliniumgabe vor der Tumorresektion, radiologische Darstellung (Patient "
        "rechts = Bildseite links). Rechts frontotemporal mit Ausdehnung bis an die Inselregion liegt eine große, "
        "polyzyklische Raumforderung mit kräftiger, girlandenförmiger, unregelmäßig dicker Randanreicherung um "
        "zentrale, nicht anreichernde Nekrosen; das Tumorvolumen beträgt laut Segmentierung ca. 71 ml. Der rechte "
        "Seitenventrikel ist komprimiert, die Mittellinie ist nach links verlagert. Die linke Hemisphäre ist "
        "unauffällig."),
    lernhinweise=(
        "Das Glioblastom ist der häufigste maligne hirneigene Tumor des Erwachsenen; typisch sind Randanreicherung "
        "mit zentraler Nekrose, perifokales Ödem und Raumforderungseffekt. Differenzialdiagnosen: Metastase, "
        "Abszess (Diffusionsrestriktion), Lymphom. Die präoperative 3D-T1-KM dient der Neuronavigation."))
T["ReMIND-113_flair_axial"] = dict(
    T["ReMIND-113_t1km_axial"],
    modalitaet="MRT Kopf, T2-FLAIR (2D), axial",
    titel="Glioblastom rechts frontotemporal – MRT FLAIR mit Ödem",
    beschreibung=(
        "Axiale T2-FLAIR-Aufnahme derselben Patientin vor der Operation (Schichtdicke 7 mm), radiologische "
        "Darstellung. Um die rechts frontotemporal gelegene, inhomogene Tumorformation mit zentral gemischtem Signal "
        "zeigt sich eine ausgedehnte FLAIR-Hyperintensität des Marklagers (vasogenes Ödem bzw. nicht anreichernde "
        "Tumorinfiltration), die bis an den Seitenventrikel reicht. Raumforderungseffekt mit Kompression des rechten "
        "Seitenventrikels und Mittellinienverlagerung nach links. Linke Hemisphäre mit regelrechtem Signal von Rinde "
        "und Marklager."),
    lernhinweise=(
        "Die FLAIR-Hyperintensität zeigt beim Glioblastom Ödem und infiltrierende Tumorzellen jenseits der "
        "Kontrastmittelanreicherung – relevant für Resektionsausmaß, Bestrahlungsplanung und die Verlaufsbeurteilung "
        "nach den RANO-Kriterien."))
T["VS-SEG-010_t1km_axial"] = dict(
    fachgebiet="Radiologie; Neuroradiologie; HNO-Heilkunde; Neurochirurgie",
    modalitaet="MRT Kopf, T1-gewichtete 3D-Gradientenecho-Sequenz nach Gadolinium, axial",
    modalitaet_kurz="MRT-Kopf", koerperregion="Hintere Schädelgrube, Kleinhirnbrückenwinkel und Felsenbein",
    befund_kurz="Vestibularisschwannom",
    titel="Vestibularisschwannom (Akustikusneurinom) im rechten Kleinhirnbrückenwinkel – MRT T1 mit KM",
    diagnose="Vestibularisschwannom rechts (Planungs-MRT vor Gamma-Knife-Radiochirurgie, Tumorvolumen ca. 8 ml)",
    beschreibung=(
        "Axiale kontrastverstärkte T1-gewichtete 3D-MRT (Planungsuntersuchung für die Radiochirurgie), Ausschnitt "
        "der hinteren Schädelgrube, radiologische Darstellung. Im rechten Kleinhirnbrückenwinkel liegt eine etwa "
        "2,6 × 2,5 cm große, rundliche, inhomogen kontrastmittelanreichernde Raumforderung, die dem Porus acusticus "
        "internus breitbasig anliegt. Sie pelottiert die rechte Seite von Pons und Kleinhirnhemisphäre und "
        "deformiert den vierten Ventrikel. Der linke Kleinhirnbrückenwinkel ist frei."),
    lernhinweise=(
        "Das Vestibularisschwannom ist der häufigste Tumor des Kleinhirnbrückenwinkels (ca. 80 %); typisch sind die "
        "Ausdehnung in den inneren Gehörgang („Eistüte“) sowie einseitige Hörminderung und Tinnitus. "
        "Differenzialdiagnose Meningeom: breitbasig duraständig, oft mit „dural tail“, ohne Aufweitung des "
        "Gehörgangs."))
T["VS-SEG-010_t2_axial"] = dict(
    T["VS-SEG-010_t1km_axial"],
    modalitaet="MRT Kopf, stark T2-gewichtete 3D-Sequenz (CISS), axial",
    titel="Vestibularisschwannom im rechten Kleinhirnbrückenwinkel – MRT T2 (CISS)",
    beschreibung=(
        "Axiale stark T2-gewichtete 3D-CISS-Aufnahme (1,5 mm) desselben Patienten, Ausschnitt der hinteren "
        "Schädelgrube, radiologische Darstellung. Der Liquor in den Zisternen und im vierten Ventrikel ist hell; "
        "darin grenzt sich die rechtsseitige Raumforderung im Kleinhirnbrückenwinkel als inhomogene, überwiegend "
        "signalarme Struktur mit kleinen zystischen, hellen Anteilen ab. Sie liegt dem Felsenbein am Porus "
        "acusticus internus an und pelottiert Pons und Kleinhirn; die linke Kleinhirnbrückenwinkelzisterne ist "
        "frei und liquorgefüllt."),
    lernhinweise=(
        "Hochaufgelöste T2-Sequenzen (CISS/FIESTA) zeigen Hirnnerven und kleine intrakanalikuläre Tumoren im hellen "
        "Liquor auch ohne Kontrastmittel und eignen sich zur Abklärung einer asymmetrischen Schwerhörigkeit. Zystische "
        "Anteile sind bei größeren Schwannomen häufig."))
T["HCC_059_ct_arteriell_axial"] = dict(
    fachgebiet="Radiologie; Hepatologie; Onkologie",
    modalitaet="CT Abdomen, kontrastverstärkt, arterielle Phase, axial, Weichteilfenster W400/L40",
    modalitaet_kurz="CT-Abdomen", koerperregion="Oberbauch, Höhe der Nierenhili und des kaudalen rechten Leberlappens",
    befund_kurz="Hepatozelluläres Karzinom",
    titel="Hepatozelluläres Karzinom – arterielle Phase mit Hypervaskularisation",
    diagnose=("Hepatozelluläres Karzinom (histologisch gut differenziert) bei Leberzirrhose, Child-Pugh A, "
              "BCLC-Stadium B (Klinikdaten HCC-TACE-Seg)"),
    beschreibung=(
        "Axiale CT in arterieller Kontrastmittelphase (Aorta kräftig kontrastiert, kortikomedulläre Differenzierung "
        "der Nieren), radiologische Darstellung. Im kaudalen rechten Leberlappen (Segment V/VI) liegt eine etwa "
        "8 × 8 cm große, rundliche, gut abgegrenzte Raumforderung mit inhomogener, mosaikartiger arterieller "
        "Hyperanreicherung (Median ca. 70 HU gegenüber ca. 55 HU im Leberparenchym). Die Raumforderung wölbt die "
        "Leberkontur vor; das übrige Lebergewebe ist in dieser Phase nur gering kontrastiert. Nieren, Pankreas, "
        "Darmschlingen und Gefäße im Bild ohne weitere Auffälligkeiten."),
    lernhinweise=(
        "In der Zirrhoseleber wird das HCC nichtinvasiv diagnostiziert (LI-RADS 5): arterielle Hyperanreicherung, "
        "Washout in der portalvenösen bzw. späten Phase und anreichernde Kapsel. Deshalb ist eine mehrphasige CT "
        "oder MRT erforderlich – vergleiche die portalvenöse Aufnahme derselben Schicht."))
T["HCC_059_ct_portalvenoes_axial"] = dict(
    T["HCC_059_ct_arteriell_axial"],
    modalitaet="CT Abdomen, kontrastverstärkt, portalvenöse Phase, axial, Weichteilfenster W400/L40",
    titel="Hepatozelluläres Karzinom – portalvenöse Phase mit Washout",
    beschreibung=(
        "Dieselbe Schichtposition in portalvenöser Phase (Pfortaderäste kontrastiert, Nieren gleichmäßig "
        "kontrastiert), radiologische Darstellung. Die etwa 8 × 8 cm große Raumforderung im kaudalen rechten "
        "Leberlappen ist jetzt gegenüber dem stärker kontrastierten Leberparenchym relativ hypodens (Washout; Median "
        "ca. 112 HU gegenüber ca. 121 HU) und zeigt einen teilweise abgrenzbaren, anreichernden Randsaum im Sinne "
        "einer Kapsel. Das Tumorinnere bleibt mosaikartig inhomogen."),
    lernhinweise=(
        "Washout bezeichnet die relative Hypodensität einer Läsion gegenüber dem Leberparenchym in der portalvenösen "
        "oder späten Phase nach arterieller Hyperanreicherung; zusammen mit einer Kapsel ist es ein Hauptkriterium "
        "des HCC. Erst der Vergleich beider Phasen erlaubt die Diagnose."))
T["CRLM-CT-1113_ct_axial"] = dict(
    fachgebiet="Radiologie; Viszeralchirurgie; Onkologie",
    modalitaet="CT Abdomen, kontrastverstärkt, portalvenöse Phase, axial, Weichteilfenster W400/L40",
    modalitaet_kurz="CT-Abdomen", koerperregion="Oberbauch, kranialer Leberanteil (Leberkuppe)",
    befund_kurz="Lebermetastasen",
    titel="Lebermetastasen eines kolorektalen Karzinoms – CT portalvenös",
    diagnose="Kolorektale Lebermetastasen (präoperative CT vor Leberresektion)",
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs in portalvenöser Phase, radiologische Darstellung. Im rechten "
        "Leberlappen (Segmente VII/VIII) liegt eine große, unscharf begrenzte, inhomogen hypodense Raumforderung von "
        "etwa 9 × 9 cm mit dichterem Randsaum. Zusätzlich findet sich im ventralen linken Leberlappen ein kleiner, "
        "etwa 1 cm großer hypodenser Herd als weitere Metastase. Das übrige Leberparenchym ist homogen kontrastiert; "
        "Magen, Milz und Aorta sind angeschnitten, dorsal beidseits die Lungenbasen."),
    lernhinweise=(
        "Kolorektale Lebermetastasen sind in der portalvenösen Phase typischerweise hypodens, oft mit randständiger "
        "Anreicherung (Schießscheibenmuster). Für die Resektionsplanung müssen alle Herde erfasst werden – kleine "
        "Läsionen werden leicht übersehen; ergänzend MRT mit leberspezifischem Kontrastmittel."))
T["CRLM-CT-1113_ct_axial_markiert"] = dict(
    T["CRLM-CT-1113_ct_axial"], titel="Lebermetastasen eines kolorektalen Karzinoms – Metastasen markiert",
    farbschluessel=("rot = Metastasen laut Original-Segmentierung (Segmente „Tumor_1“ bis „Tumor_3“; auf dieser "
                    "Schicht die große Läsion rechts und der kleine Herd links ventral)"))
T["KiTS-00026_ct_axial"] = dict(
    fachgebiet="Radiologie; Urologie; Onkologie",
    modalitaet="CT Abdomen, kontrastverstärkt, arterielle (kortikomedulläre) Phase, axial, Weichteilfenster W400/L40",
    modalitaet_kurz="CT-Abdomen", koerperregion="Mittelbauch, Höhe der Nierenhili",
    befund_kurz="Nierenzellkarzinom",
    titel="Klarzelliges Nierenzellkarzinom rechts – CT arterielle Phase",
    diagnose=("Klarzelliges Nierenzellkarzinom der rechten Niere, ISUP-Grad 3, pT2a N0 M0, mit Tumornekrose "
              "(radikale Nephrektomie); zusätzlich wasseräquivalente Zyste"),
    beschreibung=(
        "Axiale CT in arterieller (kortikomedullärer) Phase, radiologische Darstellung. Von der rechten Niere geht "
        "nach lateral eine etwa 7 × 8 cm große, exophytische Raumforderung aus, die kräftig und sehr inhomogen "
        "Kontrastmittel aufnimmt und zentral nicht anreichernde, nekrotische Areale enthält. Medial davon liegt eine "
        "glatt begrenzte, homogen wasseräquivalente Struktur von etwa 5 cm (ca. 5 HU, Zyste). Die linke Niere zeigt "
        "eine regelrechte kortikomedulläre Differenzierung; Aorta, V. cava inferior und Darmschlingen im Bild "
        "unauffällig."),
    lernhinweise=(
        "Das klarzellige Nierenzellkarzinom ist typischerweise hypervaskulär mit kräftiger, heterogener arterieller "
        "Anreicherung und Nekrosen. Eine solide, anreichernde Nierenraumforderung (Dichteanstieg über 20 HU) ist "
        "malignitätsverdächtig, einfache Zysten (Bosniak I) sind wasseräquivalent ohne Anreicherung. Beim Staging "
        "V. renalis und V. cava inferior auf Tumorthromben prüfen."))
T["KiTS-00026_ct_axial_markiert"] = dict(
    T["KiTS-00026_ct_axial"], titel="Klarzelliges Nierenzellkarzinom rechts – Niere und Tumor markiert",
    farbschluessel=("gelb = Niere (Segment „Kidney“, schließt die Zyste ein), rot = Tumor (Segment „Mass“, "
                    "Tumorvolumen ca. 231 ml)"))
T["Adrenal_Ki67_Seg_042_ct_axial"] = dict(
    fachgebiet="Radiologie; Endokrinologie; Onkologie",
    modalitaet="CT Abdomen, kontrastverstärkt (venöse Phase), axial, Weichteilfenster W400/L40",
    modalitaet_kurz="CT-Abdomen", koerperregion="Oberbauch, Höhe von Leber, Pankreas und linker Niere",
    befund_kurz="Nebennierenrindenkarzinom",
    titel="Großes Nebennierenrindenkarzinom rechts – CT",
    diagnose="Adrenokortikales Karzinom (Nebennierenrindenkarzinom) rechts, histologisch gesichert",
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs, radiologische Darstellung. Rechts suprarenal im "
        "Retroperitoneum liegt eine sehr große, etwa 11 × 12 cm messende, lobulierte Raumforderung mit inhomogener "
        "Kontrastierung, hypodensen nekrotischen Anteilen und punkt- bis streifenförmigen hyperdensen Anteilen "
        "(Tumorgefäße bzw. Verkalkungen). Sie liegt dorsal der Leber, reicht bis an V. cava inferior und Wirbelsäule "
        "heran und verdrängt die angrenzenden Organe. Linke Niere, Milz und Pankreas sind regelrecht abgebildet, die "
        "Aorta ist kontrastiert."),
    lernhinweise=(
        "Nebennierenraumforderungen über 4–6 cm mit Inhomogenität, Nekrosen, Verkalkungen und unscharfer Begrenzung "
        "sprechen für ein Nebennierenrindenkarzinom; Adenome sind klein, homogen und fettreich (nativ unter 10 HU). "
        "Der Proliferationsindex Ki-67 ist ein wichtiger Prognosefaktor des ACC."))
T["Spine-10543_ct_sagittal"] = dict(
    fachgebiet="Radiologie; Onkologie; Urologie; Orthopädie",
    modalitaet="CT (Bestrahlungsplanungs-CT), sagittale Rekonstruktion, Knochenfenster W2000/L500",
    modalitaet_kurz="CT-Wirbelsäule",
    koerperregion="Brust- und obere Lendenwirbelsäule (BWK 1 bis LWK 3), Mittellinie",
    befund_kurz="Osteoblastische Metastasen",
    titel="Osteoblastische Wirbelkörpermetastasen bei Prostatakarzinom – CT sagittal",
    diagnose=("Osteoblastische (sklerotische) Wirbelsäulenmetastasen eines Prostatakarzinoms (Klinikdaten: "
              "blastische Läsionen in BWK 3, 4, 5, 7, 8 sowie LWK 2 und 3)"),
    beschreibung=(
        "Sagittale Rekonstruktion in der Mittellinie aus einem Dünnschicht-CT (0,5 mm) im Knochenfenster; ventral "
        "links, kranial oben. Die Wirbelkörper BWK 3 und BWK 4 sind nahezu vollständig sklerosiert und erscheinen "
        "homogen dicht („Elfenbeinwirbel“; mediane Dichte laut Wirbelsegmentierung ca. 980 bzw. 660 HU gegenüber "
        "ca. 200 HU in unauffälligen Wirbelkörpern). Weitere fleckige Sklerosierungen in Brustwirbelkörpern sowie "
        "eine ausgedehnte Sklerose des kaudal angeschnittenen LWK 3; die Wirbelkörperhöhen sind erhalten. Ventral "
        "sind Sternum, Trachea und Mediastinum, kaudal der luftgefüllte Magen angeschnitten."),
    lernhinweise=(
        "Osteoblastische Knochenmetastasen sind typisch für das Prostatakarzinom; Differenzialdiagnosen des "
        "Elfenbeinwirbels sind Morbus Paget (vergrößerter Wirbel mit Rahmenstruktur) und Lymphom. Für das Staging "
        "eignen sich Skelettszintigraphie bzw. PSMA-PET; sklerotische Metastasen frakturieren seltener als "
        "osteolytische."))
T["CBIS-DDSM_P00039_rechts_CC"] = dict(
    fachgebiet="Radiologie; Gynäkologie (Senologie)",
    modalitaet="Mammographie (digitalisierte Film-Mammographie), kraniokaudale Aufnahme (CC) rechts",
    modalitaet_kurz="Mammographie", koerperregion="Rechte Brust (Mamma)",
    befund_kurz="Mammakarzinom",
    titel="Spikulierter Herdbefund der rechten Brust – Mammographie CC",
    diagnose=("Maligner Herdbefund der rechten Brust (Mammakarzinom); CBIS-DDSM: Form irregulär, Rand spikuliert, "
              "BI-RADS 5, Pathologie maligne"),
    beschreibung=(
        "Kraniokaudale Mammographie der rechten Brust (digitalisierter Film, eingebrannter Seitenmarker „RCC“). Das "
        "Drüsengewebe ist von zerstreuten fibroglandulären Verdichtungen durchsetzt (Dichtekategorie 2 laut "
        "Datensatz). Im unteren Bildabschnitt, mamillennah, liegt ein dichter, irregulär geformter Herdbefund mit "
        "strahlenförmigen, spikulierten Ausläufern in das umgebende Fettgewebe. Haut und Mamille sind nicht "
        "eingezogen erkennbar; keine weiteren Herde."),
    lernhinweise=(
        "Ein irregulärer Herd mit spikuliertem Rand ist das klassische mammographische Zeichen des invasiven "
        "Karzinoms (BI-RADS 5, Malignitätswahrscheinlichkeit über 95 %). Jeder Befund wird in zwei Ebenen (CC und "
        "MLO) lokalisiert und durch Ultraschall und Stanzbiopsie abgeklärt."))
T["CBIS-DDSM_P00039_rechts_MLO"] = dict(
    T["CBIS-DDSM_P00039_rechts_CC"],
    modalitaet="Mammographie (digitalisierte Film-Mammographie), mediolateral-oblique Aufnahme (MLO) rechts",
    titel="Spikulierter Herdbefund der rechten Brust – Mammographie MLO",
    beschreibung=(
        "Mediolateral-oblique Mammographie derselben Brust (digitalisierter Film, eingebrannter Seitenmarker „RMLO“); "
        "oben im Bild ist der M. pectoralis major angeschnitten. Im kaudalen Drüsenkörper liegt der aus der "
        "CC-Aufnahme bekannte dichte, irreguläre Herdbefund mit spikulierten Ausläufern; darüber zerstreutes "
        "fibroglanduläres Gewebe. Die Axilla ist ohne auffällige Lymphknoten abgebildet."),
    lernhinweise=(
        "Die MLO-Aufnahme erfasst als einzige Ebene auch den axillären Ausläufer und den oberen äußeren Quadranten "
        "vollständig; ein Herd muss in beiden Ebenen nachweisbar sein (Triangulation). Kriterien für eine gute "
        "MLO-Aufnahme: Pektoralis bis auf Höhe der Mamille sichtbar, Umschlagfalte abgebildet."))
T["CBIS-DDSM_P00445_links_MLO_Ausschnitt"] = dict(
    fachgebiet="Radiologie; Gynäkologie (Senologie)",
    modalitaet="Mammographie (digitalisierte Film-Mammographie), MLO links, Detailausschnitt",
    modalitaet_kurz="Mammographie", koerperregion="Linke Brust (Mamma)",
    befund_kurz="Mikroverkalkungen",
    titel="Fein-lineare, verzweigte Mikroverkalkungen – Mammographie-Ausschnitt",
    diagnose=("Maligne Mikroverkalkungen der linken Brust (CBIS-DDSM: Typ fein-linear verzweigt, segmentale "
              "Verteilung, BI-RADS 5, Pathologie maligne)"),
    beschreibung=(
        "Vom Datensatz bereitgestellter Detailausschnitt in Originalauflösung aus der MLO-Aufnahme der linken Brust. "
        "In einem segmentalen, entlang des Gangsystems ausgerichteten Areal liegen zahlreiche feine, unterschiedlich "
        "große Mikroverkalkungen; neben punktförmigen finden sich fein-lineare und verzweigte, Y- und V-förmige "
        "Formen, die dem Verlauf der Milchgänge folgen. Im Hintergrund fibroglanduläres Gewebe mit streifigen "
        "Bindegewebszügen und Gefäßen."),
    lernhinweise=(
        "Fein-lineare bzw. fein-linear verzweigte Verkalkungen in segmentaler oder linearer Verteilung entsprechen "
        "Verkalkungen in tumorbefüllten Milchgängen (typisch für DCIS) und sind BI-RADS 5. Abklärung durch "
        "Vergrößerungsmammographie und Vakuumbiopsie mit Präparatradiographie."))
T["FDG-PET-CT_ad7cd4a9d2_pet_mip_koronar"] = dict(
    fachgebiet="Nuklearmedizin; Radiologie; Hämatologie und Onkologie",
    modalitaet="FDG-PET (Ganzkörper), koronare Maximumintensitätsprojektion (MIP)",
    modalitaet_kurz="PET-CT", koerperregion="Rumpf von der unteren Halsregion bis zu den Oberschenkeln",
    befund_kurz="Malignes Lymphom",
    titel="Malignes Lymphom in der FDG-PET – koronare MIP",
    diagnose=("Malignes Lymphom (Datensatz-Diagnose „LYMPHOMA“, Subtyp nicht angegeben) mit ausgedehntem "
              "Lymphknotenbefall oberhalb des Zwerchfells"),
    beschreibung=(
        "Koronare Maximumintensitätsprojektion einer Ganzkörper-FDG-PET in invertierter Graustufendarstellung (dunkel "
        "= hohe Glukoseaufnahme, SUV 0–10; Patient rechts = Bildseite links, Arme über dem Kopf). Zahlreiche "
        "intensiv FDG-avide, teils konfluierende Lymphknoten supraklavikulär beidseits und im oberen Mediastinum "
        "sowie einzelne Herde axillär rechts und paravertebral im Thorax. Physiologische Aufnahme im linksventrikulären "
        "Myokard (großer dunkler Fleck links), in den Nieren mit Ausscheidung über die Harnwege in die Harnblase "
        "sowie diffus im Knochenmark von Wirbelsäule und Becken; Leber und Milz mit geringer Hintergrundaktivität. "
        "Die Kopfregion wurde im Datensatz zur Anonymisierung entfernt (weiße Fläche oberhalb der Schultern)."),
    lernhinweise=(
        "Die FDG-PET/CT ist Standard für Staging und Therapieansprechen FDG-avider Lymphome (Lugano-Klassifikation, "
        "Deauville-Skala im Vergleich zu Mediastinum und Leber). Physiologische Speicherorte – Gehirn, Herz, Nieren, "
        "Harnwege, Darm, braunes Fett, Knochenmark – müssen von Lymphommanifestationen unterschieden werden."))
T["FDG-PET-CT_ad7cd4a9d2_petct_axial"] = dict(
    T["FDG-PET-CT_ad7cd4a9d2_pet_mip_koronar"],
    modalitaet="FDG-PET/CT, fusionierte axiale Schicht (CT im Weichteilfenster mit PET-Farbüberlagerung)",
    koerperregion="Oberer Thorax, Höhe des oberen Mediastinums und der Axillae",
    titel="Malignes Lymphom – PET/CT-Fusion mit mediastinaler Lymphommasse",
    beschreibung=(
        "Axiale PET/CT-Fusion auf Höhe des oberen Mediastinums (CT im Weichteilfenster, PET als Farbskala "
        "schwarz-rot-gelb-weiß, SUV 0–8), radiologische Darstellung mit über den Kopf gelagerten Armen. Rechts "
        "paratracheal im oberen Mediastinum liegt eine große Weichteilmasse mit intensiver FDG-Aufnahme "
        "(Lymphomkonglomerat; SUVmax laut Segmentierung ca. 26); vermehrte Speicherung auch im übrigen vorderen "
        "Mediastinum. Zusätzlich FDG-avide Lymphknoten axillär rechts und ein kleiner Herd an der rechten dorsalen "
        "Thoraxwand. Trachea frei, Lungen ohne fokale Speicherung."),
    lernhinweise=(
        "Die Fusion verbindet Stoffwechselinformation (PET) mit exakter Lokalisation (CT): Erst so lassen sich "
        "speichernde Lymphknoten von physiologischer Aufnahme (z. B. Thymus, braunes Fett, Muskulatur) abgrenzen. "
        "Mediastinale „bulky disease“ ist beim Hodgkin-Lymphom ein Risikofaktor und beeinflusst die Therapie."))


def _original_id(b, r, name, bearb, zusatz):
    """Kollektion / Patient / verwendete Serie(n) (Bildposition)."""
    pos = ""
    if b["art"] == "schicht":
        pos = re.search(r"axiale Schicht \d+ von \d+", bearb).group(0)
    elif b["art"] == "sagittal":
        pos = f"sagittale Rekonstruktion, Bildspalte x={b['x']} der axialen Serie"
    elif b["art"] == "mip":
        pos = "koronare MIP über das gesamte PET-Volumen"
    elif b["art"] == "fusion":
        pos = ("CT-" + re.search(r"axiale Schicht \d+ von \d+", bearb).group(0) + ", "
               + re.search(r"PET-Schicht \d+ von \d+", bearb).group(0))
    s = f"{name} / {r.PatientID} / {'CT-' if b['art'] == 'fusion' else ''}SeriesInstanceUID {r.SeriesInstanceUID}"
    if b["art"] == "fusion":
        s += f" + PET-SeriesInstanceUID {zusatz[-1].SeriesInstanceUID}"
    elif zusatz:
        s += "; Konturen aus DICOM-SEG-Serie(n) " + ", ".join(x.SeriesInstanceUID for x in zusatz)
    return s + (f" ({pos})" if pos else "")


def cmd_render(ids=None):
    man = kt.Manifest(KEY)
    ix = idc().index
    for b in BILDER:
        if ids and b["id"] not in ids:
            continue
        img, bearb, r = render_bild(b)
        p = kt.save_png(img, STAGE / f"TCIA_{b['id']}.png")
        zusatz = []                       # weitere verwendete Serien (Segmentierung bzw. PET)
        if b.get("marken"):
            t = serien_aufloesen(b["fall"])["seg"]
            for quelle, rx, _ in b["marken"]:
                tt = t[t.SeriesDescription.str.contains(rx, regex=True)] if quelle == "lidc_konsens" else t
                zusatz += [x for _, x in tt.iterrows()
                           if x.SeriesInstanceUID not in {z.SeriesInstanceUID for z in zusatz}]
        if b["art"] == "fusion":
            zusatz.append(_serie(b["fall"], "pet"))
        lizenzen = {r.license_short_name} | {x.license_short_name for x in zusatz}
        if not lizenzen <= ERLAUBT or len(lizenzen) != 1:
            raise SystemExit(f"{b['id']}: Lizenz unzulässig/uneinheitlich: {lizenzen}")
        lizenz = lizenzen.pop()
        name, quelltitel = KOLLEKTION[r.collection_id]
        doi = r.source_DOI
        study = ix.loc[ix.SeriesInstanceUID == r.SeriesInstanceUID, "StudyInstanceUID"].iloc[0]
        t = dict(T[b["id"]])
        farbschluessel = t.pop("farbschluessel", None)
        beschreibung = t.pop("beschreibung")
        if farbschluessel:
            beschreibung += " In dieser Fassung ist die Original-Segmentierung als Kontur eingezeichnet: " + farbschluessel + "."
        zit = f"{quelltitel} [Data set]. The Cancer Imaging Archive. doi:{doi}"
        if b["fall"] == "lidc0377" and farbschluessel:
            zit += ZIT_LIDC_SEG
        man.add(
            quelle_key=KEY,
            staging_datei=str(p),
            **t,
            beschreibung=beschreibung,
            patient=PATIENT[b["fall"]],
            label_original=LABEL[b["fall"]],
            original_id=_original_id(b, r, name, bearb, zusatz),
            original_url=(f"https://viewer.imaging.datacommons.cancer.gov/v3/viewer/?StudyInstanceUIDs={study}"
                          + ("" if b["art"] == "fusion" else f"&SeriesInstanceUIDs={r.SeriesInstanceUID}")),
            datensatz_url=f"https://doi.org/{doi}",
            lizenz=lizenz,
            lizenz_url=kt.LIZENZ_URLS[lizenz],
            urheber=f"{name}-Kollektion, The Cancer Imaging Archive (TCIA), bereitgestellt über NCI Imaging Data Commons",
            namensnennung=f"Bild: {name}, The Cancer Imaging Archive (TCIA)/NCI IDC, {lizenz}, bearbeitet",
            zitation=f"{zit}. – {ZIT_TCIA}. – {ZIT_IDC}",
            bearbeitung=bearb + "; als 8-bit-PNG gespeichert",
            hinweise=HINWEIS_ALLG + (" " + HINWEISE[b["id"]] if HINWEISE.get(b["id"]) else ""),
            geprueft=GEPRUEFT_KB if b["id"] in KONTAKTBOGEN else GEPRUEFT,
        )
        print("ok", p.name, img.size, lizenz, flush=True)


HINWEISE = {
    "LIDC-IDRI-0377_ct_axial": ("In benachbarten Schichten liegen zwei weitere kleine Rundherde von ca. 5–6 mm "
                                "(LIDC „Nodule 2“ direkt dorsomedial des Herdes, „Nodule 3“ weiter ventral), die auf "
                                "dieser Schicht nicht angeschnitten sind."),
    "LIDC-IDRI-0377_ct_axial_markiert": ("Kontur = Konsens aus 4 unabhängigen Radiologen-Segmentierungen (≥ 2 Leser). "
                                         "In benachbarten Schichten liegen zwei weitere kleine Rundherde von ca. "
                                         "5–6 mm (LIDC „Nodule 2“ und „Nodule 3“), auf dieser Schicht nicht "
                                         "angeschnitten."),
    "VS-SEG-010_t1km_axial": ("Ausschnitt der hinteren Schädelgrube (Gesichtsbereich nicht im Bild); Ohrmuscheln am "
                              "Bildrand angeschnitten."),
    "VS-SEG-010_t2_axial": ("Ausschnitt der hinteren Schädelgrube (Gesichtsbereich nicht im Bild); Ohrmuscheln am "
                            "Bildrand angeschnitten."),
    "HCC_059_ct_arteriell_axial": "Paar mit der portalvenösen Aufnahme derselben Schicht (gleiche Untersuchung).",
    "HCC_059_ct_portalvenoes_axial": "Paar mit der arteriellen Aufnahme derselben Schicht (gleiche Untersuchung).",
    "CRLM-CT-1113_ct_axial_markiert": "Konturen = Original-Segmentierung des Datensatzes (Ränder ± 1–2 Pixel).",
    "KiTS-00026_ct_axial_markiert": "Konturen = Original-Segmentierung des Datensatzes (Ränder ± 1–2 Pixel).",
    "Spine-10543_ct_sagittal": ("Bestrahlungsplanungs-CT mit Metallartefaktreduktion (iMAR); Wirbelzuordnung anhand "
                                "der Wirbelsegmentierung des Datensatzes."),
    "CBIS-DDSM_P00039_rechts_CC": ("Digitalisierte Filmmammographie (DDSM); eingebrannt ist nur der Seitenmarker, "
                                   "keine Personendaten."),
    "CBIS-DDSM_P00039_rechts_MLO": ("Digitalisierte Filmmammographie (DDSM); eingebrannt ist nur der Seitenmarker, "
                                    "keine Personendaten."),
    "CBIS-DDSM_P00445_links_MLO_Ausschnitt": ("Ausschnitt aus der Vollaufnahme, die am Rand eine eingebrannte "
                                              "Filmbeschriftung trägt; deshalb wird nur der Ausschnitt verwendet."),
    "FDG-PET-CT_ad7cd4a9d2_pet_mip_koronar": "Kopfregion im Datensatz zur Anonymisierung entfernt.",
    "FDG-PET-CT_ad7cd4a9d2_petct_axial": "Farbskala ohne Legende im Bild; SUV-Bereich siehe Bearbeitung.",
}


# --------------------------------------------------------------------------- Vielfalt (Nachtrag 15.12.2026)
_HCC = dict(fachgebiet="Radiologie; Gastroenterologie/Hepatologie; Onkologie", modalitaet_kurz="CT-Abdomen",
            befund_kurz="Hepatozellulaeres-Karzinom",
            diagnose="Hepatozelluläres Karzinom bei Leberzirrhose (HCC-TACE-Seg-Klinikdaten)")
T["HCC_013_ct_arteriell_axial"] = dict(
    _HCC, modalitaet="CT Oberbauch, kontrastverstärkt, arterielle Phase, axial, Weichteilfenster W400/L40",
    koerperregion="Leberkuppel/unterer Thorax",
    titel="Hepatozelluläres Karzinom in der Leberkuppel – CT arterielle Phase",
    beschreibung=(
        "Axiale kontrastverstärkte CT in arterieller Phase auf Höhe der Leberkuppel, radiologische Darstellung "
        "(Patient rechts = Bildseite links). Im rechten Leberlappen subdiaphragmal (Segment VII/VIII) ein rundlicher, "
        "etwa 5 cm großer Herd mit hypodensem Zentrum und ringförmig mehranreichernder Peripherie. Auf dieser Höhe "
        "sind Herz mit kräftig kontrastierten Herzhöhlen, Aorta descendens und die basalen Lungenabschnitte "
        "angeschnitten. Kein Pleuraerguss."),
    lernhinweise=(
        "Herde in der Leberkuppel werden leicht übersehen, weil sie auf Höhe des Herzens liegen – die Leber immer "
        "bis zum Zwerchfell durchmustern. HCC-typisch ist die arterielle Mehranreicherung mit Auswaschen in der "
        "portalvenösen/späten Phase (LI-RADS)."),
    vielfalt=("61 Jahre, Leberzirrhose ohne Virushepatitis, BCLC-B (laut Datensatz); Herd subdiaphragmal in der "
              "Leberkuppel mit Ringmuster – anders gelegen als HCC_059 (unterer rechter Leberlappen)."))
T["HCC_038_ct_arteriell_axial"] = dict(
    _HCC, modalitaet="CT Oberbauch, kontrastverstärkt, arterielle Phase, axial, Weichteilfenster W400/L40",
    koerperregion="Oberbauch, Höhe Leberhilus/Milz",
    titel="Dezentes hepatozelluläres Karzinom im rechten Leberlappen – CT arterielle Phase",
    beschreibung=(
        "Axiale kontrastverstärkte CT in arterieller Phase, radiologische Darstellung. Im dorsalen rechten "
        "Leberlappen (Segment VI/VII) ein unscharf begrenzter, inhomogen-fleckiger, insgesamt leicht hypodenser Bezirk "
        "– das HCC ist auf dieser Schicht nur dezent abgrenzbar. Die Milz zeigt das arteriell typische "
        "inhomogene („tigerfellartige“) Anreicherungsmuster, der Magen ist mit positivem oralem Kontrastmittel "
        "gefüllt. Aorta kräftig kontrastiert."),
    lernhinweise=(
        "Nicht jedes HCC ist auf einer einzelnen Phase deutlich: Die Diagnose stützt sich auf das Kontrastverhalten "
        "über alle Phasen. Eine fleckige Milz in der arteriellen Phase ist normal und kein Milzbefund."),
    vielfalt=("71 Jahre, Zirrhose, BCLC-B, Tumorgröße 7 cm laut Datensatz; Beispiel für eine schwer abgrenzbare "
              "Läsion (dezenter Befund) mit arterieller Tigerfellmilz."))
T["HCC_052_ct_kontrast_axial"] = dict(
    _HCC, modalitaet="CT Oberbauch, kontrastverstärkt (Serie „Recon 2: LIVER 3 PHASE“, am ehesten arterielle Phase), axial, Weichteilfenster W400/L40",
    koerperregion="Oberbauch, Höhe Nieren/Milz",
    titel="Großes hepatozelluläres Karzinom mit Mosaikmuster – CT",
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs, radiologische Darstellung. Im dorsalen rechten Leberlappen eine "
        "große, lobuliert begrenzte Raumforderung von etwa 7 cm mit inhomogenem Mosaikmuster aus mehr- und "
        "minderanreichernden Anteilen, die die Leberkontur nach dorsal vorwölbt. Kräftig kontrastierte Aorta, "
        "große Milz, rechte Niere angeschnitten."),
    lernhinweise=(
        "Das Mosaikmuster großer HCCs entsteht durch Nebeneinander von vitalen, nekrotischen und eingebluteten "
        "Anteilen. Eine vergrößerte Milz weist auf portale Hypertension bei Zirrhose hin."),
    vielfalt=("63 Jahre, gut differenziertes HCC, BCLC-C, AFP 61 (laut Datensatz); größter und inhomogenster "
              "Lebertumor der HCC-Reihe."))
_FDG = dict(fachgebiet="Nuklearmedizin; Hämatologie/Onkologie; Radiologie", modalitaet_kurz="PET-Ganzkoerper",
            modalitaet="FDG-PET, koronare Maximumintensitätsprojektion (MIP), invertierte Graustufen",
            koerperregion="Ganzkörper (Hals bis Oberschenkel)", befund_kurz="Malignes-Lymphom",
            diagnose="Malignes Lymphom (FDG-PET-CT-Lesions-Klinikdaten: LYMPHOMA)")
T["FDG-PET-CT_db3daf78d2_pet_mip_koronar"] = dict(
    _FDG, titel="Lymphom mit zervikalen und mediastinalen Lymphknoten – FDG-PET (MIP)",
    beschreibung=(
        "Koronare Maximumintensitätsprojektion einer FDG-PET (dunkel = hohe Glukoseaufnahme), Arme über dem Kopf. "
        "Zahlreiche intensiv FDG-speichernde Lymphknoten beidseits zervikal, supraklavikulär und entlang des "
        "Mediastinums als zusammenhängende Kette; laut Segmentierung 9 Läsionen (ca. 90 ml, SUVmax ca. 18). "
        "Physiologische Aufnahme im Myokard, Nierenbecken und Harnblase. Leber, Milz und Abdomen ohne fokale "
        "Mehrspeicherung."),
    lernhinweise=(
        "Ein junger Patient mit zervikal-mediastinalem Befallsmuster ist typisch für das Hodgkin-Lymphom; die "
        "FDG-PET/CT dient der Stadieneinteilung (Lugano) und dem Therapieansprechen (Deauville-Score)."),
    vielfalt=("Mann, 18 Jahre; Befall auf Hals und Mediastinum begrenzt (oberhalb des Zwerchfells) – im Gegensatz zu "
              "den abdominellen/inguinalen Mustern der anderen Lymphom-PETs."))
T["FDG-PET-CT_9ffd8409b3_pet_mip_koronar"] = dict(
    _FDG, titel="Lymphom mit axillären und pelvinen Herden – FDG-PET (MIP)",
    beschreibung=(
        "Koronare FDG-PET-MIP (invertiert), Arme über dem Kopf. Mehrere kleine, intensiv speichernde Herde in der "
        "linken Axilla sowie rechts im Becken bzw. in der Leiste neben der Harnblase; laut Segmentierung 13 kleine "
        "Läsionen (zusammen ca. 17 ml, SUVmax ca. 24). Deutliche physiologische Aufnahme im Myokard, dazu Nieren und "
        "Harnblase. Leber und Milz ohne fokale Herde."),
    lernhinweise=(
        "Befall auf beiden Seiten des Zwerchfells (axillär und pelvin/inguinal) bedeutet mindestens Stadium III. "
        "Myokardaufnahme ist variabel und physiologisch – nicht mit mediastinalen Lymphomen verwechseln."),
    vielfalt=("Mann, 40 Jahre; wenige kleine, aber sehr stoffwechselaktive Herde verteilt über Axilla und Becken – "
              "kleinste Tumorlast der Lymphom-Reihe."))
T["FDG-PET-CT_ea6c621616_pet_mip_koronar"] = dict(
    _FDG, titel="Lymphom mit Oberbauchherd und diffuser Knochenmarkaufnahme – FDG-PET (MIP)",
    beschreibung=(
        "Koronare FDG-PET-MIP (invertiert), Arme über dem Kopf. Diffus vermehrte, fein fleckige FDG-Aufnahme im "
        "Knochenmark von Wirbelsäule und Becken; laut Segmentierung eine umschriebene Lymphomläsion im Oberbauch "
        "(ca. 29 ml, SUVmax ca. 9). Physiologische Aufnahme in Nieren und Harnblase; am rechten Arm eine "
        "strichförmige Anreicherung am ehesten an der Injektionsstelle."),
    lernhinweise=(
        "Diffuse Knochenmarkaufnahme kann Lymphombefall, aber auch reaktive Hyperplasie (z. B. nach G-CSF, bei "
        "Anämie) bedeuten – Abgleich mit Biopsie und Klinik. Aufnahme an der Injektionsstelle ist ein typischer "
        "Artefakt."),
    vielfalt=("Mann, 30 Jahre; nur eine segmentierte Läsion, dafür diffuse Knochenmarkaufnahme – leises Befundmuster "
              "im Vergleich zu den knotenreichen Lymphom-PETs."))
for _id, _v in {
    "HCC_059_ct_arteriell_axial": ("Typischer Fall der HCC-Reihe: 83 Jahre, Zirrhose, solitärer 9-cm-Tumor (BCLC-B); "
                                   "Phasenpaar mit der portalvenösen Aufnahme derselben Schicht."),
    "HCC_059_ct_portalvenoes_axial": ("Typischer Fall der HCC-Reihe (83 Jahre); portalvenöses Gegenstück zur arteriellen "
                                      "Aufnahme derselben Schicht (Auswaschen)."),
    "FDG-PET-CT_ad7cd4a9d2_pet_mip_koronar": ("Typischer Fall der Lymphom-Reihe: Frau, 23 Jahre, ausgedehnter Befall "
                                               "(74 Läsionen, ca. 906 ml) – höchste Tumorlast der Reihe."),
    "FDG-PET-CT_ad7cd4a9d2_petct_axial": ("Frau, 23 Jahre (wie die MIP ad7cd4a9d2); einzige axiale PET/CT-Fusion der "
                                           "Lymphom-Reihe."),
}.items():
    T[_id]["vielfalt"] = _v
HINWEISE.update({
    "HCC_013_ct_arteriell_axial": "Arterielle Phase anhand des Kontrastverhaltens zugeordnet (Serie „Recon 2“).",
    "HCC_038_ct_arteriell_axial": "Arterielle Phase anhand der inhomogenen Milzanreicherung zugeordnet; Befund dezent.",
    "HCC_052_ct_kontrast_axial": "Kontrastphase im Serienname nicht benannt (am ehesten arteriell).",
    "FDG-PET-CT_db3daf78d2_pet_mip_koronar": "Kopfregion im Datensatz zur Anonymisierung entfernt.",
    "FDG-PET-CT_9ffd8409b3_pet_mip_koronar": "Kopfregion im Datensatz zur Anonymisierung entfernt.",
    "FDG-PET-CT_ea6c621616_pet_mip_koronar": ("Kopfregion im Datensatz zur Anonymisierung entfernt; Lage der "
                                              "segmentierten Läsion nur aus der Segmentierung, im MIP nicht sicher "
                                              "von physiologischer Aufnahme abzugrenzen."),
})


# Vielfaltsbilder: Sichtprüfung über Kontaktbögen (Nachtrag §3)
GEPRUEFT_KB = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"
KONTAKTBOGEN = set(['HCC_013_ct_arteriell_axial', 'HCC_038_ct_arteriell_axial', 'HCC_052_ct_kontrast_axial', 'FDG-PET-CT_db3daf78d2_pet_mip_koronar', 'FDG-PET-CT_9ffd8409b3_pet_mip_koronar', 'FDG-PET-CT_ea6c621616_pet_mip_koronar'])


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "render":
    cmd_render(sys.argv[2:])   # optional: nur bestimmte Bild-IDs (neu) rendern


# =========================================================================== VIELFALT 19.12.2026
# Auftrag 19.12.2026: mehr Tumor-/Organbefunde für Fälle aus Sammlungen, die im Archiv noch fehlten
# (Lungenkarzinom-CT, Glioblastom-MRT, Mammographie-Herdbefund, Prostatakarzinom-MRT, Nierenzellkarzinom-CT).
# Feste Auswahl; Lizenz JE SERIE über das IDC-Feld license_short_name geprüft (nur CC BY 3.0/4.0, nie NC).
# Es werden ausschließlich die neuen Bild-IDs aus BILDER_1912 gerendert, bestehende Dateien bleiben unberührt:
#     python3 -I TCIA.py plan1912 [fall …]     # Serien der neuen Fälle auflösen (UID, Größe, Lizenz je Serie)
#     python3 -I TCIA.py fetch1912 [fall …]    # nur diese Serien laden (raw/TCIA/<fall>/), Lizenzprüfung je Serie
#     python3 -I TCIA.py vorschau1912 [id …]   # Probe-Render nach staging/TCIA/_intern/ (Sichtprüfung)
#     python3 -I TCIA.py render1912 [id …]     # finale PNGs + Manifest-Einträge NUR für die neuen IDs
FAELLE_1912 = {
    # Nicht-kleinzelliges Lungenkarzinom (NSCLC Radiogenomics, Stanford-Kohorte R01): präoperative Dünnschicht-CT
    # + Original-Tumorsegmentierung des Datensatzes (3D Slicer, DICOM SEG). Klinik: nsclc_radiogenomics_clinical.
    "nsclcrg_r01010": dict(col="nsclc_radiogenomics", pat="R01-010",
                           regeln=[("ct", "CT", r"^THINS$"), ("seg", "SEG", r"^3D Slicer segmentation result$")]),   # SEG referenziert die Serie „THINS“
    # Glioblastom (UPENN-GBM, präoperative mpMRT, CaPTk-vorverarbeitet) + radiologisch korrigierte KI-Segmentierung
    # (BAMF/AIMI-Annotationen, eigenes Analyseergebnis in IDC, CC BY 4.0).
    "upenn00350": dict(col="upenn_gbm", pat="UPENN-GBM-00350",
                       regeln=[("t1km", "MR", r"stealth-post|[Pp]ost"), ("flair", "MR", r"[Ff][Ll][Aa][Ii][Rr]"),
                               ("seg", "SEG", r"radiologist \d+ corrected")],
                       uid_endung={"seg": ".1722971748.365707"}),   # SEG mit Referenz auf die T1-KM-Serie
    # Nierenzellkarzinom (CPTAC-CCRCC): kontrastverstärkte CT Abdomen/Becken + manuelle Tumorkontur (RTSTRUCT).
    "ccrcc00194": dict(col="cptac_ccrcc", pat="C3N-00194",
                       regeln=[("ct", "CT", r"^ABD/PEL\s+3\.0\s+B40f$"), ("seg", "RTSTRUCT", r"KIDNEY")],
                       uid_endung={"seg": ".202342295855932.4"}),   # Tumorkontur auf genau dieser CT-Serie
    # Mammographie mit Herdbefund (CMMD, digitale Mammographie, biopsiegesichert): Kandidatenpool für die Sichtung
    # (je ~9–18 MB); die zwei ausgewählten Patientinnen stehen unten als eigene Fälle.
    "cmmd_kand1912": dict(col="cmmd", pat=["D2-0721", "D2-0622", "D2-0419", "D2-0370", "D1-1166",
                                           "D1-0813", "D1-1030", "D1-0949", "D1-0854", "D1-0694"],
                          regeln=[("mg", "MG", None)]),
    # Prostatakarzinom (PROSTATEx, multiparametrische MRT 3 T): Kandidatenpool mit Befunden der peripheren Zone,
    # Gleason-Gradgruppe 4–5 laut prostatex_findings2 (ProstateX-2); ausgewählt wird der am besten sichtbare Herd.
    "prostatex_kand1912": dict(col="prostatex", pat=["ProstateX-0077", "ProstateX-0192", "ProstateX-0195",
                                                     "ProstateX-0103", "ProstateX-0196"],
                               regeln=[("t2", "MR", r"^t2_tse_tra$"), ("adc", "MR", r"_ADC$")]),
    # Ausgewählt nach Sichtung (Kontaktbögen _intern/vf1912_k_cmmd*.jpg, vf1912_k_prostatex.jpg):
    "cmmd_d20419": dict(col="cmmd", pat="D2-0419", regeln=[("mg", "MG", None)]),
    "cmmd_d20721": dict(col="cmmd", pat="D2-0721", regeln=[("mg", "MG", None)]),
    "prostatex0192": dict(col="prostatex", pat="ProstateX-0192",
                          regeln=[("t2", "MR", r"^t2_tse_tra$"), ("adc", "MR", r"_ADC$")]),
}
FAELLE.update(FAELLE_1912)

_serien_aufloesen_basis = serien_aufloesen


def serien_aufloesen(fall: str):  # noqa: F811 – erweitert: optionaler UID-Filter je Rolle (nur neue Fälle)
    """Wie oben; zusätzlich FAELLE[fall]['uid_endung'] = {rolle: Endung der SeriesInstanceUID}, um bei mehreren
    passenden Serien (z. B. mehrere RTSTRUCT gleichen Namens) genau die gewünschte zu wählen."""
    out = _serien_aufloesen_basis(fall)
    for rolle, endung in FAELLE[fall].get("uid_endung", {}).items():
        t = out[rolle]
        out[rolle] = t[t.SeriesInstanceUID.str.endswith(endung)]
        if out[rolle].empty:
            raise RuntimeError(f"{fall}: keine Serie {rolle} mit UID-Endung {endung}")
    return out


_seg_masken_basis = _seg_masken


def lade_seg_1912(seg_datei: Path, meta) -> dict:
    """Wie lade_seg, aber tolerant gegenüber älteren SEG-Objekten (z. B. „3D Slicer segmentation result“ in
    NSCLC Radiogenomics), deren Frames keine SegmentIdentificationSequence tragen: Segmentnummer dann aus der
    SharedFunctionalGroupsSequence bzw. 1 (bei nur einem Segment)."""
    import pydicom
    ds = pydicom.dcmread(seg_datei)
    sfg = ds.SharedFunctionalGroupsSequence[0]
    sid_shared = getattr(sfg, "SegmentIdentificationSequence", None)
    geaendert = False
    for fg in ds.PerFrameFunctionalGroupsSequence:
        if not hasattr(fg, "SegmentIdentificationSequence") and not str(getattr(ds, "SegmentationType", "")).upper() == "LABELMAP":
            fg.SegmentIdentificationSequence = sid_shared if sid_shared else pydicom.Sequence([pydicom.Dataset()])
            if not sid_shared:
                fg.SegmentIdentificationSequence[0].ReferencedSegmentNumber = 1
            geaendert = True
    if not geaendert:
        return lade_seg(seg_datei, meta)
    import io
    puffer = io.BytesIO()
    ds.save_as(puffer)             # nur im Speicher ergänzt, die Rohdatei bleibt unverändert
    puffer.seek(0)
    return lade_seg(puffer, meta)


def _seg_masken(fall, meta, rx_segment):  # noqa: F811 – erweitert um RTSTRUCT/ältere SEG (nur neue Fälle)
    if fall not in FAELLE_1912:
        return _seg_masken_basis(fall, meta, rx_segment)
    out = []
    for _, r in serien_aufloesen(fall)["seg"].iterrows():
        f = next(serien_ordner(fall, r.SeriesInstanceUID).glob("*.dcm"))
        masken = lade_rtstruct(f, meta) if r.Modality == "RTSTRUCT" else lade_seg_1912(f, meta)
        out += [(n, m) for n, m in masken.items() if re.search(rx_segment, n)]
    return out


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] in ("plan1912", "fetch1912"):
    _faelle = sys.argv[2:] or list(FAELLE_1912)
    cmd_plan(_faelle) if sys.argv[1] == "plan1912" else cmd_fetch(_faelle)


# --------------------------------------------------------------------------- VIELFALT 19.12.2026: Bilder
# z = Schichtindex im nach Position sortierten Volumen (0 = kaudalste Schicht); alle Bilder visuell geprüft.
BILDER_1912 = [
    dict(id="NSCLC-RG_R01-010_ct_axial", fall="nsclcrg_r01010", art="schicht", rolle="ct", z=238, fenster=(-600, 1500)),
    dict(id="NSCLC-RG_R01-010_ct_axial_markiert", fall="nsclcrg_r01010", art="schicht", rolle="ct", z=238,
         fenster=(-600, 1500), marken=[("seg", r"^1:", (255, 45, 45))]),
    # Schicht oberhalb der Orbitae (keine Gesichtsanteile; Schichten ≤ 112 zeigen Orbitadach/Bulbi)
    dict(id="UPENN-GBM-00350_t1km_axial", fall="upenn00350", art="schicht", rolle="t1km", z=116, fenster="mrt"),
    dict(id="UPENN-GBM-00350_t1km_axial_markiert", fall="upenn00350", art="schicht", rolle="t1km", z=116, fenster="mrt",
         marken=[("seg", r"Enhancing", (255, 45, 45)), ("seg", r"Necrosis", (255, 215, 0)), ("seg", r"Edema", (0, 215, 255))]),
    dict(id="CMMD_D2-0419_links_MLO", fall="cmmd_d20419", art="mg_digital", rolle="mg", seite="L",
         ansicht="medio-lateral oblique"),
    dict(id="CMMD_D2-0721_rechts_CC", fall="cmmd_d20721", art="mg_digital", rolle="mg", seite="R", ansicht="cranio-caudal"),
    # Ausschnitt 90 × 90 mm um die Prostata; Zentrum relativ zur Läsionskoordinate (prostatex_findings2, fid 1)
    dict(id="ProstateX-0192_t2_axial", fall="prostatex0192", art="mr_ausschnitt", rolle="t2", fid=1, mm=90,
         versatz_mm=(-10, -12)),
    dict(id="ProstateX-0192_adc_axial", fall="prostatex0192", art="mr_ausschnitt", rolle="adc", fid=1, mm=90,
         versatz_mm=(-10, -12), ziel_px=720),
    dict(id="CPTAC-CCRCC_C3N-00194_ct_axial", fall="ccrcc00194", art="schicht", rolle="ct", z=95, fenster=(40, 400)),
    dict(id="CPTAC-CCRCC_C3N-00194_ct_axial_markiert", fall="ccrcc00194", art="schicht", rolle="ct", z=95,
         fenster=(40, 400), marken=[("seg", r"KIDNEY", (255, 45, 45))]),
]
KOLLEKTION.update({
    "nsclc_radiogenomics": ("NSCLC Radiogenomics", "Data for NSCLC Radiogenomics Collection"),
    "upenn_gbm": ("UPENN-GBM", "Multi-parametric magnetic resonance imaging (mpMRI) scans for de novo Glioblastoma "
                  "(GBM) patients from the University of Pennsylvania Health System (UPENN-GBM)"),
    "cmmd": ("CMMD", "The Chinese Mammography Database (CMMD): An online mammography database with biopsy confirmed "
             "types for machine diagnosis of breast"),
    "prostatex": ("PROSTATEx", "SPIE-AAPM PROSTATEx Challenge Data"),
    "cptac_ccrcc": ("CPTAC-CCRCC", "The Clinical Proteomic Tumor Analysis Consortium Clear Cell Renal Cell Carcinoma "
                    "Collection (CPTAC-CCRCC)"),
})
# Konturtext je Fall (ersetzt den allgemeinen Text „Original-Segmentierung (DICOM SEG)“ aus render_bild)
KONTUR_1912 = {
    "nsclcrg_r01010": "Kontur der Original-Tumorsegmentierung des Datensatzes (3D Slicer, DICOM SEG) eingezeichnet",
    "upenn00350": ("Konturen der radiologisch korrigierten KI-Segmentierung (BAMF/AIMI-Annotationen, DICOM SEG) "
                   "eingezeichnet"),
    "ccrcc00194": ("Kontur der manuellen Tumorannotation (CPTAC-CCRCC-Tumor-Annotations, DICOM RTSTRUCT) "
                   "eingezeichnet"),
}


def _befund_pos(fall, fid):
    """Läsionskoordinate (Patientenkoordinaten, mm) aus der IDC-Klinik-Tabelle prostatex_findings2."""
    kf = idc().get_clinical_table("prostatex_findings2") if hasattr(idc(), "get_clinical_table") else None
    if kf is None:
        import glob
        import pandas as pd
        kf = pd.read_parquet(glob.glob(str(Path.home() / ".local/share/IDC/*/clinical_data/prostatex_findings2*"))[0])
    pat = FAELLE[fall]["pat"]
    x = kf[(kf.dicom_patient_id == pat) & (kf.fid.astype(int) == int(fid))].iloc[0]
    return np.array([float(v) for v in str(x.pos).split()]), x


def render_1912(b):
    """-> (PIL.Image, Bearbeitungstext, Hauptserie, Zusatzserien, Positionsangabe) für BILDER_1912."""
    import pydicom
    art = b["art"]
    if art == "schicht":
        img, bearb, r = render_bild(b)
        zusatz = []
        if b.get("marken"):
            bearb = bearb.replace("Konturen der Original-Segmentierung (DICOM SEG) eingezeichnet", KONTUR_1912[b["fall"]])
            zusatz = [x for _, x in serien_aufloesen(b["fall"])["seg"].iterrows()]
        return img, bearb, r, zusatz, re.search(r"axiale Schicht \d+ von \d+", bearb).group(0)
    if art == "mr_ausschnitt":
        r = _serie(b["fall"], b["rolle"])
        v, m = _volumen(b["fall"], r.SeriesInstanceUID)
        pos, _ = _befund_pos(b["fall"], b["fid"])
        z = int(np.argmin(np.abs(m["pos"] - pos @ m["normal"])))
        d = pos - m["ipp"][z]
        sp_r, sp_c = m["spacing"]
        zeile = d @ m["iop"][3:] / sp_r + b["versatz_mm"][0] / sp_r
        spalte = d @ m["iop"][:3] / sp_c + b["versatz_mm"][1] / sp_c
        hr, hc = b["mm"] / 2 / sp_r, b["mm"] / 2 / sp_c
        y0, y1, x0, x1 = int(round(zeile - hr)), int(round(zeile + hr)), int(round(spalte - hc)), int(round(spalte + hc))
        if y0 < 0 or x0 < 0 or y1 > v.shape[1] or x1 > v.shape[2]:
            raise ValueError(f"{b['id']}: Ausschnitt außerhalb des Bildes")
        g = radiologisch(_mr_grau(v[z])[y0:y1, x0:x1], m)
        ziel = b.get("ziel_px")
        f = (ziel / g.shape[1]) if ziel else _faktor(*g.shape)
        img = Image.fromarray(g).resize((round(g.shape[1] * f), round(g.shape[0] * f)), Image.LANCZOS)
        bearb = (f"aus DICOM gerendert, Grauwerte linear zwischen 0,5. und 99,5. Perzentil des Gewebesignals, axiale "
                 f"Schicht {z + 1} von {v.shape[0]} (Serie „{_beschr(r)}“, Pixel {sp_c:g} mm), Ausschnitt "
                 f"{b['mm']} × {b['mm']} mm um die Prostata, radiologische Orientierung, "
                 f"{f:.0f}-fach vergrößert (Lanczos)")
        return img, bearb, r, [], f"axiale Schicht {z + 1} von {v.shape[0]}"
    if art == "mg_digital":
        r = _serie(b["fall"], b["rolle"])
        treffer = []
        for pf in sorted(serien_ordner(b["fall"], r.SeriesInstanceUID).glob("*.dcm")):
            d = pydicom.dcmread(pf)
            ansicht = d.ViewCodeSequence[0].CodeMeaning if "ViewCodeSequence" in d else str(getattr(d, "ViewPosition", ""))
            if str(getattr(d, "ImageLaterality", "")) == b["seite"] and ansicht == b["ansicht"]:
                treffer.append(d)
        if len(treffer) != 1:
            raise ValueError(f"{b['id']}: {len(treffer)} passende Aufnahmen")
        d = treffer[0]
        if d.PhotometricInterpretation != "MONOCHROME2" or int(d.BitsStored) != 8:
            raise ValueError(f"{b['id']}: unerwartetes Pixelformat {d.PhotometricInterpretation}/{d.BitsStored}")
        a = d.pixel_array
        img = kt.fit_max(Image.fromarray(a.astype(np.uint8)), 2048)
        bearb = (f"aus DICOM (digitale Mammographie, 8 bit, MONOCHROME2) übernommen, Grauwerte unverändert, "
                 f"Originalorientierung, von {a.shape[1]} × {a.shape[0]} px auf {img.size[0]} × {img.size[1]} px "
                 f"verkleinert (Lanczos)")
        return img, bearb, r, [], f"Aufnahme SOPInstanceUID {d.SOPInstanceUID}"
    raise ValueError(art)


def cmd_vorschau1912(ids=None):
    """Probe-Render NUR nach staging/TCIA/_intern/ (Sichtprüfung), schreibt keine Staging-Dateien."""
    pfade = []
    for b in BILDER_1912:
        if ids and b["id"] not in ids:
            continue
        img, bearb, r, zusatz, pos = render_1912(b)
        pz = kt.save_png(img, INTERN / f"vf1912_v_{b['id']}.png")
        ans = img.copy()
        ans.thumbnail((1024, 1024))
        ans.save(INTERN / f"vf1912_a_{b['id']}.png")           # verkleinerte Ansicht für die Sichtung
        print(pz.name, img.size, r.license_short_name, "|", bearb, "|", pos, flush=True)
        pfade.append(pz)
    if len(pfade) > 1:
        kt.contact_sheet(pfade, INTERN / "vf1912_k_vorschau.jpg", cols=4, cell=330,
                         labels=[p.stem.replace("vf1912_v_", "") for p in pfade])


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "vorschau1912":
    cmd_vorschau1912(sys.argv[2:])


# --------------------------------------------------------------------------- VIELFALT 19.12.2026: Texte
PATIENT.update({
    "nsclcrg_r01010": "männlich, 72 Jahre (bei histologischer Diagnose); ehemaliger Raucher, 60 Packungsjahre",
    "upenn00350": "männlich, 65 Jahre (64,8 Jahre bei der Untersuchung)",
    "cmmd_d20419": "weiblich, 48 Jahre",
    "cmmd_d20721": "weiblich, 60 Jahre",
    "prostatex0192": "männlich, 68 Jahre (DICOM-Altersangabe)",
    "ccrcc00194": "weiblich, ca. 52 Jahre (51,7 Jahre bei Diagnose); Raucherin (17,5 Packungsjahre)",
})
LABEL.update({
    "nsclcrg_r01010": ("NSCLC-Radiogenomics-Klinikdaten: histology Squamous cell carcinoma, G2 Moderately differentiated, "
                       "pathological T3 N0 M0, tumor location RUL, pleural invasion Yes, lymphovascular invasion Absent, "
                       "EGFR/KRAS/ALK Wildtype, smoking Former (60 pack years), gg >0–25 %; DICOM SEG „3D Slicer "
                       "segmentation result“ (1 Segment, Code „Heart“ – tatsächlich Tumorsegmentierung)"),
    "upenn00350": ("UPENN-GBM-Klinikdaten: de-novo-Glioblastom, IDH1 Wildtype, MGMT Methylated, KPS 80, Überleben "
                   "622 Tage nach Operation (Deceased); AIMI-SEG (radiologist corrected): Enhancing Lesion, Necrosis, Edema"),
    "cmmd_d20419": ("CMMD-Klinikdaten: leftright L, age 48, abnormality mass, classification Malignant, "
                    "subtype HER2-enriched"),
    "cmmd_d20721": "CMMD-Klinikdaten: leftright R, age 60, abnormality mass, classification Malignant, subtype Luminal B",
    "prostatex0192": ("PROSTATEx-Befundtabelle (prostatex_findings2): fid 1, zone PZ, ggg 4 (Gleason Grade Group), "
                      "pos 31.2186 41.3789 -1.29214 (Patientenkoordinaten, mm)"),
    "ccrcc00194": ("CPTAC-CCRCC-Klinikdaten: primary diagnosis Renal cell carcinoma, NOS (ICD-O 8312/3), tumor grade G3, "
                   "AJCC 7th pT2b NX, Stage IV, tumor largest dimension 12.0 cm, unifocal; RTSTRUCT „LT KIDNEY - 1“ "
                   "(CPTAC-CCRCC-Tumor-Annotations)"),
})
_NSCLC = dict(fachgebiet="Radiologie; Pneumologie; Thoraxchirurgie; Onkologie",
              modalitaet="CT Thorax (präoperative Dünnschicht-CT, 1,25 mm), axial, Lungenfenster W1500/L-600",
              modalitaet_kurz="CT-Thorax", koerperregion="Thorax, Höhe der Lungenspitzen/oberen Thoraxapertur",
              befund_kurz="Plattenepithelkarzinom-Lunge",
              diagnose=("Nicht-kleinzelliges Lungenkarzinom: Plattenepithelkarzinom (G2), pT3 N0 M0, rechter Oberlappen "
                        "(NSCLC-Radiogenomics-Klinikdaten)"),
              beschreibung=(
                  "Axiale Dünnschicht-CT des Thorax im Lungenfenster auf Höhe der Lungenspitzen, radiologische "
                  "Darstellung (Patient rechts = Bildseite links). Im rechten Oberlappen liegt eine große, solide, "
                  "lobuliert begrenzte Raumforderung von etwa 5,5 cm, die medial bis an das obere Mediastinum rechts der "
                  "Trachea heranreicht. Der Tumorrand ist unscharf mit feinen spikulären Ausläufern, im angrenzenden "
                  "Lungenparenchym milchglasartige und retikuläre Verdichtungen. Die linke Lunge ist auf dieser Höhe frei, "
                  "die Trachea mittelständig, im Ösophagus etwas Luft. Außerhalb des Körpers ist eine wellige Kontur von "
                  "Kleidung bzw. Decke angeschnitten."),
              lernhinweise=(
                  "Plattenepithelkarzinome liegen häufig zentral bzw. mediastinumnah und sind eng mit dem Rauchen "
                  "assoziiert (hier 60 Packungsjahre). Für das T-Stadium zählen Tumorgröße und Infiltration von Pleura, "
                  "Thoraxwand oder Mediastinum (hier laut Datensatz Pleurainvasion, pT3); die Mediastinalinfiltration "
                  "wird im Weichteilfenster beurteilt."))
T_1912 = {
    "NSCLC-RG_R01-010_ct_axial": dict(
        _NSCLC, titel="Plattenepithelkarzinom im rechten Oberlappen – CT",
        vielfalt=("Mann, 72 Jahre, ehemaliger Raucher (60 Packungsjahre); großes, mediastinumnahes Plattenepithelkarzinom "
                  "(pT3 N0) im rechten Oberlappen – Gegenstück zum kleinen peripheren Adenokarzinom-Rundherd im linken "
                  "Oberlappen (LIDC-IDRI-0377, Stadium IA).")),
    "NSCLC-RG_R01-010_ct_axial_markiert": dict(
        _NSCLC, titel="Plattenepithelkarzinom im rechten Oberlappen – Tumor markiert",
        farbschluessel=("rot = Tumor (Original-Segmentierung des Datensatzes, ca. 90 ml; im DICOM SEG fälschlich mit dem "
                        "Code „Heart“ bezeichnet)"),
        vielfalt=("Markierte Fassung desselben Schnittbilds (Mann, 72 Jahre, pT3 N0); die Kontur umfasst den soliden "
                  "Tumor, nicht den milchglasartigen Randsaum.")),
}
_GBM = dict(fachgebiet="Radiologie; Neuroradiologie; Neurochirurgie; Neuroonkologie",
            modalitaet="MRT Kopf, T1-gewichtet nach Gadolinium (T1-KM, Navigationssequenz „stealth-post“), axial",
            modalitaet_kurz="MRT-Kopf", koerperregion="Gehirn, Höhe der Seitenventrikel (oberhalb der Orbitae)",
            befund_kurz="Glioblastom",
            diagnose="Glioblastom (de novo, UPENN-GBM), IDH1-Wildtyp, MGMT-Promotor methyliert (Klinikdaten)",
            beschreibung=(
                "Axiale T1-gewichtete MRT nach Gadoliniumgabe oberhalb der Orbitae auf Höhe der Seitenventrikel, "
                "radiologische Darstellung (Patient rechts = Bildseite links). Rechts temporoparietal, kortexnah, liegt "
                "eine rundliche, etwa 2,5 cm große Läsion mit kräftiger, ringförmiger Kontrastmittelanreicherung und "
                "zentral nicht anreichernder, hypointenser Nekrose. Das umgebende Marklager ist ausgedehnt T1-hypointens "
                "(perifokales Ödem), in der Nachbarschaft kräftig kontrastierte kortikale Gefäße. Die Seitenventrikel "
                "sind nicht wesentlich verlagert, die linke Hemisphäre ist unauffällig; am vorderen Bildrand ist die "
                "lufthaltige Stirnhöhle angeschnitten."),
            lernhinweise=(
                "Ringförmige Anreicherung mit zentraler Nekrose und perifokalem Ödem ist typisch für das Glioblastom; "
                "Differenzialdiagnosen sind Metastase und Hirnabszess (Diffusionsrestriktion im Abszesszentrum). Die "
                "MGMT-Promotor-Methylierung ist ein günstiger prognostischer und prädiktiver Marker für das Ansprechen auf "
                "Temozolomid."))
T_1912.update({
    "UPENN-GBM-00350_t1km_axial": dict(
        _GBM, titel="Glioblastom rechts temporoparietal – MRT T1 mit Kontrastmittel",
        vielfalt=("Mann, 65 Jahre, IDH-Wildtyp, MGMT methyliert, KPS 80; kleinere, kortexnahe temporoparietale Ringläsion "
                  "rechts – Gegenstück zum großen frontotemporalen Glioblastom (ReMIND-113, Frau, 50 Jahre).")),
    "UPENN-GBM-00350_t1km_axial_markiert": dict(
        _GBM, titel="Glioblastom rechts temporoparietal – Tumoranteile markiert",
        farbschluessel=("rot = kontrastmittelanreichernder Tumor (ca. 15 ml), gelb = Nekrose (ca. 3 ml), cyan = "
                        "peritumorales Ödem (Label „Edema“, ca. 57 ml); radiologisch korrigierte KI-Segmentierung "
                        "(BAMF/AIMI)"),
        vielfalt=("Markierte Fassung desselben Schnittbilds; zeigt, dass das Ödem ein Vielfaches des anreichernden "
                  "Tumorvolumens umfasst.")),
})
_MG = dict(fachgebiet="Radiologie; Gynäkologie/Senologie; Onkologie", modalitaet_kurz="Mammographie",
           befund_kurz="Mammakarzinom")
T_1912.update({
    "CMMD_D2-0419_links_MLO": dict(
        _MG, modalitaet="Digitale Mammographie, mediolateral-oblique Projektion (MLO), linke Brust",
        koerperregion="Linke Brust", titel="Mammakarzinom links (HER2-enriched) – Mammographie MLO",
        diagnose="Mammakarzinom, biopsiegesichert maligne, molekularer Subtyp HER2-enriched (CMMD-Klinikdaten)",
        beschreibung=(
            "Digitale Mammographie der linken Brust in mediolateral-obliquer Projektion (oben kranial/axillär, Mamille "
            "rechts im Profil). In der unteren Brusthälfte, im mittleren bis dorsalen Drittel, liegt ein etwa 3 cm großer, "
            "sehr dichter Herd mit unregelmäßiger, teils unscharfer Begrenzung und strangförmigen Ausläufern in das "
            "umgebende Drüsengewebe. Das übrige Drüsengewebe ist streifig-fleckig verteilt, dazwischen reichlich "
            "Fettgewebe. Am oberen Bildrand liegt eine ovale dichte Struktur (am ehesten axillärer Lymphknoten), am "
            "unteren Bildrand ist die Unterbrustfalte angeschnitten. Keine eingebrannten Beschriftungen."),
        lernhinweise=(
            "Malignitätskriterien eines Herdbefunds sind unregelmäßige Form, unscharfe oder spikulierte Begrenzung und "
            "hohe Dichte (BI-RADS 4–5); ein verdächtiger Herd wird in zwei Ebenen (CC und MLO) lokalisiert und bioptisch "
            "gesichert. HER2-positive Karzinome wachsen oft rasch und werden gezielt mit Anti-HER2-Therapie (z. B. "
            "Trastuzumab) behandelt."),
        vielfalt=("Frau, 48 Jahre, linke Brust, Subtyp HER2-enriched; großer, sehr dichter Herd in der unteren Brusthälfte "
                  "in MLO-Projektion – native Digitalmammographie im Unterschied zum spikulierten Filmbefund rechts "
                  "(CBIS-DDSM P00039).")),
    "CMMD_D2-0721_rechts_CC": dict(
        _MG, modalitaet="Digitale Mammographie, kraniokaudale Projektion (CC), rechte Brust",
        koerperregion="Rechte Brust, laterale Hälfte", titel="Mammakarzinom rechts lateral (Luminal B) – Mammographie CC",
        diagnose="Mammakarzinom, biopsiegesichert maligne, molekularer Subtyp Luminal B (CMMD-Klinikdaten)",
        beschreibung=(
            "Digitale Mammographie der rechten Brust in kraniokaudaler Projektion (Mamille links im Profil; oben = "
            "lateral laut DICOM-Orientierung). In der lateralen (äußeren) Brusthälfte, im mittleren Drittel zwischen "
            "Mamille und Thoraxwand, liegt ein etwa 1,5–2 cm großer, rundlich-lobulierter Herd erhöhter Dichte mit "
            "unscharfer, teils mikrolobulierter Begrenzung. Das Drüsengewebe ist heterogen dicht und streifig, Haut und "
            "Mamille sind unauffällig. Am oberen Bildrand sind außerhalb der Brust Weichteile angeschnitten; keine "
            "eingebrannten Beschriftungen."),
        lernhinweise=(
            "In der CC-Projektion lässt sich ein Herd nur lateral oder medial zuordnen – erst zusammen mit der "
            "MLO-Aufnahme ergibt sich der Quadrant (am häufigsten oberer äußerer Quadrant). Luminal-B-Karzinome sind "
            "hormonrezeptorpositiv mit hoher Proliferation (Ki-67) bzw. HER2-Positivität; neben der endokrinen Therapie "
            "wird häufig eine Chemotherapie erwogen."),
        vielfalt=("Frau, 60 Jahre, rechte Brust, Subtyp Luminal B; kleinerer Herd in CC-Projektion bei heterogen dichtem "
                  "Drüsengewebe – ergänzt den großen HER2-positiven Herd (CMMD D2-0419) und den spikulierten Filmbefund "
                  "(CBIS-DDSM P00039).")),
})
_PX = dict(fachgebiet="Radiologie; Urologie; Onkologie", modalitaet_kurz="MRT-Prostata",
           koerperregion="Prostata (Mittelgeschoss), kleines Becken", befund_kurz="Prostatakarzinom",
           diagnose=("Prostatakarzinom der peripheren Zone links, Gleason-Gradgruppe 4 (PROSTATEx-2-Befundtabelle, "
                     "bioptisch gesichert)"))
T_1912.update({
    "ProstateX-0192_t2_axial": dict(
        _PX, modalitaet="MRT Prostata (multiparametrisch, 3 T), T2-gewichtete TSE, axial",
        titel="Prostatakarzinom in der linken peripheren Zone – MRT T2",
        beschreibung=(
            "Axiale T2-gewichtete MRT der Prostata (Ausschnitt 9 × 9 cm), radiologische Darstellung (Patient rechts = "
            "Bildseite links, ventral oben). Rechts stellt sich die periphere Zone als normal signalreicher, "
            "sichelförmiger Saum dar; links posterolateral (Bildseite rechts) ist dieser helle Saum durch ein homogen "
            "signalarmes, unscharf begrenztes Areal von etwa 1,2 cm ersetzt. Die zentrale Drüse (Transitionalzone) ist "
            "inhomogen und überwiegend signalarm. Dorsal grenzt das Rektum an, seitlich liegen die Levatormuskulatur "
            "und das signalreiche Fett der Fossa ischioanalis."),
        lernhinweise=(
            "In der peripheren Zone ist die Diffusion (ADC/DWI) die führende Sequenz für den PI-RADS-Score, T2 dient der "
            "Lokalisation: Ein Karzinom ersetzt das normal helle T2-Signal durch einen dunklen Bezirk. "
            "Differenzialdiagnosen eines T2-dunklen Areals in der peripheren Zone sind Prostatitis, Narbe und "
            "Einblutung nach Biopsie."),
        vielfalt=("Mann, 68 Jahre, Läsion periphere Zone links, Gleason-Gradgruppe 4 – erster Prostatakarzinom-Fall im "
                  "Archiv (die MSD-Prostata zeigt Zonenanatomie/BPH); Paar mit der ADC-Karte derselben Schicht.")),
    "ProstateX-0192_adc_axial": dict(
        _PX, modalitaet="MRT Prostata (multiparametrisch, 3 T), ADC-Karte aus diffusionsgewichteter EPI, axial",
        titel="Prostatakarzinom in der linken peripheren Zone – MRT ADC-Karte",
        beschreibung=(
            "ADC-Karte (apparent diffusion coefficient) derselben Schichtposition und desselben Ausschnitts, "
            "radiologische Darstellung. Links posterolateral in der peripheren Zone (Bildseite rechts) liegt ein scharf "
            "begrenzter, rundlicher, deutlich signalarmer Herd von etwa 1–1,3 cm (eingeschränkte Diffusion), der sich "
            "klar vom helleren übrigen Prostatagewebe abhebt. Die ADC-Karte ist mit 2-mm-Pixeln grob aufgelöst und "
            "wirkt durch die Vergrößerung weichgezeichnet; außerhalb der Organe punktförmiges Hintergrundrauschen."),
        lernhinweise=(
            "Dunkel in der ADC-Karte (und hell in der hohen b-Wert-DWI) bedeutet eingeschränkte Diffusion durch dicht "
            "gepackte Tumorzellen; ein fokaler, deutlich hypointenser Herd < 1,5 cm entspricht PI-RADS 4, ab 1,5 cm "
            "PI-RADS 5. Der ADC-Wert korreliert invers mit dem Gleason-Grad."),
        vielfalt=("Gleicher Patient und gleiche Schicht wie die T2-Aufnahme (Paar T2/ADC); zeigt den Befund in der für "
                  "die periphere Zone führenden Sequenz.")),
})
_NZK = dict(fachgebiet="Radiologie; Urologie; Onkologie",
            modalitaet=("CT Abdomen/Becken, kontrastverstärkt (Kontrastmittel bereits im Nierenbecken), axial, "
                        "Weichteilfenster W400/L40"),
            modalitaet_kurz="CT-Abdomen", koerperregion="Mittelbauch, Höhe des rechten Nierenbeckens",
            befund_kurz="Nierenzellkarzinom",
            diagnose=("Nierenzellkarzinom links (Kollektion CPTAC-CCRCC, klarzelliges NZK; Klinikdaten: „Renal cell "
                      "carcinoma, NOS“, G3, pT2b, Stadium IV, größter Durchmesser 12 cm)"),
            beschreibung=(
                "Axiale kontrastverstärkte CT des Abdomens im Weichteilfenster, radiologische Darstellung (Patient rechts "
                "= Bildseite links). Die linke Nierenloge wird von einer sehr großen, etwa 13 × 9 cm messenden, lobuliert "
                "begrenzten Raumforderung eingenommen; sie besteht aus kräftig anreichernden soliden Randanteilen und "
                "ausgedehnten zentralen hypodensen (nekrotisch-zystischen) Arealen und verdrängt das Colon descendens "
                "nach lateral. Die rechte Niere ist regelrecht kontrastiert, im rechten Nierenbecken bereits "
                "ausgeschiedenes Kontrastmittel. Leber, Gallenblase und das kontrastmittelgefüllte Kolon der rechten "
                "Flexur sind angeschnitten; Aorta und Wirbelsäule mittelständig."),
            lernhinweise=(
                "Große Nierentumoren mit nekrotischem Zentrum und hypervaskulären soliden Anteilen sind typisch für das "
                "klarzellige Nierenzellkarzinom. Beim Staging auf Tumorzapfen in Nierenvene und V. cava, Lymphknoten, "
                "Nebenniere und Fernmetastasen (Lunge, Knochen) achten – die klassische Trias Flankenschmerz, Hämaturie "
                "und tastbarer Tumor ist selten vollständig."))
T_1912.update({
    "CPTAC-CCRCC_C3N-00194_ct_axial": dict(
        _NZK, titel="Großes Nierenzellkarzinom links – CT",
        vielfalt=("Frau, ca. 52 Jahre, linke Niere, 12 cm, G3, Stadium IV – größter und am stärksten nekrotischer "
                  "Nierentumor im Archiv; Gegenstück zum rechtsseitigen exophytischen klarzelligen NZK eines 56-jährigen "
                  "Mannes in arterieller Phase (KiTS-00026).")),
    "CPTAC-CCRCC_C3N-00194_ct_axial_markiert": dict(
        _NZK, titel="Großes Nierenzellkarzinom links – Tumor markiert",
        farbschluessel=("rot = Tumor (manuelle Annotation „LT KIDNEY - 1“ aus CPTAC-CCRCC-Tumor-Annotations, Volumen "
                        "ca. 630 ml)"),
        vielfalt="Markierte Fassung desselben Schnittbilds; die Kontur zeigt die Ausdehnung über die ganze linke Nierenloge."),
})
HINWEISE_1912 = {
    "NSCLC-RG_R01-010_ct_axial": ("Präoperative Dünnschicht-CT (Serie „THINS“); Operation laut Datensatz 52 Tage später. "
                                  "Wellige Kontur außerhalb des Körpers = Kleidung/Decke."),
    "NSCLC-RG_R01-010_ct_axial_markiert": ("Kontur = Original-Tumorsegmentierung des Datensatzes; der Segmentcode im "
                                           "DICOM SEG lautet fälschlich „Heart“, die Lage auf dem Tumor wurde visuell "
                                           "geprüft. Ränder ± 1–2 Pixel."),
    "UPENN-GBM-00350_t1km_axial": ("CaPTk-vorverarbeitete Serie (Navigationssequenz „stealth-post“); Schicht oberhalb der "
                                   "Orbitae gewählt (keine Gesichtsanteile), Stirnhöhle angeschnitten."),
    "UPENN-GBM-00350_t1km_axial_markiert": ("Schicht oberhalb der Orbitae (keine Gesichtsanteile). Markierung = KI-"
                                            "Segmentierung (BAMF, AIMI Annotations) mit radiologischer Korrektur "
                                            "(„radiologist 11 corrected“), eigenes Analyseergebnis DOI "
                                            "10.5281/zenodo.8345959 (CC BY 4.0); Ränder ± 1–2 Pixel."),
    "CMMD_D2-0419_links_MLO": ("Digitale Mammographie (8 bit) ohne eingebrannte Beschriftung (DICOM BurnedInAnnotation "
                               "„NO“); keine Läsionsmarkierung im Datensatz – Herdlage visuell bestimmt, Seite und Diagnose "
                               "laut Klinikdaten. Größenangabe grob (Pixelabstand 0,094 mm am Detektor)."),
    "CMMD_D2-0721_rechts_CC": ("Digitale Mammographie (8 bit) ohne eingebrannte Beschriftung (DICOM BurnedInAnnotation "
                               "„NO“); keine Läsionsmarkierung im Datensatz – Herdlage visuell bestimmt, Seite und Diagnose "
                               "laut Klinikdaten; Orientierung (oben = lateral) aus DICOM PatientOrientation."),
    "ProstateX-0192_t2_axial": ("Läsionslage aus der Koordinate der Befundtabelle auf die Schicht übertragen und visuell "
                                "bestätigt; Ausschnitt um die Prostata. Paar mit der ADC-Karte."),
    "ProstateX-0192_adc_axial": ("ADC-Originalauflösung 2 mm (128 × 120 Pixel), deshalb stark vergrößert und weich; "
                                 "Paar mit der T2-Aufnahme."),
    "CPTAC-CCRCC_C3N-00194_ct_axial": ("Im Annotationsdatensatz ist zusätzlich eine Läsion „LT RENAL VEIN - 1“ (linke "
                                       "Nierenvene, auf einer Thorax-CT-Serie) annotiert – nicht Teil dieses Bildes."),
    "CPTAC-CCRCC_C3N-00194_ct_axial_markiert": ("Kontur = manuelle Tumorannotation (RTSTRUCT, CPTAC-CCRCC-Tumor-"
                                                "Annotations, DOI 10.7937/skq4-qx48, CC BY 4.0); Ränder ± 1–2 Pixel."),
}
PUB_1912 = {
    "nsclc_radiogenomics": ("Bakr S, Gevaert O, Echegaray S, et al. A radiogenomic dataset of non-small cell lung cancer. "
                            "Sci Data 2018;5:180202. doi:10.1038/sdata.2018.202"),
    "upenn_gbm": ("Bakas S, Sako C, Akbari H, et al. The University of Pennsylvania glioblastoma (UPenn-GBM) cohort: "
                  "advanced MRI, clinical, genomics, & radiomics. Sci Data 2022;9:453. doi:10.1038/s41597-022-01560-7"),
    "prostatex": ("Litjens G, Debats O, Barentsz J, Karssemeijer N, Huisman H. Computer-aided detection of prostate cancer "
                  "in MRI. IEEE Trans Med Imaging 2014;33:1083-1092. doi:10.1109/TMI.2014.2303821"),
}
# Kernbilder einzeln geprüft (Read-Tool auf _intern/vf1912_a_*.png), markierte Fassungen per Kontaktbogen
KONTAKTBOGEN_1912 = {"NSCLC-RG_R01-010_ct_axial_markiert", "UPENN-GBM-00350_t1km_axial_markiert",
                     "CPTAC-CCRCC_C3N-00194_ct_axial_markiert"}
# Ergänzung „vielfalt“ für bereits vorhandene Einträge derselben Diagnosen (nur dieses Feld wird nachgetragen)
VIELFALT_BESTAND_1912 = {
    "LIDC-IDRI-0377_ct_axial": ("Typischer Fall der TCIA-Lungenkarzinom-Reihe: kleiner peripherer Rundherd im linken "
                                "Oberlappen, Adenokarzinom Stadium IA (laut Datensatz) – Gegenstück zum großen "
                                "mediastinumnahen Plattenepithelkarzinom (NSCLC-RG R01-010)."),
    "LIDC-IDRI-0377_ct_axial_markiert": ("Markierte Fassung des kleinen peripheren Adenokarzinom-Rundherds (Stadium IA); "
                                         "Vergleich: großes Plattenepithelkarzinom NSCLC-RG R01-010."),
    "ReMIND-113_t1km_axial": ("Typischer Fall der Glioblastom-Reihe: Frau, 50 Jahre, große frontotemporale Raumforderung "
                              "mit girlandenförmiger Anreicherung – im Gegensatz zur kleineren temporoparietalen Ringläsion "
                              "UPENN-GBM-00350 (Mann, 65 Jahre)."),
    "ReMIND-113_flair_axial": ("Frau, 50 Jahre (wie ReMIND-113 T1-KM); FLAIR-Gegenstück mit ausgedehntem Ödem – Vergleich "
                               "der Ödemausdehnung mit der markierten UPENN-GBM-00350."),
    "CBIS-DDSM_P00039_rechts_CC": ("Typischer Fall der Mammakarzinom-Reihe: spikulierter Herd rechts, digitalisierte "
                                   "Filmmammographie (Malignität laut Datensatz) – Vergleich mit den digitalen "
                                   "CMMD-Aufnahmen D2-0419 (HER2-enriched) und D2-0721 (Luminal B)."),
    "CBIS-DDSM_P00039_rechts_MLO": ("MLO-Gegenstück desselben spikulierten Herdes (Filmmammographie); Vergleich mit der "
                                    "digitalen MLO-Aufnahme CMMD D2-0419."),
    "KiTS-00026_ct_axial": ("Typischer Fall der Nierenzellkarzinom-Reihe: Mann, 56 Jahre, exophytisches klarzelliges NZK "
                            "rechts in arterieller Phase (pT2a N0 M0) – Gegenstück zum 12-cm-Tumor links im Stadium IV "
                            "(CPTAC-CCRCC C3N-00194)."),
    "KiTS-00026_ct_axial_markiert": ("Markierte Fassung (Niere und Tumor) des rechtsseitigen NZK (Mann, 56 Jahre); "
                                     "Vergleich: CPTAC-CCRCC C3N-00194 markiert."),
}
for _id, _v in VIELFALT_BESTAND_1912.items():
    T[_id]["vielfalt"] = _v       # damit ein vollständiges Neu-Rendern dieselben Manifestzeilen erzeugt


def _zitat_bereinigt(text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", str(text)).replace("&amp;", "&")).strip()


@lru_cache(maxsize=1)
def _quellen_zitate():
    """Zitationen aus dem IDC-collections_index bzw. analysis_results_index (Originaltext der Datenquelle)."""
    import ast
    c = idc()
    c.fetch_index("collections_index")
    c.fetch_index("analysis_results_index")
    out = {}
    for _, r in c.collections_index.iterrows():
        src = ast.literal_eval(r.sources) if isinstance(r.sources, str) else list(r.sources)
        for s in src:
            s = dict(s)
            if s.get("source_type") == "original_data":
                out.setdefault(r.collection_id, _zitat_bereinigt(s.get("citation", "")))
    for _, r in c.analysis_results_index.iterrows():
        out[r.analysis_result_id] = _zitat_bereinigt(r.citation)
    return out


def cmd_render1912(ids=None):
    """Rendert NUR die neuen Bilder (BILDER_1912) und hängt ihre Manifest-Einträge an."""
    alt_ids = {b["id"] for b in BILDER}
    man = kt.Manifest(KEY)
    ix = idc().index
    zit = _quellen_zitate()
    for b in BILDER_1912:
        if ids and b["id"] not in ids:
            continue
        if b["id"] in alt_ids:
            raise SystemExit(f"{b['id']}: Konflikt mit bestehendem Bild – Abbruch")
        img, bearb, r, zusatz, pos = render_1912(b)
        lizenzen = {r.license_short_name} | {x.license_short_name for x in zusatz}
        if not lizenzen <= ERLAUBT or len(lizenzen) != 1:
            raise SystemExit(f"{b['id']}: Lizenz unzulässig/uneinheitlich: {lizenzen}")
        lizenz = lizenzen.pop()
        p = kt.save_png(img, STAGE / f"TCIA_{b['id']}.png")
        name, _ = KOLLEKTION[r.collection_id]
        doi = r.source_DOI
        study = ix.loc[ix.SeriesInstanceUID == r.SeriesInstanceUID, "StudyInstanceUID"].iloc[0]
        t = dict(T_1912[b["id"]])
        farbschluessel = t.pop("farbschluessel", None)
        beschreibung = t.pop("beschreibung")
        if farbschluessel:
            beschreibung += " In dieser Fassung ist die Segmentierung als Kontur eingezeichnet: " + farbschluessel + "."
        zitate = [zit[r.collection_id]] + ([PUB_1912[r.collection_id]] if r.collection_id in PUB_1912 else [])
        urheber = f"{name}-Kollektion, The Cancer Imaging Archive (TCIA), bereitgestellt über NCI Imaging Data Commons"
        nennung = f"Bild: {name}, The Cancer Imaging Archive (TCIA)/NCI IDC, {lizenz}, bearbeitet"
        ar_ids = sorted({str(x.analysis_result_id) for x in zusatz if str(x.analysis_result_id) not in ("None", "nan", "")})
        for ar in ar_ids:
            zitate.append(zit[ar])
            urheber += "; Segmentierung/Annotation: " + zit[ar].split(" (")[0] + " (" + ar + ")"
        if ar_ids:
            nennung += " (Markierung: " + ", ".join({"bamf_aimi_annotations": "BAMF/AIMI-Annotationen",
                                                       "cptac_ccrcc_tumor_annotations": "CPTAC-CCRCC-Tumor-Annotations"}
                                                      .get(a, a) for a in ar_ids) + f", {lizenz})"
        oid = f"{name} / {r.PatientID} / SeriesInstanceUID {r.SeriesInstanceUID} ({pos})"
        if zusatz:
            oid += "; Konturen aus " + ", ".join(f"{x.Modality}-Serie {x.SeriesInstanceUID}" for x in zusatz)
        man.add(
            quelle_key=KEY, staging_datei=str(p), **t, beschreibung=beschreibung,
            patient=PATIENT[b["fall"]], label_original=LABEL[b["fall"]], original_id=oid,
            original_url=(f"https://viewer.imaging.datacommons.cancer.gov/v3/viewer/?StudyInstanceUIDs={study}"
                          f"&SeriesInstanceUIDs={r.SeriesInstanceUID}"),
            datensatz_url=f"https://doi.org/{doi}", lizenz=lizenz, lizenz_url=kt.LIZENZ_URLS[lizenz],
            urheber=urheber, namensnennung=nennung,
            zitation=" – ".join(zitate) + f". – {ZIT_TCIA}. – {ZIT_IDC}",
            bearbeitung=bearb + "; als 8-bit-PNG gespeichert",
            hinweise=HINWEIS_ALLG + " " + HINWEISE_1912[b["id"]],
            geprueft=GEPRUEFT_KB if b["id"] in KONTAKTBOGEN_1912 else GEPRUEFT,
        )
        print("ok", p.name, img.size, lizenz, flush=True)


def cmd_vielfalt_bestand_1912():
    """Trägt NUR das Feld „vielfalt“ in bestehende Manifestzeilen ein (Reihenfolge und alle übrigen Felder bleiben
    zeichengleich; Zeilen, die das Feld schon haben, bleiben unberührt)."""
    pfad = kt.Manifest(KEY).path
    neu, n = [], 0
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        if not zeile.strip():
            continue
        e = json.loads(zeile)
        bild_id = Path(e["staging_datei"]).stem.removeprefix("TCIA_")
        if bild_id in VIELFALT_BESTAND_1912 and not e.get("vielfalt"):
            e["vielfalt"] = VIELFALT_BESTAND_1912[bild_id]
            zeile = json.dumps(e, ensure_ascii=False)
            n += 1
        neu.append(zeile)
    tmp = pfad.with_suffix(".tmp")
    tmp.write_text("".join(z + "\n" for z in neu), encoding="utf-8")
    tmp.replace(pfad)
    print(n, "bestehende Einträge um „vielfalt“ ergänzt")


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "render1912":
    cmd_render1912(sys.argv[2:])
if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "vielfalt1912":
    cmd_vielfalt_bestand_1912()
