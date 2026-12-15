"""FracAtlas – Röntgenbilder von Frakturen (Hand, Bein, Hüfte, Schulter) für Klinik Trainer.

Quelle: Abedeen I, Rahman MA, Prottyasha FZ, Ahmed T, Chowdhury TM, Shatabda S.
    FracAtlas: A Dataset for Fracture Classification, Localization and Segmentation of
    Musculoskeletal Radiographs. Sci Data 2023;10:521. doi:10.1038/s41597-023-02432-4
    Daten: figshare, doi:10.6084/m9.figshare.22363012 (aktuell Version 7)
    Datei: https://ndownloader.figshare.com/files/65518038 (FracAtlas.zip, 338 MB)

Lizenz (verifiziert, das strukturierte Lizenzfeld der figshare-API ist LEER):
    - Sci Data 2023, Abschnitt "Usage Notes" (PMC10404222): "The dataset FracAtlas is made freely
      available for any purpose. The data provided within this work are free to copy, share or
      redistribute in any medium or format. The data might be adapted, remixed, transformed, and
      built upon. The dataset is licensed under a Creative Commons “Attribution 4.0 International”
      license (https://creativecommons.org/licenses/by/4.0/)."
    - figshare-Beschreibung (Version 7): "... The dataset is licensed under a CC-BY 4.0 license."
    Im ZIP liegt keine eigene Lizenz-/Readme-Datei.

Hinweis der Autoren: "Some of the images in our dataset contain logos and texts which have not been
removed." -> jedes ausgewählte Bild wird auf eingebrannte Texte/Logos geprüft.
Die Notebooks im Ordner Utilities werden NICHT ausgeführt (nur dataset.csv + YOLO-Textdateien gelesen).

Aufruf (immer ``python3 -I``):
    python3 -I FracAtlas.py meta        # dataset.csv + YOLO-Labels lesen (Range-Requests)
    python3 -I FracAtlas.py kandidaten  # Kandidatenbilder gezielt aus dem ZIP holen
    python3 -I FracAtlas.py sheets      # Kontaktbögen mit eingezeichneten Boxen (staging/_intern)
    python3 -I FracAtlas.py build       # Auswahl -> staging + manifest.jsonl
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import csv
import io
import json
import random
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

KEY = "FracAtlas"
ZIP_URL = "https://ndownloader.figshare.com/files/65518038"
DATENSATZ_URL = "https://doi.org/10.6084/m9.figshare.22363012"
RAW = kt.raw_dir(KEY)
KAND = RAW / "kandidaten"
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"
REGIONEN = ("hand", "leg", "hip", "shoulder")


def zipf():
    return kt.remote_zip(ZIP_URL, block_size=1 << 20, max_blocks=32)


# --------------------------------------------------------------------------- Metadaten
def meta():
    z = zipf()
    (RAW / "dataset.csv").write_bytes(z.read("FracAtlas/dataset.csv"))
    rows = list(csv.DictReader(io.StringIO((RAW / "dataset.csv").read_text())))
    print("Spalten:", list(rows[0].keys()), "Zeilen:", len(rows))
    yolo = {}
    for r in rows:
        if r["fractured"] != "1":
            continue
        stem = Path(r["image_id"]).stem
        try:
            txt = z.read(f"FracAtlas/Annotations/YOLO/{stem}.txt").decode("ascii", "replace")
        except KeyError:
            continue
        boxes = []
        for line in txt.splitlines():
            p = line.split()
            if len(p) == 5:
                boxes.append([float(v) for v in p[1:]])       # cx, cy, w, h (normiert)
        yolo[r["image_id"]] = boxes
    (RAW / "yolo_boxes.json").write_text(json.dumps(yolo))
    print("YOLO-Boxen für", len(yolo), "Frakturbilder")
    # Dateigrößen aus dem zentralen Verzeichnis: >90 % der Bilder sind kleine Exporte (~373 x 454 px),
    # für die Lehre werden die hochaufgelösten (große Dateien) bevorzugt.
    sizes = {i.filename.split("/")[-1]: i.file_size for i in z.infolist()
             if i.filename.startswith("FracAtlas/images/") and i.filename.endswith(".jpg")}
    (RAW / "zip_sizes.json").write_text(json.dumps(sizes))


def tabelle():
    rows = list(csv.DictReader(io.StringIO((RAW / "dataset.csv").read_text())))
    yolo = json.loads((RAW / "yolo_boxes.json").read_text())
    return rows, yolo


def region(r):
    return [k for k in REGIONEN if r[k] == "1"]


# --------------------------------------------------------------------------- Kandidaten
def kandidaten():
    rows, yolo = tabelle()
    sizes = json.loads((RAW / "zip_sizes.json").read_text())
    KAND.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(5)
    wahl = []
    for reg in REGIONEN:
        # Frakturen: Region markiert (bei Hüfte/Schulter ist oft zusätzlich "leg"/"hand" gesetzt),
        # hochaufgelöst (Datei > 250 kB), mit YOLO-Box
        fr = [r for r in rows if r["fractured"] == "1" and r[reg] == "1" and r["image_id"] in yolo
              and sizes.get(r["image_id"], 0) > 250_000]
        fr.sort(key=lambda r: -sizes[r["image_id"]])
        nf = [r for r in rows if r["fractured"] == "0" and region(r) == [reg] and r["mixed"] == "0"
              and r["hardware"] == "0" and sizes.get(r["image_id"], 0) > 400_000]
        wahl += [("Fractured", r) for r in fr[:20]]
        wahl += [("Non_fractured", r) for r in rnd.sample(nf, min(8, len(nf)))]
        print(reg, "Fraktur (hochaufgelöst):", len(fr), "normal (hochaufgelöst):", len(nf))
    z = zipf()
    for ordner, r in wahl:
        out = KAND / f"{ordner}__{r['image_id']}"
        if not out.exists():
            out.write_bytes(z.read(f"FracAtlas/images/{ordner}/{r['image_id']}"))
    print("Kandidaten:", len(list(KAND.iterdir())))


def boxes_px(image_id, size):
    _, yolo = tabelle()
    w, h = size
    out = []
    for cx, cy, bw, bh in yolo.get(image_id, []):
        out.append((round((cx - bw / 2) * w), round((cy - bh / 2) * h),
                    round((cx + bw / 2) * w), round((cy + bh / 2) * h)))
    return out


def mit_box(img, boxes, width):
    rgb = img.convert("RGB")
    d = ImageDraw.Draw(rgb)
    for b in boxes:
        d.rectangle(b, outline=(255, 210, 0), width=width)
    return rgb


# --------------------------------------------------------------------------- Kontaktbögen
def sheets():
    rows, yolo = tabelle()
    info = {r["image_id"]: r for r in rows}
    tmp = INTERN / "tmp_box"
    tmp.mkdir(parents=True, exist_ok=True)
    for reg in REGIONEN:
        files, labels = [], []
        for p in sorted(KAND.iterdir()):
            ordner, iid = p.name.split("__", 1)
            r = info[iid]
            if r[reg] != "1":
                continue
            im = Image.open(p)
            if ordner == "Fractured":
                t = tmp / (p.stem + ".jpg")
                mit_box(im, boxes_px(iid, im.size), max(3, im.size[0] // 200)).save(t, quality=85)
                files.append(t)
            else:
                files.append(p)
            views = "/".join(v for v in ("frontal", "lateral", "oblique") if r[v] == "1")
            labels.append(f"{iid[3:10]} {ordner[:4]} {views} hw{r['hardware']} n{r['fracture_count']} {im.size}")
        for k in range(0, len(files), 16):
            out = INTERN / f"sheet_{reg}_{k // 16}.jpg"
            kt.contact_sheet(files[k:k + 16], out, cols=4, cell=320, labels=labels[k:k + 16])
            print(out)


# --------------------------------------------------------------------------- Auswahl
# Jedes Bild wurde einzeln (Gesamtbild + Ausschnitt der Frakturbox) mit dem Read-Tool gesichtet.
# Ausgeschlossen u. a.: Bilder mit Klinik-Logo/Untersuchungstext (z. B. IMG0002302, IMG0002338, IMG0002370,
# IMG0002371, IMG0000097, IMG0000110, IMG0000124), IMG0002334 (Gesichtsprofil des Kindes angeschnitten),
# IMG0002332/IMG0002304 (Dubletten), IMG0000176 (degenerative Osteophyten, kein reiner Normalbefund),
# IMG0000100/IMG0000190 (Wachstumsfuge vs. Fraktur nicht eindeutig).
URHEBER = ("Iftekharul Abedeen, Md. Ashiqur Rahman, Fatema Zohra Prottyasha, Tasnim Ahmed, "
           "Tareque Mohmud Chowdhury, Swakkhar Shatabda (FracAtlas)")
ZITATION = ("Abedeen I, Rahman MA, Prottyasha FZ, Ahmed T, Chowdhury TM, Shatabda S. FracAtlas: A Dataset for "
            "Fracture Classification, Localization and Segmentation of Musculoskeletal Radiographs. Sci Data. "
            "2023;10:521. doi:10.1038/s41597-023-02432-4. Datensatz: figshare, doi:10.6084/m9.figshare.22363012 "
            "(Version 7)")
NAMENSNENNUNG = ("Bild: Abedeen I et al., FracAtlas, figshare (2023), doi:10.6084/m9.figshare.22363012, "
                 "CC BY 4.0, bearbeitet")
GEPRUEFT = "Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
FACH_ERW = "Radiologie; Unfallchirurgie/Orthopädie; Notfallmedizin"
FACH_KIND = "Radiologie; Kinderchirurgie/Kindertraumatologie; Unfallchirurgie/Orthopädie"
HERKUNFT = ("Alter und Geschlecht sind im Datensatz nicht angegeben (Patientinnen und Patienten aus drei "
            "Krankenhäusern in Bangladesch, 8 Monate bis 78 Jahre).")
LABEL_HINWEIS = ("Fraktur-Label und Frakturbox stammen aus dem Datensatz; Frakturtyp, Lokalisation und "
                 "Begleitbefunde sind aus dem Bild abgeleitet.")
NORMAL_HINWEIS = "Normalbefund laut Datensatz (fractured=0); im Bild keine Fraktur erkennbar."
SEITE_AP = ("Seitenangabe nach üblicher radiologischer Orientierung (Bild links = Patient rechts) abgeleitet, "
            "im Bild kein Seitenmarker.")
SEITE_LAT = "Seite nicht bestimmbar (seitliche Projektion, kein Seitenmarker)."
OHNE_LOGO = ("Bild ohne Logo/Texteinblendung ausgewählt (laut Autoren enthalten manche Bilder des Datensatzes "
             "Logos und Texte).")
PAT_ERW = "erwachsen (geschlossene Wachstumsfugen); Alter und Geschlecht im Datensatz nicht angegeben"
PAT_KIND = "Kind (offene Wachstumsfugen); Alter und Geschlecht im Datensatz nicht angegeben"

AUSWAHL = [
    # ------------------------------------------------------------------ Hüfte
    dict(iid="IMG0002339", ordner="Fractured", markiert=True, fach=FACH_ERW,
         befund="Femurfraktur-per-subtrochantaer",
         titel="Dislozierte per-/subtrochantäre Femurfraktur rechts",
         diagnose="Proximale Femurfraktur rechts (per-/subtrochantär), disloziert mit Verkürzung",
         modalitaet="Röntgen Becken/Hüfte a.p., auf die rechte Hüfte zentriert",
         mod_kurz="Roentgen-Huefte", region="Rechte Hüfte/proximaler Femur",
         patient="männlich (im Bild erkennbar), erwachsen; Alter im Datensatz nicht angegeben",
         beschreibung=(
             "Anterior-posteriore Aufnahme von Becken und Oberschenkel, zentriert auf die im Bild linke, bei "
             "üblicher Orientierung rechte Hüfte. Der Femurkopf steht regelrecht in der Hüftpfanne; Kopf, "
             "Schenkelhals und Trochantermassiv bilden das proximale Fragment. Der Femurschaft ist nach proximal "
             "und lateral verschoben und überlappt die Trochanterregion (Verkürzung), sein oberes Ende läuft "
             "lateral des Trochanter major in einen langen, spitzen Kortikalisausläufer aus. Auf Höhe des "
             "Trochanter minor zieht zusätzlich ein schmaler, schräger Kortikalisspan nach lateral-distal (im "
             "Datensatz als zweiter Frakturbereich annotiert). Beckenring und Gegenseite, soweit abgebildet, "
             "ohne Frakturnachweis."),
         lernhinweise=(
             "Klinisch fallen proximale Femurfrakturen durch ein verkürztes, außenrotiertes Bein auf. Im "
             "Röntgenbild Kortikalisunterbrechung, Fragmentüberlappung und die Lage von Trochanter major und "
             "minor beurteilen; für die Einteilung (z. B. AO/OTA 31-A, pertrochantär vs. subtrochantär) und die "
             "OP-Planung ist eine zweite Ebene (axial) nötig."),
         hinweise=f"{SEITE_AP} {LABEL_HINWEIS} {OHNE_LOGO} {HERKUNFT}"),
    dict(iid="IMG0002337", ordner="Fractured", markiert=True, fach=FACH_ERW,
         befund="Femurfraktur-pertrochantaer",
         titel="Dislozierte pertrochantäre Femurfraktur rechts in der Beckenübersicht",
         diagnose="Proximale Femurfraktur rechts, am ehesten pertrochantär, mehrfragmentär und disloziert",
         modalitaet="Röntgen Becken a.p. (Beckenübersicht mit beiden Hüftgelenken)",
         mod_kurz="Roentgen-Becken", region="Becken mit rechter Hüfte/proximalem Femur",
         patient=PAT_ERW,
         beschreibung=(
             "Beckenübersichtsaufnahme a.p. mit unterer Lendenwirbelsäule, beiden Hüftgelenken und proximalen "
             "Oberschenkeln. Am im Bild linken, bei üblicher Orientierung rechten proximalen Femur ist die "
             "Trochanterregion aufgesplittert: Ein unregelmäßiges Fragment des Trochanter major steht nach lateral "
             "ab, der Femurschaft ist nach proximal verschoben und reicht mit seinem oberen Ende bis auf Höhe des "
             "Femurkopfes (Verkürzung). Der Femurkopf steht in der Pfanne, der Schenkelhals ist durch die "
             "Fehlstellung verkürzt projiziert und schlecht abgrenzbar. Die Gegenseite zeigt zum Vergleich "
             "regelrechte Konturen von Schenkelhals, Trochanter major und minor. Die Aufnahme ist im "
             "Frakturbereich leicht unscharf."),
         lernhinweise=(
             "In der Beckenübersicht immer beide Seiten vergleichen (Shenton-Ménard-Linie, Kontur von "
             "Schenkelhals und Trochanteren). Pertrochantäre Frakturen betreffen typischerweise ältere Menschen "
             "nach Sturz; wichtigste Differenzialdiagnose ist die Schenkelhalsfraktur, deren Versorgung "
             "(Osteosynthese vs. Endoprothese) sich unterscheidet."),
         hinweise=f"{SEITE_AP} {LABEL_HINWEIS} {OHNE_LOGO} {HERKUNFT}"),
    # ------------------------------------------------------------------ Schulter
    dict(iid="IMG0002306", ordner="Fractured", markiert=True, fach=FACH_ERW,
         befund="Humerusfraktur-proximal",
         titel="Proximale Humerusfraktur links (Collum chirurgicum)",
         diagnose="Proximale Humerusfraktur links im Collum chirurgicum mit lateralem Fragment "
                  "(Tuberculum-major-Region)",
         modalitaet="Röntgen Schulter a.p. (Arm am Körper), mit Halswirbelsäule und oberem Hemithorax",
         mod_kurz="Roentgen-Schulter", region="Linke Schulter/proximaler Humerus",
         patient="erwachsen (keine offene Wachstumsfuge am Humeruskopf); Alter und Geschlecht im Datensatz "
                 "nicht angegeben",
         beschreibung=(
             "Anterior-posteriore Aufnahme der im Bild rechten, bei üblicher Orientierung linken Schulter mit "
             "anliegendem Oberarm; Halswirbelsäule, Klavikula und oberer Hemithorax sind mit abgebildet. Durch das "
             "Collum chirurgicum des Humerus verläuft eine Fraktur: Der Schaft ist leicht nach medial versetzt und "
             "mit seiner medialen Kortikalis in die Kopfregion eingestaucht, lateral grenzt sich ein längliches "
             "Fragment (Tuberculum-major-Region/laterale Kortikalis) ab, das spitz nach distal ausläuft. Der "
             "Humeruskopf steht zentriert in der Glenoidpfanne, keine Luxation. Klavikula, Akromion und "
             "AC-Gelenk ohne Frakturnachweis; am oberen Bildrand ein heller Einblendungsstreifen."),
         lernhinweise=(
             "Proximale Humerusfrakturen entstehen typischerweise durch Sturz auf den ausgestreckten Arm, häufig "
             "bei Osteoporose. Für die Einteilung nach Neer (Dislokation der Segmente Kopf, Tuberculum majus, "
             "Tuberculum minus und Schaft) sind mindestens zwei Ebenen (a.p. und Y- oder axiale Aufnahme) nötig; "
             "eine begleitende Luxation muss immer ausgeschlossen werden."),
         hinweise=f"{SEITE_AP} {LABEL_HINWEIS} {OHNE_LOGO} {HERKUNFT}"),
    dict(iid="IMG0002305", ordner="Fractured", markiert=False, fach=FACH_ERW,
         befund="Humerusfraktur-proximal-Abduktion",
         titel="Proximale Humerusfraktur links, Aufnahme in Abduktion",
         diagnose="Proximale Humerusfraktur links im Collum chirurgicum (Zweitaufnahme in Abduktion)",
         modalitaet="Röntgen Schulter a.p. mit abduziertem Arm, mit Halswirbelsäule und oberem Hemithorax",
         mod_kurz="Roentgen-Schulter", region="Linke Schulter/proximaler Humerus",
         patient="erwachsen (keine offene Wachstumsfuge am Humeruskopf); Alter und Geschlecht im Datensatz "
                 "nicht angegeben",
         beschreibung=(
             "Anterior-posteriore Aufnahme der im Bild rechten, bei üblicher Orientierung linken Schulter mit "
             "deutlich (etwa 50–60°) abduziertem Oberarm; Halswirbelsäule und oberer Hemithorax sind mit "
             "abgebildet. Im proximalen Humerus unterhalb des Kopfes mehrere unregelmäßige Frakturlinien im "
             "Bereich des Collum chirurgicum mit lateral abgrenzbarem Fragment und fleckiger metaphysärer "
             "Aufhellungszone. Der Humeruskopf steht in der Glenoidpfanne. Wahrscheinlich dieselbe Fraktur wie in "
             "Bild IMG0002306 (fortlaufende Bildnummer, gleiche Frakturmorphologie), hier in anderer Armstellung, "
             "wodurch sich die Fragmente anders überlagern."),
         lernhinweise=(
             "Der Vergleich mit der Aufnahme bei anliegendem Arm zeigt, wie stark Armstellung und Rotation die "
             "Projektion der Fragmente verändern. Zur Beurteilung der Dislokation wird dennoch eine "
             "standardisierte zweite Ebene (Y- oder axiale Aufnahme) benötigt."),
         hinweise=(f"{SEITE_AP} Zugehörigkeit zu IMG0002306 aus Bildnummer und Morphologie geschlossen (im "
                   f"Datensatz nicht verknüpft). {LABEL_HINWEIS} {OHNE_LOGO} {HERKUNFT}")),
    # ------------------------------------------------------------------ obere Extremität ("hand")
    dict(iid="IMG0002331", ordner="Fractured", markiert=True, fach=FACH_KIND,
         befund="Humerusfraktur-suprakondylaer-Kind",
         titel="Suprakondyläre Humerusfraktur beim Kind, seitlich",
         diagnose="Dislozierte suprakondyläre Humerusfraktur (am ehesten Extensionstyp) beim Kind",
         modalitaet="Röntgen Arm mit Ellenbogen seitlich (Ellenbogen etwa 90° gebeugt), Kind",
         mod_kurz="Roentgen-Ellenbogen", region="Ellenbogen/distaler Humerus (Seite nicht angegeben)",
         patient="Kind (offene Wachstumsfugen, Ossifikationskern des Capitulum humeri); Alter und Geschlecht "
                 "im Datensatz nicht angegeben",
         beschreibung=(
             "Seitliche Aufnahme des kindlichen Arms von der Schulter bis zur Hand bei etwa rechtwinklig "
             "gebeugtem Ellenbogen; am linken Bildrand Rippen und Oberbauch des Kindes, unten die Hand einer "
             "haltenden erwachsenen Person. Oberhalb der Humeruskondylen verläuft eine quere bis schräge Fraktur, "
             "das proximale Fragment endet beugeseitig (ventral) in einem gezackten Knochenspieß. Das distale "
             "Fragment mit dem Ossifikationskern des Capitulum humeri ist nach dorsal (streckseitig) verschoben "
             "und verkippt, sodass das Capitulum hinter der verlängerten vorderen Humeruslinie liegt. "
             "Radiusköpfchen und Olekranon stehen regelrecht zum distalen Fragment."),
         lernhinweise=(
             "Häufigste Ellenbogenfraktur im Kindesalter, meist Extensionstyp nach Sturz auf den ausgestreckten "
             "Arm. Auf der seitlichen Aufnahme vordere Humeruslinie (schneidet normalerweise das mittlere Drittel "
             "des Capitulum) und Fettpolsterzeichen prüfen; bei Dislokation Durchblutung (A. brachialis) und "
             "Nervenfunktion (N. medianus/N. interosseus anterior, N. radialis, N. ulnaris) dokumentieren – "
             "Einteilung z. B. nach Gartland oder von Laer."),
         hinweise=(f"{SEITE_LAT} Haltende Hand einer erwachsenen Person im Bild (ohne Gesicht oder "
                   f"Personendaten). Im Datensatz der Kategorie 'hand' (obere Extremität) zugeordnet. "
                   f"{LABEL_HINWEIS} {OHNE_LOGO} {HERKUNFT}")),
    dict(iid="IMG0002317", ordner="Fractured", markiert=True, fach=FACH_KIND,
         befund="Unterarmschaftfraktur-Kind",
         titel="Unterarmschaftfraktur von Radius und Ulna beim Kind",
         diagnose="Unterarmschaftfraktur beider Knochen (Radius und Ulna) am Übergang vom mittleren zum distalen "
                  "Drittel, gering disloziert",
         modalitaet="Röntgen Arm mit Unterarm, laut Datensatz seitliche Projektion, Kind",
         mod_kurz="Roentgen-Unterarm", region="Unterarm (Seite nicht angegeben)",
         patient=PAT_KIND,
         beschreibung=(
             "Aufnahme des gesamten kindlichen Arms mit Schulter, Ellenbogen, Unterarm und Hand, laut Datensatz "
             "seitliche Projektion; links im Bild Wirbelsäule, Rippen und Becken des Kindes, unten umgreift die "
             "Hand einer erwachsenen Hilfsperson Handgelenk und Hand. Radius und Ulna zeigen am Übergang vom "
             "mittleren zum distalen Schaftdrittel auf gleicher Höhe Frakturlinien mit unregelmäßigen, teils "
             "gezackten Rändern. Die Fragmente sind nur gering verschoben, die Unterarmachse ist leicht "
             "abgeknickt. Die distalen Wachstumsfugen sind offen; der Ellenbogen ist regelrecht, das Handgelenk "
             "wird von der haltenden Hand überlagert."),
         lernhinweise=(
             "Bei Unterarmschaftfrakturen immer Ellenbogen und Handgelenk mitbeurteilen, um Luxationsfrakturen "
             "(Monteggia, Galeazzi) nicht zu übersehen. Bei Kindern sind Grünholzfrakturen häufig; welche "
             "Achsabweichung toleriert werden kann, hängt von Alter und Frakturhöhe ab."),
         hinweise=(f"{SEITE_LAT} Hand einer erwachsenen Hilfsperson im Bild (überlagert das Handgelenk, ohne "
                   f"Gesicht oder Personendaten). {LABEL_HINWEIS} {OHNE_LOGO} {HERKUNFT}")),
    # ------------------------------------------------------------------ untere Extremität ("leg")
    dict(iid="IMG0002321", ordner="Fractured", markiert=True, fach=FACH_KIND,
         befund="Tibiaschaft-Spiralfraktur-Kind",
         titel="Nicht dislozierte Spiralfraktur der distalen Tibia beim Kind",
         diagnose="Nicht dislozierte Schräg-/Spiralfraktur der distalen Tibiadiaphyse",
         modalitaet="Röntgen Unterschenkel seitlich mit Knie- und Sprunggelenk, Kind",
         mod_kurz="Roentgen-Unterschenkel", region="Unterschenkel/distale Tibia (Seite nicht angegeben)",
         patient=PAT_KIND,
         beschreibung=(
             "Seitliche Aufnahme des kindlichen Unterschenkels vom distalen Femur bis zum Fuß bei leicht gebeugtem "
             "Knie; die Wachstumsfugen an distalem Femur sowie proximaler und distaler Tibia sind offen. Im "
             "distalen Drittel der Tibiadiaphyse liegen hintereinander zwei kurze, haarfeine, schräg verlaufende "
             "Aufhellungslinien, die zusammen einer langgezogenen Spiral- bzw. Schrägfraktur entsprechen (im "
             "Datensatz als zwei Frakturbereiche annotiert). Keine Verschiebung, keine Achsabweichung und keine "
             "Kortikalisstufe; die Fibula ist durchgehend intakt. Links oben außerhalb des Beins Stofffalten der "
             "Unterlage/Kleidung mit einem kleinen metalldichten Teil (am ehesten Reißverschluss o. Ä.)."),
         lernhinweise=(
             "Nicht dislozierte Spiralfrakturen der Tibia (bei Kleinkindern als 'Toddler's fracture' bekannt) "
             "sind oft nur in einer Ebene als feine Linie sichtbar und werden leicht übersehen – immer zwei Ebenen "
             "beurteilen, bei unauffälligem Bild und anhaltender Belastungsverweigerung Kontrollaufnahme nach "
             "7–10 Tagen. Spiralfrakturen entstehen durch Drehtraumata; passt der geschilderte Unfallhergang "
             "nicht, an Kindesmisshandlung denken."),
         hinweise=f"{SEITE_LAT} {LABEL_HINWEIS} {OHNE_LOGO} {HERKUNFT}"),
    dict(iid="IMG0002369", ordner="Fractured", markiert=True, fach=FACH_ERW,
         befund="Femurschaftfraktur-Marknagel-Nagelbruch",
         titel="Femurschaftfraktur mit gebrochenem Marknagel und ausgeprägtem Kallus",
         diagnose="Femurschaftfraktur nach Marknagelung mit Implantatversagen (Nagelbruch) und hypertropher "
                  "Kallusbildung",
         modalitaet="Röntgen Oberschenkel seitlich mit Kniegelenk",
         mod_kurz="Roentgen-Oberschenkel", region="Oberschenkel/Femurschaft mit Kniegelenk (Seite nicht angegeben)",
         patient=PAT_ERW,
         beschreibung=(
             "Seitliche Aufnahme des Oberschenkels mit Kniegelenk und proximalem Unterschenkel. Im Femur liegt ein "
             "langer intramedullärer Nagel (Marknagel), der bis in die distale Femurmetaphyse reicht; distale "
             "Verriegelungsschrauben sind nicht erkennbar. Am Übergang vom proximalen zum mittleren Schaftdrittel "
             "ist die Frakturzone von einer ausgeprägten, unregelmäßig-wolkigen Kallusmasse umgeben, eine "
             "durchgehende knöcherne Überbrückung ist nicht sicher abgrenzbar. Genau auf dieser Höhe zeigt der "
             "Nagel eine quere Kontinuitätsunterbrechung mit leichtem Versatz – vereinbar mit einem Nagelbruch bei "
             "verzögerter Frakturheilung. Am oberen Bildrand Weichteilschatten der Leisten-/Dammregion."),
         lernhinweise=(
             "Ein Implantatbruch entsteht meist durch Materialermüdung, wenn die Fraktur nicht rechtzeitig knöchern "
             "durchbaut (verzögerte Heilung/Pseudarthrose) und der Nagel die Last dauerhaft allein trägt. In "
             "Kontrollaufnahmen nach Osteosynthese daher gezielt auf Durchbauung des Frakturspalts, "
             "Lockerungssäume sowie Brüche von Nagel oder Schrauben achten."),
         hinweise=(f"{SEITE_LAT} Nagelbruch und verzögerte Heilung sind aus dem Bild abgeleitet; der Datensatz "
                   f"kennzeichnet nur 'fractured' und 'hardware'. {OHNE_LOGO} {HERKUNFT}")),
    dict(iid="IMG0002374", ordner="Fractured", markiert=True, fach=FACH_ERW,
         befund="Tibiaschaftfraktur-Fixateur-externe",
         titel="Distale Tibiaschaftfraktur mit Fixateur externe",
         diagnose="Distale Tibiaschaftfraktur, versorgt mit unilateralem Fixateur externe",
         modalitaet="Röntgen distaler Unterschenkel mit Sprunggelenk seitlich",
         mod_kurz="Roentgen-Unterschenkel", region="Distaler Unterschenkel/Sprunggelenk (Seite nicht angegeben)",
         patient=PAT_ERW,
         beschreibung=(
             "Seitliche Aufnahme des distalen Unterschenkels mit oberem Sprunggelenk und Rückfuß. Ein unilateraler "
             "Fixateur externe mit zwei parallelen Längsstangen ist über je drei Schanz-Schrauben oberhalb und "
             "unterhalb der Fraktur in der Tibia verankert. Im distalen Tibiaschaftdrittel verläuft ein querer, "
             "noch deutlich sichtbarer Frakturspalt bei weitgehend achsengerechter Stellung; unmittelbar an der "
             "Frakturlinie liegt ein kleiner, sehr dichter, metallähnlicher Splitter. Am rechten unteren Bildrand "
             "projizieren sich Fingerknochen einer Hand, die nicht zum untersuchten Bein gehören."),
         lernhinweise=(
             "Der Fixateur externe wird v. a. bei offenen Frakturen, schwerem Weichteilschaden oder zur "
             "Damage-Control-Versorgung eingesetzt. In Verlaufskontrollen auf Achsstellung, Frakturspalt und "
             "Kallus, Lockerungssäume um die Schanz-Schrauben sowie Zeichen einer Pin-Infektion achten."),
         hinweise=(f"{SEITE_LAT} Fingerknochen einer Hand am Bildrand (nicht zum Bein gehörend). Art des dichten "
                   f"Splitters an der Fraktur aus dem Bild nicht bestimmbar. {LABEL_HINWEIS} {OHNE_LOGO} "
                   f"{HERKUNFT}")),
    # ------------------------------------------------------------------ Normalbefunde
    dict(iid="IMG0000099", ordner="Non_fractured", fach=FACH_ERW,
         befund="Normalbefund-Becken",
         titel="Normale Beckenübersicht a.p.",
         diagnose="Normalbefund (keine Fraktur)",
         modalitaet="Röntgen Becken a.p. (Beckenübersicht)",
         mod_kurz="Roentgen-Becken", region="Becken mit Hüftgelenken und unterer Lendenwirbelsäule",
         patient=PAT_ERW,
         beschreibung=(
             "Anterior-posteriore Beckenübersicht mit unterer Lendenwirbelsäule, Kreuzbein, beiden "
             "Darmbeinschaufeln, Scham- und Sitzbeinästen sowie den proximalen Femora. Die im Bild linke, bei "
             "üblicher Orientierung rechte Hüfte ist vollständig abgebildet, die Gegenseite ist am Bildrand "
             "angeschnitten. Beckenring, soweit abgebildet, ohne Unterbrechung, Iliosakralgelenke und Symphyse "
             "regelrecht; Hüftgelenkspalt erhalten, Schenkelhals- und Trochanterkonturen glatt ohne "
             "Kortikalisunterbrechung. Darmgasüberlagerungen über den Darmbeinschaufeln und im kleinen Becken."),
         lernhinweise=(
             "Systematik der Beckenübersicht: Beckenring (Linea terminalis, Foramina obturatoria, Symphyse, "
             "Iliosakralgelenke), Hüftgelenke und proximale Femora im Seitenvergleich, Shenton-Ménard-Linie. "
             "Geeignet als Normalbefund zum Vergleich mit den Hüftfrakturen dieser Serie."),
         hinweise=f"{NORMAL_HINWEIS} {SEITE_AP} {OHNE_LOGO} {HERKUNFT}"),
    dict(iid="IMG0000089", ordner="Non_fractured", fach=FACH_ERW,
         befund="Normalbefund-Schulter",
         titel="Normale Schulter rechts a.p.",
         diagnose="Normalbefund (keine Fraktur, keine Luxation)",
         modalitaet="Röntgen Schulter a.p. mit oberem Thorax",
         mod_kurz="Roentgen-Schulter", region="Rechte Schulter mit oberem Thorax",
         patient="erwachsen (keine offene Wachstumsfuge am Humeruskopf); Alter und Geschlecht im Datensatz "
                 "nicht angegeben",
         beschreibung=(
             "Anterior-posteriore Aufnahme der im Bild linken, bei üblicher Orientierung rechten Schulter mit "
             "Oberarm, Klavikula, Skapula, Halswirbelsäule und oberem Thorax. Der Humeruskopf steht zentriert in "
             "der Glenoidpfanne, Collum chirurgicum und Tubercula sind glatt konturiert; Klavikula, Akromion und "
             "AC-Gelenk regelrecht. Feine horizontale Streifen über dem Bild sind ein technisches Artefakt (am "
             "ehesten Streustrahlenraster). Am rechten Bildrand in Halshöhe ein kleiner, dünner, metalldichter "
             "Gegenstand außerhalb der Knochen (am ehesten Schmuck oder Haarnadel)."),
         lernhinweise=(
             "Bei der Schulteraufnahme systematisch Stellung des Humeruskopfes, Collum chirurgicum, Tubercula, "
             "Klavikula, AC-Gelenk und Skapula prüfen. Eine hintere Schulterluxation ist in der a.p.-Aufnahme "
             "leicht zu übersehen – deshalb immer eine zweite Ebene (Y- oder axiale Aufnahme) anfertigen."),
         hinweise=f"{NORMAL_HINWEIS} {SEITE_AP} {OHNE_LOGO} {HERKUNFT}"),
    dict(iid="IMG0000198", ordner="Non_fractured", fach=FACH_ERW,
         befund="Normalbefund-Unterarm",
         titel="Normaler Unterarm mit Ellenbogen und Handgelenk",
         diagnose="Normalbefund (keine Fraktur)",
         modalitaet="Röntgen Unterarm mit Ellenbogen und Handgelenk, laut Datensatz seitliche Projektion",
         mod_kurz="Roentgen-Unterarm", region="Unterarm mit Ellenbogen und Handgelenk (Seite nicht angegeben)",
         patient=PAT_ERW,
         beschreibung=(
             "Aufnahme des gesamten Unterarms eines Erwachsenen bei gebeugtem Ellenbogen, mit distalem Oberarm, "
             "Handgelenk und Mittelhand; laut Datensatz seitliche Projektion. Radius und Ulna sind über die "
             "gesamte Länge glatt konturiert, ohne Kortikalisunterbrechung, Stufe oder Achsabweichung. "
             "Ellenbogengelenk mit Trochlea, Capitulum humeri und Radiusköpfchen regelrecht artikulierend, "
             "distales Radioulnargelenk und Handwurzel ohne Fehlstellung. Wachstumsfugen geschlossen, Weichteile "
             "unauffällig."),
         lernhinweise=(
             "Bei Unterarmverletzungen immer die angrenzenden Gelenke mitbeurteilen; die Längsachse des Radius "
             "muss in jeder Projektion auf das Capitulum humeri zeigen (radiokapitelläre Linie). Geeignet als "
             "Normalbefund zum Vergleich mit den Unterarm- und Ellenbogenfrakturen dieser Serie."),
         hinweise=f"{NORMAL_HINWEIS} {SEITE_LAT} {OHNE_LOGO} {HERKUNFT}"),
    dict(iid="IMG0000178", ordner="Non_fractured", fach=FACH_ERW,
         befund="Normalbefund-Sprunggelenk-Fuss",
         titel="Normales Sprunggelenk und Fuß seitlich",
         diagnose="Normalbefund (keine Fraktur)",
         modalitaet="Röntgen Sprunggelenk/Fuß seitlich",
         mod_kurz="Roentgen-Sprunggelenk", region="Distaler Unterschenkel, Sprunggelenk und Fuß (Seite nicht angegeben)",
         patient=PAT_ERW,
         beschreibung=(
             "Seitliche Aufnahme von distalem Unterschenkel, oberem Sprunggelenk und Fuß eines Erwachsenen in "
             "deutlicher Plantarflexion. Tibia und Fibula ohne Kortikalisunterbrechung, der Talus steht kongruent "
             "unter der distalen Tibia, Talus und Kalkaneus mit regelrechter Kontur und Trabekelstruktur. "
             "Fußwurzel, Mittelfußknochen und Zehen ohne Frakturnachweis, Wachstumsfugen geschlossen; Fersen- und "
             "Achillessehnenweichteile unauffällig. Am oberen Bildrand ein heller Einblendungsstreifen."),
         lernhinweise=(
             "In der seitlichen Sprunggelenkaufnahme Hinterkante der Tibia (Volkmann-Dreieck), Talus, Kalkaneus "
             "(Böhler-Winkel normal etwa 20–40°) und Basis des 5. Mittelfußknochens beachten. Die Ottawa-Regeln "
             "helfen zu entscheiden, ob nach einem Umknicktrauma überhaupt geröntgt werden muss."),
         hinweise=f"{NORMAL_HINWEIS} {SEITE_LAT} {OHNE_LOGO} {HERKUNFT}"),
]

SPALTEN = ("hand", "leg", "hip", "shoulder", "mixed", "hardware", "multiscan", "fractured", "fracture_count",
           "frontal", "lateral", "oblique")


def build():
    rows, _ = tabelle()
    info = {r["image_id"]: r for r in rows}
    man = kt.Manifest(KEY)
    for a in AUSWAHL:
        iid = a["iid"] + ".jpg"
        src = KAND / f"{a['ordner']}__{iid}"
        im = Image.open(src)
        assert im.format == "JPEG" and im.mode == "L", (src, im.format, im.mode)
        w0, h0 = im.size
        klein = kt.fit_max(im, 2048)                     # 2304 x 2880 -> 1638 x 2048 (Lanczos)
        w1, h1 = klein.size
        groesse = f"von {w0} × {h0} px proportional auf {w1} × {h1} px verkleinert (Lanczos)"
        stamm = f"{KEY}_{a['iid']}_{kt.slug(a['befund'])}"
        ziel = STAGE / f"{stamm}.png"
        kt.save_png(klein, ziel)
        r = info[iid]
        boxes = boxes_px(iid, klein.size)
        label = "dataset.csv: " + ", ".join(f"{k}={r[k]}" for k in SPALTEN)
        if a["ordner"] == "Fractured":
            label += f"; YOLO-Annotation: {len(boxes)} Frakturbox(en)"
        gemeinsam = dict(
            quelle_key=KEY,
            fachgebiet=a["fach"],
            modalitaet=a["modalitaet"],
            modalitaet_kurz=a["mod_kurz"],
            koerperregion=a["region"],
            diagnose=a["diagnose"],
            lernhinweise=a["lernhinweise"],
            patient=a["patient"],
            label_original=label,
            original_id=f"{iid} (Ordner images/{a['ordner']})",
            original_url=f"{ZIP_URL}#FracAtlas/images/{a['ordner']}/{iid}",
            datensatz_url=DATENSATZ_URL,
            lizenz="CC BY 4.0",
            lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"],
            urheber=URHEBER,
            namensnennung=NAMENSNENNUNG,
            zitation=ZITATION,
            geprueft=GEPRUEFT,
        )
        man.add(staging_datei=str(ziel), befund_kurz=a["befund"], titel=a["titel"],
                beschreibung=a["beschreibung"], hinweise=a["hinweise"],
                bearbeitung=(f"{groesse} und verlustfrei als PNG gespeichert (Original: JPEG, 8 bit Graustufen); "
                             f"sonst unverändert"),
                **gemeinsam)
        print("OK", ziel.name, klein.size)
        if a.get("markiert"):
            pad = 6                                       # Rahmen knapp außerhalb der Box, verdeckt den Befund nicht
            rahmen = [(max(0, x0 - pad), max(0, y0 - pad), min(w1 - 1, x1 + pad), min(h1 - 1, y1 + pad))
                      for x0, y0, x1, y1 in boxes]
            ziel_m = STAGE / f"{stamm}_markiert.png"
            kt.save_png(mit_box(klein, rahmen, 5), ziel_m)
            satz = ("In dieser Fassung markiert ein gelber Rahmen die im Datensatz annotierte Frakturregion."
                    if len(boxes) == 1 else
                    f"In dieser Fassung markieren {len(boxes)} gelbe Rahmen die im Datensatz annotierten "
                    f"Frakturbereiche.")
            man.add(staging_datei=str(ziel_m), befund_kurz=a["befund"] + "-markiert",
                    titel=a["titel"] + " (markiert)",
                    beschreibung=a["beschreibung"] + " " + satz,
                    hinweise=(a["hinweise"] + " Markierung = Frakturbox der YOLO-Annotation des Datensatzes "
                              "(Rechteck um die Frakturregion, nicht pixelgenau)."),
                    bearbeitung=(f"{groesse}, in RGB umgewandelt und die Frakturbox(en) der YOLO-Annotation des "
                                 f"Datensatzes als gelber Rahmen (Linienstärke 5 px, 6 px nach außen erweitert) "
                                 f"eingezeichnet; als PNG gespeichert"),
                    **gemeinsam)
            print("OK", ziel_m.name)
    print("Einträge:", len(man.entries()))



# =========================================================================== VIELFALT 15.12.2026
# Erweiterung nach Nachtrag „Vielfalt“: weitere Patientinnen/Patienten, Frakturregionen und -typen sowie
# Normalbefunde, ausschließlich aus den bereits geladenen hochaufgelösten Kandidaten (raw/FracAtlas/kandidaten).
# Bestehende Einträge (AUSWAHL) bleiben unverändert; bei ihnen wird nur das Feld „vielfalt“ ergänzt.
#     python3 -I FracAtlas.py vielfalt_sheets   # Kontaktbögen (12 Kacheln, ID + dataset.csv-Angaben je Kachel)
#     python3 -I FracAtlas.py vielfalt          # neue Einträge + Feld „vielfalt“ (idempotent)
# Vollständiger Neuaufbau: erst „build“, dann „vielfalt“.
V_AUSGESCHLOSSEN = {"IMG0002302", "IMG0002338", "IMG0002370", "IMG0002371", "IMG0000097", "IMG0000110",
                    "IMG0000124", "IMG0002334", "IMG0002332", "IMG0002304", "IMG0000176", "IMG0000100",
                    "IMG0000190"}   # siehe Kommentar über URHEBER (Logo/Text, Gesicht, Dublette, unklar)


def vielfalt_sheets():
    rows, _ = tabelle()
    info = {r["image_id"]: r for r in rows}
    alt = {a["iid"] for a in AUSWAHL} | V_AUSGESCHLOSSEN
    tmp = INTERN / "tmp_box"
    tmp.mkdir(parents=True, exist_ok=True)
    for ordner in ("Fractured", "Non_fractured"):
        files, labels = [], []
        for p in sorted(KAND.iterdir()):
            o, iid = p.name.split("__", 1)
            if o != ordner or iid[:-4] in alt:
                continue
            r = info[iid]
            im = Image.open(p)
            if o == "Fractured":
                t = tmp / (p.stem + ".jpg")
                if not t.exists():
                    mit_box(im, boxes_px(iid, im.size), max(3, im.size[0] // 200)).save(t, quality=85)
                files.append(t)
            else:
                files.append(p)
            views = "/".join(v[:3] for v in ("frontal", "lateral", "oblique") if r[v] == "1")
            labels.append(f"{iid[3:10]} {'+'.join(region(r))} {views} hw{r['hardware']} n{r['fracture_count']}")
        for k in range(0, len(files), 12):
            out = INTERN / f"vielfalt_{ordner}_{k // 12}.jpg"
            kt.contact_sheet(files[k:k + 12], out, cols=4, cell=330, labels=labels[k:k + 12])
            print(out, len(files[k:k + 12]))


GEPRUEFT_BOGEN = "Ja – Kontaktbogen-Sichtung (KI) mit vergrößertem Ausschnitt der Frakturregion, ärztliche Freigabe empfohlen"
VIELFALT_HINWEIS = " Vielfalts-Erweiterung vom 15.12.2026."
SEITE_OBL = "Seite nicht bestimmbar (Schrägprojektion, kein Seitenmarker)."
# Feste Auswahl (Sichtung: _intern/vielfalt_Fractured_*.jpg, vielfalt_Non_fractured_*.jpg, Frakturausschnitte
# vielfalt_zoom_0.jpg/vielfalt_zoom_1.jpg). Nicht übernommen u. a.: Bilder mit Logo/Untersuchungstext, mit
# angeschnittenem Kinderkopf, mit Schmuck/Fremdkörper am Arm (IMG0000215), sowie aufeinanderfolgende IDs, die
# vermutlich dieselbe Untersuchung wie bestehende Einträge zeigen (z. B. IMG0002303, IMG0002319, IMG0002328,
# IMG0002335/2336, IMG0002340/2341, IMG0002366–2368) und unklare Befunde (IMG0000143).
AUSWAHL_VIELFALT = [
    dict(iid="IMG0002324", ordner="Fractured", markiert=True, fach=FACH_KIND,
         befund="Humerusschaftfraktur-Kind-Gips",
         titel="Humerusschaftfraktur beim Kind im Oberarmgips, seitlich",
         diagnose="Humerusschaftfraktur beim Kind, im Gips ruhiggestellt",
         modalitaet="Röntgen Oberarm seitlich mit Rumpf (laut Datensatz seitliche Projektion), im Gipsverband",
         mod_kurz="Roentgen-Oberarm", region="Oberarm (Humerusschaft)", patient=PAT_KIND,
         beschreibung="Seitliche Aufnahme des Oberarms eines Kindes; neben dem Arm sind Wirbelsäule, Rippen und Becken abgebildet. Der Oberarm liegt in einem zirkulären Gipsverband, dessen körnige Struktur sich als breiter Mantel um den Knochen abzeichnet. Im Humerusschaft eine schräg verlaufende Fraktur mit leichter Stufenbildung und geringer Achsabweichung der Fragmente (Frakturbox des Datensatzes). Kein Osteosynthesematerial.",
         lernhinweise="Humerusschaftfrakturen bei Kindern werden meist konservativ behandelt (Gips, Gilchrist- oder Oberarmschiene); wegen des hohen Remodellierungspotenzials werden geringe Achsabweichungen toleriert. Bei Schaftfrakturen immer den N. radialis prüfen (Fallhand). Passen Anamnese und Befund nicht zusammen, an eine nicht-akzidentelle Verletzung denken.",
         hinweise=f"{LABEL_HINWEIS} {SEITE_LAT} {OHNE_LOGO} {HERKUNFT}{VIELFALT_HINWEIS}",
         vielfalt="Einzige Humerusschaftfraktur im Archiv, beim Kind und bereits im Gips (Gipsstruktur überlagert den Knochen) – ergänzt die suprakondyläre Fraktur und die Unterarmschaftfraktur bei Kindern."),
    dict(iid="IMG0000189", ordner="Fractured", markiert=True, fach=FACH_KIND,
         befund="Distale-Unterarmfraktur-Kleinkind",
         titel="Metaphysäre Fraktur des distalen Unterarms beim Kleinkind, seitlich",
         diagnose="Fraktur der distalen Unterarmmetaphyse beim Kleinkind (Wulst-/Biegungsfraktur-Typ)",
         modalitaet="Röntgen Arm/Unterarm seitlich mit Handgelenk (laut Datensatz seitliche Projektion)",
         mod_kurz="Roentgen-Unterarm", region="Distaler Unterarm/Handgelenk", patient=PAT_KIND,
         beschreibung="Seitliche Aufnahme des Arms eines Kleinkindes mit gebeugtem Ellenbogen und Hand. Am distalen Unterarm, kurz proximal der Wachstumsfuge, eine diskrete Knickbildung bzw. Vorwölbung der Kortikalis der Metaphyse (Frakturbox des Datensatzes) – typisch für eine Wulst- oder Biegungsfraktur. Die distalen Epiphysen und nur wenige kleine, rundliche Handwurzel-Knochenkerne sind angelegt (offene Wachstumsfugen, junges Kind). Keine Gelenkbeteiligung erkennbar.",
         lernhinweise="Wulst-(Torus-) und Grünholzfrakturen sind typische kindliche Frakturformen der distalen Unterarmmetaphyse und oft nur als feine Kortikalisvorwölbung sichtbar – die Kortikalis in beiden Ebenen konsequent nachfahren. Reine Wulstfrakturen sind stabil und werden kurz ruhiggestellt.",
         hinweise=f"{LABEL_HINWEIS} {SEITE_LAT} {OHNE_LOGO} {HERKUNFT}{VIELFALT_HINWEIS}",
         vielfalt="Feine metaphysäre Fraktur am distalen Unterarm eines Kleinkindes (nur wenige Handwurzelkerne) – Gegenstück zur Unterarmschaftfraktur eines älteren Kindes im Archiv."),
    dict(iid="IMG0002348", ordner="Fractured", markiert=True, fach=FACH_ERW,
         befund="Distale-Fibulafraktur-seitlich",
         titel="Schräge Fraktur der distalen Fibula im seitlichen Sprunggelenksbild",
         diagnose="Distale Fibulafraktur (Außenknöchelfraktur), Lokalisation laut Datensatz-Box",
         modalitaet="Röntgen Sprunggelenk und distaler Unterschenkel seitlich",
         mod_kurz="Roentgen-Sprunggelenk", region="Sprunggelenk/distaler Unterschenkel", patient=PAT_ERW,
         beschreibung="Seitliche Aufnahme von Sprunggelenk, Rückfuß und distalem Unterschenkel einer erwachsenen Person. Oberhalb des oberen Sprunggelenks verläuft über dem dorsalen Anteil der distalen Unterschenkelknochen eine lange, schräge Frakturlinie mit kleiner Stufe an der Hinterkante – am ehesten schräge Fraktur der distalen Fibula (Frakturbox des Datensatzes). Talus und Kalkaneus regelrecht, Gelenkspalt des oberen Sprunggelenks erhalten. Im oberen Bildbereich, überwiegend außerhalb des Beins, zahlreiche kleine punktförmige helle Artefakte.",
         lernhinweise="Schräge Fibulafrakturen auf Höhe der Syndesmose entsprechen meist Weber-B-Frakturen (Supinations-Außenrotations-Trauma); im seitlichen Bild ist die Frakturlinie oft besser zu sehen als im a.p.-Bild. Für die Stabilität zählen medialer Gelenkspalt, Syndesmose und Innenknöchel. Punktförmige Artefakte außerhalb des Körpers nicht mit Fremdkörpern verwechseln.",
         hinweise=(f"{LABEL_HINWEIS} {SEITE_LAT} {OHNE_LOGO} {HERKUNFT} Die a.p.-Aufnahme derselben Untersuchung "
                   f"(IMG0002347) enthält ein Logo und wurde nicht verwendet.{VIELFALT_HINWEIS}"),
         vielfalt="Erste Sprunggelenks-/Außenknöchelfraktur im Archiv (Erwachsene/r, seitliche Projektion) – neue Frakturregion neben Hüfte, Humerus, Unterarm und Tibiaschaft."),
    dict(iid="IMG0002343", ordner="Fractured", markiert=True, fach=FACH_ERW,
         befund="Unterschenkelfraktur-Tibiamarknagel",
         titel="Unterschenkelfraktur mit einliegendem Tibiamarknagel, seitlich",
         diagnose="Tibia- und Fibulaschaftfraktur bei intramedullärer Nagelung der Tibia",
         modalitaet="Röntgen Unterschenkel seitlich mit Sprunggelenk",
         mod_kurz="Roentgen-Unterschenkel", region="Unterschenkel (Tibia- und Fibulaschaft)", patient=PAT_ERW,
         beschreibung="Seitliche Aufnahme des Unterschenkels einer erwachsenen Person mit Sprunggelenk. In der Tibia liegt ein Marknagel, dessen distales Ende oberhalb des Sprunggelenks liegt. Entlang des Nagels im distalen Tibiaschaft unregelmäßige Frakturlinien mit kleinen Kortikalisfragmenten, in der Fibula auf ähnlicher Höhe eine schräge Fraktur mit leichter Verschiebung (zwei Frakturboxen des Datensatzes). Oberes Sprunggelenk und Rückfuß regelrecht abgebildet.",
         lernhinweise="Bei liegendem Osteosynthesematerial gezielt auf Implantatlage, Implantatbruch, Lockerungssäume, Frakturspalt und Kallus achten. Die Marknagelung ist Standard bei Tibiaschaftfrakturen; eine begleitende Fibulaschaftfraktur wird meist nicht eigens versorgt.",
         hinweise=f"{LABEL_HINWEIS} {SEITE_LAT} {OHNE_LOGO} {HERKUNFT}{VIELFALT_HINWEIS}",
         vielfalt="Tibiaschaftfraktur mit Marknagel statt Fixateur externe, zusätzlich Fibulafraktur – zwei annotierte Frakturbereiche und anderes Versorgungsverfahren als im übrigen Archiv."),
    dict(iid="IMG0000102", ordner="Non_fractured", markiert=False, fach=FACH_ERW,
         befund="Normalbefund-Handgelenk-Hand-seitlich",
         titel="Normales Handgelenk mit Hand seitlich",
         diagnose="Normalbefund",
         modalitaet="Röntgen Handgelenk/Hand seitlich mit distalem Unterarm",
         mod_kurz="Roentgen-Hand", region="Hand/Handgelenk", patient=PAT_ERW,
         beschreibung="Seitliche Aufnahme von distalem Unterarm, Handgelenk und Hand einer erwachsenen Person mit leicht gebeugten Fingern. Radius und Ulna projizieren sich weitgehend übereinander, Handwurzel-, Mittelhand- und Fingerknochen überlagern sich projektionsbedingt. Keine Frakturlinie und keine Fehlstellung erkennbar (laut Datensatz Normalbefund), Weichteile unauffällig. Am oberen Bildrand ein heller Streifen (Bildrand).",
         lernhinweise="Im seitlichen Handgelenksbild sollen Radius, Os lunatum, Os capitatum und Metakarpale III in einer Linie stehen – Abweichungen sprechen für karpale Instabilitäten oder (peri)lunäre Luxationen. Die seitliche Aufnahme ist für die Abkippung distaler Radiusfrakturen unverzichtbar.",
         hinweise=f"{NORMAL_HINWEIS} {SEITE_LAT} {OHNE_LOGO} {HERKUNFT}{VIELFALT_HINWEIS}",
         vielfalt="Erster Normalbefund von Handgelenk und Hand im Archiv (seitliche Projektion, Erwachsene/r)."),
    dict(iid="IMG0000061", ordner="Non_fractured", markiert=False, fach=FACH_ERW,
         befund="Normalbefund-Fuss-schraeg",
         titel="Normaler Fuß in Schrägaufnahme",
         diagnose="Normalbefund",
         modalitaet="Röntgen Fuß schräg mit Sprunggelenk (laut Datensatz Schrägprojektion)",
         mod_kurz="Roentgen-Fuss", region="Fuß und Sprunggelenk", patient=PAT_ERW,
         beschreibung="Schräge Aufnahme von Fuß und Sprunggelenk einer erwachsenen Person. Abgebildet sind distaler Unterschenkel, Talus, Kalkaneus, Fußwurzel, Mittelfuß und Zehen; die Mittelfußknochen sind in der Schrägprojektion fächerförmig nebeneinander dargestellt. Keine Frakturlinie oder Fehlstellung erkennbar, Gelenkspalten regelrecht (laut Datensatz Normalbefund).",
         lernhinweise="Die Schrägaufnahme stellt Mittelfuß, Fußwurzel (Os cuboideum, Lisfranc-Gelenklinie) und die Basis des Metatarsale V überlagerungsarm dar – typische Frakturorte nach Umknicktrauma. Die Ottawa-Regeln helfen bei der Entscheidung, ob geröntgt werden muss.",
         hinweise=f"{NORMAL_HINWEIS} {SEITE_OBL} {OHNE_LOGO} {HERKUNFT}{VIELFALT_HINWEIS}",
         vielfalt="Normalbefund des Fußes in Schrägprojektion – ergänzt das seitliche Normalbild von Sprunggelenk und Fuß um eine weitere Ebene."),
]

VIELFALT_ALT = {
    "IMG0002339": "Dislozierte per-/subtrochantäre Femurfraktur rechts mit Verkürzung (erwachsener Mann), auf die Hüfte zentrierte Aufnahme; ob IMG0002337 dieselbe Person zeigt, gibt der Datensatz nicht an.",
    "IMG0002337": "Pertrochantäre Femurfraktur rechts in der Beckenübersicht – andere Frakturhöhe und anderer Bildausschnitt als die per-/subtrochantäre Fraktur.",
    "IMG0002306": "Proximale Humerusfraktur links (Collum chirurgicum) mit Arm am Körper; IMG0002305 zeigt vermutlich dieselbe Untersuchung in Abduktion (aufeinanderfolgende IDs, gleiche Seite).",
    "IMG0002305": "Gleiche Frakturregion wie IMG0002306 in Abduktionsstellung (vermutlich dieselbe Person) – Lernziel: die Projektion verändert die Darstellung der Fraktur.",
    "IMG0002331": "Suprakondyläre Humerusfraktur beim Kind (seitlich) – typische kindliche Ellenbogenfraktur.",
    "IMG0002317": "Unterarmschaftfraktur von Radius und Ulna beim Kind – im Archiv daneben die feine metaphysäre Fraktur am distalen Unterarm eines Kleinkindes.",
    "IMG0002321": "Nicht dislozierte Spiralfraktur der distalen Tibia beim Kind – einzige kindliche Fraktur der unteren Extremität.",
    "IMG0002369": "Femurschaftfraktur mit gebrochenem Marknagel und ausgeprägtem Kallus – Komplikationsbild nach Osteosynthese.",
    "IMG0002374": "Distale Tibiaschaftfraktur mit Fixateur externe – anderes Versorgungsverfahren als der Tibiamarknagel im Archiv.",
    "IMG0000099": "Normale Beckenübersicht (erwachsen) – Vergleichsbild zu den Hüftfrakturen.",
    "IMG0000089": "Normale Schulter rechts a.p. (erwachsen) – Vergleichsbild zu den proximalen Humerusfrakturen.",
    "IMG0000198": "Normaler Unterarm mit Ellenbogen und Handgelenk (erwachsen) – Vergleichsbild zu den Unterarmfrakturen.",
    "IMG0000178": "Normales Sprunggelenk und Fuß seitlich (erwachsen) – Vergleichsbild zur Außenknöchelfraktur; daneben ein Fuß-Normalbild in Schrägprojektion.",
}


def vielfalt():
    """Ergänzt „vielfalt“ bei bestehenden Einträgen und baut AUSWAHL_VIELFALT (idempotent, gleiche Aufbereitung wie build())."""
    man = kt.Manifest(KEY)
    rows_m = man.entries()
    for e in rows_m:
        iid = e["original_id"].split(".")[0]
        if iid in VIELFALT_ALT:
            e["vielfalt"] = VIELFALT_ALT[iid] + (" Markierte Lösungsfassung."
                                                 if e["staging_datei"].endswith("_markiert.png") else "")
    man.path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rows_m), encoding="utf-8")
    rows, _ = tabelle()
    info = {r["image_id"]: r for r in rows}
    for a in AUSWAHL_VIELFALT:
        iid = a["iid"] + ".jpg"
        src = KAND / f"{a['ordner']}__{iid}"
        im = Image.open(src)
        assert im.format == "JPEG" and im.mode == "L", (src, im.format, im.mode)
        w0, h0 = im.size
        klein = kt.fit_max(im, 2048)
        w1, h1 = klein.size
        groesse = f"von {w0} × {h0} px proportional auf {w1} × {h1} px verkleinert (Lanczos)"
        stamm = f"{KEY}_{a['iid']}_{kt.slug(a['befund'])}"
        ziel = STAGE / f"{stamm}.png"
        kt.save_png(klein, ziel)
        r = info[iid]
        boxes = boxes_px(iid, klein.size)
        label = "dataset.csv: " + ", ".join(f"{k}={r[k]}" for k in SPALTEN)
        if a["ordner"] == "Fractured":
            label += f"; YOLO-Annotation: {len(boxes)} Frakturbox(en)"
        gemeinsam = dict(
            quelle_key=KEY, fachgebiet=a["fach"], modalitaet=a["modalitaet"], modalitaet_kurz=a["mod_kurz"],
            koerperregion=a["region"], diagnose=a["diagnose"], lernhinweise=a["lernhinweise"], patient=a["patient"],
            label_original=label, original_id=f"{iid} (Ordner images/{a['ordner']})",
            original_url=f"{ZIP_URL}#FracAtlas/images/{a['ordner']}/{iid}", datensatz_url=DATENSATZ_URL,
            lizenz="CC BY 4.0", lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"], urheber=URHEBER,
            namensnennung=NAMENSNENNUNG, zitation=ZITATION, geprueft=GEPRUEFT_BOGEN,
        )
        man.add(staging_datei=str(ziel), befund_kurz=a["befund"], titel=a["titel"],
                beschreibung=a["beschreibung"], hinweise=a["hinweise"], vielfalt=a["vielfalt"],
                bearbeitung=(f"{groesse} und verlustfrei als PNG gespeichert (Original: JPEG, 8 bit Graustufen); "
                             f"sonst unverändert"),
                **gemeinsam)
        if a.get("markiert"):
            pad = 6
            rahmen = [(max(0, x0 - pad), max(0, y0 - pad), min(w1 - 1, x1 + pad), min(h1 - 1, y1 + pad))
                      for x0, y0, x1, y1 in boxes]
            ziel_m = STAGE / f"{stamm}_markiert.png"
            kt.save_png(mit_box(klein, rahmen, 5), ziel_m)
            satz = ("In dieser Fassung markiert ein gelber Rahmen die im Datensatz annotierte Frakturregion."
                    if len(boxes) == 1 else
                    f"In dieser Fassung markieren {len(boxes)} gelbe Rahmen die im Datensatz annotierten "
                    f"Frakturbereiche.")
            man.add(staging_datei=str(ziel_m), befund_kurz=a["befund"] + "-markiert",
                    titel=a["titel"] + " (markiert)", beschreibung=a["beschreibung"] + " " + satz,
                    hinweise=(a["hinweise"] + " Markierung = Frakturbox der YOLO-Annotation des Datensatzes "
                              "(Rechteck um die Frakturregion, nicht pixelgenau)."),
                    vielfalt=a["vielfalt"] + " Markierte Lösungsfassung.",
                    bearbeitung=(f"{groesse}, in RGB umgewandelt und die Frakturbox(en) der YOLO-Annotation des "
                                 f"Datensatzes als gelber Rahmen (Linienstärke 5 px, 6 px nach außen erweitert) "
                                 f"eingezeichnet; als PNG gespeichert"),
                    **gemeinsam)
    print("Einträge:", len(man.entries()))

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    {"meta": meta, "kandidaten": kandidaten, "sheets": sheets, "build": build,
     "vielfalt_sheets": vielfalt_sheets, "vielfalt": lambda: vielfalt()}[cmd]()
