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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur-render", action="store_true")
    ap.add_argument("--kandidaten-brugada", action="store_true")
    args = ap.parse_args()
    raw = kt.raw_dir(KEY)
    if args.kandidaten_brugada:
        brugada_kandidaten(raw)
        return
    st = kt.staging_dir(KEY)
    for e in AUSWAHL:
        out = st / f"physionet_{e['typ']}_{e['rec']}_{e['t0']:05d}_{kt.slug(e['befund_kurz'])}.png"
        if e["typ"] == "stadium":
            url, dauer_datei = stadium_seite(e, raw, out)
        elif e["typ"] == "atmung":
            url, dauer_datei = atmung_seite(e, raw, out)
        elif e["typ"] == "brugada":
            url, dauer_datei = brugada_seite(e["rec"], raw, out)
        e["_out"], e["_url"], e["_dauer"] = out, url, dauer_datei
        print("gerendert:", out.name)


if __name__ == "__main__":
    main()
