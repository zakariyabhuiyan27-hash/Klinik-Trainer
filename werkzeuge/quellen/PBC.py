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


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("schritt", choices=["holen", "kandidaten", "finalisieren", "aufraeumen"])
    a = ap.parse_args()
    {"holen": holen, "kandidaten": kandidaten, "finalisieren": finalisieren,
     "aufraeumen": aufraeumen}[a.schritt]()
