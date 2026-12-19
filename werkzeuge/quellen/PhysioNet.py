"""PhysioNet (offene Datenbanken): kuratierte Biosignal-Seiten mit klarem Lernziel.

Quelle:   offizieller PhysioNet-Spiegel auf AWS S3 (physionet.org selbst ist in dieser Umgebung
          gesperrt): https://physionet-open.s3.amazonaws.com/<datenbank>/<version>/
          Nur frei zugängliche Datenbanken („Open Access“, keine Credentialed/Restricted-Projekte).
Lizenz:   je Datenbank aus der LICENSE.txt im Datenbankordner geprüft (Kopie in kt.raw_dir("PhysioNet")):
          - hmc-sleep-staging 1.1  -> „Creative Commons Attribution 4.0 International Public License“
          - psg-ipa 1.0.0          -> „Creative Commons Attribution 4.0 International Public License“
          - brugada-huca 2.0.0     -> „Creative Commons Attribution-ShareAlike 4.0 International Public License“
          Ältere Datenbanken ohne LICENSE.txt im S3-Ordner (z. B. ptbdb, afdb, edb, apnea-ecg, sleep-edfx,
          ctu-uhb-ctgdb) wurden bewusst NICHT verwendet, weil ihre Lizenz hier nicht am Original belegbar ist.

Ablauf:
1. Annotationen (Schlafstadien, Atmungsereignisse aller Scorer, Brugada-Metadaten) laden (wenige kB).
2. Je Seite nur das benötigte Zeitfenster der EDF-Datei per HTTP-Range-Request lesen
   (kt.HttpRangeFile + bs.Edf); die EDF-Dateien (100–250 MB je Nacht) werden nicht gespeichert.
   Brugada-EKGs (WFDB, je 29 kB) werden komplett geladen.
3. Darstellung:
   - Schlafstadien: 30-s-Epoche (AASM-Standardseite), 10 mm/s, EEG F4–M1/C4–M1/O2–M1, EOG E1–M2/E2–M2
     (10 µV/mm, Negativität nach oben), Kinn-EMG (5 µV/mm), EKG (0,2 mV/mm), 1-s- und 5-s-Linien.
   - Atmung: 120-s-Fenster (2,5 mm/s) mit EEG C4–M1, nasalem Atemfluss, Thorax- und Abdomengurt
     (relative Einheiten, auf die ruhige Atmung vor dem Ereignis skaliert) und SaO2 auf fester %-Skala.
   - Brugada: Standard-12-Kanal-Ausdruck (bs.render_12kanal, 25 mm/s, 10 mm/mV).
   Keine Annotation, keine Diagnose, keine ID im Bild (Quiz-tauglich).
4. Manifest-Einträge (Texte in AUSWAHL; Befund am gerenderten Bild visuell nachvollzogen).

Auswahl (feste Liste, reproduzierbar):
- Schlafstadien: je Stadium eine Epoche, die mitten in einer Folge von mindestens drei gleich bewerteten
  Epochen liegt, aus fünf verschiedenen Aufnahmen; Vorauswahl über Spektralmerkmale (Alpha-Anteil O2,
  Sigma-Anteil C4, Delta-Amplitude F4, EOG-Gegenphasigkeit, Kinn-EMG), dann visuelle Sichtung.
- Atmungsereignisse: nur Ereignisse, die mindestens 11 von 12 unabhängigen Scorern gleich bewertet haben.
- Brugada: EKGs mit basal_pattern = 2 („prominent type I basal pattern“) laut metadata.csv, Sichtung V1–V3.

Aufruf:  python3 -I PhysioNet.py [--nur-render] [--kandidaten-brugada]
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge")
import kt_common as kt
import kt_biosignale as bs

import argparse

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402

KEY = "PhysioNet"
S3 = "https://physionet-open.s3.amazonaws.com/"
GEPRUEFT = "Ja – Befund im gerenderten Signal visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
PHYSIONET_ZIT = ("Goldberger AL, Amaral LAN, Glass L, et al. PhysioBank, PhysioToolkit, and PhysioNet: components of "
                 "a new research resource for complex physiologic signals. Circulation 2000;101(23):e215-e220.")

DB = {
    "hmc": dict(
        pfad="hmc-sleep-staging/1.1/",
        lizenz="CC BY 4.0",
        datensatz_url="https://doi.org/10.13026/t79q-fr32",
        urheber=("Alvarez-Estevez D, Rijsman RM (Haaglanden Medisch Centrum, Den Haag, Niederlande); "
                 "veröffentlicht über PhysioNet"),
        namensnennung=("PSG: HMC Sleep Staging Database, Alvarez-Estevez & Rijsman, PhysioNet, CC BY 4.0, "
                       "bearbeitet (Ausschnitt aus Rohdaten gerendert)"),
        zitation=("Alvarez-Estevez D, Rijsman RM. Haaglanden Medisch Centrum sleep staging database (version 1.1). "
                  "PhysioNet 2022. doi:10.13026/t79q-fr32. – Alvarez-Estevez D, Rijsman RM. Inter-database validation "
                  "of a deep learning approach for automatic sleep scoring. PLoS ONE 2021;16(8):e0256111. "
                  "doi:10.1371/journal.pone.0256111. – " + PHYSIONET_ZIT),
        patient=("Erwachsene Person, Alter und Geschlecht je Aufnahme im Datensatz nicht angegeben (Kollektiv laut "
                 "Datensatz: 85 Männer/66 Frauen, Alter 53,9 ± 15,4 Jahre)"),
    ),
    "psgipa": dict(
        pfad="psg-ipa/1.0.0/",
        lizenz="CC BY 4.0",
        datensatz_url="https://doi.org/10.13026/2w4n-dk15",
        urheber=("Alvarez-Estevez D, Rijsman RM u. a. (Haaglanden Medisch Centrum, Den Haag, Niederlande; "
                 "Bewertung durch 12 Scorer); veröffentlicht über PhysioNet"),
        namensnennung=("PSG: PSG-IPA (Polysomnography Inter-scorer Agreement) Database, Alvarez-Estevez et al., "
                       "PhysioNet, CC BY 4.0, bearbeitet (Ausschnitt aus Rohdaten gerendert)"),
        zitation=("Alvarez-Estevez D, Rijsman RM. Polysomnography dataset for inter-scorer agreement analysis (PSG-IPA) "
                  "(version 1.0.0). PhysioNet 2022. doi:10.13026/2w4n-dk15. – Alvarez-Estevez D, Rijsman RM. Computer-"
                  "assisted analysis of polysomnographic recordings improves inter-scorer associated agreement and "
                  "scoring times. PLoS ONE 2022;17(9):e0275530. doi:10.1371/journal.pone.0275530. – " + PHYSIONET_ZIT),
        patient=("Erwachsene Person, Alter und Geschlecht je Aufnahme im Datensatz nicht angegeben (Teilkollektiv "
                 "Atmung laut Datensatz: 5 Personen, Median 59 Jahre, 60 % Männer)"),
    ),
    "brugada": dict(
        pfad="brugada-huca/2.0.0/",
        lizenz="CC BY-SA 4.0",
        datensatz_url="https://doi.org/10.13026/0m2w-dy83",
        urheber=("Costa Cortez N, Garcia Iglesias D u. a. (Hospital Universitario Central de Asturias, Oviedo, "
                 "Spanien); veröffentlicht über PhysioNet"),
        namensnennung=("EKG: Brugada-HUCA, Costa Cortez & Garcia Iglesias, PhysioNet, CC BY-SA 4.0, bearbeitet "
                       "(aus Rohdaten gerendert)"),
        zitation=("Costa Cortez N, Garcia Iglesias D. Brugada-HUCA: 12-Lead ECG Recordings for the Study of Brugada "
                  "Syndrome (version 2.0.0). PhysioNet. doi:10.13026/0m2w-dy83. – " + PHYSIONET_ZIT),
        patient="Alter und Geschlecht im Datensatz nicht angegeben",
    ),
}

# --------------------------------------------------------------------------- Auswahl
# typ "stadium": hmc-Aufnahme rec, Epochenbeginn t0 (s); typ "atmung": psg-ipa-Aufnahme rec, Fensterbeginn t0,
# ereignis = (Beginn, Dauer, Typ) laut Konsens; typ "brugada": patient_id.
AUSWAHL = [
    dict(typ="stadium", rec="SN011", t0=24750, stadium="W", befund_kurz="Schlafstadium-W-Wach"),
    dict(typ="stadium", rec="SN024", t0=24540, stadium="N1", befund_kurz="Schlafstadium-N1"),
    dict(typ="stadium", rec="SN037", t0=19650, stadium="N2", befund_kurz="Schlafstadium-N2"),
    dict(typ="stadium", rec="SN068", t0=4440, stadium="N3", befund_kurz="Schlafstadium-N3-Tiefschlaf"),
    dict(typ="stadium", rec="SN052", t0=14970, stadium="R", befund_kurz="Schlafstadium-REM"),
    dict(typ="atmung", rec="SN1", t0=8850, befund_kurz="Obstruktive-Apnoe"),
    dict(typ="atmung", rec="SN3", t0=7520, befund_kurz="Zentrale-Apnoe"),
    dict(typ="atmung", rec="SN3", t0=6680, befund_kurz="Obstruktive-Apnoe-Entsaettigung"),
    dict(typ="atmung", rec="SN3", t0=14057, befund_kurz="Gemischte-Apnoe"),
    dict(typ="brugada", rec="841212", t0=0, befund_kurz="Brugada-Muster-Typ-1"),
    dict(typ="brugada", rec="3016396", t0=0, befund_kurz="Brugada-Muster-Typ-1"),
]


def dez(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def hms(s: float) -> str:
    s = int(round(s))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def scoring(url: str, dest) -> list[tuple[float, float, str]]:
    """Annotationsdatei (CSV-Text: Datum, Zeit, Beginn s, Dauer s, Annotation, Kanal) -> [(Beginn, Dauer, Text)]."""
    p = kt.download(url, dest)
    ev = []
    for zeile in p.read_text(encoding="latin-1").splitlines()[1:]:
        t = [x.strip() for x in zeile.split(",")]
        if len(t) >= 5:
            ev.append((float(t[2]), float(t[3]), t[4]))
    return ev


# --------------------------------------------------------------------------- Darstellung
PX_PRO_MM = 6.0
LINKS, RECHTS, PLOT_MM = 34.0, 6.0, 300.0     # 340 mm x 6 px/mm = 2040 px


def render_seite(zeilen: list[dict], dauer_s: float, pfad, fein_s: float, grob_s: float,
                 fusszeile: str, titel: str | None = None):
    """Mehrkanalseite: zeilen = [dict(name, y, fs, gain (Einheit/mm), neg_oben, hoehe_mm, unter (Text),
    skala=None | (lo, hi, ticks) für feste Skala, z. B. SaO2 in %)]."""
    speed = PLOT_MM / dauer_s
    oben = 12.0 if titel else 6.0
    basen, y = [], oben
    for z in zeilen:
        y += z["hoehe_mm"] / 2
        basen.append(y)
        y += z["hoehe_mm"] / 2
    unten = y + 2.0
    breite, hoehe = LINKS + PLOT_MM + RECHTS, unten + 16.0
    fig = plt.figure(figsize=(breite / 25.4, hoehe / 25.4), dpi=PX_PRO_MM * 25.4)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, breite)
    ax.set_ylim(hoehe, 0)
    ax.axis("off")
    fig.patch.set_facecolor("white")
    fein, grob = [], []
    k = 0
    while k * fein_s <= dauer_s + 1e-9:
        x = LINKS + k * fein_s * speed
        (grob if abs((k * fein_s / grob_s) - round(k * fein_s / grob_s)) < 1e-9 else fein).append([(x, oben), (x, unten)])
        k += 1
    ax.add_collection(LineCollection(fein, colors="#ececec", linewidths=0.4, zorder=1))
    ax.add_collection(LineCollection(grob, colors="#bdbdbd", linewidths=0.8, zorder=2))
    t = 0.0
    while t <= dauer_s + 1e-9:
        ax.text(LINKS + t * speed, unten + 4.0, ("0 s" if t == 0 else f"{t:g}"), fontsize=8, ha="center",
                va="center", color="#333333", family="DejaVu Sans")
        t += grob_s
    for z, basis in zip(zeilen, basen):
        yv = np.asarray(z["y"], dtype=float)
        tt = np.arange(len(yv)) / z["fs"]
        m = tt <= dauer_s + 1e-9
        if z.get("skala"):
            lo, hi, ticks = z["skala"]
            h = z["hoehe_mm"] * 0.8
            yy = basis + h / 2 - (np.clip(yv, lo, hi) - lo) / (hi - lo) * h
            for tk in ticks:
                yt = basis + h / 2 - (tk - lo) / (hi - lo) * h
                ax.plot([LINKS, LINKS + PLOT_MM], [yt, yt], color="#d9d9d9", lw=0.5, ls=(0, (2, 2)), zorder=2)
                ax.text(LINKS - 1.0, yt, f"{tk:g}", fontsize=6.5, ha="right", va="center", color="#555555",
                        family="DejaVu Sans")
        else:
            vz = 1.0 if z.get("neg_oben") else -1.0
            grenze = z["hoehe_mm"] * 0.75
            yy = basis + np.clip(vz * yv / z["gain"], -grenze, grenze)
        ax.plot(LINKS + tt[m] * speed, yy[m], color="#111111", lw=0.55, zorder=6, solid_joinstyle="round")
        tx = 2.0
        ax.text(tx, basis - (1.6 if z.get("unter") else 0), z["name"], fontsize=8.5, fontweight="bold",
                ha="left", va="center", color="#111111", family="DejaVu Sans")
        if z.get("unter"):
            ax.text(tx, basis + 2.4, z["unter"], fontsize=6.5, ha="left", va="center", color="#555555",
                    family="DejaVu Sans")
    if titel:
        ax.text(LINKS, 6.0, titel, fontsize=9.5, fontweight="bold", va="center", family="DejaVu Sans")
    ax.text(LINKS, hoehe - 5.0, fusszeile, fontsize=7.5, va="center", color="#333333", family="DejaVu Sans")
    pfad = kt.Path(pfad) if hasattr(kt, "Path") else pfad
    fig.savefig(pfad, dpi=fig.dpi, facecolor="white")
    plt.close(fig)
    return pfad


def lese(edf, kanaele, t0, dauer, rand=5.0):
    a = max(0.0, t0 - rand)
    b = min(edf.dauer_s, t0 + dauer + rand)
    roh = edf.lese(kanaele, a, b - a)
    return roh, t0 - a


def stadium_seite(e, raw, out):
    base = S3 + DB["hmc"]["pfad"] + "recordings/"
    url = base + f"{e['rec']}.edf"
    edf = bs.Edf(kt.HttpRangeFile(url, block_size=1 << 18))
    kan = ["EEG F4-M1", "EEG C4-M1", "EEG O2-M1", "EOG E1-M2", "EOG E2-M2", "EMG chin", "ECG"]
    assert all(edf.fs[edf.index(k)] == 256.0 for k in kan)
    roh, off = lese(edf, kan, e["t0"], 30.0)
    fs, i0, n = 256.0, int(round(off * 256)), 30 * 256
    def f(k, hp, lp):
        return bs.filter_phasenneutral(roh[k], fs, hp=hp, lp=lp, notch=50.0)[i0:i0 + n]
    zeilen = [
        dict(name="F4–M1", y=f("EEG F4-M1", 0.3, 35), fs=fs, gain=10, neg_oben=True, hoehe_mm=20, unter="10 µV/mm"),
        dict(name="C4–M1", y=f("EEG C4-M1", 0.3, 35), fs=fs, gain=10, neg_oben=True, hoehe_mm=20, unter="10 µV/mm"),
        dict(name="O2–M1", y=f("EEG O2-M1", 0.3, 35), fs=fs, gain=10, neg_oben=True, hoehe_mm=20, unter="10 µV/mm"),
        dict(name="E1–M2", y=f("EOG E1-M2", 0.3, 35), fs=fs, gain=10, neg_oben=True, hoehe_mm=20, unter="EOG 10 µV/mm"),
        dict(name="E2–M2", y=f("EOG E2-M2", 0.3, 35), fs=fs, gain=10, neg_oben=True, hoehe_mm=20, unter="EOG 10 µV/mm"),
        dict(name="Kinn-EMG", y=f("EMG chin", 10, 100), fs=fs, gain=5, neg_oben=True, hoehe_mm=14, unter="5 µV/mm"),
        dict(name="EKG", y=f("ECG", 0.5, 40) / 1000.0, fs=fs, gain=0.2, neg_oben=False, hoehe_mm=18, unter="0,2 mV/mm"),
    ]
    fuss = ("30-s-Epoche · 10 mm/s · EEG/EOG 0,3–35 Hz, EMG 10–100 Hz, EKG 0,5–40 Hz, Notch 50 Hz · "
            "Linien: 1 s (fein), 5 s (kräftig) · Negativität nach oben (EEG/EOG)")
    render_seite(zeilen, 30.0, out, 1.0, 5.0, fuss, titel="Polysomnographie · 30-s-Epoche")
    return url, edf.dauer_s


def atmung_seite(e, raw, out, dauer=120.0):
    url = S3 + DB["psgipa"]["pfad"] + f"Resp_events/PSG/{e['rec']}_Respiration.edf"
    edf = bs.Edf(kt.HttpRangeFile(url, block_size=1 << 18))
    ek = e.get("eeg", "EEG C4-M1")          # SN5: zentrale Ableitung als Cz-M1 aufgezeichnet
    roh, off = lese(edf, [ek, "Resp nasal", "Resp chest", "Resp abdomen", "SaO2"], e["t0"], dauer)
    def schnitt(k, fs, y):
        i0 = int(round(off * fs))
        return y[i0:i0 + int(round(dauer * fs))]
    eeg = schnitt(ek, 256, bs.filter_phasenneutral(roh[ek], 256, hp=0.3, lp=35, notch=50))
    nas = schnitt("Resp nasal", 256, bs.filter_phasenneutral(roh["Resp nasal"], 256, hp=0.05, lp=3, notch=None))
    thx = schnitt("Resp chest", 32, bs.filter_phasenneutral(roh["Resp chest"], 32, hp=0.05, lp=3, notch=None))
    abd = schnitt("Resp abdomen", 32, bs.filter_phasenneutral(roh["Resp abdomen"], 32, hp=0.05, lp=3, notch=None))
    sao2 = schnitt("SaO2", 4, roh["SaO2"])
    def rel(y, fs):
        # Skalierung: Spannweite (2.–98. Perzentil) des ganzen Fensters = 16 mm (Kurven bleiben in ihrer Zeile)
        g = (np.percentile(y, 98) - np.percentile(y, 2)) / 16.0
        return y, max(g, 1e-9)
    zeilen = [dict(name=ek.replace("EEG ", "").replace("-", "–"), y=eeg, fs=256, gain=20, neg_oben=True, hoehe_mm=20, unter="EEG 20 µV/mm")]
    for name, y, fs in [("Atemfluss nasal", nas, 256), ("Thorax", thx, 32), ("Abdomen", abd, 32)]:
        y, g = rel(y, fs)
        zeilen.append(dict(name=name, y=y, fs=fs, gain=g, neg_oben=False, hoehe_mm=26, unter="relative Einheiten"))
    zeilen.append(dict(name="SaO2", y=sao2, fs=4, hoehe_mm=34, unter="%", skala=(80, 100, [80, 85, 90, 95, 100])))
    fuss = ("120-s-Fenster · 2,5 mm/s · Linien: 5 s (fein), 30 s (kräftig) · Atemkanäle relativ (je Kanal auf die "
            "Spannweite im Fenster skaliert) · EEG 0,3–35 Hz, Atmung 0,05–3 Hz")
    render_seite(zeilen, dauer, out, 5.0, 30.0, fuss, titel="Polysomnographie · Atmung und Sauerstoffsättigung")
    return url, edf.dauer_s


def brugada_lade(pid: str, raw):
    import wfdb
    d = raw / "brugada"
    for ext in ("hea", "dat"):
        kt.download(S3 + DB["brugada"]["pfad"] + f"files/{pid}/{pid}.{ext}", d / f"{pid}.{ext}")
    r = wfdb.rdrecord(str(d / pid))
    assert r.fs == 100 and r.sig_len == 1200, (pid, r.fs, r.sig_len)
    return r


def brugada_seite(pid: str, raw, out):
    r = brugada_lade(pid, raw)
    sig = bs.filter_ekg(r.p_signal, r.fs, hp=0.5, lp=None, notch=50.0)
    namen = [n.upper().replace("AVR", "aVR").replace("AVL", "aVL").replace("AVF", "aVF") for n in r.sig_name]
    bs.render_12kanal(sig, r.fs, namen, out, rhythmus="II", dauer_s=10.0)
    return S3 + DB["brugada"]["pfad"] + f"files/{pid}/{pid}.dat", r.sig_len / r.fs


def brugada_kandidaten(raw):
    from PIL import Image
    meta = pd.read_csv(kt.download(S3 + DB["brugada"]["pfad"] + "metadata.csv", raw / "brugada" / "metadata.csv"),
                       dtype={"patient_id": str})
    kd = kt.staging_dir(KEY) / "_intern" / "kand_brugada"
    kd.mkdir(parents=True, exist_ok=True)
    tiles = []
    for pid in meta[meta.basal_pattern == 2].patient_id:
        p = kd / f"{pid}.png"
        brugada_seite(pid, raw, p)
        im = Image.open(p)
        x0 = int((13 + 2 * 62.5) * bs.PX_PRO_MM) - 4           # dritte Spalte (V1–V3)
        tiles.append(im.crop((x0, 0, x0 + int(62.5 * bs.PX_PRO_MM) + 8, int(125 * bs.PX_PRO_MM))))
    w, h = tiles[0].size
    bogen = Image.new("RGB", (w * 4, h * 2), "white")
    for i, t in enumerate(tiles):
        bogen.paste(t.convert("RGB"), ((i % 4) * w, (i // 4) * h))
    bogen.save(kd.parent / "bogen_brugada_V1-V3.jpg", quality=88)
    print("Kandidaten:", list(meta[meta.basal_pattern == 2].patient_id))


# --------------------------------------------------------------------------- VIELFALT 19.12.2026
# Feste Auswahl (4 weitere Seiten), nur Datenbanken mit LICENSE.txt im S3-Ordner (Kopie in kt.raw_dir("PhysioNet")):
#   - siena-scalp-eeg 1.0.0 -> „Creative Commons Attribution 4.0 International Public License“
#   - ludb 1.0.1            -> „ODC Attribution License (ODC-By)“
#   - psg-ipa 1.0.0 (Hypopnoe, wie oben)
# Siena: Anfallsbeginne aller Patienten mit temporalem Fokus per Range-Request gelesen und nach Theta/Delta-Zunahme,
#   Seitenbetonung und Muskelanteil bewertet; Sichtung von 8 Kandidatenseiten (staging/PhysioNet/_intern/siena_1912/),
#   gewählt PN00-1 (rechts temporal) und PN13-1 (links temporal); verworfen u. a. PN12, PN06, PN09, PN17 (Artefakte,
#   keine Seitenbetonung). Hypopnoe: Ereignis mit Übereinstimmung 12/12 Scorer. LUDB: normales EKG (Sinusrhythmus,
#   Normaltyp, keine weiteren Diagnosen laut ludb.csv; unter 15 solchen EKGs das mit den größten P- und
#   T-Amplituden in II) mit manuell annotierten Wellengrenzen; wegen kleiner Amplituden 20 mm/mV.
# Aufruf nur für diesen Abschnitt: python3 -I PhysioNet.py --nur-1912
DB["siena"] = dict(
    pfad="siena-scalp-eeg/1.0.0/",
    lizenz="CC BY 4.0",
    datensatz_url="https://doi.org/10.13026/5d4a-j060",
    urheber=("Detti P, Vatti G, Zabalo Manrique de Lara G (Universität Siena, Neurologie und klinische "
             "Neurophysiologie); veröffentlicht über PhysioNet"),
    namensnennung=("EEG: Siena Scalp EEG Database, Detti et al., PhysioNet, CC BY 4.0, bearbeitet (Ausschnitt aus "
                   "Rohdaten gerendert)"),
    zitation=("Detti P. Siena Scalp EEG Database (version 1.0.0). PhysioNet 2020. doi:10.13026/5d4a-j060. – Detti P, "
              "Vatti G, Zabalo Manrique de Lara G. EEG Synchronization Analysis for Seizure Prediction: A Study on Data "
              "of Noninvasive Recordings. Processes 2020;8(7):846. doi:10.3390/pr8070846. – " + PHYSIONET_ZIT),
    patient=None,
)
DB["ludb"] = dict(
    pfad="ludb/1.0.1/",
    lizenz="ODC-BY 1.0",
    datensatz_url="https://doi.org/10.13026/eegm-h675",
    urheber=("Kalyakulina AI, Yusipov II, Moskalenko VA, Nikolskiy AV, Kozlov AA, Zolotykh NY, Ivanchenko MV "
             "(Lobatschewski-Universität Nischni Nowgorod); veröffentlicht über PhysioNet"),
    namensnennung=("EKG: Lobachevsky University Electrocardiography Database (LUDB), Kalyakulina et al., PhysioNet, "
                   "ODC-BY 1.0, bearbeitet (gerendert, Wellengrenzen farbig markiert)"),
    zitation=("Kalyakulina A, Yusipov I, Moskalenko V, Nikolskiy A, Kozlov A, Zolotykh N, Ivanchenko M. Lobachevsky "
              "University Electrocardiography Database (version 1.0.1). PhysioNet 2021. doi:10.13026/eegm-h675. – "
              "Kalyakulina AI et al. LUDB: A New Open-Access Validation Tool for Electrocardiogram Delineation "
              "Algorithms. IEEE Access 2020;8:186181–186190. doi:10.1109/ACCESS.2020.3029211. – " + PHYSIONET_ZIT),
    patient=None,
)
AUSWAHL_1912 = [
    dict(typ="siena", rec="PN00-1", t0=1173, uv=15, befund_kurz="Fokaler-Anfall-temporal-rechts"),
    dict(typ="siena", rec="PN13-1", t0=7088, uv=10, befund_kurz="Fokaler-Anfall-temporal-links"),
    dict(typ="atmung", rec="SN1", t0=3215, befund_kurz="Hypopnoe"),
    dict(typ="ludb", rec="162", t0=1, befund_kurz="EKG-Wellen-P-QRS-T-markiert"),
]
SIENA_ALT = {"T7": "T3", "P7": "T5", "T8": "T4", "P8": "T6"}   # Siena-Dateien: alte 10-20-Bezeichnungen


def siena_anfall(rec: str, raw) -> dict:
    """Anfall der Datei laut Seizures-list-PNxx.txt (Uhrzeiten) und subject_info.csv; Beginn in s ab Dateibeginn."""
    import re
    pid = rec.split("-")[0]
    txt = kt.download(S3 + DB["siena"]["pfad"] + f"{pid}/Seizures-list-{pid}.txt", raw / "siena" / f"Seizures-list-{pid}.txt")
    info = kt.download(S3 + DB["siena"]["pfad"] + "subject_info.csv", raw / "siena" / "subject_info.csv")
    zeilen = [z.split(",") for z in info.read_text(encoding="latin-1").splitlines()[1:] if z.strip()]
    pat = {z[0].strip(): [x.strip() for x in z] for z in zeilen}[pid]
    f, st, out = None, None, []
    for z in txt.read_text(encoding="latin-1").splitlines():
        if m := re.search(r"File name:\s*(\S+)", z): f = m.group(1)
        if m := re.search(r"Seizure start time:\s*([\d.:]+)", z): st = m.group(1)
        if m := re.search(r"Seizure end time:\s*([\d.:]+)", z): out.append((f, st, m.group(1)))
    treffer = [x for x in out if x[0] == f"{rec}.edf"]
    assert len(treffer) == 1, (rec, out)
    return dict(datei=treffer[0][0], beginn_uhr=treffer[0][1], ende_uhr=treffer[0][2], pat=pat)


def siena_seite(e, raw, out, vorlauf=3.0):
    def sek(t):
        h, m, s = [int(x) for x in t.replace(":", ".").split(".")]
        return h * 3600 + m * 60 + s
    pid = e["rec"].split("-")[0]
    url = S3 + DB["siena"]["pfad"] + f"{pid}/{e['rec']}.edf"
    hf = kt.HttpRangeFile(url, block_size=1 << 18)
    edf = bs.Edf(hf)
    hf.seek(176)
    start_uhr = hf.read(8).decode("latin-1").strip()
    a = siena_anfall(e["rec"], raw)
    beginn = (sek(a["beginn_uhr"]) - sek(start_uhr)) % 86400
    ende = (sek(a["ende_uhr"]) - sek(start_uhr)) % 86400
    assert beginn <= e["t0"] and e["t0"] + 10 <= ende, (e["rec"], beginn, ende)   # Seite liegt im annotierten Anfall
    kan = sorted({"EEG " + SIENA_ALT.get(x, x) for g in bs.DOPPELBANANE for k in g for x in k.split("-")})
    assert {edf.fs[edf.index(k)] for k in kan} == {512.0}
    roh = edf.lese(kan, e["t0"] - vorlauf, 10.0 + 2 * vorlauf)
    i0, n = int(vorlauf * 512), 10 * 512
    gruppen = []
    for g in bs.DOPPELBANANE:
        gg = []
        for k in g:
            p1, p2 = ["EEG " + SIENA_ALT.get(x, x) for x in k.split("-")]
            y = bs.filter_phasenneutral(roh[p1] - roh[p2], 512.0, hp=0.5, lp=70.0, notch=50.0)[i0:i0 + n]
            assert len(y) == n and np.isfinite(y).all(), k
            gg.append((bs.ableitungsname(k), y))
        gruppen.append(gg)
    fuss = f"30 mm/s · {dez(e['uv'])} µV/mm · Hochpass 0,5 Hz · Tiefpass 70 Hz · Notch 50 Hz"
    bs.render_eeg(gruppen, 512.0, out, dauer_s=10.0, uv_pro_mm=e["uv"], titel="EEG · bipolare Längsreihe (Doppelbanane)",
                  fusszeile=fuss)
    from scipy.signal import welch
    for g in gruppen:   # Kontrollausgabe: Spannweite (2.–98. Perzentil) und Spektralgipfel 1–30 Hz
        print("   " + "  ".join(f"{nm}:{np.percentile(y, 98) - np.percentile(y, 2):.0f}µV/"
                                f"{welch(y, fs=512, nperseg=1024)[0][2:61][np.argmax(welch(y, fs=512, nperseg=1024)[1][2:61])]:.1f}Hz"
                                for nm, y in g))
    e["_anfall"] = dict(a, beginn_s=beginn, ende_s=ende, start_uhr=start_uhr)
    return url, edf.dauer_s


LUDB_FARBEN = {"p": ("P-Welle", "#4c8fdb"), "N": ("QRS-Komplex", "#e8743b"), "t": ("T-Welle", "#4fa86a")}


def ludb_wellen(pfad, ableitung: str) -> list[tuple[int, int, int, str]]:
    """Manuell annotierte Wellen einer Ableitung: [(Beginn, Gipfel, Ende, 'p'|'N'|'t')] in Samples."""
    import wfdb
    ann = wfdb.rdann(str(pfad), ableitung)
    s, sy = list(ann.sample), list(ann.symbol)
    out = []
    for i in range(1, len(sy) - 1):
        if sy[i] in LUDB_FARBEN and sy[i - 1] == "(" and sy[i + 1] == ")":
            out.append((s[i - 1], s[i], s[i + 1], sy[i]))
    return out


def ludb_seite(e, raw, out, dauer=5.0, speed=50.0, gain=20.0):
    """Markierte Lehrseite: Ableitungen II und V5 (50 mm/s, 20 mm/mV) mit farbig hinterlegten P-, QRS- und
    T-Abschnitten laut manueller Annotation; für einen Schlag zusätzlich PQ-, QRS- und QT-Klammern."""
    import wfdb
    from matplotlib.patches import Rectangle
    d = raw / "ludb"
    for ext in ("hea", "dat", "ii", "v5"):
        kt.download(S3 + DB["ludb"]["pfad"] + f"data/{e['rec']}.{ext}", d / f"{e['rec']}.{ext}")
    r = wfdb.rdrecord(str(d / e["rec"]))
    fs = float(r.fs)
    sig = bs.filter_ekg(r.p_signal, fs, hp=0.5, lp=150.0, notch=50.0)
    a0, n = int(round(e["t0"] * fs)), int(round(dauer * fs))
    x0, breite = 13.0, 13.0 + dauer * speed + 2.0
    basen, hoehe = [38.0, 104.0], 150.0
    p = bs.EkgPapier(breite, hoehe)
    wellen = {}
    for basis, abl in zip(basen, ("ii", "v5")):
        y = sig[a0:a0 + n, [s.lower() for s in r.sig_name].index(abl)]
        ws = [w for w in ludb_wellen(d / e["rec"], abl) if w[0] >= a0 and w[2] < a0 + n]
        wellen[abl] = ws
        for on, _, off, typ in ws:
            p.ax.add_patch(Rectangle((x0 + (on - a0) / fs * speed, basis - 24.0), (off - on) / fs * speed, 34.0,
                                     facecolor=LUDB_FARBEN[typ][1], alpha=0.28, edgecolor="none", zorder=3))
        p.eichzacke(2.0, basis, gain=gain, speed=speed)
        p.kurve(x0, basis, y, fs, gain=gain, speed=speed)
        p.text(2.0, basis - 25.5, abl.upper())
    # Klammern für den ersten vollständigen Schlag in II (P, QRS und T vorhanden)
    ws = wellen["ii"]
    for i in range(len(ws) - 2):
        (p_on, _, p_off, t1), (q_on, _, q_off, t2), (t_on, _, t_off, t3) = ws[i:i + 3]
        if (t1, t2, t3) == ("p", "N", "t"):
            break
    else:
        raise RuntimeError("kein vollständiger Schlag in II")
    xs = lambda s: x0 + (s - a0) / fs * speed
    y_k = basen[0] + 14.0
    for (s1, s2, name), dy in zip([(p_on, q_on, "PQ"), (q_on, q_off, "QRS"), (q_on, t_off, "QT")], (0.0, 4.5, 9.0)):
        yk = y_k + dy
        p.ax.plot([xs(s1), xs(s1), xs(s2), xs(s2)], [yk - 1.2, yk, yk, yk - 1.2], color="#1f3a93", lw=0.9, zorder=8)
        p.text(xs(s2) + 1.0, yk + 0.2, name, size=7.5, gewicht="bold", farbe="#1f3a93", va="center")
    for (s1, s2, name) in [(p_on, p_off, "P"), (q_on, q_off, "QRS"), (t_on, t_off, "T")]:
        p.text((xs(s1) + xs(s2)) / 2, basen[0] - 26.5, name, size=8, gewicht="bold", farbe="#333333", ha="center")
    # Legende und Fußzeile
    lx = x0
    for typ in ("p", "N", "t"):
        name, farbe = LUDB_FARBEN[typ]
        p.ax.add_patch(Rectangle((lx, hoehe - 14.0), 5.0, 3.5, facecolor=farbe, alpha=0.45, edgecolor="none", zorder=7))
        p.text(lx + 6.5, hoehe - 12.2, name, size=8, gewicht="normal", va="center")
        lx += 38.0
    p.text(x0, hoehe - 5.0, "50 mm/s   20 mm/mV   Wellengrenzen: manuelle Annotation", size=8, gewicht="normal",
           farbe="#333333")
    p.speichern(out)
    beat = dict(PQ=(q_on - p_on) / fs * 1000, QRS=(q_off - q_on) / fs * 1000, QT=(t_off - q_on) / fs * 1000)
    e["_ludb"] = dict(wellen=wellen, beat=beat, fs=fs, a0=a0)
    print("   Klammer-Schlag (ms):", {k: round(v) for k, v in beat.items()})
    return S3 + DB["ludb"]["pfad"] + f"data/{e['rec']}.dat", r.sig_len / fs

TEXTE_1912 = {
    ("PN00-1", 1173): dict(
        titel="EEG: fokaler Anfall mit rhythmischer Theta-Aktivität rechts frontotemporal",
        diagnose=("Fokaler Anfall mit Bewusstseinsstörung (IAS) bei Temporallappenepilepsie rechts (laut Datensatz); "
                  "iktales EEG-Muster 30–40 s nach annotiertem Anfallsbeginn"),
        beschreibung=(
            "Bipolare Längsreihe, 30 mm/s, 15 µV/mm, Negativität nach oben. In der rechten temporalen Kette (Fp2–F8, "
            "F8–T8) durchgehend rhythmische, teils scharf konfigurierte Theta-Aktivität um 5–6 Hz mit eingestreuten "
            "langsameren Wellen um 3–4 Hz und Amplituden bis ca. 170 µV; die Wellen verlaufen in Fp2–F8 und F8–T8 "
            "weitgehend gegenphasig (Phasenumkehr an F8, Maximum rechts anterior-temporal). Weiter posterior (T8–P8, "
            "P8–O2) und rechts parasagittal kleinere, unregelmäßige Theta-Delta-Aktivität. Links temporal nur "
            "unregelmäßige langsamere Aktivität ohne vergleichbaren Rhythmus, in F7–T7 und T7–P7 von feinen "
            "Muskelartefakten überlagert."),
        lernhinweise=(
            "Typisches Anfallsmuster einer Temporallappenepilepsie im Oberflächen-EEG: neu auftretende, rhythmische "
            "Theta- (seltener Delta-) Aktivität über der betroffenen Schläfenregion, die sich in Frequenz und "
            "Ausbreitung entwickelt. In der Längsreihe zeigt die Phasenumkehr zwischen zwei benachbarten Kanälen die "
            "Elektrode mit dem Maximum (hier F8). Klinisch passen Aura, Innehalten, orale Automatismen und "
            "Bewusstseinsstörung."),
        vielfalt=(
            "Einer von zwei fokalen Anfällen Erwachsener im Archiv (anders als die Kinder- und Jugendlichen-EEGs aus "
            "CHB-MIT): Mann, 55 Jahre, rechts temporaler Ursprung mit Theta-Rhythmus um 5–6 Hz und Maximum an F8; das "
            "zweite Beispiel (Patientin PN13, 34 Jahre) zeigt eine langsamere, links temporale Delta-Theta-Aktivität."),
    ),
    ("PN13-1", 7088): dict(
        titel="EEG: fokaler Anfall mit rhythmischer Delta-Theta-Aktivität links temporal",
        diagnose=("Fokaler Anfall mit Bewusstseinsstörung (IAS) bei Temporallappenepilepsie links (laut Datensatz); "
                  "iktales EEG-Muster 26–36 s nach annotiertem Anfallsbeginn"),
        beschreibung=(
            "Bipolare Längsreihe, 30 mm/s, 10 µV/mm, Negativität nach oben. In der linken temporalen Kette "
            "durchgehend hochamplitudige, sehr regelmäßige rhythmische Delta-Theta-Aktivität um 3 Hz (bis ca. 155 µV), "
            "am ausgeprägtesten in F7–T7 und T7–P7, die gegenphasig verlaufen (Phasenumkehr an T7, Maximum links "
            "mittel-temporal); in F7–T7 zusätzlich feine Muskelartefakte. Die rhythmische Aktivität greift "
            "abgeschwächt auf die linke parasagittale Kette über (v. a. P3–O1), rechts temporal nur niedrigamplitudige, "
            "unregelmäßige Aktivität. Bei ca. 2,2 s kurze frontopolare Auslenkung in mehreren Kanälen (am ehesten "
            "Lidschlag- bzw. Bewegungsartefakt)."),
        lernhinweise=(
            "Auch rhythmische Delta-Aktivität kann ein Anfallsmuster sein, wenn sie neu auftritt, sich entwickelt und "
            "lateralisiert ist; bei Temporallappenanfällen liegt das Maximum meist anterior- bis mittel-temporal "
            "(F7/T7 bzw. F8/T8). Artefakte überlagern iktale Abschnitte häufig – Seitendifferenz und Phasenumkehr "
            "helfen bei der Lokalisation."),
        vielfalt=(
            "Zweiter fokaler Anfall Erwachsener im Archiv: Frau, 34 Jahre, links statt rechts temporal, langsamere und "
            "regelmäßigere Delta-Theta-Aktivität um 3 Hz mit Maximum an T7 – im Unterschied zum 5–6-Hz-Theta-Rhythmus "
            "mit Maximum an F8 beim 55-jährigen Patienten (PN00)."),
        geprueft="Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen",
    ),
    ("SN1", 3215): dict(
        titel="Polysomnographie: Hypopnoe mit Sauerstoffentsättigung",
        diagnose="Hypopnoe (übereinstimmend von 12 der 12 Scorer bewertet) mit Entsättigung um ca. 3 %",
        beschreibung=(
            "120-s-Fenster (2,5 mm/s) mit EEG C4–M1, nasalem Atemfluss, Thorax- und Abdomengurt (relative Einheiten) "
            "und SaO2. Zwischen ca. 37 und 50 s ist der nasale Atemfluss deutlich abgeflacht (nur noch kleine "
            "Auslenkungen), während Thorax- und Abdomengurt mit kleinerer Amplitude weiter atmen – die Atmung ist "
            "vermindert, nicht aufgehoben. Ab ca. 51 s folgen mehrere tiefe Erholungsatemzüge mit großen Fluss- und "
            "Gurtausschlägen. Die SaO2 fällt verzögert von ca. 93 % auf ein Minimum von ca. 90 % (um 70–75 s) und "
            "erholt sich bis zum Fensterende wieder auf ca. 93 %."),
        lernhinweise=(
            "Hypopnoe (AASM): Abnahme des Atemflusses um mindestens 30 % für mindestens 10 s mit Entsättigung um "
            "mindestens 3 % oder Arousal; bei der Apnoe fällt der Fluss um mindestens 90 %. Hypopnoen zählen wie "
            "Apnoen zum Apnoe-Hypopnoe-Index (AHI); die Entsättigung folgt dem Ereignis typischerweise verzögert."),
        vielfalt=(
            "Einziges Hypopnoe-Beispiel im Archiv und Gegenstück zu den Apnoe-Seiten derselben Datenbank: Atemfluss "
            "nur vermindert statt aufgehoben, Gurte atmen mit kleinerer Amplitude weiter, geringe Entsättigung (ca. 3 %). "
            "Gleiche Aufnahme (SN1) wie eine der obstruktiven Apnoen, aber andere Nachtzeit."),
    ),
    ("162", 1): dict(
        titel="EKG-Grundlagen: P-Welle, QRS-Komplex und T-Welle (markiert)",
        diagnose=("Normales EKG (Sinusrhythmus, Normaltyp laut Datensatz) – Lehrbild zu EKG-Wellen und -Intervallen "
                  "mit markierten Wellengrenzen"),
        beschreibung=(
            "Ausschnitt (5 s) der Ableitungen II und V5 eines normalen Ruhe-EKGs, 50 mm/s und 20 mm/mV (ein kleines "
            "Kästchen = 20 ms bzw. 0,05 mV; Eichzacke 1 mV = 20 mm). P-Wellen (blau), QRS-Komplexe (orange) und "
            "T-Wellen (grün) sind zwischen den von Fachleuten annotierten Beginn- und Endpunkten farbig hinterlegt; "
            "jedem QRS-Komplex geht eine kleine positive P-Welle voraus (Sinusrhythmus, ca. 71/min). Am zweiten Schlag "
            "in II sind P, QRS und T beschriftet und PQ-Intervall (ca. 190 ms), QRS-Dauer (ca. 100 ms) und "
            "QT-Intervall (ca. 340 ms) als Klammern eingezeichnet. In V5 hohe R-Zacken mit kleiner S-Zacke und "
            "positiver T-Welle; die annotierten Grenzen unterscheiden sich zwischen den Ableitungen leicht."),
        lernhinweise=(
            "Intervalle werden vom Beginn der ersten bis zum Ende der letzten Welle gemessen: PQ (Beginn P bis Beginn "
            "QRS, normal 120–200 ms), QRS (normal unter 120 ms) und QT (Beginn QRS bis Ende T, frequenzabhängig – QTc "
            "berechnen). Bei 50 mm/s entspricht ein kleines Kästchen 20 ms, bei 25 mm/s 40 ms; gemessen wird in der "
            "Ableitung mit den deutlichsten Wellengrenzen."),
        vielfalt=(
            "Einziges markiertes EKG-Lehrbild im Archiv: anders als die übrigen EKG-Seiten mit 50 mm/s, doppelter "
            "Verstärkung und farbig hinterlegten Wellengrenzen; Mann, 30 Jahre, ohne pathologischen Befund."),
    ),
}


def datei_1912(e) -> "kt.Path":
    st = kt.staging_dir(KEY)
    if e["typ"] == "ludb":
        return st / f"physionet_ludb_{e['rec']}_EKG-Wellen-P-QRS-T_markiert.png"
    return st / f"physionet_{e['typ']}_{e['rec']}_{e['t0']:05d}_{kt.slug(e['befund_kurz'])}.png"



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur-render", action="store_true")
    ap.add_argument("--kandidaten-brugada", action="store_true")
    ap.add_argument("--nur-1912", action="store_true",
                    help="nur Abschnitt VIELFALT 19.12.2026 rendern/eintragen (bestehende Einträge unberührt)")
    args = ap.parse_args()
    raw = kt.raw_dir(KEY)
    if args.kandidaten_brugada:
        brugada_kandidaten(raw)
        return
    st = kt.staging_dir(KEY)
    liste = AUSWAHL_1912 if args.nur_1912 else AUSWAHL + AUSWAHL_1912
    for e in liste:
        if any(e is x for x in AUSWAHL_1912):
            out = datei_1912(e)
        else:
            out = st / f"physionet_{e['typ']}_{e['rec']}_{e['t0']:05d}_{kt.slug(e['befund_kurz'])}.png"
        if e["typ"] == "stadium":
            url, dauer_datei = stadium_seite(e, raw, out)
        elif e["typ"] == "atmung":
            url, dauer_datei = atmung_seite(e, raw, out)
        elif e["typ"] == "brugada":
            url, dauer_datei = brugada_seite(e["rec"], raw, out)
        elif e["typ"] == "siena":
            url, dauer_datei = siena_seite(e, raw, out)
        elif e["typ"] == "ludb":
            url, dauer_datei = ludb_seite(e, raw, out)
        e["_out"], e["_url"], e["_dauer"] = out, url, dauer_datei
        print("gerendert:", out.name)
    if not args.nur_render:
        manifest(raw, liste, aufraeumen=not args.nur_1912)


# --------------------------------------------------------------------------- Texte und Manifest
SCHLAF_MOD = ("Polysomnographie (Video-PSG im Schlaflabor, 256 Hz): 30-s-Epoche mit EEG F4–M1, C4–M1, O2–M1, "
              "EOG E1–M2/E2–M2, Kinn-EMG und EKG, 10 mm/s")
ATEM_MOD = ("Polysomnographie (Schlaflabor): 120-s-Fenster mit EEG, nasalem Atemfluss, Thorax- und Abdomen-"
            "Atemgurt (relative Einheiten) und arterieller Sauerstoffsättigung (SaO2, Pulsoxymetrie, %)")
TEXTE = {
    ("SN011", 24750): dict(
        titel="Polysomnographie: Wachstadium (W) mit Alpha-Rhythmus",
        diagnose="Schlafstadium W (wach, Augen geschlossen) laut Expertenbewertung (AASM)",
        beschreibung=(
            "30-s-Epoche, 10 mm/s, EEG/EOG 10 µV/mm, Negativität nach oben. Durchgehender Alpha-Rhythmus um 10 Hz "
            "mit Amplituden bis ca. 30–40 µV, in O2–M1 und C4–M1 am deutlichsten, frontal (F4–M1) schwächer. Die "
            "EOG-Kanäle schreiben Alpha-Aktivität mit, zeigen aber keine Lidschläge und keine raschen "
            "Augenbewegungen. Kinn-EMG mit hohem, kontinuierlichem Tonus; im EKG regelmäßige QRS-Komplexe."),
        lernhinweise=(
            "Stadium W wird bei mehr als 50 % Alpha-Rhythmus (okzipital, Augen geschlossen) gewertet; bei offenen "
            "Augen fehlt Alpha, dann sprechen Lidschläge, rasche Augenbewegungen und hoher Muskeltonus für Wachheit. "
            "Abgrenzung zu REM: dort fehlt der Kinn-EMG-Tonus."),
        vielfalt="Typischer Fall des entspannten Wachzustands mit geschlossenen Augen (Alpha-dominant, hoher Muskeltonus); andere Aufnahme als die übrigen Stadien.",
    ),
    ("SN024", 24540): dict(
        titel="Polysomnographie: Leichtschlaf N1",
        diagnose="Schlafstadium N1 laut Expertenbewertung (AASM)",
        beschreibung=(
            "30-s-Epoche, 10 mm/s, EEG/EOG 10 µV/mm. Niedrigamplitudige, gemischtfrequente EEG-Aktivität "
            "(überwiegend Theta, ca. 10–20 µV), ein durchgehender Alpha-Rhythmus fehlt. In E1–M2 wiederholt kleine "
            "steile Transienten, in E2–M2 bei ca. 24 s eine langsame, breite Auslenkung (langsame Augenbewegung). "
            "Keine Schlafspindeln, keine K-Komplexe. Kinn-EMG mit noch deutlichem, gegenüber dem Wachzustand "
            "geringerem Tonus; EKG regelmäßig."),
        lernhinweise=(
            "N1: Alpha verschwindet, niedrigamplitudige Theta-Aktivität (4–7 Hz) überwiegt; typisch sind langsame, "
            "rollende Augenbewegungen und Vertex-Wellen. Ab der ersten Spindel oder dem ersten K-Komplex wird N2 "
            "gewertet."),
        vielfalt="Übergangsstadium ohne markante Graphoelemente – im Vergleich zu W fehlt Alpha, im Vergleich zu N2 fehlen Spindeln/K-Komplexe; andere Aufnahme als die übrigen Stadien.",
    ),
    ("SN037", 19650): dict(
        titel="Polysomnographie: Schlafstadium N2 mit K-Komplex und Spindeln",
        diagnose="Schlafstadium N2 laut Expertenbewertung (AASM)",
        beschreibung=(
            "30-s-Epoche, 10 mm/s, EEG/EOG 10 µV/mm, Negativität nach oben. Hintergrund niedrigamplitudig und "
            "gemischtfrequent (Theta). Bei ca. 10,5–11 s ein K-Komplex: steile negative (nach oben gerichtete) Welle "
            "mit nachfolgender positiver Komponente, frontal (F4–M1) und zentral (C4–M1) am größten, okzipital "
            "kleiner; anschließend und bei ca. 9,5 s sowie 27,5–28,5 s spindelförmige 12–14-Hz-Aktivität "
            "(Schlafspindeln), frontozentral betont. EOG ohne Augenbewegungen (K-Komplex frontal mitgeschrieben), "
            "Kinn-EMG niedrig, EKG regelmäßig."),
        lernhinweise=(
            "Graphoelemente von N2 sind Schlafspindeln (11–16 Hz, ≥ 0,5 s, zentral betont) und K-Komplexe (steile "
            "negative Welle mit positiver Folgewelle, ≥ 0,5 s, frontal betont). Ein K-Komplex mit nachfolgender "
            "Weckreaktion (Arousal) ist von einem isolierten K-Komplex zu unterscheiden."),
        vielfalt="Typischer Fall für N2 mit beiden Graphoelementen (K-Komplex und Spindeln) in einer Epoche; andere Aufnahme als die übrigen Stadien.",
    ),
    ("SN068", 4440): dict(
        titel="Polysomnographie: Tiefschlaf N3 (Slow-Wave-Schlaf)",
        diagnose="Schlafstadium N3 (Tiefschlaf) laut Expertenbewertung (AASM)",
        beschreibung=(
            "30-s-Epoche, 10 mm/s, EEG/EOG 10 µV/mm. Über große Teile der Epoche hochamplitudige langsame Wellen "
            "(Delta, ca. 0,5–2 Hz) mit Amplituden um 75–150 µV Spitze zu Spitze, frontal (F4–M1) am höchsten, "
            "zentral und okzipital etwas niedriger. Die frontalen Deltawellen erscheinen auch in E1–M2 (EEG-"
            "Fortleitung, keine Augenbewegungen). Kinn-EMG niedrig, EKG regelmäßig mit niedriger Frequenz."),
        lernhinweise=(
            "N3 wird gewertet, wenn ≥ 20 % der Epoche (≥ 6 s) aus langsamen Wellen 0,5–2 Hz mit > 75 µV "
            "(frontal gemessen) besteht. Tiefschlaf überwiegt in der ersten Nachthälfte und nimmt mit dem Alter ab; "
            "frontale Deltawellen im EOG nicht als Augenbewegungen deuten."),
        vielfalt="Typischer Fall für Tiefschlaf aus der ersten Nachthälfte (ca. 74 min nach Aufnahmebeginn); andere Aufnahme als die übrigen Stadien.",
    ),
    ("SN052", 14970): dict(
        titel="Polysomnographie: REM-Schlaf mit raschen Augenbewegungen",
        diagnose="Schlafstadium R (REM-Schlaf) laut Expertenbewertung (AASM)",
        beschreibung=(
            "30-s-Epoche, 10 mm/s, EEG/EOG 10 µV/mm. Niedrigamplitudiges, gemischtfrequentes EEG ohne Spindeln und "
            "K-Komplexe. In E1–M2 und E2–M2 wiederholt rasche, spiegelbildlich (gegenphasig) verlaufende "
            "Auslenkungen bis ca. 100 µV, u. a. bei ca. 4,5, 5,5, 9,5–10, 15,5 und 17 s – rasche konjugierte "
            "Augenbewegungen. Kinn-EMG sehr niedrig (Muskelatonie) mit kurzer phasischer Aktivierung am Epochenende "
            "(ca. 29,5 s). EKG regelmäßig."),
        lernhinweise=(
            "REM: niedrigamplitudiges gemischtfrequentes EEG (oft Sägezahnwellen), rasche Augenbewegungen und "
            "niedrigster Kinn-EMG-Tonus der Nacht. Gegenphasige Auslenkungen in E1/E2 sprechen für echte "
            "Augenbewegungen (Elektroden an beiden äußeren Lidwinkeln); fehlende Atonie im REM ist ein Hinweis auf "
            "eine REM-Schlaf-Verhaltensstörung."),
        vielfalt="Typischer Fall für phasischen REM-Schlaf mit Augenbewegungssalven und Atonie; andere Aufnahme als die übrigen Stadien.",
    ),
    ("SN1", 8850): dict(
        titel="Polysomnographie: wiederholte obstruktive Apnoen",
        diagnose="Obstruktive Schlafapnoe: obstruktive Apnoen laut Konsens von 12 Scorern",
        beschreibung=(
            "120-s-Fenster, 2,5 mm/s. Der nasale Atemfluss zeigt wiederholte Phasen mit nahezu fehlendem Fluss "
            "(laut Scorern obstruktive Apnoen bei ca. 50–67 s und 100–113 s, Fluss schon ab ca. 43 s stark "
            "vermindert), während Thorax- und Abdomengurt weiter rhythmische "
            "Atemexkursionen zeigen – die Atemanstrengung bleibt erhalten. Nach den Apnoen größere "
            "Erholungsatemzüge (u. a. ca. 68–90 s). Die SaO2 schwankt zwischen ca. 95 % und 89 %, der Tiefpunkt "
            "folgt der Apnoe zeitverzögert (um 90 s). EEG C4–M1 bei 20 µV/mm ohne grobe Veränderung."),
        lernhinweise=(
            "Obstruktive Apnoe: Flussreduktion ≥ 90 % für ≥ 10 s bei fortbestehender Atemanstrengung (Kollaps der "
            "oberen Atemwege). Die Entsättigung erscheint wegen der Kreislaufzeit erst nach dem Ereignis; leichte "
            "Entsättigungen schließen eine relevante Schlafapnoe nicht aus."),
        vielfalt="Leichtere Ausprägung bei einer anderen Person als die übrigen Atmungsbeispiele: mehrere kürzere obstruktive Apnoen mit nur geringer Entsättigung (Tiefpunkt ca. 89 %).",
    ),
    ("SN3", 6680): dict(
        titel="Polysomnographie: lange obstruktive Apnoe mit Sauerstoffentsättigung",
        diagnose="Obstruktive Schlafapnoe: obstruktive Apnoe laut Konsens von 12 Scorern",
        beschreibung=(
            "120-s-Fenster, 2,5 mm/s. Der nasale Atemfluss ist von ca. 33 s bis ca. 88 s vollständig aufgehoben "
            "(flache Linie, ca. 55 s), während Thorax- und Abdomengurt die ganze Zeit rhythmische Atembewegungen "
            "zeigen (Atemanstrengung gegen den Verschluss). Am Fensterbeginn Ende einer vorausgehenden Apnoe mit "
            "Erholungsatmung (ca. 17–33 s), ab ca. 90 s erneut große Erholungsatemzüge. SaO2: Tiefpunkt 86 % um "
            "40–45 s (nach der vorausgehenden Apnoe), Erholung auf 97 % um 55–65 s, danach zeitverzögerter Abfall "
            "bis 80 % am Fensterende."),
        lernhinweise=(
            "Lange obstruktive Apnoen führen zu tiefen, zeitverzögerten Entsättigungen und enden meist mit einer "
            "Weckreaktion und Erholungsatmung. Wiederholte Zyklen Apnoe – Entsättigung – Erholung sind typisch für "
            "eine schwere obstruktive Schlafapnoe (hoher AHI)."),
        vielfalt="Schwere Ausprägung: eine einzelne, sehr lange obstruktive Apnoe (ca. 55 s) mit Entsättigung bis 80 % – Gegenstück zu den kurzen, mild entsättigenden Apnoen der anderen Aufnahme.",
    ),
    ("SN3", 7520): dict(
        titel="Polysomnographie: zentrale Apnoen ohne Atemanstrengung",
        diagnose="Zentrale Apnoen (periodisches Atemmuster) laut Konsens von 12 Scorern",
        beschreibung=(
            "120-s-Fenster, 2,5 mm/s. Drei Phasen mit fehlendem nasalem Atemfluss (ca. 17–30 s, 61–76 s und "
            "100–115 s), in denen auch Thorax- und Abdomengurt keine Atemexkursionen zeigen – nur kleine, schnelle, "
            "herzschlagsynchrone (kardiogene) Oszillationen. Dazwischen Phasen mit großen Atemzügen, sodass ein "
            "periodisches Atemmuster entsteht. SaO2 zwischen ca. 96 % und 88 % (Tiefpunkt um 85–90 s)."),
        lernhinweise=(
            "Zentrale Apnoe: Fluss und Atemanstrengung fehlen gleichzeitig (kein Atemantrieb). Wiederkehrende "
            "zentrale Apnoen mit an- und abschwellender Atmung finden sich z. B. bei Herzinsuffizienz "
            "(Cheyne-Stokes-Atmung), nach Schlaganfall oder unter Opioiden; Therapie unterscheidet sich von der "
            "obstruktiven Schlafapnoe."),
        vielfalt="Gleiche Aufnahme wie die lange obstruktive und die gemischte Apnoe, hier aber zentrale Ereignisse – direkter Vergleich der Atemgurte (keine Anstrengung vs. erhaltene Anstrengung).",
    ),
    ("SN3", 14057): dict(
        titel="Polysomnographie: gemischte Apnoe",
        diagnose="Gemischte Apnoe laut Konsens von 12 Scorern",
        beschreibung=(
            "120-s-Fenster, 2,5 mm/s. Der nasale Atemfluss ist von ca. 32 s bis ca. 84 s aufgehoben. In der ersten "
            "Hälfte dieser Phase (bis ca. 55 s) zeigen Thorax und Abdomen nur kleine kardiogene Oszillationen ohne "
            "Atemanstrengung (zentraler Anteil), danach setzen zunehmende Atembewegungen ohne Fluss ein "
            "(obstruktiver Anteil), bis die Atmung bei ca. 84 s mit großen Atemzügen wieder einsetzt. Ab ca. 106 s "
            "erneut Flussaufhebung, nun ohne Atemanstrengung (laut Scorern zentrale Apnoe). SaO2: Tiefpunkt 86 % um 35 s, Erholung auf 97 %, "
            "danach Abfall bis 80 % um 110 s. Kurzes Artefakt am Fensterbeginn in C4–M1."),
        lernhinweise=(
            "Gemischte Apnoe: beginnt zentral (ohne Atemanstrengung) und endet obstruktiv (Anstrengung ohne Fluss). "
            "Sie wird in der Auswertung meist der obstruktiven Schlafapnoe zugerechnet."),
        vielfalt="Gleiche Aufnahme wie die zentrale und die lange obstruktive Apnoe; zeigt beide Mechanismen nacheinander in einem Ereignis.",
    ),
    ("841212", 0): dict(
        titel="12-Kanal-EKG: Brugada-Muster Typ 1",
        diagnose="Brugada-Syndrom (laut Datensatz), EKG mit ausgeprägtem Typ-1-Brugada-Muster",
        beschreibung=(
            "12-Kanal-EKG, 25 mm/s, 10 mm/mV, 3 × 4 Ableitungen plus Rhythmusstreifen II. Sinusrhythmus um ca. 70/min, "
            "niedrige Amplituden in den Extremitätenableitungen. In V1 und V2 gewölbte („coved“), etwa 2 mm hohe "
            "ST-Hebung, die bogenförmig in eine negative T-Welle übergeht; V3 ohne relevante ST-Hebung, V4–V6 "
            "unauffällig mit positiven T-Wellen. Die Daten liegen nur mit 100 Hz vor, feine QRS-Details sind daher "
            "geglättet."),
        lernhinweise=(
            "Typ-1-Brugada-Muster: gewölbte ST-Hebung ≥ 2 mm mit negativem T in ≥ 1 rechtspräkordialen Ableitung "
            "(V1/V2, auch im 2./3. ICR). Differenzialdiagnosen: Rechtsschenkelblock, Vorderwandinfarkt, "
            "Perikarditis, Hyperkaliämie; Fieber und bestimmte Medikamente können das Muster demaskieren."),
        vielfalt="Typischer Fall mit niedriger Gesamtamplitude; Muster auf V1–V2 beschränkt.",
    ),
    ("3016396", 0): dict(
        titel="12-Kanal-EKG: Brugada-Muster Typ 1 (zweiter Fall)",
        diagnose="Brugada-Syndrom (laut Datensatz), EKG mit ausgeprägtem Typ-1-Brugada-Muster",
        beschreibung=(
            "12-Kanal-EKG, 25 mm/s, 10 mm/mV. Sinusrhythmus um ca. 60/min. In V1 gewölbte ST-Hebung (J-Punkt etwa "
            "2–3 mm) mit bogenförmigem Übergang in eine negative T-Welle, in V2 ST-Hebung mit konvexem Verlauf; "
            "V3 mit hohen R- und tiefen S-Zacken und aszendierender ST-Strecke, hohe R-Amplituden in V4–V5. "
            "Extremitätenableitungen mit positiven T-Wellen in I, II und aVF. Abtastrate der Daten 100 Hz."),
        lernhinweise=(
            "Das Brugada-Muster kann im Verlauf wechseln (Typ 1 ↔ Typ 2 ↔ normal); nur das Typ-1-Muster ist "
            "diagnostisch. Bei Synkopen oder überlebtem plötzlichen Herztod ist eine ICD-Versorgung zu prüfen."),
        vielfalt="Zweiter Patient: höhere QRS-Amplituden präkordial (V3–V5) und ausgeprägtere ST-Hebung in V1 als im ersten Fall.",
    ),
}


def konsens(rec: str, t0: float, dauer: float, raw) -> list[tuple[int, int, str, int, int]]:
    """Atmungsereignisse (Scorer 1) im Fenster mit Anzahl übereinstimmender Scorer (gleicher Typ, Überlappung)."""
    base = S3 + DB["psgipa"]["pfad"] + "Resp_events/Annotations/manual/"
    alle = []
    for s in range(1, 13):
        ev = scoring(base + f"{rec}_Respiration_manual_scorer{s}.txt", raw / "psgipa" / f"{rec}_Resp_scorer{s}.txt")
        alle.append([x for x in ev if "apnea" in x[2].lower() or "hypopnea" in x[2].lower()])
    out = []
    for o, d, a in alle[0]:
        if o + d > t0 and o < t0 + dauer:
            ag = sum(any(a2 == a and o2 < o + d and o < o2 + d2 for o2, d2, a2 in sc) for sc in alle)
            out.append((int(round(o - t0)), int(round(o + d - t0)), a, ag, len(alle)))
    return out


def manifest(raw, liste=None, aufraeumen=True):
    man = kt.Manifest(KEY)
    erzeugt = set()
    for e in (AUSWAHL if liste is None else liste):
        tx = TEXTE[(e["rec"], e["t0"])]
        db = {"stadium": "hmc", "atmung": "psgipa", "brugada": "brugada", "siena": "siena", "ludb": "ludb"}[e["typ"]]
        D = DB[db]
        out, url = e["_out"], e["_url"]
        erzeugt.add(str(out))
        patient = D["patient"]
        if e["typ"] == "stadium":
            ev = scoring(S3 + D["pfad"] + f"recordings/{e['rec']}_sleepscoring.txt",
                         raw / "hmc" / f"{e['rec']}_sleepscoring.txt")
            st = {o: a for o, d, a in ev if a.startswith("Sleep stage")}
            assert st[e["t0"]] == "Sleep stage " + e["stadium"], (e, st.get(e["t0"]))
            nachbarn = [st.get(e["t0"] + k * 30, "?") for k in (-1, 1)]
            label = (f"{e['rec']}_sleepscoring.txt: Recording onset {e['t0']} s, Duration 30 s, "
                     f"\"{st[e['t0']]}\" (Epoche davor: {nachbarn[0]}, danach: {nachbarn[1]})")
            oid = f"{e['rec']}.edf, Epoche {e['t0']}–{e['t0'] + 30} s ({hms(e['t0'])} ab Aufnahmebeginn)"
            bearb = ("30-s-Epoche per HTTP-Range-Request aus der EDF-Datei (256 Hz) gelesen und gerendert: phasenneutrale "
                     "Filter (EEG/EOG 0,3–35 Hz, Kinn-EMG 10–100 Hz, EKG 0,5–40 Hz, Notch 50 Hz, 5 s Vor-/Nachlauf), "
                     "10 mm/s, EEG/EOG 10 µV/mm (Negativität nach oben), EMG 5 µV/mm, EKG 0,2 mV/mm; Kanal C3–M2 nicht "
                     "dargestellt; 2040 px breit. Keine Stadienangabe, kein Datum, keine ID im Bild.")
            hinw = ("Schlafstadien laut Expertenbewertung des Datensatzes (AASM-Regeln, Haaglanden Medisch Centrum); "
                    "Beschreibung aus der Sichtung der gerenderten Epoche. Klinische Aufnahmen von Patientinnen und "
                    "Patienten mit Verdacht auf Schlafstörungen (keine Gesunden-Kohorte).")
            mod, mk, fach, reg = SCHLAF_MOD, "PSG-Schlaf", "Schlafmedizin; Neurologie", "Gehirn (EEG), Augen (EOG), Kinn (EMG), Herz (EKG)"
        elif e["typ"] == "atmung":
            ks = konsens(e["rec"], e["t0"], 120.0, raw)
            label = (f"{e['rec']}_Respiration_manual_scorer1..12.txt, Ereignisse von Scorer 1 im Fenster (s ab "
                     "Fensterbeginn, Typ, übereinstimmende Scorer): "
                     + "; ".join(f"{a}–{b} s {t} ({n}/{m})" for a, b, t, n, m in ks))
            oid = f"{e['rec']}_Respiration.edf, {e['t0']}–{e['t0'] + 120} s ({hms(e['t0'])} ab Aufnahmebeginn)"
            bearb = ("120-s-Fenster per HTTP-Range-Request aus der EDF-Datei gelesen und gerendert: EEG (256 Hz) 0,3–35 Hz, "
                     "Notch 50 Hz, 20 µV/mm; nasaler Atemfluss (256 Hz), Thorax- und Abdomengurt (32 Hz) 0,05–3 Hz "
                     "phasenneutral gefiltert und je Kanal auf die Spannweite (2.–98. Perzentil) im Fenster skaliert "
                     "(relative Einheiten), SaO2 (4 Hz) ungefiltert auf fester Skala 80–100 %; 2,5 mm/s, 2040 px breit. "
                     "Keine Ereignismarkierung, kein Datum, keine ID im Bild.")
            hinw = ("Ereignistypen laut unabhängiger Bewertung durch 12 Scorer (PSG-IPA-Studie, AASM-Regeln); gewählt "
                    "wurden nur Ereignisse mit Übereinstimmung von mindestens 11 der 12 Scorer. Beschreibung aus der "
                    "Sichtung; Zeitangaben gerundet. Sensortypen laut Kanalnamen (Resp nasal/chest/abdomen, SaO2).")
            mod, mk, fach, reg = ATEM_MOD, "PSG-Atmung", "Schlafmedizin; Pneumologie", "Atemwege, Thorax und Abdomen; Blut (SaO2)"
        elif e["typ"] == "brugada":
            meta = pd.read_csv(raw / "brugada" / "metadata.csv", dtype={"patient_id": str}).set_index("patient_id")
            m = meta.loc[e["rec"]]
            assert m.brugada == 1 and m.basal_pattern == 2
            label = (f"metadata.csv: brugada={m.brugada} (Brugada syndrome yes), basal_pattern={m.basal_pattern} "
                     f"(prominent type I basal pattern), any_basal_pattern={m.any_basal_pattern}, "
                     f"sudden_death={m.sudden_death}")
            oid = f"files/{e['rec']}/{e['rec']}.dat/.hea (12 Ableitungen, 100 Hz, 12 s; dargestellt 0–10 s)"
            bearb = ("Aus den WFDB-Rohdaten (100 Hz) gerendert: Hochpass 0,5 Hz phasenneutral, Standard-12-Kanal-Layout "
                     "3 × 4 (je 2,5 s) plus 10-s-Rhythmusstreifen II, 25 mm/s, 10 mm/mV, Eichzacke 1 mV; ca. 2040 px "
                     "breit. Keine Diagnose, kein Datum, keine ID im Bild.")
            hinw = ("Diagnose und Musterkategorie laut metadata.csv des Datensatzes (verifizierte Diagnose); ob das EKG "
                    "spontan oder medikamentös provoziert abgeleitet wurde, ist im Datensatz nicht angegeben. Abtastrate "
                    "nur 100 Hz. CC BY-SA 4.0: Bearbeitungen (auch dieses Rendering) nur unter CC BY-SA 4.0 weitergeben.")
            mod = "12-Kanal-Ruhe-EKG (Standardableitungen), 25 mm/s, 10 mm/mV"
            mk, fach, reg = "EKG-12-Kanal", "Kardiologie; Notfallmedizin", "Herz"
        elif e["typ"] == "siena":
            a, pid = e["_anfall"], e["rec"].split("-")[0]
            pt = a["pat"]
            patient = f"{'männlich' if pt[2] == 'Male' else 'weiblich'}, {pt[1]} Jahre"
            label = ("subject_info.csv (patient_id, age_years, gender, seizure, localization, lateralization, "
                     f"eeg_channel, number_seizures, rec_time_minutes): {', '.join(pt)}; Seizures-list-{pid}.txt: "
                     f"File name {a['datei']}, Registration start time {a['start_uhr']}, Seizure start time "
                     f"{a['beginn_uhr']}, Seizure end time {a['ende_uhr']} (Beginn {a['beginn_s']} s, Ende {a['ende_s']} s "
                     "ab Dateibeginn)")
            oid = (f"{e['rec']}.edf, {e['t0']}–{e['t0'] + 10} s ({hms(e['t0'])} ab Aufnahmebeginn; "
                   f"{e['t0'] - a['beginn_s']} s nach annotiertem Anfallsbeginn)")
            bearb = ("10-s-Seite per HTTP-Range-Request aus der EDF-Datei (512 Hz, referenzielle Ableitung) gelesen und "
                     "gerendert: bipolare Längsreihe (Doppelbanane, 18 Kanäle) aus den Referenzkanälen berechnet, "
                     "phasenneutrale Filterung (Hochpass 0,5 Hz, Tiefpass 70 Hz, Notch 50 Hz, 3 s Vor- und Nachlauf), "
                     f"30 mm/s, {dez(e['uv'])} µV/mm, Negativität nach oben, Sekunden- und 0,2-s-Linien, Skalenbalken "
                     f"1 s / {dez(10 * e['uv'])} µV; Elektrodennamen in neuer 10-20-Schreibweise (Datei: T3/T4/T5/T6 -> "
                     "Bild: T7/T8/P7/P8); ca. 2050 px breit. Keine Annotationen, keine Diagnose, kein Datum, keine ID im "
                     "Bild.")
            hinw = ("Anfallstyp (IAS = fokaler Anfall mit Bewusstseinsstörung), Lokalisation und Seite laut "
                    "subject_info.csv, Anfallsbeginn und -ende laut Seizures-list-Datei (Uhrzeiten, in s ab Dateibeginn "
                    "umgerechnet über die Startzeit im EDF-Kopf). Video-EEG-Monitoring Erwachsener (Universität Siena). "
                    "Beschreibung aus Sichtung sowie Amplituden- (2.–98. Perzentil), Spektral- und Korrelationsanalyse "
                    "benachbarter Kanäle des gerenderten Ausschnitts. PhysioNet-DOI nicht am Original geprüft "
                    "(physionet.org in der Kurationsumgebung gesperrt).")
            mod = ("Oberflächen-EEG (Video-EEG-Monitoring, Elektroden nach dem 10-20-System, 512 Hz); 10-s-Seite in "
                   "bipolarer Längsreihe („Doppelbanane“, 18 Kanäle), 30 mm/s")
            mk, fach, reg = "EEG", "Neurologie; Epileptologie", "Gehirn (Kopfhaut-EEG beider Hemisphären)"
        elif e["typ"] == "ludb":
            hea = (raw / "ludb" / f"{e['rec']}.hea").read_text(encoding="latin-1").splitlines()
            kopf = {z.split(":")[0].strip("#<> "): z.split(":", 1)[1].strip() for z in hea if z.startswith("#<")}
            patient = f"{'männlich' if kopf['sex'] == 'M' else 'weiblich'}, {kopf['age']} Jahre"
            diag = " ".join(z.lstrip("#").strip() for z in hea if z.startswith("#") and not z.startswith("#<"))
            b = e["_ludb"]["beat"]
            label = (f"{e['rec']}.hea: diagnoses: {diag}; Annotationsdateien {e['rec']}.ii und {e['rec']}.v5 "
                     "(Symbole „(“ Beginn, „p“/„N“/„t“ Gipfel von P/QRS/T, „)“ Ende)")
            oid = (f"data/{e['rec']}.dat/.hea (12 Ableitungen, 500 Hz, 10 s; dargestellt {e['t0']}–{e['t0'] + 5} s der "
                   f"Ableitungen II und V5) mit Annotationen {e['rec']}.ii/.v5")
            bearb = ("Aus den WFDB-Rohdaten (500 Hz) gerendert: phasenneutrale Filterung (Hochpass 0,5 Hz, Tiefpass 150 Hz, "
                     "Notch 50 Hz), 5-s-Ausschnitt der Ableitungen II und V5, 50 mm/s, 20 mm/mV (doppelte "
                     "Standardverstärkung wegen kleiner Amplituden), Eichzacke 1 mV; P-Wellen, QRS-Komplexe und T-Wellen "
                     "zwischen den annotierten Beginn- und Endpunkten farbig hinterlegt (je Ableitung eigene Annotation), "
                     "am zweiten Schlag in II Beschriftung P/QRS/T und Klammern für PQ, QRS und QT, Legende und "
                     "Fußzeile; ca. 2040 px breit. Keine Diagnose, kein Datum, keine ID im Bild.")
            hinw = ("Wellengrenzen manuell annotiert (LUDB-Referenzannotation zur Prüfung von Delineations-Algorithmen); "
                    f"Intervalle des markierten Schlags aus der Annotation berechnet (PQ {b['PQ']:.0f} ms, QRS "
                    f"{b['QRS']:.0f} ms, QT {b['QT']:.0f} ms). Diagnosen laut .hea/ludb.csv. LUDB-Signale haben "
                    "vergleichsweise kleine Amplituden, daher 20 mm/mV. Publikations-Zitation laut README im "
                    "Datenbankordner; PhysioNet-DOI nicht am Original geprüft (physionet.org gesperrt).")
            mod = ("Ruhe-EKG (Schiller Cardiovit AT-101, 500 Hz, 10 s), 5-s-Ausschnitt der Ableitungen II und V5, "
                   "50 mm/s, 20 mm/mV, mit farbig markierten Wellengrenzen (P, QRS, T)")
            mk, fach, reg = "EKG-Streifen", "Kardiologie; Innere Medizin; Allgemeinmedizin", "Herz (Reizbildung und Erregungsleitung)"
        man.add(
            quelle_key=KEY, staging_datei=str(out), fachgebiet=fach, modalitaet=mod, modalitaet_kurz=mk,
            koerperregion=reg, befund_kurz=e["befund_kurz"], titel=tx["titel"], diagnose=tx["diagnose"],
            beschreibung=tx["beschreibung"], lernhinweise=tx["lernhinweise"], patient=patient,
            label_original=label, original_id=oid, original_url=url, datensatz_url=D["datensatz_url"],
            lizenz=D["lizenz"], lizenz_url=kt.LIZENZ_URLS[D["lizenz"]], urheber=D["urheber"],
            namensnennung=D["namensnennung"], zitation=D["zitation"], bearbeitung=bearb,
            hinweise=hinw + f" Lizenz laut LICENSE.txt im Datenbankordner ({D['pfad']}).",
            geprueft=tx.get("geprueft", GEPRUEFT), vielfalt=tx["vielfalt"],
        )
    if aufraeumen:
        for row in man.entries():
            if row["staging_datei"] not in erzeugt:
                man.remove(row["staging_datei"])
    print("Manifest:", len(man.entries()), "Einträge")


TEXTE.update(TEXTE_1912)   # VIELFALT 19.12.2026 (Texte oben im Abschnitt)


if __name__ == "__main__":
    main()
