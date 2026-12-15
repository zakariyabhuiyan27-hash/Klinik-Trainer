#!/usr/bin/env python3
"""HyperKvasir – kuratierte Endoskopie-Einzelbilder (ÖGD/Koloskopie) für Klinik Trainer.

Quelle
    HyperKvasir (Borgli et al., Sci Data 2020;7:283), offizieller OSF-Spiegel
    https://osf.io/mh9sj/ (DOI 10.17605/OSF.IO/MH9SJ). datasets.simula.no ist wegen
    defekter TLS-Kette nicht nutzbar, daher ausschließlich die OSF-API.
    Ordner: labeled-images/<upper|lower>-gi-tract/<kategorie>/<befund>/<uuid>.jpg
Lizenz
    license.txt im OSF-Projekt (https://osf.io/download/dqam3/):
    "The license for the Hyper-Kvasir dataset is Creative Commons Attribution 4.0
    International (CC BY 4.0)".

Ablauf (immer mit ``python3 -I`` starten, Downloads gelten als nicht vertrauenswürdig)
    python3 -I HyperKvasir.py kandidaten    # OSF-Listing je Klasse, Stichprobe nach raw/,
                                            # Kontaktbögen nach staging/HyperKvasir/_intern/
    python3 -I HyperKvasir.py erweitern     # mehr Kandidaten für Klassen mit vielen Datums-
                                            # einblendungen, Vorfilter + Kontaktbögen ks2_*
    python3 -I HyperKvasir.py finalisieren  # gewählte JPEGs byte-identisch nach staging/,
                                            # manifest.jsonl schreiben

Die Bildauswahl (AUSWAHL unten) wurde nach visueller Sichtung der Kontaktbögen und
jedes Einzelbilds getroffen; die Texte beschreiben, was im jeweiligen Bild zu sehen ist.
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E702

import argparse
import hashlib
import json
import random
import shutil
from pathlib import Path

KEY = "HyperKvasir"
API = "https://api.osf.io/v2/nodes/mh9sj/files/osfstorage/{fid}/"
DATENSATZ_URL = "https://osf.io/mh9sj/"
LABELS_CSV = "https://osf.io/download/67y5h/"   # image-labels.csv
LICENSE_TXT = "https://osf.io/download/dqam3/"  # license.txt

# OSF-Ordner-IDs der Befundklassen (aus der OSF-API, Ordner labeled-images)
KLASSEN = {
    # obere GI-Trakt
    "pylorus": ("upper-gi-tract/anatomical-landmarks/pylorus", "5dfb5b8ba95d73000a3a1d8e"),
    "z-line": ("upper-gi-tract/anatomical-landmarks/z-line", "5dfb5b9bfad251000a69ef75"),
    "retroflex-stomach": ("upper-gi-tract/anatomical-landmarks/retroflex-stomach", "5dfb5bc50236b8000b73e4df"),
    "barretts": ("upper-gi-tract/pathological-findings/barretts", "5dfb5a740236b8000b73e2c0"),
    "barretts-short-segment": ("upper-gi-tract/pathological-findings/barretts-short-segment", "5dfb5c03fad251000969db9d"),
    "esophagitis-a": ("upper-gi-tract/pathological-findings/esophagitis-a", "5dfb5b05fad251000a69ee79"),
    "esophagitis-b-d": ("upper-gi-tract/pathological-findings/esophagitis-b-d", "5dfb5b140236b8000a73911a"),
    # unterer GI-Trakt
    "cecum": ("lower-gi-tract/anatomical-landmarks/cecum", "5dfb5b530236b8000c746a8e"),
    "ileum": ("lower-gi-tract/anatomical-landmarks/ileum", "5dfb5b75a95d73000c3ac2fa"),
    "retroflex-rectum": ("lower-gi-tract/anatomical-landmarks/retroflex-rectum", "5dfb5bb70236b8000c746b70"),
    "hemorrhoids": ("lower-gi-tract/pathological-findings/hemorrhoids", "5dfb5b300236b8000973737c"),
    "polyps": ("lower-gi-tract/pathological-findings/polyps", "5dfb5ba6fad251000c6a3034"),
    "ulcerative-colitis-grade-0-1": ("lower-gi-tract/pathological-findings/ulcerative-colitis-grade-0-1", "5dfb5c34a95d73000b3a4d52"),
    "ulcerative-colitis-grade-1": ("lower-gi-tract/pathological-findings/ulcerative-colitis-grade-1", "5dfb5c6bfad251000b6a9b80"),
    "ulcerative-colitis-grade-1-2": ("lower-gi-tract/pathological-findings/ulcerative-colitis-grade-1-2", "5dfb5c4afad251000a69f06a"),
    "ulcerative-colitis-grade-2": ("lower-gi-tract/pathological-findings/ulcerative-colitis-grade-2", "5dfb5c740236b8000c746d21"),
    "ulcerative-colitis-grade-2-3": ("lower-gi-tract/pathological-findings/ulcerative-colitis-grade-2-3", "5dfb5c560236b8000c746cba"),
    "ulcerative-colitis-grade-3": ("lower-gi-tract/pathological-findings/ulcerative-colitis-grade-3", "5dfb5c7b0236b8000b73e5fd"),
    "dyed-lifted-polyps": ("lower-gi-tract/therapeutic-interventions/dyed-lifted-polyps", "5dfb5ad80236b8000c746995"),
    "dyed-resection-margins": ("lower-gi-tract/therapeutic-interventions/dyed-resection-margins", "5dfb5aedfad251000b6a9843"),
    "bbps-0-1": ("lower-gi-tract/quality-of-mucosal-views/bbps-0-1", "5dfb5a890236b8000c7468b9"),
    "bbps-2-3": ("lower-gi-tract/quality-of-mucosal-views/bbps-2-3", "5dfb5a9cfad251000c6a2e8d"),
    "impacted-stool": ("lower-gi-tract/quality-of-mucosal-views/impacted-stool", "5dfb5b41a95d73000939ff91"),
}
# Kandidaten je Klasse (Stichprobe aus der ersten Listing-Seite; Dateinamen sind
# Zufalls-UUIDs, die erste Seite ist damit eine Zufallsstichprobe der Klasse)
N_KANDIDATEN = {"polyps": 16, "ulcerative-colitis-grade-1": 12, "ulcerative-colitis-grade-2": 12,
                "ulcerative-colitis-grade-3": 12}
N_STANDARD = 12

RAW = kt.raw_dir(KEY)
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"


def listing(klasse: str, seiten: int = 1) -> list[dict]:
    """Die ersten ``seiten`` Listing-Seiten (je 100 Einträge) des OSF-Ordners einer Klasse,
    zwischengespeichert in raw/ (Seite 1: listing_<klasse>.json, weitere: listing_<klasse>_p<n>.json)."""
    _, fid = KLASSEN[klasse]
    items = []
    for seite in range(1, seiten + 1):
        if items and len(items) >= items[0]["total_in_class"]:
            break                       # keine weitere Seite vorhanden
        cache = RAW / (f"listing_{klasse}.json" if seite == 1 else f"listing_{klasse}_p{seite}.json")
        if cache.exists():
            items += json.loads(cache.read_text())
            continue
        d = kt.get_json(API.format(fid=fid), params={"page[size]": 100, "page": seite})
        part = [{"name": it["attributes"]["name"], "size": it["attributes"]["size"],
                 "md5": it["attributes"]["extra"]["hashes"]["md5"],
                 "download": it["links"]["download"],
                 "path": it["attributes"]["materialized_path"],
                 "total_in_class": d["links"]["meta"]["total"]}
                for it in d["data"] if it["attributes"]["kind"] == "file"]
        cache.write_text(json.dumps(part, indent=1))
        items += part
        if not d["links"].get("next"):
            break
    return items


def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def kandidaten():
    kt.download(LABELS_CSV, RAW / "image-labels.csv")
    kt.download(LICENSE_TXT, RAW / "license.txt")
    for klasse in KLASSEN:
        items = listing(klasse)
        rnd = random.Random(f"kt-{klasse}")
        wahl = rnd.sample(items, min(N_KANDIDATEN.get(klasse, N_STANDARD), len(items)))
        paths = []
        for it in wahl:
            dest = RAW / klasse / it["name"]
            kt.download(it["download"], dest)
            if md5(dest) != it["md5"]:
                dest.unlink()
                raise RuntimeError(f"MD5 stimmt nicht: {it['name']}")
            paths.append(dest)
        labels = [f"{i}: {p.name[:13]}" for i, p in enumerate(paths)]
        kt.contact_sheet(paths, INTERN / f"ks_{klasse}.jpg", cols=4, cell=400, labels=labels)
        print(klasse, len(paths), "Kandidaten; Klasse gesamt:", items[0]["total_in_class"], flush=True)


# --------------------------------------------------------------------------- Overlay-Text
# Viele Koloskopie-Bilder enthalten eingeblendete Untersuchungsdaten (Datum, Uhrzeit, leere
# Felder ID/Name/Sex/Age/D.O.B.). Solche Bilder werden NICHT verwendet (Persönlichkeitsrechte).
# Vorfilter: Zahl der Bildzeilen im linken Bilddrittel mit vielen scharfen Hell-Dunkel-Sprüngen
# (Schriftstriche). Endgültig entscheidet die Sichtprüfung jedes gewählten Bilds.
def text_zeilen(path: Path, x1=0.30, y0=0.08, y1=0.70, thr=45, min_edges=10) -> int:
    import numpy as np
    from PIL import Image
    im = Image.open(path).convert("RGB")
    w, h = im.size
    im = im.resize((640, max(1, round(h * 640.0 / w))), Image.BILINEAR)
    a = np.asarray(im).astype(float)
    H, W, _ = a.shape
    L = a.mean(2)[int(H * y0): int(H * y1), : int(W * x1)]
    gx = np.abs(np.diff(L, axis=1))
    e = (gx > thr) & (np.maximum(L[:, 1:], L[:, :-1]) > 140)
    return int(((e.sum(1)) >= min_edges).sum())


# Klassen, in denen die erste Stichprobe (fast) nur Bilder mit eingeblendetem Datum enthielt:
# weitere Kandidaten laden (Anzahl; kleine Klassen vollständig) und nur textfreie sichten.
ERWEITERN = {"polyps": 48, "cecum": 36, "retroflex-rectum": 36, "dyed-lifted-polyps": 48,
             "dyed-resection-margins": 48, "ulcerative-colitis-grade-1": 48,
             "ulcerative-colitis-grade-0-1": 35, "ulcerative-colitis-grade-1-2": 11,
             "ulcerative-colitis-grade-2-3": 28, "ulcerative-colitis-grade-2": 24,
             "ulcerative-colitis-grade-3": 24}


def erweitern():
    import time
    for klasse, n in ERWEITERN.items():
        _, fid = KLASSEN[klasse]
        seiten = 1 + n // 25          # genug Namen für eine Zufallsauswahl
        items = listing(klasse, seiten)
        vorhanden = {p.name for p in (RAW / klasse).glob("*.jpg")}
        ziel = min(items[0]["total_in_class"], N_KANDIDATEN.get(klasse, N_STANDARD) + n)
        rest = [it for it in items if it["name"] not in vorhanden]
        # idempotent: nur nachladen, solange das Ziel (Erstauswahl + n) nicht erreicht ist
        wahl = random.Random(f"kt2-{klasse}").sample(rest, max(0, min(ziel - len(vorhanden), len(rest))))
        for it in wahl:
            dest = RAW / klasse / it["name"]
            kt.download(it["download"], dest)
            if md5(dest) != it["md5"]:
                dest.unlink()
                raise RuntimeError(f"MD5 stimmt nicht: {it['name']}")
            time.sleep(0.2)
        sauber = []
        for p in sorted((RAW / klasse).glob("*.jpg")):
            if text_zeilen(p) <= 2:
                sauber.append(p)
        if sauber:
            kt.contact_sheet(sauber[:24], INTERN / f"ks2_{klasse}.jpg", cols=6, cell=300,
                             labels=[f"{i}: {p.name[:13]}" for i, p in enumerate(sauber[:24])])
        print(klasse, "geladen:", len(list((RAW / klasse).glob('*.jpg'))), "textfrei:", len(sauber), flush=True)


# --------------------------------------------------------------------------- Auswahl
# Ausgeschlossen nach Sichtung: hemorrhoids (alle Kandidaten mit eingeblendetem Datum),
# dyed-lifted-polyps (kein Kandidat ohne Datum/Uhrzeit), Zwischengrade der Colitis
# (0-1, 1-2, 2-3; didaktisch nicht eindeutig) sowie jedes Einzelbild mit Datum, ID oder Namen.
OGD = "Ösophagogastroduodenoskopie (ÖGD), Weißlicht-Endoskopie, Standbild"
KOLO = "Koloskopie, Weißlicht-Endoskopie, Standbild"
MODALITAET = {
    "retroflex-stomach": "Ösophagogastroduodenoskopie (ÖGD), Weißlicht-Endoskopie in Inversion (Retroflexion), Standbild",
    "ileum": "Ileokoloskopie (Intubation des terminalen Ileums), Weißlicht-Endoskopie, Standbild",
    "retroflex-rectum": "Koloskopie, Weißlicht-Endoskopie in Inversion (Retroflexion) im Rektum, Standbild",
    "dyed-resection-margins": ("Koloskopie, Weißlicht-Endoskopie nach Submukosa-Unterspritzung mit "
                               "Indigokarmin-haltiger Lösung und Schlingenresektion, Standbild"),
}
REGION = {
    "pylorus": "Magen (Antrum/Pylorus)",
    "z-line": "Distaler Ösophagus/ösophagogastraler Übergang",
    "retroflex-stomach": "Magen (Kardia/Fundus, Inversion)",
    "barretts": "Distaler Ösophagus/ösophagogastraler Übergang",
    "barretts-short-segment": "Distaler Ösophagus/ösophagogastraler Übergang",
    "esophagitis-a": "Distaler Ösophagus/ösophagogastraler Übergang",
    "esophagitis-b-d": "Distaler Ösophagus/ösophagogastraler Übergang",
    "cecum": "Zäkum",
    "ileum": "Terminales Ileum",
    "retroflex-rectum": "Rektum (distal, anorektaler Übergang in Inversion)",
}
REGION_KOLON = "Kolon (Segment im Datensatz nicht angegeben)"
OBEN = {"pylorus", "z-line", "retroflex-stomach", "barretts", "barretts-short-segment",
        "esophagitis-a", "esophagitis-b-d"}

SCOPEGUIDE = ("grünes Bild-im-Bild-Feld unten links = Positionsanzeige des Endoskops "
              "(Olympus ScopeGuide, elektromagnetische Darstellung der Endoskopschlinge im Abdomen)")
SCOPEGUIDE_2 = ("zweigeteiltes grünes Bild-im-Bild-Feld unten links = Positionsanzeige des Endoskops "
                "(Olympus ScopeGuide, zwei Projektionen der Endoskopschlinge)")
STATUS = ("Statusangaben des Aufzeichnungssystems oben links (Bitrate „Mbit/s“, „Drop“, „Buf“), "
          "kein Datum, keine Patientendaten")

# Satz zu den Einblendungen, der an die Bildbeschreibung angehängt wird (Einträge ohne
# eigenes "satz"-Feld; bei einblendungen="keine" wird nichts angehängt)
SATZ = {
    SCOPEGUIDE: "Unten links das grüne Bild-im-Bild-Feld der Endoskop-Positionsanzeige (ScopeGuide).",
    SCOPEGUIDE_2: ("Unten links das zweigeteilte grüne Bild-im-Bild-Feld der "
                   "Endoskop-Positionsanzeige (ScopeGuide)."),
}

AUSWAHL: list[dict] = [
    # ------------------------------------------------------------------ oberer GI-Trakt
    dict(klasse="pylorus", id="0dd3b95b", befund_kurz="Pylorus-normal",
         titel="Pylorus, Normalbefund (ÖGD)",
         diagnose="Normalbefund – Pylorus (anatomischer Orientierungspunkt)",
         beschreibung=(
             "Weißlichtbild aus der Ösophagogastroduodenoskopie mit Blick durch das Magenantrum auf den Pylorus. "
             "Rechts oberhalb der Bildmitte liegt die kleine, unregelmäßig rundliche, fast geschlossene "
             "Pylorusöffnung, umgeben von konzentrischen Konturen der Antrumwand. Die Schleimhaut ist blassrosa, "
             "glatt und glänzend, mit feinem durchscheinendem Gefäßnetz (v. a. links). Keine Erosionen, Ulzera, "
             "Narben oder Raumforderungen. Rundes Bildfeld mit schwarzen Ecken."),
         lernhinweise=(
             "Der Pylorus (Übergang Magen – Bulbus duodeni) ist ein Pflicht-Orientierungspunkt der ÖGD und wird "
             "zur Dokumentation einer vollständigen Untersuchung fotografiert. Auf Ulzera im Pyloruskanal, "
             "narbige Deformierung und Magenausgangsstenose achten."),
         einblendungen="keine"),
    dict(klasse="pylorus", id="1e8fd434", befund_kurz="Pylorus-geoeffnet",
         titel="Pylorus, geöffnet (ÖGD)",
         diagnose="Normalbefund – Pylorus (anatomischer Orientierungspunkt)",
         beschreibung=(
             "ÖGD-Weißlichtbild mit frontalem Blick auf den geöffneten Pylorus. Links oberhalb der Bildmitte liegt "
             "die ovale, glatt begrenzte Öffnung, durch die das dunklere Lumen des Bulbus duodeni zu sehen ist. "
             "Die umgebende Antrumschleimhaut ist kräftig rosa-rötlich, fein gekörnt und glänzend, ohne Erosionen "
             "oder Ulzera. Achteckiges Bildfeld (gerätetypische Maske)."),
         lernhinweise=(
             "Der Pylorus öffnet und schließt sich peristaltisch – Weite und Form wechseln daher von Bild zu Bild. "
             "Eine gleichmäßige Rötung ohne Schleimhautdefekte ist meist unspezifisch; pathologisch wären "
             "Ulzera, Narben oder eine fixierte Enge."),
         einblendungen="keine"),
    dict(klasse="z-line", id="4c27b84d", befund_kurz="Z-Linie-normal",
         titel="Normale Z-Linie am ösophagogastralen Übergang",
         diagnose="Normalbefund – Z-Linie (Plattenepithel-Zylinderepithel-Grenze)",
         beschreibung=(
             "ÖGD-Weißlichtbild des distalen Ösophagus mit Blick nach distal auf den ösophagogastralen Übergang. "
             "Das blassrosa Plattenepithel zeigt feine Längsstreifen und Falten, die sternförmig auf das "
             "schlitzförmig geschlossene Lumen rechts der Bildmitte zulaufen. Am Lumen grenzen kleine, "
             "orange-lachsfarbene Zylinderepithel-Areale mit leicht gezacktem Rand an das Plattenepithel – die "
             "Z-Linie; längere zungenförmige Ausläufer fehlen. Keine Erosionen oder Ulzera. Links große helle "
             "Lichtreflexe."),
         lernhinweise=(
             "Die normale Z-Linie liegt auf Höhe des gastroösophagealen Übergangs (oberes Ende der Magenfalten). "
             "Zungenförmige oder zirkuläre Ausläufer roten Zylinderepithels ≥ 1 cm nach proximal sprechen für einen "
             "Barrett-Ösophagus, Schleimhautdefekte an der Z-Linie für eine Refluxösophagitis – die Abgrenzung "
             "ist auch für Erfahrene schwierig."),
         einblendungen="keine"),
    dict(klasse="retroflex-stomach", id="4d71623c", befund_kurz="Magen-Inversion-Kardia-Fundus",
         titel="Magen in Inversion: Kardia und Fundus",
         diagnose="Normalbefund – Kardia/Fundus in Inversion (anatomischer Orientierungspunkt)",
         beschreibung=(
             "ÖGD-Bild in Inversion (Retroflexion): Das Endoskop ist im Magen um etwa 180° abgewinkelt und blickt "
             "zurück auf Kardia und Fundus. Der schwarze Endoskopschaft mit weißer Ringmarkierung zieht vom oberen "
             "Bildrand zur Bildmitte und tritt dort durch die Kardia; rechts daneben ein schmaler dunkler Spalt "
             "zwischen Schaft und Kardiaschleimhaut. Ringsum rötlich-orange Magenschleimhaut mit kräftigen Falten, "
             "links eine quer verlaufende Falte. Rechts unterhalb der Bildmitte ein Streifen gelblicher Flüssigkeit "
             "(galliger Magensaft). Keine Raumforderung, kein Ulkus."),
         lernhinweise=(
             "Die Inversion ist nötig, um Kardia und Fundus vollständig zu beurteilen – Kardiakarzinome, "
             "Fundusvarizen und Hiatushernien werden sonst leicht übersehen. Wie eng die Kardia den Schaft "
             "umschließt, wird nach Hill (Grad I–IV) beurteilt; ein weit klaffender Hiatus spricht für eine "
             "axiale Hiatushernie."),
         einblendungen="keine"),
    dict(klasse="barretts", id="1aab090c", befund_kurz="Barrett-Oesophagus-Long-Segment",
         titel="Barrett-Ösophagus (Long Segment)",
         diagnose="Barrett-Ösophagus, langes Segment (≥ 3 cm) laut Datensatz",
         beschreibung=(
             "ÖGD-Weißlichtbild des distalen Ösophagus mit Blick nach distal auf den ösophagogastralen Übergang "
             "(Lumen in der Bildmitte). Das Lumen ist zirkulär von lachsfarbener bis rotbrauner, glatter "
             "Zylinderepithel-Schleimhaut umgeben, die sich deutlich vom blassrosa Plattenepithel abhebt. Die "
             "Grenze ist scharf, aber unregelmäßig, mit zungenförmigen Ausläufern nach proximal (v. a. links unten "
             "und rechts oben). Im Barrett-Areal keine erkennbare Erhabenheit, Einsenkung oder Ulzeration. Am "
             "linken Bildrand ein unscharfer dunkler Schatten, unten kleine Luftbläschen."),
         lernhinweise=(
             "Barrett-Ösophagus = Ersatz des Plattenepithels durch Zylinderepithel (histologisch intestinale "
             "Metaplasie) ≥ 1 cm oberhalb des gastroösophagealen Übergangs; Präkanzerose des Adenokarzinoms. "
             "Dokumentation nach Prag-Klassifikation (C = zirkuläre, M = maximale Ausdehnung in cm) und "
             "Quadrantenbiopsien nach Seattle-Protokoll plus gezielte Biopsien aus Unregelmäßigkeiten."),
         einblendungen="keine"),
    dict(klasse="barretts-short-segment", id="70921113", befund_kurz="Barrett-Oesophagus-Short-Segment",
         titel="Barrett-Ösophagus (Short Segment)",
         diagnose="Barrett-Ösophagus, kurzes Segment (< 3 cm) laut Datensatz",
         beschreibung=(
             "ÖGD-Weißlichtbild des ösophagogastralen Übergangs. Vom Lumen in der Bildmitte ziehen lachsfarbene "
             "Zylinderepithel-Areale in das blasse Plattenepithel: eine deutliche, längliche Zunge nach rechts unten "
             "und unregelmäßige, fleckige Ausläufer nach links. Die Z-Linie ist dadurch unregelmäßig nach proximal "
             "verschoben. Keine Erosionen oder Ulzera, keine erhabenen Läsionen. Am rechten Bildrand ein heller "
             "Lichtreflex."),
         lernhinweise=(
             "Short Segment = Barrett-Ausdehnung < 3 cm (Long Segment ≥ 3 cm). Die Abgrenzung zu einer "
             "unregelmäßigen, aber normalen Z-Linie ist schwierig; entscheidend sind die Lage relativ zum oberen "
             "Ende der Magenfalten und der histologische Nachweis intestinaler Metaplasie."),
         einblendungen="keine"),
    dict(klasse="esophagitis-a", id="2fa490c9", befund_kurz="Refluxoesophagitis-LA-A",
         titel="Refluxösophagitis Los Angeles A",
         diagnose="Refluxösophagitis, Los-Angeles-Grad A laut Datensatz",
         beschreibung=(
             "ÖGD-Weißlichtbild des distalen Ösophagus mit Blick auf den ösophagogastralen Übergang; das Lumen ist "
             "rechts der Bildmitte schlitzförmig geschlossen und von orangeroter Zylinderepithel-Schleimhaut "
             "umgeben. Vom Lumen nach rechts verläuft auf einem Faltenkamm ein schmaler, streifenförmiger roter "
             "Schleimhautdefekt (Erosion), der nicht auf benachbarte Falten übergreift. Die übrige "
             "Plattenepithelschleimhaut ist blassrosa mit feiner Längsstreifung. Keine Ulzera; rechts oben etwas "
             "Schaum."),
         lernhinweise=(
             "LA-Klassifikation: A = Defekte ≤ 5 mm, nicht über Faltenkämme konfluierend; B = > 5 mm, nicht "
             "konfluierend; C = konfluierend zwischen ≥ 2 Faltenkämmen, < 75 % der Zirkumferenz; D = ≥ 75 %. "
             "Grad A ist schwer von einer unruhigen normalen Z-Linie zu unterscheiden (hohe Beobachtervariabilität)."),
         einblendungen="keine"),
    dict(klasse="esophagitis-b-d", id="0a4b57d8", befund_kurz="Refluxoesophagitis-LA-B-D",
         titel="Refluxösophagitis Los Angeles B–D",
         diagnose="Refluxösophagitis, Los-Angeles-Grad B–D (Sammelklasse des Datensatzes)",
         beschreibung=(
             "ÖGD-Weißlichtbild des distalen Ösophagus mit Blick auf den ösophagogastralen Übergang; das Lumen liegt "
             "offen in der Bildmitte. Rund um das Lumen mehrere rote, unregelmäßig landkartenartig begrenzte "
             "Schleimhautdefekte, die von der Z-Linie nach proximal reichen und teils miteinander konfluieren; der "
             "größte liegt rechts oberhalb des Lumens. Am oberen Lumenrand weißlicher Belag. Dazwischen und "
             "peripher blasses, weißlich-rosa Plattenepithel."),
         lernhinweise=(
             "Der Datensatz fasst LA B–D in einer Klasse zusammen. Zur Graduierung Länge der Defekte (> 5 mm = B), "
             "Konfluenz zwischen Faltenkämmen (C) und befallenen Anteil der Zirkumferenz (≥ 75 % = D) beurteilen; "
             "nach Abheilung einer schweren Ösophagitis Kontroll-ÖGD (Barrett-Ausschluss)."),
         einblendungen="keine"),
    # ------------------------------------------------------------------ unterer GI-Trakt
    dict(klasse="cecum", id="1bcaff5f", befund_kurz="Zaekum-normal",
         titel="Zäkum, Normalbefund (Koloskopie)",
         diagnose="Normalbefund – Zäkum (anatomischer Orientierungspunkt)",
         beschreibung=(
             "Koloskopisches Weißlichtbild aus dem Zäkum. Die orange-rosa Schleimhaut ist glatt und zeigt ein "
             "kräftig gezeichnetes, verzweigtes submuköses Gefäßnetz. In der Bildmitte eine kleine, kreisrunde, "
             "ringförmig begrenzte Struktur, am ehesten dem Appendixostium entsprechend; links oben eine rundliche "
             "Schleimhautvorwölbung, die Falten verlaufen bogenförmig. Keine Polypen, Entzündungszeichen oder "
             "Stuhlreste."),
         lernhinweise=(
             "Das Zäkum gilt als erreicht, wenn Appendixostium und Ileozäkalklappe dargestellt sind; die "
             "Fotodokumentation ist ein Qualitätsmerkmal der Koloskopie (Zäkumintubationsrate). Die "
             "ScopeGuide-Anzeige zeigt den Verlauf des Endoskops im Abdomen und hilft, Schlingen zu erkennen."),
         einblendungen=SCOPEGUIDE),
    dict(klasse="ileum", id="fc90b6b1", befund_kurz="Terminales-Ileum-normal",
         titel="Terminales Ileum mit Zottenrelief",
         diagnose="Normalbefund – terminales Ileum (anatomischer Orientierungspunkt)",
         beschreibung=(
             "Koloskopisches Weißlichtbild nach Intubation des terminalen Ileums. Die Schleimhaut wirkt "
             "samtartig-körnig durch zahlreiche dicht stehende, feine Darmzotten (Villi) und hat einen "
             "orange-rötlichen Farbton. Das Lumen liegt rechts unten. Keine Ulzera, Aphthen oder Stenosen; am "
             "linken Bildrand helle Lichtreflexe."),
         lernhinweise=(
             "Das Zottenrelief unterscheidet Dünndarm- von Dickdarmschleimhaut (Kolon: glatt mit Gefäßzeichnung). "
             "Die Ileumintubation belegt eine vollständige Koloskopie und ist z. B. bei Verdacht auf Morbus Crohn "
             "(Aphthen, Ulzera im terminalen Ileum) diagnostisch wichtig."),
         einblendungen=SCOPEGUIDE),
    dict(klasse="retroflex-rectum", id="1d36dca4", befund_kurz="Rektum-Inversion",
         titel="Rektum in Inversion (Retroflexion)",
         diagnose="Normalbefund – Rektum in Inversion (anatomischer Orientierungspunkt)",
         beschreibung=(
             "Koloskopisches Bild in Inversion im Rektum: Das Endoskop ist um etwa 180° abgewinkelt und blickt "
             "zurück auf den anorektalen Übergang. Oben links der schwarze Endoskopschaft, der durch den Analkanal "
             "eintritt. Ringsum rötlich-rosa Rektumschleimhaut mit feinem Gefäßnetz, unten kameranah überstrahlt. "
             "Links neben dem Schaft und am oberen Bildrand je ein kleines, rundliches, weißlich-glasiges Knötchen, "
             "das im Datensatz nicht weiter klassifiziert ist."),
         lernhinweise=(
             "Das distale Rektum ist ein „toter Winkel“ der Koloskopie; erst die Inversion zeigt den anorektalen "
             "Übergang mit der Linea dentata vollständig. Hier liegen typischerweise innere Hämorrhoiden, "
             "hypertrophe Analpapillen sowie distale Rektumpolypen oder -karzinome."),
         einblendungen=SCOPEGUIDE_2),
    dict(klasse="polyps", id="2dadc75e", befund_kurz="Kolonpolyp-breitbasig-Paris-0-Is",
         titel="Kolonpolyp ohne sichtbaren Stiel (Paris 0-Is)",
         diagnose=("Kolonpolyp, vorgewölbt ohne erkennbaren Stiel (am ehesten Paris 0-Is) – Histologie im "
                   "Datensatz nicht angegeben"),
         beschreibung=(
             "Koloskopisches Weißlichtbild eines rundlich-ovalen, glatt begrenzten Polypen, der in der Bildmitte "
             "vor dem dunklen Lumen ins Bild ragt; ein Stiel ist nicht erkennbar. Die Oberfläche ist etwas röter "
             "als die Umgebung und zeigt ein dichtes, regelmäßiges, gewundenes bis verzweigtes Grubenmuster (Pit "
             "Pattern). Keine Einsenkung, keine Ulzeration. Die umgebende Schleimhaut ist blassrosa mit feinem, "
             "wabenartigem Oberflächenmuster."),
         lernhinweise=(
             "Paris-Klassifikation: 0-Ip gestielt, 0-Isp semigestielt, 0-Is breitbasig, 0-IIa/b/c flach "
             "erhaben/eben/eingesenkt, 0-III exkaviert. Ein regelmäßiges, tubulär-verzweigtes Oberflächenmuster "
             "passt eher zu einem Adenom (vgl. Kudo- bzw. NICE-Klassifikation); gesichert wird die Histologie erst "
             "nach Resektion."),
         einblendungen="leere Feldbezeichnungen „AGE“ und „SEX“ oben rechts (ohne Werte), keine Patientendaten",
         satz="Oben rechts die leeren Feldbezeichnungen „AGE“ und „SEX“ der Bilddokumentation (ohne Werte)."),
    dict(klasse="polyps", id="1eb6a959", befund_kurz="Kolonpolyp-gestielt-Paris-0-Ip",
         titel="Gestielter Kolonpolyp (Paris 0-Ip)",
         diagnose="Kolonpolyp, gestielt (Paris 0-Ip) – Histologie im Datensatz nicht angegeben",
         beschreibung=(
             "Koloskopisches Weißlichtbild eines gestielten Polypen: Der gelappte, rosa Polypenkopf mit "
             "dunkelroter, hämorrhagisch wirkender Spitze sitzt auf einem schmalen Stiel, der nach unten zur "
             "Darmwand zieht. Von rechts unten reicht ein weißer Katheter (Polypektomieschlinge) an den "
             "Stielansatz heran. Die umgebende Kolonschleimhaut zeigt ein deutliches Gefäßnetz, vereinzelt kleine "
             "gelbliche Stuhlpartikel."),
         lernhinweise=(
             "Gestielte Polypen werden mit der Schlinge am Stiel abgetragen; bei dickem Stiel ist eine "
             "Blutungsprophylaxe (z. B. Clip oder Endoloop) sinnvoll. Die Rötung der Polypenspitze ist "
             "unspezifisch – die Dignität klärt die Histologie."),
         einblendungen="schwarz abgedecktes Rechteck unten links",
         satz="Unten links ein schwarz abgedecktes Rechteck."),
    dict(klasse="ulcerative-colitis-grade-1", id="f127911d", befund_kurz="Colitis-ulcerosa-Mayo-1",
         titel="Colitis ulcerosa, Mayo 1",
         diagnose="Colitis ulcerosa, leichte endoskopische Aktivität (Mayo 1 laut Datensatz)",
         beschreibung=(
             "Koloskopisches Weißlichtbild mit diffus geröteter (erythematöser), fein granulärer Kolonschleimhaut "
             "mit feiner roter Tüpfelung. Ein submuköses Gefäßmuster ist nicht abgrenzbar. Oben in der Bildmitte "
             "ein kleiner dunkelroter Fleck, rechts eine Falte. Keine Ulzerationen, keine Spontanblutung."),
         lernhinweise=(
             "Endoskopischer Mayo-Score: 0 normal/inaktiv; 1 Erythem, verminderte Gefäßzeichnung, leichte "
             "Vulnerabilität; 2 deutliches Erythem, aufgehobene Gefäßzeichnung, Vulnerabilität, Erosionen; "
             "3 Spontanblutung, Ulzerationen. Die Abgrenzung von Mayo 1 und 2 ist im Einzelbild schwierig "
             "(hohe Beobachtervariabilität)."),
         einblendungen=SCOPEGUIDE_2),
    dict(klasse="ulcerative-colitis-grade-2", id="8cce8d25", befund_kurz="Colitis-ulcerosa-Mayo-2",
         titel="Colitis ulcerosa, Mayo 2",
         diagnose="Colitis ulcerosa, mäßige endoskopische Aktivität (Mayo 2 laut Datensatz)",
         beschreibung=(
             "Koloskopisches Weißlichtbild mit kräftig geröteter, granulärer, ödematöser Schleimhaut. Besonders im "
             "oberen Bildteil zahlreiche punktförmige dunkelrote Einblutungen (Petechien) als Zeichen der "
             "Vulnerabilität, vereinzelt kleine gelbliche Beläge. Eine Gefäßzeichnung ist nicht erkennbar. Das Lumen "
             "liegt links oben, darin ein feiner fadenförmiger Schatten; am linken Bildrand eine überstrahlte, "
             "kameranahe Falte. Keine großen Ulzerationen."),
         lernhinweise=(
             "Mayo 2 = deutliches Erythem, aufgehobene Gefäßzeichnung, Vulnerabilität (Kontaktblutung) und "
             "Erosionen; Abgrenzung zu Mayo 3 über Spontanblutung und Ulzerationen. Wegen hoher "
             "Beobachtervariabilität enthält der Datensatz zusätzlich Zwischenklassen (1–2, 2–3)."),
         einblendungen=SCOPEGUIDE),
    dict(klasse="ulcerative-colitis-grade-3", id="b3e59148", befund_kurz="Colitis-ulcerosa-Mayo-3",
         titel="Colitis ulcerosa, Mayo 3",
         diagnose="Colitis ulcerosa, schwere endoskopische Aktivität (Mayo 3 laut Datensatz)",
         beschreibung=(
             "Koloskopisches Weißlichtbild mit ausgedehnten, unregelmäßig begrenzten, teils streifenförmigen "
             "Ulzerationen, die mit weißlich-gelbem Fibrin belegt sind. Die verbliebene Schleimhaut dazwischen ist "
             "ödematös und kräftig gerötet, eine Gefäßzeichnung fehlt. Das dunkle Lumen liegt im unteren Bildteil; "
             "im Bild einzelne Luftbläschen und Lichtreflexe."),
         lernhinweise=(
             "Mayo 3 = Spontanblutung und Ulzerationen. Bei schwerem Schub an toxisches Megakolon und "
             "CMV-Superinfektion denken; die Endoskopie erfolgt dann zurückhaltend (oft nur Sigmoidoskopie)."),
         einblendungen=SCOPEGUIDE_2),
    dict(klasse="ulcerative-colitis-grade-3", id="5e47f553", befund_kurz="Colitis-ulcerosa-Mayo-3",
         titel="Colitis ulcerosa, Mayo 3 (zweites Beispiel)",
         diagnose="Colitis ulcerosa, schwere endoskopische Aktivität (Mayo 3 laut Datensatz)",
         beschreibung=(
             "Koloskopisches Weißlichtbild mit Blick in das tunnelartige Lumen oberhalb der Bildmitte. Die "
             "Schleimhaut ist hochrot, ödematös und durch ein feines Netz weißlicher Linien in kleine, polygonale "
             "rote Felder gegliedert; eine Gefäßzeichnung fehlt. Um das Lumen und im unteren Bildteil "
             "großflächige, unregelmäßige Ulzerationen mit weißlich-gelbem Fibrinbelag. Rechts oben eine "
             "überstrahlte, kameranahe Falte."),
         lernhinweise=(
             "Mayo 3 = Spontanblutung und Ulzerationen. Zur vollständigen Befundung gehört die Ausdehnung "
             "(Proktitis, Linksseitenkolitis, Pankolitis), also bis wohin die Entzündung kontinuierlich vom Rektum "
             "nach proximal reicht."),
         einblendungen=SCOPEGUIDE),
    dict(klasse="dyed-resection-margins", id="3c368295", befund_kurz="Resektionsstelle-Indigokarmin",
         titel="Resektionsstelle nach Polypektomie mit Unterspritzung",
         diagnose="Resektionsstelle nach Schlingenresektion eines unterspritzten Polypen (Indigokarmin-Lösung)",
         beschreibung=(
             "Koloskopisches Weißlichtbild nach Schlingenresektion eines zuvor unterspritzten Polypen. Ein großes "
             "Areal ist durch die submukös injizierte, Indigokarmin-haltige Lösung blau angefärbt und angehoben "
             "(Submukosapolster); dunkelblaue Linien ziehen strahlenförmig durch das Polster. In der Bildmitte die "
             "Resektionsstelle mit dunkelbraun-schwarzem Koagel bzw. Hämatin, kleinen weißlichen Gewebsfetzen und "
             "punktförmigen Blutungen. Am oberen und unteren Bildrand nicht angefärbte Kolonschleimhaut mit "
             "Gefäßnetz, oben links ein kleiner dunkelroter Blutfleck."),
         lernhinweise=(
             "Die Blaufärbung grenzt die Submukosa gegen den Mukosarand ab: Die Resektionsränder werden auf "
             "verbliebenes Polypengewebe (Residuum) inspiziert, der Defektgrund auf eine Verletzung der "
             "Muskularis und auf Blutung. Bei Restgewebe Nachresektion, bei Blutung oder großem Defekt Clips."),
         einblendungen=SCOPEGUIDE_2),
    dict(klasse="bbps-0-1", id="0a5fd623", befund_kurz="Darmvorbereitung-unzureichend-BBPS-0-1",
         titel="Unzureichende Darmvorbereitung (BBPS 0–1)",
         diagnose="Unzureichende Darmreinigung, Boston Bowel Preparation Scale 0–1",
         beschreibung=(
             "Koloskopisches Weißlichtbild eines unzureichend vorbereiteten Kolonabschnitts. Das Lumen ist "
             "weitgehend von breiigem bis geformtem, gelbbraunem Stuhl verlegt; nur in einem schmalen Streifen in "
             "der Bildmitte ist rosa Schleimhaut mit Gefäßen zu sehen. Rechts unten ein kameranaher, überstrahlter "
             "Stuhlbrocken. Eine Beurteilung der Schleimhaut ist so nicht möglich."),
         lernhinweise=(
             "BBPS je Kolonsegment (rechts, Transversum, links) 0–3: 0 = Schleimhaut wegen festen Stuhls nicht "
             "sichtbar, 1 = nur Teile sichtbar, 2 = geringe Reste, Schleimhaut gut beurteilbar, 3 = vollständig "
             "sauber. Ausreichend ist ≥ 2 in jedem Segment; sonst Wiederholung mit verbesserter Vorbereitung, "
             "da Adenome übersehen werden."),
         einblendungen=STATUS + "; " + SCOPEGUIDE + "; Magnet-Symbol am rechten Bildrand",
         satz=("Eingeblendet sind oben links Statusangaben der Videoaufzeichnung, unten links das grüne Feld der "
              "Endoskop-Positionsanzeige (ScopeGuide) und rechts ein Magnet-Symbol.")),
    dict(klasse="bbps-2-3", id="2cb4d84f", befund_kurz="Darmvorbereitung-gut-BBPS-2-3",
         titel="Gute Darmvorbereitung (BBPS 2–3)",
         diagnose="Ausreichende Darmreinigung, Boston Bowel Preparation Scale 2–3",
         beschreibung=(
             "Koloskopisches Weißlichtbild mit Blick in ein sauberes, gut entfaltetes Kolonlumen mit regelmäßigen, "
             "zirkulären Falten. Die rosa Schleimhaut ist glatt und vollständig einsehbar, ohne Stuhlreste oder "
             "trübe Flüssigkeit; die Gefäßzeichnung ist zart. Kein pathologischer Befund."),
         lernhinweise=(
             "Eine ausreichende Darmreinigung (BBPS ≥ 2 in jedem Segment) ist Voraussetzung für eine "
             "verlässliche Adenomdetektion; der BBPS wird nach dem Spülen und Absaugen vergeben."),
         einblendungen=(STATUS + "; schwach eingeblendete Laufzeit „00:04:01“ links; " + SCOPEGUIDE
                        + "; Magnet-Symbol am rechten Bildrand"),
         satz=("Eingeblendet sind oben links Statusangaben der Videoaufzeichnung, links schwach eine "
               "Laufzeitanzeige, unten links das grüne Feld der Endoskop-Positionsanzeige (ScopeGuide) und "
               "rechts ein Magnet-Symbol.")),
    dict(klasse="impacted-stool", id="77d77953", befund_kurz="Festsitzender-Stuhl",
         titel="Festsitzende Stuhlreste im Kolon",
         diagnose="Festsitzender Stuhl (impacted stool), laut Datensatz in Divertikeln",
         beschreibung=(
             "Koloskopisches Weißlichtbild mit Blick in das Lumen rechts der Bildmitte. An der oberen Darmwand "
             "haften auf einer Falte drei gelbbraune Stuhlbrocken; oberhalb davon eine kleine, runde, dunkle "
             "Öffnung, am ehesten ein Divertikel. Ein weiterer dunkler Punkt am unteren Bildrand, rechts "
             "vereinzelte kleine gelbliche Stuhlpartikel. Die übrige Schleimhaut ist rosa und glatt."),
         lernhinweise=(
             "Laut Datensatzdefinition steckt der Stuhl bei dieser Klasse in Divertikeln fest (Divertikulose, meist "
             "im Sigma, häufig ab ca. 50 Jahren). Solche Reste lassen sich oft nicht wegspülen, verdecken "
             "Schleimhaut und können Polypen verbergen; Divertikelöffnungen nicht mit Polypen oder Ulzera "
             "verwechseln."),
         einblendungen=STATUS + "; " + SCOPEGUIDE + "; Magnet-Symbol am rechten Bildrand",
         satz=("Eingeblendet sind oben links Statusangaben der Videoaufzeichnung, unten links das grüne Feld der "
              "Endoskop-Positionsanzeige (ScopeGuide) und rechts ein Magnet-Symbol.")),
]

ZITATION = ("Borgli H, Thambawita V, Smedsrud PH, Hicks S, Jha D, Eskeland SL, Randel KR, Pogorelov K, Lux M, "
            "Nguyen DTD, Johansen D, Griwodz C, Stensland HK, Garcia-Ceja E, Schmidt PT, Hammer HL, Riegler MA, "
            "Halvorsen P, de Lange T. HyperKvasir, a comprehensive multi-class image and video dataset for "
            "gastrointestinal endoscopy. Sci Data. 2020;7(1):283. doi:10.1038/s41597-020-00622-y. "
            "Datensatz: Open Science Framework, doi:10.17605/OSF.IO/MH9SJ")
GEMEINSAM = dict(
    fachgebiet="Gastroenterologie; Endoskopie",
    patient="unbekannt (vollständig anonymisiert)",
    datensatz_url=DATENSATZ_URL,
    lizenz="CC BY 4.0",
    lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"],
    urheber=("Borgli H, Thambawita V, Smedsrud PH, Hicks S, Jha D, Eskeland SL, Randel KR, Pogorelov K, Lux M, "
             "Nguyen DTD, Johansen D, Griwodz C, Stensland HK, Garcia-Ceja E, Schmidt PT, Hammer HL, Riegler MA, "
             "Halvorsen P, de Lange T (HyperKvasir; Bilder: Abteilung für Gastroenterologie, Bærum Hospital, "
             "Vestre Viken HF, Norwegen)"),
    namensnennung="Bild: Borgli et al., HyperKvasir (OSF, 2020), CC BY 4.0",
    zitation=ZITATION,
    bearbeitung="unverändert",
    geprueft="Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen",
)
HERKUNFT = ("Routine-Endoskopiebild (Abteilung für Gastroenterologie, Bærum Hospital, Vestre Viken HF, Norwegen, "
            "2008–2016; Olympus-/Pentax-Endoskope), laut Datensatzartikel vollständig anonymisiert (Metadaten "
            "entfernt, zufälliger Dateiname). Klassenlabel von erfahrenen Gastroenterolog:innen vergeben; der "
            "Artikel weist auf Beobachtervariabilität v. a. bei leichter Ösophagitis und bei der Colitis-Graduierung hin.")


def _listing_eintrag(klasse: str, prefix: str) -> dict:
    """Listing-Eintrag (OSF-Download-URL, MD5) aus den zwischengespeicherten Listing-Seiten."""
    items = []
    for f in sorted(RAW.glob(f"listing_{klasse}.json")) + sorted(RAW.glob(f"listing_{klasse}_p*.json")):
        items += json.loads(f.read_text())
    treffer = [it for it in items if it["name"].startswith(prefix)]
    if len(treffer) != 1:
        raise RuntimeError(f"{klasse}/{prefix}: {len(treffer)} Listing-Treffer")
    return treffer[0]


def finalisieren():
    from PIL import Image
    # sauber neu aufbauen: alte Staging-Bilder und Manifest dieser Quelle entfernen (_intern bleibt)
    for p in STAGE.glob("*.jpg"):
        p.unlink()
    man = kt.Manifest(KEY)
    if man.path.exists():
        man.path.unlink()
    for a in AUSWAHL:
        klasse = a["klasse"]
        it = _listing_eintrag(klasse, a["id"])
        src = RAW / klasse / it["name"]
        if not src.exists():                            # nicht gewählte Kandidaten wurden gelöscht
            kt.download(it["download"], src)
        if md5(src) != it["md5"]:
            raise RuntimeError(f"MD5 der Rohdatei stimmt nicht: {src}")
        dest = STAGE / f"{KEY}_{a['id']}_{a['befund_kurz']}.jpg"
        shutil.copyfile(src, dest)                      # byte-identisch, keine Neukodierung
        if md5(dest) != it["md5"]:
            raise RuntimeError(f"MD5 der Kopie stimmt nicht: {dest}")
        with Image.open(dest) as im:
            w, h = im.size
        pfad = KLASSEN[klasse][0]
        hinweise = (f"Originalbild {w} × {h} px, JPEG byte-identisch übernommen. Einblendungen im Bild: "
                    f"{a['einblendungen']}. {HERKUNFT}")
        if klasse not in OBEN and klasse not in REGION:
            hinweise += " Lage im Kolon im Datensatz nicht angegeben."
        if klasse == "polyps":
            hinweise += (" Histologie und Größe des Polypen im Datensatz nicht angegeben; die Paris-Einordnung "
                         "beruht auf dem Bildeindruck und ist nicht Teil des Datensatz-Labels.")
        man.add(**GEMEINSAM,
                staging_datei=str(dest),
                modalitaet=MODALITAET.get(klasse, OGD if klasse in OBEN else KOLO),
                modalitaet_kurz="Endoskopie-OeGD" if klasse in OBEN else "Endoskopie-Kolon",
                koerperregion=REGION.get(klasse, REGION_KOLON),
                befund_kurz=a["befund_kurz"], titel=a["titel"], diagnose=a["diagnose"],
                beschreibung=" ".join(x for x in (a["beschreibung"], a.get("satz") or SATZ.get(a["einblendungen"])) if x),
                lernhinweise=a["lernhinweise"],
                label_original=f"labeled-images/{pfad} (Klasse „{klasse}“)",
                original_id=it["name"],
                original_url=it["download"],
                hinweise=hinweise)
        print("ok", dest.name, f"{w}x{h}", flush=True)
    print(len(man.entries()), "Manifest-Einträge")


# =========================================================================== VIELFALT 15.12.2026
# Nachtrag „Vielfalt“: weitere Bilder je Befund (andere Untersuchungen/Ausprägungen). HyperKvasir ist
# vollständig anonymisiert (keine Patienten-IDs); verschiedene Patient:innen sind daher nicht belegbar –
# gewählt wurden Bilder mit deutlich unterschiedlichem Befund/Ausprägung/Gerät. Bilder mit eingeblendetem
# Datum/Text bleiben ausgeschlossen (Vorfilter text_zeilen + Sichtprüfung).
#   python3 -I HyperKvasir.py vielfalt_kandidaten -> neue Stichprobe je Klasse (Seed „kt-vf-<klasse>“), MD5-Prüfung,
#        textfreie Kandidaten auf Kontaktbögen _intern/vf_<gruppe>.jpg (≤ 12 Kacheln à 300 px, ID je Kachel)
#   python3 -I HyperKvasir.py vielfalt            -> VF_AUSWAHL byte-identisch ins Staging + manifest.jsonl;
#        bei bestehenden Einträgen nur Feld „vielfalt“ ergänzen (VF_BESTAND)
VF_KANDIDATEN = {  # Kontaktbogen -> [(Klasse, Stichprobe, max. Kacheln)]
    "polypen": [("polyps", 40, 12)],
    "oesophagitis": [("esophagitis-a", 10, 5), ("esophagitis-b-d", 14, 7)],
    "barrett_normal": [("barretts", 6, 3), ("barretts-short-segment", 6, 3), ("z-line", 4, 2),
                       ("pylorus", 4, 2), ("retroflex-stomach", 4, 2)],
    "colitis_zaekum": [("ulcerative-colitis-grade-1", 16, 3), ("ulcerative-colitis-grade-2", 20, 4),
                       ("ulcerative-colitis-grade-3", 16, 3), ("cecum", 16, 2)],
}


def vielfalt_kandidaten():
    import time
    bestand = {a["id"] for a in AUSWAHL}
    for bogen, klassen in VF_KANDIDATEN.items():
        paths, labels = [], []
        for klasse, n, kacheln in klassen:
            items = [it for it in listing(klasse, 2) if it["name"][:8] not in bestand]
            wahl = random.Random(f"kt-vf-{klasse}").sample(items, min(n, len(items)))
            sauber = []
            for it in wahl:
                dest = RAW / klasse / it["name"]
                if not dest.exists():
                    kt.download(it["download"], dest)
                    time.sleep(0.2)
                if md5(dest) != it["md5"]:
                    dest.unlink()
                    raise RuntimeError(f"MD5 stimmt nicht: {it['name']}")
                if text_zeilen(dest) <= 2:
                    sauber.append(dest)
            paths += sauber[:kacheln]
            labels += [f"{klasse[:14]} {p.name[:8]}" for p in sauber[:kacheln]]
            print(bogen, klasse, "Stichprobe", len(wahl), "textfrei", len(sauber), flush=True)
        kt.contact_sheet(paths, INTERN / f"vf_{bogen}.jpg", cols=4, cell=300, labels=labels)


def text_streng(path: Path, x1=0.30, y0=0.03, y1=0.75, thr=25, min_edges=8) -> int:
    """Strengere Variante von text_zeilen (volle Auflösung, niedrigere Kantenschwelle): Datumszeilen auf
    hellem Schleimhautgrund werden sonst übersehen. Rückgabe: Zahl der „Textzeilen“ (0–3 = vermutlich frei)."""
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(path).convert("L")).astype(float)
    H, W = a.shape
    L = a[int(H * y0): int(H * y1), : int(W * x1)]
    gx = np.abs(np.diff(L, axis=1))
    e = (gx > thr) & (np.maximum(L[:, 1:], L[:, :-1]) > 150)
    return int((e.sum(1) >= min_edges).sum())


def vielfalt_polypen(n=120, kacheln=12):
    """Polypen: in der ersten Stichprobe trugen fast alle textfrei vorgefilterten Bilder doch ein Datum –
    daher größere Stichprobe (Listing-Seiten 1–4) mit strengerem Filter (text_streng ≤ 3)."""
    import time
    bestand = {a["id"] for a in AUSWAHL}
    items = [it for it in listing("polyps", 4) if it["name"][:8] not in bestand]
    wahl = random.Random("kt-vf2-polyps").sample(items, min(n, len(items)))
    sauber = []
    for it in wahl:
        dest = RAW / "polyps" / it["name"]
        if not dest.exists():
            kt.download(it["download"], dest)
            time.sleep(0.2)
        if md5(dest) != it["md5"]:
            dest.unlink()
            raise RuntimeError(f"MD5 stimmt nicht: {it['name']}")
        if text_streng(dest) <= 3:
            sauber.append(dest)
    print("Polypen: Stichprobe", len(wahl), "streng textfrei", len(sauber), flush=True)
    kt.contact_sheet(sauber[:kacheln], INTERN / "vf_polypen2.jpg", cols=4, cell=300,
                     labels=[f"polyps {p.name[:8]}" for p in sauber[:kacheln]])


_OES_A = "Refluxösophagitis, Los-Angeles-Klassifikation Grad A (laut Datensatz-Label „esophagitis-a“)"
_OES_BD = "Refluxösophagitis, Los-Angeles-Klassifikation Grad B–D (laut Datensatz-Label „esophagitis-b-d“)"
_LA = ("LA A: Erosionen ≤ 5 mm ohne Verbindung zwischen Faltenkämmen; B: > 5 mm, ohne Verbindung; C: Verbindung, "
       "< 75 % der Zirkumferenz; D: ≥ 75 %. Der Datensatz fasst B–D zusammen, die Feingraduierung ist Bildeindruck.")
_POLYP = "Kolonpolyp (laut Datensatz-Label „polyps“; Histologie nicht angegeben)"
_SCHWARZ = "schwarz abgedecktes Rechteck unten links"
VF_AUSWAHL: list[dict] = [  # nach Kontaktbogen-Sichtung (_intern/vf_*.jpg) festgelegt
    # ------------------------------------------------------------------ Refluxösophagitis
    dict(klasse="esophagitis-a", id="40c75879", befund_kurz="Refluxoesophagitis-LA-A-Einzelerosion",
         titel="Refluxösophagitis LA A – einzelne streifige Erosion", diagnose=_OES_A,
         beschreibung=("ÖGD-Weißlichtbild mit rundem Bildfeld; Blick nach distal auf den ösophagogastralen Übergang, "
                       "das Lumen liegt links der Bildmitte. Die Ösophagusschleimhaut ist blassrosa; rechts oben zieht von "
                       "der Z-Linie eine einzelne schmale, längliche, rötliche Erosion nach oral. Keine konfluierenden "
                       "Defekte, keine Blutung; einzelne Luftbläschen."),
         lernhinweise=("Leichte Refluxösophagitis: einzelne kurze Erosion am Faltenkamm. " + _LA),
         vielfalt="Weiteres LA-A-Beispiel: einzelne kurze Erosion in frontaler Ansicht, rundes Bildfeld (anderes Gerät als das Kernbild).",
         einblendungen="keine"),
    dict(klasse="esophagitis-a", id="91b51883", befund_kurz="Refluxoesophagitis-LA-A-tangential",
         titel="Refluxösophagitis LA A – schräge Ansicht des Übergangs", diagnose=_OES_A,
         beschreibung=("ÖGD-Weißlichtbild mit rundem Bildfeld in schräger, tangentialer Ansicht des distalen Ösophagus; "
                       "das Lumen liegt oben in der Bildmitte. Die Schleimhaut ist blassrosa bis weißlich; links unten "
                       "verläuft entlang eines Faltenkamms eine schmale, rötliche, streifige Erosion, rechts grenzt die "
                       "rötlichere Schleimhaut des Übergangs an. Keine Blutung, kein Fibrin."),
         lernhinweise=("Reflux-Erosionen liegen typischerweise längs auf den Faltenkämmen am Übergang. In schräger Ansicht "
                       "sind Länge und Zahl schwer zu beurteilen – für die LA-Graduierung den Übergang frontal und gut "
                       "entfaltet einstellen; die Graduierung leichter Befunde ist untersucherabhängig."),
         vielfalt="Gleiches Label (LA A) in schräger Perspektive – zeigt, wie stark die Beurteilung von der Einstellung abhängt.",
         einblendungen="keine"),
    dict(klasse="esophagitis-b-d", id="8b6b3f42", befund_kurz="Refluxoesophagitis-mehrere-Erosionen",
         titel="Refluxösophagitis (LA B–D) – mehrere streifige Erosionen am Übergang", diagnose=_OES_BD,
         beschreibung=("ÖGD-Weißlichtbild mit rundem Bildfeld, frontaler Blick auf den ösophagogastralen Übergang mit "
                       "rundem, zentral gelegenem Lumen. Am Übergang mehrere rote, längliche Erosionen, besonders oben links "
                       "und rechts, die radiär nach oral ziehen; dazwischen blassrosa Plattenepithel. Kein Fibrin, keine "
                       "aktive Blutung."),
         lernhinweise="Bildeindruck am ehesten LA B (längere, getrennte Erosionen). " + _LA,
         vielfalt="Mittelschwere Ausprägung mit mehreren getrennten Erosionen – Zwischenstufe zwischen den LA-A-Bildern und den schweren Fällen mit Fibrin und Blutung.",
         einblendungen="keine"),
    dict(klasse="esophagitis-b-d", id="7bfde6d8", befund_kurz="Refluxoesophagitis-schwer-Blutung",
         titel="Schwere Refluxösophagitis mit Fibrin und frischer Blutung", diagnose=_OES_BD,
         beschreibung=("ÖGD-Weißlichtbild mit rundem Bildfeld; das Lumen liegt rechts unten, im Hintergrund Magenfalten. "
                       "Oben eine ausgedehnte, flächige Erosion mit hellroter frischer Blutung; ringsum weißlich-gelbe "
                       "Fibrinbeläge auf geröteter, ödematöser Schleimhaut, die Defekte ziehen über mehrere Falten. Etwas "
                       "Schleim im Lumen."),
         lernhinweise=("Konfluierende, fibrinbedeckte Erosionen mit Blutung sprechen für eine schwere Refluxösophagitis "
                       "(Bildeindruck LA C/D); Komplikationen sind Blutung, Ulkus und peptische Stenose. Nach Abheilung unter "
                       "PPI Kontrollendoskopie zum Ausschluss eines Barrett-Ösophagus."),
         vielfalt="Schwerste Ausprägung unter den Ösophagitis-Bildern (Blutung, Fibrin) – Gegenpol zu den Einzelerosionen bei LA A.",
         einblendungen="keine"),
    dict(klasse="esophagitis-b-d", id="a697c5b6", befund_kurz="Refluxoesophagitis-zirkulaer-Fibrin",
         titel="Refluxösophagitis mit fast zirkulären Fibrinbelägen", diagnose=_OES_BD,
         beschreibung=("ÖGD-Weißlichtbild mit abgeschrägten Bildecken; zentral das dunkle Lumen mit Magenfalten im "
                       "Hintergrund. Ringförmig um den Übergang ziehen gelblich-weiße Fibrinbeläge auf geröteter "
                       "Schleimhaut, besonders rechts; links unten ein kleiner hellroter Blutungsfleck. Die Defekte "
                       "erfassen einen großen Teil der Zirkumferenz."),
         lernhinweise=("Je größer der betroffene Anteil der Zirkumferenz, desto höher der LA-Grad (C < 75 %, D ≥ 75 %). "
                       "Ausgedehnte Befunde: hochdosierte PPI-Therapie und Kontrollendoskopie."),
         vielfalt="Schwere, fast zirkuläre Form mit Fibrin; weniger Blutung als im vorigen Bild, dafür größere Zirkumferenz.",
         einblendungen="keine"),
    # ------------------------------------------------------------------ Barrett
    dict(klasse="barretts", id="68183bba", befund_kurz="Barrett-Oesophagus-Long-Segment-zirkulaer",
         titel="Barrett-Ösophagus (Long Segment) – zirkulär lachsfarbene Schleimhaut",
         diagnose="Barrett-Ösophagus, Long Segment (laut Datensatz-Label „barretts“)",
         beschreibung=("ÖGD-Weißlichtbild mit rundem Bildfeld; Blick in den weit gestellten distalen Ösophagus. Das Lumen "
                       "ist zirkulär von dunkler, rötlich-lachsfarbener Zylinderepithel-Schleimhaut ausgekleidet; die Grenze "
                       "zum blassen Plattenepithel liegt am Bildrand, ist unregelmäßig und läuft unten in eine kurze Zunge "
                       "aus. Keine Erosionen oder Knoten erkennbar."),
         lernhinweise=("Barrett-Ösophagus: intestinale Metaplasie (lachsfarben) ersetzt das Plattenepithel, ≥ 3 cm = Long "
                       "Segment. Dokumentation nach Prag-Klassifikation (C/M), Quadrantenbiopsien nach Seattle-Protokoll; "
                       "erhöhtes Adenokarzinomrisiko."),
         vielfalt="Zirkulärer Befund in weiter Lumenansicht – ausgedehntere, rundum lachsfarbene Metaplasie als im Kernbild.",
         einblendungen="keine"),
    dict(klasse="barretts-short-segment", id="03b9c09d", befund_kurz="Barrett-Short-Segment-mehrere-Zungen",
         titel="Short-Segment-Barrett – mehrere zungenförmige Ausläufer",
         diagnose="Barrett-Ösophagus, Short Segment (laut Datensatz-Label „barretts-short-segment“)",
         beschreibung=("ÖGD-Weißlichtbild mit rundem Bildfeld, Blick auf den ösophagogastralen Übergang mit schlitzförmigem "
                       "Lumen in Bildmitte. Von der Übergangszone ziehen mehrere rötlich-lachsfarbene, zungenförmige "
                       "Ausläufer in das blassrosa Plattenepithel, besonders links und unten; die Grenze ist unregelmäßig "
                       "gezackt. Keine Erosionen, keine Knoten."),
         lernhinweise=("Short Segment = Metaplasie < 3 cm oberhalb der Magenfalten, oft in Zungenform. DD unregelmäßige "
                       "Z-Linie (< 1 cm), Refluxösophagitis; gesichert wird histologisch (intestinale Metaplasie)."),
         vielfalt="Mehrere Zungen in fast zirkulärer Verteilung – im Unterschied zum Kernbild und zur einzelnen Zunge des nächsten Beispiels.",
         einblendungen="keine"),
    dict(klasse="barretts-short-segment", id="d0313453", befund_kurz="Barrett-Short-Segment-einzelne-Zunge",
         titel="Short-Segment-Barrett – einzelne breite Zunge",
         diagnose="Barrett-Ösophagus, Short Segment (laut Datensatz-Label „barretts-short-segment“)",
         beschreibung=("ÖGD-Weißlichtbild mit rundem Bildfeld. Im Zentrum der Übergang mit sternförmig zusammenlaufenden "
                       "Falten; nach oben reicht eine einzelne, breite, rötlich-lachsfarbene Zunge in das hellere "
                       "Plattenepithel, am Rand fein gezähnelt, mit durchscheinenden Gefäßen. Übrige Schleimhaut blass mit "
                       "feinem Gefäßmuster."),
         lernhinweise=("Eine einzelne Zunge wird nach Prag als C0/M (maximale Ausdehnung) beschrieben. Biopsien gezielt "
                       "aus der Zunge entnehmen; bei Dysplasie endoskopische Resektion/Ablation."),
         vielfalt="Einzelne breite Zunge (Prag C0) – Gegenstück zu den multiplen Zungen des vorigen Bildes.",
         einblendungen="keine"),
    # ------------------------------------------------------------------ Normalbefunde/Landmarken
    dict(klasse="pylorus", id="6b70a48d", befund_kurz="Pylorus-geschlossen-sternfoermig",
         titel="Pylorus, geschlossen mit sternförmig zulaufenden Falten",
         diagnose="Normalbefund – Pylorus (anatomischer Orientierungspunkt)",
         beschreibung=("ÖGD-Weißlichtbild mit abgeschrägten Bildecken; frontaler Blick auf den geschlossenen Pylorus in "
                       "Bildmitte, auf den mehrere radiäre Schleimhautfalten sternförmig zulaufen. Die Antrumschleimhaut ist "
                       "blassrosa, glatt und glänzend; oben rechts etwas gelblicher Schleim. Keine Erosionen oder Ulzera."),
         lernhinweise=("Ein sternförmig geschlossener Pylorus ist eine Momentaufnahme der Peristaltik, kein Stenosezeichen. "
                       "Pathologisch wären narbige Deformierung, Ulkus oder Retention von Speiseresten."),
         vielfalt="Dritte Pylorus-Ansicht: geschlossen mit radiären Falten (Bestand: fast geschlossen bzw. geöffnet).",
         einblendungen="keine"),
    dict(klasse="retroflex-stomach", id="2f04158d", befund_kurz="Magen-Inversion-Kardia-Endoskopschaft",
         titel="Magen in Inversion – Kardia um den Endoskopschaft",
         diagnose="Normalbefund – Kardia/Fundus in Inversion (anatomischer Orientierungspunkt)",
         beschreibung=("ÖGD-Weißlichtbild in Inversion (Retroflexion). Von oben tritt der schwarze Endoskopschaft durch die "
                       "Kardia, die ihm anliegt; darunter rötlich-rosa Magenschleimhaut mit groben, geschlängelten Falten "
                       "von Fundus und oberem Korpus. Keine Ulzera, keine Raumforderung erkennbar."),
         lernhinweise=("Die Inversion gehört zur vollständigen ÖGD, um Kardia und Fundus (blinder Fleck in Vorwärtssicht) "
                       "zu beurteilen. Ein klaffender Hiatus um den Schaft spricht für eine Hiatushernie (Hill-Klassifikation)."),
         vielfalt="Zweite Inversionsaufnahme mit Schwerpunkt auf der Kardia um den Endoskopschaft (Bestand: Kardia-Fundus-Übersicht).",
         einblendungen="keine"),
    # ------------------------------------------------------------------ Polypen
    dict(klasse="polyps", id="6b7cad13", befund_kurz="Kolonpolyp-gross-gelappt-Paris-0-Is",
         titel="Großer, gelappter breitbasiger Kolonpolyp", diagnose=_POLYP,
         beschreibung=("Koloskopie-Weißlichtbild mit achteckigem Bildfeld. Oberhalb der Bildmitte ein großer, breitbasig "
                       "aufsitzender, mehrfach gelappter (traubenartiger) Polyp mit rosa-rötlicher, fein gefleckter "
                       "Oberfläche; die umgebende Schleimhaut zeigt ein normales, fein verzweigtes Gefäßmuster. Unten links "
                       "ein schwarz abgedecktes Rechteck."),
         lernhinweise=("Große gelappte Polypen (Paris 0-Is, häufig tubulovillöse Adenome) tragen ein höheres Risiko für "
                       "hochgradige Dysplasie oder Karzinom. Oberflächen- und Gefäßmuster (NICE/JNET) beurteilen; Abtragung "
                       "meist per endoskopischer Mukosaresektion."),
         vielfalt="Größter, am stärksten gelappter Polyp im Archiv – Gegenstück zu kleinen, glatten Polypen.",
         einblendungen=_SCHWARZ),
    dict(klasse="polyps", id="22b8c0d3", befund_kurz="Kolonpolyp-klein-auf-Falte",
         titel="Kleiner breitbasiger Polyp auf einer Kolonfalte", diagnose=_POLYP,
         beschreibung=("Koloskopie-Weißlichtbild mit achteckigem Bildfeld; das Lumen biegt oben rechts ab. Rechts der "
                       "Bildmitte sitzt einer Haustrenfalte ein kleiner, rundlicher, breitbasiger Polyp mit glatter, rosa "
                       "Oberfläche auf; die Schleimhaut ringsum ist rötlich mit punktförmigen Lichtreflexen. Unten links "
                       "ein schwarz abgedecktes Rechteck."),
         lernhinweise=("Kleine (≤ 5 mm) Polypen sind meist Adenome oder hyperplastische Polypen und werden mit kalter "
                       "Schlinge abgetragen. Polypen auf oder hinter Falten werden leicht übersehen (Adenomdetektionsrate "
                       "als Qualitätsmerkmal)."),
         vielfalt="Kleiner, glatter Polyp auf einer Falte (Größe nur Bildeindruck) – unscheinbarer als die großen Polypen.",
         einblendungen=_SCHWARZ),
    dict(klasse="polyps", id="59a981f8", befund_kurz="Kolonpolyp-klein-Stuhlreste",
         titel="Kleiner Kolonpolyp neben Stuhlresten", diagnose=_POLYP,
         beschreibung=("Koloskopie-Weißlichtbild mit achteckigem Bildfeld. Unten in Bildmitte ein kleiner, rundlich-ovaler, "
                       "breitbasiger Polyp mit glatter, hellrosa Oberfläche am Rand einer Falte; daneben gelbliche Stuhl- "
                       "bzw. Flüssigkeitsreste. Im Hintergrund das Lumen mit normal gezeichneter Schleimhaut. Unten links "
                       "ein schwarz abgedecktes Rechteck."),
         lernhinweise=("Stuhlreste können kleine Polypen verdecken; die Darmvorbereitung (BBPS) bestimmt die Aussagekraft "
                       "der Koloskopie. Vor der Inspektion gründlich spülen und absaugen."),
         vielfalt="Kleiner Polyp in nicht ganz sauberer Umgebung – verbindet Polypen- und Darmvorbereitungs-Thema.",
         einblendungen=_SCHWARZ),
    # ------------------------------------------------------------------ Colitis ulcerosa
    dict(klasse="ulcerative-colitis-grade-1", id="11f63747", befund_kurz="Colitis-ulcerosa-Mayo-1-Schleim",
         titel="Colitis ulcerosa, Mayo 1 – Erythem und verminderte Gefäßzeichnung",
         diagnose="Colitis ulcerosa, endoskopisch Grad 1 (Mayo 1; laut Datensatz-Label)",
         beschreibung=("Koloskopie-Weißlichtbild mit achteckigem Bildfeld; das Lumen liegt oben links. Die Schleimhaut ist "
                       "diffus gerötet, fein granulär und zeigt kaum noch Gefäßzeichnung; gelblich-grünliche Schleim- bzw. "
                       "Flüssigkeitsauflagerungen. Keine Ulzera, keine spontane Blutung."),
         lernhinweise=("Mayo 1 (leicht): Erythem, verminderte Gefäßzeichnung, leichte Brüchigkeit. Die Abgrenzung zu Mayo 0 "
                       "und 2 ist untersucherabhängig; Ziel der Therapie ist die Mukosaheilung."),
         vielfalt="Zweites Mayo-1-Beispiel, mit Schleimauflagerungen und ScopeGuide-Einblendung.",
         einblendungen=SCOPEGUIDE),
    dict(klasse="ulcerative-colitis-grade-2", id="5e29b2ce", befund_kurz="Colitis-ulcerosa-Mayo-2-Erythem",
         titel="Colitis ulcerosa, Mayo 2 – kräftiges Erythem mit kleinen Belägen",
         diagnose="Colitis ulcerosa, endoskopisch Grad 2 (Mayo 2; laut Datensatz-Label)",
         beschreibung=("Koloskopie-Weißlichtbild mit achteckigem Bildfeld; das Lumen liegt oben. Die Schleimhaut ist "
                       "kräftig gerötet und ödematös, ohne Gefäßzeichnung, mit zahlreichen punktförmigen Lichtreflexen und "
                       "kleinen gelblichen Belägen (Fibrin/Schleim). Keine tiefen Ulzera."),
         lernhinweise=("Mayo 2 (mittelschwer): deutliches Erythem, fehlende Gefäßzeichnung, Brüchigkeit und Erosionen. "
                       "Die Lichtreflexe der ödematösen, glänzenden Schleimhaut sind kein eigener Befund."),
         vielfalt="Weiteres Mayo-2-Beispiel mit ScopeGuide-Einblendung: Erythem und Ödem im Vordergrund, Beläge nur punktuell.",
         einblendungen=SCOPEGUIDE),
    dict(klasse="ulcerative-colitis-grade-2", id="8ef992a5", befund_kurz="Colitis-ulcerosa-Mayo-2-granulaer",
         titel="Colitis ulcerosa, Mayo 2 – granuläre Schleimhaut mit weißlichen Flecken",
         diagnose="Colitis ulcerosa, endoskopisch Grad 2 (Mayo 2; laut Datensatz-Label)",
         beschreibung=("Koloskopie-Weißlichtbild mit achteckigem Bildfeld. Flächig gerötete, granulär aufgeraute "
                       "Schleimhaut ohne erkennbare Gefäßzeichnung, durchsetzt von unscharfen weißlichen Flecken "
                       "(Schleim/Fibrin); links eine Falte mit Lumenansatz. Keine großen Ulzera, keine aktive Blutung."),
         lernhinweise=("Die feine Granulierung (sandpapierartige Oberfläche) ist typisch für die chronisch-aktive Colitis "
                       "ulcerosa; die kontinuierliche Ausbreitung vom Rektum nach oral unterscheidet sie vom Morbus Crohn."),
         vielfalt="Mayo 2 ohne Einblendungen, betont granuläre Oberfläche statt Ödem – andere Erscheinungsform desselben Grades.",
         einblendungen="keine"),
    dict(klasse="ulcerative-colitis-grade-3", id="d17aa641", befund_kurz="Colitis-ulcerosa-Mayo-3-Ulzerationen",
         titel="Colitis ulcerosa, Mayo 3 – ausgedehnte Ulzerationen mit Pseudopolypen",
         diagnose="Colitis ulcerosa, endoskopisch Grad 3 (Mayo 3; laut Datensatz-Label)",
         beschreibung=("Koloskopie-Weißlichtbild mit Blick ins Lumen. Schwer veränderte Schleimhaut mit ausgedehnten, "
                       "unregelmäßigen Ulzerationen und gelblich-grauen Fibrin- und Nekrosebelägen; dazwischen gerötete, "
                       "inselartige Schleimhautreste (Pseudopolypen). Die normale Faltenstruktur ist aufgehoben."),
         lernhinweise=("Mayo 3 (schwer): Ulzerationen, spontane Blutung. Beim schweren Schub an das toxische Megakolon "
                       "denken; stationäre Therapie (i. v. Steroide, ggf. Biologika/Ciclosporin, Kolektomie)."),
         vielfalt="Mayo 3 mit großflächigen Ulzera und Schleimhautinseln (ScopeGuide-Doppelanzeige) – destruktivste Form im Archiv.",
         einblendungen=SCOPEGUIDE_2),
    dict(klasse="ulcerative-colitis-grade-3", id="bd87d0ff", befund_kurz="Colitis-ulcerosa-Mayo-3-Blutung",
         titel="Colitis ulcerosa, Mayo 3 – diffuse Schleimhautblutung",
         diagnose="Colitis ulcerosa, endoskopisch Grad 3 (Mayo 3; laut Datensatz-Label)",
         beschreibung=("Koloskopie-Weißlichtbild mit achteckigem Bildfeld. Diffus hochrote, flächig blutende Schleimhaut "
                       "mit weißlichen Fibrin- bzw. Schleimarealen; links ein dunkelvioletter Bereich (Blutkoagel bzw. "
                       "Faltenschatten), einige Luftblasen. Gefäßzeichnung vollständig aufgehoben."),
         lernhinweise=("Spontane Blutung ist ein Kriterium für Mayo 3; klinisch oft blutige Diarrhö mit Anämie. "
                       "Schweregrad klinisch zusätzlich nach Truelove-Witts einschätzen."),
         vielfalt="Mayo 3 mit führender diffuser Blutung statt großer Ulzera – andere Erscheinungsform des schweren Grades.",
         einblendungen="keine"),
    dict(klasse="ulcerative-colitis-grade-3", id="5d948fbb", befund_kurz="Colitis-ulcerosa-Mayo-3-Pseudopolyp",
         titel="Colitis ulcerosa, Mayo 3 – kontaktblutende Schleimhaut und Pseudopolyp",
         diagnose="Colitis ulcerosa, endoskopisch Grad 3 (Mayo 3; laut Datensatz-Label)",
         beschreibung=("Koloskopie-Weißlichtbild; Lumen in Bildmitte. Die Schleimhaut ist hochrot, ödematös und "
                       "kontaktblutend; rechts ein rundlich vorgewölbter, tiefroter, glänzender Knoten (entzündlicher "
                       "Pseudopolyp bzw. Granulationsgewebe), oben links weißliche Reflexe. Gefäßzeichnung aufgehoben."),
         lernhinweise=("Entzündliche Pseudopolypen entstehen aus Schleimhautresten zwischen Ulzera und sind kein Adenom; "
                       "bei langjähriger Colitis trotzdem auf Dysplasien achten (Überwachungskoloskopie mit Chromoendoskopie)."),
         vielfalt="Mayo 3 mit Pseudopolyp und Kontaktblutung – zeigt eine weitere typische Begleitveränderung.",
         einblendungen=SCOPEGUIDE),
    dict(klasse="cecum", id="3ba1715b", befund_kurz="Zaekum-normal-Fluessigkeitsspiegel",
         titel="Zäkum, Normalbefund – zweites Beispiel",
         diagnose="Normalbefund – Zäkum (anatomischer Orientierungspunkt)",
         beschreibung=("Koloskopie-Weißlichtbild mit achteckigem Bildfeld; Blick in den Zäkalpol mit bogenförmiger Falte und "
                       "feinem, regelrechtem Gefäßmuster der rosa-orangen Schleimhaut. Unten ein heller Flüssigkeitsspiegel "
                       "mit Lichtreflex. Keine Polypen, Ulzera oder Entzündungszeichen."),
         lernhinweise=("Das Erreichen des Zäkums (Appendixostium, Bauhin-Klappe, Tänienkonvergenz) wird fotodokumentiert "
                       "und ist Voraussetzung einer vollständigen Koloskopie (Zäkum-Intubationsrate ≥ 90–95 %)."),
         vielfalt="Zweites Zäkum-Bild mit Flüssigkeitsspiegel und ScopeGuide-Doppelanzeige – Normalvergleich zu Colitis und Polypen.",
         einblendungen=SCOPEGUIDE_2),
]

VF_BESTAND = {  # ID-Präfix -> Feld „vielfalt“ der bestehenden Einträge
    "0dd3b95b": "Typische Pylorus-Ansicht (fast geschlossen) mit rundem Bildfeld.",
    "1e8fd434": "Pylorus geöffnet mit Blick in den Bulbus – Gegenstück zum geschlossenen Pylorus.",
    "4c27b84d": "Typischer Normalbefund der Z-Linie – Vergleichsbild für Ösophagitis und Barrett.",
    "4d71623c": "Typische Inversionsaufnahme mit Kardia und Fundus.",
    "1aab090c": "Typischer Fall des Long-Segment-Barrett.",
    "70921113": "Typischer Fall des Short-Segment-Barrett.",
    "2fa490c9": "Typischer Fall der leichten Refluxösophagitis (LA A).",
    "0a4b57d8": "Typischer Fall der höhergradigen Refluxösophagitis (LA B–D).",
    "1bcaff5f": "Typischer Zäkum-Normalbefund.",
    "fc90b6b1": "Einziges Ileum-Bild: Zottenrelief des terminalen Ileums.",
    "1d36dca4": "Einzige Inversionsaufnahme im Rektum.",
    "2dadc75e": "Typischer breitbasiger Polyp (Paris 0-Is) in hoher Auflösung.",
    "1eb6a959": "Einziger gestielter Polyp (Paris 0-Ip) – Morphologie-Gegenstück zu den breitbasigen Polypen.",
    "f127911d": "Typischer Fall Colitis ulcerosa Mayo 1.",
    "8cce8d25": "Typischer Fall Colitis ulcerosa Mayo 2.",
    "b3e59148": "Typischer Fall Colitis ulcerosa Mayo 3.",
    "5e47f553": "Zweites Mayo-3-Beispiel mit anderer Ausprägung als das Kernbild.",
    "3c368295": "Einziges Bild einer Resektionsstelle nach Unterspritzung mit Indigokarmin.",
    "0a5fd623": "Unzureichende Darmvorbereitung (BBPS 0–1) – Vergleich zu BBPS 2–3.",
    "2cb4d84f": "Gute Darmvorbereitung (BBPS 2–3) – Vergleich zu BBPS 0–1.",
    "77d77953": "Festsitzende Stuhlreste – Sonderfall der Darmvorbereitung.",
}


def vielfalt():
    from PIL import Image
    man = kt.Manifest(KEY)
    gem = dict(GEMEINSAM, geprueft="Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen")
    for a in VF_AUSWAHL:
        klasse = a["klasse"]
        it = _listing_eintrag(klasse, a["id"])
        src = RAW / klasse / it["name"]
        if not src.exists():
            kt.download(it["download"], src)
        if md5(src) != it["md5"]:
            raise RuntimeError(f"MD5 der Rohdatei stimmt nicht: {src}")
        dest = STAGE / f"{KEY}_{a['id']}_{a['befund_kurz']}.jpg"
        shutil.copyfile(src, dest)                      # byte-identisch
        with Image.open(dest) as im:
            w, h = im.size
        hinweise = (f"Originalbild {w} × {h} px, JPEG byte-identisch übernommen. Einblendungen im Bild: "
                    f"{a['einblendungen']}. {HERKUNFT} Keine Patienten-ID im Datensatz – dass es sich um eine "
                    f"andere Person handelt als bei den übrigen Bildern derselben Klasse, ist nicht belegbar.")
        if klasse not in OBEN and klasse not in REGION:
            hinweise += " Lage im Kolon im Datensatz nicht angegeben."
        if klasse == "polyps":
            hinweise += (" Histologie und Größe des Polypen im Datensatz nicht angegeben; die Paris-Einordnung "
                         "beruht auf dem Bildeindruck und ist nicht Teil des Datensatz-Labels.")
        man.add(**gem, staging_datei=str(dest),
                modalitaet=MODALITAET.get(klasse, OGD if klasse in OBEN else KOLO),
                modalitaet_kurz="Endoskopie-OeGD" if klasse in OBEN else "Endoskopie-Kolon",
                koerperregion=REGION.get(klasse, REGION_KOLON),
                befund_kurz=a["befund_kurz"], titel=a["titel"], diagnose=a["diagnose"],
                beschreibung=" ".join(x for x in (a["beschreibung"], a.get("satz") or SATZ.get(a["einblendungen"])) if x),
                lernhinweise=a["lernhinweise"],
                label_original=f"labeled-images/{KLASSEN[klasse][0]} (Klasse „{klasse}“)",
                original_id=it["name"], original_url=it["download"], hinweise=hinweise, vielfalt=a["vielfalt"])
        print("ok", dest.name, f"{w}x{h}", flush=True)
    rows = man.entries()  # nur Feld „vielfalt“ der bestehenden Einträge setzen (Reihenfolge bleibt)
    for r in rows:
        if r["original_id"][:8] in VF_BESTAND:
            r["vielfalt"] = VF_BESTAND[r["original_id"][:8]]
    man.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(len(rows), "Manifest-Einträge")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("schritt", choices=["kandidaten", "erweitern", "finalisieren", "vielfalt_kandidaten", "vielfalt_polypen", "vielfalt"])
    a = ap.parse_args()
    # „finalisieren“ baut Staging/Manifest neu auf – danach die VIELFALT-Ergänzung wieder anhängen
    {"kandidaten": kandidaten, "erweitern": erweitern, "finalisieren": lambda: (finalisieren(), vielfalt()),
     "vielfalt_kandidaten": vielfalt_kandidaten, "vielfalt_polypen": vielfalt_polypen,
     "vielfalt": vielfalt}[a.schritt]()
