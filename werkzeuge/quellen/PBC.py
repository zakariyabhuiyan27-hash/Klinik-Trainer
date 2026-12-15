#!/usr/bin/env python3
"""PBC (Acevedo et al.) – kuratierte Einzelzell-Bilder aus peripheren Blutausstrichen.

Quelle
    Acevedo A, Merino A, Alférez S, Molina Á, Boldú L, Rodellar J. A dataset of microscopic
    peripheral blood cell images for development of automatic recognition systems.
    Mendeley Data, V1 (2020), doi:10.17632/snkd93bnjr.1; Data Brief 2020;30:105474.
    17.092 JPEG-Bilder (360×363 px) normaler Blutzellen, aufgenommen mit CellaVision DM96
    (Hospital Clinic Barcelona), May-Grünwald-Giemsa-gefärbte Ausstriche.
Zugang
    Ausschließlich der öffentliche ZIP-Endpunkt der Mendeley-API
    https://data.mendeley.com/public-api/zip/snkd93bnjr/download/1 (302 auf signierte,
    Range-fähige S3-URL). Die Einzeldatei-Links ("file_downloaded") liegen hinter einer
    Bot-Prüfung und werden NICHT verwendet. Im äußeren ZIP liegt
    ".../PBC_dataset_normal_DIB.zip" (DEFLATE-komprimiert) – es wird per Range-Requests
    gestreamt und lokal gespeichert, danach werden nur einzelne Mitglieder gelesen.
Lizenz
    Mendeley-API https://data.mendeley.com/public-api/datasets/snkd93bnjr?version=1,
    Feld data_licence: short_name "CC BY 4.0", url http://creativecommons.org/licenses/by/4.0

Ablauf (immer ``python3 -I``)
    python3 -I PBC.py holen         # inneres ZIP nach raw/PBC/ streamen
    python3 -I PBC.py kandidaten    # Stichprobe je Klasse + Kontaktbögen (staging/PBC/_intern)
    python3 -I PBC.py finalisieren  # gewählte JPEGs byte-identisch nach staging/PBC + Manifest
    python3 -I PBC.py aufraeumen    # großes ZIP in raw/ löschen
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E702

import argparse
import io
import json
import random
import shutil
import zipfile
from collections import defaultdict
from pathlib import Path

KEY = "PBC"
ZIP_URL = "https://data.mendeley.com/public-api/zip/snkd93bnjr/download/1"
META_URL = "https://data.mendeley.com/public-api/datasets/snkd93bnjr?version=1"
INNER = ("A dataset for microscopic peripheral blood cell images for development of automatic "
         "recognition systems/PBC_dataset_normal_DIB.zip")
DATENSATZ_URL = "https://doi.org/10.17632/snkd93bnjr.1"

RAW = kt.raw_dir(KEY)
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"
INNER_LOCAL = RAW / "PBC_dataset_normal_DIB.zip"


def holen():
    """Lizenz-Metadaten sichern und das innere ZIP aus dem äußeren (remote) ZIP streamen."""
    meta = kt.get_json(META_URL)
    (RAW / "dataset_meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
    print("Lizenz laut API:", meta["data_licence"]["short_name"], meta["data_licence"]["url"])
    if INNER_LOCAL.exists():
        print("schon vorhanden:", INNER_LOCAL)
        return
    # Große Blöcke (8 MB): wenige Anfragen; jede Anfrage folgt der Umleitung neu
    # (die signierte S3-URL ist nur 300 s gültig).
    raw = kt.HttpRangeFile(ZIP_URL, block_size=8 << 20, max_blocks=4)
    outer = zipfile.ZipFile(io.BufferedReader(raw, buffer_size=1 << 20))
    for zi in outer.infolist():
        print("äußeres ZIP:", zi.filename, zi.file_size, zi.compress_type)
    tmp = INNER_LOCAL.with_suffix(".part")
    with outer.open(INNER) as src, open(tmp, "wb") as dst:  # CRC wird beim Lesen geprüft
        shutil.copyfileobj(src, dst, 1 << 20)
    tmp.replace(INNER_LOCAL)
    print("gespeichert:", INNER_LOCAL, INNER_LOCAL.stat().st_size)


def _members() -> dict[str, list[str]]:
    z = zipfile.ZipFile(INNER_LOCAL)
    by = defaultdict(list)
    for n in z.namelist():
        if n.lower().endswith((".jpg", ".jpeg", ".png")) and "/." not in n and "__MACOSX" not in n:
            by[n.split("/")[-2]].append(n)
    return by


def kandidaten():
    z = zipfile.ZipFile(INNER_LOCAL)
    by = _members()
    for k, v in sorted(by.items()):
        praef = defaultdict(int)
        for n in v:
            praef[Path(n).name.split("_")[0]] += 1
        print(k, len(v), dict(praef))
    for klasse, namen in sorted(by.items()):
        rnd = random.Random(f"kt-{klasse}")
        # je Präfix (z. B. BNE/SNE, PMY/MY/MMY) gleichmäßig ziehen, damit Unterformen sichtbar sind
        gruppen = defaultdict(list)
        for n in sorted(namen):
            gruppen[Path(n).name.split("_")[0]].append(n)
        wahl = []
        per = max(3, 12 // len(gruppen))
        for g in sorted(gruppen):
            wahl += rnd.sample(gruppen[g], min(per, len(gruppen[g])))
        paths = []
        for n in wahl[:16]:
            dest = RAW / "kandidaten" / klasse / Path(n).name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                dest.write_bytes(z.read(n))
            paths.append(dest)
        kt.contact_sheet(paths, INTERN / f"ks_{klasse}.jpg", cols=4, cell=363,
                         labels=[f"{i}: {p.name}" for i, p in enumerate(paths)])


# --------------------------------------------------------------------------- Auswahl
# Nach Sichtung der Kontaktbögen (staging/PBC/_intern/ks_*.jpg), vergrößerter
# Vergleichsstreifen und jedes Einzelbilds ausgewählt. Schlüssel: Pfad im inneren ZIP.
# Dateipräfixe des Datensatzes: BNE = band neutrophil, SNE = segmented neutrophil,
# PMY/MY/MMY = Promyelozyt/Myelozyt/Metamyelozyt (Gruppe "ig"), ERB = Erythroblast.
AUSWAHL = [
    dict(datei="PBC_dataset_normal_DIB/neutrophil/BNE_567645.jpg",
         titel="Stabkerniger neutrophiler Granulozyt",
         befund_kurz="Neutrophiler-stabkernig",
         diagnose="Normalbefund: stabkerniger neutrophiler Granulozyt",
         label="neutrophil (Dateipräfix BNE = band neutrophil)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich; im Zentrum "
             "ein runder Granulozyt von etwa dem 1,5- bis 2-fachen Erythrozytendurchmesser. Der Kern ist "
             "hakenförmig bzw. C-förmig gebogen, über seine ganze Länge etwa gleich breit und nicht in Segmente "
             "unterteilt (keine fadenförmigen Einschnürungen); das Chromatin ist dicht und grobschollig. Das "
             "Zytoplasma ist blassrosa mit feiner, staubartiger neutrophiler Granulation. Umgebend normochrome "
             "Erythrozyten mit zentraler Aufhellung, links neben der Zelle ein winziges violettes Partikel."),
         lernhinweise=(
             "Stabkernige haben einen nicht segmentierten, band- oder hufeisenförmigen Kern; ein erhöhter Anteil "
             "(Linksverschiebung) spricht z. B. für eine bakterielle Infektion oder Sepsis. Abgrenzung: "
             "Metamyelozyt (plumper, nierenförmiger Kern) und Segmentkerniger (Segmente durch dünne "
             "Chromatinfäden verbunden).")),
    dict(datei="PBC_dataset_normal_DIB/neutrophil/SNE_981851.jpg",
         titel="Segmentkerniger neutrophiler Granulozyt",
         befund_kurz="Neutrophiler-segmentkernig",
         diagnose="Normalbefund: segmentkerniger neutrophiler Granulozyt",
         label="neutrophil (Dateipräfix SNE = segmented neutrophil)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einem "
             "zentral gelegenen neutrophilen Granulozyten, etwa doppelt so groß wie die umgebenden "
             "Erythrozyten. Der Kern ist in drei Segmente gegliedert, die über dünne Chromatinbrücken "
             "miteinander verbunden sind; das Chromatin ist dicht und grobschollig. Das reichliche Zytoplasma ist "
             "blassrosa mit feinen violetten Granula. Im Hintergrund normochrome Erythrozyten, oben links ein "
             "Erythrozyt mit leicht gezackter Kontur (Stechapfelform)."),
         lernhinweise=(
             "Der Segmentkernige ist die häufigste Leukozytenform im Blut des Erwachsenen (ca. 50–70 %), normal "
             "mit 2–5 Kernsegmenten. Mehr als 5 Segmente (Hypersegmentierung) sind ein Hinweis auf Vitamin-B12- "
             "oder Folsäuremangel.")),
    dict(datei="PBC_dataset_normal_DIB/ig/PMY_672319.jpg",
         titel="Promyelozyt (unreifer Granulozyt)",
         befund_kurz="Promyelozyt",
         diagnose="Unreifer Granulozyt: Promyelozyt",
         label="ig – immature granulocyte (Dateipräfix PMY = promyelocyte)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einer "
             "großen, runden Zelle von etwa dem 2- bis 2,5-fachen Erythrozytendurchmesser. Der ovale, leicht "
             "exzentrische Kern zeigt ein noch relativ feines, aufgelockertes Chromatin. Das breite Zytoplasma "
             "ist dicht mit groben, dunkelviolett-roten azurophilen (primären) Granula gefüllt, die sich auch "
             "über den Kern projizieren. Die umgebenden Erythrozyten liegen leicht unscharf außerhalb der "
             "Fokusebene, rechts ein Erythrozyt mit Stechapfelform."),
         lernhinweise=(
             "Promyelozyten gehören ins Knochenmark; im peripheren Blut zählen sie zu den unreifen "
             "Granulozyten (IG), z. B. bei schwerer Infektion, unter G-CSF, bei Knochenmarkinfiltration oder "
             "myeloproliferativen Neoplasien. DD: atypische Promyelozyten der akuten Promyelozytenleukämie "
             "(Auer-Stäbchen, Notfall wegen Gerinnungsstörung).")),
    dict(datei="PBC_dataset_normal_DIB/ig/MY_403116.jpg",
         titel="Myelozyt (unreifer Granulozyt)",
         befund_kurz="Myelozyt",
         diagnose="Unreifer Granulozyt: Myelozyt",
         label="ig – immature granulocyte (Dateipräfix MY = myelocyte)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einer "
             "runden Zelle, etwas größer als die umgebenden Erythrozyten. Der Kern ist rund, ohne Einbuchtung, "
             "exzentrisch nach rechts verlagert und zeigt ein bereits verdichtetes, grobsträhniges Chromatin. "
             "Das mäßig breite Zytoplasma ist blass rosa-violett mit feiner Granulation; die Granula sind am "
             "Zellrand etwas dichter und kräftiger violett. Hintergrund mit normochromen Erythrozyten."),
         lernhinweise=(
             "Reifungsreihe der Neutrophilen: Myeloblast – Promyelozyt – Myelozyt – Metamyelozyt – Stabkerniger – "
             "Segmentkerniger. Der Myelozyt (runder Kern, spezifische Granula) ist die letzte teilungsfähige "
             "Stufe; im Blut Zeichen einer pathologischen Linksverschiebung.")),
    dict(datei="PBC_dataset_normal_DIB/ig/MMY_185197.jpg",
         titel="Metamyelozyt (unreifer Granulozyt)",
         befund_kurz="Metamyelozyt",
         diagnose="Unreifer Granulozyt: Metamyelozyt",
         label="ig – immature granulocyte (Dateipräfix MMY = metamyelocyte)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einer "
             "runden Zelle von etwa dem 1,5- bis 2-fachen Erythrozytendurchmesser. Der exzentrisch rechts "
             "gelegene Kern ist deutlich eingebuchtet und nieren- bzw. bohnenförmig, mit grobscholligem "
             "Chromatin. Das breite Zytoplasma ist blass grau-rosa mit feiner Granulation. Rechts und links "
             "unten neben der Zelle kleine Thrombozyten bzw. Zellfragmente."),
         lernhinweise=(
             "Typisch ist der nierenförmige Kern; ist die Einbuchtung tiefer als etwa die halbe Kernbreite, "
             "spricht man vom Stabkernigen. Vermehrt bei Linksverschiebung (Infektion), leukämoider Reaktion "
             "und chronischer myeloischer Leukämie.")),
    dict(datei="PBC_dataset_normal_DIB/eosinophil/EO_230241.jpg",
         titel="Eosinophiler Granulozyt",
         befund_kurz="Eosinophiler-Granulozyt",
         diagnose="Normalbefund: eosinophiler Granulozyt",
         label="eosinophil (Dateipräfix EO)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einer "
             "runden Zelle von etwa dem 1,5- bis 2-fachen Erythrozytendurchmesser. Der Kern besteht aus zwei "
             "rundlichen Segmenten, die über eine schmale Chromatinbrücke verbunden sind (zweigelappter "
             "„Brillenkern“), mit dichtem Chromatin. Das Zytoplasma ist dicht mit gleichmäßig großen, groben, "
             "orange-roten (eosinophilen) Granula gefüllt. Umgebend normochrome Erythrozyten."),
         lernhinweise=(
             "Erkennungszeichen: meist zweigelappter Kern und grobe, orangerote Granula. Eosinophilie bei "
             "Allergie/Asthma, Wurminfektionen, Arzneimittelreaktionen (z. B. DRESS), Nebennierenrinden"
             "insuffizienz oder Hodgkin-Lymphom; Normanteil etwa 1–4 % der Leukozyten.")),
    dict(datei="PBC_dataset_normal_DIB/eosinophil/EO_702365.jpg",
         titel="Eosinophiler Granulozyt mit zwei getrennten Kernlappen",
         befund_kurz="Eosinophiler-Granulozyt",
         diagnose="Normalbefund: eosinophiler Granulozyt",
         label="eosinophil (Dateipräfix EO)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einem "
             "relativ kleinen, runden eosinophilen Granulozyten. Die beiden ovalen Kernlappen liegen weit "
             "auseinander an gegenüberliegenden Seiten der Zelle und sind nur durch einen dünnen Chromatinfaden "
             "verbunden. Das Zytoplasma ist mit dicht gelagerten orange-roten Granula gefüllt, besonders "
             "oberhalb der Kernlappen. Im Hintergrund normochrome Erythrozyten mit zentraler Aufhellung, oben "
             "links ein kleiner Thrombozyt."),
         lernhinweise=(
             "Auch bei ungewöhnlicher Kernlage ist die Zelle an der groben orangeroten Granulation erkennbar. DD: "
             "neutrophiler Granulozyt mit toxischer Granulation (feinere, dunklere Granula, meist mehr als zwei "
             "Kernsegmente).")),
    dict(datei="PBC_dataset_normal_DIB/basophil/BA_476192.jpg",
         titel="Basophiler Granulozyt",
         befund_kurz="Basophiler-Granulozyt",
         diagnose="Normalbefund: basophiler Granulozyt",
         label="basophil (Dateipräfix BA)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einer "
             "runden bis ovalen Zelle von etwa dem 1,5-fachen Erythrozytendurchmesser. Kern und Zytoplasma sind "
             "von dicht gelagerten, groben, schwarzvioletten (basophilen) Granula überdeckt, sodass die Kernform "
             "praktisch nicht abgrenzbar ist. Die Granula reichen bis an den Zellrand und lassen die Kontur "
             "leicht höckerig erscheinen. Umgebend normochrome Erythrozyten, oben rechts ein etwas dunkler "
             "gefärbter Erythrozyt."),
         lernhinweise=(
             "Basophile sind die seltensten Leukozyten (unter 1 %); ihre histamin- und heparinhaltigen Granula "
             "verdecken typischerweise den Kern. Eine absolute Basophilie ist ein Warnzeichen für eine "
             "myeloproliferative Neoplasie, v. a. chronische myeloische Leukämie.")),
    dict(datei="PBC_dataset_normal_DIB/basophil/BA_533987.jpg",
         titel="Basophiler Granulozyt mit randständigen Granula",
         befund_kurz="Basophiler-Granulozyt",
         diagnose="Normalbefund: basophiler Granulozyt",
         label="basophil (Dateipräfix BA)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einer "
             "querovalen Zelle, etwas größer als die umgebenden Erythrozyten. Grobe, dunkelviolette basophile "
             "Granula liegen vor allem in der Zellperipherie dicht gepackt; im Zentrum ist der Kern als blass "
             "violette, unscharf gelappte Struktur teilweise erkennbar. Rechts neben der Zelle ein kleiner "
             "Thrombozyt, Hintergrund mit normochromen Erythrozyten."),
         lernhinweise=(
             "Basophile Granula sind wasserlöslich und können bei der Färbung teilweise herausgelöst werden – "
             "dann wirkt die Zelle blasser mit leeren Höfen. DD: Mastzelle (größer, runder Kern, im Blut "
             "nur ausnahmsweise).")),
    dict(datei="PBC_dataset_normal_DIB/lymphocyte/LY_154914.jpg",
         titel="Kleiner Lymphozyt",
         befund_kurz="Lymphozyt-klein",
         diagnose="Normalbefund: kleiner Lymphozyt",
         label="lymphocyte (Dateipräfix LY)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einer "
             "kleinen, runden Zelle, kaum größer als die umgebenden Erythrozyten. Der runde Kern füllt die Zelle "
             "fast vollständig aus und zeigt ein dichtes, schollig verklumptes Chromatin ohne sichtbare "
             "Nukleolen. Das Zytoplasma ist nur als sehr schmaler, hellblauer Saum am Rand erkennbar (sehr hohe "
             "Kern-Plasma-Relation), Granula fehlen."),
         lernhinweise=(
             "Der Erythrozyt dient als Größenmaßstab: kleine Lymphozyten sind etwa erythrozytengroß. "
             "Lymphozytose bei Virusinfekten oder chronischer lymphatischer Leukämie (dort oft Gumprecht-"
             "Kernschatten); DD: Erythroblast (homogen dichter Kern, grau-rosa Zytoplasma).")),
    dict(datei="PBC_dataset_normal_DIB/lymphocyte/LY_581436.jpg",
         titel="Großer Lymphozyt",
         befund_kurz="Lymphozyt-gross",
         diagnose="Normalbefund: großer Lymphozyt",
         label="lymphocyte (Dateipräfix LY)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einem "
             "größeren Lymphozyten von etwa dem 1,5-fachen Erythrozytendurchmesser. Der runde bis leicht ovale "
             "Kern liegt exzentrisch links und zeigt dichtes, schollig verklumptes Chromatin. Rechts davon ein "
             "breiterer Saum aus hellblauem, agranulärem Zytoplasma; an der oberen linken Kontur ist die Zelle "
             "durch einen anliegenden Erythrozyten leicht eingedellt. Oben links im Bild ein kleiner Thrombozyt."),
         lernhinweise=(
             "Abgrenzung zum Monozyten: dieser ist größer, hat einen eingebuchteten Kern mit lockerem Chromatin "
             "und grau-blaues, oft vakuolisiertes Zytoplasma. Reaktive Lymphozyten (z. B. bei EBV-Infektion) "
             "sind deutlich größer und umfließen benachbarte Erythrozyten mit dunkelblau gesäumtem Zytoplasma.")),
    dict(datei="PBC_dataset_normal_DIB/monocyte/MO_187065.jpg",
         titel="Monozyt",
         befund_kurz="Monozyt",
         diagnose="Normalbefund: Monozyt",
         label="monocyte (Dateipräfix MO)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einer "
             "großen, runden Zelle von etwa dem doppelten Erythrozytendurchmesser. Der Kern ist nieren- bzw. "
             "hufeisenförmig mit tiefer Einkerbung am oberen Rand und zeigt ein feines, aufgelockertes, "
             "netzig-strähniges Chromatin. Das breite Zytoplasma ist grau-blau („milchglasartig“), ohne grobe "
             "Granula und ohne Vakuolen. Umgebend normochrome Erythrozyten."),
         lernhinweise=(
             "Monozyten sind die größten normalen Blutzellen: eingebuchteter Kern, lockeres Chromatin, grau-blaues "
             "Zytoplasma. Monozytose z. B. bei chronischen Infektionen (Tuberkulose, Endokarditis), in der "
             "Erholungsphase nach Agranulozytose oder bei chronischer myelomonozytärer Leukämie.")),
    dict(datei="PBC_dataset_normal_DIB/monocyte/MO_778543.jpg",
         titel="Monozyt mit Zytoplasmavakuolen",
         befund_kurz="Monozyt-vakuolisiert",
         diagnose="Normalbefund: Monozyt mit Vakuolen",
         label="monocyte (Dateipräfix MO)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einem "
             "großen, ovalen Monozyten. Der Kern ist länglich, unregelmäßig gefaltet und zeigt lockeres, "
             "strähniges Chromatin; zwei kleine helle Vakuolen projizieren sich auf den Kern. Im grau-violetten "
             "Zytoplasma liegen zahlreiche unterschiedlich große, optisch leere Vakuolen, vor allem oberhalb und "
             "rechts des Kerns. Unter den umgebenden Erythrozyten einige mit gezackter Kontur (Stechapfelform)."),
         lernhinweise=(
             "Zytoplasmavakuolen sind bei Monozyten häufig und für sich allein nicht pathologisch (u. a. auch "
             "Lagerungsartefakt bei EDTA-Blut). DD: vakuolisierte Neutrophile bei Sepsis, Lymphomzellen.")),
    dict(datei="PBC_dataset_normal_DIB/erythroblast/ERB_59475.jpg",
         titel="Erythroblast (frühere Reifungsstufe)",
         befund_kurz="Erythroblast-basophil",
         diagnose="Kernhaltige rote Vorstufe: Erythroblast (Normoblast)",
         label="erythroblast (Dateipräfix ERB)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einer "
             "runden, kernhaltigen Zelle, deutlich größer als die umgebenden Erythrozyten. Der zentral gelegene "
             "runde Kern zeigt grob verklumptes, schachbrettartiges Chromatin. Ihn umgibt ein gleichmäßiger Saum "
             "aus kräftig blau-violettem (basophilem bis polychromatischem) Zytoplasma ohne Granula – "
             "morphologisch eine frühere Reifungsstufe der Erythropoese. Oben links eine feine fadenförmige "
             "Struktur (Artefakt), daneben teils ovale Erythrozyten."),
         lernhinweise=(
             "Kernhaltige rote Vorstufen im peripheren Blut des Erwachsenen sind pathologisch, z. B. bei "
             "Hämolyse, akuter Blutung, Knochenmarkinfiltration (leukoerythroblastisches Blutbild) oder nach "
             "Splenektomie; beim Neugeborenen physiologisch. Zählgeräte werten sie teils als Lymphozyten.")),
    dict(datei="PBC_dataset_normal_DIB/erythroblast/ERB_956878.jpg",
         titel="Orthochromatischer Erythroblast",
         befund_kurz="Erythroblast-orthochromatisch",
         diagnose="Kernhaltige rote Vorstufe: orthochromatischer Erythroblast",
         label="erythroblast (Dateipräfix ERB)",
         beschreibung=(
             "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich mit einer "
             "kleinen kernhaltigen Zelle, etwa so groß wie die benachbarten Erythrozyten. Der kleine, runde, "
             "leicht exzentrische Kern ist homogen tiefdunkel und ohne Chromatinstruktur (pyknotisch). Das "
             "Zytoplasma ist grau-rosa und ähnelt farblich bereits den reifen Erythrozyten. Oberhalb der Zelle "
             "ein kleiner Thrombozyt, rechts eng aneinanderliegende Erythrozyten."),
         lernhinweise=(
             "Letzte kernhaltige Stufe vor dem Kernausstoß (danach Retikulozyt). DD: kleiner Lymphozyt "
             "(schollig strukturierter Kern, blaues Zytoplasma). Bei Normoblasten im Blutbild die "
             "Leukozytenzahl korrigieren.")),
    dict(datei="PBC_dataset_normal_DIB/platelet/PLATELET_447979.jpg",
         titel="Thrombozyt",
         befund_kurz="Thrombozyt",
         diagnose="Normalbefund: Thrombozyt",
         label="platelet (Dateipräfix PLATELET)",
         beschreibung=(
             "Ausschnitt eines May-Grünwald-Giemsa-gefärbten peripheren Blutausstrichs mit einem einzelnen "
             "Thrombozyten in der Bildmitte zwischen normochromen Erythrozyten. Das kernlose Zellfragment ist "
             "etwa ein Drittel bis halb so groß wie ein Erythrozyt, rundlich mit feinen fädigen Ausläufern. "
             "Zentral liegen dicht gepackte violette Granula (Granulomer), am Rand ein schmaler, blass bläulicher "
             "Saum (Hyalomer)."),
         lernhinweise=(
             "Thrombozyten (ca. 2–4 µm) sind kernlose Megakaryozytenfragmente. Bei niedriger Thrombozytenzahl "
             "im Automaten immer den Ausstrich auf Thrombozytenaggregate prüfen (EDTA-induzierte "
             "Pseudothrombozytopenie).")),
    dict(datei="PBC_dataset_normal_DIB/platelet/PLATELET_719220.jpg",
         titel="Thrombozyten, einer einem Erythrozyten aufliegend",
         befund_kurz="Thrombozyten",
         diagnose="Normalbefund: Thrombozyten",
         label="platelet (Dateipräfix PLATELET)",
         beschreibung=(
             "Ausschnitt eines May-Grünwald-Giemsa-gefärbten peripheren Blutausstrichs. In der Bildmitte ein "
             "runder, dicht violett granulierter Thrombozyt von etwa halbem Erythrozytendurchmesser. Links oben "
             "liegt ein zweiter, kleinerer Thrombozyt einem Erythrozyten auf und wirkt dadurch wie ein "
             "Einschluss; links unterhalb der Bildmitte projiziert sich ein blass-bläuliches, ringförmiges "
             "Gebilde auf einen weiteren Erythrozyten. Übrige Erythrozyten normochrom."),
         lernhinweise=(
             "Fallstrick: Thrombozyten oder Artefakte, die einem Erythrozyten aufliegen, können Einschlüsse wie "
             "Plasmodien-Ringformen oder Howell-Jolly-Körperchen vortäuschen – Fokusebene, Größe und hellen Hof "
             "beachten. Bei Malariaverdacht dicken Tropfen und dünnen Ausstrich gezielt beurteilen.")),
]

GEMEINSAM = dict(
    quelle_key=KEY,
    fachgebiet="Hämatologie; Labormedizin",
    modalitaet=("Peripherer Blutausstrich, May-Grünwald-Giemsa-Färbung (Autofärber Sysmex SP1000i), "
                "digitale Einzelzellaufnahme des Analysegeräts CellaVision DM96"),
    modalitaet_kurz="Blutausstrich",
    koerperregion="Peripheres Blut",
    patient="unbekannt (anonymisiert; laut Datensatz Personen ohne Infektion, hämatologische/onkologische Erkrankung oder Medikation)",
    datensatz_url=DATENSATZ_URL,
    lizenz="CC BY 4.0",
    lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"],
    urheber=("Andrea Acevedo, Anna Merino, Santiago Alférez, Ángel Molina, Laura Boldú, José Rodellar "
             "(Hospital Clínic de Barcelona / Universitat Politècnica de Catalunya)"),
    namensnennung="Bild: Acevedo et al., Mendeley Data (2020), CC BY 4.0",
    zitation=("Acevedo A, Merino A, Alférez S, Molina Á, Boldú L, Rodellar J. A dataset of microscopic "
              "peripheral blood cell images for development of automatic recognition systems. Data Brief. "
              "2020;30:105474. doi:10.1016/j.dib.2020.105474. Datensatz: Mendeley Data, V1, "
              "doi:10.17632/snkd93bnjr.1"),
    bearbeitung="unverändert",
    hinweise=("Originalbild 360 × 363 px (JPEG, byte-identisch übernommen); Normalzellen aus der klinischen "
              "Routine, Zellklasse von klinischen Patholog:innen annotiert, Unterform (Dateipräfix) laut "
              "Datensatz. Der Datenartikel (Data Brief 2020) enthält den Disclaimer „This dataset is intended "
              "to be used for research and educational purposes only.“ – maßgeblich ist die am Datensatz "
              "angegebene Lizenz CC BY 4.0 (Mendeley Data); vor kommerzieller Veröffentlichung bestätigen lassen."),
    geprueft="Ja – Zellmorphologie im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen",
)


def finalisieren():
    """Gewählte JPEGs byte-identisch nach staging/PBC kopieren und Manifest schreiben."""
    z = zipfile.ZipFile(INNER_LOCAL)
    m = kt.Manifest(KEY)
    for a in AUSWAHL:
        name = Path(a["datei"]).name
        ziel = STAGE / f"PBC_{Path(name).stem}_{kt.slug(a['befund_kurz'])}.jpg"
        ziel.write_bytes(z.read(a["datei"]))
        e = dict(GEMEINSAM)
        e.update(staging_datei=str(ziel), titel=a["titel"], befund_kurz=a["befund_kurz"],
                 diagnose=a["diagnose"], beschreibung=a["beschreibung"],
                 lernhinweise=a["lernhinweise"], label_original=a["label"], original_id=name,
                 original_url=f"{ZIP_URL}#{INNER}#{a['datei']}")
        m.add(**e)
        print("ok", ziel.name)
    print(len(m.entries()), "Manifest-Einträge")


def aufraeumen():
    if INNER_LOCAL.exists():
        INNER_LOCAL.unlink()
        print("gelöscht:", INNER_LOCAL)


# =========================================================================== VIELFALT 15.12.2026
# Nachtrag „Vielfalt“: weitere Zellen je Klasse (andere Morphologie/Reifestufe/Größe). Der Datensatz enthält
# keine Personen-IDs; dass Zellen von verschiedenen Personen stammen, ist daher nicht belegbar.
#   python3 -I PBC.py vielfalt_kandidaten -> je Klasse 3 bisher nicht gewählte Zellen aus raw/PBC/kandidaten/
#        (Seed „kt-vf-<klasse>“), Kontaktbögen _intern/vf_kontakt_<n>.jpg (8 Kacheln à 300 px, Dateiname je Kachel)
#   python3 -I PBC.py vielfalt            -> VF_AUSWAHL byte-identisch ins Staging + manifest.jsonl,
#        bei bestehenden Einträgen nur Feld „vielfalt“ ergänzen. Quelle: raw/PBC/kandidaten/<klasse>/<datei>
#        (byte-identisch aus dem inneren ZIP extrahiert); fehlt sie, wird sie aus dem ZIP gelesen („holen“ nötig).
def vielfalt_kandidaten(pro_klasse: int = 3):
    gewaehlt = {Path(a["datei"]).name for a in AUSWAHL}
    paths = []
    for klasse in sorted(p.name for p in (RAW / "kandidaten").iterdir() if p.is_dir()):
        frei = sorted(f for f in (RAW / "kandidaten" / klasse).glob("*.jpg") if f.name not in gewaehlt)
        paths += random.Random(f"kt-vf-{klasse}").sample(frei, min(pro_klasse, len(frei)))
    for i in range(0, len(paths), 8):
        teil = paths[i:i + 8]
        kt.contact_sheet(teil, INTERN / f"vf_kontakt_{i // 8 + 1}.jpg", cols=4, cell=300,
                         labels=[f"{p.parent.name}/{p.name}" for p in teil])
    print(len(paths), "Kandidaten")


_D = "PBC_dataset_normal_DIB/"
_MGG = "Einzelzellaufnahme aus einem May-Grünwald-Giemsa-gefärbten peripheren Blutausstrich. "
VF_AUSWAHL = [  # nach Kontaktbogen-Sichtung (_intern/vf_kontakt_1–3.jpg) festgelegt
    dict(datei=_D + "basophil/BA_618537.jpg", titel="Basophiler Granulozyt mit dicht gepackten Granula",
         befund_kurz="Basophiler-Granulozyt-dicht-granuliert", diagnose="Normalbefund: basophiler Granulozyt",
         label="basophil (Dateipräfix BA)",
         beschreibung=_MGG + ("Bildmittig eine runde Zelle von etwa 1,3-fachem Erythrozytendurchmesser, deren Zytoplasma und "
                              "Kern vollständig von groben, dunkelviolett-schwarzen Granula überdeckt sind; der Kern ist nicht "
                              "abgrenzbar, die Kontur durch randständige Granula leicht höckerig. Ringsum normochrome Erythrozyten."),
         lernhinweise=("Basophile sind die seltensten Leukozyten (< 1–2 %); ihre groben metachromatischen Granula (Histamin, "
                       "Heparin) verdecken typischerweise den Kern. Eine Basophilie weist auf eine myeloproliferative Neoplasie, "
                       "v. a. CML, hin."),
         vielfalt="Sehr dicht granulierte Form mit vollständig verdecktem Kern – im Unterschied zu den Bestandsbildern mit teils sichtbarem Kern bzw. randständigen Granula."),
    dict(datei=_D + "basophil/BA_883174.jpg", titel="Basophiler Granulozyt mit durchscheinendem Kern",
         befund_kurz="Basophiler-Granulozyt-Kern-sichtbar", diagnose="Normalbefund: basophiler Granulozyt",
         label="basophil (Dateipräfix BA)",
         beschreibung=_MGG + ("Runde Zelle mit violetten, unterschiedlich groben Granula, durch die der rundliche, blass-violette "
                              "Kern teilweise durchscheint; am Rand einzelne abstehende Granula. Rechts oben und rechts neben der "
                              "Zelle mehrere kleine violette Thrombozyten zwischen den Erythrozyten."),
         lernhinweise=("Der Kern des Basophilen ist meist zwei- bis dreilappig, aber durch die Granula schwer zu sehen. "
                       "Abgrenzung zum toxisch granulierten Neutrophilen: feinere Granula, sichtbare Kernsegmente."),
         vielfalt="Locker granulierter Basophiler mit teilweise sichtbarem Kern; Thrombozyten im Bildfeld als Größenvergleich."),
    dict(datei=_D + "eosinophil/EO_461608.jpg", titel="Eosinophiler Granulozyt mit dreilappigem Kern",
         befund_kurz="Eosinophiler-Granulozyt-dreilappig", diagnose="Normalbefund: eosinophiler Granulozyt",
         label="eosinophil (Dateipräfix EO)",
         beschreibung=_MGG + ("Bildmittig ein Granulozyt mit drei rundlichen, durch schmale Chromatinbrücken verbundenen "
                              "Kernlappen und dicht mit groben orangeroten Granula gefülltem Zytoplasma. Am linken oberen Bildrand "
                              "angeschnitten eine weitere granulierte Zelle; einzelne Thrombozyten im Umfeld."),
         lernhinweise=("Eosinophile haben meist zwei, seltener drei Kernsegmente und grobe orangerote Granula. Eosinophilie: "
                       "Allergien/Asthma, Parasitosen, Arzneimittelreaktionen (DRESS), seltener Neoplasien."),
         vielfalt="Dreilappiger Kern statt der typischen zwei Segmente des Bestands; zweite granulierte Zelle am Bildrand."),
    dict(datei=_D + "eosinophil/EO_278219.jpg", titel="Eosinophiler Granulozyt mit hufeisenförmigem Kern",
         befund_kurz="Eosinophiler-Granulozyt-stabkernig", diagnose="Normalbefund: eosinophiler Granulozyt (stabkernige Kernform)",
         label="eosinophil (Dateipräfix EO)",
         beschreibung=_MGG + ("Runde Zelle mit dichtem orangerotem Granulafeld und einem C- bzw. hufeisenförmig gebogenen, nicht "
                              "segmentierten Kern mit grobem Chromatin. Ringsum normochrome Erythrozyten, unten ein kleiner Thrombozyt."),
         lernhinweise=("Auch Eosinophile durchlaufen eine Stabkern-Stufe; zugeordnet wird über die groben orangeroten Granula, "
                       "nicht über die Kernform. DD neutrophiler Stabkerniger (feine, blassrosa Granula)."),
         vielfalt="Unreifere, stabkernige Kernform – Gegenstück zum zweilappigen (Bestand) und dreilappigen Eosinophilen."),
    dict(datei=_D + "erythroblast/ERB_275509.jpg", titel="Polychromatischer Erythroblast neben einem Granulozyten",
         befund_kurz="Erythroblast-polychromatisch", diagnose="Erythroblast (kernhaltige Erythrozytenvorstufe) im peripheren Blut",
         label="erythroblast (Dateipräfix ERB)",
         beschreibung=_MGG + ("Rechts der Bildmitte eine runde Zelle mit zentralem, rundem Kern mit radspeichenartig verklumptem "
                              "Chromatin und schmalem graublauem Zytoplasmasaum (polychromatischer Erythroblast). Am linken Bildrand "
                              "angeschnitten ein Granulozyt mit dunklem Kern und Granula; ringsum Erythrozyten."),
         lernhinweise=("Reifung: basophil (tiefblaues Zytoplasma) → polychromatisch (graublau) → orthochromatisch (rosa, kleiner "
                       "dichter Kern). Erythroblasten im Blut: Hämolyse, schwere Blutung, Knochenmarkinfiltration "
                       "(leukoerythroblastisches Blutbild), physiologisch bei Neugeborenen."),
         vielfalt="Mittlere Reifungsstufe (polychromatisch) zwischen den Bestandsbildern (frühe bzw. orthochromatische Stufe); Granulozyt als Größenvergleich."),
    dict(datei=_D + "erythroblast/ERB_928917.jpg", titel="Zwei Erythroblasten in einem Bildfeld",
         befund_kurz="Erythroblasten-zwei-Zellen", diagnose="Erythroblasten (kernhaltige Erythrozytenvorstufen) im peripheren Blut",
         label="erythroblast (Dateipräfix ERB)",
         beschreibung=_MGG + ("Zwei Erythroblasten mit kleinem, rundem, dunklem, dicht verklumptem Kern und blass graublauem bis "
                              "grauviolettem Zytoplasma; der obere ist etwas größer mit breiterem Zytoplasmasaum. Am unteren Bildrand "
                              "angeschnitten eine weitere kernhaltige Zelle mit grobscholligem Chromatin."),
         lernhinweise=("Mehrere Erythroblasten sprechen für eine gesteigerte oder gestörte Erythropoese (Hämolyse, Thalassämie, "
                       "Knochenmarkinfiltration). Zellzähler können Erythroblasten als Lymphozyten zählen – Leukozytenzahl korrigieren."),
         vielfalt="Zwei Erythroblasten unterschiedlicher Größe in einem Feld – zeigt die Abstufung der Reifung."),
    dict(datei=_D + "ig/IG_146565.jpg", titel="Unreifer Granulozyt (frühe Stufe) mit azurophiler Granulation",
         befund_kurz="Unreifer-Granulozyt-frueh", diagnose="Unreifer Granulozyt (laut Datensatz ohne Angabe der Unterform)",
         label="ig (Dateipräfix IG = immature granulocyte, Unterform nicht angegeben)",
         beschreibung=_MGG + ("Kühler, bläulicher Farbton des Hintergrunds. Große runde Zelle (etwa doppelter Erythrozytendurchmesser) "
                              "mit exzentrischem, breit-ovalem Kern mit feinem bis mäßig verdichtetem Chromatin; das Zytoplasma ist "
                              "blau-violett und von feinen bis mittelgroßen violetten (azurophilen) Granula durchsetzt, besonders am Rand."),
         lernhinweise=("Unreife Granulozyten im Blut (Linksverschiebung bis zu den Vorstufen): schwere Infektion/Sepsis, "
                       "Schwangerschaft, G-CSF-Gabe, Knochenmarkinfiltration, CML. Promyelozyten zeigen reichlich azurophile Granula."),
         vielfalt="Frühe, großzellige Vorstufe ohne Unterformangabe, mit abweichendem bläulichem Färbeton – Vergleich zu Pro-, Myelo- und Metamyelozyt des Bestands."),
    dict(datei=_D + "ig/MY_494276.jpg", titel="Myelozyt mit rundem Kern und spezifischer Granulation",
         befund_kurz="Myelozyt", diagnose="Unreifer Granulozyt: Myelozyt", label="ig (Dateipräfix MY = Myelozyt)",
         beschreibung=_MGG + ("Runde Zelle mit rundlich-ovalem, leicht exzentrischem Kern mit mäßig grobem Chromatin, ohne "
                              "Einkerbung; das Zytoplasma ist blassrosa-violett mit feinen rötlich-violetten Granula, am linken Rand "
                              "dichter. Ringsum normochrome Erythrozyten."),
         lernhinweise=("Myelozyten haben einen runden bis ovalen Kern ohne Einbuchtung und bereits spezifische Granula; der "
                       "Metamyelozyt zeigt einen nierenförmig eingebuchteten Kern. Im Blut Gesunder kommen sie nicht vor."),
         vielfalt="Zweiter Myelozyt: etwas kleiner und mit randbetonter Granulation im Vergleich zum Bestandsbild."),
    dict(datei=_D + "lymphocyte/LY_349836.jpg", titel="Lymphozyt mit schmalem hellblauem Zytoplasmasaum",
         befund_kurz="Lymphozyt-mittelgross", diagnose="Normalbefund: Lymphozyt", label="lymphocyte (Dateipräfix LY)",
         beschreibung=_MGG + ("Rundliche Zelle, etwas größer als ein Erythrozyt, mit großem, rundem bis leicht ovalem Kern mit "
                              "dichtem, schollig verklumptem Chromatin und schmalem hellblauem Zytoplasmasaum, rechts oben etwas "
                              "breiter. Links unten am Bildrand angeschnittenes violettes Material (vermutlich Zellfragment)."),
         lernhinweise=("Lymphozyten: hohe Kern-Plasma-Relation, dichtes Chromatin, hellblaues agranuläres Zytoplasma. Reaktive "
                       "Lymphozyten sind größer mit breitem basophilem Zytoplasma (z. B. Mononukleose); DD Monozyt (lockeres "
                       "Chromatin, gefalteter Kern)."),
         vielfalt="Mittelgroßer Lymphozyt mit sichtbarem Zytoplasmasaum – zwischen kleinem und großem Lymphozyten des Bestands."),
    dict(datei=_D + "lymphocyte/LY_530877.jpg", titel="Kleiner Lymphozyt mit Zytoplasmaausstülpung",
         befund_kurz="Lymphozyt-klein-Ausstuelpung", diagnose="Normalbefund: Lymphozyt", label="lymphocyte (Dateipräfix LY)",
         beschreibung=_MGG + ("Kleine runde Zelle etwa von Erythrozytengröße mit rundem, dichtem Kern, der fast die ganze Zelle "
                              "ausfüllt; nur ein sehr schmaler hellblauer Zytoplasmarand mit kleiner Ausstülpung am oberen Zellpol. "
                              "Links oben ein einzelner Thrombozyt, ringsum Erythrozyten."),
         lernhinweise=("Kleine Lymphozyten sind der häufigste Lymphozytentyp im Blut. Zytoplasmaausstülpungen sind meist "
                       "Präparationsartefakte; feine haarförmige Fortsätze an vielen Zellen ließen an eine Haarzellleukämie denken."),
         vielfalt="Sehr kleine Zelle mit minimalem Zytoplasma und Ausstülpung; Thrombozyt als Größenvergleich."),
    dict(datei=_D + "monocyte/MO_869213.jpg", titel="Monozyt mit gefaltetem Kern und graublauem Zytoplasma",
         befund_kurz="Monozyt-gefalteter-Kern", diagnose="Normalbefund: Monozyt", label="monocyte (Dateipräfix MO)",
         beschreibung=_MGG + ("Große ovale Zelle (etwa doppelter Erythrozytendurchmesser) mit großem, gefaltetem bis nierenförmig "
                              "eingebuchtetem Kern mit lockerem, netzartigem Chromatin. Breites, graublaues, mattes Zytoplasma "
                              "(„Milchglas“) mit feiner, staubartiger Granulation; ringsum dicht liegende Erythrozyten."),
         lernhinweise=("Monozyten sind die größten Leukozyten: gefalteter, nierenförmiger Kern mit lockerem Chromatin, "
                       "graublaues Zytoplasma, evtl. Vakuolen. Monozytose: chronische Infektionen (Tbc, Endokarditis), "
                       "Erholungsphase nach Agranulozytose, CMML."),
         vielfalt="Großer ovaler Monozyt mit deutlich gefaltetem Kern, ohne Vakuolen."),
    dict(datei=_D + "monocyte/MO_340650.jpg", titel="Monozyt mit unregelmäßigen Zytoplasmaausläufern und Vakuolen",
         befund_kurz="Monozyt-amoeboid", diagnose="Normalbefund: Monozyt", label="monocyte (Dateipräfix MO)",
         beschreibung=_MGG + ("Große Zelle mit unregelmäßig ausgezogener, gelappter Zytoplasmakontur (pseudopodienartige "
                              "Ausläufer) und blassblauem Zytoplasma mit mehreren klaren Vakuolen; der Kern ist gefaltet bzw. "
                              "eingekerbt mit netzartigem Chromatin. Die Zelle überlagert teilweise benachbarte Erythrozyten."),
         lernhinweise=("Monozyten breiten sich im Ausstrich oft amöboid aus – kein Malignitätszeichen. Vakuolen treten bei "
                       "Infektionen/Sepsis oder als Lagerungsartefakt im EDTA-Blut auf."),
         vielfalt="Amöboide Form mit Ausläufern – Gegenstück zum runden typischen Monozyten; Vakuolen wie im Bestandsbild, zusätzlich unregelmäßige Kontur."),
    dict(datei=_D + "neutrophil/SNE_700139.jpg", titel="Segmentkerniger Neutrophiler mit vier bis fünf Segmenten",
         befund_kurz="Neutrophiler-segmentkernig-vielsegmentiert", diagnose="Normalbefund: segmentkerniger neutrophiler Granulozyt",
         label="neutrophil (Dateipräfix SNE = segmented neutrophil)",
         beschreibung=_MGG + ("Runde Zelle mit blassrosa, fein granuliertem Zytoplasma und langgestrecktem, S-förmig gewundenem "
                              "Kern aus vier bis fünf durch schmale Chromatinbrücken verbundenen Segmenten. Links oben ein kleiner "
                              "Thrombozyt, ringsum Erythrozyten."),
         lernhinweise=("Normal sind 2–5 Segmente; Hypersegmentierung (≥ 6 Segmente bzw. > 5 % mit 5 Segmenten) spricht für "
                       "Vitamin-B12-/Folsäuremangel. Eine einzelne Zelle wie diese ist noch kein Beweis."),
         vielfalt="Viele Segmente (vier bis fünf) – Gegenstück zum Stabkernigen und zum typischen Segmentkernigen des Bestands; Anlass für das Thema Hypersegmentierung."),
    dict(datei=_D + "neutrophil/NEUTROPHIL_292100.jpg", titel="Neutrophiler Granulozyt bei abweichendem Färbeton",
         befund_kurz="Neutrophiler-Faerbeton-blaeulich", diagnose="Normalbefund: neutrophiler Granulozyt",
         label="neutrophil (Dateipräfix NEUTROPHIL, Unterform nicht angegeben)",
         beschreibung=_MGG + ("Kühler, bläulich-lila Hintergrund mit blassen Erythrozyten. Runde Zelle mit hell-lila, fein "
                              "granuliertem Zytoplasma und kompaktem, dunkelviolettem, mehrfach eingeschnürtem Kern (Segmentierung "
                              "angedeutet). Unterhalb der Zelle ein kleines dunkles Partikel."),
         lernhinweise=("Färbeton und Farbsättigung schwanken je nach Färbecharge, pH und Gerät; zugeordnet wird über Kernform "
                       "und Granulation, nicht über die Farbe allein."),
         vielfalt="Andere Färbecharge (bläulicher Hintergrund), Unterform im Datensatz nicht angegeben – zeigt die Variabilität der Färbung."),
    dict(datei=_D + "platelet/PLATELET_162155.jpg", titel="Mehrere Thrombozyten unterschiedlicher Größe",
         befund_kurz="Thrombozyten-Groessenvarianz", diagnose="Normalbefund: Thrombozyten", label="platelet (Dateipräfix PLATELET)",
         beschreibung=_MGG + ("Unterhalb der Bildmitte ein rundlicher Thrombozyt mit violetter, körniger Granulomere und blassem "
                              "Randsaum (Hyalomere), etwa ein Drittel so groß wie ein Erythrozyt; rechts oben zwei kleinere, dunklere "
                              "Thrombozyten. Ringsum normochrome Erythrozyten mit zentraler Aufhellung."),
         lernhinweise=("Thrombozyten sind kernlose Zellfragmente (2–4 µm) mit zentraler Granulomere. Große Thrombozyten finden "
                       "sich bei gesteigertem Umsatz (ITP) oder angeborenen Makrothrombozytopathien; Aggregate im EDTA-Blut "
                       "können eine Pseudothrombozytopenie vortäuschen."),
         vielfalt="Mehrere Thrombozyten mit sichtbarer Größenvarianz – Ergänzung zu Einzelthrombozyt und aufliegendem Thrombozyten des Bestands."),
    dict(datei=_D + "platelet/PLATELET_345512.jpg", titel="Einzelner runder Thrombozyt mit deutlicher Granulomere",
         befund_kurz="Thrombozyt-rund-Granulomere", diagnose="Normalbefund: Thrombozyt", label="platelet (Dateipräfix PLATELET)",
         beschreibung=_MGG + ("Bildmittig ein einzelner runder Thrombozyt mit dichter, violetter, körniger Granulomere und "
                              "schmalem hellem Randsaum, deutlich kleiner als die umgebenden normochromen Erythrozyten; keine "
                              "weiteren Zellen im Bildfeld."),
         lernhinweise=("Im Ausstrich entsprechen etwa 8–20 Thrombozyten pro Ölimmersionsfeld einer normalen Zahl. Die "
                       "Granulomere enthält α- und dichte Granula (Gerinnungsfaktoren, ADP, Serotonin)."),
         vielfalt="Typischer, gut abgegrenzter Einzelthrombozyt mit kräftiger Granulomere – Vergleichsbild zur Größenvarianz."),
]

VF_BESTAND = {  # Dateiname -> Feld „vielfalt“ der bestehenden Einträge
    "BNE_567645.jpg": "Typischer stabkerniger Neutrophiler (Thema Linksverschiebung).",
    "SNE_981851.jpg": "Typischer segmentkerniger Neutrophiler.",
    "PMY_672319.jpg": "Einziger Promyelozyt – früheste Stufe der unreifen Granulozyten im Archiv.",
    "MY_403116.jpg": "Typischer Myelozyt.",
    "MMY_185197.jpg": "Einziger Metamyelozyt (nierenförmiger Kern).",
    "EO_230241.jpg": "Typischer Eosinophiler.",
    "EO_702365.jpg": "Eosinophiler mit zwei getrennten Kernlappen.",
    "BA_476192.jpg": "Typischer Basophiler.",
    "BA_533987.jpg": "Basophiler mit randständigen Granula.",
    "LY_154914.jpg": "Typischer kleiner Lymphozyt.",
    "LY_581436.jpg": "Großer Lymphozyt mit breitem Zytoplasma.",
    "MO_187065.jpg": "Typischer Monozyt.",
    "MO_778543.jpg": "Monozyt mit Zytoplasmavakuolen.",
    "ERB_59475.jpg": "Erythroblast einer früheren Reifungsstufe.",
    "ERB_956878.jpg": "Orthochromatischer Erythroblast (späte Reifungsstufe).",
    "PLATELET_447979.jpg": "Typischer Einzelthrombozyt.",
    "PLATELET_719220.jpg": "Thrombozyten, einer einem Erythrozyten aufliegend (Fallstrick Einschlusskörper).",
}


def vielfalt():
    m = kt.Manifest(KEY)
    z = None
    for a in VF_AUSWAHL:
        name = Path(a["datei"]).name
        lokal = RAW / "kandidaten" / Path(a["datei"]).parent.name / name
        if lokal.exists():
            daten = lokal.read_bytes()
        else:
            z = z or zipfile.ZipFile(INNER_LOCAL)
            daten = z.read(a["datei"])
        ziel = STAGE / f"PBC_{Path(name).stem}_{kt.slug(a['befund_kurz'])}.jpg"
        ziel.write_bytes(daten)
        e = dict(GEMEINSAM, geprueft="Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen")
        e.update(staging_datei=str(ziel), titel=a["titel"], befund_kurz=a["befund_kurz"],
                 diagnose=a["diagnose"], beschreibung=a["beschreibung"], lernhinweise=a["lernhinweise"],
                 label_original=a["label"], original_id=name, original_url=f"{ZIP_URL}#{INNER}#{a['datei']}",
                 vielfalt=a["vielfalt"])
        e["hinweise"] += (" Keine Personen-ID im Datensatz – Herkunft von einer anderen Person als bei den "
                          "übrigen Zellen derselben Klasse ist nicht belegbar.")
        m.add(**e)
        print("ok", ziel.name)
    rows = m.entries()  # nur Feld „vielfalt“ der bestehenden Einträge (Reihenfolge bleibt)
    for r in rows:
        if r["original_id"] in VF_BESTAND:
            r["vielfalt"] = VF_BESTAND[r["original_id"]]
    m.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(len(rows), "Manifest-Einträge")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("schritt", choices=["holen", "kandidaten", "finalisieren", "aufraeumen",
                                        "vielfalt_kandidaten", "vielfalt"])
    a = ap.parse_args()
    {"holen": holen, "kandidaten": kandidaten, "aufraeumen": aufraeumen,
     # „finalisieren“ schreibt die Bestandseinträge neu (ohne „vielfalt“) – danach VIELFALT wieder anwenden
     "finalisieren": lambda: (finalisieren(), vielfalt()),
     "vielfalt_kandidaten": vielfalt_kandidaten, "vielfalt": vielfalt}[a.schritt]()
