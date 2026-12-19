"""PTB-XL (PhysioNet): kuratierte 12-Kanal-Ruhe-EKGs als Standardausdruck.

Quelle:   PTB-XL 1.0.3, offizieller PhysioNet-Spiegel auf AWS S3 (physionet.org selbst ist
          in dieser Umgebung gesperrt):
          https://physionet-open.s3.amazonaws.com/ptb-xl/1.0.3/
Lizenz:   CC BY 4.0 (LICENSE.txt im Datensatzordner, geprüft)
Messwerte (nur für die Beschreibungen, optional mit --messwerte):
          PTB-XL+ 1.0.1, features/12sl_features.csv (GE-12SL-Algorithmus), CC BY 4.0
          https://physionet-open.s3.amazonaws.com/ptb-xl-plus/1.0.1/

Ablauf:
1. ptbxl_database.csv / scp_statements.csv / LICENSE.txt laden (Metadaten, Labels).
2. Für jede ausgewählte ecg_id nur die 500-Hz-Aufzeichnung (.hea/.dat, ca. 120 kB) laden.
3. Mit wfdb aus den lokalen Dateien lesen, phasenneutral filtern (0,5–150 Hz, 50-Hz-Notch)
   und als Standard-EKG-Ausdruck rendern (3×4 + Rhythmusstreifen II, 25 mm/s, 10 mm/mV,
   rosa mm-Raster, Eichzacke). Keine Diagnose im Bild (Quiz-tauglich).
4. Manifest-Einträge schreiben (Texte unten in AUSWAHL; Befund im Bild visuell geprüft).

Auswahlkriterien: validated_by_human == True, keine Rausch-/Drift-/Elektrodenflags,
kein Schrittmacher, Alter <= 89, Ziel-Label mit hoher Likelihood, klare Morphologie
(Kontaktbögen in staging/PTB-XL/_intern/ gesichtet).

Aufruf:  python3 -I PTB-XL.py [--nur-render] [--messwerte]
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge")
import kt_common as kt
import kt_biosignale as bs

import argparse
import ast
import warnings

import pandas as pd
import wfdb

warnings.filterwarnings("ignore", category=DeprecationWarning)  # wfdb 6.x: rdrecord veraltet, aber nutzbar

KEY = "PTB-XL"
BASE = "https://physionet-open.s3.amazonaws.com/ptb-xl/1.0.3/"
PLUS_12SL = "https://physionet-open.s3.amazonaws.com/ptb-xl-plus/1.0.1/features/12sl_features.csv"
DATENSATZ_URL = "https://doi.org/10.13026/kfzx-aw45"

ZITATION = (
    "Wagner P, Strodthoff N, Bousseljot R-D, Kreiseler D, Lunze FI, Samek W, Schaeffter T. "
    "PTB-XL, a large publicly available electrocardiography dataset. Sci Data 2020;7:154. "
    "doi:10.1038/s41597-020-0495-6. – Wagner P, Strodthoff N, Bousseljot R, Samek W, Schaeffter T. "
    "PTB-XL, a large publicly available electrocardiography dataset (version 1.0.3). PhysioNet 2022. "
    "doi:10.13026/kfzx-aw45. – Messwerte: Strodthoff N, Mehari T, Nagel C, et al. PTB-XL+, a "
    "comprehensive electrocardiographic feature dataset. Sci Data 2023;10:279 (PhysioNet, "
    "doi:10.13026/nqsf-pc74). – Goldberger AL, Amaral LAN, Glass L, et al. PhysioBank, "
    "PhysioToolkit, and PhysioNet: components of a new research resource for complex physiologic "
    "signals. Circulation 2000;101(23):e215-e220."
)
URHEBER = ("Wagner P, Strodthoff N, Bousseljot R-D, Samek W, Schaeffter T "
           "(Physikalisch-Technische Bundesanstalt / Fraunhofer HHI); veröffentlicht über PhysioNet")
NAMENSNENNUNG = "EKG: PTB-XL, Wagner et al., PhysioNet (2022), CC BY 4.0, bearbeitet (aus Rohdaten gerendert)"
BEARBEITUNG = ("Aus WFDB-Rohdaten (500 Hz, 12 Ableitungen, 10 s; .hea/.dat) gerendert: phasenneutrale "
               "Filterung (Hochpass 0,5 Hz, Tiefpass 150 Hz, 50-Hz-Notch), Standardlayout 3 × 4 "
               "(je 2,5 s, zeitlich fortlaufend) plus 10-s-Rhythmusstreifen Ableitung II, 25 mm/s, "
               "10 mm/mV, rosa Millimeterraster, Eichzacke 1 mV, Ableitungsbeschriftung; "
               "ca. 2040 × 1424 px (7,7 px/mm). Die letzten ca. 0,1 s der Aufzeichnung (im Datensatz "
               "konstant aufgefüllt) sind weggelassen, die Kurven enden daher kurz vor 10 s. "
               "Keine Diagnose, kein Datum, keine ID im Bild.")
GEPRUEFT = "Ja – Befund im gerenderten EKG visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
MODALITAET = ("12-Kanal-Ruhe-EKG (10 s, 500 Hz), Standardausdruck 3 × 4 mit Rhythmusstreifen II, "
              "25 mm/s, 10 mm/mV")

# ---------------------------------------------------------------------------
# Auswahl: ecg_id -> Texte. Messwerte (HF, PQ, QRS, QT/QTc, Achse) stammen aus der
# automatischen 12SL-Vermessung (PTB-XL+); Morphologie wurde am gerenderten Bild geprüft.
KARDIO = "Kardiologie; Innere Medizin"
KARDIO_NOTF = "Kardiologie; Innere Medizin; Notfallmedizin"
KARDIO_AM = "Kardiologie; Innere Medizin; Allgemeinmedizin"

AUSWAHL = [
    dict(
        ecg_id=504, befund_kurz="Normalbefund", fachgebiet=KARDIO_AM,
        titel="Normales 12-Kanal-EKG (Sinusrhythmus, Indifferenztyp)",
        diagnose="Normalbefund (Sinusrhythmus, normales EKG)",
        beschreibung=(
            "12-Kanal-Ruhe-EKG im Standardlayout (3 × 4 Ableitungen à 2,5 s, darunter 10-s-Rhythmusstreifen II; "
            "25 mm/s, 10 mm/mV). Regelmäßiger Sinusrhythmus mit ca. 69/min; jedem QRS-Komplex geht eine in I und II "
            "positive P-Welle mit konstanter PQ-Zeit von ca. 144 ms voraus. QRS schmal (ca. 92 ms), Indifferenztyp "
            "(QRS-Achse ca. +56°), regelrechte R-Progression in den Brustwandableitungen mit Übergangszone bei V3. "
            "ST-Strecken isoelektrisch, T-Wellen positiv in I, II, aVF und V2–V6, negativ in aVR. QT ca. 380 ms "
            "(QTc nach Bazett ca. 407 ms) im Normbereich; saubere Aufzeichnung ohne relevante Artefakte."),
        lernhinweise=(
            "Referenz-EKG für den Vergleich mit pathologischen Befunden. Systematisch befunden: Rhythmus, Frequenz, "
            "Lagetyp, Zeiten (PQ, QRS, QT), R-Progression, ST-Strecken, T-Wellen. Negative T-Welle in aVR sowie "
            "flache T-Wellen in III und V1 sind normal."),
    ),
    dict(
        ecg_id=11353, befund_kurz="Vorderwandinfarkt-ST-Hebung", fachgebiet=KARDIO_NOTF,
        titel="Akuter Vorderwandinfarkt mit ST-Hebungen in V2–V4",
        diagnose=("Akuter anteroseptaler Myokardinfarkt (Vorderwand-STEMI, Infarktstadium I) bei Sinusrhythmus; "
                  "periphere Niedervoltage"),
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit Sinusrhythmus ca. 66/min, PQ ca. 146 ms, QRS ca. 100 ms, Linkstyp "
            "(QRS-Achse ca. +17°). In V2–V4 deutliche, nach oben konvex (bogenförmig) verlaufende ST-Hebungen "
            "(automatisch gemessen ca. 0,24 mV in V2, 0,33 mV in V3 und 0,22 mV in V4), die in hohe T-Wellen "
            "übergehen. In V3 und V4 fehlt die R-Zacke (QS-Komplexe), in V1 und V2 nur minimale r-Zacken mit "
            "tiefem S – Ausdruck des R-Verlusts über der Vorderwand. Die Extremitätenableitungen sind "
            "niedrigamplitudig (periphere Niedervoltage) mit flachen T-Wellen; Q-Zacken in II und aVF "
            "(im Originalbefund als möglicher älterer inferiorer Infarkt gewertet). QTc nach Bazett ca. 406 ms."),
        lernhinweise=(
            "STEMI-Kriterien: neue ST-Hebung in zwei benachbarten Ableitungen, in V2–V3 ≥ 0,2 mV bei Männern "
            "≥ 40 Jahre (≥ 0,25 mV unter 40 Jahren, ≥ 0,15 mV bei Frauen), sonst ≥ 0,1 mV – bei passender Klinik "
            "sofortige Reperfusion (primäre PCI). R-Verlust bzw. QS-Komplexe in V2–V4 sprechen für einen "
            "ausgedehnten Vorderwandschaden (meist Verschluss des RIVA/LAD); Differenzialdiagnosen: "
            "Linksschenkelblock, Ventrikelaneurysma, Perikarditis, frühe Repolarisation."),
    ),
    dict(
        ecg_id=8075, befund_kurz="Hinterwandinfarkt-inferior-ST-Hebung", fachgebiet=KARDIO_NOTF,
        titel="Akuter Hinterwandinfarkt (inferiorer STEMI) mit spiegelbildlichen ST-Senkungen",
        diagnose="Akuter inferiorer Myokardinfarkt (Hinterwand-STEMI, Infarktstadium I) bei Sinusrhythmus",
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit Sinusrhythmus ca. 91/min, PQ ca. 128 ms, QRS schmal (ca. 84 ms), Linkstyp "
            "(QRS-Achse ca. +3°). In den inferioren Ableitungen II, III und aVF ST-Hebungen von ca. 0,12–0,14 mV "
            "mit breitbasigen, betonten T-Wellen; in III überwiegend negativer QRS-Komplex (sehr kleines r, tiefe "
            "Zacke). Spiegelbildlich (reziprok) leichte ST-Senkung mit negativer T-Welle in aVL und flache T-Welle "
            "in I. Brustwandableitungen mit regelrechter R-Progression ohne wesentliche ST-Hebung. Im "
            "Rhythmusstreifen bei ca. 6,0 und 6,4 s zwei nadelförmige Störimpulse (Artefakte)."),
        lernhinweise=(
            "Reziproke ST-Senkungen in aVL/I stützen den inferioren Infarkt und grenzen ihn von der Perikarditis "
            "ab (dort diffuse ST-Hebungen ohne Spiegelbild). Bei inferiorem STEMI rechtsventrikuläre Ableitungen "
            "(V3R/V4R) schreiben und auf AV-Blockierungen und Hypotonie achten (bei RV-Beteiligung Volumen statt "
            "Nitrate)."),
    ),
    dict(
        ecg_id=618, befund_kurz="Linksschenkelblock", fachgebiet=KARDIO,
        titel="Kompletter Linksschenkelblock",
        diagnose="Kompletter Linksschenkelblock (LSB) bei Sinusrhythmus",
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit Sinusrhythmus ca. 70/min, PQ ca. 162 ms. QRS verbreitert (ca. 128 ms) bei "
            "Linkstyp (QRS-Achse ca. −21°): breite, plumpe und gekerbte (M-förmige) R-Zacken in I, aVL, V5 und V6 "
            "ohne septale q-Zacke, in V1–V3 tiefe, breite S-Zacken (rS-Form, S in V1 ca. 2,5 mV). Die "
            "Repolarisation verläuft diskordant zur Hauptrichtung des QRS: ST-Hebungen um 0,2 mV mit hohen "
            "positiven T-Wellen in V1–V3, negative T-Wellen in I und aVL. In I, aVR und aVL feine "
            "Muskelzitterartefakte."),
        lernhinweise=(
            "LSB-Kriterien: QRS ≥ 120 ms, breites gekerbtes R in I/aVL/V5–V6, fehlende septale q-Zacken, tiefe S in "
            "V1–V3 und diskordante ST-T-Veränderungen. Ein neuer LSB bei Brustschmerz ist verdächtig auf ein akutes "
            "Koronarsyndrom; die Ischämiebeurteilung ist nur eingeschränkt möglich (Sgarbossa-Kriterien). Häufige "
            "Ursachen: KHK, Hypertonie, Kardiomyopathie, Aortenklappenstenose."),
    ),
    dict(
        ecg_id=3155, befund_kurz="Rechtsschenkelblock", fachgebiet=KARDIO,
        titel="Kompletter Rechtsschenkelblock",
        diagnose="Kompletter Rechtsschenkelblock (RSB) bei Sinusrhythmus",
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit Sinusrhythmus ca. 58/min, PQ ca. 180 ms, Linkstyp (QRS-Achse ca. +11°). "
            "QRS verbreitert (ca. 138 ms) mit typischer rsR'-Konfiguration in V1: kleine r-Zacke, kurze s-Zacke "
            "und hohe, breite R'-Zacke als Hauptausschlag. In I, aVL, V5 und V6 breite, plumpe S-Zacken als "
            "Ausdruck der verspäteten Erregung des rechten Ventrikels. Sekundäre Erregungsrückbildungsstörung mit "
            "flachen bis leicht negativen T-Wellen in V1–V5; keine signifikanten ST-Hebungen."),
        lernhinweise=(
            "RSB-Kriterien: QRS ≥ 120 ms, rsR' („M-Form“) in V1/V2 und breite S-Zacke in I und V6. Anders als beim "
            "LSB bleiben Infarktzeichen (ST-Hebung, Q-Zacken) beurteilbar. Ein neu aufgetretener RSB kann z. B. bei "
            "Lungenembolie auftreten; isoliert und ohne Symptome ist er oft harmlos."),
    ),
    dict(
        ecg_id=1451, befund_kurz="Linksherzhypertrophie", fachgebiet=KARDIO,
        titel="Linksherzhypertrophie mit Erregungsrückbildungsstörung (Strain-Muster)",
        diagnose="Linksventrikuläre Hypertrophie (LVH) bei Sinusrhythmus",
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit Sinusrhythmus ca. 85/min, PQ ca. 168 ms, QRS ca. 106 ms, Indifferenztyp "
            "(QRS-Achse ca. +38°). Auffällig hohe QRS-Amplituden: tiefe S-Zacken in V1–V3 (S in V1 ca. 2,8 mV, in "
            "V2 ca. 3,4 mV; sie reichen im Ausdruck bis in die darunterliegende Zeile) und hohe R-Zacken in V5/V6 "
            "(R in V5 ca. 2,5 mV), Sokolow-Lyon-Index SV1 + RV5 ca. 5,3 mV (Grenzwert 3,5 mV). In I, V5 und V6 "
            "ST-Senkungen bis ca. 0,15 mV mit asymmetrisch negativen T-Wellen (sog. Strain-Muster), "
            "T-Negativierungen auch in II und aVF. In V1–V2 spiegelbildlich leichte ST-Hebung mit positiver T-Welle."),
        lernhinweise=(
            "Sokolow-Lyon-Index (SV1 + RV5/V6 > 3,5 mV) ist spezifisch, aber wenig sensitiv; ergänzend "
            "Cornell-Index (RaVL + SV3 > 2,0 mV bei Frauen bzw. > 2,8 mV bei Männern, hier ca. 3,7 mV). "
            "ST-Senkung mit negativem T lateral („Strain“) spricht für fortgeschrittene Hypertrophie, ist aber von "
            "Ischämie abzugrenzen; häufigste Ursachen sind arterielle Hypertonie und Aortenstenose → "
            "Echokardiografie."),
    ),
    dict(
        ecg_id=20406, befund_kurz="Vorhofflimmern", fachgebiet=KARDIO_AM,
        titel="Vorhofflimmern mit normofrequenter Kammerantwort",
        diagnose="Vorhofflimmern (normofrequent)",
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit absoluter Arrhythmie: Die RR-Intervalle wechseln regellos zwischen ca. 0,6 und "
            "1,55 s, mittlere Kammerfrequenz ca. 65/min. Keine abgrenzbaren P-Wellen; stattdessen feine, "
            "unregelmäßige Flimmerwellen (f-Wellen) der Grundlinie, am besten in V1 und im Rhythmusstreifen II zu "
            "erkennen. Schmale QRS-Komplexe (ca. 94 ms), Indifferenztyp (QRS-Achse ca. +46°), regelrechte "
            "R-Progression. ST-Strecken isoelektrisch, T-Wellen unauffällig."),
        lernhinweise=(
            "Leitbefund: unregelmäßig unregelmäßige RR-Abstände ohne P-Wellen. Nach der Diagnose Schlaganfallrisiko "
            "(CHA2DS2-VA-Score, früher CHA2DS2-VASc) und Blutungsrisiko abschätzen sowie Frequenz- bzw. "
            "Rhythmuskontrolle planen; Differenzialdiagnosen: Vorhofflattern mit wechselnder Überleitung, "
            "multifokale atriale Tachykardie, Sinusrhythmus mit gehäuften Extrasystolen."),
    ),
    dict(
        ecg_id=16401, befund_kurz="Vorhofflattern-4zu1", fachgebiet=KARDIO_NOTF,
        titel="Vorhofflattern mit 4:1-Überleitung",
        diagnose="Vorhofflattern mit überwiegend 4:1-AV-Überleitung",
        beschreibung=(
            "12-Kanal-Ruhe-EKG ohne normale P-Wellen; stattdessen regelmäßige, sägezahnartige Flatterwellen ohne "
            "isoelektrische Strecke dazwischen, Vorhoffrequenz ca. 264/min, am deutlichsten in den inferioren "
            "Ableitungen II, III und aVF sowie im Rhythmusstreifen II. Nur jede vierte Flatterwelle wird auf die "
            "Kammern übergeleitet; daraus resultiert eine regelmäßige Kammerfrequenz von ca. 68/min (RR ca. 0,9 s), "
            "am Ende des Rhythmusstreifens einmal ein kürzeres RR-Intervall bei wechselnder Überleitung. QRS schmal "
            "(ca. 92 ms), Indifferenztyp (QRS-Achse ca. +40°). Die Flatterwellen überlagern ST-Strecken und "
            "T-Wellen und lassen diese unruhig erscheinen."),
        lernhinweise=(
            "Typisches Vorhofflattern: Sägezahnmuster in II, III und aVF, Vorhoffrequenz ca. 250–350/min, meist feste "
            "2:1- bis 4:1-Überleitung. Eine regelmäßige Schmalkomplextachykardie um 150/min sollte immer an "
            "Vorhofflattern mit 2:1-Überleitung denken lassen; Antikoagulation wie bei Vorhofflimmern, kurativ ist "
            "die Katheterablation des cavotrikuspidalen Isthmus."),
        hinweise_extra=("Datensatz-Label zusätzlich „2AVB“: kodiert hier die 4:1-Überleitung, kein eigenständiger "
                        "AV-Block II. Grades im üblichen Sinn."),
    ),
    dict(
        ecg_id=14332, befund_kurz="AV-Block-I", fachgebiet=KARDIO_AM,
        titel="AV-Block I. Grades",
        diagnose="AV-Block I. Grades bei Sinusrhythmus",
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit regelmäßigem Sinusrhythmus ca. 66/min. Jeder P-Welle folgt ein QRS-Komplex, die "
            "PQ-Zeit ist jedoch konstant auf ca. 250 ms verlängert (> 200 ms; im Rhythmusstreifen II ist die "
            "P-Welle deutlich vom QRS-Komplex abgesetzt). QRS ca. 104 ms, Steiltyp (QRS-Achse ca. +72°), "
            "regelrechte R-Progression mit Übergangszone bei V3. ST-Strecken isoelektrisch, T-Wellen positiv in "
            "I, II, aVF und V2–V6; QTc nach Bazett ca. 440 ms."),
        lernhinweise=(
            "AV-Block I°: PQ-Zeit > 200 ms bei erhaltener 1:1-Überleitung – keine ausgefallenen Kammeraktionen "
            "(Abgrenzung zum AV-Block II°). Meist asymptomatisch; an Medikamente (Betablocker, Digitalis, "
            "Verapamil/Diltiazem), erhöhten Vagotonus, Elektrolytstörungen und degenerative "
            "Leitungssystemerkrankungen denken."),
    ),
    dict(
        ecg_id=9699, befund_kurz="WPW-Muster", fachgebiet=KARDIO_NOTF,
        titel="WPW-Muster (ventrikuläre Präexzitation) mit Delta-Welle",
        diagnose="Ventrikuläre Präexzitation/WPW-Muster (Typ A) bei Sinusbradykardie",
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit Sinusrhythmus und deutlicher Sinusarrhythmie (RR ca. 0,9–1,4 s), mittlere "
            "Frequenz ca. 49/min. Die PQ-Zeit ist verkürzt (visuell ca. 0,10–0,11 s bis zum QRS-Beginn), und der "
            "QRS-Komplex beginnt mit einer träge ansteigenden Delta-Welle, besonders deutlich in II, III, aVF und "
            "V3–V6. Der QRS-Komplex ist dadurch verbreitert (ca. 0,15 s) und hochamplitudig (R in III ca. 2,5 mV, "
            "in V3 ca. 2,9 mV); in V1 überwiegend positiver Komplex (Typ A). Rechtstyp (QRS-Achse ca. +104°) mit "
            "negativem QRS in I und tief negativem Komplex in aVL (Pseudo-Q durch negative Delta-Welle). "
            "Sekundäre Repolarisationsstörung mit negativer T-Welle in III und V1."),
        lernhinweise=(
            "WPW-Trias: kurze PQ-Zeit (< 120 ms), Delta-Welle und verbreiterter QRS-Komplex mit sekundären "
            "ST-T-Veränderungen; Delta-Wellen können Infarkt-Q-Zacken oder Hypertrophie vortäuschen. Von "
            "WPW-Syndrom spricht man erst bei zusätzlichen Tachykardien; bei präexzitiertem Vorhofflimmern "
            "(schnell, breit, unregelmäßig) keine AV-Knoten-blockierenden Medikamente (Adenosin, Verapamil, "
            "Digitalis) – Gefahr von Kammerflimmern."),
        hinweise_extra=("PQ-Zeit visuell bestimmt; die automatische Vermessung (12SL: 134 ms) erfasst den "
                        "Delta-Wellen-Beginn bei Präexzitation nicht zuverlässig."),
    ),
    dict(
        ecg_id=2109, befund_kurz="Ischaemie-ST-Senkung-lateral", fachgebiet=KARDIO_NOTF,
        titel="Laterale ST-Senkungen und T-Negativierungen (Ischämiezeichen)",
        diagnose=("Ischämietypische Erregungsrückbildungsstörung lateral (ST-Senkung und T-Inversion in I, aVL, "
                  "V4–V6); laut Befund am ehesten Innenschichtschaden/subendokardialer Infarkt unklaren Alters"),
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit Sinusrhythmus ca. 70/min, PQ ca. 198 ms (obere Normgrenze), QRS schmal "
            "(ca. 86 ms), Indifferenztyp (QRS-Achse ca. +58°). In I, aVL und V4–V6 leichte horizontale bis "
            "deszendierende ST-Senkungen (ca. 0,05–0,08 mV) mit negativen T-Wellen, am tiefsten in V5 (ca. "
            "−0,3 mV) und aVL; in V4 ist die T-Welle biphasisch-negativ. Die T-Achse (ca. +116°) weicht damit "
            "deutlich von der QRS-Achse ab. In II, III, aVF und V1–V3 positive T-Wellen; hohe R-Zacken in V4/V5 "
            "(ca. 2 mV) ohne pathologische Q-Zacken, Sokolow-Lyon-Index ca. 3,0 mV. QTc nach Bazett ca. 444 ms."),
        lernhinweise=(
            "ST-Senkungen und T-Negativierungen sind unspezifisch: Sie schließen einen Infarkt ohne ST-Hebung "
            "(NSTEMI) nicht aus – Troponinverlauf, Klinik und Vergleich mit Vor-EKGs sind entscheidend. "
            "Differenzialdiagnosen: Linksherzhypertrophie mit Strain, Digitaliswirkung, Hypokaliämie, Myokarditis."),
    ),
    dict(
        ecg_id=10355, befund_kurz="Ventrikulaerer-Bigeminus", fachgebiet=KARDIO,
        titel="Ventrikuläre Extrasystolen im Bigeminus",
        diagnose="Ventrikulärer Bigeminus (monomorphe ventrikuläre Extrasystolen) bei Sinusrhythmus",
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit regelmäßigem Wechsel aus schmalem Sinusschlag (mit vorangehender P-Welle) und "
            "vorzeitigem, breit deformiertem Kammerkomplex ohne vorangehende P-Welle (Bigeminus). Die "
            "Extrasystolen fallen jeweils ca. 0,39 s nach dem Sinusschlag ein und werden von einer Pause von "
            "ca. 0,84 s gefolgt; Gesamtfrequenz ca. 97/min, davon die Hälfte Extrasystolen. Die Extrasystolen "
            "sind monomorph und deutlich verbreitert (ca. 0,16 s) mit diskordanter Repolarisation: in II, III, "
            "aVF und V4–V6 überwiegend negativ mit hoher positiver T-Welle, in V1 positiv "
            "(rechtsschenkelblockartig, Hinweis auf linksventrikulären Ursprung) mit tief negativer T-Welle. Die "
            "Sinusschläge haben schmale QRS-Komplexe und flache T-Wellen."),
        lernhinweise=(
            "Bigeminus = jede zweite Aktion ist eine Extrasystole. Kennzeichen der VES: vorzeitig, breit "
            "(≥ 120 ms), ohne vorangehende P-Welle, mit diskordanter T-Welle und nachfolgender Pause. Bei der "
            "Pulsmessung kann ein Pulsdefizit entstehen; Ursachen abklären (Kalium/Magnesium, strukturelle "
            "Herzerkrankung, Digitalis)."),
        hinweise_extra=("Intervalle visuell bzw. aus den Schlagabständen bestimmt; laut Originalbefund hat die "
                        "automatische Vermessung hier Extrasystolen als Leitschlag gewählt."),
    ),
    dict(
        ecg_id=2248, befund_kurz="Sinusbradykardie", fachgebiet=KARDIO_AM,
        titel="Sinusbradykardie bei sonst normalem EKG",
        diagnose="Sinusbradykardie (ca. 49/min), sonst Normalbefund",
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit regelmäßigem Sinusrhythmus von ca. 49/min (RR ca. 1,2–1,3 s, entsprechend etwa "
            "sechs großen Kästchen); jedem QRS-Komplex geht eine in I und II positive P-Welle mit konstanter "
            "PQ-Zeit (ca. 156 ms) voraus. QRS schmal (ca. 90 ms), Indifferenztyp (QRS-Achse ca. +58°), regelrechte "
            "R-Progression mit R/S-Umschlag zwischen V3 und V4. ST-Strecken isoelektrisch, T-Wellen konkordant "
            "positiv. Die absolute QT-Zeit ist wegen der niedrigen Frequenz lang (ca. 452 ms), frequenzkorrigiert "
            "jedoch normal (QTc ca. 408 ms)."),
        lernhinweise=(
            "Sinusbradykardie (< 60/min) ist bei jungen, trainierten Menschen und im Schlaf oft physiologisch; "
            "abklärungsbedürftig bei Symptomen (Schwindel, Synkope) oder Ursachen wie Betablockern, Hypothyreose, "
            "Hypothermie, erhöhtem Hirndruck oder Sinusknotenerkrankung. Faustregel zur Frequenz: 300 geteilt "
            "durch die Zahl großer Kästchen zwischen zwei R-Zacken."),
    ),
    dict(
        ecg_id=2048, befund_kurz="Sinustachykardie", fachgebiet=KARDIO_NOTF,
        titel="Sinustachykardie bei sonst normalem EKG",
        diagnose="Sinustachykardie (ca. 135/min), sonst Normalbefund",
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit regelmäßigem Rhythmus von ca. 135/min (RR ca. 0,44 s, gut zwei große "
            "Kästchen). Vor jedem schmalen QRS-Komplex eine in II und aVF positive P-Welle (P-Achse ca. +60°) mit "
            "PQ-Zeit ca. 130 ms – also Sinusursprung; die P-Wellen folgen dicht auf die vorangehende T-Welle. "
            "QRS ca. 88 ms, Indifferenztyp (QRS-Achse ca. +29°), regelrechte R-Progression. Frequenzbedingt "
            "leichte J-Punkt-Senkung mit aszendierendem ST-Verlauf in V3–V5, T-Wellen in II und V2–V6 positiv. "
            "QT absolut kurz (ca. 296 ms), nach Bazett korrigiert ca. 444 ms (Bazett überkorrigiert bei hoher "
            "Frequenz)."),
        lernhinweise=(
            "Bei Schmalkomplextachykardie zuerst nach P-Wellen vor jedem QRS suchen. Die Sinustachykardie ist fast "
            "immer reaktiv – Ursachen wie Fieber, Schmerz, Angst, Hypovolämie, Anämie, Hyperthyreose oder "
            "Lungenembolie suchen; Differenzialdiagnosen: Vorhofflattern mit 2:1-Überleitung, atriale "
            "Tachykardie, AV-Knoten-Reentry-Tachykardie."),
    ),
    dict(
        ecg_id=959, befund_kurz="AV-Block-III", fachgebiet=KARDIO_NOTF,
        titel="AV-Block III. Grades mit langsamem Ersatzrhythmus",
        diagnose="Totaler AV-Block (AV-Block III. Grades) mit Kammerersatzrhythmus ca. 40/min",
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit vollständiger AV-Dissoziation: Die P-Wellen folgen regelmäßig mit ca. 100/min "
            "(P-P ca. 0,6 s) und wandern ohne festen Bezug durch QRS-Komplexe und T-Wellen, gut im "
            "Rhythmusstreifen II zu verfolgen. Die Kammerkomplexe folgen davon unabhängig, streng regelmäßig mit "
            "nur ca. 40/min (RR ca. 1,5 s). Die Ersatzkomplexe sind verbreitert (ca. 0,12–0,14 s) und in V1 "
            "überwiegend positiv (rechtsschenkelblockartige Konfiguration), in V4–V6 mit hohen R- und breiten "
            "S-Zacken; QRS-Achse ca. +3° (Linkstyp). Die QT-Zeit ist bei der langsamen Kammerfrequenz stark "
            "verlängert (ca. 614 ms)."),
        lernhinweise=(
            "AV-Block III°: P-Wellen und QRS-Komplexe völlig unabhängig voneinander, P-P- und R-R-Abstände jeweils "
            "regelmäßig, Vorhoffrequenz höher als Kammerfrequenz. Breite Ersatzkomplexe mit ca. 40/min sprechen für "
            "einen tiefen (infrahisären) Ersatzrhythmus mit Gefahr von Adams-Stokes-Anfällen und Asystolie – "
            "Monitoring, Atropin oft wirkungslos, ggf. Adrenalin oder transkutanes Pacing, definitiv "
            "Herzschrittmacher."),
        hinweise_extra=("Datensatz-Labels: 3AVB, IRBBB (inkompletter RSB laut Originalbefund; die automatisch "
                        "gemessene QRS-Dauer von 138 ms spricht eher für breite Ersatzkomplexe) und ASMI mit "
                        "geringer Likelihood (15 %). Originalbefund erwähnt eine Synkope."),
    ),
    dict(
        ecg_id=1067, befund_kurz="Periphere-Niedervoltage", fachgebiet=KARDIO,
        titel="Periphere Niedervoltage bei sonst unauffälligem EKG",
        diagnose="Periphere Niedervoltage (Low Voltage der Extremitätenableitungen), sonst keine sichere Pathologie",
        beschreibung=(
            "12-Kanal-Ruhe-EKG mit Sinusrhythmus ca. 74/min, PQ ca. 160 ms, QRS ca. 108 ms, Indifferenztyp "
            "(QRS-Achse ca. +49°). In allen Extremitätenableitungen sehr kleine QRS-Komplexe (Gesamtausschlag "
            "jeweils < 0,5 mV, z. B. R in II ca. 0,46 mV) mit flachen T-Wellen; die Brustwandableitungen haben "
            "dagegen normale Amplituden (S in V2 ca. 1,8 mV). R-Progression verzögert mit R/S-Umschlag erst "
            "zwischen V5 und V6. ST-Strecken isoelektrisch; feines Muskelzittern in den Extremitätenableitungen."),
        lernhinweise=(
            "Niedervoltage: QRS-Ausschlag < 0,5 mV in allen Extremitätenableitungen (peripher) bzw. < 1,0 mV in "
            "allen Brustwandableitungen (zentral). Ursachen: Adipositas, Lungenemphysem, Perikarderguss, Myxödem, "
            "Amyloidose, aber auch Normvariante – bei neuem Auftreten an einen Perikarderguss denken."),
    ),
]


# --------------------------------------------------------------------------- Vielfalt (Nachtrag 15.12.2026)
# Weitere Patientinnen/Patienten je wichtiger Klasse, Auswahl: validated_by_human, keine Rausch-/Drift-/
# Elektrodenflags, kein Schrittmacher, 18–89 Jahre, Patient nicht schon im Archiv, Ziel-Label 100 %,
# über Geschlecht/Altersgruppen gestreut (fester Zufallsstartwert); Sichtung über Kontaktbögen à 2 EKGs
# (staging/PTB-XL/_intern/vielfalt/). Messwerte: 12SL (PTB-XL+), Auszug raw/PTB-XL/12sl_vielfalt.csv.
KLASSEN = {
    "NORM": dict(befund="Normalbefund", fach=KARDIO_AM, titel="Normales 12-Kanal-EKG",
                 diagnose="Normalbefund (laut Datensatz-Label NORM)",
                 lern=("Normvarianten beachten: Der Lagetyp ist altersabhängig (Jüngere eher Steiltyp, Ältere eher "
                       "Linkstyp); Muskelzittern ist ein Artefakt und kein Befund.")),
    "AMI": dict(befund="Vorderwandinfarkt", fach=KARDIO_NOTF, titel="12-Kanal-EKG: Vorderwandinfarkt mit T-Negativierung",
                diagnose="Anteroseptaler Myokardinfarkt mit Injury-Zeichen anterolateral (laut Label ASMI, INJAL; Stadium nicht angegeben)",
                lern=("Im Verlauf eines Vorderwandinfarkts folgen auf die ST-Hebung R-Verlust bzw. QS-Komplexe und tief "
                      "negative, symmetrische T-Wellen; Vor-EKG und Troponinverlauf klären das Stadium.")),
    "CLBBB": dict(befund="Linksschenkelblock", fach=KARDIO, titel="12-Kanal-EKG: kompletter Linksschenkelblock",
                  diagnose="Kompletter Linksschenkelblock (laut Datensatz-Label CLBBB)",
                  lern=("Beim Linksschenkelblock sind diskordante ST-T-Veränderungen normal; ein neuer LSB bei "
                        "Brustschmerz gilt als STEMI-Äquivalent (Sgarbossa-Kriterien).")),
    "CRBBB": dict(befund="Rechtsschenkelblock", fach=KARDIO, titel="12-Kanal-EKG: Rechtsschenkelblock",
                  diagnose="Kompletter Rechtsschenkelblock (laut Datensatz-Label CRBBB)",
                  lern=("Rechtsschenkelblock: rSR' in V1, breite S-Zacken in I und V6, ST-T in V1–V3 diskordant; "
                        "QRS ≥ 120 ms = komplett, 100–119 ms = inkomplett. Neu aufgetreten an Lungenembolie denken.")),
    "AFIB": dict(befund="Vorhofflimmern", fach=KARDIO_AM, titel="12-Kanal-EKG: Vorhofflimmern",
                 diagnose="Vorhofflimmern (laut Datensatz-Label AFIB)",
                 lern=("Vorhofflimmern: absolute Arrhythmie ohne P-Wellen; die Kammerfrequenz kann tachy-, normo- oder "
                       "bradykard sein. Frequenzkontrolle und Antikoagulation (CHA2DS2-VASc) bedenken.")),
    "1AVB": dict(befund="AV-Block-I", fach=KARDIO_AM, titel="12-Kanal-EKG: AV-Block I. Grades",
                 diagnose="AV-Block I. Grades (laut Datensatz-Label 1AVB)",
                 lern=("AV-Block I°: PQ > 200 ms, jede P-Welle wird übergeleitet; meist harmlos, in Kombination mit "
                       "Schenkel- oder Hemiblock aber Hinweis auf eine ausgedehnte Leitungsstörung.")),
    "LVH": dict(befund="Linksherzhypertrophie", fach=KARDIO, titel="12-Kanal-EKG: Linksherzhypertrophie-Zeichen",
                diagnose="Linksventrikuläre Hypertrophie (laut Datensatz-Label LVH)",
                lern=("Sokolow-Lyon-Index (S V1/V2 + R V5/V6 > 3,5 mV) ist spezifisch, aber wenig sensitiv; bei jungen, "
                      "schlanken Menschen falsch positiv möglich. Ein Strain-Muster spricht für Druckbelastung.")),
}
VIELFALT = [
    dict(ecg_id=6948, k="NORM", sicht="Schmale QRS-Komplexe, hohe R-Zacken in II, III und aVF, regelrechte R-Progression; ST-Strecken isoelektrisch, T-Wellen positiv außer in aVR. Saubere Aufzeichnung.",
         viel="Junge Frau mit Steiltyp und etwas höherer Frequenz – Vergleich zum Normal-EKG höheren Alters."),
    dict(ecg_id=850, k="NORM", sicht="Kleine Amplituden und feine Muskelzitter-Überlagerung in den Extremitätenableitungen, kräftige positive T-Wellen in V2–V4; ST-Strecken isoelektrisch.",
         viel="Mann mittleren Alters mit Linkstyp; Artefakte durch Muskelzittern als Fallstrick."),
    dict(ecg_id=16024, k="NORM", sicht="Niedrige Amplituden in den Extremitätenableitungen mit leichter Grundlinienunruhe, schmale QRS-Komplexe, T-Wellen in V2–V6 positiv, ST isoelektrisch.",
         viel="Ältere Frau mit Linkstyp und niedriger Sinusfrequenz – im Alter normale Varianten."),
    dict(ecg_id=9027, k="AMI", sicht="Fehlende R-Progression bzw. QS-Komplexe in V1–V3, in V2–V4 leicht angehobene ST-Strecken mit tief negativen, symmetrischen T-Wellen, negative T-Wellen auch in V5–V6; Extremitätenableitungen niedrigamplitudig.",
         viel="Frau mittleren Alters; im Gegensatz zum akuten Vorderwand-STEMI im Archiv steht hier die T-Negativierung im Vordergrund (fortgeschrittenes Stadium)."),
    dict(ecg_id=21148, k="CLBBB", sicht="Breite QRS-Komplexe mit tiefen, breiten QS-Komplexen in V1–V3 und diskordanter ST-Hebung, in I und V5–V6 plumpe R-Zacken mit eher kleinen Amplituden.",
         viel="Jüngere Frau, Linksschenkelblock mit normalem Lagetyp und kleinen lateralen Amplituden."),
    dict(ecg_id=1797, k="CLBBB", sicht="Breite, gekerbte R-Zacken in I, aVL und V5–V6 mit diskordant negativen T-Wellen, tiefe QS-Komplexe in V1–V3 mit diskordanter ST-Hebung; PQ verlängert.",
         viel="Mann, Linksschenkelblock mit überdrehtem Linkstyp und zusätzlich AV-Block I° (laut Label)."),
    dict(ecg_id=1024, k="CRBBB", sicht="In V1 rSR'-Komplex („M-Form“), in V2 gekerbter QRS-Komplex, plumpe S-Zacken in I und V6; T-Welle in V1 negativ.",
         viel="Junge Frau mit grenzwertiger QRS-Breite (ca. 118 ms) – Übergang inkompletter/kompletter RSB."),
    dict(ecg_id=6976, k="CRBBB", sicht="In V1 hohe R'-Zacke mit negativer T-Welle, in V2–V3 gekerbte M-förmige Komplexe, breite S-Zacken in I und V6.",
         viel="Älterer Mann mit deutlich verbreitertem QRS (ca. 144 ms); laut Label zusätzlich AV-Block I°."),
    dict(ecg_id=14102, k="AFIB", sicht="Schnelle, unregelmäßige Kammeraktionen mit schmalen QRS-Komplexen, keine abgrenzbaren P-Wellen, unruhige Grundlinie mit Flimmerwellen.",
         viel="Tachyarrhythmia absoluta mit sehr hoher Kammerfrequenz bei einem Mann um 60."),
    dict(ecg_id=19956, k="AFIB", sicht="Unregelmäßige Kammeraktionen ohne P-Wellen, feine Flimmerwellen, insgesamt niedrige QRS-Amplituden.",
         viel="Ältere Frau mit normofrequentem Vorhofflimmern; laut Label zusätzlich Hinterwandinfarkt (IMI)."),
    dict(ecg_id=4117, k="AFIB", sicht="Deutlich unregelmäßige RR-Abstände bei schmalen QRS-Komplexen, keine P-Wellen; ST-Strecken isoelektrisch.",
         viel="Jüngerer Mann (39 J.) mit tachykardem Vorhofflimmern ohne weitere Befunde."),
    dict(ecg_id=19211, k="1AVB", sicht="Jeder P-Welle folgt ein QRS-Komplex mit langem, konstantem PQ-Abstand; schmale QRS-Komplexe, ST-T unauffällig.",
         viel="Junge Frau mit isoliertem AV-Block I° (PQ automatisch gemessen ca. 200 ms, Grenzbereich)."),
    dict(ecg_id=13266, k="1AVB", sicht="Verlängerte PQ-Zeit; zusätzlich überdrehter Linkstyp mit tiefen S-Zacken in II, III und aVF und QS-Komplexe in V1–V4.",
         viel="Mann mit AV-Block I° in Kombination mit linksanteriorem Hemiblock und abgelaufenem Vorderwandinfarkt (laut Label) – komplexes Mehrfachbild."),
    dict(ecg_id=1370, k="LVH", sicht="Sehr tiefe S-Zacken in V2–V3 und hohe R-Zacken in V4–V5 (Sokolow-Lyon-Index deutlich erhöht), T-Wellen in V5–V6 abgeflacht bis leicht negativ.",
         viel="Junge Frau (27 J.) – Hypertrophie-Kriterien bei Jüngeren kritisch werten."),
    dict(ecg_id=10185, k="LVH", sicht="Hohe R-Zacken in aVL und V5, überdrehter Linkstyp mit tiefen S-Zacken in II, III und aVF, in V5–V6 ST-Senkung mit negativen T-Wellen (Strain-Muster).",
         viel="Mann um 60 mit Strain-Muster; laut Label zusätzlich linksanteriorer Hemiblock und Ischämiezeichen."),
]


# --------------------------------------------------------------------------- VIELFALT 19.12.2026
# Feste Auswahl (5 weitere Patientinnen/Patienten, alle nicht schon im Archiv): Filter wie oben (validated_by_human,
# keine Rausch-/Drift-/Elektrodenflags, kein Schrittmacher, 18–89 Jahre), Vorauswahl über 12SL-Messwerte (PTB-XL+):
# akuter Hinterwandinfarkt = IMI 100 % + Infarktstadium I + ST-Hebung II/III/aVF ≥ 0,1 mV; alter Hinterwandinfarkt =
# IMI 100 % + Stadium III + Q-Dauer III ≥ 40 ms/aVF ≥ 30 ms + |ST| < 0,1 mV; LAFB = einziges Label (außer SR) + Achse
# ≤ −45° + QRS < 120 ms; WPW = PQ < 130 ms; Niedervoltage = QRS-Amplitude peripher < 0,5 mV und Brustwand < 1,0 mV.
# Sichtung der Kandidaten über Kontaktbögen à 2 EKGs (staging/PTB-XL/_intern/vielfalt_1912/); verworfen u. a.
# ecg_id 4827 (AV-Dissoziation im Rhythmusstreifen nicht sicher erkennbar), 10157/12536 (Artefakte), 1373, 16230, 19428.
# 12SL-Messwerte der Auswahl in raw/PTB-XL/12sl_vielfalt.csv ergänzt (Auszug aus PLUS_12SL).
# Aufruf nur für diesen Abschnitt: python3 -I PTB-XL.py --nur-1912
KLASSEN_1912 = {
    "IMI": dict(befund="Hinterwandinfarkt-inferior-ST-Hebung", fach=KARDIO_NOTF,
                titel="12-Kanal-EKG: akuter Hinterwandinfarkt (inferiorer STEMI)",
                diagnose="Akuter inferiorer Myokardinfarkt (Hinterwand-STEMI; laut Label IMI, Infarktstadium I)",
                lern=("ST-Hebung in III stärker als in II mit spiegelbildlicher Senkung in I/aVL spricht eher für einen "
                      "Verschluss der rechten Koronararterie als des R. circumflexus; ST-Senkungen in V1–V3 können eine "
                      "posteriore Beteiligung anzeigen (V7–V9 ableiten). Rechtsventrikuläre Ableitungen (V4R) schreiben und "
                      "auf AV-Blockierungen achten.")),
    "IMI_ALT": dict(befund="Hinterwandinfarkt-alt-Q-Zacken", fach=KARDIO_AM,
                    titel="12-Kanal-EKG: alter Hinterwandinfarkt mit Q-Zacken",
                    diagnose="Abgelaufener inferiorer Myokardinfarkt (laut Label IMI, Infarktstadium III)",
                    lern=("Pathologische Q-Zacken (≥ 40 ms oder tiefer als ein Viertel der folgenden R-Zacke) in mindestens "
                          "zwei benachbarten Ableitungen (II, III, aVF) sprechen für eine Infarktnarbe; eine isolierte Q-Zacke "
                          "nur in III kann lageabhängig normal sein. Das Infarktalter klären Vor-EKG und Klinik; Pseudo-Q-Zacken "
                          "kommen z. B. beim WPW-Muster vor.")),
    "LAFB": dict(befund="Linksanteriorer-Hemiblock", fach=KARDIO,
                 titel="12-Kanal-EKG: linksanteriorer Hemiblock",
                 diagnose="Linksanteriorer Hemiblock (laut Datensatz-Label LAFB) bei Sinusrhythmus",
                 lern=("Linksanteriorer Hemiblock: überdrehter Linkstyp (QRS-Achse −45° bis −90°), qR in I/aVL, rS in II, III "
                       "und aVF, QRS < 120 ms; Ursachen u. a. KHK, Hypertonie, degenerative Leitungsstörung. Zusammen mit "
                       "Rechtsschenkelblock = bifaszikulärer Block; tiefe S-Zacken in V5/V6 nicht als Rechtsbelastung deuten.")),
    "WPW": dict(befund="WPW-Muster", fach=KARDIO_NOTF,
                titel="12-Kanal-EKG: WPW-Muster mit Pseudoinfarkt-Bild inferior",
                diagnose="Ventrikuläre Präexzitation/WPW-Muster (laut Datensatz-Label WPW) bei Sinusrhythmus",
                lern=("Negative Delta-Wellen in III und aVF können Q-Zacken eines Hinterwandinfarkts vortäuschen "
                      "(Pseudoinfarkt-Muster); entlarvend sind die kurze PQ-Zeit und der träge QRS-Beginn. Die Polarität der "
                      "Delta-Wellen erlaubt eine grobe Lokalisation der akzessorischen Bahn; bei präexzitiertem "
                      "Vorhofflimmern keine AV-Knoten-blockierenden Medikamente.")),
    "LVOLT": dict(befund="Niedervoltage", fach=KARDIO,
                  titel="12-Kanal-EKG: Niedervoltage mit abgeflachten T-Wellen",
                  diagnose=("Niedervoltage (laut Label LVOLT; Originalbefund: niedrige Amplituden der Extremitätenableitungen) "
                            "mit unspezifischen T-Veränderungen (Label NDT)"),
                  lern=("Niedervoltage: QRS < 0,5 mV in allen Extremitätenableitungen bzw. < 1,0 mV in allen "
                        "Brustwandableitungen. An Perikarderguss (v. a. bei neuem Auftreten), Adipositas, Lungenemphysem, "
                        "Hypothyreose oder Amyloidose denken; die Echokardiographie klärt die Ursache.")),
}
VIELFALT_1912 = [
    dict(ecg_id=12899, k="IMI", sicht=("ST-Hebungen in II, III und aVF (automatisch gemessen 0,19/0,29/0,24 mV, in III am "
         "höchsten) mit breiten, angehobenen T-Wellen; spiegelbildliche ST-Senkung in aVL (−0,20 mV) und I, laut Vermessung "
         "leichte ST-Senkung in V2; übrige Brustwandableitungen ohne ST-Hebung. Saubere Aufzeichnung."),
         viel=("Zweiter akuter Hinterwand-STEMI im Archiv, hier bei einer Frau (67 J.) statt einem Mann (51 J.); ST-Hebung in "
               "III stärker als in II und deutliche reziproke ST-Senkung in aVL.")),
    dict(ecg_id=627, k="IMI_ALT", sicht=("Q-Zacken in II, III und aVF (automatisch gemessen ca. 36/89/84 ms, in III und aVF "
         "breit und tief) mit negativen T-Wellen in III und aVF; ST-Strecken isoelektrisch. Brustwandableitungen ohne "
         "Infarktzeichen mit positiven T-Wellen; feine Muskelzitterüberlagerung in den Extremitätenableitungen."),
         viel=("Abgelaufener statt akuter Hinterwandinfarkt (Stadium III laut Datensatz): Narbenzeichen mit Q-Zacken und "
               "T-Negativierung inferior, aber ohne ST-Hebung – Vergleichsbild zu den akuten inferioren STEMI im Archiv.")),
    dict(ecg_id=447, k="LAFB", sicht=("Überdrehter Linkstyp: in I und aVL kleine, überwiegend positive QRS-Komplexe (laut "
         "Vermessung mit kleiner Q-Zacke, qR-Muster), in II, III und aVF rS-Komplexe mit tiefen S-Zacken bei kaum "
         "verbreitertem QRS; in den Brustwandableitungen tiefe S-Zacken bis V5/V6 (R/S-Übergang "
         "nach links verschoben). ST-Strecken isoelektrisch; leichte Muskelzitterüberlagerung in den Extremitätenableitungen."),
         viel=("Einziger isolierter linksanteriorer Hemiblock im Archiv – typischer Fall mit sehr weit links gedrehter Achse "
               "bei schmalem QRS; in anderen Archiv-EKGs kommt der Hemiblock nur als Nebenbefund vor (mit AV-Block I° bzw. "
               "Linksherzhypertrophie)."),
         geprueft="Ja – Befund im gerenderten EKG visuell nachvollzogen (KI-Sichtung, Extremitätenableitungen vergrößert), ärztliche Freigabe empfohlen",
         hinweise_extra="Kernbild der Klasse: Extremitätenableitungen zusätzlich vergrößert gesichtet."),
    dict(ecg_id=2145, k="WPW", sicht=("Kurze PQ-Zeit mit trägem, verbreitertem QRS-Beginn (Delta-Welle): hohe R-Zacken mit "
         "langsamem Anstieg in I, aVL und V2–V4, tiefe, breite negative QRS-Komplexe in III und aVF (negative Delta-Wellen, "
         "Pseudo-Q-Zacken), V1 überwiegend negativ; leichte sekundäre ST-Senkungen in I und aVL. Kein Originalbefundtext "
         "vorhanden, Befund nur laut Label."),
         viel=("Zweites WPW-Beispiel im Archiv, hier bei einer Frau (55 J.) mit Linkstyp, V1 überwiegend negativ (Typ B) und "
               "Pseudoinfarkt-Bild inferior – anders als beim jungen Mann mit Rechtstyp und positivem V1 (Typ A).")),
    dict(ecg_id=10094, k="LVOLT", sicht=("Durchgehend sehr kleine QRS-Amplituden in allen Extremitäten- und "
         "Brustwandableitungen (automatisch gemessen max. 0,46 mV peripher und 0,90 mV in V4), schmale QRS-Komplexe, flache "
         "T-Wellen; leichte Grundlinienschwankung und Muskelzittern in den Extremitätenableitungen."),
         viel=("Zweites Niedervoltage-Beispiel im Archiv: ältere Frau statt jüngerer Mann, und anders als dort sind auch die "
               "Brustwandableitungen klein (< 1 mV); zusätzlich abgeflachte T-Wellen (laut Originalbefund am ehesten ischämisch).")),
]


def lagetyp(a: float) -> str:
    if a < -30: return "überdrehter Linkstyp"
    if a < 30: return "Linkstyp"
    if a < 60: return "Indifferenztyp"
    if a <= 90: return "Steiltyp"
    if a <= 120: return "Rechtstyp"
    return "überdrehter Rechtstyp"


def vielfalt_texte(e, m) -> tuple[str, str]:
    afib = e["k"] == "AFIB"
    hf = int(round(m.HR_Ventr_Global))
    rh = (f"Absolute Arrhythmie ohne P-Wellen, mittlere Kammerfrequenz ca. {hf}/min" if afib
          else f"Sinusrhythmus mit ca. {hf}/min, PQ ca. {int(m.PR_Int_Global)} ms")
    achse = int(round(m.R_AxisFrontal_Global))
    mess = (f"{rh}; QRS ca. {int(m.QRS_Dur_Global)} ms, QT ca. {int(m.QT_Int_Global)} ms (QTc nach Bazett ca. "
            f"{int(m.QT_IntBazett_Global)} ms), QRS-Achse ca. {achse}° ({lagetyp(achse)}) laut automatischer Vermessung.")
    b = ("12-Kanal-Ruhe-EKG im Standardlayout (3 × 4 Ableitungen à 2,5 s, darunter 10-s-Rhythmusstreifen II; 25 mm/s, "
         "10 mm/mV). " + mess + " Sichtung: " + e["sicht"])
    return b, lagetyp(achse)


def lade_metadaten():
    raw = kt.raw_dir(KEY)
    for f in ("ptbxl_database.csv", "scp_statements.csv", "LICENSE.txt"):
        kt.download(BASE + f, raw / f)
    db = pd.read_csv(raw / "ptbxl_database.csv", index_col="ecg_id")
    db["scp"] = db.scp_codes.apply(ast.literal_eval)
    return db


def patient_text(r) -> str:
    sex = "weiblich" if int(r.sex) == 1 else "männlich"   # PTB-XL: 0 = männlich, 1 = weiblich
    return f"{sex}, {int(r.age)} Jahre"


def render(db, eintrag) -> "Path":
    raw = kt.raw_dir(KEY)
    fn = db.loc[eintrag["ecg_id"], "filename_hr"]
    for ext in (".hea", ".dat"):
        kt.download(BASE + fn + ext, raw / (fn + ext))
    rec = wfdb.rdrecord(str(raw / fn))
    n = bs.gueltige_laenge(rec.p_signal)          # konstante Auffüllung am Ende (ca. 0,1 s) weglassen
    sig = bs.filter_ekg(rec.p_signal[:n], rec.fs)
    out = kt.staging_dir(KEY) / f"ptbxl_{eintrag['ecg_id']:05d}_{kt.slug(eintrag['befund_kurz'])}.png"
    bs.render_12kanal(sig, rec.fs, rec.sig_name, out)
    return out


def messwerte(ids):
    """Optional: 12SL-Messwerte (PTB-XL+) für die Auswahl ausgeben (Grundlage der Beschreibungen)."""
    raw = kt.raw_dir(KEY)
    p = kt.download(PLUS_12SL, raw / "12sl_features.csv")   # 93 MB
    f = pd.read_csv(p, index_col="ecg_id")
    cols = ["HR_Ventr_Global", "HR_Atrial_Global", "PR_Int_Global", "QRS_Dur_Global", "QT_Int_Global",
            "QT_IntBazett_Global", "P_AxisFront_Global", "R_AxisFrontal_Global", "T_AxisFront_Global"]
    print(f.loc[ids, cols].to_string())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur-render", action="store_true", help="nur Bilder erzeugen, kein Manifest")
    ap.add_argument("--messwerte", action="store_true", help="12SL-Messwerte (PTB-XL+) ausgeben")
    ap.add_argument("--nur-1912", action="store_true",
                    help="nur Abschnitt VIELFALT 19.12.2026 rendern/eintragen (bestehende Einträge unberührt)")
    args = ap.parse_args()
    db = lade_metadaten()
    if args.messwerte:
        messwerte([e["ecg_id"] for e in AUSWAHL])
    man = kt.Manifest(KEY)
    for e in ([] if args.nur_1912 else AUSWAHL):
        r = db.loc[e["ecg_id"]]
        assert r.validated_by_human, e["ecg_id"]
        out = render(db, e)
        print("gerendert:", out.name)
        if args.nur_render:
            continue
        fn = r.filename_hr
        man.add(
            quelle_key=KEY,
            staging_datei=str(out),
            fachgebiet=e.get("fachgebiet", "Kardiologie; Innere Medizin"),
            modalitaet=MODALITAET,
            modalitaet_kurz="EKG-12-Kanal",
            koerperregion="Herz (Reizbildung und Erregungsleitung)",
            befund_kurz=e["befund_kurz"],
            titel=e["titel"],
            diagnose=e["diagnose"],
            beschreibung=e["beschreibung"],
            lernhinweise=e["lernhinweise"],
            patient=patient_text(r),
            label_original=(f"SCP-ECG-Codes (Likelihood %): {r.scp_codes}; heart_axis: {r.heart_axis}; "
                            f"Befundtext (Original): \"{' '.join(str(r.report).split())}\""),
            original_id=f"ecg_id {e['ecg_id']} ({fn})",
            original_url=BASE + fn + ".dat",
            datensatz_url=DATENSATZ_URL,
            lizenz="CC BY 4.0",
            lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"],
            urheber=URHEBER,
            namensnennung=NAMENSNENNUNG,
            zitation=ZITATION,
            bearbeitung=BEARBEITUNG,
            hinweise=("Diagnose-Labels laut Datensatz (SCP-ECG-Statements, kardiologisch validiert). "
                      "Intervalle/Achsen aus automatischer Vermessung (GE 12SL, PTB-XL+ 1.0.1, CC BY 4.0). "
                      "Originalbefundtexte teils deutsch/englisch/schwedisch. Aufnahmedatum, Patienten- "
                      "und Geräte-ID nicht im Bild. " + e.get("hinweise_extra", "")).strip(),
            geprueft=GEPRUEFT,
        )
    if not args.nur_render:
        m12 = pd.read_csv(kt.raw_dir(KEY) / "12sl_vielfalt.csv", index_col="ecg_id")
        pats = set(db.loc[[e["ecg_id"] for e in AUSWAHL], "patient_id"])
        for liste, klassen in ((VIELFALT, KLASSEN), (VIELFALT_1912, KLASSEN_1912)):
            for e in liste:
                r, K = db.loc[e["ecg_id"]], klassen[e["k"]]
                assert r.validated_by_human and r.patient_id not in pats, e["ecg_id"]
                pats.add(r.patient_id)
                if args.nur_1912 and liste is VIELFALT:
                    continue   # bestehende Vielfalt-Einträge nicht neu schreiben
                out = render(db, dict(ecg_id=e["ecg_id"], befund_kurz=K["befund"]))
                beschr, lt = vielfalt_texte(e, m12.loc[e["ecg_id"]])
                fn = r.filename_hr
                man.add(
                    quelle_key=KEY, staging_datei=str(out), fachgebiet=K["fach"], modalitaet=MODALITAET,
                    modalitaet_kurz="EKG-12-Kanal", koerperregion="Herz (Reizbildung und Erregungsleitung)",
                    befund_kurz=K["befund"], titel=K["titel"], diagnose=K["diagnose"], beschreibung=beschr,
                    lernhinweise=K["lern"], patient=patient_text(r),
                    label_original=(f"SCP-ECG-Codes (Likelihood %): {r.scp_codes}; heart_axis: {r.heart_axis}; "
                                    f"Befundtext (Original): \"{' '.join(str(r.report).split())}\""),
                    original_id=f"ecg_id {e['ecg_id']} ({fn})", original_url=BASE + fn + ".dat",
                    datensatz_url=DATENSATZ_URL, lizenz="CC BY 4.0", lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"],
                    urheber=URHEBER, namensnennung=NAMENSNENNUNG, zitation=ZITATION, bearbeitung=BEARBEITUNG,
                    hinweise=("Diagnose-Labels laut Datensatz (SCP-ECG-Statements, kardiologisch validiert). Zahlenwerte aus "
                              "automatischer Vermessung (GE 12SL, PTB-XL+ 1.0.1, CC BY 4.0); Morphologie per Kontaktbogen "
                              "gesichtet. Aufnahmedatum, Patienten- und Geräte-ID nicht im Bild."
                              + (" " + e["hinweise_extra"] if e.get("hinweise_extra") else "")),
                    geprueft=e.get("geprueft", "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"),
                    vielfalt=f"{patient_text(r)}, {lt}, Kammerfrequenz ca. {int(round(m12.loc[e['ecg_id']].HR_Ventr_Global))}/min. " + e["viel"],
                )
                print("Vielfalt:", out.name)
    print("fertig:", len(AUSWAHL), "EKGs +", len(VIELFALT) + len(VIELFALT_1912), "Vielfalt")


if __name__ == "__main__":
    main()
