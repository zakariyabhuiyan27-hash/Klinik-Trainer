"""Gemeinsame Darstellungsfunktionen für Biosignale (EKG auf Millimeterpapier).

Wird von den Quellskripten PTB-XL.py, MIT-BIH.py und PhysioNet.py importiert
(gleicher Importweg wie kt_common)::

    import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge")
    import kt_common as kt, kt_biosignale as bs

Konventionen (klinischer Standard):
- Papiervorschub 25 mm/s, Verstärkung 10 mm/mV, rosa Millimeterraster
  (1-mm-Kästchen hell, 5-mm-Kästchen dunkler), Eichzacke 1 mV × 0,2 s am Zeilenanfang.
- Ableitungsbeschriftung am Beginn jedes Abschnitts, keine Diagnose im Bild.
- Filter phasenneutral (filtfilt), damit ST-Strecken nicht verzerrt werden.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from scipy import signal as sps  # noqa: E402

# Farben des EKG-Papiers
FARBE_RASTER_FEIN = "#f5c9ce"
FARBE_RASTER_GROB = "#e48a96"
FARBE_KURVE = "#111111"
PX_PRO_MM = 7.7            # 265 mm Breite -> ca. 2040 px (bleibt unter 2048 px)
SPEED = 25.0               # mm/s
GAIN = 10.0                # mm/mV


# --------------------------------------------------------------------------- Filter
def gueltige_laenge(x: np.ndarray, min_lauf: int = 10) -> int:
    """Anzahl Samples ohne konstanten Endabschnitt (alle Kanäle unverändert, z. B. Auffüllung
    am Aufzeichnungsende wie bei PTB-XL ca. 0,1 s). Kürzere Läufe (< min_lauf) bleiben erhalten."""
    y = np.asarray(x)
    if y.ndim == 1:
        y = y[:, None]
    d = np.abs(np.diff(y, axis=0)).max(axis=1)
    k = 0
    while k < len(d) and d[-1 - k] == 0:
        k += 1
    return len(y) - k if k >= min_lauf else len(y)


def filter_ekg(x: np.ndarray, fs: float, hp: float | None = 0.5, lp: float | None = 150.0,
               notch: float | tuple | list | None = 50.0) -> np.ndarray:
    """Phasenneutrale Filterung je Spalte: Hochpass (Grundlinie), Tiefpass, Netzbrummen-Notch
    (notch: eine Frequenz oder mehrere, z. B. (30, 60, 90) für MIT-BIH-Bänder mit doppelter
    Abspielgeschwindigkeit)."""
    y = np.asarray(x, dtype=np.float64).copy()
    if y.ndim == 1:
        y = y[:, None]
    y = np.nan_to_num(y - np.nanmedian(y, axis=0, keepdims=True))
    nyq = fs / 2.0
    # lange Spiegel-Polsterung (bis 3 s), damit am Aufzeichnungsrand keine Filter-Einschwingartefakte entstehen
    pad = int(min(len(y) - 1, 3 * fs))
    if hp:
        b, a = sps.butter(2, hp / nyq, btype="highpass")
        y = sps.filtfilt(b, a, y, axis=0, padtype="even", padlen=pad)
    if lp and lp < nyq * 0.95:
        b, a = sps.butter(4, lp / nyq, btype="lowpass")
        y = sps.filtfilt(b, a, y, axis=0, padtype="even", padlen=pad)
    for f0 in ([] if not notch else ([notch] if np.isscalar(notch) else list(notch))):
        if f0 < nyq * 0.95:
            b, a = sps.iirnotch(f0 / nyq, Q=30)
            y = sps.filtfilt(b, a, y, axis=0, padtype="even", padlen=pad)
    return y if np.ndim(x) > 1 else y[:, 0]


# --------------------------------------------------------------------------- Papier
class EkgPapier:
    """Zeichenfläche in Millimeter-Koordinaten (y nach unten) mit rosa Raster."""

    def __init__(self, breite_mm: float, hoehe_mm: float, px_pro_mm: float = PX_PRO_MM):
        self.w, self.h = breite_mm, hoehe_mm
        dpi = px_pro_mm * 25.4
        self.fig = plt.figure(figsize=(breite_mm / 25.4, hoehe_mm / 25.4), dpi=dpi)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, breite_mm)
        self.ax.set_ylim(hoehe_mm, 0)
        self.ax.axis("off")
        self.fig.patch.set_facecolor("white")
        self._raster()

    def _raster(self):
        fein, grob = [], []
        for x in np.arange(0, self.w + 0.01, 1.0):
            (grob if round(x) % 5 == 0 else fein).append([(x, 0), (x, self.h)])
        for y in np.arange(0, self.h + 0.01, 1.0):
            (grob if round(y) % 5 == 0 else fein).append([(0, y), (self.w, y)])
        self.ax.add_collection(LineCollection(fein, colors=FARBE_RASTER_FEIN, linewidths=0.35, zorder=1))
        self.ax.add_collection(LineCollection(grob, colors=FARBE_RASTER_GROB, linewidths=0.7, zorder=2))

    def eichzacke(self, x0: float, basis: float, gain: float = GAIN, speed: float = SPEED):
        """1-mV-Eichzacke (Rechteck 0,2 s breit), beginnt bei x0 (mm)."""
        b = 0.2 * speed
        xs = [x0, x0 + 2, x0 + 2, x0 + 2 + b, x0 + 2 + b, x0 + 4 + b]
        ys = [basis, basis, basis - gain, basis - gain, basis, basis]
        self.ax.plot(xs, ys, color=FARBE_KURVE, lw=0.8, zorder=5, solid_joinstyle="miter")

    def kurve(self, x0: float, basis: float, y_mv: np.ndarray, fs: float,
              gain: float = GAIN, speed: float = SPEED, lw: float = 0.75, farbe: str = FARBE_KURVE):
        t = np.arange(len(y_mv)) / fs
        self.ax.plot(x0 + t * speed, basis - np.asarray(y_mv) * gain, color=farbe, lw=lw,
                     zorder=6, solid_joinstyle="round", antialiased=True)

    def text(self, x, y, s, size=9.5, gewicht="bold", farbe="#111111", **kw):
        self.ax.text(x, y, s, fontsize=size, fontweight=gewicht, color=farbe, zorder=7,
                     family="DejaVu Sans", **kw)

    def trennstrich(self, x, basis, halb=3.5):
        self.ax.plot([x, x], [basis - halb, basis + halb], color=FARBE_KURVE, lw=0.8, zorder=6)

    def speichern(self, pfad: Path | str) -> Path:
        pfad = Path(pfad)
        pfad.parent.mkdir(parents=True, exist_ok=True)
        self.fig.savefig(pfad, dpi=self.fig.dpi, facecolor="white")
        plt.close(self.fig)
        return pfad


FUSSZEILE_STANDARD = "25 mm/s   10 mm/mV"


# --------------------------------------------------------------------------- 12-Kanal
STANDARD_12 = ["I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"]
LAYOUT_3x4 = [["I", "aVR", "V1", "V4"], ["II", "aVL", "V2", "V5"], ["III", "aVF", "V3", "V6"]]


def render_12kanal(sig_mv: np.ndarray, fs: float, ableitungen: list[str], pfad: Path | str,
                   rhythmus: str = "II", fusszeile: str = FUSSZEILE_STANDARD,
                   dauer_s: float = 10.0) -> Path:
    """Standard-12-Kanal-Ausdruck: 3 Zeilen × 4 Spalten (je 2,5 s, zeitlich fortlaufend)
    plus 10-s-Rhythmusstreifen; 25 mm/s, 10 mm/mV, Eichzacke am Zeilenanfang.

    sig_mv: Array (Samples × Kanäle) in mV, bereits gefiltert; ableitungen: Kanalnamen.
    """
    idx = {n.upper(): i for i, n in enumerate(ableitungen)}
    n = int(round(dauer_s * fs))
    sig = sig_mv[:n]
    breite, hoehe = 265.0, 185.0
    x_eich, x0 = 2.0, 13.0
    seg_s = dauer_s / 4
    basen = [27.0, 67.0, 107.0, 149.0]
    p = EkgPapier(breite, hoehe)
    for r, zeile in enumerate(LAYOUT_3x4):
        basis = basen[r]
        p.eichzacke(x_eich, basis)
        for c, name in enumerate(zeile):
            a, b = int(round(c * seg_s * fs)), int(round((c + 1) * seg_s * fs))
            xs = x0 + c * seg_s * SPEED
            p.kurve(xs, basis, sig[a:b, idx[name.upper()]], fs)
            p.text(xs + 1.2, basis - 9.0, name)
            if c > 0:
                p.trennstrich(xs, basis)
    basis = basen[3]
    p.eichzacke(x_eich, basis)
    p.kurve(x0, basis, sig[:, idx[rhythmus.upper()]], fs)
    p.text(x0 + 1.2, basis - 9.0, rhythmus)
    if fusszeile:
        p.text(x0, hoehe - 6.0, fusszeile, size=8.5, gewicht="normal", farbe="#333333")
    return p.speichern(pfad)


# --------------------------------------------------------------------------- Streifen
def render_streifen(kanaele: list[tuple[str, np.ndarray]], fs: float, pfad: Path | str,
                    dauer_s: float = 10.0, zeilenabstand: float = 40.0,
                    fusszeile: str = FUSSZEILE_STANDARD,
                    marker: list[tuple[float, str]] | None = None) -> Path:
    """Rhythmusstreifen: je Kanal eine Zeile über dauer_s Sekunden (25 mm/s, 10 mm/mV).

    Oberer Rand und Zeilenabstand wachsen automatisch mit der Signalamplitude, damit keine
    Kurve abgeschnitten wird oder in die Nachbarzeile ragt (Verstärkung bleibt 10 mm/mV).
    marker: optionale (Zeit_s, Text)-Paare unter der letzten Zeile – nur für interne Kontaktbögen.
    """
    breite = 265.0
    x_eich, x0 = 2.0, 13.0
    n = int(round(dauer_s * fs))
    ys = [np.asarray(y, dtype=float)[:n] for _, y in kanaele]
    hoch = [max(10.0, float(np.nanmax(y)) * GAIN) for y in ys]     # mm über der Grundlinie (mind. Eichzacke)
    tief = [max(0.0, -float(np.nanmin(y)) * GAIN) for y in ys]     # mm unter der Grundlinie
    basen = [max(25.0, hoch[0] + 6.0)]
    for i in range(1, len(ys)):
        basen.append(basen[-1] + max(zeilenabstand, tief[i - 1] + hoch[i] + 6.0))
    hoehe = basen[-1] + max(30.0, tief[-1] + 14.0 + (8.0 if marker else 0.0))
    p = EkgPapier(breite, hoehe)
    for (name, _), y, basis in zip(kanaele, ys, basen):
        p.eichzacke(x_eich, basis)
        p.kurve(x0, basis, y, fs)
        # Ableitungsname über der Eichzacke (links vom Kurvenbeginn), damit hohe Ausschläge
        # am Streifenanfang die Beschriftung nicht überdecken
        p.text(x_eich, basis - 12.5, name)
    if marker:
        ym = basen[-1] + tief[-1] + 7.0
        for t, txt in marker:
            p.text(x0 + t * SPEED - 1.0, ym, txt, size=7, gewicht="normal", farbe="#0044cc")
    if fusszeile:
        p.text(x0, hoehe - 5.0, fusszeile, size=8.5, gewicht="normal", farbe="#333333")
    return p.speichern(pfad)
