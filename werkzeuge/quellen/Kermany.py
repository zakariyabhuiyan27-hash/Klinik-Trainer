"""Kermany et al. (Version 2): OCT der Netzhaut und Kinder-Röntgen-Thorax – Auswahl für Klinik Trainer.

Quelle: Mendeley Data, "Labeled Optical Coherence Tomography (OCT) and Chest X-Ray Images
for Classification", Version 2, doi:10.17632/rscbjbr9sj.2
    Landingpage: https://data.mendeley.com/datasets/rscbjbr9sj/2
    Download (ausschließlich dieser öffentliche Endpunkt, 302 auf signierte S3-URL, Range-fähig):
        https://data.mendeley.com/public-api/zip/rscbjbr9sj/download/2
    Die Einzeldatei-URLs ("file_downloaded") liegen hinter einer Cloudflare-Bot-Prüfung und
    werden NICHT verwendet.

Lizenz (verifiziert über https://data.mendeley.com/public-api/datasets/rscbjbr9sj?version=2):
    data_licence.short_name = "CC BY 4.0", full_name = "Creative Commons Attribution 4.0 International".
    (Version 3 hätte eine andere Lizenz – nicht verwenden.)

Aufbau des äußeren ZIP (Mitglieder DEFLATE-komprimiert, daher nur als Strom lesbar):
    OCT2017.tar.gz (5,8 GB)  -> wird per tarfile "r|gz" gestreamt, Abbruch sobald genug Kandidaten
    ChestXRay2017.zip (1,2 GB) -> wird als Strom auf die Platte geschrieben, lokal geöffnet,
                                  Kandidaten extrahiert, danach gelöscht.

Aufruf (immer ``python3 -I``):
    python3 -I Kermany.py chest    # Röntgen-Kandidaten
    python3 -I Kermany.py oct      # OCT-Kandidaten
    python3 -I Kermany.py sheets   # Kontaktbögen (staging/_intern)
    python3 -I Kermany.py build    # Auswahl -> staging + manifest.jsonl
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import collections
import random
import shutil
import tarfile
import zipfile
from pathlib import Path

from PIL import Image

KEY = "Kermany"
ZIP_URL = "https://data.mendeley.com/public-api/zip/rscbjbr9sj/download/2"
DATENSATZ_URL = "https://doi.org/10.17632/rscbjbr9sj.2"
RAW = kt.raw_dir(KEY)
KAND_CXR = RAW / "kandidaten_cxr"
KAND_OCT = RAW / "kandidaten_oct"
KAND_CXR_TRAIN = RAW / "kandidaten_cxr_train"
EXTRA_TRAIN = ["chest_xray/train/PNEUMONIA/person362_bacteria_1652.jpeg"]
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"

OCT_PRO_KLASSE = 40          # Kandidaten je OCT-Klasse (aus verschiedenen Patienten)
CXR_PRO_KLASSE = 40          # Kandidaten je Röntgen-Klasse


def outer_zip() -> zipfile.ZipFile:
    # 8-MB-Blöcke: jede Anfrage folgt der Mendeley-Weiterleitung neu (signierte URLs laufen ab)
    return kt.remote_zip(ZIP_URL, block_size=8 << 20, max_blocks=4)


# --------------------------------------------------------------------------- Röntgen
def chest():
    local = RAW / "ChestXRay2017.zip"
    if not local.exists():
        z = outer_zip()
        tmp = local.with_suffix(".part")
        with z.open("ChestXRay2017.zip") as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst, length=16 << 20)
        tmp.replace(local)
    KAND_CXR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(local) as cz:
        names = [n for n in cz.namelist() if n.lower().endswith((".jpeg", ".jpg", ".png"))
                 and "__MACOSX" not in n]
        (RAW / "chestxray_namelist.txt").write_text("\n".join(names))
        klassen = collections.defaultdict(list)
        for n in names:
            parts = n.split("/")
            fname = parts[-1].lower()
            if "/NORMAL/" in n:
                k = "NORMAL"
            elif "bacteria" in fname:
                k = "BACTERIA"
            elif "virus" in fname:
                k = "VIRUS"
            else:
                continue
            klassen[(parts[-3] if len(parts) >= 3 else "", k)].append(n)
        print({str(k): len(v) for k, v in klassen.items()})
        rnd = random.Random(7)
        for (split, k), lst in sorted(klassen.items()):
            if split != "test":      # Testsplit ist bereits patientengetrennt und klein genug
                continue
            for n in rnd.sample(lst, min(CXR_PRO_KLASSE, len(lst))):
                out = KAND_CXR / f"{k}__{Path(n).name}"
                if not out.exists():
                    out.write_bytes(cz.read(n))
        # Nachauswahl aus dem Trainingssplit (rechtsseitige Konsolidierung fehlte im Testsplit;
        # gesichtet über 32 zufällige Trainingsbilder >= 1000 px, random.Random(11))
        KAND_CXR_TRAIN.mkdir(parents=True, exist_ok=True)
        for n in EXTRA_TRAIN:
            out = KAND_CXR_TRAIN / f"BACTERIA__{Path(n).name}"
            if not out.exists():
                out.write_bytes(cz.read(n))
    print("Röntgen-Kandidaten:", len(list(KAND_CXR.iterdir())))
    # ChestXRay2017.zip (1,2 GB) nach der Auswahl wieder löschen:  rm raw/Kermany/ChestXRay2017.zip


# --------------------------------------------------------------------------- OCT
def oct_():
    KAND_OCT.mkdir(parents=True, exist_ok=True)
    z = outer_zip()
    count = collections.Counter()
    patients = collections.defaultdict(set)
    seen_dirs = collections.Counter()
    with z.open("OCT2017.tar.gz") as src:
        with tarfile.open(fileobj=src, mode="r|gz") as tf:
            for m in tf:
                if not m.isfile():
                    continue
                parts = m.name.split("/")
                seen_dirs["/".join(parts[:-1])] += 1
                fname = parts[-1]
                if not fname.lower().endswith((".jpeg", ".jpg")):
                    continue
                k = fname.split("-")[0]
                if k not in ("CNV", "DME", "DRUSEN", "NORMAL") or count[k] >= OCT_PRO_KLASSE:
                    continue
                pid = fname.split("-")[1]
                if pid in patients[k]:          # je Patient nur ein Kandidat
                    continue
                patients[k].add(pid)
                split = parts[-3] if len(parts) >= 3 else "x"
                (KAND_OCT / f"{split}__{fname}").write_bytes(tf.extractfile(m).read())
                count[k] += 1
                if all(count[c] >= OCT_PRO_KLASSE for c in ("CNV", "DME", "DRUSEN", "NORMAL")):
                    break
    print("OCT-Kandidaten:", dict(count), "gesehene Ordner:", dict(seen_dirs))


# --------------------------------------------------------------------------- Kontaktbögen
def sheets():
    INTERN.mkdir(parents=True, exist_ok=True)
    for d, prefixes in ((KAND_CXR, ("NORMAL", "BACTERIA", "VIRUS")),
                        (KAND_OCT, ("CNV", "DME", "DRUSEN", "NORMAL"))):
        for pre in prefixes:
            files = sorted(p for p in d.iterdir() if pre in p.name.split("__")[-1].upper().split("-")[0]
                           or p.name.startswith(pre + "__"))
            for k in range(0, len(files), 16):
                chunk = files[k:k + 16]
                out = INTERN / f"sheet_{d.name}_{pre}_{k // 16}.jpg"
                kt.contact_sheet(chunk, out, cols=4, cell=320,
                                 labels=[f"{p.name[:40]} {Image.open(p).size}" for p in chunk])
                print(out)


# --------------------------------------------------------------------------- Auswahl
# Jede Auswahl wurde einzeln visuell geprüft (Read), Röntgenbilder zusätzlich auf eingebrannte
# Texte (ausgeschlossen: person1610/1616/1635/1656/1664_virus_* mit "Study ID"/Belichtungsdaten).
# "datei": Kandidatendatei, "pfad": Pfad im inneren Archiv.
OCT = "oct"
CXR = "cxr"

AUSWAHL = [
    # ------------------------------------------------------------------ OCT: CNV
    dict(art=OCT, datei="kandidaten_oct/test__CNV-1784116-1.jpeg", pfad="OCT2017/test/CNV/CNV-1784116-1.jpeg",
         label="CNV", befund="CNV-fibrovaskulaere-Laesion-Zysten",
         titel="Choroidale Neovaskularisation mit subretinaler Läsion und intraretinalen Zysten (OCT)",
         diagnose="Choroidale Neovaskularisation (CNV), z. B. bei neovaskulärer (feuchter) altersabhängiger Makuladegeneration",
         beschreibung=(
             "OCT-B-Scan (Schnittbild) durch die Makula. Etwas rechts der Bildmitte liegt eine kuppelförmige, "
             "inhomogen hyperreflektive Läsion unter der neurosensorischen Netzhaut auf Höhe des retinalen "
             "Pigmentepithels, die die Netzhaut nach innen vorwölbt; dahinter ist das Signal der Aderhaut "
             "abgeschwächt (Abschattung). Beidseits der Läsion finden sich mehrere rundliche, optisch leere "
             "(schwarze) intraretinale Flüssigkeitsräume (Zysten) in den mittleren Netzhautschichten. Die "
             "normale Foveagrube ist aufgehoben, die zentrale Netzhaut deutlich verdickt. Der Befund entspricht "
             "einer exsudativen (aktiven) choroidalen Neovaskularisation."),
         lernhinweise=(
             "Leitbefunde der feuchten AMD im OCT sind subretinales hyperreflektives Material "
             "(Neovaskularisationsmembran), intra- und/oder subretinale Flüssigkeit sowie Pigmentepithelabhebungen. "
             "Flüssigkeit im OCT ist das wichtigste Aktivitätskriterium für die Anti-VEGF-Therapie.")),
    dict(art=OCT, datei="kandidaten_oct/test__CNV-1731375-1.jpeg", pfad="OCT2017/test/CNV/CNV-1731375-1.jpeg",
         label="CNV", befund="CNV-subretinale-Fluessigkeit",
         titel="Choroidale Neovaskularisation mit subretinaler Flüssigkeit (OCT)",
         diagnose="Choroidale Neovaskularisation (CNV) mit seröser Abhebung der neurosensorischen Netzhaut",
         beschreibung=(
             "OCT-B-Scan durch die Makula. Links der Bildmitte wölbt eine unscharf begrenzte, hyperreflektive "
             "Läsion auf Höhe des retinalen Pigmentepithels die Netzhaut kuppelförmig nach innen vor; darunter ist "
             "das Aderhautsignal abgeschwächt. In der Läsion und in den angrenzenden Netzhautschichten liegen "
             "zahlreiche punktförmige hyperreflektive Herde sowie einzelne kleine intraretinale Zysten. Rechts "
             "davon ist die neurosensorische Netzhaut durch einen spindelförmigen, optisch leeren Raum vom "
             "Pigmentepithel abgehoben – subretinale Flüssigkeit. Die weißen Eckflächen oben rechts und unten links "
             "gehören zum Bildrand des Originalexports und sind kein Befund."),
         lernhinweise=(
             "Subretinale Flüssigkeit (zwischen Photorezeptoren und Pigmentepithel) und intraretinale Zysten zeigen "
             "eine Exsudation aus der Neovaskularisationsmembran an. Unter Anti-VEGF-Therapie wird im OCT vor allem "
             "die Rückbildung dieser Flüssigkeit kontrolliert.")),
    dict(art=OCT, datei="kandidaten_oct/test__CNV-1997439-4.jpeg", pfad="OCT2017/test/CNV/CNV-1997439-4.jpeg",
         label="CNV", befund="CNV-Pigmentepithelabhebung",
         titel="Pigmentepithelabhebung bei choroidaler Neovaskularisation (OCT)",
         diagnose="Choroidale Neovaskularisation (CNV) mit Pigmentepithelabhebung (PED)",
         beschreibung=(
             "OCT-B-Scan durch die Makula; die Netzhaut steigt im Bild nach rechts leicht an. Etwa in Bildmitte "
             "ist das retinale Pigmentepithel als scharf begrenzte, kuppelförmige hyperreflektive Linie abgehoben, "
             "darunter liegt ein überwiegend hyporeflektiver Raum – eine Pigmentepithelabhebung (PED). Links "
             "angrenzend verläuft das Pigmentepithel unregelmäßig gewellt mit hyperreflektivem Material, darüber "
             "ein schmaler hyporeflektiver Spalt unter der neurosensorischen Netzhaut (geringe subretinale "
             "Flüssigkeit). Die inneren Netzhautschichten sind über der Abhebung vorgewölbt, größere intraretinale "
             "Zysten fehlen."),
         lernhinweise=(
             "Pigmentepithelabhebungen sind bei neovaskulärer AMD häufig (fibrovaskulär, serös oder drusenoid). "
             "Die Neovaskularisation selbst lässt sich mit Fluoreszenzangiographie oder OCT-Angiographie direkt "
             "darstellen.")),
    # ------------------------------------------------------------------ OCT: DME
    dict(art=OCT, datei="kandidaten_oct/test__DME-5072525-1.jpeg", pfad="OCT2017/test/DME/DME-5072525-1.jpeg",
         label="DME", befund="Diabetisches-Makulaoedem-zystoid-ausgepraegt",
         titel="Ausgeprägtes zystoides diabetisches Makulaödem (OCT)",
         diagnose="Diabetisches Makulaödem (DME) mit großer zentraler Zyste",
         beschreibung=(
             "OCT-B-Scan durch die Makula. Die Netzhaut ist massiv verdickt und nach innen vorgewölbt, die "
             "Foveagrube ist vollständig aufgehoben. Zentral liegt eine große, ovale, optisch leere Zyste, die "
             "nahezu die gesamte Netzhautdicke einnimmt. Beidseits davon finden sich zahlreiche kleinere, durch "
             "dünne Septen getrennte zystoide Hohlräume in den mittleren und äußeren Netzhautschichten "
             "(wabenartiges Muster). Das Pigmentepithel ist darunter als durchgehende hyperreflektive Linie "
             "abgrenzbar."),
         lernhinweise=(
             "Das diabetische Makulaödem ist die häufigste Ursache eines Sehverlusts bei diabetischer Retinopathie. "
             "Die OCT erlaubt die Messung der zentralen Netzhautdicke und die Verlaufskontrolle unter intravitrealer "
             "Anti-VEGF- oder Steroidtherapie.")),
    dict(art=OCT, datei="kandidaten_oct/test__DME-3064922-1.jpeg", pfad="OCT2017/test/DME/DME-3064922-1.jpeg",
         label="DME", befund="Diabetisches-Makulaoedem-harte-Exsudate",
         titel="Diabetisches Makulaödem mit hyperreflektiven Herden (harte Exsudate) (OCT)",
         diagnose="Diabetisches Makulaödem (DME) mit intraretinalen Zysten und harten Exsudaten",
         beschreibung=(
             "OCT-B-Scan durch die Makula. Die zentrale Netzhaut ist verdickt und vorgewölbt, die Foveagrube "
             "aufgehoben. Zentral liegen mehrere hyporeflektive intraretinale Zysten, teils mit punktförmigen "
             "hyperreflektiven Einschlüssen. Beidseits der Fovea finden sich in den äußeren Netzhautschichten "
             "zahlreiche kräftig hyperreflektive Herde, hinter denen das Signal streifenförmig abgeschattet ist – "
             "typisch für harte Exsudate (Lipidablagerungen). Über der Netzhautoberfläche verläuft eine zarte, "
             "leicht abgehobene hyperreflektive Linie, vereinbar mit der hinteren Glaskörpergrenzmembran."),
         lernhinweise=(
             "Harte Exsudate entstehen durch den Austritt von Lipoproteinen aus geschädigten Kapillaren und liegen "
             "bevorzugt in der äußeren plexiformen Schicht; im Fundus erscheinen sie als gelbe, scharf begrenzte "
             "Ablagerungen, oft ringförmig um undichte Mikroaneurysmen.")),
    dict(art=OCT, datei="kandidaten_oct/test__DME-1479682-1.jpeg", pfad="OCT2017/test/DME/DME-1479682-1.jpeg",
         label="DME", befund="Diabetisches-Makulaoedem-zystoid",
         titel="Diabetisches Makulaödem mit zentraler Zyste (OCT)",
         diagnose="Diabetisches Makulaödem (DME)",
         beschreibung=(
             "OCT-B-Scan durch die Makula. Die Foveagrube ist durch eine Netzhautverdickung aufgehoben, die "
             "Netzhautoberfläche wölbt sich zentral nach innen. Im Zentrum liegt eine große, ovale hyporeflektive "
             "Zyste, umgeben von mehreren kleineren, länglichen Zysten in den mittleren Netzhautschichten (innere "
             "Körnerschicht/äußere plexiforme Schicht). Die äußeren hyperreflektiven Bänder und das Pigmentepithel "
             "sind darunter durchgehend erkennbar. Außerhalb des Zentrums ist die Netzhaut nur mäßig verdickt."),
         lernhinweise=(
             "Zystoide Hohlräume im OCT sind nicht spezifisch für Diabetes (auch bei Venenverschluss, Uveitis oder "
             "nach Kataraktoperation – Irvine-Gass-Syndrom); die Diagnose DME ergibt sich aus Anamnese und "
             "Fundusbefund.")),
    # ------------------------------------------------------------------ OCT: Drusen
    dict(art=OCT, datei="kandidaten_oct/test__DRUSEN-2185112-2.jpeg", pfad="OCT2017/test/DRUSEN/DRUSEN-2185112-2.jpeg",
         label="DRUSEN", befund="Drusen-zahlreich",
         titel="Zahlreiche Drusen unter dem Pigmentepithel (OCT)",
         diagnose="Drusen bei altersabhängiger Makuladegeneration (Früh-/Intermediärstadium)",
         beschreibung=(
             "OCT-B-Scan durch die Makula; die Foveagrube ist in Bildmitte erhalten. Über die gesamte Scanbreite "
             "ist das retinale Pigmentepithel durch zahlreiche, unterschiedlich große, kuppelförmige Erhebungen "
             "wellenförmig angehoben; die Erhebungen sind innen mäßig reflektiv gefüllt und nicht optisch leer. Die "
             "darüberliegenden äußeren Netzhautschichten folgen der Wellenkontur. Intra- oder subretinale "
             "Flüssigkeit ist nicht erkennbar, die Netzhaut ist nicht verdickt."),
         lernhinweise=(
             "Drusen sind extrazelluläre Ablagerungen zwischen Pigmentepithel und Bruch-Membran und Kennzeichen "
             "der frühen bzw. intermediären AMD. Große, konfluierende Drusen erhöhen das Risiko für den Übergang "
             "in eine neovaskuläre oder atrophe Spätform.")),
    dict(art=OCT, datei="kandidaten_oct/test__DRUSEN-4973287-1.jpeg", pfad="OCT2017/test/DRUSEN/DRUSEN-4973287-1.jpeg",
         label="DRUSEN", befund="Drusen-subfoveal",
         titel="Drusen unter der Fovea (OCT)",
         diagnose="Drusen bei altersabhängiger Makuladegeneration (Frühform)",
         beschreibung=(
             "OCT-B-Scan durch die Makula mit erhaltener, schmaler Foveagrube. Unter der Fovea und beidseits "
             "davon ist das Pigmentepithel durch mehrere kleine bis mittelgroße, kuppelförmige Erhebungen "
             "angehoben (Drusen); die größte liegt direkt unterhalb der Fovea. Die inneren Netzhautschichten sind "
             "regelrecht geschichtet, Flüssigkeit ist nicht erkennbar."),
         lernhinweise=(
             "Im Unterschied zur Pigmentepithelabhebung bei CNV sind Drusen meist kleiner, mehrfach, mäßig "
             "reflektiv gefüllt und nicht von intra- oder subretinaler Flüssigkeit begleitet.")),
    dict(art=OCT, datei="kandidaten_oct/test__DRUSEN-4343867-2.jpeg", pfad="OCT2017/test/DRUSEN/DRUSEN-4343867-2.jpeg",
         label="DRUSEN", befund="Drusen",
         titel="Mehrere Drusen in der Makula (OCT)",
         diagnose="Drusen bei altersabhängiger Makuladegeneration",
         beschreibung=(
             "OCT-B-Scan durch die Makula; die Netzhaut liegt im unteren Bilddrittel, darüber der optisch leere "
             "Glaskörperraum mit Bildrauschen. Die Foveagrube ist erhalten. Unter der Fovea und links davon (im "
             "Bild) wölben mehrere kuppelförmige Drusen das Pigmentepithel vor; dazwischen und rechts verläuft das "
             "Pigmentepithel auf normaler Höhe. Zeichen von Flüssigkeit oder Atrophie sind nicht erkennbar."),
         lernhinweise=(
             "Bei Drusen ist die Netzhaut über den Erhebungen intakt geschichtet und die Sehschärfe oft noch gut. "
             "Die OCT dokumentiert Größe und Anzahl und hilft, eine Konversion zur feuchten AMD früh zu erkennen.")),
    # ------------------------------------------------------------------ OCT: normal
    dict(art=OCT, datei="kandidaten_oct/test__NORMAL-1831654-1.jpeg", pfad="OCT2017/test/NORMAL/NORMAL-1831654-1.jpeg",
         label="NORMAL", befund="Normalbefund",
         titel="Normale Makula im OCT",
         diagnose="Normalbefund",
         beschreibung=(
             "OCT-B-Scan durch eine gesunde Makula. In Bildmitte zeigt sich die typische, symmetrische "
             "Foveagrube, in der die inneren Netzhautschichten zum Zentrum hin ausdünnen. Die Schichten sind "
             "regelrecht abgrenzbar: innen die hyperreflektive Nervenfaserschicht, dann abwechselnd hypo- und "
             "hyperreflektive Körner- und plexiforme Schichten, außen die hyperreflektiven Bänder der "
             "Photorezeptoren (Ellipsoidzone) und des Pigmentepithels; darunter die Aderhaut mit körnigem Signal. "
             "Keine Flüssigkeit, keine Drusen, keine Pigmentepithelabhebung."),
         lernhinweise=(
             "Die normale Foveagrube und die durchgehenden äußeren Bänder (Ellipsoidzone, Pigmentepithel) sind die "
             "Referenz für den Vergleich mit pathologischen Scans.")),
    dict(art=OCT, datei="kandidaten_oct/test__NORMAL-1746717-1.jpeg", pfad="OCT2017/test/NORMAL/NORMAL-1746717-1.jpeg",
         label="NORMAL", befund="Normalbefund-Glaskoerpergrenzmembran",
         titel="Normale Makula im OCT mit sichtbarer Glaskörpergrenzmembran",
         diagnose="Normalbefund",
         beschreibung=(
             "OCT-B-Scan durch eine gesunde Makula mit tiefer, regelrecht konfigurierter Foveagrube. Die "
             "Netzhautschichten sind gleichmäßig geschichtet, die äußeren hyperreflektiven Bänder (Ellipsoidzone, "
             "Pigmentepithel) verlaufen durchgehend. Im Glaskörperraum über der Netzhaut ist links oben eine zarte, "
             "bogenförmige Linie zu sehen, vereinbar mit der hinteren Glaskörpergrenzmembran. Keine intra- oder "
             "subretinale Flüssigkeit, keine Drusen."),
         lernhinweise=(
             "Eine (teilweise) hintere Glaskörperabhebung ist ein häufiger altersbedingter Befund ohne "
             "Krankheitswert, solange kein Zug (Traktion) auf die Makula ausgeübt wird.")),
    dict(art=OCT, datei="kandidaten_oct/test__NORMAL-1957379-1.jpeg", pfad="OCT2017/test/NORMAL/NORMAL-1957379-1.jpeg",
         label="NORMAL", befund="Normalbefund-flache-Foveagrube",
         titel="Normale Makula im OCT (flachere Foveagrube)",
         diagnose="Normalbefund",
         beschreibung=(
             "OCT-B-Scan durch eine gesunde Makula. Die Foveagrube ist etwas flacher als in anderen Beispielen, "
             "aber regelrecht zentriert; im Zentrum ist ein kleiner hyperreflektiver Punkt (Foveareflex) sichtbar. "
             "Alle Netzhautschichten sind gleichmäßig abgrenzbar, das Pigmentepithel verläuft glatt ohne "
             "Erhebungen. Keine Zysten, keine subretinale Flüssigkeit."),
         lernhinweise=(
             "Die Tiefe der Foveagrube variiert individuell; entscheidend für den Normalbefund sind regelrechte "
             "Schichtung, fehlende Flüssigkeit und ein glattes Pigmentepithel.")),
    # ------------------------------------------------------------------ Röntgen: bakteriell
    dict(art=CXR, datei="kandidaten_cxr/BACTERIA__person147_bacteria_711.jpeg",
         pfad="chest_xray/test/PNEUMONIA/person147_bacteria_711.jpeg",
         label="PNEUMONIA (Dateiname: bacteria)", befund="Pneumonie-bakteriell-links-Silhouettenzeichen",
         titel="Bakterielle Pneumonie mit Konsolidierung links (Kind)",
         diagnose="Bakterielle Pneumonie mit Konsolidierung im linken Mittel- und Unterfeld (Datensatz-Label: bacteria)",
         beschreibung=(
             "Röntgen-Thorax a.p. eines Kindes, Seitenmarker „R“ auf der rechten Körperseite (links im Bild). Im "
             "linken Mittel- und Unterfeld findet sich eine dichte, homogene Verschattung, deren Oberrand von "
             "medial-kranial nach lateral-kaudal schräg verläuft. Die linke Herzkontur ist darin nicht mehr "
             "abgrenzbar (positives Silhouettenzeichen), was für eine Konsolidierung der herznahen vorderen "
             "Lungenabschnitte (Lingula) spricht; das linke Oberfeld ist belüftet. Die rechte Lunge zeigt eine "
             "vermehrte streifige peribronchiale Zeichnung perihilär und basal ohne flächige Konsolidierung. "
             "Keine Katheter oder Sonden im Bild."),
         lernhinweise=(
             "Das Silhouettenzeichen hilft bei der Lokalisation: Eine Verschattung, die die linke Herzkontur "
             "auslöscht, liegt herznah vorn (Lingula); eine Unterlappenkonsolidierung löscht eher die "
             "Zwerchfellkontur aus. Lobäre Konsolidierungen sprechen im Kindesalter eher für eine bakterielle "
             "Pneumonie (häufig Pneumokokken).")),
    dict(art=CXR, datei="kandidaten_cxr/BACTERIA__person83_bacteria_414.jpeg",
         pfad="chest_xray/test/PNEUMONIA/person83_bacteria_414.jpeg",
         label="PNEUMONIA (Dateiname: bacteria)", befund="Pneumonie-bakteriell-links-ausgedehnt",
         titel="Ausgedehnte bakterielle Pneumonie der linken Lunge (Kind)",
         diagnose=("Bakterielle Pneumonie mit ausgedehnter Konsolidierung links und perihilären Infiltraten rechts "
                   "(Datensatz-Label: bacteria)"),
         beschreibung=(
             "Röntgen-Thorax a.p. eines Kleinkindes, Seitenmarker „R“. Der linke Hemithorax ist im Mittel- und "
             "Unterfeld nahezu vollständig und weitgehend homogen verschattet; linke Herzkontur und linke "
             "Zwerchfellkontur sind nicht abgrenzbar. Basal links sind innerhalb der Verschattung kleine fleckige "
             "Aufhellungen erkennbar, vereinbar mit Restbelüftung bzw. Aerobronchogramm; entlang der lateralen "
             "Thoraxwand bleibt ein schmaler belüfteter Saum. In der rechten Lunge finden sich fleckige, perihilär "
             "betonte Verdichtungen im Mittelfeld. Die Trachea ist mittelständig, das Mediastinum nicht wesentlich "
             "verlagert."),
         lernhinweise=(
             "Bei einer weitgehend verschatteten Thoraxhälfte hilft die Mediastinalposition: Zug zur kranken Seite "
             "spricht für eine Atelektase, Verdrängung zur Gegenseite für einen großen Erguss; bei einer Pneumonie "
             "bleibt das Mediastinum meist mittelständig. Ein parapneumonischer Erguss oder ein Empyem sollte "
             "sonographisch ausgeschlossen werden.")),
    dict(art=CXR, datei="kandidaten_cxr_train/BACTERIA__person362_bacteria_1652.jpeg",
         pfad="chest_xray/train/PNEUMONIA/person362_bacteria_1652.jpeg",
         label="PNEUMONIA (Dateiname: bacteria)", befund="Pneumonie-bakteriell-rechts-basal",
         titel="Bakterielle Pneumonie rechts basal (Kind)",
         diagnose="Bakterielle Pneumonie mit Konsolidierung im rechten Unterfeld (Datensatz-Label: bacteria)",
         beschreibung=(
             "Röntgen-Thorax a.p. eines Kleinkindes, Seitenmarker „R“. Im rechten Unterfeld liegt eine homogene "
             "Verschattung mit scharfer, annähernd horizontal verlaufender Oberkante in Höhe des unteren "
             "Hiluspols; darunter sind die rechte Zwerchfellkuppel und der laterale Recessus nicht abgrenzbar. "
             "Oberhalb davon ist die rechte Lunge belüftet, mit vermehrter streifiger Zeichnung perihilär. Links "
             "besteht eine vermehrte, fleckig-streifige Zeichnung perihilär und im Mittelfeld ohne flächige "
             "Konsolidierung. Die scharfe Oberkante spricht für eine durch einen Lappenspalt begrenzte (lobäre) "
             "Konsolidierung; ein begleitender Pleuraerguss ist auf dieser Einzelaufnahme nicht sicher "
             "auszuschließen."),
         lernhinweise=(
             "Eine ausgelöschte Zwerchfellkontur bei erhaltener Herzkontur spricht für eine Unterlappenbeteiligung, "
             "eine ausgelöschte rechte Herzkontur für den Mittellappen. Zur Abgrenzung Konsolidierung gegen Erguss "
             "eignet sich bei Kindern die Sonographie ohne Strahlenbelastung.")),
    # ------------------------------------------------------------------ Röntgen: viral
    dict(art=CXR, datei="kandidaten_cxr/VIRUS__person15_virus_46.jpeg",
         pfad="chest_xray/test/PNEUMONIA/person15_virus_46.jpeg",
         label="PNEUMONIA (Dateiname: virus)", befund="Pneumonie-viral-interstitiell-beidseits",
         titel="Virale Pneumonie mit beidseitiger interstitieller Zeichnungsvermehrung (Kind)",
         diagnose="Virale Pneumonie (Datensatz-Label: virus)",
         beschreibung=(
             "Röntgen-Thorax a.p. eines Kleinkindes, Seitenmarker „R“. Beide Lungen zeigen eine diffuse, "
             "weitgehend symmetrische retikulonoduläre bzw. streifig-fleckige Zeichnungsvermehrung, perihilär und "
             "in den Unterfeldern betont, mit verdickten, unscharf begrenzten Bronchialwänden (peribronchiale "
             "Verdichtungen). Eine lappenbegrenzte Konsolidierung fehlt. Die Lungen sind gut belüftet, die "
             "Zwerchfellkuppeln stehen eher tief. Herz und Mediastinum sind altersentsprechend konfiguriert; "
             "keine Fremdmaterialien."),
         lernhinweise=(
             "Virale Atemwegsinfektionen im Kindesalter (z. B. RSV) zeigen typischerweise beidseitige perihiläre, "
             "peribronchiale Verdichtungen und Überblähung; lobäre Konsolidierungen sprechen eher für eine "
             "bakterielle Ursache. Die radiologische Unterscheidung ist jedoch unsicher und ersetzt nicht die "
             "klinische Beurteilung.")),
    dict(art=CXR, datei="kandidaten_cxr/VIRUS__person20_virus_51.jpeg",
         pfad="chest_xray/test/PNEUMONIA/person20_virus_51.jpeg",
         label="PNEUMONIA (Dateiname: virus)", befund="Pneumonie-viral-perihilaer",
         titel="Virale Pneumonie mit perihilären peribronchialen Verdichtungen (Kind)",
         diagnose="Virale Pneumonie (Datensatz-Label: virus)",
         beschreibung=(
             "Röntgen-Thorax a.p. eines Kindes, Seitenmarker „R“. Beidseits ziehen streifige und fleckige, "
             "unscharfe Verdichtungen von den Hili strahlenförmig in die Mittel- und Unterfelder; die "
             "Bronchialwände wirken verdickt, die Hili unscharf und verplumpt. Eine lappenbegrenzte Konsolidierung "
             "besteht nicht: Herz- und Zwerchfellkonturen sind beidseits scharf abgrenzbar, die Recessus frei. "
             "Keine Fremdmaterialien im Bild."),
         lernhinweise=(
             "Ein perihilär-peribronchiales Muster mit erhaltenen Organkonturen spricht eher für eine virale "
             "Infektion oder Bronchiolitis. Bei unkomplizierter ambulant erworbener Pneumonie im Kindesalter ist "
             "eine Röntgenaufnahme nicht routinemäßig erforderlich.")),
    # ------------------------------------------------------------------ Röntgen: normal
    dict(art=CXR, datei="kandidaten_cxr/NORMAL__IM-0101-0001.jpeg", pfad="chest_xray/test/NORMAL/IM-0101-0001.jpeg",
         label="NORMAL", befund="Normalbefund-Kleinkind",
         titel="Normaler Röntgen-Thorax eines Kleinkindes",
         diagnose="Normalbefund",
         beschreibung=(
             "Röntgen-Thorax a.p. eines Kleinkindes, Seitenmarker „R“. Beide Lungen sind seitengleich belüftet "
             "mit regelrechter, zur Peripherie hin abnehmender Gefäßzeichnung; keine Verschattungen. Herz und "
             "Mediastinum sind mittelständig und altersentsprechend groß, die Herzkonturen und beide "
             "Zwerchfellkuppeln scharf abgrenzbar, die Recessus frei. Schultergürtel und Rippen ohne Befund."),
         lernhinweise=(
             "Beim Kleinkind gelten andere Normwerte als beim Erwachsenen: Der Herz-Thorax-Quotient darf bis etwa "
             "0,6 betragen, und der Thymus kann das obere Mediastinum verbreitern. Auf der a.p.-Aufnahme wirkt das "
             "Herz zusätzlich größer.")),
    dict(art=CXR, datei="kandidaten_cxr/NORMAL__IM-0099-0001.jpeg", pfad="chest_xray/test/NORMAL/IM-0099-0001.jpeg",
         label="NORMAL", befund="Normalbefund-Kleinkind",
         titel="Normaler Röntgen-Thorax eines Kleinkindes (2)",
         diagnose="Normalbefund",
         beschreibung=(
             "Röntgen-Thorax a.p. eines Kleinkindes, Seitenmarker „R“ am oberen Bildrand angeschnitten. Die Lungen "
             "sind seitengleich und gut belüftet, die Gefäßzeichnung ist regelrecht und nicht vermehrt; keine "
             "Konsolidierung, kein Erguss. Herz und Mediastinum sind mittelständig und altersentsprechend "
             "konfiguriert, Herz- und Zwerchfellkonturen scharf, die Recessus beidseits frei. Unter dem linken "
             "Zwerchfell Darmgas im Oberbauch; Schultergürtel und Rippen ohne Auffälligkeiten."),
         lernhinweise=(
             "Auch beim Normalbefund systematisch befunden: Technik (Projektion, Rotation, Inspirationstiefe), "
             "Lungen, Hili, Herz/Mediastinum, Zwerchfell/Recessus, Skelett und Weichteile.")),
    dict(art=CXR, datei="kandidaten_cxr/NORMAL__IM-0037-0001.jpeg", pfad="chest_xray/test/NORMAL/IM-0037-0001.jpeg",
         label="NORMAL", befund="Normalbefund-Kind",
         titel="Normaler Röntgen-Thorax eines Kindes",
         diagnose="Normalbefund",
         beschreibung=(
             "Röntgen-Thorax eines Kindes (Projektion laut Datensatz a.p.), Seitenmarker „R“. Die Lungen sind "
             "beidseits gut belüftet mit regelrechter, zarter Gefäßzeichnung; die Hili sind normal konfiguriert. "
             "Keine Verschattungen, keine Ergüsse, die Recessus sind spitz und frei. Herz normal groß, "
             "Mediastinum mittelständig, Trachea zentral. Die Zwerchfellkuppeln sind glatt begrenzt, unter der "
             "linken Kuppel die Magenblase. Knöcherner Thorax unauffällig."),
         lernhinweise=(
             "Scharfe Herz- und Zwerchfellkonturen schließen eine angrenzende Konsolidierung weitgehend aus "
             "(Silhouettenzeichen) – der Normalbefund ist die wichtigste Vergleichsgrundlage für pathologische "
             "Aufnahmen.")),
]

URHEBER = "Daniel Kermany, Kang Zhang, Michael Goldbaum (University of California San Diego)"
ZITATION = ("Kermany DS, Goldbaum M, Cai W, et al. Identifying Medical Diagnoses and Treatable Diseases by "
            "Image-Based Deep Learning. Cell. 2018;172(5):1122-1131.e9. doi:10.1016/j.cell.2018.02.010. "
            "Datensatz: Kermany D, Zhang K, Goldbaum M. Labeled Optical Coherence Tomography (OCT) and Chest X-Ray "
            "Images for Classification. Mendeley Data, Version 2, 2018. doi:10.17632/rscbjbr9sj.2")
NAMENSNENNUNG = "Bild: Kermany D, Zhang K, Goldbaum M, Mendeley Data (2018), doi:10.17632/rscbjbr9sj.2, CC BY 4.0"
GEPRUEFT = "Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"


def build():
    man = kt.Manifest(KEY)
    for a in AUSWAHL:
        src = RAW / a["datei"]
        im = Image.open(src)
        assert im.format == "JPEG" and max(im.size) <= 2048, (src, im.format, im.size)
        name = Path(a["pfad"]).name
        stem = Path(name).stem
        ziel = STAGE / f"{KEY}_{stem}_{a['befund']}.jpg"
        shutil.copyfile(src, ziel)                       # Original-JPEG bytegleich übernehmen
        groesse = f"{im.size[0]} × {im.size[1]} px"
        if a["art"] == OCT:
            pid = stem.split("-")[1]
            felder = dict(
                fachgebiet="Augenheilkunde",
                modalitaet="Optische Kohärenztomographie (OCT) der Makula, B-Scan (Schnittbild)",
                modalitaet_kurz="OCT-Netzhaut",
                koerperregion="Auge – Netzhaut (Makula)",
                patient=f"unbekannt (Alter und Geschlecht nicht angegeben; randomisierte Patienten-ID {pid})",
                label_original=f"{a['label']} (Ordner OCT2017/test/{a['label']})",
                original_id=f"{name} (Schema: Diagnose-randomisierte Patienten-ID-Bildnummer)",
                original_url=f"{ZIP_URL}#OCT2017.tar.gz/{a['pfad']}",
                hinweise=("Diagnose-Label aus dem Datensatz (Ordnername); laut Datensatzbeschreibung validierte "
                          "Bilder aus dem Testsplit. Seitenangaben (rechtes/linkes Auge, nasal/temporal) sind im "
                          "Datensatz nicht enthalten; 'links/rechts' in der Beschreibung bezieht sich auf das Bild. "
                          "Weiße Randkeile einzelner Bilder stammen aus dem Originalexport."),
            )
        else:
            felder = dict(
                fachgebiet="Pädiatrie",
                modalitaet="Röntgen-Thorax a.p. (anterior-posterior) beim Kind",
                modalitaet_kurz="Roentgen-Thorax",
                koerperregion="Thorax",
                patient="Kind (Altersgruppe 1–5 Jahre laut Originalpublikation), Geschlecht unbekannt",
                label_original=f"{a['label']} (Ordner {str(Path(a['pfad']).parent)})",
                original_id=name,
                original_url=f"{ZIP_URL}#ChestXRay2017.zip/{a['pfad']}",
                hinweise=("Projektion laut Originalpublikation anterior-posterior; Einzelalter nicht bekannt. Die "
                          "Einordnung bakteriell/viral stammt aus dem Datensatz (klinische Zuordnung, der Erreger "
                          "ist im Bild nicht ablesbar). Im Bild nur Seitenmarker 'R' und Skalenstriche am Rand, "
                          "keine Patientendaten; Bilder mit eingebrannter Study-ID wurden ausgeschlossen."),
            )
        man.add(
            quelle_key=KEY,
            staging_datei=str(ziel),
            befund_kurz=a["befund"],
            titel=a["titel"],
            diagnose=a["diagnose"],
            beschreibung=a["beschreibung"],
            lernhinweise=a["lernhinweise"],
            datensatz_url=DATENSATZ_URL,
            lizenz="CC BY 4.0",
            lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"],
            urheber=URHEBER,
            namensnennung=NAMENSNENNUNG,
            zitation=ZITATION,
            bearbeitung=f"unverändert (Original-JPEG, {groesse}, 8 bit Graustufen)",
            geprueft=GEPRUEFT,
            **felder,
        )
        print("OK", ziel.name)
    print("Einträge:", len(man.entries()))



# =========================================================================== VIELFALT 15.12.2026
# Erweiterung nach Nachtrag „Vielfalt“: weitere, verschiedene Patientinnen/Patienten je Klasse, ausschließlich
# aus den bereits extrahierten Test-Kandidaten (raw/Kermany/kandidaten_oct, kandidaten_cxr; je Patient ein Bild).
# Bestehende Einträge (AUSWAHL) bleiben unverändert; bei ihnen wird nur das Feld „vielfalt“ ergänzt.
#     python3 -I Kermany.py vielfalt_sheets   # Kontaktbögen je Klasse (12 Kacheln, Dateiname in jeder Kachel)
#     python3 -I Kermany.py vielfalt          # neue Einträge + Feld „vielfalt“ (idempotent)
# Vollständiger Neuaufbau: erst „build“, dann „vielfalt“.
V_GESPERRT = ("person1610_", "person1616_", "person1635_", "person1656_", "person1664_")   # eingebrannte Study-ID


def _patient(dateiname: str) -> str:
    n = dateiname.split("__")[-1]
    if n.startswith(("CNV", "DME", "DRUSEN", "NORMAL-")):
        return n.split("-")[1]
    if n.startswith("person"):
        return n.split("_")[0]
    return "-".join(n.split("-")[:2])                      # IM-0101-0001.jpeg / NORMAL2-IM-...


def vielfalt_kandidaten() -> dict:
    alt = {_patient(Path(a["datei"]).name) for a in AUSWAHL}
    out = {}
    for d, klassen in ((KAND_OCT, ("CNV", "DME", "DRUSEN", "NORMAL")), (KAND_CXR, ("BACTERIA", "VIRUS", "NORMAL"))):
        for k in klassen:
            if d == KAND_OCT:
                files = sorted(p for p in d.iterdir() if p.name.split("__")[-1].startswith(k + "-"))
            else:
                files = sorted(p for p in d.iterdir() if p.name.startswith(k + "__"))
            files = [p for p in files if _patient(p.name) not in alt and not p.name.split("__")[-1].startswith(V_GESPERRT)]
            out[f"{d.name}_{k}"] = files[::3][:12]
    return out


def vielfalt_sheets():
    INTERN.mkdir(parents=True, exist_ok=True)
    for g, files in vielfalt_kandidaten().items():
        out = INTERN / f"vielfalt_{g}.jpg"
        kt.contact_sheet(files, out, cols=4, cell=330,
                         labels=[f"{p.name.split('__')[-1][:34]} {Image.open(p).size}" for p in files])
        print(out, len(files))

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    {"chest": chest, "oct": oct_, "sheets": sheets, "build": build,
     "vielfalt_sheets": vielfalt_sheets, "vielfalt": lambda: vielfalt()}[cmd]()
