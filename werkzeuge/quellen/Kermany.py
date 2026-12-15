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


GEPRUEFT_BOGEN = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"
# Feste Auswahl (Sichtung: _intern/vielfalt_kandidaten_*.jpg und vergrößert vielfalt_zoom_*.jpg); 15 neue Patienten.
AUSWAHL_VIELFALT = [
    dict(art=OCT, datei="kandidaten_oct/test__CNV-412653-1.jpeg", pfad="OCT2017/test/CNV/CNV-412653-1.jpeg",
         label="CNV", befund="CNV-PED-mit-seroeser-Abhebung",
         titel="Choroidale Neovaskularisation mit Pigmentepithelabhebung und seröser Abhebung (OCT)",
         diagnose="Choroidale Neovaskularisation (CNV), z. B. bei neovaskulärer altersabhängiger Makuladegeneration",
         beschreibung="OCT-B-Scan (Schnittbild, breites Scanfeld) durch die Makula. In der Bildmitte eine kuppelförmige Abhebung des retinalen Pigmentepithels mit inhomogen reflektierendem Inhalt (fibrovaskuläre Pigmentepithelabhebung); links daneben eine flache, optisch leere (schwarze) Abhebung unter der Netzhaut bzw. dem Pigmentepithel. Die darüberliegende Netzhaut ist vorgewölbt, die Foveagrube verstrichen. Unter der Läsion ist das Aderhautsignal abgeschwächt.",
         lernhinweise="Bei der neovaskulären AMD zeigt die OCT neben Flüssigkeit oft Pigmentepithelabhebungen: fibrovaskulär (inhomogen, mittelhell) oder serös (optisch leer). Flüssigkeit unter der Netzhaut oder dem Pigmentepithel spricht für Aktivität und ist ein Kriterium für die Anti-VEGF-Therapie.",
         vielfalt="Mischbild aus fibrovaskulärer und seröser Abhebung im breiten Scanfeld (768 px) – im Archiv daneben CNV mit Zysten, mit subretinaler Flüssigkeit und mit isolierter Pigmentepithelabhebung."),
    dict(art=OCT, datei="kandidaten_oct/test__CNV-3300060-1.jpeg", pfad="OCT2017/test/CNV/CNV-3300060-1.jpeg",
         label="CNV", befund="CNV-Zysten-subretinale-Fluessigkeit-Schatten",
         titel="Aktive CNV mit Zysten, subretinaler Flüssigkeit und Signalschatten (OCT)",
         diagnose="Choroidale Neovaskularisation (CNV), exsudativ",
         beschreibung="Leicht schräg verlaufender OCT-B-Scan durch die Makula (weißer Randkeil oben aus dem Originalexport). Zentral mehrere rundliche, optisch leere intraretinale Zysten mit Vorwölbung der Netzhaut; darunter eine spitzgipflige Abhebung des Pigmentepithels mit dahinter liegendem, senkrechtem Signalschatten. Rechts davon eine linsenförmige, optisch leere subretinale Flüssigkeitsansammlung. Über der Netzhaut ist rechts eine feine Glaskörpergrenzmembran zu sehen.",
         lernhinweise="Intraretinale Zysten, subretinale Flüssigkeit und Pigmentepithelabhebung können gleichzeitig vorkommen – alle drei werden in der Verlaufskontrolle unter Anti-VEGF-Therapie getrennt beurteilt. Senkrechte Signalschatten entstehen hinter stark reflektierendem Material (z. B. Blut, Pigment, Fibrose).",
         vielfalt="Kombination aller drei Exsudationszeichen (Zysten, subretinale Flüssigkeit, spitzgipflige PED) mit deutlichem Signalschatten – vielgestaltigster CNV-Befund im Archiv."),
    dict(art=OCT, datei="kandidaten_oct/test__DME-6151003-1.jpeg", pfad="OCT2017/test/DME/DME-6151003-1.jpeg",
         label="DME", befund="Diabetisches-Makulaoedem-diskret",
         titel="Diskretes diabetisches Makulaödem (OCT)",
         diagnose="Diabetisches Makulaödem (DME), geringe Ausprägung",
         beschreibung="OCT-B-Scan (breites Scanfeld) durch die Makula; am rechten Bildrand steigt die Netzhaut zum Sehnervenkopf an. Die Foveagrube ist erhalten, unmittelbar unter bzw. neben der Fovea liegt nur ein kleiner, flacher, optisch leerer Flüssigkeitsspalt in der äußeren Netzhaut; die Netzhaut ist allenfalls gering verdickt. Links oben ist die Glaskörpergrenzmembran als feine Linie abgehoben. Laut Datensatz-Label diabetisches Makulaödem.",
         lernhinweise="Frühe Makulaödeme sind diskret – kleine Flüssigkeitsräume nahe der Fovea genügen, wenn sie zentral liegen (zentrumsbeteiligendes DME). Die OCT erlaubt die Messung der zentralen Netzhautdicke und ist Grundlage für Therapieentscheidung und Verlauf.",
         vielfalt="Geringste Ausprägung der DME-Gruppe (kleiner fovealer Flüssigkeitsspalt bei erhaltener Foveagrube) – Gegenpol zu den ausgeprägt zystoiden Ödemen im Archiv."),
    dict(art=OCT, datei="kandidaten_oct/test__DME-1102486-4.jpeg", pfad="OCT2017/test/DME/DME-1102486-4.jpeg",
         label="DME", befund="Diabetisches-Makulaoedem-zeltfoermig",
         titel="Zystoides Makulaödem mit zeltförmiger Vorwölbung der Fovea (OCT)",
         diagnose="Diabetisches Makulaödem (DME), zystoid",
         beschreibung="OCT-B-Scan (breites Scanfeld) durch die Makula. Die Fovea ist zeltförmig nach innen vorgewölbt; darunter liegen große, durch feine Septen getrennte, optisch leere zystoide Räume, die fast die gesamte Netzhautdicke einnehmen, seitlich kleinere Zysten. Die Netzhaut ist zentral stark verdickt, die normale Foveagrube aufgehoben; das Pigmentepithel verläuft glatt. Bildrauschen im Glaskörperraum.",
         lernhinweise="Eine spitz-zeltförmige Konfiguration der Fovea kann auf zusätzliche Zugkräfte des Glaskörpers (vitreomakuläre Traktion) hinweisen – dann ist neben Anti-VEGF-Therapie ggf. eine Vitrektomie zu erwägen. Differenzialdiagnosen des zystoiden Ödems: Venenverschluss, postoperatives Ödem (Irvine-Gass), Uveitis.",
         vielfalt="Zeltförmig vorgewölbte Fovea mit großen septierten Zysten – andere Form als das breitbasige zystoide Ödem und das Ödem mit harten Exsudaten im Archiv."),
    dict(art=OCT, datei="kandidaten_oct/test__DRUSEN-6193297-3.jpeg", pfad="OCT2017/test/DRUSEN/DRUSEN-6193297-3.jpeg",
         label="DRUSEN", befund="Drusen-gross-kuppelfoermig",
         titel="Große, kuppelförmige Drusen beidseits der Fovea (OCT)",
         diagnose="Drusen (frühe/intermediäre altersabhängige Makuladegeneration)",
         beschreibung="OCT-B-Scan durch die Makula. Beidseits der erhaltenen, etwas flachen Foveagrube mehrere mittelgroße bis große, kuppelförmige Vorwölbungen des retinalen Pigmentepithels mit mittelhellem Inhalt (Drusen), die größten links der Fovea. Die darüberliegenden Netzhautschichten sind leicht angehoben, intra- oder subretinale Flüssigkeit fehlt. Weiße Randkeile stammen aus dem Originalexport.",
         lernhinweise="Große Drusen (> 125 µm) kennzeichnen die intermediäre AMD und erhöhen das Risiko für eine Spätform (geografische Atrophie oder CNV). Fehlende Flüssigkeit unterscheidet Drusen von der exsudativen AMD.",
         vielfalt="Größte und zahlreichste Drusen der Gruppe, verteilt auf beide Seiten der Fovea – im Vergleich zu den einzelnen bzw. subfovealen Drusen im Archiv."),
    dict(art=OCT, datei="kandidaten_oct/test__DRUSEN-8117834-1.jpeg", pfad="OCT2017/test/DRUSEN/DRUSEN-8117834-1.jpeg",
         label="DRUSEN", befund="Drusen-klein-Reihe",
         titel="Reihe kleiner Drusen bei tiefer Foveagrube (OCT)",
         diagnose="Drusen (frühe altersabhängige Makuladegeneration)",
         beschreibung="OCT-B-Scan durch die Makula mit regelrechter, tiefer Foveagrube. Unter und beidseits der Fovea eine Reihe von vier bis fünf kleinen bis mittelgroßen, flach-kuppelförmigen Vorwölbungen des Pigmentepithels (Drusen). Die inneren Netzhautschichten sind unauffällig, keine Flüssigkeit; die Aderhaut darunter ist gut abgrenzbar.",
         lernhinweise="Kleine bis mittelgroße Drusen ohne Pigmentveränderungen entsprechen meist einer frühen AMD; Kontrollen und Amsler-Test zur Selbstkontrolle. Drusen liegen zwischen Pigmentepithel und Bruch-Membran.",
         vielfalt="Kleine, perlschnurartig aufgereihte Drusen bei sonst normaler, tiefer Foveagrube – geringste Ausprägung der Drusen-Gruppe."),
    dict(art=OCT, datei="kandidaten_oct/test__NORMAL-12494-3.jpeg", pfad="OCT2017/test/NORMAL/NORMAL-12494-3.jpeg",
         label="NORMAL", befund="Normalbefund-breites-Scanfeld",
         titel="Normale Makula im breiten Scanfeld (OCT)",
         diagnose="Normalbefund",
         beschreibung="OCT-B-Scan mit breitem Scanfeld (768 px) durch die Makula. Die Foveagrube ist regelrecht ausgebildet, die Netzhautschichten sind gleichmäßig geschichtet und nach außen hin dicker; Pigmentepithel und Ellipsoidzone verlaufen als durchgehende helle Bänder. Keine Flüssigkeit, keine Drusen. Einzelne senkrechte Schattenstreifen entstehen hinter Netzhautgefäßen.",
         lernhinweise="Senkrechte Schattenstreifen hinter Netzhautgefäßen sind normal und kein Befund. Im breiteren Scanfeld lässt sich die Netzhautdicke über die gesamte Makula vergleichen.",
         vielfalt="Normalbefund im breiten Scanfeld (768 statt 512 px) – zeigt mehr Umgebung der Fovea als die übrigen Normalbefunde."),
    dict(art=OCT, datei="kandidaten_oct/test__NORMAL-348347-1.jpeg", pfad="OCT2017/test/NORMAL/NORMAL-348347-1.jpeg",
         label="NORMAL", befund="Normalbefund-tiefe-Foveagrube",
         titel="Normale Makula mit tiefer Foveagrube (OCT)",
         diagnose="Normalbefund",
         beschreibung="OCT-B-Scan durch die Makula mit tiefer, V-förmiger Foveagrube. Die Netzhautschichten sind regelrecht differenziert und zur Fovea hin verschmälert; Pigmentepithel und äußere Netzhautbänder verlaufen glatt und durchgehend. Keine Flüssigkeit, keine Drusen, keine Abhebungen.",
         lernhinweise="Die Tiefe der Foveagrube variiert individuell; eine tiefe Grube mit glatten äußeren Bändern ist typisch für eine gesunde Makula. Diese Aufnahme eignet sich als direkter Vergleich zu Ödem- und Drusen-Bildern.",
         vielfalt="Besonders tiefe, V-förmige Foveagrube – Gegenpol zum Normalbefund mit flacher Foveagrube."),
    dict(art=CXR, datei="kandidaten_cxr/BACTERIA__person126_bacteria_599.jpeg", pfad="chest_xray/test/PNEUMONIA/person126_bacteria_599.jpeg",
         label="PNEUMONIA (Dateiname: bacteria)", befund="Pneumonie-bakteriell-rechts-Oberfeld",
         titel="Bakterielle Pneumonie rechts im Ober- und Mittelfeld (Kind)",
         diagnose="Bakterielle Pneumonie (Lobärpneumonie rechts)",
         beschreibung="Anterior-posteriore Thoraxaufnahme eines Kleinkindes, Seitenmarker 'R' oben links. Das rechte Ober- und Mittelfeld ist flächig verschattet; die Verdichtung reicht bis an das Mediastinum, während das rechte Unterfeld lateral belüftet bleibt. Die linke Lunge ist überwiegend belüftet. Am Bildrand Skalenstriche, keine Patientendaten.",
         lernhinweise="Lappenbegrenzte, dichte Verschattungen sprechen für eine bakterielle Lobärpneumonie (häufig Pneumokokken); beim Kind kann eine Oberlappenpneumonie auch eine Pseudoraumforderung vortäuschen ('round pneumonia'). Die Zuordnung bakteriell/viral stammt aus dem Datensatz.",
         vielfalt="Rechtsseitige Ober-/Mittelfeld-Pneumonie – die übrigen bakteriellen Pneumonien im Archiv liegen links bzw. rechts basal."),
    dict(art=CXR, datei="kandidaten_cxr/BACTERIA__person111_bacteria_535.jpeg", pfad="chest_xray/test/PNEUMONIA/person111_bacteria_535.jpeg",
         label="PNEUMONIA (Dateiname: bacteria)", befund="Pneumonie-bakteriell-links-Oberfeld",
         titel="Bakterielle Pneumonie im linken Oberfeld (Kind)",
         diagnose="Bakterielle Pneumonie links (Oberfeld)",
         beschreibung="Anterior-posteriore Thoraxaufnahme eines Kleinkindes, Seitenmarker 'R' oben links. Das linke Oberfeld ist im Seitenvergleich deutlich dichter verschattet als das rechte, die Verdichtung reicht bis an den oberen linken Herzrand. Rechte Lunge belüftet, Zwerchfelle abgrenzbar. Querformatige Aufnahme mit Skalenstrichen am Rand.",
         lernhinweise="Oberlappenpneumonien liegen oberhalb des Herzens und lassen den linken Herzrand oft teilweise verschwinden (Silhouettenzeichen der Lingula). Seitenvergleich der Transparenz ist beim Kind besonders wichtig, weil Thymus und Rotation das Bild verändern.",
         vielfalt="Linksseitige Oberfeld-Pneumonie – die beiden anderen linksseitigen Fälle betreffen das Unterfeld bzw. die ganze Lunge."),
    dict(art=CXR, datei="kandidaten_cxr/BACTERIA__person139_bacteria_663.jpeg", pfad="chest_xray/test/PNEUMONIA/person139_bacteria_663.jpeg",
         label="PNEUMONIA (Dateiname: bacteria)", befund="Pneumonie-bakteriell-ausgedehnt-Sonde",
         titel="Ausgedehnte bakterielle Pneumonie mit liegender Sonde (Kind)",
         diagnose="Bakterielle Pneumonie (ausgedehnt, rechts betont)",
         beschreibung="Anterior-posteriore Thoraxaufnahme eines Kleinkindes, Seitenmarker 'R' oben links, Halteklammern an beiden Schultern. Ausgedehnte, dichte Verschattung im rechten Ober- und Mittelfeld bis an das Mediastinum, die Herz- und Mediastinalkonturen verwischt; auch links parahilär Verdichtungen. In der Mittellinie verläuft ein Schlauch (Sonde bzw. Tubus) nach kaudal. Das rechte Unterfeld ist lateral belüftet; im linken Oberbauch Magenluft.",
         lernhinweise="Liegende Sonden oder Tuben weisen auf ein schwerer krankes Kind hin; ihre Lage gehört in jede Befundung. Ausgedehnte Konsolidierungen mit verwischten Herzrändern sind typisch für bakterielle Pneumonien; ein Pleuraerguss/Empyem sollte sonographisch ausgeschlossen werden.",
         vielfalt="Schwerster, ausgedehntester Befall der bakteriellen Gruppe mit Fremdmaterial (Sonde/Tubus, Halteklammern) – Variante eines stationär behandelten Kindes."),
    dict(art=CXR, datei="kandidaten_cxr/VIRUS__person1667_virus_2881.jpeg", pfad="chest_xray/test/PNEUMONIA/person1667_virus_2881.jpeg",
         label="PNEUMONIA (Dateiname: virus)", befund="Pneumonie-viral-Ueberblaehung",
         titel="Virale Pneumonie mit Überblähung und perihilären Streifen (Kind)",
         diagnose="Virale Pneumonie",
         beschreibung="Anterior-posteriore Thoraxaufnahme eines Kleinkindes, Seitenmarker 'R' oben links. Beide Lungen sind überbläht mit tief stehenden, abgeflachten Zwerchfellen; von beiden Hili strahlen streifige, peribronchiale Verdichtungen in die Lungen aus. Keine lappenbegrenzte Konsolidierung, Herz normal groß. Am Rand Skalenstriche.",
         lernhinweise="Virale Infektionen der unteren Atemwege (z. B. RSV-Bronchiolitis) zeigen typischerweise Überblähung, peribronchiale Verdickung und streifige perihiläre Zeichnung statt Lobärverschattung. Die Zuordnung viral stammt aus dem Datensatz.",
         vielfalt="Deutliche Überblähung als Leitbefund neben der perihilären Zeichnung – die anderen viralen Fälle zeigen vor allem interstitielle bzw. perihiläre Verdichtungen ohne ausgeprägte Überblähung."),
    dict(art=CXR, datei="kandidaten_cxr/VIRUS__person37_virus_82.jpeg", pfad="chest_xray/test/PNEUMONIA/person37_virus_82.jpeg",
         label="PNEUMONIA (Dateiname: virus)", befund="Pneumonie-viral-perihilaer-beidseits",
         titel="Virale Pneumonie mit beidseitigen perihilären Verdichtungen (Kind)",
         diagnose="Virale Pneumonie",
         beschreibung="Anterior-posteriore Thoraxaufnahme eines Kleinkindes, Seitenmarker 'R' oben links. Beidseits perihilär und in den Unterfeldern unscharfe, streifig-fleckige Verdichtungen, links etwas betont; die Herzränder sind teilweise unscharf. Keine dichte Lobärverschattung, Zwerchfelle abgrenzbar. Am Rand Skalenstriche.",
         lernhinweise="Beidseitige, unscharfe perihiläre Verdichtungen sind typisch für virale Pneumonien und Bronchiolitiden; eine bakterielle Superinfektion ist im Röntgenbild nicht sicher auszuschließen. Klinik (Fieber, Auskultation, Sauerstoffbedarf) bleibt entscheidend.",
         vielfalt="Beidseitiger, in die Unterfelder reichender Befall mit unscharfen Herzrändern – ausgedehnter als der rein perihiläre virale Fall im Archiv."),
    dict(art=CXR, datei="kandidaten_cxr/NORMAL__IM-0006-0001.jpeg", pfad="chest_xray/test/NORMAL/IM-0006-0001.jpeg",
         label="NORMAL", befund="Normalbefund-Kind-gute-Inspiration",
         titel="Normaler Röntgen-Thorax eines Kindes in guter Inspiration",
         diagnose="Normalbefund",
         beschreibung="Anterior-posteriore Thoraxaufnahme eines Kindes in guter Inspiration. Beide Lungen sind gleichmäßig belüftet mit zarter Gefäßzeichnung, keine Verdichtungen. Herz und Mediastinum normal konfiguriert, Herz- und Zwerchfellkonturen scharf, Randwinkel frei; die Klavikulae stehen symmetrisch.",
         lernhinweise="Gute Inspiration (Zwerchfell etwa auf Höhe der 9.–10. dorsalen Rippe) und fehlende Rotation (symmetrische Klavikulae) sind Voraussetzung für die Beurteilung von Herzgröße und Lungentransparenz beim Kind.",
         vielfalt="Normalbefund eines älteren, kooperativen Kindes mit tiefer Inspiration – die übrigen Normalbefunde stammen von Kleinkindern."),
    dict(art=CXR, datei="kandidaten_cxr/NORMAL__NORMAL2-IM-0323-0001.jpeg", pfad="chest_xray/test/NORMAL/NORMAL2-IM-0323-0001.jpeg",
         label="NORMAL", befund="Normalbefund-Kleinkind-Hochformat",
         titel="Normaler Röntgen-Thorax eines Kleinkindes (Hochformat)",
         diagnose="Normalbefund",
         beschreibung="Anterior-posteriore Thoraxaufnahme eines Kleinkindes im Hochformat mit Hals- und Oberbauchanteilen, Seitenmarker 'R' links im Bild. Beide Lungen sind regelrecht belüftet, die Gefäßzeichnung ist zart, keine Verdichtungen. Herz normal groß, Mediastinum schlank, Zwerchfelle glatt, Randwinkel frei.",
         lernhinweise="Beim Kleinkind sind ein relativ breites Mediastinum (Thymus) und ein Herz-Thorax-Quotient bis etwa 0,6 noch normal. Normalbefunde verschiedener Altersstufen helfen, altersabhängige Proportionen zu lernen.",
         vielfalt="Kleinkind im Hochformat mit größerem Bildausschnitt (Hals bis Oberbauch) – Ergänzung zu den querformatigen Kleinkind-Normalbefunden."),
]

VIELFALT_ALT = {
    "CNV-1784116-1": "Typischer Fall der aktiven CNV: fibrovaskuläre subretinale Läsion mit intraretinalen Zysten – daneben Varianten mit subretinaler Flüssigkeit, isolierter bzw. gemischter Pigmentepithelabhebung.",
    "CNV-1731375-1": "Subretinale Flüssigkeit als Leitbefund der CNV – Gegenstück zu den Fällen mit Zysten oder Pigmentepithelabhebung.",
    "CNV-1997439-4": "Pigmentepithelabhebung als Leitbefund der CNV ohne ausgeprägte Zysten.",
    "DME-5072525-1": "Ausgeprägtes, breitbasiges zystoides Makulaödem – im Archiv daneben diskretes, zeltförmiges und exsudatreiches DME.",
    "DME-3064922-1": "DME mit hyperreflektiven Herden (harte Exsudate) als Leitbefund.",
    "DME-1479682-1": "DME mit einer zentralen Zyste – mittlere Ausprägung zwischen diskretem und ausgeprägt zystoidem Ödem.",
    "DRUSEN-2185112-2": "Zahlreiche Drusen unter dem Pigmentepithel – im Archiv daneben große kuppelförmige, subfoveale und kleine, aufgereihte Drusen.",
    "DRUSEN-4973287-1": "Drusen direkt unter der Fovea (subfoveal).",
    "DRUSEN-4343867-2": "Mehrere Drusen in der Makula, mittlere Ausprägung.",
    "NORMAL-1831654-1": "Typische normale Makula als Referenzbild.",
    "NORMAL-1746717-1": "Normalbefund mit sichtbarer Glaskörpergrenzmembran (normale Variante).",
    "NORMAL-1957379-1": "Normalbefund mit flacher Foveagrube – Gegenpol zur tiefen, V-förmigen Foveagrube.",
    "person147_bacteria_711": "Bakterielle Pneumonie links mit Silhouettenzeichen am Herzrand.",
    "person83_bacteria_414": "Ausgedehnte bakterielle Pneumonie der gesamten linken Lunge.",
    "person362_bacteria_1652": "Bakterielle Pneumonie rechts basal – im Archiv daneben rechtsseitige Oberfeld-Pneumonien und linksseitige Fälle.",
    "person15_virus_46": "Virale Pneumonie mit beidseitiger interstitieller Zeichnungsvermehrung.",
    "person20_virus_51": "Virale Pneumonie mit vorwiegend perihilären, peribronchialen Verdichtungen.",
    "IM-0101-0001": "Normalbefund eines Kleinkindes (querformatige Aufnahme).",
    "IM-0099-0001": "Weiterer Normalbefund eines Kleinkindes – andere Patientin/anderer Patient, Lagerung und Belichtung leicht verschieden.",
    "IM-0037-0001": "Normalbefund eines etwas älteren Kindes.",
}


def vielfalt():
    """Ergänzt „vielfalt“ bei bestehenden Einträgen und baut AUSWAHL_VIELFALT (idempotent)."""
    import json
    man = kt.Manifest(KEY)
    rows = man.entries()
    for r in rows:
        stem = r["original_id"].split(" ")[0].rsplit(".", 1)[0]
        if stem in VIELFALT_ALT:
            r["vielfalt"] = VIELFALT_ALT[stem]
    man.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    namen = set((RAW / "chestxray_namelist.txt").read_text().split())
    for a in AUSWAHL_VIELFALT:
        src = RAW / a["datei"]
        im = Image.open(src)
        assert im.format == "JPEG" and max(im.size) <= 2048, (src, im.format, im.size)
        if a["art"] == CXR:
            assert a["pfad"] in namen, a["pfad"]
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
                modalitaet_kurz="OCT-Netzhaut", koerperregion="Auge – Netzhaut (Makula)",
                patient=f"unbekannt (Alter und Geschlecht nicht angegeben; randomisierte Patienten-ID {pid})",
                label_original=f"{a['label']} (Ordner OCT2017/test/{a['label']})",
                original_id=f"{name} (Schema: Diagnose-randomisierte Patienten-ID-Bildnummer)",
                original_url=f"{ZIP_URL}#OCT2017.tar.gz/{a['pfad']}",
                hinweise=("Diagnose-Label aus dem Datensatz (Ordnername); validierte Bilder aus dem Testsplit. "
                          "Seitenangaben (rechtes/linkes Auge, nasal/temporal) sind im Datensatz nicht enthalten; "
                          "'links/rechts' in der Beschreibung bezieht sich auf das Bild. Weiße Randkeile einzelner "
                          "Bilder stammen aus dem Originalexport. Vielfalts-Erweiterung vom 15.12.2026."),
            )
        else:
            felder = dict(
                fachgebiet="Pädiatrie", modalitaet="Röntgen-Thorax a.p. (anterior-posterior) beim Kind",
                modalitaet_kurz="Roentgen-Thorax", koerperregion="Thorax",
                patient="Kind (Altersgruppe 1–5 Jahre laut Originalpublikation), Geschlecht unbekannt",
                label_original=f"{a['label']} (Ordner {str(Path(a['pfad']).parent)})",
                original_id=name, original_url=f"{ZIP_URL}#ChestXRay2017.zip/{a['pfad']}",
                hinweise=("Projektion laut Originalpublikation anterior-posterior; Einzelalter nicht bekannt. Die "
                          "Einordnung bakteriell/viral stammt aus dem Datensatz (klinische Zuordnung, der Erreger "
                          "ist im Bild nicht ablesbar). Im Bild nur Seitenmarker 'R' und Skalenstriche am Rand, "
                          "keine Patientendaten; Bilder mit eingebrannter Study-ID oder Belichtungsdaten wurden "
                          "ausgeschlossen. Vielfalts-Erweiterung vom 15.12.2026."),
            )
        man.add(quelle_key=KEY, staging_datei=str(ziel), befund_kurz=a["befund"], titel=a["titel"],
                diagnose=a["diagnose"], beschreibung=a["beschreibung"], lernhinweise=a["lernhinweise"],
                datensatz_url=DATENSATZ_URL, lizenz="CC BY 4.0", lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"],
                urheber=URHEBER, namensnennung=NAMENSNENNUNG, zitation=ZITATION,
                bearbeitung=f"unverändert (Original-JPEG, {groesse}, 8 bit Graustufen)",
                geprueft=GEPRUEFT_BOGEN, vielfalt=a["vielfalt"], **felder)
    print("Einträge:", len(man.entries()))

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    {"chest": chest, "oct": oct_, "sheets": sheets, "build": build,
     "vielfalt_sheets": vielfalt_sheets, "vielfalt": lambda: vielfalt()}[cmd]()
