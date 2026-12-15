"""CHB-MIT Scalp EEG Database (PhysioNet): kuratierte 10-s-EEG-Seiten in bipolarer Längsreihe.

Quelle:   chbmit 1.0.0, offizieller PhysioNet-Spiegel auf AWS S3 (physionet.org selbst ist in
          dieser Umgebung gesperrt): https://physionet-open.s3.amazonaws.com/chbmit/1.0.0/
Lizenz:   ODC-BY 1.0 laut Lizenzliste des Projekts. Im S3-Ordner liegt keine LICENSE.txt, die
          Projektseite https://physionet.org/content/chbmit/1.0.0/ war nicht erreichbar
          -> Hinweis im Manifest, vor Veröffentlichung einmal gegenprüfen.

Ablauf:
1. Summary-Dateien (Anfallszeiten je EDF-Datei) und SUBJECT-INFO (Geschlecht/Alter) nach
   kt.raw_dir("CHB-MIT") laden (wenige kB).
2. Je Seite nur das benötigte Stück der EDF-Datei per HTTP-Range-Request lesen
   (kt.HttpRangeFile + bs.Edf); die EDF-Dateien (ca. 40 MB je Stunde) werden nicht gespeichert.
3. 10-s-Fenster mit 3 s Vor-/Nachlauf phasenneutral filtern (Hochpass 0,5 Hz, Tiefpass 70 Hz,
   Netzbrumm-Notch 60 Hz, US-Aufnahmen) und die 18 bipolaren Kanäle der Doppelbanane, wie in der
   Datei aufgezeichnet, rendern (bs.render_eeg): 30 mm/s, Empfindlichkeit je Seite in µV/mm,
   Negativität nach oben, Sekunden- und 0,2-s-Linien, Skalenbalken. Keine Annotation/Diagnose im
   Bild (Quiz-tauglich).
4. Plausibilitätsprüfung: Fenster liegt in der Datei, Lage zum annotierten Anfall wie erwartet
   (anfallsfrei / enthält Anfallsbeginn / vollständig iktal); Kennwerte je Kanal werden ausgegeben.
5. Manifest-Einträge schreiben. Texte in AUSWAHL (Befund am gerenderten Bild visuell sowie per
   Amplituden- und Spektralanalyse der Kanäle nachvollzogen).

Auswahl: Sichtung von Kandidatenfenstern (Anfallsbeginn, iktaler Rhythmus, Hintergrund,
Artefakt) aus chb10, chb18, chb19, chb24 u. a. (Kontaktbögen in staging/CHB-MIT/_intern/).
Verworfen: Seiten mit Verstärkerübersteuerung/Nulllinien, starker Muskelüberlagerung des
Anfallsmusters oder Elektroden-Pops.

Aufruf:  python3 -I CHB-MIT.py [--nur-render]
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge")
import kt_common as kt
import kt_biosignale as bs

import argparse
import re

import numpy as np
from scipy.signal import welch

KEY = "CHB-MIT"
BASE = "https://physionet-open.s3.amazonaws.com/chbmit/1.0.0/"
DATENSATZ_URL = "https://doi.org/10.13026/C2K01R"
DAUER = 10.0
VORLAUF = 3.0
HP, LP, NOTCH = 0.5, 70.0, 60.0
FS = 256.0
TITEL_BILD = "EEG · bipolare Längsreihe (Doppelbanane)"

ZITATION = (
    "Shoeb AH. Application of machine learning to epileptic seizure onset detection and treatment. "
    "PhD thesis, Massachusetts Institute of Technology, 2009. – Guttag J. CHB-MIT Scalp EEG Database "
    "(version 1.0.0). PhysioNet 2010. doi:10.13026/C2K01R. – Shoeb A, Guttag J. Application of machine "
    "learning to epileptic seizure detection. Proceedings of the 27th International Conference on "
    "Machine Learning (ICML), Haifa 2010:975-982. – Goldberger AL, Amaral LAN, Glass L, et al. "
    "PhysioBank, PhysioToolkit, and PhysioNet: components of a new research resource for complex "
    "physiologic signals. Circulation 2000;101(23):e215-e220."
)
URHEBER = ("Shoeb AH, Guttag J (Massachusetts Institute of Technology) mit Children's Hospital Boston; "
           "veröffentlicht über PhysioNet")
NAMENSNENNUNG = ("EEG: CHB-MIT Scalp EEG Database, Shoeb & Guttag, PhysioNet, ODC-BY 1.0, "
                 "bearbeitet (Ausschnitt aus Rohdaten gerendert)")
GEPRUEFT = "Ja – Befund im gerenderten EEG visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
MODALITAET = ("Oberflächen-EEG (Kopfhaut-Elektroden nach dem 10-20-System, Langzeitableitung, 256 Hz, "
              "16 bit); 10-s-Seite in bipolarer Längsreihe („Doppelbanane“, 18 Kanäle: links temporal, "
              "links parasagittal, rechts parasagittal, rechts temporal, Mittellinie), 30 mm/s")
FACH = "Neurologie; Neuropädiatrie"
LIZENZ_HINWEIS = ("Lizenzangabe ODC-BY 1.0 laut Lizenzliste des Projekts; die PhysioNet-Projektseite "
                  "(physionet.org/content/chbmit/1.0.0/) ist in der Kurationsumgebung gesperrt und der "
                  "S3-Spiegel enthält keine LICENSE.txt – vor Veröffentlichung dort einmal gegenprüfen.")

# Seitenauswahl: rec = EDF-Datei, t0 = Seitenbeginn in s ab Dateibeginn, uv = Empfindlichkeit (µV/mm),
# lage = erwartete Lage zum annotierten Anfall ("anfallsfrei" | "beginn" | "iktal").
AUSWAHL = [
    dict(
        rec="chb19_01", t0=1810, uv=10, lage="anfallsfrei",
        befund_kurz="Alpha-Grundrhythmus",
        vielfalt=('Typischer Fall eines wachen Hintergrund-EEGs mit posteriorem Alpha-Grundrhythmus; einzige Normalvergleichsseite im Archiv. Gleiche Patientin wie die Lidschlag- und die bifrontale Anfallsseite, aber aus einer anfallsfreien Datei; leichte Augenbewegungs- und Muskelartefakte wie im Klinikalltag üblich.'),
        titel="Wach-EEG mit posteriorem Alpha-Grundrhythmus",
        diagnose=("Interiktales Wach-EEG ohne Anfallsmuster: posteriorer Alpha-Grundrhythmus um 9 Hz "
                  "(Datei laut Datensatz anfallsfrei)"),
        beschreibung=(
            "Bipolare Längsreihe, 30 mm/s, 10 µV/mm, Negativität nach oben. In den hinteren Gliedern aller "
            "vier Ketten (P7–O1, P3–O1, P4–O2, P8–O2) und in Cz–Pz kontinuierlicher, an- und abschwellender "
            "Alpha-Rhythmus von etwa 9 Hz mit Amplituden bis ca. 60–75 µV (Spitze zu Spitze), seitengleich. "
            "Frontopolar (Fp1-/Fp2-Ableitungen) langsame Potenziale um 1 Hz bis ca. 130 µV, am ehesten durch "
            "Augenbewegungen. In den temporalen Ketten eingestreut feine, hochfrequente Muskelpotenziale. "
            "Keine epilepsietypischen Potenziale, kein Anfallsmuster."),
        lernhinweise=(
            "Der posteriore Grundrhythmus (Alpha, 8–13 Hz) ist bei geschlossenen Augen okzipital am "
            "stärksten, wird durch Augenöffnen blockiert und erscheint in der Längsreihe in den hinteren "
            "Gliedern jeder Kette (…–O1/O2). Ein Grundrhythmus unter 8 Hz gilt beim wachen Erwachsenen als "
            "verlangsamt; frontopolare Augenbewegungsartefakte nicht als frontale Verlangsamung fehldeuten."),
    ),
    dict(
        rec="chb19_01", t0=1440, uv=20, lage="anfallsfrei",
        befund_kurz="Lidschlagartefakte",
        vielfalt=('Artefakt-Beispiel aus derselben anfallsfreien Datei wie die Alpha-Seite (ca. 6 min früher): statt ruhigem Grundrhythmus wiederholte Lidschläge und temporale Muskelartefakte – Gegenüberstellung zerebrale Aktivität versus Artefakt bei derselben Patientin.'),
        titel="EEG mit Lidschlag- und Muskelartefakten",
        diagnose=("Artefakte: Lidschlagartefakte frontopolar, Muskelartefakte temporal (interiktaler "
                  "Abschnitt, Datei laut Datensatz anfallsfrei)"),
        beschreibung=(
            "Bipolare Längsreihe, 30 mm/s, 20 µV/mm, Negativität nach oben. In den ersten Gliedern der vier "
            "Ketten (Fp1–F7, Fp1–F3, Fp2–F4, Fp2–F8) wiederholt kurze (ca. 0,2–0,4 s), seitengleiche, nach "
            "unten gerichtete Auslenkungen (Fp-Elektroden positiv) bis ca. 350 µV, u. a. bei ca. 1,8, 2,3, "
            "4,2, 5,9 und 9,6 s; in den zweiten Kettengliedern (F7–T7, F3–C3, F4–C4, F8–T8) und in Fz–Cz deutlich kleiner, weiter posterior nicht mehr nachweisbar. "
            "Zusätzlich in den temporalen Ketten anhaltende hochfrequente Muskelaktivität mit einer "
            "Verstärkung um 3,0–3,6 s sowie eine kurze lokalisierte Auslenkung um 6,6–7,1 s nur in P4–O2 und "
            "P8–O2 (gemeinsame Elektrode O2). Posterior im Hintergrund Alpha-Rhythmus."),
        lernhinweise=(
            "Lidschlag: Beim Lidschluss dreht der Bulbus nach oben (Bell-Phänomen), die positiv geladene "
            "Hornhaut nähert sich Fp1/Fp2 – daher seitengleiche, frontopolar begrenzte Positivierung ohne "
            "vorausgehende Spitze und mit raschem Abfall nach hinten (Abgrenzung zu frontalen Sharp-Waves). "
            "Ein Potenzial nur in Ableitungen mit einer gemeinsamen Elektrode (hier O2) spricht für ein "
            "Elektrodenartefakt; Muskelartefakte sind schneller als zerebrale Aktivität und temporal betont."),
    ),
    dict(
        rec="chb19_30", t0=3155, uv=15, lage="beginn",
        befund_kurz="Anfallsbeginn-bifrontal",
        vielfalt=('Anfallsbeginn bei einer 19-jährigen Patientin mit rhythmischer Theta-Aktivität (ca. 5 Hz), bifrontal betont, und Übergang in schnellere Aktivität – im Unterschied zum Anfallsbeginn von chb24 kein Spike-Wave-Muster; niedrigere Amplituden (15 µV/mm).'),
        titel="EEG: Beginn eines Anfallsmusters mit rhythmischer Theta-Aktivität",
        diagnose=("Iktales EEG: Anfallsbeginn mit rhythmischer Aktivität um 5 Hz, bifrontal betont "
                  "(laut Datensatz Anfall 3159–3240 s, auf der Seite ab 4 s)"),
        beschreibung=(
            "Bipolare Längsreihe, 30 mm/s, 15 µV/mm, Negativität nach oben. In den ersten knapp 4 s "
            "Hintergrundaktivität niedriger Amplitude. Ab ca. 4 s abrupt einsetzende, hochamplitudige "
            "rhythmische Wellen um 5 Hz (Theta) mit Maximum bifrontal (Fp1–F3, Fp2–F4, bis ca. 400 µV Spitze "
            "zu Spitze), die zugleich frontotemporal und in der Mittellinie erscheinen (F8–T8, Fz–Cz). Ab "
            "ca. 6,5 s geht das Muster in eine niedrigere, schnellere rhythmische Aktivität über (rechts "
            "frontotemporal um 10 Hz) – Evolution in Frequenz und Amplitude. Am Seitenende Muskelartefakte "
            "links temporal."),
        lernhinweise=(
            "Kennzeichen eines Anfallsmusters ist die Evolution: plötzlich einsetzende rhythmische "
            "Aktivität, die sich in Frequenz, Amplitude und Ausbreitung ändert – anders als stereotype "
            "Artefakte. Frontal betonte Anfallsmuster nicht mit Augenbewegungen verwechseln: für einen "
            "zerebralen Ursprung sprechen Rhythmizität und ein Feld über F3/F4/Fz hinaus."),
        hinweise_extra="Annotierter Anfallsbeginn und sichtbarer Beginn des Musters stimmen überein (ca. 4 s auf der Seite).",
    ),
    dict(
        rec="chb24_01", t0=478, uv=50, lage="beginn",
        befund_kurz="Anfallsbeginn-Spike-Wave",
        vielfalt=('Anfallsbeginn bei einem anderen Fall (chb24, Alter/Geschlecht im Datensatz nicht angegeben): abrupter Übergang aus dem Hintergrund in generalisierte Spike-Wave-Komplexe um 2,5 Hz mit sehr hohen Amplituden (50 µV/mm) – Gegenstück zum bifrontalen Theta-Beginn von chb19.'),
        titel="EEG: Anfallsbeginn mit generalisierten Spike-Wave-Komplexen",
        diagnose=("Iktales EEG: Anfallsbeginn, übergehend in generalisierte rhythmische Spike-Wave-Komplexe "
                  "um 2,5 Hz (laut Datensatz Anfall 480–505 s)"),
        beschreibung=(
            "Bipolare Längsreihe, 30 mm/s, wegen hoher Amplituden 50 µV/mm, Negativität nach oben. Bis ca. "
            "5 s Hintergrundaktivität, in den temporalen Ketten von Muskelartefakten überlagert, "
            "frontopolar ein Lidschlag bei ca. 2,9 s. Ab ca. 5,1 s rhythmische steile Wellen von 3–4 Hz mit "
            "frontozentralem Maximum (Fz–Cz, Fp1–F3, F3–C3, bis ca. 700 µV). Ab ca. 6,2 s hochamplitudige "
            "rhythmische Spike-Wave-Komplexe um 2,4 Hz in allen Ableitungen beider Hemisphären, "
            "frontozentral betont (F4–C4, Fz–Cz bis ca. 1,5–1,7 mV Spitze zu Spitze)."),
        lernhinweise=(
            "Generalisierte Spike-Wave-Komplexe erfassen beide Hemisphären nahezu gleichzeitig, meist "
            "frontal betont. Klassische 3/s-Spike-Wave-Aktivität findet sich bei typischen Absencen, "
            "langsamere Komplexe (≤ 2,5 Hz) eher bei atypischen Absencen bzw. strukturellen Epilepsien – der "
            "Anfallstyp ist im Datensatz nicht angegeben. Bei hohen Amplituden Empfindlichkeit reduzieren, "
            "damit sich die Kanäle nicht überlagern."),
        hinweise_extra=("Der annotierte Anfallsbeginn (480 s, auf der Seite bei 2 s) liegt etwa 3 s vor der "
                        "deutlich sichtbaren EEG-Veränderung (ca. 483 s, auf der Seite bei 5 s)."),
    ),
    dict(
        rec="chb24_01", t0=486, uv=70, lage="iktal",
        befund_kurz="Spike-Wave-iktal",
        vielfalt=('Verlaufsbild desselben Anfalls wie die Seite ab 478 s (8 s später, vollständig iktal): zeigt die Verlangsamung der Spike-Wave-Komplexe von ca. 2,2 auf 1,8 Hz im Anfallsverlauf (Lernziel Evolution); Empfindlichkeit 70 µV/mm.'),
        titel="EEG: Generalisierte Spike-Wave-Aktivität im Anfall",
        diagnose=("Iktales EEG: generalisierte rhythmische Spike-/Polyspike-Wave-Komplexe um 2 Hz "
                  "(laut Datensatz Anfall 480–505 s, Seite vollständig im Anfall)"),
        beschreibung=(
            "Bipolare Längsreihe, 30 mm/s, wegen sehr hoher Amplituden 70 µV/mm, Negativität nach oben. Über "
            "die ganze Seite in allen Ableitungen beider Hemisphären rhythmische Komplexe aus einer oder "
            "mehreren Spitzen (Spike bzw. Polyspike) mit nachfolgender hoher langsamer Welle, anfangs um "
            "2,2 Hz, in der zweiten Seitenhälfte auf ca. 1,8 Hz verlangsamt. Amplitudenmaximum frontozentral "
            "(Fz–Cz bis ca. 1,7 mV Spitze zu Spitze), frontotemporal und frontopolar niedriger, "
            "parietookzipital am geringsten (P3–O1, Cz–Pz um 0,5 mV). Keine normale Hintergrundaktivität "
            "erkennbar."),
        lernhinweise=(
            "Im Anfallsverlauf werden rhythmische Entladungen typischerweise langsamer, bevor das Muster "
            "endet (Evolution). Spike-Wave-Komplex: Spitze (< 70 ms) oder Polyspike, gefolgt von einer "
            "langsamen Welle; generalisiert bedeutet gleichzeitig in allen Ketten beider Seiten."),
        hinweise_extra="Gleicher Anfall wie die Seite ab 478 s derselben Datei (Überlappung 2 s).",
    ),
]


def dez(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def hms(s: float) -> str:
    s = int(round(s))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def summary_anfaelle(raw, pat: str, datei: str) -> list[tuple[int, int]]:
    """(Beginn, Ende) in s aller annotierten Anfälle einer EDF-Datei laut chbXX-summary.txt."""
    p = kt.download(BASE + f"{pat}/{pat}-summary.txt", raw / pat / f"{pat}-summary.txt")
    aktuell, gefunden, anzahl, beginn, ende = None, False, None, [], []
    for zeile in p.read_text(encoding="latin-1").splitlines():
        m = re.match(r"File Name:\s*(\S+)", zeile)
        if m:
            aktuell = m.group(1)
            gefunden |= aktuell == datei
            continue
        if aktuell != datei:
            continue
        if m := re.match(r"Number of Seizures in File:\s*(\d+)", zeile):
            anzahl = int(m.group(1))
        if m := re.match(r"Seizure(?: \d+)? Start Time:\s*(\d+)\s*seconds", zeile):
            beginn.append(int(m.group(1)))
        if m := re.match(r"Seizure(?: \d+)? End Time:\s*(\d+)\s*seconds", zeile):
            ende.append(int(m.group(1)))
    assert gefunden, f"{datei} fehlt in {p.name}"
    assert anzahl == len(beginn) == len(ende), (datei, anzahl, beginn, ende)
    return list(zip(beginn, ende))


def patient_text(raw, pat: str) -> str:
    p = kt.download(BASE + "SUBJECT-INFO", raw / "SUBJECT-INFO")
    for zeile in p.read_text(encoding="latin-1").splitlines():
        teile = zeile.split()
        if len(teile) == 3 and teile[0] == pat:
            geschlecht = {"F": "weiblich", "M": "männlich"}[teile[1]]
            return f"{geschlecht}, {dez(float(teile[2]))} Jahre"
    return "Alter und Geschlecht im Datensatz nicht angegeben (Fall nicht in SUBJECT-INFO)"


def pruefe_lage(e: dict, anfaelle: list[tuple[int, int]]):
    a, b = e["t0"], e["t0"] + DAUER
    if e["lage"] == "anfallsfrei":
        assert all(ende <= a or beginn >= b for beginn, ende in anfaelle), (e["rec"], anfaelle)
    elif e["lage"] == "beginn":
        assert any(a < beginn < b for beginn, _ in anfaelle), (e["rec"], anfaelle)
    elif e["lage"] == "iktal":
        assert any(beginn <= a and ende >= b for beginn, ende in anfaelle), (e["rec"], anfaelle)
    else:
        raise ValueError(e["lage"])


def lese_seite(e: dict):
    pat = e["rec"].split("_")[0]
    url = BASE + f"{pat}/{e['rec']}.edf"
    edf = bs.Edf(kt.HttpRangeFile(url, block_size=1 << 18))
    kanaele = [k for g in bs.DOPPELBANANE for k in g]
    assert {float(edf.fs[edf.index(k)]) for k in kanaele} == {FS}
    t0 = float(e["t0"])
    assert 0.0 <= t0 and t0 + DAUER <= edf.dauer_s, (e["rec"], t0, edf.dauer_s)
    a, b = max(0.0, t0 - VORLAUF), min(edf.dauer_s, t0 + DAUER + VORLAUF)
    roh = edf.lese(kanaele, a, b - a)
    i0, n = int(round((t0 - a) * FS)), int(round(DAUER * FS))
    gruppen = []
    for g in bs.DOPPELBANANE:
        gruppe = []
        for k in g:
            y = bs.filter_phasenneutral(roh[k], FS, hp=HP, lp=LP, notch=NOTCH)[i0:i0 + n]
            assert len(y) == n and np.isfinite(y).all(), k
            gruppe.append((bs.ableitungsname(k), y))
        gruppen.append(gruppe)
    return gruppen, edf.dauer_s, url


def kennwerte(gruppen):
    """Kontrollausgabe je Kanal: Spannweite (2.–98. Perzentil) und Spektralgipfel 1–30 Hz je Seitenhälfte."""
    for g in gruppen:
        for name, y in g:
            spitzen = []
            for h in (y[: len(y) // 2], y[len(y) // 2:]):
                f, pxx = welch(h, fs=FS, nperseg=512)
                m = (f >= 1) & (f <= 30)
                spitzen.append(f[m][np.argmax(pxx[m])])
            p2, p98 = np.percentile(y, [2, 98])
            print(f"    {name:8s} p2–p98 {p98 - p2:7.0f} µV   Gipfel {spitzen[0]:5.1f} | {spitzen[1]:5.1f} Hz")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur-render", action="store_true", help="nur Bilder erzeugen, kein Manifest")
    args = ap.parse_args()
    raw = kt.raw_dir(KEY)
    man = kt.Manifest(KEY)
    erzeugt = set()
    for e in AUSWAHL:
        pat = e["rec"].split("_")[0]
        anfaelle = summary_anfaelle(raw, pat, e["rec"] + ".edf")
        pruefe_lage(e, anfaelle)
        gruppen, dauer_datei, url = lese_seite(e)
        out = kt.staging_dir(KEY) / f"chbmit_{e['rec']}_{e['t0']:05d}_{kt.slug(e['befund_kurz'])}.png"
        fuss = (f"30 mm/s · {dez(e['uv'])} µV/mm · Hochpass 0,5 Hz · Tiefpass 70 Hz · Notch 60 Hz")
        bs.render_eeg(gruppen, FS, out, dauer_s=DAUER, uv_pro_mm=e["uv"], titel=TITEL_BILD, fusszeile=fuss)
        erzeugt.add(str(out))
        print("gerendert:", out.name)
        kennwerte(gruppen)
        if args.nur_render:
            continue
        t0, t1 = e["t0"], e["t0"] + DAUER
        if anfaelle:
            label = "; ".join(f"Seizure Start Time: {s} seconds, Seizure End Time: {x} seconds" for s, x in anfaelle)
        else:
            label = "Number of Seizures in File: 0"
        label = f"{e['rec']}.edf ({pat}-summary.txt): {label}"
        bearbeitung = (
            f"10-s-Ausschnitt ({dez(t0)}–{dez(t1)} s der {dez(round(dauer_datei / 60))}-min-Datei {e['rec']}.edf) "
            "per HTTP-Range-Request aus den EDF-Rohdaten (256 Hz, 16 bit) gelesen und gerendert: die 18 bipolaren "
            "Kanäle der Doppelbanane wie aufgezeichnet, phasenneutrale Filterung (Hochpass 0,5 Hz, Tiefpass 70 Hz, "
            f"Netzbrumm-Notch 60 Hz, mit 3 s Vor- und Nachlauf), 30 mm/s, {dez(e['uv'])} µV/mm, Negativität nach "
            f"oben, Sekunden- und 0,2-s-Linien, Skalenbalken 1 s / {dez(10 * e['uv'])} µV, Kanalnamen in "
            "10-20-Schreibweise (Datei: FP1-F7 -> Bild: Fp1–F7); ca. 2050 px breit. Keine Annotationen, keine "
            "Diagnose, kein Datum, keine ID im Bild.")
        man.add(
            quelle_key=KEY,
            staging_datei=str(out),
            fachgebiet=FACH,
            modalitaet=MODALITAET,
            modalitaet_kurz="EEG",
            koerperregion="Gehirn (Kopfhaut-EEG beider Hemisphären)",
            befund_kurz=e["befund_kurz"],
            titel=e["titel"],
            diagnose=e["diagnose"],
            beschreibung=e["beschreibung"],
            lernhinweise=e["lernhinweise"],
            patient=patient_text(raw, pat),
            label_original=label,
            original_id=f"{e['rec']}.edf, {dez(t0)}–{dez(t1)} s ({hms(t0)}–{hms(t1)} ab Aufnahmebeginn der Datei)",
            original_url=url,
            datensatz_url=DATENSATZ_URL,
            lizenz="ODC-BY 1.0",
            lizenz_url=kt.LIZENZ_URLS["ODC-BY 1.0"],
            urheber=URHEBER,
            namensnennung=NAMENSNENNUNG,
            zitation=ZITATION,
            bearbeitung=bearbeitung,
            hinweise=(
                "Langzeit-EEG-Ableitungen von Kindern, Jugendlichen und jungen Erwachsenen mit Epilepsie "
                "(Children's Hospital Boston; 1,5–22 Jahre laut SUBJECT-INFO). Anfallszeiten laut Summary-Datei "
                "des Datensatzes (Beginn = von Experten markierte früheste anfallsbezogene EEG-Veränderung, laut "
                "Shoeb & Guttag 2010); Anfallstyp und EEG-Befundung sind im Datensatz nicht angegeben – "
                "Beschreibung aus Sichtung sowie Amplituden- (2.–98. Perzentil) und Spektralanalyse des "
                "gerenderten Ausschnitts. "
                + e.get("hinweise_extra", "") + " " + LIZENZ_HINWEIS).replace("  ", " ").strip(),
            geprueft=GEPRUEFT,
            vielfalt=e.get("vielfalt", ""),
        )
    if not args.nur_render:
        for row in man.entries():
            if row["staging_datei"] not in erzeugt:
                man.remove(row["staging_datei"])
        for p in kt.staging_dir(KEY).glob("chbmit_*.png"):
            if str(p) not in erzeugt:
                p.unlink()
    print("fertig:", len(AUSWAHL), "EEG-Seiten")


if __name__ == "__main__":
    main()
