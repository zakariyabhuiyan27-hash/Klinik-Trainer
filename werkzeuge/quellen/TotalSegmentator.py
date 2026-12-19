#!/usr/bin/env python3
"""TotalSegmentator CT-Datensatz (Wasserthal et al. 2023), Zenodo-Version 3.0.0.

Quelle: https://zenodo.org/records/22688904  (DOI 10.5281/zenodo.22688904, Lizenz laut
Zenodo-API-Feld metadata.license.id = "cc-by-4.0")
Archiv: Totalsegmentator_dataset_v300.zip (37,4 GB) – es wird NICHT komplett geladen.
Über HTTP-Range-Requests (kt.remote_zip) werden nur gelesen:
  - meta.csv (Alter, Geschlecht, Untersuchungsart, Pathologie je Fall)
  - ct.nii.gz + Segmentierungsmasken (segmentations/*.nii.gz) ausgewählter Normalbefund-Fälle
Daraus werden axiale Normalanatomie-Schichten (Thorax, Oberbauch, Becken) im
Weichteilfenster W400/L40 und farbcodierte Anatomie-Overlays mit Legende gerendert.

Fallauswahl (meta.csv: pathology = "no_pathology", kontrastverstärkte CT, Weichteilkernel):
  s0913  männlich, 31 J., CT Hals-Thorax-Abdomen-Becken, portalvenös (Aorta ~129 HU)
  s0760  weiblich, 41 J., CT Thorax-Abdomen-Becken, portalvenös (Aorta ~138 HU)
  verworfen: s0739 (Spätphase, schwacher Kontrast), s0577 (linke Niere fehlt)

Aufruf:  python3 -I /home/user/Klinik-Trainer/werkzeuge/quellen/TotalSegmentator.py fetch|explore|bilder|render
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import glob
import os

import numpy as np
from PIL import Image, ImageDraw

KEY = "TotalSegmentator"
RECORD = "22688904"
DOI = "10.5281/zenodo.22688904"
ZIP_URL = f"https://zenodo.org/api/records/{RECORD}/files/Totalsegmentator_dataset_v300.zip/content"
ROOT = "Totalsegmentator_dataset_v300"
RAW = kt.raw_dir(KEY)
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"
FAELLE = ["s0913", "s0760"]
FAKTOR = 3   # Darstellungsvergrößerung (Daten sind auf 1,5 mm isotrop resampelt, ~250 px breit)


# --------------------------------------------------------------------------- Abruf
def fetch():
    z = kt.remote_zip(ZIP_URL)
    names = z.namelist()
    meta = RAW / "meta.csv"
    if not meta.exists():
        meta.write_bytes(z.read(f"{ROOT}/meta.csv"))
    for fall in FAELLE:
        wanted = [n for n in names if n.startswith(f"{ROOT}/{fall}/") and n.endswith(".nii.gz")]
        for n in wanted:
            dest = RAW / n[len(ROOT) + 1:]
            if dest.exists() and dest.stat().st_size > 0:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(".part")
            tmp.write_bytes(z.read(n))
            tmp.replace(dest)
        print(fall, len(wanted), "Dateien", flush=True)


# --------------------------------------------------------------------------- Laden/Orientierung
def lade(fall, name=None):
    """CT (name=None) oder Maske als Array in RAS-Ausrichtung (nibabel as_closest_canonical)."""
    import nibabel as nib
    p = RAW / fall / ("ct.nii.gz" if name is None else f"segmentations/{name}.nii.gz")
    a = np.asarray(nib.as_closest_canonical(nib.load(str(p))).dataobj)
    return a if name is None else a > 0


def axial(vol, k):
    """RAS-Volumen -> axiale Schicht, radiologische Konvention (Bild links = Patient rechts, oben = ventral)."""
    return vol[::-1, ::-1, k].T


def koronar(vol, j):
    """RAS-Volumen -> koronare Schicht (Bild links = Patient rechts, oben = kranial)."""
    return vol[::-1, j, ::-1].T


def koerper_bbox(ct2d, rand=6):
    """Begrenzungsrahmen des Körpers (größte zusammenhängende Komponente > -500 HU)."""
    from scipy import ndimage as ndi
    m = ct2d > -500
    lab, n = ndi.label(m)
    if n == 0:
        return 0, 0, ct2d.shape[1], ct2d.shape[0]
    groesste = 1 + int(np.argmax(ndi.sum(m, lab, range(1, n + 1))))
    ys, xs = np.where(lab == groesste)
    return (max(xs.min() - rand, 0), max(ys.min() - rand, 0),
            min(xs.max() + rand + 1, ct2d.shape[1]), min(ys.max() + rand + 1, ct2d.shape[0]))


def overlay(gray_u8, masken, alpha=0.40, legende=None, faktor=FAKTOR):
    """Halbtransparente Farbflächen + Konturlinie je Struktur; Legende rechts (deutsche Namen)."""
    from skimage.segmentation import find_boundaries
    g = Image.fromarray(gray_u8).resize((gray_u8.shape[1] * faktor, gray_u8.shape[0] * faktor), Image.LANCZOS)
    rgb = np.stack([np.array(g)] * 3, -1).astype(np.float32)
    for m, col in masken:
        mm = np.array(Image.fromarray(m.astype(np.uint8) * 255).resize(g.size, Image.NEAREST)) > 127
        rgb[mm] = (1 - alpha) * rgb[mm] + alpha * np.array(col, np.float32)
        rgb[find_boundaries(mm, mode="inner")] = col
    img = Image.fromarray(rgb.clip(0, 255).astype(np.uint8))
    if not legende:
        return img
    font = kt._font(15)
    zeile, breite = 22, 300
    out = Image.new("RGB", (img.width + breite, max(img.height, 12 + zeile * len(legende))), "black")
    out.paste(img, (0, 0))
    d = ImageDraw.Draw(out)
    for i, (txt, col) in enumerate(legende):
        y = 8 + i * zeile
        d.rectangle([img.width + 10, y + 3, img.width + 24, y + 17], fill=tuple(col))
        d.text((img.width + 32, y + 1), txt, fill="white", font=font)
    return out


# --------------------------------------------------------------------------- Explorieren
def ebene_finden(fall):
    """Schichthöhen aus den Masken (Index k im RAS-Volumen, k wächst nach kranial)."""
    def zs(name):
        m = lade(fall, name)
        return np.where(m.any(axis=(0, 1)))[0], m
    tz, _ = zs("trachea")
    if len(tz):
        carina = int(tz.min())          # unterstes Trachea-Voxel = Bifurkation
    else:                               # Scan beginnt unterhalb der Bifurkation
        hz, _ = zs("heart")
        carina = int(hz.max()) + 12
    _, pm = zs("pancreas")
    pank = int(np.argmax(pm.sum(axis=(0, 1))))
    fz, _ = zs("femur_left")
    return dict(carina=carina, pankreas=pank, hueftkopf=int(fz.max()) - 14)


def explore():
    INTERN.mkdir(parents=True, exist_ok=True)
    paths = []
    for fall in FAELLE:
        ct = lade(fall)
        e = ebene_finden(fall)
        print(fall, ct.shape, e)
        for name, k in [("thorax", e["carina"] - 4), ("oberbauch", e["pankreas"]), ("becken", e["hueftkopf"])]:
            k = int(min(max(k, 0), ct.shape[2] - 1))
            p = INTERN / f"{fall}_{name}_k{k}.png"
            kt.save_png(kt.window(axial(ct, k), 40, 400), p)
            paths.append(p)
    kt.contact_sheet(paths, INTERN / "kontakt_ts.jpg", cols=3, cell=400)


# --------------------------------------------------------------------------- Auswahl + Overlays
# Je Bild: Fall, axiale Schicht k (visuell geprüft) und die eingeblendeten Strukturen
# (Maskenname bzw. Präfix mit "_" am Ende, deutsche Legende, Farbe).
BILDER = {
    "thorax": dict(fall="s0913", k=362, gruppen=[
        ("lung_upper_lobe_right", "Lunge re. Oberlappen", (110, 160, 255)),
        ("lung_middle_lobe_right", "Lunge re. Mittellappen", (0, 220, 220)),
        ("lung_lower_lobe_right", "Lunge re. Unterlappen", (30, 70, 220)),
        ("lung_upper_lobe_left", "Lunge li. Oberlappen", (160, 235, 120)),
        ("lung_lower_lobe_left", "Lunge li. Unterlappen", (40, 160, 60)),
        ("heart", "Herz", (220, 60, 220)),
        ("atrial_appendage_left", "linkes Herzohr", (255, 170, 235)),
        ("aorta", "Aorta", (255, 30, 30)),
        ("pulmonary_vein", "Lungenvenen", (255, 150, 40)),
        ("superior_vena_cava", "V. cava superior", (90, 90, 255)),
        ("esophagus", "Ösophagus", (255, 255, 0)),
        ("vertebrae_", "Brustwirbelkörper", (200, 120, 255)),
        ("spinal_cord", "Rückenmark", (0, 255, 150)),
        ("sternum", "Sternum", (255, 200, 150)),
        ("rib_", "Rippen", (200, 200, 120)),
    ]),
    "oberbauch": dict(fall="s0760", k=220, gruppen=[
        ("liver", "Leber", (190, 100, 50)),
        ("spleen", "Milz", (230, 80, 230)),
        ("stomach", "Magen", (255, 200, 140)),
        ("duodenum", "Duodenum", (255, 140, 40)),
        ("pancreas", "Pankreas", (255, 255, 0)),
        ("colon", "Kolon", (130, 200, 60)),
        ("kidney_", "Niere", (255, 90, 0)),
        ("adrenal_gland_", "Nebenniere", (0, 255, 150)),
        ("aorta", "Aorta", (255, 30, 30)),
        ("inferior_vena_cava", "V. cava inferior", (90, 90, 255)),
        ("portal_vein_and_splenic_vein", "V. portae / V. lienalis", (170, 110, 255)),
        ("vertebrae_", "Wirbelkörper", (0, 220, 255)),
        ("autochthon_", "Autochthone Rückenmuskulatur", (200, 110, 110)),
        ("rib_", "Rippen", (200, 200, 120)),
    ]),
    "becken": dict(fall="s0913", k=62, gruppen=[
        ("urinary_bladder", "Harnblase", (255, 255, 0)),
        ("prostate", "Prostata", (0, 220, 150)),
        ("colon", "Rektum", (190, 140, 80)),
        ("iliac_artery_", "A. iliaca externa", (255, 30, 30)),
        ("iliac_vena_", "V. iliaca externa", (90, 90, 255)),
        ("femur_", "Femurkopf", (120, 255, 120)),
        ("hip_", "Os coxae (Acetabulum)", (170, 170, 255)),
        ("sacrum", "Os sacrum / Steißbein", (0, 220, 255)),
        ("iliopsoas_", "M. iliopsoas", (255, 140, 140)),
        ("gluteus_maximus_", "M. gluteus maximus", (200, 90, 90)),
        ("gluteus_medius_", "M. gluteus medius", (230, 160, 110)),
        ("gluteus_minimus_", "M. gluteus minimus", (255, 210, 160)),
    ]),
}


# --- Vielfalt (Nachtrag 15.12.2026): jeweils die andere Person auf derselben Ebene (Ebenen aus ebene_finden)
BILDER["thorax_w"] = dict(BILDER["thorax"], fall="s0760", k=287, datei="thorax")
BILDER["oberbauch_m"] = dict(BILDER["oberbauch"], fall="s0913", k=255, datei="oberbauch")
BILDER["becken_w"] = dict(BILDER["becken"], fall="s0760", k=49, datei="becken",
                          gruppen=[g for g in BILDER["becken"]["gruppen"] if g[0] != "prostate"])


def gruppen_masken(fall, k, gruppen):
    alle = sorted(os.path.basename(p)[:-7] for p in glob.glob(str(RAW / fall / "segmentations" / "*.nii.gz")))
    masken, legende = [], []
    for muster, name, col in gruppen:
        treffer = [n for n in alle if n == muster or (muster.endswith("_") and n.startswith(muster))]
        m2 = None
        for n in treffer:
            s = axial(lade(fall, n), k)
            m2 = s if m2 is None else (m2 | s)
        if m2 is not None and m2.sum() > 12:
            masken.append((m2, col))
            legende.append((name, col))
    return masken, legende


def render_paar(name, b):
    """Rohschicht (W400/L40, Körper-Zuschnitt, ×3) + Overlay-Fassung mit Legende."""
    fall, k = b["fall"], b["k"]
    ct = lade(fall)
    sl = axial(ct, k)
    x0, y0, x1, y1 = koerper_bbox(sl)
    g = kt.window(sl[y0:y1, x0:x1], 40, 400)
    roh = Image.fromarray(g).resize((g.shape[1] * FAKTOR, g.shape[0] * FAKTOR), Image.LANCZOS)
    stem = b.get("datei", name)          # Dateiname (Vielfalts-Einträge: Region ohne Suffix)
    p_roh = kt.save_png(roh, STAGE / f"TotalSegmentator_{fall}_{stem}_axial.png")
    masken, legende = gruppen_masken(fall, k, b["gruppen"])
    masken = [(m[y0:y1, x0:x1], c) for m, c in masken]
    p_ov = kt.save_png(overlay(g, masken, alpha=0.38, legende=legende),
                       STAGE / f"TotalSegmentator_{fall}_{stem}_axial_markiert.png")
    return dict(roh=p_roh, ov=p_ov, legende=[l for l, _ in legende], bbox=(x0, y0, x1, y1),
                shape=ct.shape, k=k)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "render"
    if cmd == "fetch":
        fetch()
    elif cmd == "explore":
        explore()
    elif cmd == "bilder":
        for name, b in BILDER.items():
            print(name, render_paar(name, b))


# =========================================================================== Manifest-Texte
GEMEINSAM = dict(
    quelle_key=KEY,
    fachgebiet="Radiologie; Anatomie",
    datensatz_url=f"https://doi.org/{DOI}",
    lizenz="CC BY 4.0",
    lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"],
    urheber="Jakob Wasserthal et al., Research and Analysis, Universitätsspital Basel",
    zitation=("Wasserthal J, Breit HC, Meyer MT, Pradella M, Hinck D, Sauter AW, Heye T, Boll DT, Cyriac J, "
              "Yang S, Bach M, Segeroth M. TotalSegmentator: Robust Segmentation of 104 Anatomic Structures in "
              "CT Images. Radiol Artif Intell 2023;5(5):e230024. doi:10.1148/ryai.230024. – Datensatz: "
              "Wasserthal J. Dataset with segmentations of 117 important anatomical structures in 1939 CT images "
              f"(Version 3.0.0). Zenodo 2026. doi:{DOI}"),
    geprueft="Ja – Anatomie im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen",
)
PATIENT = {"s0913": "männlich, 31 Jahre", "s0760": "weiblich, 41 Jahre"}
STUDIE = {"s0913": "ct neck-chest-abdomen-pelvis", "s0760": "ct chest-abdomen-pelvis"}
HINWEIS = ("CT-Daten im Datensatz auf 1,5 mm isotrop resampelt (begrenzte Ortsauflösung); "
           "Liegentisch am unteren Bildrand angeschnitten.")
HINWEIS_OV = ("Farbflächen = Segmentierungsmasken des Datensatzes (KI-gestützt erzeugt, manuell korrigiert), "
              "Ränder können um 1–2 Voxel abweichen; Legende deutsch, ergänzt durch Klinik Trainer. "
              + HINWEIS)

TEXTE = {
    "thorax": dict(
        modalitaet="CT Thorax axial, kontrastverstärkt (portalvenöse Phase), Weichteilfenster W400/L40",
        modalitaet_kurz="CT-Thorax",
        koerperregion="Thorax (Höhe Lungenhilus, ca. 1 cm unterhalb der Trachealbifurkation)",
        titel="Normale Thorax-CT axial auf Hilusebene",
        beschreibung=(
            "Axiale kontrastverstärkte CT des Thorax im Weichteilfenster, radiologische Darstellung (Patient "
            "rechts = Bildseite links), Schichtebene etwa 1 cm unterhalb der Trachealbifurkation. Im vorderen "
            "Mediastinum zentral die runde Aorta ascendens, ventral links davon die rechtsventrikuläre "
            "Ausflussbahn/Truncus pulmonalis, rechts der Aorta die schmale V. cava superior; dorsal liegt der "
            "linke Vorhof, in den von beiden Hili die oberen Lungenvenen einmünden. Links prävertebral die "
            "Aorta descendens, ventral der Wirbelsäule der kollabierte Ösophagus. Die belüfteten Lungen "
            "erscheinen im Weichteilfenster schwarz, Hilus- und Segmentgefäße sind beidseits angeschnitten. "
            "Knöcherner Thorax mit Sternum, Rippen und Brustwirbelkörper; kein Pleura- oder Perikarderguss, "
            "keine Raumforderung, keine vergrößerten Lymphknoten."),
        lernhinweise=(
            "Mediastinum systematisch von ventral nach dorsal durchgehen: Truncus pulmonalis – Aorta "
            "ascendens/V. cava superior – linker Vorhof mit Lungenvenen – Ösophagus/Aorta descendens. "
            "Für das Lungenparenchym zusätzlich das Lungenfenster (W1500/L-600) verwenden; Vergleichsbild "
            "für Fälle mit Lungenembolie, Mediastinaltumor oder Lymphadenopathie."),
    ),
    "oberbauch": dict(
        modalitaet="CT Abdomen axial, kontrastverstärkt (portalvenöse Phase), Weichteilfenster W400/L40",
        modalitaet_kurz="CT-Abdomen",
        koerperregion="Oberbauch (Höhe LWK 1, Pankreasebene)",
        titel="Normale Oberbauch-CT axial auf Pankreasebene",
        beschreibung=(
            "Axiale kontrastverstärkte CT des Oberbauchs in portalvenöser Phase, Weichteilfenster, "
            "radiologische Darstellung, Höhe LWK 1. Rechts die große, homogen kontrastierte Leber mit "
            "Gefäßanschnitten, medial davon die V. cava inferior und dorsal davon die schmale rechte "
            "Nebenniere. Prävertebral die Aorta, links paraaortal die linke Nebenniere. Das Pankreas zieht "
            "mit Korpus und Kauda bogenförmig nach links zum Milzhilus, dorsal begleitet von der V. lienalis; "
            "ventral davon der Magen mit Luft und Inhalt, links lateral Anschnitte der linken Kolonflexur. "
            "Die linke Niere ist kräftig kontrastiert mit zentralem Sinus/Nierenbecken, dorsolateral liegt die "
            "Milz; die rechte Niere liegt tiefer und ist in dieser Schicht nicht angeschnitten."),
        lernhinweise=(
            "Klassische Pankreasebene: Die V. lienalis dorsal von Pankreaskorpus und -schwanz ist die "
            "Leitstruktur; die Nebennieren erscheinen als schmale V-/Y-förmige Strukturen dorsal der V. cava "
            "(rechts) und lateral der Aorta (links). Vergleichsbild für Pankreatitis, Pankreaskarzinom, "
            "Nebennierenadenom und Milz- oder Leberläsionen."),
    ),
    "becken": dict(
        modalitaet="CT Becken axial, kontrastverstärkt (portalvenöse Phase), Weichteilfenster W400/L40",
        modalitaet_kurz="CT-Becken",
        koerperregion="Becken (Höhe Hüftköpfe/Acetabula)",
        titel="Normale Becken-CT axial in Höhe der Hüftköpfe (Mann)",
        beschreibung=(
            "Axiale kontrastverstärkte CT des männlichen Beckens im Weichteilfenster, radiologische "
            "Darstellung, Höhe der Hüftköpfe. Mittig die mäßig gefüllte, glatt und dünnwandig begrenzte "
            "Harnblase mit wasseräquivalentem Inhalt, dorsal davon die Prostatabasis bzw. Samenblasenregion "
            "und das stuhl- und luftgefüllte Rektum. Beidseits regelrecht im Acetabulum stehende Hüftköpfe "
            "mit glatter Kortikalis; ventral die externen Iliakalgefäße medial des M. iliopsoas. Kräftige "
            "Glutealmuskulatur dorsolateral, dorsal mittig die Steißbeinspitze; keine freie Flüssigkeit, "
            "keine vergrößerten Lymphknoten."),
        lernhinweise=(
            "Leitstrukturen von ventral nach dorsal: Harnblase – Prostata/Samenblasen – Rektum; lateral "
            "Hüftgelenke mit Acetabulum. Vergleichsbild für Fälle mit Harnverhalt, Rektum- oder "
            "Prostatakarzinom, Hüftkopfnekrose oder Beckenfraktur."),
    ),
}


# --- Vielfalt (Nachtrag 15.12.2026)
_KB = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"
TEXTE["thorax"]["vielfalt"] = ("Typischer Fall: Mann, 31 Jahre, Hilusebene; weibliches Gegenstück tiefer auf Höhe der "
                               "Herzkammern (TotalSegmentator_s0760_thorax_axial).")
TEXTE["oberbauch"]["vielfalt"] = ("Typischer Fall: Frau, 41 Jahre, Pankreasebene; männliches Gegenstück "
                                  "TotalSegmentator_s0913_oberbauch_axial.")
TEXTE["becken"]["vielfalt"] = ("Typischer Fall: Mann, 31 Jahre, mit Prostata; weibliches Gegenstück "
                               "TotalSegmentator_s0760_becken_axial.")
TEXTE["thorax_w"] = dict(
    modalitaet="CT Thorax axial, kontrastverstärkt (portalvenöse Phase), Weichteilfenster W400/L40",
    modalitaet_kurz="CT-Thorax", koerperregion="Unterer Thorax (Höhe der Herzkammern)",
    titel="Normale Thorax-CT axial auf Höhe der Herzkammern",
    beschreibung=(
        "Axiale kontrastverstärkte CT des unteren Thorax im Weichteilfenster, radiologische Darstellung (Patient "
        "rechts = Bildseite links), oberste Schicht des Scans auf Höhe der Herzkammern. Das Herz liegt "
        "linksbetont ventral im Mediastinum, dorsal davon Ösophagus und links prävertebral die Aorta descendens. "
        "Beide Lungen sind regelrecht belüftet (im Weichteilfenster schwarz); angeschnitten sind rechts Mittel- und "
        "Unterlappen, links Ober- (Lingula) und Unterlappen. Brustwirbelkörper mit Rückenmark, Rippen; an der "
        "vorderen Brustwand rechts kleine Hautmarker bzw. Elektroden. Kein Erguss."),
    lernhinweise=(
        "Auf Herzhöhe liegen rechts Mittel- und Unterlappen, links Lingula und Unterlappen nebeneinander – wichtig "
        "für die Lokalisation von Pneumonien und Rundherden nach Lappen. Lungenparenchym zusätzlich im "
        "Lungenfenster beurteilen."),
    vielfalt=("Frau, 41 Jahre; tiefer als der männliche Hilusschnitt (Scan beginnt unterhalb der Trachealbifurkation)."),
    geprueft=_KB)
TEXTE["oberbauch_m"] = dict(
    modalitaet="CT Abdomen axial, kontrastverstärkt (portalvenöse Phase), Weichteilfenster W400/L40",
    modalitaet_kurz="CT-Abdomen", koerperregion="Oberbauch (Pankreasebene)",
    titel="Normale Oberbauch-CT axial auf Pankreasebene (Mann)",
    beschreibung=(
        "Axiale kontrastverstärkte CT des Oberbauchs in portalvenöser Phase, Weichteilfenster, radiologische "
        "Darstellung. Rechts die homogen kontrastierte Leber, links die Milz; das Pankreas zieht bogenförmig von "
        "rechts medial nach links zum Milzhilus, dorsal davon die V. lienalis bzw. der Konfluens. Prävertebral Aorta "
        "und V. cava inferior, beidseits Nebennieren und obere Nierenpole. Ventral Magen und Duodenum, links Kolon "
        "mit Luft; Wirbelkörper und autochthone Rückenmuskulatur unauffällig."),
    lernhinweise=(
        "Das Pankreas liegt vor der V. lienalis – sie ist der Leitstrukturverlauf, um Korpus und Schwanz zu finden. "
        "Nebennieren als schmale Y- oder V-förmige Strukturen kranial-medial der Nieren aufsuchen."),
    vielfalt="Mann, 31 Jahre; männliches Gegenstück zur Oberbauchebene der Frau (TotalSegmentator_s0760_oberbauch_axial).",
    geprueft=_KB)
TEXTE["becken_w"] = dict(
    modalitaet="CT Becken axial, kontrastverstärkt (portalvenöse Phase), Weichteilfenster W400/L40",
    modalitaet_kurz="CT-Becken", koerperregion="Weibliches Becken (Höhe der Hüftköpfe)",
    titel="Normale CT des weiblichen Beckens auf Höhe der Hüftköpfe",
    beschreibung=(
        "Axiale kontrastverstärkte CT des weiblichen Beckens im Weichteilfenster, radiologische Darstellung, Höhe der "
        "Hüftköpfe. Ventral in der Mitte die gut gefüllte, flüssigkeitsdichte Harnblase, dorsal davon eine "
        "weichteildichte Struktur in der Mittellinie (Zervix bzw. Vagina, im Datensatz nicht segmentiert) und das "
        "Rektum. Beidseits Femurköpfe in den Acetabula, ventral die A. und V. iliaca externa mit M. iliopsoas, "
        "dorsolateral die Glutealmuskulatur; dorsal Steißbein."),
    lernhinweise=(
        "Im weiblichen Becken liegen von ventral nach dorsal Harnblase – Uterus/Zervix/Vagina – Rektum. Die "
        "TotalSegmentator-Masken enthalten keine weiblichen Genitalorgane; diese müssen selbst zugeordnet werden."),
    vielfalt="Frau, 41 Jahre; weibliches Gegenstück zum männlichen Becken mit Prostata (TotalSegmentator_s0913_becken_axial).",
    geprueft=_KB)

def render():
    man = kt.Manifest(KEY)
    for name, b in BILDER.items():
        r = render_paar(name, b)
        t = TEXTE[name]
        fall, k = b["fall"], b["k"]
        nz = r["shape"][2]
        basis_bearb = (f"aus NIfTI (1,5 mm isotrop) gerendert, Fenster W400/L40, axiale Schicht k={k} "
                       f"(Schicht {k + 1} von {nz}), radiologische Orientierung, auf die Körperkontur "
                       f"zugeschnitten, {FAKTOR}-fach vergrößert (Lanczos)")
        gemeinsam = dict(GEMEINSAM, **{k2: v for k2, v in t.items() if k2 not in ("beschreibung", "lernhinweise")})
        gemeinsam.update(
            patient=PATIENT[fall],
            original_id=f"{fall}/ct.nii.gz, axiale Schicht k={k}",
            original_url=f"{ZIP_URL}#{ROOT}/{fall}/ct.nii.gz",
            diagnose="Normalbefund (Datensatz-Label: no_pathology)",
        )
        man.add(**gemeinsam, staging_datei=str(r["roh"]), befund_kurz="Normalanatomie",
                beschreibung=t["beschreibung"], lernhinweise=t["lernhinweise"],
                label_original=f"meta.csv: pathology=no_pathology; study_type={STUDIE[fall]}",
                namensnennung="Bild: Wasserthal et al., TotalSegmentator-Datensatz v3.0.0 (Zenodo), CC BY 4.0, bearbeitet",
                bearbeitung=basis_bearb, hinweise=HINWEIS)
        man.add(**dict(gemeinsam, titel=t["titel"] + " – Anatomie farbig markiert"),
                staging_datei=str(r["ov"]), befund_kurz="Normalanatomie-markiert",
                beschreibung=(t["beschreibung"] + " In dieser Fassung sind die Strukturen gemäß den "
                              "Segmentierungsmasken des Datensatzes halbtransparent farbig markiert und rechts in "
                              "einer deutschen Legende benannt: " + ", ".join(r["legende"]) + "."),
                lernhinweise=("Zum Selbsttest zuerst die unmarkierte Fassung betrachten, Strukturen benennen und "
                              "dann mit der Legende vergleichen. " + t["lernhinweise"]),
                label_original=("Segmentierungsmasken: " + ", ".join(m for m, _, _ in b["gruppen"])),
                namensnennung=("Bild: Wasserthal et al., TotalSegmentator-Datensatz v3.0.0 (Zenodo), CC BY 4.0, "
                               "bearbeitet (Farbmarkierung, Legende)"),
                bearbeitung=basis_bearb + "; Segmentierungsmasken als halbtransparente Farbflächen mit Kontur "
                                          "überlagert, Legende (deutsch) rechts angefügt",
                hinweise=HINWEIS_OV)
        print(name, "ok")


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "render":
    render()


# =========================================================================== VIELFALT 19.12.2026
# Auftrag 19.12.2026: Pathologie-Fälle, sofern meta.csv sie ausweist. meta.csv hat die Spalten „pathology“
# (no_pathology, tumor, vascular, trauma, inflammation, bleeding, other, unclear) und „pathology_location“
# (thorax, abdomen, extremity, …) – nur grobe Kategorien, keine genaue Diagnose. Deshalb werden nur Fälle
# aufgenommen, deren Befund im Bild eindeutig sichtbar ist; die Beschreibung kennzeichnet, was aus dem Label
# stammt und was aus der Sichtung. Kandidaten (feste Liste) werden einzeln per Range-Request geladen:
#     python3 -I TotalSegmentator.py fetch1912 [fall …]    # nur ct.nii.gz der Kandidaten
#     python3 -I TotalSegmentator.py explore1912 [fall …]  # Übersichten nach staging/…/_intern/
#     python3 -I TotalSegmentator.py render1912            # finale PNGs + Manifest NUR für die neuen IDs
KANDIDATEN_1912 = {   # Fall: (pathology, pathology_location, study_type, Alter, Geschlecht) laut meta.csv
    "s0633": ("trauma", "extremity", "ct upper leg", 79, "f"),
    "s1359": ("trauma", "extremity", "ct hip", 47, "m"),
    "s0320": ("vascular", "abdomen", "ct angiography abdomen-pelvis-leg", 78, "m"),
    "s0091": ("vascular", "abdomen", "ct angiography neck-thx-abd-pelvis", 84, "m"),
    "s0294": ("tumor", "thorax", "ct chest-chest", 49, "m"),
    "s0215": ("tumor", "thorax", "ct chest-chest", 56, "f"),
}


def fetch1912(faelle):
    """Nur ct.nii.gz der Kandidaten per Range-Request aus dem ZIP (wie fetch(); zipfile prüft die CRC32)."""
    z = kt.remote_zip(ZIP_URL)
    for fall in faelle:
        dest = RAW / fall / "ct.nii.gz"
        if dest.exists() and dest.stat().st_size > 0:
            print(fall, "vorhanden", flush=True)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".part")
        tmp.write_bytes(z.read(f"{ROOT}/{fall}/ct.nii.gz"))
        tmp.replace(dest)
        print(fall, dest.stat().st_size, "Bytes", flush=True)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "fetch1912":
    fetch1912(sys.argv[2:] or list(KANDIDATEN_1912))


def sagittal(vol, i):
    """RAS-Volumen -> sagittale Schicht (Bild links = ventral, oben = kranial)."""
    return vol[i, ::-1, ::-1].T


def explore1912(faelle):
    """Übersichten je Kandidat (nur _intern): koronare Schicht durch die Körpermitte und je nach Kategorie
    sagittale Mittellinie (Gefäß) bzw. zweite koronare Ebene (Trauma) bzw. axiale Schicht (Tumor Thorax)."""
    INTERN.mkdir(parents=True, exist_ok=True)
    pfade, lab = [], []
    for fall in faelle:
        patho, ort, studie, alter, sex = KANDIDATEN_1912[fall]
        ct = lade(fall).astype(np.float32)
        nx, ny, nz = ct.shape
        koerper = ct > -500
        ys = np.where(koerper.any(axis=(0, 2)))[0]
        xs = np.where(koerper.any(axis=(1, 2)))[0]
        jm, im_ = int(ys.mean()), int(xs.mean())
        fenster = {"trauma": (500, 2000), "vascular": (150, 600), "tumor": (-600, 1500)}[patho]
        ansichten = [("kor", koronar(ct, jm))]
        if patho == "trauma":
            ansichten.append(("kor2", koronar(ct, int(ys.min() + 0.35 * (ys.max() - ys.min())))))
        elif patho == "vascular":
            ansichten.append(("sag", sagittal(ct, im_)))
        else:
            kz = int(np.argmax((ct[:, :, :] < -500).sum(axis=(0, 1)) * (koerper.sum(axis=(0, 1)) > 0)))
            ansichten.append(("ax", axial(ct, kz)))
        for name, sl in ansichten:
            L, W = fenster
            g = kt.window(sl, L, W)
            p = INTERN / f"vf1912_e_{fall}_{name}.png"
            Image.fromarray(g).save(p)
            pfade.append(p)
            lab.append(f"{fall} {patho}/{ort} {name} {alter}{sex} {ct.shape}")
        print(fall, ct.shape, patho, ort, studie, flush=True)
    kt.contact_sheet(pfade, INTERN / "vf1912_k_explore.jpg", cols=4, cell=300, labels=lab)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "explore1912":
    explore1912(sys.argv[2:] or list(KANDIDATEN_1912))


# --------------------------------------------------------------------------- VIELFALT 19.12.2026: Rendern + Manifest
GEPRUEFT_1912 = "Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
HINWEIS_1912 = ("Diagnose im Datensatz nur als grobe Kategorie (meta.csv: pathology/pathology_location) angegeben; die "
                "genaue Befundbeschreibung beruht auf der Bildsichtung (KI) und ist ärztlich zu prüfen. " + HINWEIS)
BILDER_1912 = []      # dict(id, fall, ebene axial|koronar|sagittal, idx, fenster=(L, W)) – nach Sichtung gefüllt
T_1912 = {}           # Texte je id (wie TEXTE, plus diagnose, befund_kurz, vielfalt)


def render_1912(b, out):
    ct = lade(b["fall"])
    sl = {"axial": axial, "koronar": koronar, "sagittal": sagittal}[b["ebene"]](ct, b["idx"])
    x0, y0, x1, y1 = koerper_bbox(sl)
    L, W = b["fenster"]
    g = kt.window(sl[y0:y1, x0:x1], L, W)
    img = Image.fromarray(g).resize((g.shape[1] * FAKTOR, g.shape[0] * FAKTOR), Image.LANCZOS)
    n = ct.shape[{"axial": 2, "koronar": 1, "sagittal": 0}[b["ebene"]]]
    lage = {"axial": "axiale Schicht k", "koronar": "koronare Schicht j", "sagittal": "sagittale Schicht i"}[b["ebene"]]
    orient = {"axial": "radiologische Orientierung", "koronar": "Bild links = Patient rechts, kranial oben",
              "sagittal": "ventral links, kranial oben"}[b["ebene"]]
    bearb = (f"aus NIfTI (1,5 mm isotrop) gerendert, Fenster W{W}/L{L}, {lage}={b['idx']} (Schicht {b['idx'] + 1} "
             f"von {n}), {orient}, auf die Körperkontur zugeschnitten, {FAKTOR}-fach vergrößert (Lanczos)")
    kt.save_png(img, out)
    return out, bearb, img.size


def vorschau1912():
    pfade = []
    for b in BILDER_1912:
        p, bearb, size = render_1912(b, INTERN / f"vf1912_v_{b['id']}.png")
        a = Image.open(p)
        a.thumbnail((1024, 1024))
        a.save(INTERN / f"vf1912_a_{b['id']}.png")
        print(p.name, size, "|", bearb, flush=True)
        pfade.append(p)


def render1912():
    alt = {r["staging_datei"] for r in kt.Manifest(KEY).entries()}
    man = kt.Manifest(KEY)
    for b in BILDER_1912:
        out = STAGE / f"TotalSegmentator_{b['id']}.png"
        if str(out) in alt:
            raise SystemExit(f"{out.name}: Konflikt mit bestehendem Eintrag – Abbruch")
        patho, ort, studie, alter, sex = KANDIDATEN_1912[b["fall"]]
        p, bearb, size = render_1912(b, out)
        t = dict(T_1912[b["id"]])
        zusatz = t.pop("hinweis_zusatz", "")
        man.add(**dict(GEMEINSAM, geprueft=GEPRUEFT_1912, **t), staging_datei=str(p),
                patient=f"{'männlich' if sex == 'm' else 'weiblich'}, {alter} Jahre",
                label_original=(f"meta.csv: pathology={patho}; pathology_location={ort}; study_type={studie}; "
                                f"age={alter}; gender={sex}"),
                original_id=f"{b['fall']}/ct.nii.gz, {bearb.split(', ')[2]}",
                original_url=f"{ZIP_URL}#{ROOT}/{b['fall']}/ct.nii.gz",
                namensnennung="Bild: Wasserthal et al., TotalSegmentator-Datensatz v3.0.0 (Zenodo), CC BY 4.0, bearbeitet",
                bearbeitung=bearb + "; als 8-bit-PNG gespeichert", hinweise=HINWEIS_1912 + (" " + zusatz if zusatz else ""))
        print("ok", p.name, size, flush=True)



# Auswahl nach Sichtung (_intern/vf1912_k_explore*.jpg): nur s0320 zeigt einen eindeutig deutbaren Befund
# (infrarenales Bauchaortenaneurysma mit Stentgraft). Verworfen: s0294/s0215 (Tumor Thorax: nur 8–11 cm
# Scanlänge, kein sicher abgrenzbarer Tumor), s0091 (Gefäß: Aorta auf Nierenhöhe normal weit, Befund unklar),
# s0633 (Trauma: Hüftendoprothese, Frakturlage nicht sicher beurteilbar), s1359 (Trauma: kleines Sichtfeld,
# Fraktur nicht sicher abgrenzbar).
BILDER_1912 = [
    dict(id="s0320_aorta_axial", fall="s0320", ebene="axial", idx=165, fenster=(40, 400)),
    dict(id="s0320_aorta_sagittal", fall="s0320", ebene="sagittal", idx=137, fenster=(40, 400)),
]


_AAA = dict(fachgebiet="Radiologie; Gefäßchirurgie; Angiologie", modalitaet_kurz="CT-Abdomen",
            befund_kurz="Bauchaortenaneurysma-Stentgraft",
            diagnose=("Infrarenales Bauchaortenaneurysma, am ehesten Zustand nach endovaskulärer Versorgung (EVAR) – "
                      "Bildbefund; Datensatz-Label nur Kategorie „vascular“ (Abdomen)"),
            hinweis_zusatz=("Stentgraft aus dem Bild abgeleitet (zwei gleich weite Prothesenschenkel, im Angiofenster "
                            "metalldichte Marker), im Datensatz nicht dokumentiert."))
T_1912 = {
    "s0320_aorta_axial": dict(
        _AAA, modalitaet="CT-Angiographie Abdomen/Becken/Beine, axial, Weichteilfenster W400/L40 (1,5 mm isotrop)",
        koerperregion="Abdomen, infrarenale Aorta (Höhe der unteren Nierenpole)",
        titel="Infrarenales Bauchaortenaneurysma mit Stentgraft – CT axial",
        beschreibung=(
            "Axiale CT-Angiographie des Abdomens auf Höhe der unteren Nierenpole im Weichteilfenster, radiologische "
            "Darstellung (Patient rechts = Bildseite links). Die infrarenale Aorta ist ventral der Wirbelsäule auf etwa "
            "5 cm Durchmesser aufgeweitet, ihre Wand zart verkalkt. Der Aneurysmasack ist überwiegend mit hypodensem "
            "Thrombusmaterial gefüllt; im dorsalen Anteil liegen zwei runde, gleich große, kontrastierte Lumina von je "
            "etwa 1,5 cm – am ehesten die beiden Schenkel einer Stentgraft-Prothese. Rechts neben der Aorta die "
            "V. cava inferior, rechts dorsal der untere Pol der rechten Niere mit kortikomedullärer Kontrastierung, "
            "ringsum Dünn- und Dickdarmschlingen."),
        lernhinweise=(
            "Ein Bauchaortenaneurysma liegt ab 3 cm Durchmesser vor; ab etwa 5,5 cm (Frauen 5 cm) oder bei raschem "
            "Wachstum wird die Ausschaltung empfohlen – offen chirurgisch oder endovaskulär (EVAR). Nach EVAR sind "
            "lebenslange Kontrollen nötig, um Endoleaks (Kontrastmittel im Aneurysmasack) und Sackwachstum zu erkennen."),
        vielfalt=("Mann, 78 Jahre (laut meta.csv), CT-Angiographie; erster Gefäßbefund im TotalSegmentator-Ordner – "
                  "Gegenstück zu den Normalbefunden s0913/s0760.")),
    "s0320_aorta_sagittal": dict(
        _AAA, modalitaet=("CT-Angiographie Abdomen/Becken/Beine, sagittale Rekonstruktion, Weichteilfenster W400/L40 "
                          "(1,5 mm isotrop)"),
        koerperregion="Abdomen und Becken, Mittellinie (Aorta abdominalis, Lendenwirbelsäule)",
        titel="Infrarenales Bauchaortenaneurysma mit Stentgraft – CT sagittal",
        beschreibung=(
            "Sagittale Rekonstruktion der CT-Angiographie durch die Aorta abdominalis (ventral links, kranial oben). "
            "Die Aorta zieht als kontrastiertes Rohr vor der Lendenwirbelsäule nach kaudal; infrarenal ist sie über "
            "etwa 8 cm spindelförmig auf etwa 5–6 cm aufgeweitet. Der Aneurysmasack ist mit hypodensem Thrombus "
            "gefüllt, das kontrastierte Lumen läuft gleichmäßig weit und glatt begrenzt hindurch (am ehesten "
            "Stentgraft); auf dieser Schicht kein Kontrastmittel im Thrombus. Daneben Leber, Darmschlingen, Harnblase "
            "und Symphyse; im lumbosakralen Bandscheibenfach eine strichförmige Gasansammlung (Vakuumphänomen)."),
        lernhinweise=(
            "Die sagittale Rekonstruktion zeigt Länge und Lage des Aneurysmas und den Abstand zu den Nierenarterien "
            "(Aneurysmahals), der über die Eignung für EVAR entscheidet. Kontrastmittel im Thrombus des Sacks wäre ein "
            "Hinweis auf ein Endoleak."),
        vielfalt=("Gleicher Patient wie die axiale Aufnahme (Mann, 78 Jahre); zeigt die Längsausdehnung des Aneurysmas "
                  "und den Verlauf der Prothese.")),
}


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] in ("vorschau1912", "render1912"):
    vorschau1912() if sys.argv[1] == "vorschau1912" else render1912()
