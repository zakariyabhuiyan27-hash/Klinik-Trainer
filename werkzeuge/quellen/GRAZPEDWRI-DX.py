"""GRAZPEDWRI-DX – kindliche Handgelenk-Traumaröntgenbilder (Graz) für Klinik Trainer.

Quelle: Nagy E, Janisch M, Hržić F, Sorantin E, Tschauner S. A pediatric wrist trauma X-ray dataset
    (GRAZPEDWRI-DX) for machine learning. Sci Data 2022;9:222. doi:10.1038/s41597-022-01328-z
    Daten: figshare, doi:10.6084/m9.figshare.14825193 (Version 2)
    API: https://api.figshare.com/v2/articles/14825193 (dataset.csv, folder_structure.zip, images_part1-4.zip)

Lizenz (verifiziert; das strukturierte Lizenzfeld der figshare-API ist LEER):
    Sci Data 2022, Abschnitt "Usage Notes" (PMC9122976): "The dataset is made freely available for any purpose.
    The data provided within this work are free to copy, share or redistribute in any medium or format. The data
    might be adapted, remixed, transformed, and built upon. The dataset is licensed under a Creative Commons
    “Attribution 4.0 International” license (CC BY 4.0) (https://creativecommons.org/licenses/by/4.0/). Users are
    prohibited to attempt re-identification of personal patient information."

Datenschutz: Bilder sind laut Publikation de-identifiziert, eingebrannte Texte wurden mit schwarzen Balken
maskiert; die Objektklasse "text" markiert v. a. Seitenmarker (L/R). Jede Auswahl wird visuell geprüft.
Keine Re-Identifikationsversuche. Die Jupyter-Notebooks im Archiv werden NICHT ausgeführt.

Bilder: 16-bit-PNG -> 8 bit mit Perzentil-Fensterung (kt.to_uint8), sonst unverändert.

Aufruf (immer ``python3 -I``):
    python3 -I GRAZPEDWRI-DX.py meta        # dataset.csv, Annotationen, Inhaltsverzeichnisse der Bild-ZIPs
    python3 -I GRAZPEDWRI-DX.py kandidaten  # Kandidaten je Kategorie gezielt per Range-Request holen
    python3 -I GRAZPEDWRI-DX.py sheets      # Kontaktbögen (8 bit, mit Boxen) nach staging/_intern
    python3 -I GRAZPEDWRI-DX.py build       # Auswahl -> staging + manifest.jsonl
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import csv
import io
import json
import random
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

KEY = "GRAZPEDWRI-DX"
ARTICLE_API = "https://api.figshare.com/v2/articles/14825193"
DATENSATZ_URL = "https://doi.org/10.6084/m9.figshare.14825193"
CSV_URL = "https://ndownloader.figshare.com/files/35026432"
STRUKTUR_URL = "https://ndownloader.figshare.com/files/34268819"
TEILE = {  # images_partN.zip -> Download-URL (aus der figshare-API)
    "images_part1.zip": "https://ndownloader.figshare.com/files/34268828",
    "images_part2.zip": "https://ndownloader.figshare.com/files/34268849",
    "images_part3.zip": "https://ndownloader.figshare.com/files/34268864",
    "images_part4.zip": "https://ndownloader.figshare.com/files/34268891",
}
KLASSEN = ["boneanomaly", "bonelesion", "foreignbody", "fracture", "metal", "periostealreaction",
           "pronatorsign", "softtissue", "text"]      # Reihenfolge aus yolov5/meta.yaml
RAW = kt.raw_dir(KEY)
KAND = RAW / "kandidaten"
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"


# --------------------------------------------------------------------------- Metadaten
def meta():
    kt.download(CSV_URL, RAW / "dataset.csv")
    kt.download(STRUKTUR_URL, RAW / "folder_structure.zip")      # 26 MB: Annotationen, keine Bilder
    z = zipfile.ZipFile(RAW / "folder_structure.zip")
    labels = {}
    for n in z.namelist():
        if n.startswith("yolov5/labels/") and n.endswith(".txt"):
            objs = []
            for line in z.read(n).decode("ascii", "replace").splitlines():
                p = line.split()
                if len(p) == 5:
                    objs.append([KLASSEN[int(p[0])]] + [float(v) for v in p[1:]])   # Klasse, cx, cy, w, h
            labels[Path(n).stem] = objs
    (RAW / "yolo_labels.json").write_text(json.dumps(labels))
    print("YOLO-Label-Dateien:", len(labels))
    # Inhaltsverzeichnisse der vier Bild-ZIPs (nur das zentrale Verzeichnis wird per Range-Request gelesen)
    ort = {}
    for teil, url in TEILE.items():
        zz = kt.remote_zip(url)
        for i in zz.infolist():
            if i.filename.endswith(".png"):
                ort[Path(i.filename).stem] = [teil, i.filename, i.file_size]
        print(teil, "PNG:", sum(1 for v in ort.values() if v[0] == teil))
    (RAW / "bild_orte.json").write_text(json.dumps(ort))


def tabelle():
    rows = list(csv.DictReader(io.StringIO((RAW / "dataset.csv").read_text(encoding="utf-8-sig"))))
    labels = json.loads((RAW / "yolo_labels.json").read_text())
    ort = json.loads((RAW / "bild_orte.json").read_text())
    return rows, labels, ort


def objekte(labels, stem, klasse=None):
    return [o for o in labels.get(stem, []) if klasse is None or o[0] == klasse]


def nur_kleine_texte(labels, stem, max_flaeche=0.01):
    """True, wenn alle 'text'-Objekte klein sind (Seitenmarker) – große Textboxen deuten auf Maskierungen hin."""
    return all(o[3] * o[4] <= max_flaeche for o in objekte(labels, stem, "text"))


# --------------------------------------------------------------------------- Kandidaten
def _studien(rows):
    st = {}
    for r in rows:
        st.setdefault((r["patient_id"], r["study_number"]), []).append(r)
    return st


def kandidaten():
    rows, labels, ort = tabelle()
    rnd = random.Random(7)
    st = _studien(rows)
    sauber = lambda r: (r["diagnosis_uncertain"] == "" and r["metal"] == "" and r["cast"] == ""  # noqa: E731
                        and nur_kleine_texte(labels, r["filestem"]))

    def paare(bed, n):
        """n Studien, deren a.p.- und seitliche Aufnahme beide die Bedingung erfüllen."""
        ok = []
        for key, rs in st.items():
            p = {r["projection"]: r for r in rs}
            if len(rs) == 2 and set(p) == {"1", "2"} and all(bed(r) for r in rs):
                ok.append(rs)
        print("  passende Studien:", len(ok))
        return [r for rs in rnd.sample(ok, min(n, len(ok))) for r in sorted(rs, key=lambda r: r["projection"])]

    def einzel(bed, n):
        ok = [r for r in rows if bed(r)]
        print("  passende Bilder:", len(ok))
        return rnd.sample(ok, min(n, len(ok)))

    fx = lambda r: len(objekte(labels, r["filestem"], "fracture")) > 0          # noqa: E731
    kat = {}
    print("A distale Radiusfraktur komplett + Processus styloideus ulnae (Paar)")
    kat["A_radius_styloid"] = paare(lambda r: r["ao_classification"].strip() == "23r-M/3.1; 23u-E/7"
                                    and r["initial_exam"] == "1" and sauber(r) and fx(r), 4)
    print("B Wulstfraktur (torus) Radius")
    kat["B_torus"] = paare(lambda r: r["ao_classification"].strip() == "23r-M/2.1" and r["initial_exam"] == "1"
                           and sauber(r) and fx(r), 3)
    print("C Epiphysenlösung Salter-Harris II Radius")
    kat["C_salter2"] = paare(lambda r: r["ao_classification"].strip() in ("23r-E/2.1", "23r-E/2.1; 23u-E/7")
                             and r["initial_exam"] == "1" and sauber(r) and fx(r), 3)
    print("D Periostreaktion/Kallus (Verlaufskontrolle ohne Gips)")
    kat["D_periost"] = einzel(lambda r: objekte(labels, r["filestem"], "periostealreaction")
                              and r["initial_exam"] == "" and sauber(r), 6)
    print("E Pronator-quadratus-Zeichen (seitlich)")
    kat["E_pronator"] = einzel(lambda r: objekte(labels, r["filestem"], "pronatorsign") and r["projection"] == "2"
                               and r["initial_exam"] == "1" and sauber(r), 6)
    print("F Weichteilschwellung")
    kat["F_weichteil"] = einzel(lambda r: objekte(labels, r["filestem"], "softtissue")
                                and r["initial_exam"] == "1" and sauber(r), 6)
    print("G Gips")
    kat["G_gips"] = einzel(lambda r: r["cast"] == "1" and fx(r) and r["metal"] == ""
                           and r["diagnosis_uncertain"] == "" and nur_kleine_texte(labels, r["filestem"]), 6)
    print("H Metallimplantat")
    kat["H_metall"] = einzel(lambda r: objekte(labels, r["filestem"], "metal") and r["metal"] == "1"
                             and r["cast"] == "" and r["diagnosis_uncertain"] == ""
                             and nur_kleine_texte(labels, r["filestem"]), 6)
    print("I Normalbefund (Paar)")
    kat["I_normal"] = paare(lambda r: r["ao_classification"].strip() == "" and r["initial_exam"] == "1"
                            and r["osteopenia"] == "" and r["fracture_visible"] == "" and sauber(r)
                            and all(o[0] == "text" for o in labels.get(r["filestem"], [])), 3)
    print("J Distale Unterarmfraktur beider Knochen komplett (Paar)")
    kat["J_beide"] = paare(lambda r: r["ao_classification"].strip() == "23-M/3.1" and r["initial_exam"] == "1"
                           and sauber(r) and fx(r), 2)
    # 2. Runde (angehängt, damit die Stichproben oben unverändert bleiben)
    print("B2 Wulstfraktur a.p. bei jüngeren Kindern (<= 10 Jahre)")
    kat["B2_torus_jung"] = einzel(lambda r: r["ao_classification"].strip() == "23r-M/2.1" and r["projection"] == "1"
                                  and r["initial_exam"] == "1" and float(r["age"] or 99) <= 10 and sauber(r)
                                  and fx(r), 6)
    print("K Skaphoidfraktur (AO 72...)")
    kat["K_skaphoid"] = einzel(lambda r: r["ao_classification"].strip().startswith("72")
                               and r["projection"] in ("1", "3") and r["initial_exam"] == "1" and sauber(r)
                               and fx(r), 6)
    print("B3 Wulstfraktur Radius (oder beide Knochen), 4–11 Jahre, beide Projektionen")
    kat["B3_torus"] = einzel(lambda r: r["ao_classification"].strip() in ("23r-M/2.1", "23-M/2.1")
                             and r["initial_exam"] == "1" and 4 <= float(r["age"] or 99) <= 11 and sauber(r)
                             and fx(r), 14)
    (RAW / "kandidaten.json").write_text(json.dumps({k: [r["filestem"] for r in v] for k, v in kat.items()},
                                                    indent=1))
    KAND.mkdir(parents=True, exist_ok=True)
    zips = {}
    for k, v in kat.items():
        for r in v:
            stem = r["filestem"]
            out = KAND / f"{stem}.png"
            if out.exists():
                continue
            teil, member, _ = ort[stem]
            if teil not in zips:
                zips[teil] = kt.remote_zip(TEILE[teil])
            out.write_bytes(zips[teil].read(member))
        print(k, len(v), "Bilder")


# --------------------------------------------------------------------------- Vorschau / Kontaktbögen
FARBEN = {"fracture": (255, 210, 0), "periostealreaction": (0, 200, 255), "pronatorsign": (0, 255, 120),
          "softtissue": (90, 120, 255), "metal": (255, 0, 255), "text": (255, 255, 255),
          "boneanomaly": (255, 128, 0), "bonelesion": (255, 0, 0), "foreignbody": (255, 0, 0)}


def lade_8bit(stem, p_lo=0.5, p_hi=99.5):
    im = Image.open(KAND / f"{stem}.png")
    arr = np.array(im)
    return Image.fromarray(kt.to_uint8(arr, p_lo, p_hi)), im.mode, arr.dtype, im.size


def boxen_px(labels, stem, size, klasse=None):
    w, h = size
    return [(o[0], (round((o[1] - o[3] / 2) * w), round((o[2] - o[4] / 2) * h),
                    round((o[1] + o[3] / 2) * w), round((o[2] + o[4] / 2) * h)))
            for o in objekte(labels, stem, klasse)]


def sheets():
    rows, labels, _ = tabelle()
    info = {r["filestem"]: r for r in rows}
    kand = json.loads((RAW / "kandidaten.json").read_text())
    prev = INTERN / "prev"
    prev.mkdir(parents=True, exist_ok=True)
    for k, stems in kand.items():
        files, labs = [], []
        for stem in stems:
            img, mode, dt, size = lade_8bit(stem)
            rgb = img.convert("RGB")
            d = ImageDraw.Draw(rgb)
            for kl, b in boxen_px(labels, stem, size):
                d.rectangle(b, outline=FARBEN[kl], width=max(2, size[0] // 250))
            t = prev / f"{stem}.jpg"
            rgb.save(t, quality=88)
            files.append(t)
            r = info[stem]
            labs.append(f"{stem[:4]} {stem[-9:]} {r['ao_classification'][:22]} {size[0]}x{size[1]}")
            print(stem, mode, dt, size)
        kt.contact_sheet(files, INTERN / f"sheet_{k}.jpg", cols=4, cell=360, labels=labs)


# --------------------------------------------------------------------------- Auswahl
# Jedes Bild wurde einzeln (Gesamtbild + Ausschnitt) mit dem Read-Tool gesichtet. Im Bild nur Seitenmarker (L/R).
# Verworfen u. a.: weitere Wulstfrakturen (6029, 5527, 1114, 0925, 1795, 4739 – Wulst nicht eindeutig), Kahnbeinfrakturen
# (0504, 1891 – Frakturlinie nur als feines Verdichtungsband, nicht eindeutig), Gipsbilder mit grobem
# Gittermuster (2972, 1583, 5965), weitere Paare (2695, 4366, 0482, 4549, 5386, 0646, 4308).
URHEBER = ("Eszter Nagy, Michael Janisch, Franko Hržić, Erich Sorantin, Sebastian Tschauner "
           "(Medizinische Universität Graz)")
ZITATION = ("Nagy E, Janisch M, Hržić F, Sorantin E, Tschauner S. A pediatric wrist trauma X-ray dataset "
            "(GRAZPEDWRI-DX) for machine learning. Sci Data. 2022;9:222. doi:10.1038/s41597-022-01328-z. "
            "Datensatz: figshare, doi:10.6084/m9.figshare.14825193 (Version 2)")
NAMENSNENNUNG = ("Bild: Nagy E et al., GRAZPEDWRI-DX, figshare (2022), doi:10.6084/m9.figshare.14825193, "
                 "CC BY 4.0, bearbeitet")
GEPRUEFT = "Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
FACH = "Radiologie; Kinderchirurgie/Kindertraumatologie; Notfallmedizin"
HINWEIS = ("Seite, Projektion, Alter und Geschlecht laut Datensatz (dataset.csv/Dateiname), Seitenmarker im Bild; "
           "Projektion 1 ist im Datensatz als 'projection_ap' getaggt. AO-Code (AO-Kinderklassifikation, laut "
           "Datensatz AO/OTA 2018) und Objektannotationen stammen von den Kinderradiologen des Datensatzes; die "
           "Beschreibung ist zusätzlich aus dem Bild abgeleitet. Nutzungsbedingung des Datensatzes: kein Versuch "
           "der Re-Identifikation von Patientinnen und Patienten.")
P_LO, P_HI = 0.5, 99.5
RAHMEN = {"fracture": ((255, 210, 0), "gelb"), "periostealreaction": ((0, 210, 255), "türkis"),
          "pronatorsign": ((0, 230, 110), "grün"), "softtissue": ((255, 0, 200), "magenta")}
KLASSE_DE = {"fracture": "Fraktur", "periostealreaction": "Periostreaktion", "pronatorsign": "Pronator-quadratus-Zeichen",
             "softtissue": "Weichteilschwellung", "metal": "Metall", "text": "Text/Seitenmarker",
             "boneanomaly": "Knochenanomalie", "bonelesion": "Knochenläsion", "foreignbody": "Fremdkörper"}

AUSWAHL = [
    dict(stem="1334_0690187536_01_WRI-L1_M015", markiert=("fracture",),
         befund="Radiusfraktur-distal-Styloid-ulnae-ap",
         titel="Distale Radiusfraktur mit Abriss des Processus styloideus ulnae, a.p.",
         diagnose="Komplette metaphysäre distale Radiusfraktur mit Abrissfraktur des Processus styloideus ulnae "
                  "(AO 23r-M/3.1; 23u-E/7)",
         modalitaet="Röntgen Handgelenk a.p. (Jugendlicher), Erstuntersuchung",
         region="Linkes Handgelenk/distaler Unterarm",
         beschreibung=(
             "A.p.-Aufnahme des linken Handgelenks eines 15-jährigen Jugendlichen mit distalem Unterarm, Handwurzel "
             "und Mittelhandbasen; Seitenmarker „L“ rechts oben. Etwa 1,5–2 cm proximal der Radiusgelenkfläche "
             "zieht quer durch die distale Radiusmetaphyse eine Frakturzone mit bandförmiger Verdichtung durch "
             "Überlagerung bzw. Einstauchung der Fragmente; die Gelenkfläche ist nicht erkennbar beteiligt. Die "
             "Spitze des Processus styloideus ulnae ist als kleines, unregelmäßig begrenztes Fragment abgelöst. Die "
             "distalen Wachstumsfugen von Radius und Ulna sind fast geschlossen, die Handwurzelknochen stehen "
             "regelrecht."),
         lernhinweise=(
             "Die distale Radiusfraktur ist die häufigste Fraktur im Kindes- und Jugendalter; bei fast "
             "geschlossenen Fugen ähnelt sie der Extensionsfraktur des Erwachsenen (Colles-Typ). In der "
             "a.p.-Aufnahme zeigt sich eine verschobene Fraktur oft nur als Verdichtungsband – die Fehlstellung wird "
             "erst seitlich sichtbar; den Processus styloideus ulnae immer mitbeurteilen."),
         extra="Gleiche Untersuchung wie die seitliche Aufnahme 1334_0690187578_01_WRI-L2_M015."),
    dict(stem="1334_0690187578_01_WRI-L2_M015", markiert=("fracture", "pronatorsign"),
         befund="Radiusfraktur-distal-seitlich-dorsal",
         titel="Distale Radiusfraktur mit dorsaler Abkippung und Pronator-quadratus-Zeichen, seitlich",
         diagnose="Komplette metaphysäre distale Radiusfraktur, dorsal abgekippt (Extensionstyp), mit "
                  "Pronator-quadratus-Zeichen (AO 23r-M/3.1; 23u-E/7)",
         modalitaet="Röntgen Handgelenk seitlich (Jugendlicher), Erstuntersuchung",
         region="Linkes Handgelenk/distaler Unterarm",
         beschreibung=(
             "Seitliche Aufnahme desselben linken Handgelenks (gleiche Untersuchung wie die a.p.-Aufnahme); "
             "Seitenmarker „L“ rechts oben, Handrücken im Bild links, Hohlhand rechts. Die distale Radiusmetaphyse "
             "ist komplett frakturiert: Das distale Fragment mit der Gelenkfläche ist nach dorsal verschoben und "
             "abgekippt, palmarseitig springt die Bruchkante des proximalen Fragments stufenförmig vor. Palmar der "
             "Fraktur ist der Pronator-quadratus-Fettstreifen nicht mehr als schmale Aufhellungslinie abzugrenzen, "
             "die Weichteile sind vorgewölbt (Pronator-quadratus-Zeichen durch das Frakturhämatom). Die Ulna "
             "projiziert sich teilweise über den Radius."),
         lernhinweise=(
             "Erst die seitliche Aufnahme zeigt die therapieentscheidende dorsale Abkippung und Verschiebung "
             "(Extensionsfraktur). Das Pronator-quadratus-Zeichen – Vorwölbung oder Auslöschung des palmaren "
             "Fettstreifens – ist ein indirektes Frakturzeichen und hilft, auch diskrete Frakturen zu erkennen."),
         extra="Gleiche Untersuchung wie die a.p.-Aufnahme 1334_0690187536_01_WRI-L1_M015."),
    dict(stem="1825_0745271975_01_WRI-L1_F010", markiert=("fracture",),
         befund="Wulstfraktur-Radius-Ulna-distal",
         titel="Wulstfrakturen (Torusfrakturen) von distalem Radius und Ulna, a.p.",
         diagnose="Inkomplette metaphysäre Frakturen von distalem Radius und Ulna (Wulst-/Torusfrakturen, "
                  "AO 23-M/2.1)",
         modalitaet="Röntgen Handgelenk a.p. (Kind), Erstuntersuchung",
         region="Linkes Handgelenk/distaler Unterarm",
         beschreibung=(
             "A.p.-Aufnahme des linken Handgelenks eines 10-jährigen Mädchens; Seitenmarker „L“ links oben. Etwa "
             "2 cm proximal der Wachstumsfuge zeigt die radiale Kortikalis der distalen Radiusmetaphyse eine kleine, "
             "stufenförmige Vorwölbung (Wulst) ohne durchgehende Frakturlinie. Auf ähnlicher Höhe ist auch die zum "
             "Radius gewandte Kortikalis der distalen Ulnametaphyse leicht eingeknickt. Keine Achsabweichung und "
             "keine Verschiebung; die Wachstumsfugen von Radius und Ulna sind offen und regelrecht, die Handwurzel "
             "ist unauffällig."),
         lernhinweise=(
             "Wulst- bzw. Torusfrakturen sind stabile Stauchungsbrüche der kindlichen Metaphyse nach Sturz auf die "
             "ausgestreckte Hand und oft nur als kleine Vorwölbung oder Knickung der Kortikalis sichtbar – die "
             "Kortikalis daher in beiden Ebenen lückenlos verfolgen. Sie heilen meist nach kurzer Ruhigstellung "
             "folgenlos; abzugrenzen sind Grünholzfrakturen mit Unterbrechung der Gegenkortikalis."),
         extra="Am linken Bildrand neben dem Seitenmarker der Rand einer Markerhalterung (ohne Text)."),
    dict(stem="6027_0403644262_01_WRI-L2_M013", markiert=("fracture",),
         befund="Salter-Harris-II-Fraktur-Radius",
         titel="Epiphysenlösung des distalen Radius (Salter-Harris II), seitlich",
         diagnose="Epiphysenfraktur Salter-Harris II des distalen Radius mit dorsaler Verschiebung (AO 23r-E/2.1; "
                  "laut Datensatz zusätzlich 23u-E/7)",
         modalitaet="Röntgen Handgelenk seitlich mit Unterarm (Kind), Erstuntersuchung",
         region="Linkes Handgelenk/distaler Unterarm",
         beschreibung=(
             "Seitliche Aufnahme von linkem Handgelenk und Unterarm eines 13-jährigen Jungen; Seitenmarker „L“ "
             "links oben, Handrücken im Bild links. Die distale Radiusepiphyse ist mit der Wachstumsfuge gegenüber "
             "der Metaphyse nach dorsal verschoben und leicht abgekippt. Dorsal hängt ein dreieckiges "
             "metaphysäres Fragment an der Epiphyse (Thurston-Holland-Fragment): Die Fraktur verläuft durch die "
             "Wachstumsfuge und tritt dorsal durch die Metaphyse aus – typisch für eine Salter-Harris-II-"
             "Verletzung. Die Handwurzel folgt der verschobenen Epiphyse; die laut Datensatz begleitende "
             "Abrissfraktur des Processus styloideus ulnae ist in dieser Projektion nicht abgrenzbar."),
         lernhinweise=(
             "Salter-Harris-II-Frakturen sind die häufigsten Verletzungen der Wachstumsfuge; der metaphysäre Keil "
             "liegt auf der Seite, zu der die Epiphyse verschoben ist. Reposition schonend und frühzeitig, im "
             "Verlauf auf Zeichen eines vorzeitigen Fugenschlusses (Wachstumsstörung) achten."),
         extra=""),
    dict(stem="3760_0399071690_04_WRI-L1_M008", markiert=("fracture", "periostealreaction"),
         befund="Periostreaktion-Kallus-Unterarmfraktur",
         titel="Heilende distale Unterarmfraktur mit Periostreaktion (Kallus), a.p.",
         diagnose="Komplette metaphysäre Fraktur von distalem Radius und Ulna (AO 23-M/3.1) in Heilung mit "
                  "periostaler Knochenneubildung; Osteopenie laut Datensatz",
         modalitaet="Röntgen Handgelenk a.p. (Kind), Verlaufskontrolle",
         region="Linkes Handgelenk/distaler Unterarm",
         beschreibung=(
             "A.p.-Aufnahme des linken Handgelenks eines 8-jährigen Jungen bei der vierten Untersuchung derselben "
             "Verletzung (Verlaufskontrolle); Seitenmarker „L“ links unten. Distale Radius- und Ulnametaphyse "
             "zeigen jeweils eine quere Frakturzone mit unregelmäßigen Aufhellungen und Randsklerose, die "
             "Frakturspalten sind noch teilweise abgrenzbar. Proximal der Frakturen liegt entlang der äußeren "
             "Kortikalis von Radius (radialseitig) und Ulna (ulnarseitig) eine feine, parallel verlaufende "
             "periostale Knochenneubildung (Periostreaktion als Zeichen der Kallusbildung). Die Knochenstruktur ist "
             "etwas aufgelockert (im Datensatz als Osteopenie markiert, z. B. nach Ruhigstellung); die "
             "Wachstumsfugen sind offen."),
         lernhinweise=(
             "Periostreaktion und Kallus erscheinen beim Kind meist 7–14 Tage nach dem Trauma und können eine "
             "zunächst okkulte Fraktur nachträglich beweisen. Ohne passendes Trauma muss eine Periostreaktion an "
             "Osteomyelitis, Tumor oder Kindesmisshandlung denken lassen."),
         extra=""),
    dict(stem="1544_1290975868_02_WRI-R2_F009", markiert=("softtissue",),
         befund="Weichteilschwellung-dorsal-ohne-Fraktur",
         titel="Dorsale Weichteilschwellung am Handgelenk ohne Frakturnachweis, seitlich",
         diagnose="Weichteilschwellung dorsal am distalen Unterarm ohne sichtbare Fraktur (keine AO-Klassifikation "
                  "im Datensatz)",
         modalitaet="Röntgen Handgelenk seitlich (Kind), Erstuntersuchung",
         region="Rechtes Handgelenk/distaler Unterarm",
         beschreibung=(
             "Seitliche Aufnahme des rechten Handgelenks eines 9-jährigen Mädchens; Seitenmarker „R“ rechts oben, "
             "Hohlhand im Bild links, Handrücken rechts. Dorsal über dem distalen Radius sind die Weichteile auf "
             "einer Strecke von etwa 4 cm verbreitert und leicht vorgewölbt (im Datensatz als Weichteilschwellung "
             "annotiert). Radius, Ulna und Handwurzel zeigen keine Kortikalisunterbrechung, keinen Wulst und keine "
             "Stufe; die Wachstumsfugen sind offen und gleichmäßig weit. Für dieses Bild enthält der Datensatz "
             "keine Fraktur und keine AO-Klassifikation."),
         lernhinweise=(
             "Eine umschriebene Weichteilschwellung nach Trauma kann der einzige Röntgenhinweis auf eine okkulte "
             "Fraktur sein; bei anhaltendem Druckschmerz (z. B. über der distalen Radiusfuge oder dem Kahnbein) "
             "Ruhigstellung und klinische bzw. radiologische Verlaufskontrolle erwägen. Weichteile daher bei jeder "
             "Skelettaufnahme mitbeurteilen."),
         extra="Die Weichteilschwellung ist diskret; die Markierung zeigt die annotierte Region."),
    dict(stem="4541_0451947492_03_WRI-L1_M016", markiert=(),
         befund="Radiusfraktur-im-Gipsverband",
         titel="Distale Radiusfraktur im Gipsverband, a.p.",
         diagnose="Epiphysenfraktur des distalen Radius (Salter-Harris II, AO 23r-E/2.1) mit Abriss des Processus "
                  "styloideus ulnae (23u-E/7), Kontrolle im Gipsverband",
         modalitaet="Röntgen Handgelenk a.p. im Gipsverband (Jugendlicher), Verlaufskontrolle",
         region="Linkes Handgelenk/distaler Unterarm",
         beschreibung=(
             "A.p.-Aufnahme des linken Handgelenks eines 16-jährigen Jugendlichen im zirkulären Verband (dritte "
             "Untersuchung derselben Verletzung); Seitenmarker „L“ rechts. Der Verband umgibt Unterarm und Hand als "
             "strahlendichter Mantel mit feinem Gittermuster des Verbandmaterials (typisch für Kunststoffcast) und "
             "mindert Kontrast und Detailerkennbarkeit. In der distalen Radiusmetaphyse unmittelbar an der fast "
             "geschlossenen Wachstumsfuge verläuft eine feine quere Frakturlinie bei achsengerechter Stellung; die "
             "Spitze des Processus styloideus ulnae ist als kleines Fragment abgelöst. Handwurzel regelrecht."),
         lernhinweise=(
             "Kontrollaufnahmen im Gips dienen vor allem dem Ausschluss einer sekundären Dislokation; Frakturlinien "
             "sind durch das überlagernde Verbandmaterial schwerer zu beurteilen. Gittermuster und Verbandsränder "
             "nicht mit Pathologien verwechseln."),
         extra="Gips-/Castmaterial laut Datensatz-Tag 'cast'."),
    dict(stem="2541_1156541780_01_WRI-R1_M009", markiert=(),
         befund="Kirschner-Draht-Osteosynthese-Radius-Kind",
         titel="Distale Radiusfraktur nach Kirschner-Draht-Osteosynthese beim Kind, a.p.",
         diagnose="Komplette metaphysäre distale Radiusfraktur mit inkompletter Ulnafraktur (AO 23r-M/3.1; "
                  "23u-M/2.1), versorgt mit zwei Kirschner-Drähten",
         modalitaet="Röntgen Handgelenk a.p. (Kind), postoperative Kontrolle",
         region="Rechtes Handgelenk/distaler Unterarm",
         beschreibung=(
             "A.p.-Aufnahme des rechten Handgelenks eines 9-jährigen Jungen nach operativer Versorgung; "
             "Seitenmarker „R“ rechts unten. Zwei Kirschner-Drähte sind von radial-distal über den Processus "
             "styloideus radii schräg nach proximal-ulnar eingebracht, kreuzen die Wachstumsfuge und die "
             "Frakturzone der distalen Radiusmetaphyse und enden an der Gegenkortikalis; die außerhalb des Knochens "
             "liegenden Drahtenden sind hakenförmig umgebogen. Die Radiusfraktur steht achsengerecht, die "
             "Frakturlinie ist als quere Aufhellung noch sichtbar. In der distalen Ulnametaphyse auf gleicher Höhe "
             "laut Datensatz eine inkomplette Fraktur (Wulst/Grünholz) ohne Fehlstellung; die Wachstumsfugen sind "
             "offen."),
         lernhinweise=(
             "Die Kirschner-Draht-Osteosynthese ist bei instabilen kindlichen Radiusfrakturen ein Standardverfahren; "
             "glatte Drähte dürfen die Wachstumsfuge kreuzen. Im Verlauf auf Drahtlage und -wanderung, sekundäre "
             "Dislokation und Infektzeichen achten; die Drähte werden nach wenigen Wochen entfernt."),
         extra="Metallimplantat laut Datensatz-Tag 'metal'."),
    dict(stem="5964_0775746431_04_WRI-R1_M016", markiert=(),
         befund="Plattenosteosynthese-Radius-Kahnbeinschraube",
         titel="Plattenosteosynthese des distalen Radius und Kahnbeinschraube, a.p.",
         diagnose="Distale Radiusfraktur (AO 23r-M/3.1) nach winkelstabiler Plattenosteosynthese, Kahnbeinfraktur "
                  "(AO 72B(b)) nach Schraubenosteosynthese, Abriss des Processus styloideus ulnae (23u-E/7)",
         modalitaet="Röntgen Handgelenk a.p. (Jugendlicher), postoperative Verlaufskontrolle",
         region="Rechtes Handgelenk/distaler Unterarm",
         beschreibung=(
             "A.p.-Aufnahme des rechten Handgelenks eines 16-jährigen Jugendlichen (vierte Untersuchung derselben "
             "Verletzung); Seitenmarker „R“ rechts. Am distalen Radius liegt eine anatomisch geformte winkelstabile "
             "Platte mit mehreren Schrauben bzw. Stiften knapp unter der Gelenkfläche und drei Schaftschrauben; die "
             "Frakturzone in der distalen Metaphyse ist noch als quere Aufhellung abgrenzbar. Im Kahnbein liegt "
             "eine schräg verlaufende Schraube quer zur Frakturebene der Taille. Die Spitze des Processus styloideus "
             "ulnae ist als kleines, abgerundetes Fragment abgelöst; die Knochenstruktur ist leicht aufgelockert "
             "(im Datensatz als Osteopenie markiert), die Wachstumsfugen sind weitgehend geschlossen."),
         lernhinweise=(
             "Bei Jugendlichen mit (fast) geschlossenen Fugen werden instabile distale Radiusfrakturen wie bei "
             "Erwachsenen häufig mit (meist palmarer) winkelstabiler Platte versorgt; die Schraubenlage wird in zwei "
             "Ebenen kontrolliert. Kahnbeinfrakturen werden leicht übersehen und können zu Pseudarthrose und "
             "Nekrose des proximalen Pols führen."),
         extra=("Ob die Platte palmar oder dorsal liegt, ist in der a.p.-Projektion nicht sicher zu entscheiden. "
                "Metallimplantate laut Datensatz-Tag 'metal'.")),
    dict(stem="4449_0303366382_01_WRI-R1_F009", markiert=(),
         befund="Normalbefund-Handgelenk-ap-Kind",
         titel="Normales kindliches Handgelenk a.p. (9 Jahre)",
         diagnose="Normalbefund (keine Fraktur; außer dem Seitenmarker keine Annotation)",
         modalitaet="Röntgen Handgelenk a.p. (Kind), Erstuntersuchung",
         region="Rechtes Handgelenk mit Mittelhand und distalem Unterarm",
         beschreibung=(
             "A.p.-Aufnahme des rechten Handgelenks eines 9-jährigen Mädchens mit distalem Unterarm, Handwurzel "
             "und Mittelhand; Seitenmarker „R“ rechts. Die Wachstumsfugen von distalem Radius und distaler Ulna "
             "sind offen, glatt begrenzt und gleichmäßig breit, ebenso die Fugen der Mittelhandknochen (distal an "
             "Mittelhand II–V, proximal am ersten Mittelhandknochen). Die Handwurzelknochen sind altersentsprechend "
             "ossifiziert und noch rundlich. Die Kortikalis von Radius und Ulna ist durchgehend glatt, ohne Wulst "
             "oder Stufe; Weichteile unauffällig."),
         lernhinweise=(
             "Offene Wachstumsfugen sind glatt begrenzte, gleichmäßig breite Aufhellungsbänder und dürfen nicht mit "
             "Frakturlinien verwechselt werden; im Zweifel helfen Seitenvergleich oder ein Skelettalter-Atlas. "
             "Geeignet als Normalbefund zum Vergleich mit den Frakturbildern dieser Serie."),
         extra="Gleiche Untersuchung wie die seitliche Aufnahme 4449_0303366435_01_WRI-R2_F009."),
    dict(stem="4449_0303366435_01_WRI-R2_F009", markiert=(),
         befund="Normalbefund-Handgelenk-seitlich-Kind",
         titel="Normales kindliches Handgelenk seitlich (9 Jahre)",
         diagnose="Normalbefund (keine Fraktur; außer dem Seitenmarker keine Annotation)",
         modalitaet="Röntgen Handgelenk seitlich (Kind), Erstuntersuchung",
         region="Rechtes Handgelenk mit distalem Unterarm",
         beschreibung=(
             "Seitliche Aufnahme desselben rechten Handgelenks (gleiche Untersuchung wie die a.p.-Aufnahme); "
             "Seitenmarker „R“ rechts, Hohlhand im Bild links. Radius und Ulna überlagern sich weitgehend; die "
             "distale Radiusepiphyse sitzt der Metaphyse ohne Verschiebung auf, die Wachstumsfuge ist gleichmäßig "
             "breit. Radius, Lunatum und Kapitatum stehen in einer Achse, die dorsale und palmare Kortikalis der "
             "Metaphyse ist glatt ohne Wulst. Die Weichteile sind schlank, ohne Schwellung."),
         lernhinweise=(
             "In der seitlichen Aufnahme werden Abkippungen der Epiphyse, dorsale Wulstbildungen und indirekte "
             "Zeichen (Pronator-quadratus-Zeichen, Weichteilschwellung) beurteilt – deshalb gehört sie immer zur "
             "Standarddiagnostik (Handgelenk in zwei Ebenen)."),
         extra="Gleiche Untersuchung wie die a.p.-Aufnahme 4449_0303366382_01_WRI-R1_F009."),
]

CSV_FELDER = ("ao_classification", "projection", "laterality", "initial_exam", "cast", "metal", "osteopenia",
              "fracture_visible", "diagnosis_uncertain")
PROJ = {"1": "ap", "2": "lat", "3": "oblique"}


def patient_text(r):
    g = {"M": "männlich", "F": "weiblich"}.get(r["gender"], "Geschlecht unbekannt")
    alter = r["age"].replace(".", ",")
    return f"{g}, {alter} Jahre"


def build():
    rows, labels, ort = tabelle()
    info = {r["filestem"]: r for r in rows}
    for alt in STAGE.glob("*.png"):                     # sauberer Neuaufbau (nur eigene Staging-Dateien)
        alt.unlink()
    (STAGE / "manifest.jsonl").unlink(missing_ok=True)
    man = kt.Manifest(KEY)
    for a in AUSWAHL:
        stem = a["stem"]
        r = info[stem]
        src = KAND / f"{stem}.png"
        roh = Image.open(src)
        assert roh.mode == "I;16", (stem, roh.mode)
        arr = np.array(roh)
        acht = Image.fromarray(kt.to_uint8(arr, P_LO, P_HI))
        w, h = acht.size
        assert max(w, h) <= 2048
        stamm = f"{KEY}_{stem}_{kt.slug(a['befund'])}"
        ziel = STAGE / f"{stamm}.png"
        kt.save_png(acht, ziel)
        objs = labels.get(stem, [])
        zaehl = {}
        for o in objs:
            zaehl[o[0]] = zaehl.get(o[0], 0) + 1
        label = ("dataset.csv: " + "; ".join(f"{k}='{r[k]}'" for k in CSV_FELDER)
                 + f" (projection {r['projection']} = {PROJ.get(r['projection'], '?')}); YOLO-Objekte: "
                 + ", ".join(f"{k} ×{v}" for k, v in zaehl.items()))
        teil, member, _ = ort[stem]
        umwandlung = (f"aus 16-bit-Graustufen-PNG in 8 bit umgewandelt (lineare Fensterung zwischen 0,5. und 99,5. "
                      f"Perzentil der Grauwerte); Bildgröße {w} × {h} px unverändert, verlustfrei als PNG gespeichert")
        hinweise = (HINWEIS + (" " + a["extra"] if a["extra"] else "")).strip()
        gemeinsam = dict(
            quelle_key=KEY,
            fachgebiet=FACH,
            modalitaet=a["modalitaet"],
            modalitaet_kurz="Roentgen-Handgelenk",
            koerperregion=a["region"],
            diagnose=a["diagnose"],
            lernhinweise=a["lernhinweise"],
            patient=patient_text(r),
            label_original=label,
            original_id=f"{stem}.png (in {teil})",
            original_url=f"{TEILE[teil]}#{member}",
            datensatz_url=DATENSATZ_URL,
            lizenz="CC BY 4.0",
            lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"],
            urheber=URHEBER,
            namensnennung=NAMENSNENNUNG,
            zitation=ZITATION,
            geprueft=GEPRUEFT,
        )
        man.add(staging_datei=str(ziel), befund_kurz=a["befund"], titel=a["titel"],
                beschreibung=a["beschreibung"], hinweise=hinweise, bearbeitung=umwandlung, **gemeinsam)
        print("OK", ziel.name, acht.size)
        if a["markiert"]:
            assert len(kt.slug(a["befund"] + "-markiert", 99)) <= 48, a["befund"]
            rgb = acht.convert("RGB")
            d = ImageDraw.Draw(rgb)
            pad, breite = 3, 3
            for kl in a["markiert"]:
                for _, (x0, y0, x1, y1) in boxen_px(labels, stem, (w, h), kl):
                    d.rectangle((max(0, x0 - pad), max(0, y0 - pad), min(w - 1, x1 + pad), min(h - 1, y1 + pad)),
                                outline=RAHMEN[kl][0], width=breite)
            ziel_m = STAGE / f"{stamm}_markiert.png"
            kt.save_png(rgb, ziel_m)
            legende = ", ".join(f"{RAHMEN[kl][1]} = {KLASSE_DE[kl]}" for kl in a["markiert"])
            satz = f"In dieser Fassung sind die Annotationen des Datensatzes als farbige Rahmen eingezeichnet ({legende})."
            man.add(staging_datei=str(ziel_m), befund_kurz=a["befund"] + "-markiert",
                    titel=a["titel"] + " (markiert)",
                    beschreibung=a["beschreibung"] + " " + satz,
                    hinweise=hinweise + " Markierung = Rechteck-Annotation des Datensatzes (YOLO-Format), nicht pixelgenau.",
                    bearbeitung=(umwandlung + f"; zusätzlich in RGB umgewandelt und die YOLO-Annotationsboxen des "
                                 f"Datensatzes als Rahmen eingezeichnet ({legende}; Linienstärke {breite} px, "
                                 f"{pad} px nach außen erweitert)"),
                    **gemeinsam)
            print("OK", ziel_m.name)
    print("Einträge:", len(man.entries()))



# =========================================================================== VIELFALT 15.12.2026
# Erweiterung nach Nachtrag „Vielfalt“: weitere Frakturtypen, Altersgruppen und Normalbefunde neuer Patientinnen
# und Patienten, ausschließlich aus den bereits geladenen Kandidaten (raw/GRAZPEDWRI-DX/kandidaten, 16 bit).
# ACHTUNG: build() baut das Staging komplett neu auf (löscht alle PNGs) – danach immer „vielfalt“ ausführen.
# Bestehende Einträge (AUSWAHL) bleiben unverändert; bei ihnen wird nur das Feld „vielfalt“ ergänzt.
#     python3 -I GRAZPEDWRI-DX.py vielfalt_sheets   # Kontaktbogen der Vorauswahl (12 Kacheln, Annotationen eingezeichnet)
#     python3 -I GRAZPEDWRI-DX.py vielfalt          # neue Einträge + Feld „vielfalt“ (idempotent)
V_VORAUSWAHL = ["4673_1240375256_04_WRI-L1_M012", "5276_0658294692_01_WRI-L1_F011", "5324_0981338088_02_WRI-L1_M011",
                "5380_0384417642_01_WRI-R1_M013", "5271_0280502712_01_WRI-L1_F004", "3208_0912695908_01_WRI-L1_F005",
                "4404_0506324472_01_WRI-R2_M011", "0500_0515510361_01_WRI-L2_M012", "1879_0912772348_05_WRI-L1_F012",
                "0724_0629202147_01_WRI-L1_F016", "1310_0983609589_01_WRI-R2_F012", "3052_0406007131_01_WRI-L2_M004"]


def vielfalt_sheets():
    rows, labels, _ = tabelle()
    info = {r["filestem"]: r for r in rows}
    tmp = INTERN / "tmp_vielfalt"
    tmp.mkdir(parents=True, exist_ok=True)
    files, labs = [], []
    for stem in V_VORAUSWAHL:
        acht, _, _, size = lade_8bit(stem, P_LO, P_HI)
        rgb = acht.convert("RGB")
        d = ImageDraw.Draw(rgb)
        for kl, b in boxen_px(labels, stem, size):
            if kl != "text":
                d.rectangle(b, outline=FARBEN[kl], width=3)
        t = tmp / f"{stem}.jpg"
        rgb.save(t, quality=88)
        files.append(t)
        r = info[stem]
        labs.append(f"{stem[:4]} {r['gender']}{r['age']} {r['laterality']} p{r['projection']} {r['ao_classification'][:18]}")
    kt.contact_sheet(files, INTERN / "vielfalt_0.jpg", cols=4, cell=330, labels=labs)
    print(INTERN / "vielfalt_0.jpg")


GEPRUEFT_BOGEN = "Ja – Kontaktbogen-Sichtung (KI) mit Ausschnitt der Frakturregion in Originalauflösung, ärztliche Freigabe empfohlen"
# Feste Auswahl (Sichtung: _intern/vielfalt_0.jpg, Frakturausschnitte _intern/vielfalt_zoom_0.jpg). Nicht übernommen:
# Kahnbeinfrakturen 4673, 5380, 5276, 5324 (Frakturlinie im Bild nicht eindeutig), Wulstfrakturen 5271/3208 (Wulst
# nur angedeutet), 0500/1879 (ähnlich zu vorhandenen Einträgen: Salter-Harris II bzw. Periostreaktion).
AUSWAHL_VIELFALT = [
    dict(stem="4404_0506324472_01_WRI-R2_M011", markiert=("fracture", "pronatorsign", "softtissue"),
         befund="Radiusfraktur-disloziert-Pronator",
         titel="Dislozierte distale Unterarmfraktur mit Pronator- und Weichteilzeichen, seitlich",
         diagnose="Komplette metaphysäre distale Radiusfraktur, verschoben, mit inkompletter metaphysärer "
                  "Ulnafraktur (AO 23r-M/3.1; 23u-M/2.1), Pronator-quadratus-Zeichen und Weichteilschwellung",
         region="Rechtes Handgelenk/distaler Unterarm",
         beschreibung="Seitliche Aufnahme des rechten Handgelenks eines 11-jährigen Jungen mit distalem Unterarm, Handwurzel und Mittelhandbasen; Seitenmarker „R“ rechts oben. Die distale Radiusmetaphyse ist komplett frakturiert: das distale Fragment ist gegenüber dem Schaft verschoben, die Fragmentenden überlappen sich und lassen einen spitzen Kortikalissporn erkennen. An der Ulna eine inkomplette metaphysäre Fraktur auf ähnlicher Höhe. Der volare Fettstreifen über dem M. pronator quadratus ist vorgewölbt bzw. verstrichen (Pronator-quadratus-Zeichen), die Weichteile sind geschwollen; die Wachstumsfugen sind offen.",
         lernhinweise="Komplette, verschobene distale Unterarmfrakturen werden beim Kind meist geschlossen reponiert und ggf. mit Kirschner-Drähten fixiert; das Korrekturpotenzial hängt von Alter und Fugennähe ab. Das Pronator-quadratus-Zeichen und die Weichteilschwellung sind indirekte Frakturzeichen – in der seitlichen Aufnahme gezielt danach suchen.",
         extra="",
         vielfalt="Komplett verschobene distale Radiusfraktur mit Ulnabeteiligung und indirekten Frakturzeichen bei einem 11-jährigen Jungen (seitlich) – deutlich stärker disloziert als die übrigen Frakturen im Archiv; drei Annotationsarten in der markierten Fassung."),
    dict(stem="3052_0406007131_01_WRI-L2_M004", markiert=("fracture",),
         befund="Biegungsfraktur-Radius-Ulna-Kleinkind",
         titel="Biegungsfraktur von distalem Radius und Ulna mit Achsknick beim Kleinkind, seitlich",
         diagnose="Inkomplette metaphysäre Fraktur von distalem Radius und Ulna (Biegungs-/Wulstfraktur, AO 23-M/2.1)",
         region="Linkes Handgelenk/distaler Unterarm",
         beschreibung="Seitliche Aufnahme des linken Handgelenks und distalen Unterarms eines 4-jährigen Jungen; Seitenmarker „L“ links im Bild. Etwa 1 cm proximal der distalen Wachstumsfugen sind Radius- und Ulnametaphyse gemeinsam abgeknickt: die Kortikalis zeigt eine scharfe Knickbildung bzw. Stauchung ohne komplette Durchtrennung, die distalen Abschnitte stehen leicht abgewinkelt (zwei Frakturboxen des Datensatzes). Die Epiphysenkerne sind klein und rundlich, die Wachstumsfugen breit offen.",
         lernhinweise="Inkomplette Frakturen (Wulst-, Biegungs- und Grünholzfrakturen) sind typisch für das elastische kindliche Skelett; im seitlichen Bild lässt sich der Achsknick am besten ausmessen. Je jünger das Kind und je fugennäher die Fraktur, desto mehr Fehlstellung korrigiert sich durch Wachstum.",
         extra="",
         vielfalt="Jüngster Patient der Handgelenk-Gruppe (4 Jahre) mit gemeinsamer Biegungsfraktur von Radius und Ulna und sichtbarem Achsknick – im Gegensatz zur Wulstfraktur der 10-Jährigen und zu den Frakturen Jugendlicher."),
    dict(stem="0724_0629202147_01_WRI-L1_F016", markiert=(),
         befund="Normalbefund-Handgelenk-ap-Jugendliche",
         titel="Normales Handgelenk a.p. einer Jugendlichen (fast geschlossene Fugen)",
         diagnose="Normalbefund (keine Fraktur laut Datensatz)",
         region="Linkes Handgelenk/distaler Unterarm",
         beschreibung="A.p.-Aufnahme des linken Handgelenks einer 16-jährigen Jugendlichen mit distalem Unterarm, Handwurzel und Mittelhandbasen; Seitenmarker „L“ links im Bild. Die distalen Wachstumsfugen von Radius und Ulna sind nur noch als schmale Linien abgrenzbar und weitgehend verknöchert. Alle Handwurzelknochen sind vollständig ausgebildet, die Gelenkspalten gleichmäßig weit; keine Frakturlinie, keine Kortikalisunterbrechung, Weichteile unauffällig.",
         lernhinweise="Mit zunehmendem Alter schließen sich die Fugen – das Röntgenbild nähert sich dem des Erwachsenen an. Beim Vergleich mit Bildern jüngerer Kinder lernt man, normale Fugen und Knochenkerne nicht als Fraktur zu deuten.",
         extra="",
         vielfalt="Normalbefund kurz vor dem Fugenschluss (16-jährige Jugendliche) – Gegenstück zum Normalbefund eines 9-jährigen Mädchens mit breit offenen Fugen."),
    dict(stem="1310_0983609589_01_WRI-R2_F012", markiert=(),
         befund="Normalbefund-Handgelenk-seitlich-12J",
         titel="Normales Handgelenk seitlich (12-jährige Patientin)",
         diagnose="Normalbefund (keine Fraktur laut Datensatz)",
         region="Rechtes Handgelenk/distaler Unterarm",
         beschreibung="Seitliche Aufnahme des rechten Handgelenks einer 12-jährigen Patientin mit distalem Unterarm, Handwurzel und Mittelhand; Seitenmarker „R“ rechts im Bild. Radius und Ulna projizieren sich übereinander, die distale Radiusfuge ist offen und regelrecht weit. Handwurzelknochen und Mittelhand überlagern sich projektionsbedingt; Kortikalis glatt, kein vorgewölbter Pronator-Fettstreifen, keine Weichteilschwellung.",
         lernhinweise="Im seitlichen Bild ist der volare Pronator-quadratus-Fettstreifen beim Normalbefund schmal und gerade; seine Vorwölbung ist ein indirektes Frakturzeichen. Die Radiusgelenkfläche ist normalerweise leicht nach volar geneigt.",
         extra="",
         vielfalt="Seitlicher Normalbefund einer 12-Jährigen (andere Patientin und Altersstufe als der seitliche Normalbefund der 9-Jährigen) – Vergleichsbild zu den seitlichen Frakturaufnahmen."),
]

VIELFALT_ALT = {
    "1334_0690187536": "Distale Radiusfraktur mit Abriss des Processus styloideus ulnae bei einem 15-jährigen Jugendlichen (a.p., fast geschlossene Fugen); seitliche Aufnahme derselben Untersuchung im Archiv.",
    "1334_0690187578": "Seitliche Aufnahme derselben Untersuchung wie die a.p.-Aufnahme (15-Jähriger) – Lernziel: die dorsale Abkippung wird erst in der zweiten Ebene sichtbar.",
    "1825_0745271975": "Wulstfraktur von Radius und Ulna bei einem 10-jährigen Mädchen – inkomplette Fraktur ohne Achsknick; daneben die Biegungsfraktur mit Achsknick eines 4-jährigen Jungen.",
    "6027_0403644262": "Salter-Harris-II-Fraktur bei einem 13-jährigen Jungen – einzige Fugenverletzung im Archiv.",
    "3760_0399071690": "Heilungsstadium mit Periostreaktion und Kallus (8-jähriger Junge, Folgeuntersuchung).",
    "1544_1290975868": "Weichteilschwellung ohne sichtbare Fraktur (9-jähriges Mädchen) – Grenzfall zwischen Normalbefund und okkulter Fraktur.",
    "4541_0451947492": "Radiusfraktur im Gipsverband (16-jähriger Jugendlicher) – der Gips überlagert die Knochenstruktur.",
    "2541_1156541780": "Versorgung einer Radiusfraktur mit Kirschner-Drähten (9-jähriger Junge).",
    "5964_0775746431": "Plattenosteosynthese am Radius und Kahnbeinschraube (16-jähriger Jugendlicher) – Implantatbild.",
    "4449_0303366382": "Normalbefund a.p. eines 9-jährigen Mädchens mit breit offenen Fugen; daneben der Normalbefund einer 16-Jährigen kurz vor Fugenschluss.",
    "4449_0303366435": "Seitliche Normalaufnahme derselben Untersuchung (9-Jährige); ein weiterer seitlicher Normalbefund stammt von einer 12-Jährigen.",
}


def vielfalt():
    """Ergänzt „vielfalt“ bei bestehenden Einträgen und baut AUSWAHL_VIELFALT (idempotent; KEIN Neuaufbau wie build())."""
    rows, labels, ort = tabelle()
    info = {r["filestem"]: r for r in rows}
    man = kt.Manifest(KEY)
    rows_m = man.entries()
    for e in rows_m:
        k = "_".join(e["original_id"].split("_")[:2])
        if k in VIELFALT_ALT:
            e["vielfalt"] = VIELFALT_ALT[k] + (" Markierte Lösungsfassung."
                                               if e["staging_datei"].endswith("_markiert.png") else "")
    man.path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rows_m), encoding="utf-8")
    for a in AUSWAHL_VIELFALT:
        stem = a["stem"]
        r = info[stem]
        roh = Image.open(KAND / f"{stem}.png")
        assert roh.mode == "I;16", (stem, roh.mode)
        acht = Image.fromarray(kt.to_uint8(np.array(roh), P_LO, P_HI))
        w, h = acht.size
        assert max(w, h) <= 2048
        stamm = f"{KEY}_{stem}_{kt.slug(a['befund'])}"
        ziel = STAGE / f"{stamm}.png"
        kt.save_png(acht, ziel)
        zaehl = {}
        for o in labels.get(stem, []):
            zaehl[o[0]] = zaehl.get(o[0], 0) + 1
        label = ("dataset.csv: " + "; ".join(f"{k}='{r[k]}'" for k in CSV_FELDER)
                 + f" (projection {r['projection']} = {PROJ.get(r['projection'], '?')}); YOLO-Objekte: "
                 + ", ".join(f"{k} ×{v}" for k, v in zaehl.items()))
        teil, member, _ = ort[stem]
        alter = float(r["age"])
        gruppe = "Kleinkind" if alter < 6 else ("Kind" if alter < 13 else "Jugendliche/r")
        projektion = {"1": "a.p.", "2": "seitlich"}.get(r["projection"], "schräg")
        modal = (f"Röntgen Handgelenk {projektion} ({gruppe}), "
                 + ("Erstuntersuchung" if r["initial_exam"] == "1" else "Folgeuntersuchung laut Datensatz"))
        umwandlung = (f"aus 16-bit-Graustufen-PNG in 8 bit umgewandelt (lineare Fensterung zwischen 0,5. und 99,5. "
                      f"Perzentil der Grauwerte); Bildgröße {w} × {h} px unverändert, verlustfrei als PNG gespeichert")
        hinweise = HINWEIS + " Vielfalts-Erweiterung vom 15.12.2026."
        gemeinsam = dict(
            quelle_key=KEY, fachgebiet=FACH, modalitaet=modal, modalitaet_kurz="Roentgen-Handgelenk",
            koerperregion=a["region"], diagnose=a["diagnose"], lernhinweise=a["lernhinweise"],
            patient=patient_text(r), label_original=label, original_id=f"{stem}.png (in {teil})",
            original_url=f"{TEILE[teil]}#{member}", datensatz_url=DATENSATZ_URL, lizenz="CC BY 4.0",
            lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"], urheber=URHEBER, namensnennung=NAMENSNENNUNG,
            zitation=ZITATION, geprueft=GEPRUEFT_BOGEN,
        )
        man.add(staging_datei=str(ziel), befund_kurz=a["befund"], titel=a["titel"], beschreibung=a["beschreibung"],
                hinweise=hinweise, bearbeitung=umwandlung, vielfalt=a["vielfalt"], **gemeinsam)
        if a["markiert"]:
            assert len(kt.slug(a["befund"] + "-markiert", 99)) <= 48, a["befund"]
            rgb = acht.convert("RGB")
            d = ImageDraw.Draw(rgb)
            pad, breite = 3, 3
            for kl in a["markiert"]:
                for _, (x0, y0, x1, y1) in boxen_px(labels, stem, (w, h), kl):
                    d.rectangle((max(0, x0 - pad), max(0, y0 - pad), min(w - 1, x1 + pad), min(h - 1, y1 + pad)),
                                outline=RAHMEN[kl][0], width=breite)
            ziel_m = STAGE / f"{stamm}_markiert.png"
            kt.save_png(rgb, ziel_m)
            legende = ", ".join(f"{RAHMEN[kl][1]} = {KLASSE_DE[kl]}" for kl in a["markiert"])
            satz = f"In dieser Fassung sind die Annotationen des Datensatzes als farbige Rahmen eingezeichnet ({legende})."
            man.add(staging_datei=str(ziel_m), befund_kurz=a["befund"] + "-markiert", titel=a["titel"] + " (markiert)",
                    beschreibung=a["beschreibung"] + " " + satz, vielfalt=a["vielfalt"] + " Markierte Lösungsfassung.",
                    hinweise=hinweise + " Markierung = Rechteck-Annotation des Datensatzes (YOLO-Format), nicht pixelgenau.",
                    bearbeitung=(umwandlung + f"; zusätzlich in RGB umgewandelt und die YOLO-Annotationsboxen des "
                                 f"Datensatzes als Rahmen eingezeichnet ({legende}; Linienstärke {breite} px, "
                                 f"{pad} px nach außen erweitert)"),
                    **gemeinsam)
    print("Einträge:", len(man.entries()))

# =========================================================================== VIELFALT 19.12.2026
# Zweite Erweiterung (höchstens 8 neue Einträge): Salter-Harris-Frakturen weiterer Typen (I, III, IV), Implantate
# (Kirschner-Drähte, Platten) und eine eindeutige Kahnbeinfraktur. Neue Kandidaten werden – wie in kandidaten() –
# einzeln per HTTP-Range-Request aus den figshare-Bild-ZIPs gelesen (raw/GRAZPEDWRI-DX/kandidaten, 16 bit), die ZIPs
# werden nicht geladen. Auswahlgrundlage ist dataset.csv (AO-Code der Kinderklassifikation: E/1–E/4 = Salter-Harris
# I–IV, 72… = Skaphoid; Spalten cast, metal, initial_exam, diagnosis_uncertain) plus die YOLO-Annotationen.
# ACHTUNG wie oben: build() löscht das Staging – danach immer „vielfalt“ (führt 15.12. und 19.12. aus).
#     python3 -I GRAZPEDWRI-DX.py v1912_laden    # Kandidaten-PNGs per Range-Request holen
#     python3 -I GRAZPEDWRI-DX.py v1912_sheets   # Kontaktbögen (≤ 12 Kacheln; Frakturen als Ausschnitt in Originalauflösung)
#     python3 -I GRAZPEDWRI-DX.py vielfalt       # Erweiterungen vom 15.12. und 19.12.2026 (idempotent)
def _codes(r):
    return [c.strip() for c in r["ao_classification"].split(";") if c.strip()]


def v1912_kandidaten() -> dict:
    """Deterministische Kandidatenlisten (keine Patientinnen/Patienten, die schon im Archiv sind)."""
    rows, labels, _ = tabelle()
    alt = {a["stem"].split("_")[0] for a in AUSWAHL + AUSWAHL_VIELFALT}
    rows = [r for r in rows if r["filestem"].split("_")[0] not in alt]
    sauber = lambda r: (r["diagnosis_uncertain"] == "" and r["metal"] == "" and r["cast"] == ""  # noqa: E731
                        and nur_kleine_texte(labels, r["filestem"]))
    fx = lambda r: len(objekte(labels, r["filestem"], "fracture")) > 0                       # noqa: E731
    hat = lambda r, *muster: any(m in c for c in _codes(r) for m in muster)                   # noqa: E731
    kat = {
        "SH1": [r for r in rows if hat(r, "-E/1") and r["initial_exam"] == "1" and sauber(r) and fx(r)],
        "SH3": [r for r in rows if hat(r, "-E/3") and sauber(r) and fx(r)],
        "SH4": [r for r in rows if hat(r, "-E/4") and sauber(r) and fx(r)],
        "Skaphoid": [r for r in rows if any(c.startswith("72") for c in _codes(r)) and sauber(r) and fx(r)],
    }
    # Implantate: ohne Gips, Metall annotiert, je Patient ein Bild (a.p. bevorzugt), feste Stichprobe von 12
    met = {}
    for r in sorted(rows, key=lambda r: (r["projection"] != "1", r["filestem"])):
        if (r["metal"] == "1" and r["cast"] == "" and r["diagnosis_uncertain"] == "" and objekte(labels, r["filestem"], "metal")
                and nur_kleine_texte(labels, r["filestem"])):
            met.setdefault(r["patient_id"], r)
    kat["Metall"] = random.Random(1912).sample(sorted(met.values(), key=lambda r: r["filestem"]), 12)
    return {k: sorted((r["filestem"] for r in v), key=lambda s: s) for k, v in kat.items()}


def v1912_laden():
    _, _, ort = tabelle()
    KAND.mkdir(parents=True, exist_ok=True)
    zips = {}
    for k, stems in v1912_kandidaten().items():
        neu = 0
        for stem in stems:
            out = KAND / f"{stem}.png"
            if out.exists():
                continue
            teil, member, _ = ort[stem]
            if teil not in zips:
                zips[teil] = kt.remote_zip(TEILE[teil])
            out.write_bytes(zips[teil].read(member))       # nur die PNG-Bytes eines einzelnen ZIP-Mitglieds
            neu += 1
        print(k, len(stems), "Kandidaten,", neu, "neu geladen", flush=True)


def _ausschnitt(acht, labels, stem, klasse="fracture", rand=0.6, minseite=260):
    """Ausschnitt um alle Boxen einer Klasse (Originalauflösung), Rahmen eingezeichnet."""
    w, h = acht.size
    bx = [b for _, b in boxen_px(labels, stem, (w, h), klasse)]
    x0, y0 = min(b[0] for b in bx), min(b[1] for b in bx)
    x1, y1 = max(b[2] for b in bx), max(b[3] for b in bx)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    seite = max(minseite, (x1 - x0) * (1 + 2 * rand), (y1 - y0) * (1 + 2 * rand))
    box = (int(max(0, cx - seite / 2)), int(max(0, cy - seite / 2)), int(min(w, cx + seite / 2)), int(min(h, cy + seite / 2)))
    rgb = acht.convert("RGB")
    d = ImageDraw.Draw(rgb)
    for b in bx:
        d.rectangle(b, outline=FARBEN[klasse], width=1)
    return rgb.crop(box)


def v1912_sheets():
    rows, labels, _ = tabelle()
    info = {r["filestem"]: r for r in rows}
    tmp = INTERN / "tmp_v1912"
    tmp.mkdir(parents=True, exist_ok=True)
    for k, stems in v1912_kandidaten().items():
        files, labs = [], []
        for stem in stems:
            acht, _, _, size = lade_8bit(stem, P_LO, P_HI)
            r = info[stem]
            lab = f"{stem[:4]} {r['gender']}{r['age']} {r['laterality']} p{r['projection']} {r['ao_classification'][:16]}"
            if k == "Metall":
                rgb = acht.convert("RGB")
                d = ImageDraw.Draw(rgb)
                for kl, b in boxen_px(labels, stem, size):
                    if kl != "text":
                        d.rectangle(b, outline=FARBEN[kl], width=3)
                bild = rgb
            else:
                bild, lab = _ausschnitt(acht, labels, stem), lab + " Ausschn."
            t = tmp / f"{k}_{stem}.jpg"
            bild.save(t, quality=90)
            files.append(t)
            labs.append(lab)
        for i in range(0, len(files), 12):
            out = INTERN / f"v1912_{k}_{i // 12}.jpg"
            kt.contact_sheet(files[i:i + 12], out, cols=4, cell=330, labels=labs[i:i + 12])
            print(out, len(files[i:i + 12]))


# Feste Auswahl. Sichtung: Kontaktbögen _intern/v1912_<Gruppe>_*.jpg (Frakturen als Ausschnitt in Originalauflösung),
# vergrößerte Ausschnitte v1912_zoom_SH*.jpg / v1912_zoom_Skaphoid.jpg, danach jedes ausgewählte Bild einzeln als
# 8-bit-Vorschau (Implantate 1017 im 2er-Bogen v1912_implantate_2er.jpg). Nicht übernommen: Salter-Harris III
# (3506, 5063, 1392, 3355, 3174 – Frakturlinie nicht eindeutig, Fuge fast geschlossen oder Hauptbefund eine andere
# Fraktur), weitere SH-IV (3758 Folgeaufnahme, 4010 mit eingeblendetem Text „NUR“ bzw. ulnar), Kahnbein 3415/3692
# (Folgeaufnahmen mit Resorptionssaum) und 6086/1821/4609 u. a. (Linie nicht sichtbar), Platte 3886 (Lage unklar).
AUSWAHL_1912 = [
    dict(stem="3756_0835322519_01_WRI-R2_M013", markiert=(), geprueft=GEPRUEFT,
         befund="Salter-Harris-I-Radius-seitlich",
         titel="Epiphysenlösung des distalen Radius (Salter-Harris I) mit dorsaler Verschiebung, seitlich",
         diagnose="Epiphyseolyse des distalen Radius ohne metaphysären Keil (Salter-Harris I, AO 23r-E/1) mit Abriss "
                  "des Processus styloideus ulnae (AO 23u-E/7), laut Datensatz",
         region="Rechtes Handgelenk/distaler Unterarm",
         beschreibung="Seitliche Aufnahme des rechten Handgelenks und distalen Unterarms eines 13-jährigen Jungen; Seitenmarker „R“ unten rechts. Die distale Radiusepiphyse ist gegenüber der Metaphyse als Ganzes nach dorsal verschoben: die Wachstumsfuge klafft dorsal, die volare Metaphysenkante steht stufenartig vor, ein metaphysäres Fragment ist nicht abgrenzbar. Die Handwurzel steht mit der Epiphyse leicht nach dorsal versetzt. Die Ulna projiziert sich über den Radius; der im Datensatz zusätzlich annotierte Abriss des Processus styloideus ulnae ist in dieser Projektion nicht sicher beurteilbar. Wachstumsfugen offen.",
         lernhinweise="Salter-Harris I ist eine reine Lösung in der Wachstumsfuge ohne Knochenfragment; ohne Verschiebung ist sie im Röntgen oft unsichtbar (Hinweise: Fugenverbreiterung, Druckschmerz über der Fuge). Im seitlichen Bild immer die Achse von Epiphyse und Metaphyse prüfen. Dislozierte Lösungen werden schonend reponiert, um die Fuge nicht zusätzlich zu schädigen.",
         vielfalt="Reine Fugenlösung (Salter-Harris I) mit dorsaler Verschiebung bei einem 13-jährigen Jungen, seitlich – im Archiv daneben Salter-Harris II (13 J., seitlich) und IV (15 J., a.p.)."),
    dict(stem="1590_0984643851_01_WRI-R1_M015", markiert=("fracture", "softtissue"), geprueft=GEPRUEFT,
         befund="Salter-Harris-IV-Radius-ap",
         titel="Fugenkreuzende Fraktur des distalen Radius (Salter-Harris IV) mit Abriss des Ulnagriffels, a.p.",
         diagnose="Salter-Harris-IV-Fraktur des distalen Radius (AO 23r-E/4.1) mit Abriss des Processus styloideus "
                  "ulnae (AO 23u-E/7), laut Datensatz",
         region="Rechtes Handgelenk/distaler Unterarm",
         beschreibung="A.p.-Aufnahme des rechten Handgelenks eines 15-jährigen Jungen; Seitenmarker „R“ (Bleibuchstabe und Schriftzeichen) am rechten Bildrand. In der distalen Radiusepiphyse ulnarseitig eine unregelmäßige Frakturlinie, die von der Gelenkfläche durch die Epiphyse zur Wachstumsfuge zieht; die Fuge ist in diesem Abschnitt unscharf und stufig, angrenzend unregelmäßige Verdichtungen durch überlagerte Fragmentränder. Der Processus styloideus ulnae ist an seiner Basis abgerissen und leicht verschoben. Radialseitig ist der Weichteilmantel des distalen Unterarms verbreitert (Weichteilschwellung laut Annotation). Wachstumsfugen von Radius und Ulna noch offen, Handwurzel regelrecht artikulierend.",
         lernhinweise="Salter-Harris IV verläuft von der Gelenkfläche durch Epiphyse und Fuge bis in die Metaphyse – Gelenk- und Fugenbeteiligung bergen das Risiko einer Gelenkstufe und einer Wachstumsstörung (Fugenbrücke). Deshalb ist eine exakte, oft operative Reposition nötig; bei unklarem Verlauf hilft die CT. Der Abriss des Ulnagriffels ist eine häufige Begleitverletzung.",
         vielfalt="Gelenk- und fugenkreuzende Fraktur (Salter-Harris IV) bei einem 15-jährigen Jungen in a.p.-Projektion mit Abriss des Ulnagriffels – schwerster Fugenverletzungstyp im Archiv; daneben Salter-Harris I und II in seitlicher Projektion."),
    dict(stem="1407_0719149567_01_WRI-L1_M017", markiert=("fracture",), geprueft=GEPRUEFT,
         befund="Kahnbeinfraktur-Taille",
         titel="Kahnbeinfraktur in der Taille bei einem Jugendlichen, a.p.",
         diagnose="Skaphoidfraktur im mittleren Drittel (Taille), AO 72B(b) laut Datensatz",
         region="Linkes Handgelenk/Handwurzel (Kahnbein)",
         beschreibung="A.p.-Aufnahme des linken Handgelenks und der Mittelhand eines 17-jährigen Jugendlichen; Seitenmarker „L“ unten links. Das Kahnbein (Os scaphoideum) zeigt im mittleren Drittel (Taille) eine quer verlaufende, schmale Aufhellungslinie mit diskreter Konturstufe – Frakturlinie ohne wesentliche Dislokation. Übrige Handwurzelknochen regelrecht konfiguriert, distaler Radius und Ulna ohne Frakturzeichen; die Wachstumsfugen von Radius und Ulna sind fast geschlossen und nur noch als feine Verdichtungslinie zu sehen. Am Daumengrundgelenk ein kleines Sesambein.",
         lernhinweise="Kahnbeinfrakturen sind die häufigsten Handwurzelfrakturen bei Jugendlichen und jungen Erwachsenen (Sturz auf die überstreckte Hand, Druckschmerz in der Tabatière). Im Standardbild sind sie oft kaum sichtbar – dann Kahnbeinspezialaufnahmen und bei anhaltendem Verdacht CT oder MRT. Wegen der von distal kommenden Blutversorgung drohen Pseudarthrose und Nekrose des proximalen Fragments.",
         vielfalt="Erste unversorgte, eindeutig sichtbare Kahnbeinfraktur im Archiv (17-jähriger Jugendlicher, Taille, a.p.) – im Gegensatz zur bereits verschraubten Kahnbeinfraktur des 16-Jährigen mit Radiusplatte."),
    dict(stem="4920_0884593592_03_WRI-L1_M013", markiert=(), geprueft=GEPRUEFT,
         befund="Kirschner-Draehte-sich-kreuzend",
         titel="Distale Radiusfraktur nach Spickdraht-Osteosynthese mit zwei sich kreuzenden Kirschner-Drähten, a.p.",
         diagnose="Zustand nach Kirschner-Draht-Osteosynthese einer Epiphysenfraktur des distalen Radius "
                  "(Salter-Harris II, AO 23r-E/2.1) mit Abriss des Processus styloideus ulnae (AO 23u-E/7), laut Datensatz",
         region="Linkes Handgelenk/distaler Unterarm",
         beschreibung="A.p.-Aufnahme des linken Handgelenks eines 13-jährigen Jungen (Folgeuntersuchung); Bleimarker „L“ am linken Bildrand angeschnitten. Zwei Kirschner-Drähte sind von radial-distal über den Processus styloideus radii eingebracht, verlaufen in unterschiedlichem Winkel schräg nach proximal-ulnar durch Epiphyse und Wachstumsfuge und überkreuzen sich etwa auf Fugenhöhe; die Drahtenden außerhalb des Knochens sind hakenförmig umgebogen. Radialseitig an der distalen Radiusmetaphyse eine knöcherne Vorwölbung mit Periostreaktion (Kallus) als Heilungszeichen. Die Radiusfuge ist offen; der Processus styloideus ulnae ist unregelmäßig konturiert (annotierter Abriss).",
         lernhinweise="Dislozierte fugennahe Radiusfrakturen beim Kind werden nach Reposition häufig mit glatten Kirschner-Drähten fixiert; glatte Drähte dürfen die Fuge kreuzen. Die umgebogenen Enden erleichtern die Metallentfernung nach etwa 4–6 Wochen. Im Verlauf auf Drahtlage, Repositionsverlust und Kallusbildung achten.",
         vielfalt="Zwei sich im Knochen überkreuzende Kirschner-Drähte bei einem 13-jährigen Jungen in der Heilungsphase (Periostreaktion) – Gegenstück zur K-Draht-Versorgung des 9-Jährigen direkt nach der Operation."),
    dict(stem="4408_0857716762_03_WRI-L1_F017", markiert=(), geprueft=GEPRUEFT,
         befund="Plattenosteosynthese-Radius-und-Ulna",
         titel="Palmare winkelstabile Platte am distalen Radius und Platte an der Ulna, a.p.",
         diagnose="Zustand nach Plattenosteosynthese einer kompletten metaphysären distalen Radiusfraktur (AO 23r-M/3.1) "
                  "und Plattenversorgung der distalen Ulna; Abriss des Processus styloideus ulnae (AO 23u-E/7) und "
                  "Osteopenie laut Datensatz",
         region="Linkes Handgelenk/distaler Unterarm",
         beschreibung="A.p.-Aufnahme des linken Handgelenks und der Mittelhand einer 17-jährigen Jugendlichen (Folgeuntersuchung); Seitenmarker „L“ oben links. Am distalen Radius liegt eine T-förmige winkelstabile Platte mit fünf distalen Verriegelungsschrauben knapp unter der Gelenkfläche und drei Schaftschrauben; an der distalen Ulna eine gerade Platte mit Schrauben. Radialseitig am unteren Bildrand ein weiteres schmales Metallimplantat (z. B. Draht) sowie ein kleiner kreuzförmiger Metallmarker. Die Knochen sind auffallend kalkarm mit dünner Kortikalis und fleckiger Entkalkung der Handwurzel (im Datensatz als Osteopenie markiert); die metaphysäre Frakturzone unter der Platte ist noch abgrenzbar, die Wachstumsfugen sind weitgehend geschlossen.",
         lernhinweise="Winkelstabile palmare Platten sind Standard bei instabilen distalen Radiusfrakturen Erwachsener und älterer Jugendlicher mit (fast) geschlossenen Fugen; bei offenen Fugen werden Kirschner-Drähte oder elastische Nägel bevorzugt. Im Verlauf Schraubenlage (kein Gelenkeintritt), Stellung und Knochenheilung beurteilen; eine fleckige Entkalkung kann auf Inaktivität oder ein komplexes regionales Schmerzsyndrom (CRPS) hinweisen.",
         vielfalt="Plattenversorgung an Radius und Ulna bei einer 17-jährigen Jugendlichen mit deutlicher Osteopenie (Folgeaufnahme) – im Gegensatz zur Radiusplatte mit Kahnbeinschraube des 16-jährigen Jungen."),
    dict(stem="1017_0332541335_01_WRI-R1_M007", markiert=(),
         geprueft="Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen",
         befund="Elastischer-Markraumnagel-Radius",
         titel="Elastischer intramedullärer Nagel (ESIN) im Radius beim Kind, a.p.",
         diagnose="Zustand nach elastisch-stabiler intramedullärer Nagelung (ESIN) des Radius; Frakturtyp im Datensatz "
                  "nicht angegeben",
         region="Rechter distaler Unterarm/Handgelenk",
         beschreibung="A.p.-Aufnahme des rechten distalen Unterarms und Handgelenks eines 7-jährigen Jungen; Seitenmarker „R“ rechts. Im Radius liegt ein dünner elastischer Nagel, der von radialseitig knapp oberhalb der distalen Wachstumsfuge durch die Metaphyse in den Markraum eingebracht ist und nach proximal aus dem Bildausschnitt zieht; sein distales Ende ist bogenförmig zur Radialseite gekrümmt. Eine Frakturlinie ist im abgebildeten Bereich nicht erkennbar (die versorgte Fraktur liegt vermutlich weiter proximal im Schaft). Weit offene Wachstumsfugen; die Handwurzelknochen sind altersentsprechend erst teilweise verknöchert.",
         lernhinweise="Die elastisch-stabile intramedulläre Nagelung (ESIN) ist Standard bei instabilen kindlichen Unterarmschaftfrakturen: vorgebogene Nägel stabilisieren über eine Dreipunktabstützung im Markraum, die Wachstumsfugen bleiben unverletzt. Die Nägel werden nach knöcherner Heilung (meist nach einigen Monaten) entfernt.",
         vielfalt="Jüngstes Implantatbild (7-jähriger Junge) und einzige intramedulläre Nagelung im Archiv – im Gegensatz zu Kirschner-Drähten und Platten der älteren Kinder und Jugendlichen."),
]

# Aktualisierter Text im Feld „vielfalt“ bestehender Einträge (Schlüssel wie VIELFALT_ALT), weil neue
# Vergleichsbilder hinzugekommen sind; ein vorhandener Zusatz zur markierten Fassung bleibt erhalten.
VIELFALT_UPDATE_1912 = {
    "6027_0403644262": "Salter-Harris-II-Fraktur bei einem 13-jährigen Jungen (seitlich) – im Archiv daneben eine reine Fugenlösung (Salter-Harris I, 13 J., seitlich) und eine fugenkreuzende Salter-Harris-IV-Fraktur (15 J., a.p.).",
    "2541_1156541780": "Versorgung einer Radiusfraktur mit Kirschner-Drähten direkt nach der Operation (9-jähriger Junge) – weitere Implantatbilder: sich kreuzende K-Drähte in der Heilungsphase (13 J.), elastischer Markraumnagel (7 J.) und Platten (16 und 17 J.).",
    "5964_0775746431": "Plattenosteosynthese am Radius und Kahnbeinschraube (16-jähriger Jugendlicher) – daneben Radius- und Ulnaplatte einer 17-Jährigen und eine unversorgte Kahnbeinfraktur (17 J.).",
}


def vielfalt_1912():
    """Baut AUSWAHL_1912 (gleiche Felder/Konventionen wie vielfalt()) und aktualisiert „vielfalt“ (idempotent)."""
    rows, labels, ort = tabelle()
    info = {r["filestem"]: r for r in rows}
    man = kt.Manifest(KEY)
    rows_m = man.entries()
    for e in rows_m:
        k = "_".join(e["original_id"].split("_")[:2])
        if k in VIELFALT_UPDATE_1912:
            zusatz = " Markierte Lösungsfassung." if e.get("vielfalt", "").endswith(" Markierte Lösungsfassung.") else ""
            e["vielfalt"] = VIELFALT_UPDATE_1912[k] + zusatz
    man.path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rows_m), encoding="utf-8")
    alt = {a["stem"].split("_")[0] for a in AUSWAHL + AUSWAHL_VIELFALT}
    for a in AUSWAHL_1912:
        stem = a["stem"]
        assert stem.split("_")[0] not in alt, ("Patient schon im Archiv", stem)
        r = info[stem]
        roh = Image.open(KAND / f"{stem}.png")
        assert roh.mode == "I;16", (stem, roh.mode)
        acht = Image.fromarray(kt.to_uint8(np.array(roh), P_LO, P_HI))
        w, h = acht.size
        assert max(w, h) <= 2048
        stamm = f"{KEY}_{stem}_{kt.slug(a['befund'])}"
        ziel = STAGE / f"{stamm}.png"
        kt.save_png(acht, ziel)
        zaehl = {}
        for o in labels.get(stem, []):
            zaehl[o[0]] = zaehl.get(o[0], 0) + 1
        label = ("dataset.csv: " + "; ".join(f"{k}='{r[k]}'" for k in CSV_FELDER)
                 + f" (projection {r['projection']} = {PROJ.get(r['projection'], '?')}); YOLO-Objekte: "
                 + ", ".join(f"{k} ×{v}" for k, v in zaehl.items()))
        teil, member, _ = ort[stem]
        alter = float(r["age"])
        gruppe = "Kleinkind" if alter < 6 else ("Kind" if alter < 13 else "Jugendliche/r")
        projektion = {"1": "a.p.", "2": "seitlich"}.get(r["projection"], "schräg")
        modal = (f"Röntgen Handgelenk {projektion} ({gruppe}), "
                 + ("Erstuntersuchung" if r["initial_exam"] == "1" else "Folgeuntersuchung laut Datensatz"))
        umwandlung = (f"aus 16-bit-Graustufen-PNG in 8 bit umgewandelt (lineare Fensterung zwischen 0,5. und 99,5. "
                      f"Perzentil der Grauwerte); Bildgröße {w} × {h} px unverändert, verlustfrei als PNG gespeichert")
        hinweise = HINWEIS + " Vielfalts-Erweiterung vom 19.12.2026." + (" " + a["extra"] if a.get("extra") else "")
        gemeinsam = dict(
            quelle_key=KEY, fachgebiet=a.get("fach", FACH), modalitaet=modal, modalitaet_kurz="Roentgen-Handgelenk",
            koerperregion=a["region"], diagnose=a["diagnose"], lernhinweise=a["lernhinweise"],
            patient=patient_text(r), label_original=label, original_id=f"{stem}.png (in {teil})",
            original_url=f"{TEILE[teil]}#{member}", datensatz_url=DATENSATZ_URL, lizenz="CC BY 4.0",
            lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"], urheber=URHEBER, namensnennung=NAMENSNENNUNG,
            zitation=ZITATION, geprueft=a["geprueft"],
        )
        man.add(staging_datei=str(ziel), befund_kurz=a["befund"], titel=a["titel"], beschreibung=a["beschreibung"],
                hinweise=hinweise, bearbeitung=umwandlung, vielfalt=a["vielfalt"], **gemeinsam)
        if a["markiert"]:
            assert len(kt.slug(a["befund"] + "-markiert", 99)) <= 48, a["befund"]
            rgb = acht.convert("RGB")
            d = ImageDraw.Draw(rgb)
            pad, breite = 3, 3
            for kl in a["markiert"]:
                for _, (x0, y0, x1, y1) in boxen_px(labels, stem, (w, h), kl):
                    d.rectangle((max(0, x0 - pad), max(0, y0 - pad), min(w - 1, x1 + pad), min(h - 1, y1 + pad)),
                                outline=RAHMEN[kl][0], width=breite)
            ziel_m = STAGE / f"{stamm}_markiert.png"
            kt.save_png(rgb, ziel_m)
            legende = ", ".join(f"{RAHMEN[kl][1]} = {KLASSE_DE[kl]}" for kl in a["markiert"])
            satz = f"In dieser Fassung sind die Annotationen des Datensatzes als farbige Rahmen eingezeichnet ({legende})."
            man.add(staging_datei=str(ziel_m), befund_kurz=a["befund"] + "-markiert", titel=a["titel"] + " (markiert)",
                    beschreibung=a["beschreibung"] + " " + satz, vielfalt=a["vielfalt"] + " Markierte Lösungsfassung.",
                    hinweise=hinweise + " Markierung = Rechteck-Annotation des Datensatzes (YOLO-Format), nicht pixelgenau.",
                    bearbeitung=(umwandlung + f"; zusätzlich in RGB umgewandelt und die YOLO-Annotationsboxen des "
                                 f"Datensatzes als Rahmen eingezeichnet ({legende}; Linienstärke {breite} px, "
                                 f"{pad} px nach außen erweitert)"),
                    **gemeinsam)
    print("Einträge:", len(man.entries()))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    {"meta": meta, "kandidaten": kandidaten, "sheets": sheets, "build": build,
     "vielfalt_sheets": vielfalt_sheets, "vielfalt": lambda: (vielfalt(), vielfalt_1912()),
     "v1912_laden": v1912_laden, "v1912_sheets": v1912_sheets}[cmd]()
