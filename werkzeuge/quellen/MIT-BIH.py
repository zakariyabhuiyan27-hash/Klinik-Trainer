"""MIT-BIH Arrhythmia Database (PhysioNet): kuratierte 10-s-Rhythmusstreifen (2 Kanäle).

Quelle:   mitdb 1.0.0, offizieller PhysioNet-Spiegel auf AWS S3 (physionet.org selbst ist in
          dieser Umgebung gesperrt): https://physionet-open.s3.amazonaws.com/mitdb/1.0.0/
Lizenz:   ODC-BY 1.0 laut PhysioNet-Projektseite (https://physionet.org/content/mitdb/1.0.0/,
          hier nicht erreichbar) und Lizenzliste des Projekts. Im S3-Ordner und im ZIP liegt
          keine LICENSE.txt -> Hinweis im Manifest, vor Veröffentlichung einmal gegenprüfen.

Ablauf:
1. Je ausgewähltem Record nur .hea/.atr/.dat laden (je ca. 2 MB) nach kt.raw_dir("MIT-BIH").
2. 10-s-Fenster (Startzeit aus der Sichtung) mit 3 s Vor-/Nachlauf phasenneutral filtern:
   Hochpass 0,5 Hz, Tiefpass 100 Hz (= analoge Bandbreite der Datenbank), Netzbrumm-Notch
   60 Hz; bei den mit doppelter Geschwindigkeit digitalisierten Bändern (112, 115-124, 205,
   220, 223, 230-234) liegt das Brummen bei 30 Hz und Vielfachen -> Notch 30/60/90 Hz.
3. Beide Kanäle als Rhythmusstreifen untereinander rendern (25 mm/s, 10 mm/mV, rosa
   mm-Raster, Eichzacke, Ableitungsname). Keine Annotationen/Diagnose im Bild (Quiz-tauglich).
4. Manifest-Einträge schreiben. Texte unten in AUSWAHL (Befund am gerenderten Streifen
   visuell geprüft); label_original wird aus den Referenzannotationen (.atr) im Fenster und
   den Header-Notizen automatisch erzeugt.

Auswahl: Sichtung aller 48 Records (Schlag-/Rhythmusstatistik, Kandidatenfenster in
staging/MIT-BIH/_intern/). LBBB/RBBB bewusst nicht als Streifen (12-Kanal-Beispiele aus PTB-XL).

Aufruf:  python3 -I MIT-BIH.py [--nur-render]
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge")
import kt_common as kt
import kt_biosignale as bs

import argparse
import warnings
from collections import Counter

import numpy as np
import wfdb

warnings.filterwarnings("ignore", category=DeprecationWarning)  # wfdb 6.x: rdrecord veraltet, aber nutzbar

KEY = "MIT-BIH"
BASE = "https://physionet-open.s3.amazonaws.com/mitdb/1.0.0/"
DATENSATZ_URL = "https://doi.org/10.13026/C2F305"
DAUER = 10.0
DOPPELT = {"112", "115", "116", "117", "118", "119", "121", "122", "123", "124", "205", "220",
           "223", "230", "231", "232", "233", "234"}   # laut intro.htm mit 2-facher Geschwindigkeit digitalisiert

ZITATION = (
    "Moody GB, Mark RG. The impact of the MIT-BIH Arrhythmia Database. IEEE Eng Med Biol Mag "
    "2001;20(3):45-50. doi:10.1109/51.932724. – Moody GB, Mark RG. MIT-BIH Arrhythmia Database "
    "(version 1.0.0). PhysioNet 2005. doi:10.13026/C2F305. – Goldberger AL, Amaral LAN, Glass L, "
    "et al. PhysioBank, PhysioToolkit, and PhysioNet: components of a new research resource for "
    "complex physiologic signals. Circulation 2000;101(23):e215-e220."
)
URHEBER = ("Moody GB, Mark RG (Massachusetts Institute of Technology / Beth Israel Hospital "
           "Arrhythmia Laboratory, Boston); veröffentlicht über PhysioNet")
NAMENSNENNUNG = ("EKG: MIT-BIH Arrhythmia Database, Moody & Mark, PhysioNet, ODC-BY 1.0, "
                 "bearbeitet (Ausschnitt aus Rohdaten gerendert)")
GEPRUEFT = "Ja – Befund im gerenderten Streifen visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
MODALITAET = ("Langzeit-EKG (Holter, 1975–1979), 2 Kanäle, 360 Hz; 10-s-Rhythmusstreifen, "
              "25 mm/s, 10 mm/mV")
LIZENZ_HINWEIS = ("Lizenzangabe ODC-BY 1.0 gemäß PhysioNet-Projektseite und Lizenzliste des Projekts; "
                  "physionet.org ist in der Kurationsumgebung gesperrt und der S3-Spiegel enthält keine "
                  "LICENSE.txt – vor Veröffentlichung einmal auf physionet.org/content/mitdb/1.0.0/ gegenprüfen.")

KARDIO = "Kardiologie; Innere Medizin"
KARDIO_NOTF = "Kardiologie; Innere Medizin; Notfallmedizin"
KARDIO_AM = "Kardiologie; Innere Medizin; Allgemeinmedizin"

# Bedeutung der Original-Annotationssymbole (WFDB/MIT-BIH, englische Originalbezeichnungen)
SCHLAG = {"N": "Normal beat", "L": "Left bundle branch block beat", "R": "Right bundle branch block beat",
          "A": "Atrial premature beat", "a": "Aberrated atrial premature beat",
          "J": "Nodal (junctional) premature beat", "S": "Supraventricular premature beat",
          "V": "Premature ventricular contraction", "F": "Fusion of ventricular and normal beat",
          "!": "Ventricular flutter wave", "e": "Atrial escape beat", "j": "Nodal (junctional) escape beat",
          "E": "Ventricular escape beat", "/": "Paced beat", "f": "Fusion of paced and normal beat",
          "Q": "Unclassifiable beat", "x": "Non-conducted P-wave (blocked APB)"}
RHYTHMUS = {"(AB": "Atrial bigeminy", "(AFIB": "Atrial fibrillation", "(AFL": "Atrial flutter",
            "(B": "Ventricular bigeminy", "(BII": "2° heart block", "(IVR": "Idioventricular rhythm",
            "(N": "Normal sinus rhythm", "(NOD": "Nodal (A-V junctional) rhythm", "(P": "Paced rhythm",
            "(PREX": "Pre-excitation (WPW)", "(SBR": "Sinus bradycardia",
            "(SVTA": "Supraventricular tachyarrhythmia", "(T": "Ventricular trigeminy",
            "(VFL": "Ventricular flutter", "(VT": "Ventricular tachycardia"}

# ---------------------------------------------------------------------------
# Auswahl: (Record, Startzeit in s) -> Texte. Frequenzen/Intervalle aus den Referenz-
# annotationen (R-Zacken-Zeitpunkte) berechnet, Morphologie am gerenderten Streifen geprüft.
AUSWAHL = [
    dict(
        rec="100", t0=67.0, befund_kurz="Sinusrhythmus", fachgebiet=KARDIO_AM,
        titel="Normaler Sinusrhythmus im Langzeit-EKG",
        diagnose="Normaler Sinusrhythmus (Datensatz: Rhythmus „(N“, alle Schläge als normal annotiert)",
        beschreibung=(
            "Zehn-Sekunden-Rhythmusstreifen aus einem Langzeit-EKG mit den Ableitungen MLII (modifizierte "
            "Ableitung II, Brustwandelektroden) und V5. Regelmäßiger Rhythmus mit 12 Kammerkomplexen in 10 s, "
            "RR-Abstände 0,78–0,86 s (Frequenz ca. 75/min). Vor jedem schmalen QRS-Komplex steht eine "
            "positive P-Welle mit gleichbleibender PQ-Zeit. ST-Strecken ohne Hebung oder Senkung; die "
            "T-Wellen sind in diesen modifizierten Holter-Ableitungen flach. Keine Extrasystolen, keine Pausen."),
        lernhinweise=(
            "Sinusrhythmus: vor jedem QRS eine P-Welle, P positiv in II, konstante PQ-Zeit, Frequenz "
            "60–100/min. Frequenz am Streifen abschätzen: 300 geteilt durch die Zahl der großen Kästchen "
            "zwischen zwei R-Zacken (hier ca. 4 → ca. 75/min) oder Zahl der QRS-Komplexe in 10 s × 6."),
        hinweise_extra="Medikation laut Datensatz: Methyldopa (Aldomet), Propranolol (Inderal).",
    ),
    dict(
        rec="220", t0=43.0, befund_kurz="Supraventrikulaere-Extrasystole", fachgebiet=KARDIO_AM,
        titel="Einzelne supraventrikuläre Extrasystole bei Sinusrhythmus",
        diagnose="Sinusrhythmus mit einer atrialen (supraventrikulären) Extrasystole (Datensatz: Schlag „A“)",
        beschreibung=(
            "Rhythmusstreifen (MLII und V1) mit regelmäßigem Sinusrhythmus um 72/min (RR ca. 0,82 s), "
            "kleine P-Wellen vor jedem QRS-Komplex, in MLII feine hochfrequente Grundlinienunruhe. Bei etwa 6,8 s fällt ein Schlag vorzeitig ein "
            "(Kopplungsintervall 0,54 s statt 0,83 s); sein QRS-Komplex ist schmal und gleicht den "
            "Sinusschlägen, die vorzeitige P-Welle verbirgt sich im Ende der vorangehenden T-Welle. "
            "Die nachfolgende Pause (0,98 s) ist nicht kompensatorisch: Das Intervall, das die Extrasystole "
            "einschließt (1,52 s), ist kürzer als zwei normale Zyklen (ca. 1,65 s). Danach läuft der "
            "Sinusrhythmus unverändert weiter."),
        lernhinweise=(
            "Supraventrikuläre Extrasystole: vorzeitige, oft deformierte oder in der T-Welle versteckte "
            "P-Welle mit meist schmalem, normal konfiguriertem QRS. Der Sinusknoten wird zurückgesetzt, "
            "daher ist die Pause meist nicht kompensatorisch – anders als bei der ventrikulären Extrasystole."),
        hinweise_extra="Medikation laut Datensatz: Digoxin.",
    ),
    dict(
        rec="209", t0=417.5, befund_kurz="Supraventrikulaere-Tachykardie-Beginn", fachgebiet=KARDIO_NOTF,
        titel="Plötzlicher Beginn einer supraventrikulären Tachykardie",
        diagnose=("Paroxysmale supraventrikuläre Tachykardie, Beginn einer Episode (Datensatz: Rhythmus "
                  "„(SVTA“ = supraventrikuläre Tachyarrhythmie, Schläge als atriale Extrasystolen „A“)"),
        beschreibung=(
            "Rhythmusstreifen (MLII und V1). In den ersten 4 s Sinusrhythmus um 100/min (RR 0,55–0,68 s) "
            "mit P-Welle vor jedem QRS-Komplex. Bei ca. 4,1 s setzt mit einem vorzeitigen "
            "supraventrikulären Schlag schlagartig eine regelmäßige Schmalkomplextachykardie mit "
            "RR-Abständen von 0,36–0,40 s (ca. 160/min) ein, die bis zum Ende des Ausschnitts anhält. "
            "Die QRS-Komplexe bleiben schmal und gleichförmig; P-Wellen sind während der Tachykardie "
            "nicht mehr sicher vor den QRS-Komplexen abzugrenzen. In V1 sind alle Ausschläge sehr klein."),
        lernhinweise=(
            "Abrupter Beginn (oft durch eine Extrasystole ausgelöst) und eine regelmäßige "
            "Schmalkomplextachykardie sprechen für eine paroxysmale SVT (z. B. AV-Knoten-Reentry oder "
            "atriale Tachykardie); eine Sinustachykardie beschleunigt dagegen allmählich. Bei stabilem "
            "Kreislauf zuerst vagale Manöver, dann Adenosin."),
        hinweise_extra=("Medikation laut Datensatz: Methyldopa (Aldomet), Hydrochlorothiazid (Hydrodiuril), "
                        "Propranolol (Inderal)."),
    ),
    dict(
        rec="119", t0=1293.0, befund_kurz="Ventrikulaerer-Bigeminus", fachgebiet=KARDIO,
        titel="Ventrikulärer Bigeminus",
        diagnose=("Ventrikulärer Bigeminus (Datensatz: Rhythmus „(B“, Sinusschläge „N“ im Wechsel mit "
                  "ventrikulären Extrasystolen „V“)"),
        beschreibung=(
            "Rhythmusstreifen (MLII und V1) mit regelmäßigem Wechsel von Sinusschlag und ventrikulärer "
            "Extrasystole (je 5 im Ausschnitt). Die Sinusschläge zeigen eine P-Welle und einen schmalen "
            "QRS-Komplex; nach einem festen Kopplungsintervall von 0,51–0,61 s folgt jeweils ein breiter, "
            "deformierter Kammerkomplex ohne vorausgehende P-Welle, in MLII hoch positiv mit tief "
            "negativer, diskordanter Nachschwankung, in V1 tief negativ mit positiver T-Welle. Alle "
            "Extrasystolen sind formgleich (monomorph). Auf jede Extrasystole folgt eine Pause von "
            "1,33–1,47 s, sodass zwischen zwei Sinusschlägen etwa zwei Sinuszyklen liegen (kompensatorische Pause)."),
        lernhinweise=(
            "Bigeminus: Jeder zweite Schlag ist eine Extrasystole. Hämodynamisch schwache Extrasystolen "
            "erzeugen oft keinen tastbaren Puls (Pulsdefizit, Pulsoxymeter zählt halbe Frequenz). Monomorphe "
            "VES mit fixer Kopplung sprechen für einen Fokus; Elektrolyte, Ischämie, Medikamente "
            "(z. B. Digitalis) und strukturelle Herzerkrankung abklären."),
        hinweise_extra="Medikation laut Datensatz: Procainamid (Pronestyl).",
    ),
    dict(
        rec="114", t0=335.0, reihenfolge=("MLII", "V5"), befund_kurz="Ventrikulaeres-Couplet",
        fachgebiet=KARDIO,
        titel="Ventrikuläres Couplet (zwei Extrasystolen in Folge)",
        diagnose="Sinusrhythmus mit ventrikulärem Couplet (Datensatz: zwei aufeinanderfolgende Schläge „V“)",
        beschreibung=(
            "Rhythmusstreifen (oben MLII, unten V5) mit Sinusrhythmus um 57/min (RR 0,97–1,07 s), "
            "P-Wellen vor jedem schmalen QRS-Komplex. Bei ca. 4,1 s folgen zwei breite, deformierte "
            "Kammerkomplexe unmittelbar aufeinander (Couplet): Der erste fällt etwa zum erwarteten "
            "Zeitpunkt des nächsten Sinusschlags ein, der zweite folgt bereits nach 0,43 s. Beide Komplexe "
            "sind deutlich verbreitert, in MLII überwiegend negativ, mit diskordanter Repolarisation. "
            "Danach Pause von ca. 1,6 s, anschließend wieder Sinusrhythmus."),
        lernhinweise=(
            "Couplet = zwei aufeinanderfolgende VES, Triplet = drei; ab drei VES in Folge mit einer "
            "Frequenz über 100/min spricht man von einer (nicht anhaltenden) ventrikulären Tachykardie. "
            "Couplets gelten als höhergradige ventrikuläre Ektopie und sind Anlass, nach einer "
            "strukturellen Herzerkrankung zu suchen."),
        hinweise_extra=("Im Original ist Kanal 1 V5 und Kanal 2 MLII; für das Bild wurde MLII nach oben "
                        "gestellt. Medikation laut Datensatz: Digoxin."),
    ),
    dict(
        rec="205", t0=297.5, befund_kurz="Nicht-anhaltende-Kammertachykardie", fachgebiet=KARDIO_NOTF,
        titel="Salven einer nicht anhaltenden ventrikulären Tachykardie",
        diagnose=("Nicht anhaltende ventrikuläre Tachykardie, zwei Salven mit 8 bzw. 10 Schlägen "
                  "(Datensatz: Rhythmus „(VT“)"),
        beschreibung=(
            "Rhythmusstreifen (MLII und V1). Nach einem Sinusschlag und einer supraventrikulären "
            "Extrasystole beginnt bei ca. 1,5 s eine Salve von 8 breiten, gleichförmigen Kammerkomplexen "
            "mit ca. 180/min (RR 0,30–0,35 s), die spontan endet. Es folgen zwei schmale Sinusschläge, "
            "dann ab ca. 5,7 s – eingeleitet von einem Fusionsschlag – eine zweite Salve von 10 Schlägen "
            "mit ca. 200/min, wiederum mit spontanem Ende und Rückkehr zu schmalen Komplexen. Die "
            "Kammerkomplexe der Salven sind breit und monomorph – in MLII überwiegend negativ, in V1 breit "
            "positiv – und haben keine vorausgehenden P-Wellen."),
        lernhinweise=(
            "Ventrikuläre Tachykardie: mindestens drei konsekutive breite Komplexe (≥ 120 ms) mit einer "
            "Frequenz über 100/min; „nicht anhaltend“, wenn sie innerhalb von 30 s spontan endet und "
            "hämodynamisch stabil ist. Fusionsschläge und AV-Dissoziation sprechen sicher für den "
            "ventrikulären Ursprung."),
        hinweise_extra=("Schlagzahlen und Zeitpunkte aus den Referenzannotationen. Medikation laut Datensatz: "
                        "Digoxin, Chinidin (Quinaglute)."),
    ),
    dict(
        rec="207", t0=1545.0, befund_kurz="Kammerflattern", fachgebiet=KARDIO_NOTF,
        titel="Kammerflattern",
        diagnose="Kammerflattern (Datensatz: Rhythmus „(VFL“, Flatterwellen „!“)",
        beschreibung=(
            "Rhythmusstreifen (MLII und V1) ohne abgrenzbare P-Wellen, QRS-Komplexe oder T-Wellen. In V1 "
            "regelmäßige, breite, sinusförmige Wellen hoher Amplitude mit einer Frequenz von ca. 190/min "
            "(Zykluslänge um 0,31 s), in MLII fragmentierte, ebenso schnelle Ausschläge mit wechselnder "
            "Amplitude, am Ende kurz von hochfrequenten Störungen überlagert. Eine isoelektrische Linie "
            "zwischen den Wellen fehlt in V1 im gesamten Ausschnitt."),
        lernhinweise=(
            "Kammerflattern: haarnadel- bzw. sinusförmige Wellen, bei denen QRS-Komplex und T-Welle nicht "
            "mehr zu unterscheiden sind (meist 250–350/min; der Übergang zur sehr schnellen Kammertachykardie "
            "ist fließend). Funktionell meist Kreislaufstillstand mit Übergang in Kammerflimmern: sofortige "
            "Defibrillation und Reanimation nach ALS-Algorithmus."),
        hinweise_extra=("Record-Notiz: „This is an extremely difficult record.“ Die Datenbankbeschreibung "
                        "(records.htm) nennt für die Kammerflattern-Episoden dieses Records Frequenzen von "
                        "143–358/min. Medikation laut Datensatz: Digoxin, Chinidin (Quinaglute)."),
    ),
    dict(
        rec="221", t0=43.0, befund_kurz="Vorhofflimmern", fachgebiet=KARDIO_AM,
        titel="Vorhofflimmern mit normofrequenter Kammerantwort",
        diagnose="Vorhofflimmern (Datensatz: Rhythmus „(AFIB“)",
        beschreibung=(
            "Rhythmusstreifen (MLII und V1) mit völlig unregelmäßigen RR-Abständen zwischen 0,63 und 1,26 s "
            "(13 Kammerkomplexe in 10 s, mittlere Frequenz ca. 78/min). P-Wellen fehlen; die Grundlinie "
            "zwischen den Kammerkomplexen ist nahezu flach und zeigt nur feinste unregelmäßige Schwankungen "
            "(feinwelliges Flimmern). Die QRS-Komplexe sind schmal und untereinander gleichförmig, die "
            "T-Wellen in MLII positiv, in V1 flach negativ."),
        lernhinweise=(
            "Leitbefund Vorhofflimmern: absolute Arrhythmie der Kammern ohne P-Wellen. Flimmerwellen sind "
            "oft am besten in V1 zu sehen, können aber – wie hier – so fein sein, dass die Grundlinie fast "
            "flach wirkt; entscheidend ist dann die völlig unregelmäßige Schlagfolge. Unabhängig von der Kammerfrequenz immer das Schlaganfallrisiko "
            "(CHA₂DS₂-VA- bzw. CHA₂DS₂-VASc-Score) und die Antikoagulation prüfen."),
        hinweise_extra="Medikation laut Datensatz: Hydrochlorothiazid, Furosemid (Lasix).",
    ),
    dict(
        rec="202", t0=1527.0, befund_kurz="Vorhofflattern-2zu1", fachgebiet=KARDIO_NOTF,
        titel="Vorhofflattern mit überwiegend 2:1-Überleitung",
        diagnose=("Vorhofflattern mit 2:1-Überleitung (Datensatz: Rhythmus „(AFL“, Beginn der Episode nach "
                  "vorausgehendem Vorhofflimmern)"),
        beschreibung=(
            "Rhythmusstreifen (MLII und V1) mit schmalen QRS-Komplexen. In V1 sind zwischen den "
            "Kammerkomplexen regelmäßige, kleine positive Flatterwellen im Abstand von ca. 0,22–0,24 s "
            "(Vorhoffrequenz ca. 250–270/min) zu erkennen. In den ersten 3 s wechselt die Überleitung "
            "(RR 0,48–0,72 s), danach wird regelmäßig jede zweite Flatterwelle übergeleitet (2:1, RR "
            "0,44–0,49 s, Kammerfrequenz ca. 130/min). In MLII zeigen sich die Flatterwellen nur als "
            "flache Wellung der Grundlinie."),
        lernhinweise=(
            "Eine regelmäßige Schmalkomplextachykardie um 130–150/min sollte immer an Vorhofflattern mit "
            "2:1-Überleitung denken lassen – jede zweite Flatterwelle verbirgt sich im QRS-Komplex oder in "
            "der T-Welle. Typisches Flattern zeigt in II, III und aVF negative Sägezahnwellen, in V1 "
            "erscheinen die Flatterwellen meist positiv."),
        hinweise_extra=("Der Ausschnitt beginnt 0,2 s vor der Rhythmusannotation „(AFL“. Medikation laut "
                        "Datensatz: Digoxin, Hydrochlorothiazid, Propranolol (Inderal), Kaliumchlorid."),
    ),
    dict(
        rec="107", t0=61.0, befund_kurz="Schrittmacher-Kammerstimulation", fachgebiet=KARDIO,
        titel="Schrittmacherrhythmus mit ventrikulärer Stimulation",
        diagnose=("Schrittmacherrhythmus mit ventrikulärer Stimulation (Datensatz: Rhythmus „(P“, alle "
                  "Schläge „/“ = stimuliert); laut Record-Notiz zugrunde liegender AV-Block III. Grades"),
        beschreibung=(
            "Rhythmusstreifen (MLII und V1) mit regelmäßigen, breiten Kammerkomplexen um 70/min (RR "
            "0,82–0,89 s). Jeder Komplex beginnt mit einem schmalen, steilen Ausschlag – dem in dieser "
            "analogen Langzeitaufzeichnung abgeschwächt wiedergegebenen Stimulationsimpuls, in V1 als "
            "scharfe negative Zacke gut erkennbar. Es folgt ein breiter, schenkelblockartig deformierter "
            "QRS-Komplex mit diskordanter T-Welle; in V1 ist der QRS-Komplex überwiegend negativ "
            "(linksschenkelblockartig, typisch für die Stimulation aus dem rechten Ventrikel)."),
        lernhinweise=(
            "Rechtsventrikuläre Stimulation erzeugt breite, linksschenkelblockartige Komplexe; "
            "Ischämie- und Hypertrophiezeichen sind dann nicht beurteilbar. Beim Schrittmacher-EKG prüfen: "
            "Stimulation (Impuls vor jedem Komplex?), effektive Erregung (Capture) und korrekte Wahrnehmung "
            "(Sensing)."),
        hinweise_extra=("Laut Datenbankbeschreibung geben die analogen Bänder Schrittmacherimpulse nicht in "
                        "Originalamplitude wieder. Record-Notiz: „Complete heart block is present.“ "
                        "Medikation laut Datensatz: Digoxin."),
    ),
    dict(
        rec="231", t0=0.8, befund_kurz="AV-Block-II-Mobitz", fachgebiet=KARDIO_NOTF,
        titel="AV-Block II. Grades Typ Mobitz (Typ II)",
        diagnose=("AV-Block II. Grades Typ Mobitz II bei Rechtsschenkelblock (laut Record-Notiz; Schläge als "
                  "„R“ = Rechtsschenkelblock annotiert, nicht übergeleitete P-Welle als Kommentar „MISSB“)"),
        beschreibung=(
            "Rhythmusstreifen (MLII und V1) mit Sinusrhythmus um 65/min (PP ca. 0,9 s). Die QRS-Komplexe "
            "sind verbreitert, mit hoher, breiter R'-Zacke in V1 (Rechtsschenkelblock-Bild). Die PQ-Zeit "
            "ist über den gesamten Streifen konstant. Bei ca. 5 s folgt einer zeitgerecht einfallenden "
            "P-Welle kein QRS-Komplex; die entstehende Pause (1,74 s) entspricht genau zwei PP-Intervallen. "
            "Danach wird wieder jede P-Welle mit unveränderter PQ-Zeit übergeleitet."),
        lernhinweise=(
            "Mobitz II: plötzlicher Ausfall der Überleitung ohne vorherige PQ-Verlängerung, meist "
            "infrahisäre Blockierung (oft mit Schenkelblock) – hohes Risiko eines totalen AV-Blocks, daher "
            "in der Regel Schrittmacherindikation. Beim Typ Wenckebach (Mobitz I) verlängert sich die "
            "PQ-Zeit dagegen bis zum Ausfall."),
        hinweise_extra=("Record-Notiz: „AV conduction is quite abnormal with periods of 2:1 AV block, examples "
                        "of Mobitz II block, and right bundle branch block which appears to be rate-related.“ "
                        "Keine Medikation laut Datensatz."),
    ),
    dict(
        rec="231", t0=99.0, befund_kurz="AV-Block-2zu1", fachgebiet=KARDIO_NOTF,
        titel="AV-Block II. Grades mit 2:1-Überleitung",
        diagnose=("AV-Block II. Grades mit 2:1-Überleitung (Datensatz: Rhythmus „(BII“, nicht übergeleitete "
                  "P-Wellen als Kommentar „MISSB“)"),
        beschreibung=(
            "Rhythmusstreifen (MLII und V1): regelmäßige P-Wellen mit ca. 70/min (PP ca. 0,86 s), von denen "
            "nur jede zweite übergeleitet wird. Die übergeleiteten P-Wellen stehen mit normaler, konstanter "
            "PQ-Zeit vor dem QRS-Komplex, die blockierten liegen kurz nach der T-Welle. Daraus ergibt sich "
            "eine regelmäßige Kammerfrequenz von nur ca. 35/min (RR 1,66–1,76 s). Die QRS-Komplexe sind "
            "in diesem Abschnitt schmal."),
        lernhinweise=(
            "Beim 2:1-Block lässt sich Typ Mobitz I nicht sicher von Mobitz II unterscheiden, weil nie zwei "
            "übergeleitete Schläge hintereinander vorliegen. Für Mobitz II sprechen ein breiter QRS-Komplex, "
            "Mobitz-II-Episoden an anderer Stelle und fehlende Besserung unter Atropin oder Belastung."),
        hinweise_extra=("Gleiche Patientin wie im Mobitz-II-Streifen (Record 231); dort Rechtsschenkelblock, "
                        "hier bei niedriger Kammerfrequenz schmale QRS-Komplexe (laut Record-Notiz "
                        "frequenzabhängiger Rechtsschenkelblock). Keine Medikation laut Datensatz."),
    ),
    dict(
        rec="105", t0=1645.0, befund_kurz="Bewegungsartefakt", fachgebiet=KARDIO_AM,
        titel="Artefakte im Langzeit-EKG (Pseudotachykardie)",
        diagnose=("Sinusrhythmus mit hochgradigen Bewegungs-/Muskelartefakten (Datensatz: Rhythmus „(N“, "
                  "Signalqualitäts-Annotationen „~“; Record mit „high-grade noise and artifact“)"),
        beschreibung=(
            "Rhythmusstreifen (MLII und V1). In der ersten Hälfte regelmäßige schmale QRS-Komplexe um "
            "88/min (RR 0,66–0,71 s) bei unruhiger Grundlinie. Ab etwa 5 s treten in MLII grobe, "
            "unregelmäßige Ausschläge von bis zu ca. 3 mV auf, die breite Kammerkomplexe einer "
            "Tachykardie vortäuschen; V1 ist erst gegen Ende stärker gestört. Zwischen den Störungen "
            "lassen sich die schmalen QRS-Komplexe im gleichen Rhythmus weiterverfolgen – der Grundrhythmus "
            "läuft durch die Störung hindurch."),
        lernhinweise=(
            "Artefakt oder Kammertachykardie? Schmale QRS-Komplexe, die im Takt des Grundrhythmus durch "
            "die „Tachykardie“ hindurchlaufen, beweisen ein Artefakt (z. B. Zittern, Zähneputzen, "
            "Elektrodenbewegung). Vor jeder Therapie Patient, Puls und Elektroden prüfen."),
        hinweise_extra=("Record-Notiz: „The predominant feature of this tape is high-grade noise and artifact.“ "
                        "Medikation laut Datensatz: Digoxin, Nitropaste, Procainamid (Pronestyl)."),
    ),
]


# --------------------------------------------------------------------------- Vielfalt (Nachtrag 15.12.2026)
# Weitere Patientinnen/Patienten zu vorhandenen Befunden. Fenster automatisch gewählt (erster Abschnitt des
# Rhythmuslabels mit >= 40 s, Fensterbeginn 15 s nach Abschnittsbeginn; Bigeminus >= 12 s, +1 s; VT: 2 s vor
# Beginn der Salve; kein Rausch-Label '~' im Fenster), Sichtung über Kontaktbögen (staging/MIT-BIH/_intern/vielfalt/).
_LERN = {e["befund_kurz"]: e["lernhinweise"] for e in AUSWAHL}
_KB = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"
VIELFALT = [
    dict(rec="103", t0=15.0, befund_kurz="Sinusrhythmus", fachgebiet=KARDIO_AM, geprueft=_KB,
         titel="Normaler Sinusrhythmus im Langzeit-EKG (weiterer Patient)",
         diagnose="Normaler Sinusrhythmus (Datensatz: Rhythmus „(N“, alle Schläge als normal annotiert)",
         beschreibung=("Zehn-Sekunden-Rhythmusstreifen mit den Ableitungen MLII und V2. Regelmäßiger Rhythmus mit 11 "
                       "schmalen QRS-Komplexen in 10 s (ca. 65–70/min); vor jedem QRS eine positive P-Welle mit konstanter "
                       "PQ-Zeit, T-Wellen in beiden Kanälen positiv. Saubere Aufzeichnung ohne Extrasystolen."),
         vielfalt="Anderer Patient (männlich, Alter unbekannt) mit zweitem Kanal V2 statt V5 und etwas niedrigerer Frequenz.",
         hinweise_extra="Medikation laut Datensatz: Diapres (Clonidin), Xyloprim (Allopurinol)."),
    dict(rec="113", t0=15.0, befund_kurz="Sinusrhythmus", fachgebiet=KARDIO_AM, geprueft=_KB,
         titel="Sinusrhythmus mit aberrant geleiteter Extrasystole",
         diagnose="Sinusrhythmus mit einer aberrant geleiteten supraventrikulären Extrasystole (Annotation „a“)",
         beschreibung=("Ableitungen MLII und V1. Sinusrhythmus um 60/min mit leicht wechselnden RR-Abständen, vor jedem "
                       "schmalen QRS eine P-Welle; hohe, spitze T-Wellen in MLII. Am Streifenende ein vorzeitiger Schlag, "
                       "dessen QRS in V1 deutlich anders geformt ist – laut Annotation aberrant übergeleitete "
                       "supraventrikuläre Extrasystole."),
         vielfalt="Junge Frau (24 J.) ohne Medikation; Sinusrhythmus mit Frequenzvariabilität und einer aberrant geleiteten SVES.",
         hinweise_extra="Medikation laut Datensatz: keine."),
    dict(rec="201", t0=15.0, befund_kurz="Vorhofflimmern", fachgebiet=KARDIO_AM, geprueft=_KB,
         titel="Vorhofflimmern im Langzeit-EKG (weiterer Patient)",
         diagnose="Vorhofflimmern (Datensatz: Rhythmus „(AFIB“)",
         beschreibung=("Ableitungen MLII und V1. Unregelmäßig wechselnde RR-Abstände bei 16 schmalen QRS-Komplexen in 10 s "
                       "(ca. 95/min), keine abgrenzbaren P-Wellen; feinwellige, unruhige Grundlinie (Flimmerwellen), am "
                       "deutlichsten in V1."),
         vielfalt="Mann, 68 J., unter Digoxin, Hydrochlorothiazid und Propranolol; normo- bis leicht tachykardes Vorhofflimmern mit feinen Flimmerwellen.",
         hinweise_extra="Medikation laut Datensatz: Digoxin, Hydrochlorothiazid, Inderal (Propranolol), KCl."),
    dict(rec="219", t0=15.5, befund_kurz="Vorhofflimmern", fachgebiet=KARDIO_AM, geprueft=_KB,
         titel="Vorhofflimmern mit muldenförmigen ST-Senkungen",
         diagnose="Vorhofflimmern (Datensatz: Rhythmus „(AFIB“), Patient unter Digoxin",
         beschreibung=("Ableitungen MLII und V1. Unregelmäßige RR-Abstände mit 11 QRS-Komplexen in 10 s (ca. 65/min), keine "
                       "P-Wellen. In MLII nach jedem QRS-Komplex eine muldenförmige ST-Senkung, in V1 ebenfalls gesenkte "
                       "ST-Strecken mit negativen T-Wellen."),
         vielfalt="Mann (Alter unbekannt) unter Digoxin; langsameres Vorhofflimmern mit muldenförmigen ST-Senkungen (typisch für Digitaliswirkung, Kausalität im Datensatz nicht belegt).",
         hinweise_extra="Medikation laut Datensatz: Digoxin."),
    dict(rec="210", t0=15.0, befund_kurz="Vorhofflimmern", fachgebiet=KARDIO_AM, geprueft=_KB,
         titel="Vorhofflimmern mit ventrikulärer Extrasystole",
         diagnose="Vorhofflimmern (Datensatz: Rhythmus „(AFIB“) mit einer ventrikulären Extrasystole und einem Fusionsschlag",
         beschreibung=("Ableitungen MLII und V1. Unregelmäßige RR-Abstände bei 15 Kammerkomplexen in 10 s (ca. 90/min), "
                       "keine P-Wellen; zwei Komplexe mit abweichender Form – laut Annotation eine ventrikuläre "
                       "Extrasystole und ein Fusionsschlag. V1 insgesamt niedrigamplitudig."),
         vielfalt="Ältester Patient der Reihe (89 J.); Vorhofflimmern mit eingestreuten ventrikulären Ereignissen.",
         hinweise_extra="Medikation laut Datensatz: siehe label_original."),
    dict(rec="106", t0=761.0, befund_kurz="Ventrikulaerer-Bigeminus", fachgebiet=KARDIO, geprueft=_KB,
         titel="Ventrikulärer Bigeminus bei einer jungen Patientin",
         diagnose="Ventrikulärer Bigeminus (Datensatz: Rhythmus „(B“, 7 normale Schläge und 7 ventrikuläre Extrasystolen)",
         beschreibung=("Ableitungen MLII und V1. Regelmäßiger Wechsel aus einem normalen Schlag mit P-Welle und einer "
                       "vorzeitigen ventrikulären Extrasystole ohne vorausgehende P-Welle; die Extrasystolen sind breiter "
                       "und in ihrer Form wechselnd (in der zweiten Streifenhälfte breit und tief negativ in MLII). V1 mit "
                       "leichter Grundlinienunruhe."),
         vielfalt="Junge Frau (24 J.) unter Propranolol; Extrasystolen mit wechselnder Form.",
         hinweise_extra="Medikation laut Datensatz: Inderal (Propranolol)."),
    dict(rec="102", t0=15.0, befund_kurz="Schrittmacher-Kammerstimulation", fachgebiet=KARDIO, geprueft=_KB,
         reihenfolge=("V5", "V2"),
         titel="Schrittmacher-Kammerstimulation (Ableitungen V5 und V2)",
         diagnose="Schrittmacherrhythmus (Datensatz: Rhythmus „(P“, alle Schläge als stimuliert annotiert)",
         beschreibung=("Ableitungen V5 und V2 (in diesem Record keine MLII). Regelmäßige Kammerstimulation mit 12 breiten "
                       "QRS-Komplexen in 10 s (ca. 72/min); vor jedem Komplex ein kleiner, steiler Schrittmacher-Spike, in V5 "
                       "erkennbar. In V2 tiefe, breite QS-Komplexe mit diskordanter ST-Hebung und hoher positiver T-Welle."),
         vielfalt="Ältere Frau (84 J.) mit Bedarfsschrittmacher; andere Ableitungen (V5/V2) als der Schrittmacher-Streifen aus Record 107.",
         hinweise_extra="Medikation laut Datensatz: Digoxin."),
    dict(rec="214", t0=340.0, befund_kurz="Nicht-anhaltende-Kammertachykardie", fachgebiet=KARDIO_NOTF, geprueft=_KB,
         titel="Kurze Kammertachykardie-Salve bei Linksschenkelblock",
         diagnose="Kurze ventrikuläre Tachykardie (Datensatz: „(VT“ von 2,1 bis 4,4 s) bei Linksschenkelblock-Grundrhythmus",
         beschreibung=("Ableitungen MLII und V1. Grundrhythmus mit breiten Kammerkomplexen (laut Annotation "
                       "Linksschenkelblock-Schläge). Bei ca. 2–4 s eine Salve breiter, bizarr deformierter ventrikulärer "
                       "Komplexe, danach eine Pause und Fortsetzung des Grundrhythmus; ab ca. 8 s laut Annotation "
                       "ventrikulärer Trigeminus."),
         vielfalt="Mann, 53 J.; VT-Salve auf dem Boden eines Linksschenkelblocks – Abgrenzung breiter Grundschläge von ventrikulären Schlägen.",
         hinweise_extra="Medikation laut Datensatz: siehe label_original."),
    dict(rec="223", t0=576.5, befund_kurz="Nicht-anhaltende-Kammertachykardie", fachgebiet=KARDIO_NOTF, geprueft=_KB,
         titel="Monomorphe Kammertachykardie im Langzeit-EKG",
         diagnose="Ventrikuläre Tachykardie (Datensatz: „(VT“ ab 1,8 s, 15 ventrikuläre Schläge im Fenster)",
         beschreibung=("Ableitungen MLII und V1. Nach zwei normalen Schlägen ab ca. 1,8 s eine Folge breiter, gleichförmiger "
                       "ventrikulärer Komplexe mit einer Frequenz von etwa 110/min ohne zugeordnete P-Wellen; in V1 "
                       "überwiegend negative Komplexe."),
         vielfalt="Mann, 73 J.; eher langsame, monomorphe Kammertachykardie über den größten Teil des Streifens.",
         hinweise_extra="Medikation laut Datensatz: keine."),
]
for _e in VIELFALT:
    _e["lernhinweise"] = _LERN[_e["befund_kurz"]]
AUSWAHL = AUSWAHL + VIELFALT


def lade_record(rec: str):
    raw = kt.raw_dir(KEY)
    for ext in (".hea", ".atr", ".dat"):
        kt.download(BASE + rec + ext, raw / (rec + ext))
    r = wfdb.rdrecord(str(raw / rec))
    a = wfdb.rdann(str(raw / rec), "atr")
    return r, a


def patient_text(kommentare) -> str:
    """Header-Kommentar der MIT-BIH-Records: '<Alter> <Geschlecht> ...' (Alter -1 = unbekannt)."""
    teile = (kommentare[0].split() if kommentare else [])
    try:
        alter = int(teile[0])
    except (IndexError, ValueError):
        alter = -1
    sex = {"M": "männlich", "F": "weiblich"}.get(teile[1] if len(teile) > 1 else "", "")
    if not sex:
        return "unbekannt"
    return f"{sex}, {alter} Jahre" if alter > 0 else f"{sex}, Alter unbekannt"


def fenster(e):
    return int(round(e["t0"] * 360)), int(round((e["t0"] + DAUER) * 360))


def label_text(r, a, e) -> str:
    """Original-Annotationen im Fenster (Referenzannotationen .atr) + Header-Notizen."""
    s0, s1 = fenster(e)
    fs = r.fs
    sym = list(a.symbol)
    aux = [x.strip("\x00").strip() for x in a.aux_note]
    rh_start = [aux[i] for i in range(len(sym)) if sym[i] == "+" and a.sample[i] <= s0]
    rhythmus = rh_start[-1] if rh_start else "?"
    teile = [f"Rhythmus bei Fensterbeginn: {rhythmus} ({RHYTHMUS.get(rhythmus, '?')})"]
    wechsel = [f"{aux[i]} bei {dez((a.sample[i] - s0) / fs)} s" for i in range(len(sym))
               if sym[i] == "+" and s0 < a.sample[i] < s1]
    if wechsel:
        teile.append("Rhythmuswechsel: " + ", ".join(wechsel))
    schlaege = Counter(sym[i] for i in range(len(sym)) if s0 <= a.sample[i] < s1 and sym[i] in SCHLAG)
    teile.append("Schlag-Annotationen: " + ", ".join(f"{n} × {k} ({SCHLAG[k]})" for k, n in schlaege.most_common()))
    komm = [f"{sym[i]} {aux[i]} bei {dez((a.sample[i] - s0) / fs)} s".replace("  ", " ")
            for i in range(len(sym)) if s0 <= a.sample[i] < s1 and sym[i] in ('"', "~")]
    if komm:
        teile.append("Kommentar-/Signalqualitäts-Annotationen: " + ", ".join(komm))
    medis = " ".join(r.comments[1].split()) if len(r.comments) > 1 else ""
    notiz = " ".join(" ".join(r.comments[2:]).split())
    if medis:
        teile.append(f"Header – Medikation: \"{medis}\"")
    if notiz:
        teile.append(f"Header – Record-Notiz: \"{notiz}\"")
    return "; ".join(teile)


def render(r, e):
    fs = r.fs
    s0, s1 = fenster(e)
    pad = int(3 * fs)
    lo, hi = max(0, s0 - pad), min(r.sig_len, s1 + pad)
    notch = (30.0, 60.0, 90.0) if e["rec"] in DOPPELT else (60.0,)
    x = bs.filter_ekg(r.p_signal[lo:hi], fs, hp=0.5, lp=100.0, notch=notch)[s0 - lo:s1 - lo]
    namen = list(r.sig_name)
    reihenfolge = e.get("reihenfolge", namen)
    kanaele = [(n, x[:, namen.index(n)]) for n in reihenfolge]
    out = kt.staging_dir(KEY) / f"mitbih_{e['rec']}_{int(round(e['t0'] * 10)):05d}_{kt.slug(e['befund_kurz'])}.png"
    bs.render_streifen(kanaele, fs, out, dauer_s=DAUER)
    return out, notch, reihenfolge


def dez(x: float) -> str:
    """Eine Nachkommastelle mit deutschem Dezimalkomma, ohne überflüssige Null (67,0 -> 67)."""
    return f"{x:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def mmss(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}".replace(".", ",")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur-render", action="store_true", help="nur Bilder erzeugen, kein Manifest")
    args = ap.parse_args()
    raw = kt.raw_dir(KEY)
    kt.download(BASE + "RECORDS", raw / "RECORDS")
    man = kt.Manifest(KEY)
    erzeugt = set()
    for e in AUSWAHL:
        r, a = lade_record(e["rec"])
        out, notch, reihenfolge = render(r, e)
        erzeugt.add(str(out))
        print("gerendert:", out.name)
        if args.nur_render:
            continue
        notch_txt = "30/60/90 Hz (Band mit doppelter Geschwindigkeit digitalisiert)" if len(notch) > 1 else "60 Hz"
        bearbeitung = (
            f"10-s-Ausschnitt ({dez(e['t0'])}–{dez(e['t0'] + DAUER)} s der 30-min-Aufzeichnung) aus WFDB-Rohdaten "
            f"(360 Hz, 11 bit) gerendert: phasenneutrale Filterung (Hochpass 0,5 Hz, Tiefpass 100 Hz, "
            f"Netzbrumm-Notch {notch_txt}), Kanäle {' und '.join(reihenfolge)} untereinander als "
            "Rhythmusstreifen, 25 mm/s, 10 mm/mV, rosa Millimeterraster, Eichzacke 1 mV, "
            "Ableitungsbeschriftung; ca. 2040 px breit (7,7 px/mm). Keine Annotationen, keine Diagnose, "
            "kein Datum, keine ID im Bild.")
        man.add(
            quelle_key=KEY,
            staging_datei=str(out),
            fachgebiet=e["fachgebiet"],
            modalitaet=MODALITAET,
            modalitaet_kurz="EKG-Rhythmusstreifen",
            koerperregion="Herz (Reizbildung und Erregungsleitung)",
            befund_kurz=e["befund_kurz"],
            titel=e["titel"],
            diagnose=e["diagnose"],
            beschreibung=e["beschreibung"],
            lernhinweise=e["lernhinweise"],
            patient=patient_text(r.comments),
            label_original=label_text(r, a, e),
            original_id=(f"Record {e['rec']}, {dez(e['t0'])}–{dez(e['t0'] + DAUER)} s "
                         f"({mmss(e['t0'])}–{mmss(e['t0'] + DAUER)} min)"),
            original_url=BASE + e["rec"] + ".dat",
            datensatz_url=DATENSATZ_URL,
            lizenz="ODC-BY 1.0",
            lizenz_url=kt.LIZENZ_URLS["ODC-BY 1.0"],
            urheber=URHEBER,
            namensnennung=NAMENSNENNUNG,
            zitation=ZITATION,
            bearbeitung=bearbeitung,
            hinweise=("Diagnose laut Referenzannotationen des Datensatzes (Schlag- und Rhythmuslabels, von "
                      "zwei Kardiologen unabhängig erstellt und abgeglichen); Frequenzen/Intervalle aus den "
                      "annotierten R-Zacken-Zeitpunkten berechnet. Ableitungen der Holter-Aufzeichnung: "
                      "MLII = modifizierte Ableitung II, V1/V5 = modifizierte Brustwandableitungen (Elektroden "
                      "jeweils am Thorax). " + e.get("hinweise_extra", "") + " " + LIZENZ_HINWEIS).strip(),
            geprueft=e.get("geprueft", GEPRUEFT),
            vielfalt=e.get("vielfalt", ""),
        )
    if not args.nur_render:
        # veraltete Einträge/Bilder früherer Läufe entfernen
        for row in man.entries():
            if row["staging_datei"] not in erzeugt:
                man.remove(row["staging_datei"])
        for p in kt.staging_dir(KEY).glob("mitbih_*.png"):
            if str(p) not in erzeugt:
                p.unlink()
    print("fertig:", len(AUSWAHL), "Streifen")


if __name__ == "__main__":
    main()
