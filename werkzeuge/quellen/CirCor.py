"""CirCor DigiScope Phonocardiogram Dataset (PhysioNet): kuratierte Herzton-Aufnahmen (PCG).

Quelle:   circor-heart-sound 1.0.3, offizieller PhysioNet-Spiegel auf AWS S3 (physionet.org selbst
          ist in dieser Umgebung gesperrt):
          https://physionet-open.s3.amazonaws.com/circor-heart-sound/1.0.3/
Lizenz:   ODC-BY 1.0 (LICENSE.txt im Datensatzordner, geprüft: „# ODC Attribution License (ODC-By)“)

Ablauf:
1. training_data.csv + LICENSE.txt laden; je ausgewähltem Patienten nur die Aufnahme am
   lautesten Auskultationsort (<id>_<Ort>.wav/.hea/.tsv, je ca. 100–250 kB).
2. 4-s-Fenster (vollständig segmentiert, beginnt kurz vor einem S1) darstellen:
   oben Zeitsignal (Bandpass 25–400 Hz, phasenneutral, auf das 99,9-%-Perzentil normiert) mit
   farbiger Hinterlegung der Segmentierung aus der .tsv-Datei (S1 / Systole / S2 / Diastole),
   unten Spektrogramm (0–800 Hz) mit gleicher Zeitachse. Keine Diagnose im Bild.
3. Manifest-Einträge schreiben; Geräuschmerkmale (Zeitpunkt, Form, Grad, Tonhöhe, Klang) wörtlich
   aus der CSV, Herzfrequenz aus den S1-Abständen im Fenster.

Auswahl: Qualitätsmaße (Anteil segmentiert, Verhältnis Systole/Diastole) für alle Kandidaten der
jeweiligen Geräuschkategorie, dann visuelle Sichtung (staging/CirCor/_intern/). Diastolische
Geräusche (nur 5 Patienten im Datensatz) waren in keiner Aufnahme sichtbar abgrenzbar -> nicht gewählt.

Aufruf:  python3 -I CirCor.py [--nur-render]
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge")
import kt_common as kt

import argparse

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from scipy import signal as sps  # noqa: E402
from scipy.io import wavfile  # noqa: E402

KEY = "CirCor"
BASE = "https://physionet-open.s3.amazonaws.com/circor-heart-sound/1.0.3/"
DATENSATZ_URL = "https://doi.org/10.13026/tshs-mw03"
DAUER = 4.0

ZITATION = (
    "Oliveira J, Renna F, Costa PD, Nogueira M, Oliveira C, Ferreira C, Jorge A, Mattos S, Hatem T, "
    "Tavares T, Elola A, Rad AB, Sameni R, Clifford GD, Coimbra MT. The CirCor DigiScope Dataset: "
    "From Murmur Detection to Murmur Classification. IEEE J Biomed Health Inform 2022;26(6):2524-2535. "
    "doi:10.1109/JBHI.2021.3137048. – Oliveira J, Renna F, Costa P, et al. The CirCor DigiScope "
    "Phonocardiogram Dataset (version 1.0.3). PhysioNet 2022. doi:10.13026/tshs-mw03. – Goldberger AL, "
    "Amaral LAN, Glass L, et al. PhysioBank, PhysioToolkit, and PhysioNet: components of a new research "
    "resource for complex physiologic signals. Circulation 2000;101(23):e215-e220."
)
URHEBER = ("Oliveira J, Renna F, Costa PD, Coimbra MT et al. (CirCor DigiScope Dataset, Screening-Kampagnen "
           "„Caravana do Coração“, Paraíba, Brasilien); veröffentlicht über PhysioNet")
NAMENSNENNUNG = ("Herztöne: CirCor DigiScope Phonocardiogram Dataset, Oliveira et al., PhysioNet, "
                 "ODC-BY 1.0, bearbeitet (Ausschnitt grafisch dargestellt)")
GEPRUEFT = "Ja – Geräuschmerkmale im Zeitsignal und Spektrogramm visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
MODALITAET = ("Phonokardiogramm (elektronisches Stethoskop, 4000 Hz), 4-s-Ausschnitt: Zeitsignal mit "
              "Segmentierung S1/Systole/S2/Diastole und Spektrogramm")
BEARBEITUNG = (
    "Aus der WAV-Aufnahme (4000 Hz, 16 bit) 4-s-Ausschnitt dargestellt: oben Zeitsignal nach phasenneutralem "
    "Bandpass 25–400 Hz (Butterworth 4. Ordnung), auf das 99,9-%-Perzentil normiert (Amplitude ohne Einheit), "
    "farbig hinterlegt mit der Segmentierung des Datensatzes (.tsv: S1, Systole, S2, Diastole); unten "
    "Spektrogramm (Hochpass 25 Hz, Hann-Fenster 64 ms, 0–800 Hz, Dynamik 55 dB). 2000 × 960 px. "
    "Keine Diagnose, keine Patienten-ID im Bild.")

ORTE = {"AV": "Aortenareal (AV)", "PV": "Pulmonalareal (PV)", "TV": "Trikuspidalareal (TV)",
        "MV": "Mitralareal (MV)", "Phc": "sonstige Stelle (Phc)"}
ORTE_TEXT = {"AV": "Aortenareal (2. ICR rechts parasternal)", "PV": "Pulmonalareal (2. ICR links parasternal)",
             "TV": "Trikuspidalareal (4./5. ICR links parasternal)", "MV": "Mitralareal (Herzspitze)"}
ALTER = {"Neonate": ("Neugeborenes", "Neugeborenes"), "Infant": ("Säugling", "Säugling"),
         "Child": ("Kind", "Kind"), "Adolescent": ("Jugendlicher", "Jugendliche"),
         "Young Adult": ("junger Erwachsener", "junge Erwachsene")}
FARBEN = {1: ("S1", "#9ecae1"), 2: ("Systole", "#fdd9a8"), 3: ("S2", "#a8dca0"), 4: ("Diastole", "#e9e9e9")}

PAED = "Pädiatrie; Kardiologie"
PAED_AM = "Pädiatrie; Kardiologie; Allgemeinmedizin"

# ---------------------------------------------------------------------------
# Auswahl (Patient, Ort, Fensterbeginn in s) -> Texte. Merkmale laut CSV, Frequenz aus S1-Abständen.
AUSWAHL = [
    dict(
        pid=50770, ort="MV", t0=15.90, befund_kurz="Normale-Herztoene", fachgebiet=PAED_AM,
        titel="Normale Herztöne ohne Herzgeräusch (Mitralareal)",
        diagnose="Kein Herzgeräusch (Datensatz: Murmur „Absent“, Gesamtbeurteilung „Normal“)",
        beschreibung=(
            "Phonokardiogramm eines Kindes über dem Mitralareal, 4-s-Ausschnitt mit sechs vollständigen "
            "Herzzyklen, Herzfrequenz ca. 95/min (Zykluslänge 0,60–0,68 s). S1 und S2 sind als kurze, "
            "klar abgegrenzte Schwingungsgruppen zu erkennen; Systole und Diastole dazwischen sind nahezu "
            "still, im Spektrogramm erscheinen nur die Herztöne als schmale senkrechte Energiebänder. "
            "S1 ist tieffrequent (Energie überwiegend unter 200 Hz), S2 kürzer und schärfer mit Anteilen "
            "bis etwa 600–700 Hz."),
        lernhinweise=(
            "Im normalen Phonokardiogramm sind nur S1 (Schluss der AV-Klappen) und S2 (Schluss der "
            "Taschenklappen) zu sehen; die Systole ist kürzer als die Diastole. Jede anhaltende "
            "Schwingungsaktivität zwischen den Herztönen entspricht einem Geräusch."),
        vielfalt=(
            "Einzige Aufnahme ohne Herzgeräusch im Archiv und damit das Vergleichsbild zu den vier "
            "Geräuschbeispielen: typischer Normalbefund mit nur S1 und S2 und stiller Systole/Diastole. Als "
            "einziges der fünf Phonokardiogramme von einem Jungen, über dem Mitralareal (Herzspitze) und aus der "
            "Kampagne 2014 aufgenommen (ca. 95/min)."),
    ),
    dict(
        pid=84949, ort="TV", t0=1.13, befund_kurz="Holosystolisches-Geraeusch-Plateau", fachgebiet=PAED,
        titel="Holosystolisches Herzgeräusch (Plateau, Trikuspidalareal)",
        diagnose=("Systolisches Herzgeräusch: holosystolisch, Plateau-Form, Grad III/VI, hochfrequent, rau "
                  "(Datensatz-Merkmale; Gesamtbeurteilung „Abnormal“)"),
        beschreibung=(
            "Phonokardiogramm eines Kindes über dem Trikuspidalareal (linker unterer Sternalrand), "
            "Herzfrequenz ca. 110/min. Zwischen S1 und S2 füllt in jedem Zyklus ein dichtes, gleichmäßig "
            "lautes Geräusch die gesamte Systole aus (Plateau); S1 und S2 heben sich als einzelne "
            "Ausschläge an Beginn und Ende des Geräuschs noch ab. Im Spektrogramm reicht die "
            "Geräuschenergie bis über 700 Hz (hochfrequent), die Diastole ist dagegen still. Laut "
            "Datensatz an allen vier Auskultationsorten hörbar, am lautesten über dem Trikuspidalareal."),
        lernhinweise=(
            "Holosystolische Geräusche beginnen mit S1 und reichen bis S2 – typisch für einen Rückfluss "
            "oder Shunt während der gesamten Systole (z. B. Ventrikelseptumdefekt, Mitral- oder "
            "Trikuspidalinsuffizienz). Grad III/VI ist gut hörbar, aber ohne tastbares Schwirren."),
        vielfalt=(
            "Eines von zwei holosystolischen Geräuschen im Archiv (beide Mädchen im Kindesalter, "
            "Trikuspidalareal, Grad III/VI laut Datensatz): hier gleichbleibend laute Plateau-Form mit rauem "
            "Klang bei schnellerer Herzfrequenz (ca. 110/min); S1 und S2 heben sich noch ab. Das zweite Beispiel "
            "(Patient 85031) ist spindelförmig, hauchend und langsamer."),
    ),
    dict(
        pid=85031, ort="TV", t0=1.49, befund_kurz="Holosystolisches-Geraeusch-spindelfoermig",
        fachgebiet=PAED,
        titel="Lautes holosystolisches Herzgeräusch mit Spindelform (Trikuspidalareal)",
        diagnose=("Systolisches Herzgeräusch: holosystolisch, spindelförmig (Crescendo-Decrescendo), "
                  "Grad III/VI, hochfrequent, hauchend (Datensatz-Merkmale; Gesamtbeurteilung „Abnormal“)"),
        beschreibung=(
            "Phonokardiogramm eines Kindes über dem Trikuspidalareal, Herzfrequenz ca. 66/min. In jedem "
            "Zyklus folgt auf S1 ein sehr lautes Geräusch, das bis an S2 heranreicht und in der Mitte "
            "der Systole am lautesten ist (Spindelform), sodass S1 und S2 im Zeitsignal kaum abzugrenzen "
            "sind. Im Spektrogramm breitbandige Geräuschenergie bis 800 Hz während der Systole, die lange "
            "Diastole ist bis auf einzelne kurze, leise Transienten still. Laut Datensatz an allen vier "
            "Auskultationsorten hörbar."),
        lernhinweise=(
            "Die Form eines Geräusches (Plateau, Crescendo, Decrescendo, Spindel) beschreibt den "
            "Lautstärkeverlauf und hilft bei der Zuordnung; die Einteilung nach Zeitpunkt (früh-, mittel-, "
            "spät-, holosystolisch) ist aber vorrangig. Ein lautes holosystolisches Geräusch beim Kind "
            "erfordert eine Echokardiographie."),
        vielfalt=(
            "Zweites holosystolisches Geräusch im Archiv: anders als das Plateau-Beispiel (Patient 84949) "
            "spindelförmiger Lautstärkeverlauf und hauchender statt rauer Klang (laut Datensatz), langsamere "
            "Herzfrequenz (ca. 66/min) mit langer Diastole; das Geräusch ist so laut, dass S1 und S2 im "
            "Zeitsignal kaum abgrenzbar sind. Größeres Kind (139 cm, 40,8 kg)."),
    ),
    dict(
        pid=40840, ort="PV", t0=1.32, befund_kurz="Mesosystolisches-Austreibungsgeraeusch",
        fachgebiet=PAED,
        titel="Mesosystolisches spindelförmiges Herzgeräusch (Pulmonalareal)",
        diagnose=("Systolisches Herzgeräusch: mesosystolisch, spindelförmig (Crescendo-Decrescendo), "
                  "Grad III/VI, hochfrequent, rau (Datensatz-Merkmale; Gesamtbeurteilung „Abnormal“)"),
        beschreibung=(
            "Phonokardiogramm einer Jugendlichen über dem Pulmonalareal (2. ICR links parasternal), "
            "Herzfrequenz ca. 78/min. In jedem Zyklus schwillt nach S1 ein raues Geräusch an, erreicht "
            "in der Mitte der Systole sein Maximum und nimmt bis S2 wieder ab; im Spektrogramm bildet "
            "es eine typische Spindel- bzw. Rautenform mit Anteilen bis etwa 700 Hz. In der Diastole "
            "nur leises Hintergrundrauschen (gegen Ende des Ausschnitts etwas stärker). Laut Datensatz "
            "an allen vier Auskultationsorten hörbar, am lautesten über dem Pulmonalareal."),
        lernhinweise=(
            "Spindelförmige (Crescendo-Decrescendo) mesosystolische Geräusche sind typische "
            "Austreibungsgeräusche, z. B. bei Pulmonal- oder Aortenstenose oder als Flussgeräusch "
            "beim Vorhofseptumdefekt. Die Lautstärke folgt dem Druckgradienten über der Klappe, "
            "deshalb das Maximum in der Mitte der Systole."),
        vielfalt=(
            "Einziges mesosystolisches Austreibungsgeräusch im Archiv – typischer Fall mit Spindel-/Rautenform "
            "und Maximum in der Mitte der Systole, Punctum maximum über dem Pulmonalareal. Ältestes Kind der "
            "Auswahl (Jugendliche, 147 cm, 36,1 kg), Herzfrequenz ca. 78/min."),
    ),
    dict(
        pid=68306, ort="PV", t0=5.98, befund_kurz="Fruehsystolisches-Geraeusch-Decrescendo", fachgebiet=PAED,
        titel="Frühsystolisches Decrescendo-Geräusch (Pulmonalareal)",
        diagnose=("Systolisches Herzgeräusch: frühsystolisch, Decrescendo, Grad III/VI, mittelfrequent, rau "
                  "(Datensatz-Merkmale; Gesamtbeurteilung „Abnormal“)"),
        beschreibung=(
            "Phonokardiogramm eines Kindes über dem Pulmonalareal, Herzfrequenz ca. 87/min. Unmittelbar "
            "nach S1 setzt ein Geräusch ein, das rasch leiser wird und vor S2 weitgehend abgeklungen ist "
            "(frühsystolisch, Decrescendo); S2 ist danach wieder als scharfer Einzelton abgrenzbar. Im "
            "Spektrogramm liegt die Geräuschenergie vor allem unter 400 Hz und nimmt im Verlauf der "
            "Systole ab, die Diastole ist bis auf einzelne kurze, leise Transienten still."),
        lernhinweise=(
            "Frühsystolische Decrescendo-Geräusche entstehen, wenn ein Fluss nur zu Beginn der Systole "
            "relevant ist – z. B. bei kleinem muskulärem Ventrikelseptumdefekt, der sich in der Systole "
            "verschließt. Auch akzidentelle (harmlose) Geräusche bei Kindern sind meist früh- bis "
            "mesosystolisch, aber leise (Grad I–II) und nicht rau."),
        vielfalt=(
            "Einziges frühsystolisches Decrescendo-Geräusch im Archiv – typischer Fall: Geräusch direkt nach S1, "
            "vor S2 abgeklungen. Im Unterschied zu den übrigen Geräuschbeispielen mittelfrequent (laut "
            "Datensatz; Energie überwiegend unter 400 Hz); jüngeres, kleines Kind (112 cm, 16,3 kg), "
            "Pulmonalareal, ca. 87/min."),
    ),
]


# ---------------------------------------------------------------------------
def bandpass(x, fs, lo=25.0, hi=400.0):
    b, a = sps.butter(4, [lo / (fs / 2), hi / (fs / 2)], btype="band")
    return sps.filtfilt(b, a, x, padtype="even", padlen=min(len(x) - 1, int(fs)))


def render_pcg(x, fs, seg, t0, dauer, ort, pfad, fmax=800):
    """Zeitsignal mit Segmentierung (oben) und Spektrogramm (unten), gemeinsame Zeitachse 0..dauer s."""
    x = np.asarray(x, dtype=float)
    i0, i1 = int(round(t0 * fs)), int(round((t0 + dauer) * fs))
    y = bandpass(x, fs)[i0:i1]
    y = y / (np.percentile(np.abs(y), 99.9) * 1.05)
    t = np.arange(len(y)) / fs
    fig = plt.figure(figsize=(20.0, 9.6), dpi=100)
    gs = fig.add_gridspec(2, 1, height_ratios=[1.35, 1.0], hspace=0.12, left=0.055, right=0.985,
                          top=0.9, bottom=0.075)
    ax = fig.add_subplot(gs[0])
    ax2 = fig.add_subplot(gs[1], sharex=ax)
    for s, e, lab in seg:
        lab = int(lab)
        if lab in FARBEN and e > t0 and s < t0 + dauer:
            ax.axvspan(max(s, t0) - t0, min(e, t0 + dauer) - t0, color=FARBEN[lab][1], lw=0, zorder=0)
    ax.plot(t, y, color="#111111", lw=0.7, zorder=3)
    ax.set_ylim(-1.1, 1.1)
    ax.set_xlim(0, dauer)
    ax.set_ylabel("Amplitude (normiert)", fontsize=13)
    ax.tick_params(labelsize=12, labelbottom=False)
    ax.grid(axis="x", color="#b0b0b0", lw=0.6, zorder=1)
    ax.set_xticks(np.arange(0, dauer + 1e-9, 0.5))
    ax.legend(handles=[Patch(facecolor=c, edgecolor="#888888", label=n) for n, c in FARBEN.values()],
              loc="lower left", bbox_to_anchor=(0.0, 1.01), ncol=4, fontsize=13, frameon=False,
              handlelength=2.2)
    fig.text(0.985, 0.925, f"Phonokardiogramm · Auskultationsort: {ORTE.get(ort, ort)}", ha="right",
             va="bottom", fontsize=14, fontweight="bold", color="#222222")
    # Spektrogramm über einen um 0,1 s erweiterten Bereich, damit die Zeitachse lückenlos gefüllt ist
    rand = int(0.1 * fs)
    j0, j1 = max(0, i0 - rand), min(len(x), i1 + rand)
    b, a = sps.butter(2, 25 / (fs / 2), btype="highpass")
    xr = sps.filtfilt(b, a, x)[j0:j1]
    f, tt, S = sps.spectrogram(xr, fs=fs, nperseg=256, noverlap=232, window="hann", mode="psd")
    tt = tt + (j0 - i0) / fs
    S_db = 10 * np.log10(S + 1e-12)
    m = f <= fmax
    vmax = np.percentile(S_db[m][:, (tt >= 0) & (tt <= dauer)], 99.5)
    ax2.pcolormesh(tt, f[m], S_db[m], cmap="magma", vmin=vmax - 55, vmax=vmax, shading="nearest",
                   rasterized=True)
    ax2.set_ylabel("Frequenz (Hz)", fontsize=13)
    ax2.set_xlabel("Zeit (s)", fontsize=13)
    ax2.tick_params(labelsize=12)
    ax2.set_ylim(0, fmax)
    ax2.set_xlim(0, dauer)
    fig.savefig(pfad, dpi=100, facecolor="white")
    plt.close(fig)
    return pfad


def lade_aufnahme(pid: int, ort: str):
    td = kt.raw_dir(KEY) / "training_data"
    td.mkdir(exist_ok=True)
    stamm = f"{pid}_{ort}"
    for ext in (".hea", ".tsv", ".wav"):
        kt.download(BASE + "training_data/" + stamm + ext, td / (stamm + ext))
    fs, x = wavfile.read(td / (stamm + ".wav"))
    seg = np.loadtxt(td / (stamm + ".tsv"), ndmin=2)
    return stamm, fs, x, seg


def patient_text(r) -> str:
    """Der Datensatz nennt nur Altersgruppen (kein exaktes Alter)."""
    sex = {"Male": "männlich", "Female": "weiblich"}.get(str(r.Sex), "")
    if not sex:
        return "unbekannt"
    if str(r.Age) not in ALTER:
        return f"{sex}, Alter unbekannt"
    wort = ALTER[str(r.Age)][0 if sex == "männlich" else 1]
    return f"{sex}, {wort} (Altersgruppe laut Datensatz: „{r.Age}“)"


def merkmale(r) -> str:
    felder = ["Murmur", "Murmur locations", "Most audible location", "Systolic murmur timing",
              "Systolic murmur shape", "Systolic murmur grading", "Systolic murmur pitch",
              "Systolic murmur quality", "Diastolic murmur timing", "Outcome", "Campaign"]
    return "; ".join(f"{k}: {r[k]}" for k in felder if isinstance(r[k], str) and r[k] != "nan")


def vollstaendig_segmentiert(seg, a0: float, a1: float, tol: float = 1e-6) -> bool:
    """True, wenn [a0, a1] lückenlos von Segmenten mit Label 1–4 überdeckt wird."""
    t = a0
    for s, e, l in sorted(seg.tolist()):
        if int(l) in FARBEN and s <= t + tol < e:
            t = e
    return t >= a1 - tol


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur-render", action="store_true", help="nur Bilder erzeugen, kein Manifest")
    args = ap.parse_args()
    raw = kt.raw_dir(KEY)
    for f in ("training_data.csv", "LICENSE.txt"):
        kt.download(BASE + f, raw / f)
    df = pd.read_csv(raw / "training_data.csv").set_index("Patient ID")
    man = kt.Manifest(KEY)
    erzeugt = set()
    for e in AUSWAHL:
        r = df.loc[e["pid"]]
        stamm, fs, x, seg = lade_aufnahme(e["pid"], e["ort"])
        # Fenster muss lückenlos mit S1/Systole/S2/Diastole (Label 1–4) segmentiert sein
        assert vollstaendig_segmentiert(seg, e["t0"], e["t0"] + DAUER), stamm
        out = kt.staging_dir(KEY) / f"circor_{stamm}_{kt.slug(e['befund_kurz'])}.png"
        render_pcg(x, fs, seg, e["t0"], DAUER, e["ort"], out)
        erzeugt.add(str(out))
        print("gerendert:", out.name)
        if args.nur_render:
            continue
        s1 = [s for s, _, l in seg if int(l) == 1 and e["t0"] <= s < e["t0"] + DAUER]
        hf = 60.0 / float(np.mean(np.diff(s1)))
        man.add(
            quelle_key=KEY,
            staging_datei=str(out),
            fachgebiet=e["fachgebiet"],
            modalitaet=MODALITAET,
            modalitaet_kurz="Phonokardiogramm",
            koerperregion=f"Herz – Auskultation über dem {ORTE_TEXT[e['ort']]}",
            befund_kurz=e["befund_kurz"],
            titel=e["titel"],
            diagnose=e["diagnose"],
            beschreibung=e["beschreibung"],
            lernhinweise=e["lernhinweise"],
            patient=patient_text(r),
            label_original=f"{merkmale(r)}; Aufnahmeort der Datei: {e['ort']}",
            original_id=(f"Patient {e['pid']}, Aufnahme {stamm}.wav, Ausschnitt "
                         f"{e['t0']:.2f}–{e['t0'] + DAUER:.2f} s".replace(".", ",").replace(",wav", ".wav")),
            original_url=BASE + "training_data/" + stamm + ".wav",
            datensatz_url=DATENSATZ_URL,
            lizenz="ODC-BY 1.0",
            lizenz_url=kt.LIZENZ_URLS["ODC-BY 1.0"],
            urheber=URHEBER,
            namensnennung=NAMENSNENNUNG,
            zitation=ZITATION,
            bearbeitung=BEARBEITUNG,
            hinweise=(f"Geräuschmerkmale (Zeitpunkt, Form, Grad nach Levine, Tonhöhe, Klang) laut Expertenannotation "
                      "des Datensatzes; Segmentierung S1/Systole/S2/Diastole automatisch erzeugt und von Experten "
                      f"überprüft. Mittlere Herzfrequenz im Ausschnitt ca. {hf:.0f}/min (aus den S1-Abständen). "
                      "Der Datensatz enthält keine Diagnosen, nur Geräuschmerkmale und eine Gesamtbeurteilung "
                      "(Outcome normal/abnormal); laut Originalpublikation umfasst Grad III/VI auch potenziell "
                      "lautere Geräusche (keine Palpationsbefunde). Aufnahme mit Littmann-3200-Stethoskop "
                      "(DigiScope Collector, 4 kHz) bei Screening-Kampagnen in Paraíba, Brasilien (2014/2015); "
                      "Alter nur als Altersgruppe angegeben, Körpergröße "
                      + f"{r.Height:g} cm, Gewicht {r.Weight:g} kg.".replace(".", ",").rstrip(",") + "."),
            geprueft=GEPRUEFT,
            # VIELFALT 19.12.2026: Unterschiede zu den anderen Aufnahmen (Nachtrag-Spezifikation §1)
            **({"vielfalt": e["vielfalt"]} if e.get("vielfalt") else {}),
        )
    if not args.nur_render:
        for row in man.entries():
            if row["staging_datei"] not in erzeugt:
                man.remove(row["staging_datei"])
        for p in kt.staging_dir(KEY).glob("circor_*.png"):
            if str(p) not in erzeugt:
                p.unlink()
    print("fertig:", len(AUSWAHL), "Phonokardiogramme")


if __name__ == "__main__":
    main()
