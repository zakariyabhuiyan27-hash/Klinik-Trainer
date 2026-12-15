#!/usr/bin/env python3
"""NCT-CRC-HE-100K – kuratierte HE-Gewebekacheln (Kolorektalkarzinom und Normalgewebe).

Quelle
    Kather JN, Halama N, Marx A. 100,000 histological images of human colorectal cancer and
    healthy tissue. Zenodo 2018, doi:10.5281/zenodo.1214456 (Record 1214456, v0.1).
    Datei NCT-CRC-HE-100K.zip (11,7 GB): 100.000 nicht überlappende HE-Kacheln, 224 × 224 px
    bei 0,5 µm/px, farbnormalisiert nach Macenko; 9 Klassen ADI, BACK, DEB, LYM, MUC, MUS, NORM,
    STR, TUM; aus 86 FFPE-Schnitten (NCT-Biobank Heidelberg, Pathologie UMM Mannheim).
Zugang
    Das ZIP wird NICHT geladen: zenodo.org beantwortet Range-Requests (HTTP 206), daher liest
    kt.remote_zip nur das Inhaltsverzeichnis und die gewählten Einzelkacheln.
Lizenz
    Zenodo-API https://zenodo.org/api/records/1214456 -> metadata.license.id = "cc-by-4.0".

Ablauf (immer ``python3 -I``)
    python3 -I NCT-CRC.py kandidaten    # Stichprobe je Klasse nach raw/, Kontaktbögen nach _intern
    python3 -I NCT-CRC.py finalisieren  # TIF -> PNG (verlustfrei, 224 px), 3×3-Montage, Manifest
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E702

import argparse
import json
import random
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

KEY = "NCT-CRC"
RECORD_API = "https://zenodo.org/api/records/1214456"
ZIP_URL = "https://zenodo.org/api/records/1214456/files/NCT-CRC-HE-100K.zip/content"
DATENSATZ_URL = "https://doi.org/10.5281/zenodo.1214456"
KLASSEN = ["ADI", "BACK", "DEB", "LYM", "MUC", "MUS", "NORM", "STR", "TUM"]
N_KANDIDATEN = 16

RAW = kt.raw_dir(KEY)
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"


def _zip():
    # kleine Blöcke (256 KB): jede Kachel (~150 KB) kostet nur 1–2 Range-Requests
    return kt.remote_zip(ZIP_URL, block_size=256 << 10, max_blocks=16)


def kandidaten():
    rec = kt.get_json(RECORD_API)
    (RAW / "zenodo_record.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    print("Lizenz laut Zenodo-API:", rec["metadata"]["license"])
    z = _zip()
    namen = [n for n in z.namelist() if n.lower().endswith((".tif", ".tiff"))]
    (RAW / "namelist.txt").write_text("\n".join(namen))
    by = defaultdict(list)
    for n in namen:
        by[n.split("/")[-2]].append(n)
    print({k: len(v) for k, v in sorted(by.items())})
    for klasse in KLASSEN:
        rnd = random.Random(f"kt-{klasse}")
        wahl = rnd.sample(sorted(by[klasse]), N_KANDIDATEN)
        paths = []
        for n in wahl:
            dest = RAW / "kandidaten" / klasse / Path(n).name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                dest.write_bytes(z.read(n))
                time.sleep(0.3)  # Zenodo schonen (Rate-Limit)
            png = INTERN / "kandidaten_png" / klasse / (dest.stem + ".png")
            png.parent.mkdir(parents=True, exist_ok=True)
            Image.open(dest).convert("RGB").save(png)
            paths.append(png)
        kt.contact_sheet(paths, INTERN / f"ks_{klasse}.jpg", cols=4, cell=336,
                         labels=[f"{i}: {p.stem}" for i, p in enumerate(paths)])
        print(klasse, "fertig", flush=True)


LABEL_EN = {
    "ADI": "Adipose (ADI)", "BACK": "background (BACK)", "DEB": "debris (DEB)",
    "LYM": "lymphocytes (LYM)", "MUC": "mucus (MUC)", "MUS": "smooth muscle (MUS)",
    "NORM": "normal colon mucosa (NORM)", "STR": "cancer-associated stroma (STR)",
    "TUM": "colorectal adenocarcinoma epithelium (TUM)",
}

# Auswahl nach Sichtung (Kontaktbögen + 2,5–3-fach vergrößerte Einzelansicht). Kacheln mit
# offensichtlichem Label-Rauschen (z. B. DEB-Kacheln mit vitalem Tumor) wurden verworfen.
AUSWAHL = [
    dict(id="ADI-FMKCHQTS", region="Darmwand/Mesenterium (Kolorektum)",
         titel="Fettgewebe – univakuoläre Adipozyten (HE)",
         befund_kurz="Fettgewebe", diagnose="Fettgewebe (Normalgewebe)",
         beschreibung="Große, polygonale, optisch leere Fettzellen, die durch feine eosinophile "
         "Zellmembranen voneinander abgegrenzt sind. Das Fett selbst ist bei der Paraffineinbettung "
         "herausgelöst, daher erscheinen die Zellen weiß. Die Zellkerne sind an den Rand gedrängt und "
         "nur an einzelnen Zellgrenzen als kleine, abgeflachte dunkle Verdichtungen zu sehen. "
         "Zwischen den Adipozyten liegen nur wenige zarte Bindegewebsfäden.",
         lernhinweise="Univakuoläres (weißes) Fettgewebe: eine große Fettvakuole pro Zelle, Kern "
         "randständig („Siegelring-ähnlich“). Leere Räume in HE sind bei Fett ein Einbettungsartefakt "
         "(Lipide durch Alkohol/Xylol gelöst)."),
    dict(id="ADI-AHSLVPCK", region="Darmwand/Mesenterium (Kolorektum)",
         titel="Fettgewebe mit Kapillaren in den Septen (HE)",
         befund_kurz="Fettgewebe-Kapillaren", diagnose="Fettgewebe (Normalgewebe)",
         beschreibung="Unterschiedlich große, rundlich-polygonale Fettzellen mit dünnen eosinophilen "
         "Membranen und optisch leerem Zellinhalt. In den schmalen Bindegewebssepten zwischen den "
         "Adipozyten verlaufen Kapillaren, in denen leuchtend rote Erythrozyten liegen. Einzelne "
         "abgeflachte Kerne (Adipozyten, Endothel- und Bindegewebszellen) liegen an den Zellgrenzen. "
         "Einige Membranen sind tangential angeschnitten und wirken dadurch gefältelt.",
         lernhinweise="Fettgewebe ist reich kapillarisiert – jede Fettzelle grenzt an eine Kapillare. "
         "In der Tumorpathologie ist Fettgewebe vor allem für die Beurteilung der Infiltrationstiefe "
         "(pT3: Infiltration ins perikolische Fettgewebe) wichtig."),
    dict(id="BACK-PANANLTE", region="Objektträger ohne Gewebe",
         titel="Bildhintergrund ohne Gewebe (HE-Schnitt, Leerfläche)",
         befund_kurz="Hintergrund", diagnose="Kein Gewebe (Hintergrund des Objektträgers)",
         beschreibung="Weitgehend homogene, sehr blass rosafarbene Fläche ohne Zellen oder "
         "Gewebestrukturen. Rechts im Bild liegt ein einzelnes kleines, dunkelrotes Partikel "
         "(Verunreinigung bzw. Pigmentkorn). Bei genauer Betrachtung ist ein feines Blockmuster "
         "erkennbar, das von der Bildkompression beim Scannen stammt.",
         lernhinweise="Leerflächen gehören zu jedem digitalisierten Schnitt und werden in "
         "KI-Datensätzen als eigene Klasse geführt, damit Algorithmen Gewebe von Hintergrund trennen "
         "können. Kleine Partikel ohne Zellstruktur sind kein Befund."),
    dict(id="BACK-NGTKYHAM", region="Objektträger ohne Gewebe",
         titel="Bildhintergrund mit Partikeln/Niederschlag (HE-Schnitt)",
         befund_kurz="Hintergrund-Partikel", diagnose="Kein Gewebe (Hintergrund mit Artefakten)",
         beschreibung="Blasse, grau-violett getönte Fläche ohne Zellen und ohne Gewebearchitektur. "
         "Darüber verstreut liegen zahlreiche kleine, unscharf begrenzte violette Körnchen und "
         "Klümpchen ohne Kern- oder Zellstruktur. Am ehesten handelt es sich um Farbstoffniederschlag "
         "oder Verunreinigungen außerhalb der Fokusebene.",
         lernhinweise="Artefakte wie Farbniederschläge (z. B. Hämatoxylin-Präzipitat) oder Staub "
         "dürfen nicht mit Zellen oder Mikroorganismen verwechselt werden. Hinweis auf Artefakt: "
         "fehlende Kern-/Zytoplasmagliederung, unscharfe Grenzen, Lage außerhalb des Gewebes."),
    dict(id="DEB-KEQYIMCT", region="Kolorektum (Tumorgewebe)",
         titel="Nekrotischer Detritus mit Kerntrümmern (HE)",
         befund_kurz="Nekrose-Detritus", diagnose="Nekrose/Detritus (Zelltrümmer)",
         beschreibung="Amorphe, feinkörnig eosinophile Masse ohne erkennbare Gewebearchitektur. "
         "Darin liegen zahlreiche unregelmäßige, tiefblaue Kernbruchstücke (Karyorrhexis) und "
         "einzelne kleine optisch leere Vakuolen. Intakte Zellen mit erhaltenem Kern und Zytoplasma "
         "sind kaum noch abgrenzbar.",
         lernhinweise="Kernstaub in eosinophiler Nekrose entspricht dem Bild der „schmutzigen Nekrose“ "
         "(dirty necrosis), die in Drüsenlichtungen kolorektaler Adenokarzinome typisch ist und z. B. "
         "bei Lebermetastasen unbekannten Ursprungs an ein kolorektales Karzinom denken lässt. "
         "Kernveränderungen der Nekrose: Pyknose, Karyorrhexis, Karyolyse."),
    dict(id="DEB-LFLCGKYY", region="Kolorektum (Tumorgewebe)",
         titel="Koagulationsnekrose mit Zellschatten (HE)",
         befund_kurz="Koagulationsnekrose", diagnose="Nekrose (Koagulationsnekrose)",
         beschreibung="Dichte, homogen eosinophile Fläche, in der die Umrisse ehemaliger Zellen noch "
         "schattenhaft erkennbar sind. Zellkerne fehlen fast vollständig oder sind nur noch als blasse "
         "Reste angedeutet (Karyolyse). Feine weiße Spalten durchziehen das Areal (Schrumpfungs- bzw. "
         "Schneideartefakte).",
         lernhinweise="Bei der Koagulationsnekrose bleibt die Zellkontur zunächst erhalten "
         "(„Zellschatten“, ghost cells), während die Kerne verschwinden. Großflächige Tumornekrosen "
         "entstehen typischerweise, wenn rasch wachsendes Tumorgewebe seine Blutversorgung überschreitet."),
    dict(id="LYM-TPYYKNLH", region="Kolorektum (lymphatisches Gewebe)",
         titel="Dicht gelagerte Lymphozyten (HE)",
         befund_kurz="Lymphozyten", diagnose="Lymphozytäres Infiltrat/lymphatisches Gewebe",
         beschreibung="Flächenhaft dicht gelagerte kleine, runde Zellen mit kräftig basophilen, runden "
         "Kernen und nur einem schmalen Zytoplasmasaum. Das Chromatin ist grobschollig verdichtet; die "
         "Kerne sind etwa erythrozytengroß und untereinander sehr gleichförmig. Links oben ist ein "
         "kleines Gefäß mit Endothel und wenigen Erythrozyten angeschnitten.",
         lernhinweise="Kleine Lymphozyten sind die Referenzgröße in der Histologie: Kern ≈ 1 Erythrozyt "
         "(ca. 7 µm). Dichte Lymphozyteninfiltrate im und am Tumor (tumorinfiltrierende Lymphozyten) "
         "gelten beim kolorektalen Karzinom als prognostisch günstig."),
    dict(id="LYM-WHWTWMDR", region="Kolorektum (lymphatisches Gewebe)",
         titel="Lymphozyten um ein kleines Gefäß (HE)",
         befund_kurz="Lymphozyten-Gefaess", diagnose="Lymphozytäres Infiltrat/lymphatisches Gewebe",
         beschreibung="Zahlreiche kleine Lymphozyten mit runden, dunklen Kernen und schmalem "
         "Zytoplasma, etwas lockerer gelagert als in einem Follikelzentrum. Oben im Bild liegt ein "
         "angeschnittenes kleines Gefäß mit relativ kräftiger, rosafarbener Wand und auffallend "
         "plumpen Endothelzellen, das von Lymphozyten umgeben ist. Dazwischen finden sich einzelne "
         "größere Zellen mit helleren Kernen.",
         lernhinweise="Lymphozyten wandern über Venulen mit hohem (kubischem) Endothel in "
         "lymphatisches Gewebe ein. Im Tumorkontext spricht ein lymphozytenreiches Stroma für eine "
         "ausgeprägte Immunantwort."),
    dict(id="MUC-DTRLDFAL", region="Kolorektum (Tumorgewebe)",
         titel="Extrazellulärer Schleim mit einzelnen Zellen (HE)",
         befund_kurz="Schleim", diagnose="Extrazellulärer Schleim (Muzin)",
         beschreibung="Blass blau-violettes, fein netzig-fädiges Material, das das gesamte Bildfeld "
         "ausfüllt und keine Gewebearchitektur besitzt. Die Schleimfäden bilden ein lockeres "
         "Maschenwerk mit rundlichen, optisch leeren Räumen. Am linken und oberen Bildrand sowie in der "
         "Bildmitte schwimmen einzelne kompakte, dunkel gefärbte Zellen bzw. Zellreste im Schleim.",
         lernhinweise="Extrazelluläre Schleimseen sind typisch für muzinöse Adenokarzinome (> 50 % "
         "des Tumors aus extrazellulärem Muzin). Im Schleim schwimmende Zellen müssen auf "
         "Tumorzellen (z. B. Siegelringzellen) geprüft werden."),
    dict(id="MUC-SVGCYQNR", region="Kolorektum (Tumorgewebe)",
         titel="Schleim mit blasigen Vakuolen und Fäden (HE)",
         befund_kurz="Schleim-Vakuolen", diagnose="Extrazellulärer Schleim (Muzin)",
         beschreibung="Lockeres, blass violettes Schleimmaterial mit zahlreichen blasigen, optisch "
         "leeren Vakuolen unterschiedlicher Größe. Dazwischen ziehen kräftigere rosa-violette Stränge "
         "und Fäden, die verdichtetem Muzin bzw. feinen Bindegewebssepten entsprechen. Erhaltene "
         "Zellkerne sind kaum zu erkennen.",
         lernhinweise="Muzin färbt sich in HE blass basophil bis grau-blau (Spezialfärbungen: PAS, "
         "Alcianblau). Zellarme Schleimseen allein beweisen kein Karzinom – entscheidend ist der "
         "Nachweis von Tumorepithel."),
    dict(id="MUS-HQVFHSVE", region="Darmwand (Muscularis propria, Kolorektum)",
         titel="Glatte Muskulatur im Längsschnitt (HE)",
         befund_kurz="Glatte-Muskulatur-laengs", diagnose="Glatte Muskulatur (Normalgewebe)",
         beschreibung="Parallel angeordnete, lang gestreckte glatte Muskelzellen mit kräftig "
         "eosinophilem, fein fibrillärem Zytoplasma. Die Zellkerne sind zentral gelegen, länglich "
         "und zigarrenförmig mit abgerundeten Enden und feinem Chromatin. Die Zellen bilden "
         "Bündel, zwischen denen schmale Spalten bzw. lockeres Bindegewebe liegen (rechts unten).",
         lernhinweise="Glatte Muskulatur: spindelige Zellen mit zentralem, zigarrenförmigem Kern ohne "
         "Querstreifung. Abgrenzung zum Bindegewebe: Fibroblastenkerne sind schmaler, spitzer und "
         "wellig, das Kollagen ist azellulärer und heller eosinophil."),
    dict(id="MUS-QCRISTRL", region="Darmwand (Muscularis propria, Kolorektum)",
         titel="Glatte Muskulatur im Quer-/Schrägschnitt (HE)",
         befund_kurz="Glatte-Muskulatur-quer", diagnose="Glatte Muskulatur (Normalgewebe)",
         beschreibung="Bündel glatter Muskulatur mit homogen eosinophilem Zytoplasma, durch einen "
         "breiten, optisch leeren Spalt (Retraktionsartefakt) getrennt. Weil die Zellen quer bzw. "
         "schräg angeschnitten sind, erscheinen die zentral liegenden Kerne rund bis oval statt "
         "zigarrenförmig. Teilweise sind um die Kerne schmale helle Höfe zu sehen.",
         lernhinweise="Die Schnittrichtung bestimmt das Kernbild: längs angeschnittene glatte Muskelzellen "
         "zeigen zigarrenförmige, quer angeschnittene runde Kerne. Die Muscularis propria besteht aus "
         "innerer Ring- und äußerer Längsschicht."),
    dict(id="NORM-RLIRYPSD", region="Dickdarmschleimhaut",
         titel="Normale Dickdarmkrypte im Querschnitt mit Becherzellen (HE)",
         befund_kurz="Normale-Kolonmukosa-Krypte", diagnose="Normale Kolonschleimhaut",
         beschreibung="Querschnitt einer Krypte, deren Epithelzellen radiär um ein zentrales, "
         "schleimgefülltes Lumen angeordnet sind. Fast alle Zellen sind Becherzellen, deren Zytoplasma "
         "von großen, fein gesprenkelten grau-blauen Schleimvakuolen eingenommen wird; die Zellgrenzen "
         "zeichnen sich als feine rosa Linien ab. Die Kerne sind an den basalen Zellpol gedrängt und in "
         "dieser Schnittebene nur am Außenrand (v. a. rechts) als schmale dunkle Verdichtungen zu sehen. "
         "Außen schließt sich ein schmaler Saum Lamina propria an.",
         lernhinweise="Normale Kolonkrypten: reichlich Becherzellen, basal aufgereihte kleine Kerne, "
         "regelmäßige Anordnung. Im Adenom/Karzinom gehen Becherzellen verloren und die Kerne werden "
         "groß, länglich und mehrreihig (vgl. Tumorepithel)."),
    dict(id="NORM-YHDWWIDE", region="Dickdarmschleimhaut",
         titel="Normale Dickdarmschleimhaut – Krypten und Lamina propria (HE)",
         befund_kurz="Normale-Kolonmukosa", diagnose="Normale Kolonschleimhaut",
         beschreibung="Zwei angeschnittene Krypten mit Becherzellen und basal stehenden, "
         "gleichförmigen Kernen. Zwischen den Krypten liegt die Lamina propria mit zahlreichen "
         "Lymphozyten und Plasmazellen (radspeichenartiges Chromatin, exzentrischer Kern) sowie "
         "einzelnen eosinophilen Granulozyten mit leuchtend roten Granula. Das Stroma ist locker und "
         "enthält kleine Kapillaren.",
         lernhinweise="Lymphozyten, Plasmazellen und einzelne Eosinophile in der Lamina propria sind "
         "physiologisch. Basale Plasmozytose und Kryptenarchitekturstörungen sprechen dagegen für "
         "eine chronisch-entzündliche Darmerkrankung."),
    dict(id="STR-EDCGAVKA", region="Kolorektum (Tumorstroma)",
         titel="Tumorassoziiertes Stroma – kollagenreiche Bündel (HE)",
         befund_kurz="Tumorstroma", diagnose="Tumorassoziiertes (desmoplastisches) Stroma",
         beschreibung="Parallel verlaufende, kräftig eosinophile Kollagenbündel mit dazwischen "
         "liegenden schmalen Spalten. Eingestreut sind spindelige Fibroblastenkerne sowie einzelne "
         "kleine, runde, dunkle Kerne (Lymphozyten). Links unten ist das Stroma lockerer und "
         "kleinvakuolär aufgelockert. Tumorepithel ist in dieser Kachel nicht enthalten.",
         lernhinweise="Die desmoplastische Stromareaktion ist die bindegewebige Antwort auf "
         "invasives Karzinomwachstum. Ein hoher Stromaanteil im Tumor (Tumor-Stroma-Verhältnis) gilt "
         "beim kolorektalen Karzinom als ungünstiger Prognosefaktor."),
    dict(id="STR-NRIGCSPV", region="Kolorektum (Tumorstroma)",
         titel="Tumorassoziiertes Stroma – gewellte Kollagenfasern mit Kapillaren (HE)",
         befund_kurz="Tumorstroma-Kapillaren", diagnose="Tumorassoziiertes (desmoplastisches) Stroma",
         beschreibung="Gewellte, teils verdichtete eosinophile Kollagenfasern mit lockeren, "
         "blass-basophilen (ödematös-myxoiden) Zwischenräumen. Darin liegen Fibroblasten mit "
         "ovalen bis spindeligen Kernen und einzelne runde Zellen. Links oben und rechts unten sind "
         "kleine Gefäße mit roten Erythrozyten angeschnitten.",
         lernhinweise="Frühes, unreifes desmoplastisches Stroma ist oft myxoid-ödematös, reifes "
         "Stroma eher kollagenreich und zellarm. Myxoides, unreifes Stroma an der Invasionsfront wird "
         "mit einer ungünstigeren Prognose in Verbindung gebracht."),
    dict(id="TUM-NPIECVST", region="Kolorektum bzw. Lebermetastase (Tumorgewebe)",
         titel="Kolorektales Adenokarzinom – Tumordrüsen mit pseudostratifizierten Kernen (HE)",
         befund_kurz="Adenokarzinom-Epithel", diagnose="Adenokarzinom (kolorektal) – Tumorepithel",
         beschreibung="Angeschnittene Tumordrüsen aus hochprismatischem Epithel mit verzweigtem, "
         "schlitzförmigem Lumen. Die Kerne sind vergrößert, lang gestreckt („zigarrenförmig“), "
         "dicht gedrängt und mehrreihig (pseudostratifiziert) bis in die obere Zellhälfte verschoben; "
         "einige zeigen deutliche Nukleolen. Becherzellen fehlen. Im Lumen liegen wenige "
         "Erythrozyten und Zelltrümmer, links oben verläuft ein schmales Stromaseptum.",
         lernhinweise="Typisches Bild des kolorektalen Adenokarzinoms: drüsige Architektur mit "
         "pseudostratifizierten, zigarrenförmigen Kernen ohne Becherzellen. Vergleich mit normaler "
         "Kolonmukosa: dort basale kleine Kerne und reichlich Becherzellen."),
    dict(id="TUM-DGLMIISF", region="Kolorektum bzw. Lebermetastase (Tumorgewebe)",
         titel="Kolorektales Adenokarzinom – Tumorepithel mit Detritus im Lumen (HE)",
         befund_kurz="Adenokarzinom-Detritus", diagnose="Adenokarzinom (kolorektal) – Tumorepithel",
         beschreibung="Mehrere Tumordrüsenanteile aus atypischem Epithel mit dicht gelagerten, "
         "vergrößerten, bläschenförmigen Kernen und prominenten Nukleolen. Die Kernpolarität ist "
         "aufgehoben, Becherzellen fehlen. Im weiten Drüsenlumen liegen abgeschilferte, teils "
         "nekrotische Zellen, Kerntrümmer und Erythrozyten.",
         lernhinweise="Nekrotischer Zelldetritus in Drüsenlichtungen („dirty necrosis“) ist ein "
         "charakteristisches Merkmal des kolorektalen Adenokarzinoms. Malignitätskriterien der Kerne: "
         "Vergrößerung, Polymorphie, Polaritätsverlust, prominente Nukleolen."),
]

# 3×3-Übersicht: je eine Kachel pro Klasse in der Reihenfolge von KLASSEN (zeilenweise)
MONTAGE = ["ADI-FMKCHQTS", "BACK-PANANLTE", "DEB-KEQYIMCT",
           "LYM-TPYYKNLH", "MUC-DTRLDFAL", "MUS-HQVFHSVE",
           "NORM-YHDWWIDE", "STR-EDCGAVKA", "TUM-NPIECVST"]
GAP = 4  # weiße Trennlinie in px

GEMEINSAM = dict(
    quelle_key=KEY,
    fachgebiet="Pathologie",
    modalitaet=("Histologie, HE-Färbung (Hämatoxylin-Eosin), FFPE-Schnitt; digitalisierte Bildkachel "
                "224 × 224 px bei 0,5 µm/px, Farbnormalisierung nach Macenko"),
    modalitaet_kurz="Histologie-HE",
    patient=("unbekannt (anonymisiertes Archivgewebe; NCT-Gewebebank Heidelberg bzw. Pathologie-Archiv "
             "Universitätsmedizin Mannheim)"),
    datensatz_url=DATENSATZ_URL,
    lizenz="CC BY 4.0",
    lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"],
    urheber=("Jakob Nikolas Kather, Niels Halama, Alexander Marx (NCT Heidelberg / "
             "Universitätsmedizin Mannheim)"),
    zitation=("Kather JN, Halama N, Marx A. 100,000 histological images of human colorectal cancer and "
              "healthy tissue (NCT-CRC-HE-100K). Zenodo; 2018. doi:10.5281/zenodo.1214456. "
              "Begleitpublikation: Kather JN, Krisam J, Charoentong P, et al. Predicting survival from "
              "colorectal cancer histology slides using deep learning: a retrospective multicenter "
              "study. PLoS Med. 2019;16(1):e1002730. doi:10.1371/journal.pmed.1002730"),
    geprueft="Ja – Gewebemuster im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen",
)

HINWEIS_HERKUNFT = (
    "Farben nach Macenko normalisiert (nicht die Originalfärbung des Schnitts). Laut Datensatz stammen die "
    "Kacheln aus HE-Schnitten von Primärtumoren und Lebermetastasen kolorektaler Karzinome; die "
    "Normalgewebsklassen wurden um nicht-tumoröse Areale aus Gastrektomiepräparaten ergänzt – Organ und "
    "Lokalisation der einzelnen Kachel sind nicht dokumentiert. Klassenlabels stammen von den "
    "Datensatzautoren; der Datensatz enthält einzelne fehlklassifizierte Kacheln, diese Auswahl wurde "
    "visuell geprüft.")


def _pfad(oid: str) -> str:
    return f"NCT-CRC-HE-100K/{oid.split('-')[0]}/{oid}.tif"


def _kachel(oid: str) -> np.ndarray:
    """Kachel aus den Kandidaten (raw) laden; falls nicht vorhanden, gezielt aus dem ZIP lesen."""
    lokal = RAW / "kandidaten" / oid.split("-")[0] / f"{oid}.tif"
    if not lokal.exists():
        lokal.parent.mkdir(parents=True, exist_ok=True)
        lokal.write_bytes(_zip().read(_pfad(oid)))
    with Image.open(lokal) as im:
        arr = np.asarray(im.convert("RGB"))
    assert arr.shape == (224, 224, 3), (oid, arr.shape)
    return arr


def finalisieren():
    m = kt.Manifest(KEY)
    for e in AUSWAHL:
        oid = e["id"]
        klasse = oid.split("-")[0]
        arr = _kachel(oid)
        out = STAGE / f"NCT-CRC_{oid}_{kt.slug(e['befund_kurz'])}.png"
        Image.fromarray(arr).save(out, optimize=True)
        with Image.open(out) as chk:  # verlustfrei?
            assert np.array_equal(np.asarray(chk.convert("RGB")), arr)
        m.add(
            **GEMEINSAM,
            staging_datei=str(out),
            koerperregion=e["region"],
            befund_kurz=e["befund_kurz"],
            titel=e["titel"],
            diagnose=e["diagnose"],
            beschreibung=e["beschreibung"],
            lernhinweise=e["lernhinweise"],
            label_original=LABEL_EN[klasse],
            original_id=oid,
            original_url=f"{ZIP_URL}#{_pfad(oid)}",
            namensnennung="Bild: Kather, Halama & Marx, NCT-CRC-HE-100K, Zenodo (2018), CC BY 4.0",
            bearbeitung="unverändert (nur Formatwandlung TIFF → PNG, verlustfrei, Pixel identisch)",
            hinweise=("Originalkachel 224 × 224 px bei 0,5 µm/px (Bildfeld ca. 112 × 112 µm), keine "
                      "Skalierung – für die Anzeige ggf. ohne Glättung vergrößern. " + HINWEIS_HERKUNFT),
        )
        print("ok", out.name)

    # Montage
    n = 224
    canvas = np.full((3 * n + 2 * GAP, 3 * n + 2 * GAP, 3), 255, np.uint8)
    for i, oid in enumerate(MONTAGE):
        assert oid.split("-")[0] == KLASSEN[i]
        r, c = divmod(i, 3)
        canvas[r * (n + GAP): r * (n + GAP) + n, c * (n + GAP): c * (n + GAP) + n] = _kachel(oid)
    out = STAGE / "NCT-CRC_Montage-9-Klassen_Gewebeklassen-Uebersicht.png"
    Image.fromarray(canvas).save(out, optimize=True)
    m.add(
        **GEMEINSAM,
        staging_datei=str(out),
        koerperregion="Kolorektum (Gewebe aus Kolorektalkarzinom-Präparaten)",
        befund_kurz="Gewebeklassen-Uebersicht",
        titel="Neun Gewebeklassen im HE-Schnitt des Kolorektalkarzinoms – Übersichtstafel (HE)",
        diagnose="Übersicht: Fettgewebe, Hintergrund, Nekrose/Detritus, Lymphozyten, Schleim, glatte "
                 "Muskulatur, normale Kolonschleimhaut, Tumorstroma, Adenokarzinom-Epithel",
        beschreibung=("Tafel aus neun Originalkacheln gleicher Vergrößerung (je ca. 112 × 112 µm), "
                      "zeilenweise von links oben: Fettgewebe, Bildhintergrund ohne Gewebe, nekrotischer "
                      "Detritus; Lymphozyten, extrazellulärer Schleim, glatte Muskulatur; normale "
                      "Kolonschleimhaut mit Krypten, tumorassoziiertes Stroma, Adenokarzinom-Epithel. "
                      "Im direkten Vergleich fallen die großen, länglichen, mehrreihigen Tumorkerne rechts "
                      "unten gegenüber den kleinen basalen Kernen der normalen Krypten links unten auf. "
                      "Fettgewebe und Schleim erscheinen beide hell, unterscheiden sich aber durch scharfe "
                      "Zellmembranen (Fett) gegenüber fädig-netzigem, blau-violettem Material (Schleim)."),
        lernhinweise=("Geeignet als Zuordnungsübung: Gewebetypen am Muster erkennen, bevor Details "
                      "beurteilt werden. Dieselben neun Klassen nutzt der Datensatz für das Training von "
                      "KI-Modellen zur Gewebesegmentierung."),
        label_original="9 Klassen: " + ", ".join(LABEL_EN[k] for k in KLASSEN),
        original_id=", ".join(MONTAGE),
        original_url=f"{ZIP_URL}#NCT-CRC-HE-100K/",
        namensnennung="Bild: Kather, Halama & Marx, NCT-CRC-HE-100K, Zenodo (2018), CC BY 4.0, bearbeitet",
        bearbeitung=(f"Montage aus 9 Originalkacheln (3 × 3, je 224 × 224 px, ohne Skalierung, "
                     f"{GAP} px weiße Trennlinien), keine Beschriftung im Bild"),
        hinweise=("Kacheln (zeilenweise): " + ", ".join(MONTAGE) + ". 0,5 µm/px, keine Skalierung. "
                  + HINWEIS_HERKUNFT),
    )
    print("ok", out.name)
    print(len(m.entries()), "Manifest-Einträge")


# =========================================================================== VIELFALT 15.12.2026
# Nachtrag „Vielfalt“: weitere Kacheln je diagnostisch wichtiger Klasse. Die Dateinamen von NCT-CRC-HE-100K
# enthalten keine Schnitt-/Patientenkennung; ob eine Kachel aus einem anderen Schnitt stammt, ist daher nicht
# belegbar – gewählt wurden Kacheln mit deutlich anderem Gewebebild.
#   python3 -I NCT-CRC.py vielfalt_kandidaten -> bisher nicht gewählte lokale Kandidaten (Seed „kt-vf-<klasse>“),
#        Kontaktbögen _intern/vf_kontakt_<n>.jpg (8 Kacheln, Originalgröße 224 px, ID je Kachel)
#   python3 -I NCT-CRC.py vielfalt            -> VF_AUSWAHL als PNG ins Staging + manifest.jsonl,
#        bei bestehenden Einträgen nur Feld „vielfalt“ ergänzen
VF_KLASSEN = {"TUM": 3, "NORM": 3, "STR": 2, "LYM": 2, "MUC": 2, "DEB": 2, "MUS": 2}


def vielfalt_kandidaten():
    gewaehlt = {e["id"] for e in AUSWAHL}
    paths = []
    for klasse, n in VF_KLASSEN.items():
        frei = sorted(f for f in (RAW / "kandidaten" / klasse).glob("*.tif") if f.stem not in gewaehlt)
        paths += random.Random(f"kt-vf-{klasse}").sample(frei, min(n, len(frei)))
    for i in range(0, len(paths), 8):
        teil = paths[i:i + 8]
        kt.contact_sheet(teil, INTERN / f"vf_kontakt_{i // 8 + 1}.jpg", cols=4, cell=300, labels=[f.stem for f in teil])
    print(len(paths), "Kandidaten")


_REG = "Kolorektum (Gewebe aus Kolorektalkarzinom-Präparaten; Lokalisation der Kachel nicht dokumentiert)"
_REG_NORM = "Darmschleimhaut (laut Label normale Kolonmukosa; Organ der Kachel nicht dokumentiert)"
VF_AUSWAHL = [  # nach Kontaktbogen-Sichtung (_intern/vf_kontakt_1/2.jpg); verworfen u. a. STR-CQQQGMWE (unscharf)
    dict(id="TUM-PCFLDEVL", region=_REG, befund_kurz="Adenokarzinom-solide",
         titel="Adenokarzinom des Kolorektums – solide Tumorzellverbände (HE)",
         diagnose="Kolorektales Adenokarzinom (Tumorepithel, laut Datensatz-Label)",
         beschreibung=("HE-Kachel (ca. 112 × 112 µm). Dicht gelagerte, solide Verbände großer Tumorzellen mit ovalen bis "
                       "rundlichen, bläschenförmigen Kernen, teils deutlichen Nukleolen und eosinophilem Zytoplasma; keine "
                       "Drüsenlumina. Diagonal zieht ein schmaler Bindegewebsstreifen mit Kapillare und Erythrozyten."),
         lernhinweise=("Solide Abschnitte ohne Drüsenbildung sprechen für eine geringere Differenzierung (höheres Grading). "
                       "Kernvergrößerung, Pleomorphie und Nukleolen unterscheiden Tumorzellen vom normalen Kryptenepithel."),
         vielfalt="Solides Wachstum ohne Lumina – Gegenstück zum drüsigen Tumorepithel im Bestand und im folgenden Bild."),
    dict(id="TUM-FLKLLGAD", region=_REG, befund_kurz="Adenokarzinom-Druesen-Nekrose",
         titel="Adenokarzinom mit Drüsen und intraluminaler „schmutziger“ Nekrose (HE)",
         diagnose="Kolorektales Adenokarzinom (Tumorepithel, laut Datensatz-Label)",
         beschreibung=("HE-Kachel. Atypische Drüsenschläuche aus hochzylindrischen Zellen mit länglichen, hyperchromatischen, "
                       "mehrreihig übereinanderliegenden Kernen; in mehreren Lumina eosinophiles, körniges Material mit "
                       "Kerntrümmern. Zwischen den Drüsen kaum Stroma."),
         lernhinweise=("Intraluminale „dirty necrosis“ ist typisch für das kolorektale Adenokarzinom und hilft bei Metastasen "
                       "unklarer Herkunft; pseudostratifizierte, zigarrenförmige Kerne sind ein weiteres Leitmerkmal."),
         vielfalt="Drüsiges Wachstum mit intraluminaler Nekrose – klassisches Muster, ergänzt das solide Beispiel."),
    dict(id="NORM-CGYFTACC", region=_REG_NORM, befund_kurz="Normale-Kolonmukosa-Krypte-quer",
         titel="Normale Kolonmukosa – Krypte im Querschnitt (HE)", diagnose="Normale Kolonschleimhaut (laut Datensatz-Label)",
         beschreibung=("HE-Kachel. Oben links eine quer getroffene Krypte mit rosettenartig um ein kleines Lumen angeordneten "
                       "Epithelzellen mit kleinen, basal gelegenen Kernen; rechts und unten lockere Lamina propria mit "
                       "zahlreichen Lymphozyten und Plasmazellen sowie hellen Spalträumen."),
         lernhinweise=("Normale Krypten sind regelmäßig mit kleinen, basal aufgereihten Kernen; die Lamina propria enthält "
                       "physiologisch Lymphozyten und Plasmazellen. Tumordrüsen: Kernvergrößerung, Mehrreihigkeit, Polaritätsverlust."),
         vielfalt="Krypte im Querschnitt mit viel Lamina propria – andere Schnittebene als die Bestandsbilder."),
    dict(id="NORM-CMFWCWAW", region=_REG_NORM, befund_kurz="Normale-Kolonmukosa-Becherzellen",
         titel="Normale Kolonmukosa – Becherzellen mit Schleimvakuolen (HE)", diagnose="Normale Kolonschleimhaut (laut Datensatz-Label)",
         beschreibung=("HE-Kachel. Zwei angeschnittene Krypten mit zahlreichen Becherzellen, deren große, blass-bläuliche "
                       "Schleimvakuolen das Epithel prägen; die Kerne liegen klein und dunkel an der Basis. Dazwischen Lamina "
                       "propria mit dichten lymphoplasmazellulären Zellen."),
         lernhinweise=("Becherzellreichtum ist typisch für normale Kolonschleimhaut; Becherzellverlust zeigt aktive Colitis "
                       "oder Neoplasie an. DD extrazellulärer Schleim (Klasse MUC) – hier liegt der Schleim in den Zellen."),
         vielfalt="Becherzellen im Vordergrund – Brücke zur Klasse Schleim (intra- vs. extrazellulär)."),
    dict(id="STR-LNTQDVRM", region=_REG, befund_kurz="Tumorstroma-locker",
         titel="Tumorstroma – lockeres, faserreiches Bindegewebe (HE)", diagnose="Tumorassoziiertes Stroma (laut Datensatz-Label)",
         beschreibung=("HE-Kachel. Wellige eosinophile Kollagenfasern mit eingestreuten spindeligen bis ovalen, teils dunklen "
                       "Kernen (Fibroblasten/Myofibroblasten) und vielen hellen, spaltförmigen Zwischenräumen; keine Epithelverbände."),
         lernhinweise=("Desmoplastisches Stroma ist die Bindegewebsreaktion auf ein invasives Karzinom; ein hoher Stromaanteil "
                       "ist prognostisch ungünstig (Tumor-Stroma-Ratio). DD glatte Muskulatur (parallele Bündel, zigarrenförmige Kerne)."),
         vielfalt="Lockeres, spaltenreiches Stroma – im Unterschied zum dichteren Stroma im Bestand."),
    dict(id="LYM-LASAQVGA", region=_REG, befund_kurz="Lymphozyten-mit-hellen-Zellen",
         titel="Lymphozytenreiches Gewebe mit eingestreuten hellen Zellen (HE)",
         diagnose="Lymphozytäres Infiltrat bzw. lymphatisches Gewebe (laut Datensatz-Label)",
         beschreibung=("HE-Kachel. Dicht liegende kleine Lymphozyten mit runden, dunklen Kernen und kaum Zytoplasma; dazwischen "
                       "mehrere größere, blass-eosinophile Zellen mit hellen, ovalen Kernen (am ehesten Histiozyten bzw. "
                       "Retikulumzellen), besonders in Bildmitte und links."),
         lernhinweise=("Dichte Lymphozyteninfiltrate im und um den Tumor (tumorinfiltrierende Lymphozyten, Immunscore) sind "
                       "prognostisch günstig und häufig bei MSI-hohen Karzinomen. Helle Zellen dazwischen sprechen für "
                       "reaktives lymphatisches Gewebe, nicht für Tumor."),
         vielfalt="Lymphozyten mit eingestreuten hellen Zellen – weniger monoton als die Bestandskacheln."),
    dict(id="MUC-CWYWFDRV", region=_REG, befund_kurz="Schleimseen-Septen",
         titel="Extrazellulärer Schleim mit dünnen Bindegewebssepten (HE)", diagnose="Extrazellulärer Schleim (laut Datensatz-Label)",
         beschreibung=("HE-Kachel. Große, blass-bläulich bis weiße Schleimseen, durch dünne eosinophile, teils violett gesäumte "
                       "Bindegewebssepten unterteilt; in den Septen nur vereinzelte flache Kerne, keine frei schwimmenden "
                       "Tumorzellen erkennbar."),
         lernhinweise=("Muzinöse Adenokarzinome bestehen zu > 50 % aus extrazellulärem Schleim; in den Schleimseen nach "
                       "schwimmenden Tumor- bzw. Siegelringzellen suchen. Schleim ist in HE blass bläulich-grau, Fettgewebe "
                       "dagegen leer mit scharfen Zellmembranen."),
         vielfalt="Großflächige Schleimseen mit Septen – Ergänzung zu den Bestandskacheln (Schleim, Schleimvakuolen)."),
    dict(id="DEB-RPRSRIQT", region=_REG, befund_kurz="Nekrose-Kerntruemmer-basophil",
         titel="Nekrose mit Kerntrümmern und tief basophilen Ablagerungen (HE)", diagnose="Nekrose/Detritus (laut Datensatz-Label)",
         beschreibung=("HE-Kachel. Obere zwei Drittel aus eosinophilem, feinkörnigem, kernlosem nekrotischem Material mit "
                       "einzelnen Kernfragmenten und kleinen optisch leeren Lücken; unten ein scharf begrenzter, tiefblau-"
                       "violetter, schollig-zerklüfteter Bezirk mit Spalten (Kerntrümmer bzw. Verkalkung)."),
         lernhinweise=("Tumornekrosen enthalten Kernstaub (Karyorrhexis) und können dystroph verkalken (tief basophil, "
                       "splittrig, beim Schneiden ausbrechend). Ausgedehnte Nekrosen sprechen für rasches Tumorwachstum."),
         vielfalt="Nekrose mit basophilen Kerntrümmern bzw. Verkalkung – anders als die homogene Koagulationsnekrose im Bestand."),
    dict(id="MUS-QYQMHQNF", region=_REG, befund_kurz="Glatte-Muskulatur-Buendel-schraeg",
         titel="Glatte Muskulatur mit zigarrenförmigen Kernen (HE)", diagnose="Glatte Muskulatur (laut Datensatz-Label)",
         beschreibung=("HE-Kachel. Sich durchflechtende Bündel eosinophiler, spindelförmiger glatter Muskelzellen mit "
                       "länglichen, an den Enden abgerundeten („zigarrenförmigen“) Kernen; dazwischen wenig lockeres "
                       "Bindegewebe und einzelne helle Spalten."),
         lernhinweise=("Zigarrenförmige Kerne und eosinophiles, fibrilläres Zytoplasma kennzeichnen glatte Muskulatur "
                       "(Muscularis propria); deren Infiltration entspricht beim kolorektalen Karzinom pT2."),
         vielfalt="Durchflochtene Bündel im Schrägschnitt – ergänzt Längs- und Querschnitt des Bestands."),
]

VF_BESTAND = {  # Kachel-ID -> Feld „vielfalt“ der bestehenden Einträge
    "ADI-FMKCHQTS": "Typisches Fettgewebe (univakuoläre Adipozyten).",
    "ADI-AHSLVPCK": "Fettgewebe mit Kapillaren.",
    "BACK-PANANLTE": "Bildhintergrund ohne Gewebe (Negativbeispiel).",
    "BACK-NGTKYHAM": "Hintergrund mit Partikeln (Artefakt-Beispiel).",
    "DEB-KEQYIMCT": "Typischer nekrotischer Detritus.",
    "DEB-LFLCGKYY": "Koagulationsnekrose.",
    "LYM-TPYYKNLH": "Typisches dichtes Lymphozyteninfiltrat.",
    "LYM-WHWTWMDR": "Lymphozyten um ein Gefäß.",
    "MUC-DTRLDFAL": "Typischer extrazellulärer Schleim.",
    "MUC-SVGCYQNR": "Schleim mit Vakuolen.",
    "MUS-HQVFHSVE": "Glatte Muskulatur im Längsschnitt.",
    "MUS-QCRISTRL": "Glatte Muskulatur im Querschnitt.",
    "NORM-RLIRYPSD": "Normale Kolonmukosa mit Krypte.",
    "NORM-YHDWWIDE": "Typische normale Kolonmukosa.",
    "STR-EDCGAVKA": "Typisches Tumorstroma.",
    "STR-NRIGCSPV": "Tumorstroma mit Kapillaren.",
    "TUM-NPIECVST": "Typisches Adenokarzinom-Epithel.",
    "TUM-DGLMIISF": "Adenokarzinom mit Detritus.",
}
VF_BESTAND[", ".join(MONTAGE)] = "Übersichtstafel aller neun Klassen (je eine Kachel) – Ausgangspunkt für den Vergleich."


def vielfalt():
    m = kt.Manifest(KEY)
    gem = dict(GEMEINSAM, geprueft="Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen")
    for e in VF_AUSWAHL:
        oid = e["id"]
        arr = _kachel(oid)
        out = STAGE / f"NCT-CRC_{oid}_{kt.slug(e['befund_kurz'])}.png"
        Image.fromarray(arr).save(out, optimize=True)
        with Image.open(out) as chk:  # verlustfrei?
            assert np.array_equal(np.asarray(chk.convert("RGB")), arr)
        m.add(**gem, staging_datei=str(out), koerperregion=e["region"], befund_kurz=e["befund_kurz"],
              titel=e["titel"], diagnose=e["diagnose"], beschreibung=e["beschreibung"],
              lernhinweise=e["lernhinweise"], label_original=LABEL_EN[oid.split("-")[0]], original_id=oid,
              original_url=f"{ZIP_URL}#{_pfad(oid)}",
              namensnennung="Bild: Kather, Halama & Marx, NCT-CRC-HE-100K, Zenodo (2018), CC BY 4.0",
              bearbeitung="unverändert (nur Formatwandlung TIFF → PNG, verlustfrei, Pixel identisch)",
              hinweise=("Originalkachel 224 × 224 px bei 0,5 µm/px (Bildfeld ca. 112 × 112 µm), keine Skalierung. "
                        + HINWEIS_HERKUNFT + " Schnitt/Patient der Kachel im Datensatz nicht angegeben."),
              vielfalt=e["vielfalt"])
        print("ok", out.name)
    rows = m.entries()  # nur Feld „vielfalt“ der bestehenden Einträge (Reihenfolge bleibt)
    for r in rows:
        if r["original_id"] in VF_BESTAND:
            r["vielfalt"] = VF_BESTAND[r["original_id"]]
    m.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(len(rows), "Manifest-Einträge")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("schritt", choices=["kandidaten", "finalisieren", "vielfalt_kandidaten", "vielfalt"])
    a = ap.parse_args()
    {"kandidaten": kandidaten,
     # „finalisieren“ schreibt die Bestandseinträge neu (ohne „vielfalt“) – danach VIELFALT wieder anwenden
     "finalisieren": lambda: (finalisieren(), vielfalt()),
     "vielfalt_kandidaten": vielfalt_kandidaten, "vielfalt": vielfalt}[a.schritt]()
