#!/usr/bin/env python3
"""CAMELYON16 – Wächterlymphknoten (Mammakarzinom), HE-Ganzschnittbilder: kuratierte Ausschnitte.

Quelle
    CAMELYON16-Datensatz (Radboud UMC Nijmegen, UMC Utrecht), öffentlicher S3-Bucket
    https://camelyon-dataset.s3.amazonaws.com/ (Präfix CAMELYON16/). Beschreibung:
    Litjens G et al. 1399 H&E-stained sentinel lymph node sections of breast cancer patients:
    the CAMELYON dataset. GigaScience 2018;7(6):giy065, doi:10.1093/gigascience/giy065.
Zugang
    Die Ganzschnitt-TIFFs (0,5–4 GB) werden NICHT geladen: tifffile liest über
    kt.HttpRangeFile nur die Verzeichnisse (IFDs) und die benötigten 512er-JPEG-Kacheln.
    Annotationen (ASAP-XML, Polygone in Level-0-Koordinaten) sind klein und werden geladen.
Lizenz
    CAMELYON16/license.txt im Bucket: „CAMELYON16 data set is available under CC0.“
    (gefolgt vom Rechtstext CC0 1.0 Universal); GigaScience-Artikel: „It has been licensed under
    the Creative Commons CC0 license.“

Ablauf (immer ``python3 -I``)
    python3 -I CAMELYON.py erkunden       # Lizenz, Annotationen, Übersichten mit Umriss -> _intern
    python3 -I CAMELYON.py ausschnitte    # Kandidaten-Ausschnitte (KANDIDATEN) -> _intern
    python3 -I CAMELYON.py finalisieren   # endgültige Bilder + Manifest
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E702

import argparse
import io
import json
import math
import re
import xml.etree.ElementTree as ET
from functools import lru_cache

import numpy as np
import tifffile
from PIL import Image, ImageDraw

KEY = "CAMELYON"
S3 = "https://camelyon-dataset.s3.amazonaws.com/"
DATENSATZ_URL = "https://camelyon16.grand-challenge.org/"
LIZENZ_TXT = S3 + "CAMELYON16/license.txt"

RAW = kt.raw_dir(KEY)
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"

# kleinste vollständig annotierte Tumor-Schnitte (README: nicht erschöpfend annotierte ausgelassen)
TUMOR_KANDIDATEN = ["tumor_091", "tumor_084", "tumor_075", "tumor_082", "tumor_107", "tumor_081",
                    "tumor_087", "tumor_093", "tumor_096", "tumor_105", "tumor_065", "tumor_109"]
NORMAL_KANDIDATEN = ["normal_108", "normal_150", "normal_042", "normal_019"]


def img_url(name: str) -> str:
    return f"{S3}CAMELYON16/images/{name}.tif"


def xml_url(name: str) -> str:
    return f"{S3}CAMELYON16/annotations/{name}.xml"


# --------------------------------------------------------------------------- Annotationen
def annotation(name: str) -> list[dict]:
    """ASAP-XML laden (raw) und als Liste {gruppe, typ, xy (N×2, Level-0-Pixel)} zurückgeben."""
    dest = RAW / "annotations" / f"{name}.xml"
    if not dest.exists():
        kt.download(xml_url(name), dest)
    root = ET.parse(dest).getroot()
    out = []
    for a in root.iter("Annotation"):
        pts = sorted(((int(c.get("Order")), float(c.get("X").replace(",", ".")),
                       float(c.get("Y").replace(",", "."))) for c in a.iter("Coordinate")))
        if len(pts) >= 3:
            out.append(dict(gruppe=a.get("PartOfGroup"), typ=a.get("Type"),
                            xy=np.array([(x, y) for _, x, y in pts])))
    return out


def flaeche(xy: np.ndarray) -> float:
    x, y = xy[:, 0], xy[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))


# --------------------------------------------------------------------------- TIFF (remote)
class Schnitt:
    """Ganzschnitt-TIFF über HTTP-Range lesen (nur benötigte Kacheln)."""

    def __init__(self, name: str):
        self.name = name
        self.raw = kt.HttpRangeFile(img_url(name), block_size=1 << 20, max_blocks=64)
        self.fh = io.BufferedReader(self.raw, buffer_size=1 << 20)
        self.tif = tifffile.TiffFile(self.fh)
        self.levels = [p for p in self.tif.pages if p.is_tiled]
        self.mpp0 = self._mpp0()

    def _mpp0(self) -> float:
        p = self.levels[0]
        d = p.description or ""
        sp = re.findall(r'Name="DICOM_PIXEL_SPACING"[^>]*>&quot;([0-9.eE-]+)&quot;', d)
        self._spacing = None
        if len(sp) == len(self.levels) + 1:      # Philips-TIFF: erster Wert = Scan, dann je Level
            self._spacing = [float(v) for v in sp[1:]]
            return self._spacing[0] * 1000.0
        if "XResolution" in p.tags and "ResolutionUnit" in p.tags:
            num, den = p.tags["XResolution"].value
            unit = int(p.tags["ResolutionUnit"].value)
            px_per_unit = num / den
            if unit == 3:                        # Zentimeter
                return 1e4 / px_per_unit
            if unit == 2:                        # Zoll
                return 25400.0 / px_per_unit
        raise RuntimeError("Pixelgröße nicht bestimmbar")

    def faktor(self, level: int) -> float:
        """Verkleinerungsfaktor Level 0 -> level. Philips-TIFFs füllen jede Ebene auf ein
        Vielfaches der Kachelgröße auf; daher nicht aus den Bildbreiten, sondern aus den
        Pixelabständen (Philips) bzw. als nächste Zweierpotenz des Breitenverhältnisses."""
        if self._spacing:
            return self._spacing[level] / self._spacing[0]
        r = self.levels[0].imagewidth / self.levels[level].imagewidth
        return float(2 ** round(math.log2(r)))

    def mpp(self, level: int) -> float:
        return self.mpp0 * self.faktor(level)

    def region(self, level: int, x0: int, y0: int, w: int, h: int) -> np.ndarray:
        """RGB-Ausschnitt (Level-Koordinaten); leere Kacheln werden weiß gefüllt."""
        p = self.levels[level]
        tw, th = p.tilewidth, p.tilelength
        nx = math.ceil(p.imagewidth / tw)
        out = np.full((h, w, 3), 255, np.uint8)
        for ty in range(max(0, y0 // th), min(math.ceil(p.imagelength / th), (y0 + h - 1) // th + 1)):
            for tx in range(max(0, x0 // tw), min(nx, (x0 + w - 1) // tw + 1)):
                idx = ty * nx + tx
                off, cnt = p.dataoffsets[idx], p.databytecounts[idx]
                if not cnt:
                    continue
                self.fh.seek(off)
                data = self.fh.read(cnt)
                seg, _, shape = p.decode(data, idx, jpegtables=p.jpegtables)
                tile = np.asarray(seg).reshape(shape[-3:])[..., :3]
                # Überlappung Kachel/Region
                gx0, gy0 = tx * tw, ty * th
                ax0, ay0 = max(x0, gx0), max(y0, gy0)
                ax1, ay1 = min(x0 + w, gx0 + tw, p.imagewidth), min(y0 + h, gy0 + th, p.imagelength)
                if ax1 <= ax0 or ay1 <= ay0:
                    continue
                out[ay0 - y0: ay1 - y0, ax0 - x0: ax1 - x0] = tile[ay0 - gy0: ay1 - gy0, ax0 - gx0: ax1 - gx0]
        return out

    def ganz(self, level: int) -> np.ndarray:
        p = self.levels[level]
        return self.region(level, 0, 0, p.imagewidth, p.imagelength)


@lru_cache(maxsize=8)
def schnitt(name: str) -> Schnitt:
    return Schnitt(name)


def gewebe_bbox(arr: np.ndarray, rand: int = 12) -> tuple[int, int, int, int]:
    """Bounding Box des Gewebes (Sättigung > Schwelle) -> x0, y0, x1, y1."""
    rgb = arr.astype(np.int16)
    sat = rgb.max(axis=2) - rgb.min(axis=2)
    maske = (sat > 18) & (rgb.mean(axis=2) < 235) & (rgb.mean(axis=2) > 20)
    ys, xs = np.nonzero(maske)
    if len(xs) == 0:
        return 0, 0, arr.shape[1], arr.shape[0]
    x0, x1 = np.percentile(xs, [0.2, 99.8]).astype(int)
    y0, y1 = np.percentile(ys, [0.2, 99.8]).astype(int)
    return (max(0, x0 - rand), max(0, y0 - rand), min(arr.shape[1], x1 + rand), min(arr.shape[0], y1 + rand))


def umriss(img: Image.Image, polys: list[dict], skala: float, dx: float = 0, dy: float = 0,
           farbe=(0, 170, 255), breite: int = 3) -> Image.Image:
    """Tumor-Polygone (Level-0-Koordinaten) als Umriss einzeichnen (keine Beschriftung)."""
    img = img.copy()
    d = ImageDraw.Draw(img)
    for a in polys:
        if a["gruppe"] != "Tumor":
            continue
        pts = [((x / skala) - dx, (y / skala) - dy) for x, y in a["xy"]]
        d.line(pts + [pts[0]], fill=farbe, width=breite, joint="curve")
    return img


# --------------------------------------------------------------------------- Schritte
def erkunden():
    kt.download(LIZENZ_TXT, RAW / "license_CAMELYON16.txt")
    print((RAW / "license_CAMELYON16.txt").read_text()[:200])
    stats = {}
    for name in TUMOR_KANDIDATEN:
        anns = annotation(name)
        tum = [a for a in anns if a["gruppe"] == "Tumor"]
        exc = [a for a in anns if a["gruppe"] != "Tumor"]
        groesste = max(tum, key=lambda a: flaeche(a["xy"])) if tum else None
        stats[name] = dict(n_tumor=len(tum), n_excl=len(exc),
                           flaeche_sum=sum(flaeche(a["xy"]) for a in tum),
                           groesste=flaeche(groesste["xy"]) if groesste is not None else 0,
                           bbox=[float(v) for v in (groesste["xy"].min(0).tolist() + groesste["xy"].max(0).tolist())]
                           if groesste is not None else None)
    for name in TUMOR_KANDIDATEN[:8]:
        s = schnitt(name)
        lv = next(i for i, p in enumerate(s.levels) if p.imagewidth <= 2048)
        arr = s.ganz(lv)
        f = s.faktor(lv)
        st = stats[name]
        st.update(mpp0=s.mpp0, level=lv, mpp_lv=s.mpp(lv), dims0=[s.levels[0].imagewidth, s.levels[0].imagelength])
        bb = st["bbox"]
        st["groesste_mm"] = [round((bb[2] - bb[0]) * s.mpp0 / 1000, 2), round((bb[3] - bb[1]) * s.mpp0 / 1000, 2)] if bb else None
        img = umriss(Image.fromarray(arr), annotation(name), f, breite=2)
        img.save(INTERN / f"uebersicht_{name}.jpg", quality=88)
        print(name, json.dumps({k: v for k, v in st.items() if k != "bbox"}), flush=True)
    (RAW / "annotation_stats.json").write_text(json.dumps(stats, indent=1))
    erkunden_normal()


def erkunden_normal():
    for name in NORMAL_KANDIDATEN:
        s = schnitt(name)
        lv = next(i for i, p in enumerate(s.levels) if p.imagewidth <= 2048)
        Image.fromarray(s.ganz(lv)).save(INTERN / f"uebersicht_{name}.jpg", quality=88)
        print(name, f"mpp0={s.mpp0:.4f}", "level", lv, f"{s.mpp(lv):.2f} µm/px",
              [s.levels[0].imagewidth, s.levels[0].imagelength], flush=True)


# Kandidaten-Ausschnitte: (name, level, x0, y0, w, h) in Level-Koordinaten -> _intern/aus_<i>.jpg
KANDIDATEN: list[tuple] = [
    ("tumor_082", 4, 2560, 1840, 2640, 1480),   # linker Schnitt: Lymphknoten mit Metastase
    ("normal_108", 4, 520, 400, 1840, 1360),    # normaler Lymphknoten (Übersicht)
    ("tumor_082", 2, 13132, 10184, 2048, 1536), # Grenze Metastase / Rest-Lymphgewebe links unten
    ("tumor_082", 2, 16900, 10500, 2048, 1536), # Grenze rechts unten
    ("tumor_082", 0, 56104, 43448, 2048, 1536), # hohe Vergr.: Tumorzellnester über Lymphozyten
    ("tumor_082", 0, 56704, 41768, 2048, 1536), # hohe Vergr.: Tumorzellnester im Stroma
    ("normal_108", 2, 3000, 2600, 2048, 1536),  # Rinde links: Follikel, Kapsel
    ("normal_108", 2, 6400, 1900, 2048, 1536),  # Rinde oben: Follikel, Kapsel, Randsinus
    ("normal_150", 2, 2368, 6016, 2048, 1536),  # linker Knoten, Rand: Follikel?
    ("normal_108", 2, 2400, 3900, 2048, 1536),  # Rinde links unten: Follikel?
]


def ausschnitte():
    for i, (name, lv, x0, y0, w, h) in enumerate(KANDIDATEN):
        s = schnitt(name)
        arr = s.region(lv, x0, y0, w, h)
        out = INTERN / f"aus_{i:02d}_{name}_L{lv}_{x0}_{y0}.jpg"
        Image.fromarray(arr).save(out, quality=90)
        print(out.name, f"{s.mpp(lv):.3f} µm/px", flush=True)


# Endgültige Auswahl: (name, level, x0, y0, w, h) in Koordinaten der Pyramidenebene; alle
# Ausschnitte <= 2048 px, daher keine Skalierung. Lage nach Sichtung der Kandidaten gewählt.
AUSWAHL = [
    dict(name="tumor_082", level=4, box=(3200, 1880, 1500, 1360), markiert=True,
         befund_kurz="Lymphknotenmetastase-Uebersicht",
         titel="Sentinel-Lymphknoten mit Makrometastase eines Mammakarzinoms – Übersicht (HE)",
         diagnose="Lymphknotenmetastase eines Mammakarzinoms (Makrometastase, > 2 mm)",
         label="tumor (Schnitt mit Metastase; Annotation Gruppe „Tumor“, vollständig annotiert)",
         beschreibung="Übersicht eines Lymphknotens im umgebenden Fettgewebe. Der größte Teil des "
         "Lymphknotens ist durch eine Metastase ersetzt, die bei dieser Vergrößerung als blass "
         "rosa-violette, gleichförmig wirkende Fläche im oberen Bogen erscheint. Erhaltenes "
         "lymphatisches Gewebe ist nur noch als dunkelblaue, sichelförmige Säume unten links und unten "
         "rechts zu sehen. In der Mitte liegt ein großer, optisch leerer Raum ohne Gewebe (Gewebslücke "
         "bzw. Präparationsartefakt). Außen begrenzt eine rosafarbene, bindegewebige Kapsel den "
         "Lymphknoten gegen das perinodale Fettgewebe.",
         lernhinweise="Größenklassen im Sentinel-Lymphknoten: isolierte Tumorzellen ≤ 0,2 mm "
         "(pN0(i+)), Mikrometastase > 0,2–2 mm (pN1mi), Makrometastase > 2 mm. Bei schwacher "
         "Vergrößerung fallen Metastasen oft als hellere, eosinophilere Areale gegenüber dem "
         "dunkelblauen Lymphgewebe auf.",
         hinweis="Größte Ausdehnung der annotierten Metastase ca. 3,6 × 2,8 mm (aus der "
         "Pathologen-Annotation des Datensatzes berechnet). Der Objektträger enthält zwei "
         "Folgeschnitte; gezeigt ist der Lymphknoten des linken Schnitts."),
    dict(name="tumor_082", level=2, box=(13132, 10184, 2048, 1536),
         befund_kurz="Lymphknotenmetastase-Grenzzone",
         titel="Lymphknotenmetastase eines Mammakarzinoms – Grenze zwischen Tumor und Lymphgewebe "
         "(HE, mittlere Vergrößerung)",
         diagnose="Lymphknotenmetastase eines Mammakarzinoms",
         label="tumor (Ausschnitt am Rand der annotierten Tumorfläche)",
         beschreibung="Links liegt perinodales Fettgewebe, daran schließt sich die rosafarbene, "
         "fibröse Lymphknotenkapsel an. Im oberen und mittleren Bildbereich ist das Lymphknotengewebe "
         "durch Metastasengewebe ersetzt: kleine Nester und Stränge großer Tumorzellen mit "
         "vergrößerten, chromatinreichen Kernen, oft von einem schmalen hellen Spalt umgeben, in "
         "einem rosafarbenen, desmoplastischen Stroma. Unten in der Bildmitte liegt erhaltenes "
         "lymphatisches Gewebe aus dicht gepackten, kleinen, dunkelblauen Lymphozyten. Rechts grenzt "
         "der optisch leere Raum aus der Übersicht an.",
         lernhinweise="Tumorzellen sind deutlich größer als Lymphozyten, haben mehr Zytoplasma und "
         "liegen kohäsiv in Nestern, Lymphozyten dagegen einzeln und dicht gepackt. Der Farbkontrast "
         "zwischen eosinophilem Tumor-/Stromagewebe und basophilem Lymphgewebe hilft, Metastasen "
         "bereits bei mittlerer Vergrößerung zu erkennen.",
         hinweis=""),
    dict(name="tumor_082", level=0, box=(56104, 43448, 2048, 1536),
         befund_kurz="Tumorzellen-Lymphozyten",
         titel="Lymphknotenmetastase – Tumorzellnester neben Lymphozyten (HE, starke Vergrößerung)",
         diagnose="Lymphknotenmetastase eines Mammakarzinoms",
         label="tumor (Ausschnitt am Rand der annotierten Tumorfläche)",
         beschreibung="Die Tumorzellen liegen in kleinen, kohäsiven Gruppen und Nestern. Ihre Kerne "
         "sind groß, rund-oval und unterschiedlich geformt, teils bläschenförmig mit erkennbaren "
         "Nukleolen; das Zytoplasma ist mäßig breit und blass eosinophil. Viele Nester sind von "
         "hellen Retraktionsspalten umgeben und liegen in einem rosafarbenen Stroma. Unten links sind "
         "zum Vergleich dicht gepackte kleine Lymphozyten mit runden, dunklen Kernen zu sehen.",
         lernhinweise="Größenvergleich: Der Kern einer Tumorzelle ist etwa zwei- bis dreimal so groß "
         "wie ein Lymphozytenkern. Retraktionsspalten um Tumornester sind ein Fixierungsartefakt und "
         "dürfen nicht mit einer Lymphgefäßinvasion verwechselt werden (keine Endothelauskleidung).",
         hinweis="Bei voller Auflösung durch die Fokussierung des Scanners leicht unscharf."),
    dict(name="tumor_082", level=0, box=(56704, 41768, 2048, 1536),
         befund_kurz="Tumorzellnester-Stroma",
         titel="Lymphknotenmetastase eines Mammakarzinoms – Tumorzellnester im desmoplastischen Stroma "
         "(HE, starke Vergrößerung)",
         diagnose="Lymphknotenmetastase eines Mammakarzinoms",
         label="tumor (Ausschnitt innerhalb der annotierten Tumorfläche)",
         beschreibung="Zahlreiche kleine, rundliche bis ovale Nester aus jeweils wenigen atypischen "
         "Tumorzellen mit vergrößerten, chromatinreichen, unregelmäßig geformten Kernen. Die Nester "
         "liegen in einem dichten, kollagenreichen, rosafarbenen (desmoplastischen) Stroma mit "
         "spindeligen Fibroblasten und eingestreuten Lymphozyten. Um die meisten Nester ist ein "
         "heller, schmaler Spalt ausgebildet (Retraktionsartefakt). Links verläuft ein schmaler, "
         "gebogener Spaltraum; rechts unten endet das Gewebe am optisch leeren Raum.",
         lernhinweise="Metastasen ahmen oft das Wachstumsmuster des Primärtumors nach – hier "
         "kohäsive Nester wie beim invasiven Mammakarzinom. Einzelne Tumorzellen lassen sich "
         "immunhistochemisch mit Zytokeratin-Färbungen sicher von Lymphozyten und Histiozyten "
         "abgrenzen.",
         hinweis="Im linken Bildteil verläuft etwa an der Grenze zum unteren Fünftel eine feine "
         "horizontale Linie (Kachelnaht des Scanners, Artefakt)."),
    dict(name="normal_108", level=4, box=(520, 400, 1840, 1360),
         befund_kurz="Lymphknoten-normal-Uebersicht",
         titel="Lymphknoten ohne Metastase – Übersicht (HE)",
         diagnose="Lymphknoten ohne Metastase (tumorfrei)",
         label="normal (Schnitt ohne Metastase)",
         beschreibung="Übersicht eines Lymphknotens mit dünner Kapsel, umgeben von perinodalem "
         "Fettgewebe. In der Rinde, vor allem am oberen und linken Rand, liegen zahlreiche "
         "dunkelblaue, rundliche Lymphfollikel. Zum Zentrum und nach rechts unten folgen Parakortex "
         "und Mark mit einem helleren, rosa-violetten Netz aus Marksträngen und Sinus. Vereinzelt "
         "sind Fettvakuolen und kleine rote Blutungsherde zu sehen; am Unterrand liegt ein "
         "spaltförmiger Gewebeeinriss (Artefakt).",
         lernhinweise="Aufbau: Kapsel – Randsinus – Rinde mit Follikeln (B-Zone) – Parakortex "
         "(T-Zone) – Mark mit Marksträngen und Marksinus – Hilus. Metastasen siedeln sich meist "
         "zuerst im Randsinus an, weil dort die zuführende Lymphe einströmt.",
         hinweis=""),
    dict(name="normal_108", level=2, box=(6400, 1900, 2048, 1536),
         befund_kurz="Lymphknoten-Rinde",
         titel="Lymphknotenrinde mit Kapsel, Follikel und Sinus (HE, mittlere Vergrößerung)",
         diagnose="Lymphknoten ohne Metastase (tumorfrei)",
         label="normal (Schnitt ohne Metastase)",
         beschreibung="Oben rechts liegt perinodales Fettgewebe, abgegrenzt durch die schmale, "
         "rosafarbene Kapsel. Darunter folgt die Rinde mit dicht gelagerten kleinen Lymphozyten; links "
         "der Bildmitte bilden sie eine rundliche, dunklere Verdichtung (Lymphfollikel). In der "
         "Bildmitte verläuft ein Gefäß mit homogen rosafarbenem Inhalt. Rechts der Mitte und im "
         "linken unteren Bildteil liegen sinusartige Areale mit Erythrozyten und Makrophagen, die "
         "grobkörniges braun-schwarzes Pigment enthalten.",
         lernhinweise="Kein Tumornachweis: Die Zellen sind klein, gleichförmig und bilden keine "
         "kohäsiven Verbände. Pigmentbeladene Sinusmakrophagen (z. B. Hämosiderin, Anthrakose- oder "
         "Tätowierungspigment) sind ein häufiger, harmloser Befund in Lymphknoten; die Pigmentart ist "
         "im HE-Bild nicht sicher bestimmbar.",
         hinweis=""),
]

GEMEINSAM = dict(
    quelle_key=KEY,
    fachgebiet="Pathologie",
    modalitaet_kurz="Histologie-HE",
    koerperregion="Lymphknoten (Sentinel-Lymphknoten bei Mammakarzinom, in der Regel axillär)",
    datensatz_url=DATENSATZ_URL,
    lizenz="CC0 1.0",
    lizenz_url=kt.LIZENZ_URLS["CC0 1.0"],
    urheber=("CAMELYON16-Konsortium (Radboud UMC Nijmegen, UMC Utrecht); Litjens G, Bandi P, "
             "Ehteshami Bejnordi B et al."),
    namensnennung="Bild: Litjens et al., CAMELYON16 (2018), CC0 1.0, bearbeitet",
    zitation=("Litjens G, Bandi P, Ehteshami Bejnordi B, Geessink O, Balkenhol M, Bult P, Halilovic A, "
              "Hermsen M, van de Loo R, Vogels R, Manson QF, Stathonikos N, Baidoshvili A, van Diest P, "
              "Wauters C, van Dijk M, van der Laak J. 1399 H&E-stained sentinel lymph node sections of "
              "breast cancer patients: the CAMELYON dataset. GigaScience. 2018;7(6):giy065. "
              "doi:10.1093/gigascience/giy065. Datensatz: CAMELYON16, "
              "https://camelyon16.grand-challenge.org"),
    geprueft="Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen",
)


def finalisieren():
    m = kt.Manifest(KEY)
    for e in AUSWAHL:
        s = schnitt(e["name"])
        lv = e["level"]
        x0, y0, w, h = e["box"]
        assert max(w, h) <= 2048
        arr = s.region(lv, x0, y0, w, h)
        mpp = s.mpp(lv)
        f = s.faktor(lv)
        scanner = "Hamamatsu" if "Hamamatsu" in (s.levels[0].description or "") else "unbekannt"
        stem = f"CAMELYON_{e['name']}_{kt.slug(e['befund_kurz'])}"
        out = STAGE / f"{stem}.jpg"
        Image.fromarray(arr).save(out, quality=92)
        feld = f"{w * mpp / 1000:.2f} × {h * mpp / 1000:.2f} mm".replace(".", ",")
        res = f"{mpp:.3f}".replace(".", ",")
        x0_0, y0_0 = round(x0 * f), round(y0 * f)
        oid = (f"{e['name']} (Pyramidenebene {lv}, x={x0}–{x0 + w}, y={y0}–{y0 + h}; "
               f"Level 0: x={x0_0}, y={y0_0})")
        patient = ("unbekannt (anonymisiert; Patient/in mit Mammakarzinom, Sentinel-Lymphknoten"
                   + (" mit Metastase)" if e["name"].startswith("tumor") else " ohne Metastase)"))
        basis_hinweis = (f"Ausschnitt aus Pyramidenebene {lv} des Ganzschnitts ({res} µm/px, Bildfeld ca. "
                         f"{feld}); Pixel nicht skaliert. Quelle: JPEG-komprimierte 512-px-Kacheln, hier als "
                         f"JPEG (Qualität 92) gespeichert. Scanner {scanner} (Level 0: "
                         f"{str(round(s.mpp0, 3)).replace('.', ',')} µm/px). Herkunft und Metastasenstatus laut "
                         f"Datensatz (Dateiname {e['name']}).")
        if e["hinweis"]:
            basis_hinweis += " " + e["hinweis"]
        modalitaet = ("Histologie, HE-Färbung, digitalisierter Ganzschnitt (Whole-Slide-Image); "
                      f"Ausschnitt mit {res} µm/px")
        m.add(**GEMEINSAM, staging_datei=str(out), modalitaet=modalitaet, patient=patient,
              befund_kurz=e["befund_kurz"], titel=e["titel"], diagnose=e["diagnose"],
              beschreibung=e["beschreibung"], lernhinweise=e["lernhinweise"],
              label_original=e["label"], original_id=oid, original_url=img_url(e["name"]),
              bearbeitung=(f"Ausschnitt (Crop {w} × {h} px) aus Pyramidenebene {lv}, ohne Skalierung und "
                           "ohne Farbänderung; JPEG-Neukodierung (Qualität 92)"),
              hinweise=basis_hinweis)
        print("ok", out.name, arr.shape, flush=True)

        if e.get("markiert"):
            img = umriss(Image.fromarray(arr), annotation(e["name"]), f, dx=x0, dy=y0,
                         farbe=(0, 190, 60), breite=4)
            out_m = STAGE / f"{stem}_markiert.png"
            kt.save_png(img, out_m, max_side=None)
            m.add(**GEMEINSAM, staging_datei=str(out_m), modalitaet=modalitaet, patient=patient,
                  befund_kurz=e["befund_kurz"] + "-markiert",
                  titel=e["titel"].replace(" – Übersicht (HE)", " – Übersicht mit markierter Tumorgrenze (HE)"),
                  diagnose=e["diagnose"],
                  beschreibung=("Gleicher Ausschnitt wie das unmarkierte Übersichtsbild. Die grüne Linie "
                                "zeigt die Tumorgrenze, wie sie von Pathologen für den Datensatz annotiert "
                                "wurde (übernommen, nicht neu befundet). Sie umfasst den hellen, "
                                "rosa-violetten oberen Bogen des Lymphknotens; die dunkelblauen Säume "
                                "erhaltenen Lymphgewebes unten links und rechts liegen außerhalb. "
                                "Kapsel und perinodales Fettgewebe sind nicht als Tumor annotiert."),
                  lernhinweise=e["lernhinweise"],
                  label_original=e["label"], original_id=oid, original_url=img_url(e["name"]),
                  bearbeitung=(f"Ausschnitt (Crop {w} × {h} px) aus Pyramidenebene {lv}, ohne Skalierung; "
                               "Tumorumriss aus der Datensatz-Annotation (ASAP-XML, Gruppe „Tumor“, "
                               f"{xml_url(e['name'])}) als grüne Linie (4 px) eingezeichnet; keine "
                               "Beschriftung im Bild; PNG"),
                  hinweise=basis_hinweis.replace("hier als JPEG (Qualität 92) gespeichert", "hier als PNG gespeichert"))
            print("ok", out_m.name, flush=True)
    print(len(m.entries()), "Manifest-Einträge")


# =========================================================================== VIELFALT 15.12.2026
# Nachtrag „Vielfalt“: weitere Beispiele aus ANDEREN Ganzschnitten als der Bestand (tumor_082, normal_108):
#   tumor_075  – Makrometastase (größter Herd laut Annotation 2,31 × 2,65 mm) im linken von zwei Lymphknoten
#   tumor_081  – einzelne kleine Metastase (laut Annotation 0,26 × 0,18 mm, Mikrometastase)
#   normal_150 – zwei tumorfreie Lymphknoten
# CAMELYON16 nennt keine Patientenkennung; ob zwei Schnitte von verschiedenen Personen stammen, ist nicht
# belegbar. Regionen wie oben nur per Range-Request (Schnitt.region), keine ganzen TIFFs.
#   python3 -I CAMELYON.py vielfalt_kandidaten -> VF_KANDIDATEN nach _intern/vf_kand_<nn>_*.jpg,
#        Kontaktbögen _intern/vf_kontakt_<n>.jpg (ID je Kachel), Herdgrößen (Feret-Durchmesser) aus Annotation
#   python3 -I CAMELYON.py vielfalt            -> VF_AUSWAHL als JPEG ins Staging + manifest.jsonl,
#        bei den bestehenden Einträgen nur Feld „vielfalt“ ergänzen (VF_BESTAND)
# Lage der Kandidaten (Level-Koordinaten): Knoten-Begrenzung aus Gewebemaske der Übersicht; Detailmitte
# tumor_075 = Punkt mit größtem Randabstand im größten Tumorpolygon (L0 35257/48982, 0,31 mm zum Rand);
# tumor_081 = Mitte der Polygon-Bounding-Box (L0 41955/41611).
VF_KANDIDATEN: list[tuple] = [
    ("tumor_075", 4, 640, 2170, 1850, 1960),     # 01 linker Knoten mit Makrometastase (ganzer Knoten)
    ("tumor_075", 3, 3140, 5459, 2048, 1536),    # 02 Makrometastase mit Umgebung
    ("tumor_081", 3, 4220, 4433, 2048, 1536),    # 03 Mikrometastase im Knoten (Umgebung)
    ("tumor_081", 2, 9465, 9635, 2048, 1536),    # 04 Mikrometastase, mittlere Vergrößerung
    ("normal_150", 4, 600, 1400, 1420, 1760),    # 05 linker Knoten, tumorfrei
    ("normal_150", 5, 300, 170, 1520, 1450),     # 06 beide Knoten
    ("tumor_075", 0, 34233, 48214, 2048, 1536),  # 07 tief in der Makrometastase
    ("tumor_075", 1, 16604, 23723, 2048, 1536),  # 08 dito, Level 1
    ("tumor_081", 0, 40931, 40843, 2048, 1536),  # 09 Mikrometastase, starke Vergrößerung
    ("tumor_081", 1, 19953, 20038, 2048, 1536),  # 10 Mikrometastase, Level 1
    ("normal_150", 2, 4677, 8408, 2048, 1536),   # 11 linker Knoten: Mark (Markstränge/-sinus)
    ("normal_150", 2, 3439, 7101, 2048, 1536),   # 12 linker Knoten: Hilus mit Gefäßen
    ("normal_150", 2, 6190, 10333, 2048, 1536),  # 13 linker Knoten: Rinde rechts unten mit Kapsel
    ("normal_150", 2, 2408, 6207, 2048, 1536),   # 14 linker Knoten: Rinde links oben mit Kapsel
    ("normal_150", 5, 1080, 190, 710, 1410),     # 15 rechter Knoten (Suche nach Follikeln)
]


def _feret_mm(xy: np.ndarray, mpp0: float) -> float:
    """Größter Durchmesser eines Polygons (Level-0-Punkte) in mm."""
    p = xy[:: max(1, len(xy) // 400)]
    d = np.sqrt(((p[:, None, :] - p[None, :, :]) ** 2).sum(-1))
    return float(d.max()) * mpp0 / 1000


def vielfalt_kandidaten(nur: list[int] | None = None):
    pfade, ids = [], []
    for i, (name, lv, x0, y0, w, h) in enumerate(VF_KANDIDATEN, start=1):
        out = INTERN / f"vf_kand_{i:02d}_{name}_L{lv}_{x0}_{y0}.jpg"
        if nur is None or i in nur:
            s = schnitt(name)
            Image.fromarray(s.region(lv, x0, y0, w, h)).save(out, quality=90)
            print(out.name, f"{s.mpp(lv):.3f} µm/px", f"Bildfeld {w * s.mpp(lv) / 1000:.2f} × {h * s.mpp(lv) / 1000:.2f} mm",
                  "Scanner:", "Hamamatsu" if "Hamamatsu" in (s.levels[0].description or "") else "?", flush=True)
        pfade.append(out); ids.append(f"{i:02d} {name} L{lv}")
    for name in ("tumor_075", "tumor_081"):
        tum = sorted([a for a in annotation(name) if a["gruppe"] == "Tumor"], key=lambda a: -flaeche(a["xy"]))
        print(name, "größter Herd: Feret", f"{_feret_mm(tum[0]['xy'], schnitt(name).mpp0):.2f} mm,",
              f"Fläche {flaeche(tum[0]['xy']) * schnitt(name).mpp0 ** 2 / 1e6:.3f} mm²; Herde gesamt {len(tum)}")
    kt.contact_sheet(pfade[:6], INTERN / "vf_kontakt_1.jpg", cols=3, cell=330, labels=ids[:6])
    kt.contact_sheet(pfade[6:10], INTERN / "vf_kontakt_2.jpg", cols=2, cell=480, labels=ids[6:10])
    if len(pfade) > 10:
        kt.contact_sheet(pfade[10:], INTERN / "vf_kontakt_3.jpg", cols=3, cell=330, labels=ids[10:])


_PATIENT_HINWEIS = " Anderer Ganzschnitt als die Bestandsbilder (tumor_082/normal_108); CAMELYON16 gibt keine Patientenkennung an."
_KONTAKT = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"
VF_AUSWAHL = [  # nach Sichtung von _intern/vf_kontakt_1–3.jpg und Einzelansichten _intern/ansicht_*.jpg
    dict(name="tumor_075", level=4, box=(640, 2170, 1850, 1960), geprueft=GEMEINSAM["geprueft"],
         befund_kurz="Makrometastase-Uebersicht",
         titel="Sentinel-Lymphknoten mit Makrometastase am verfetteten Hilus – Übersicht (HE)",
         diagnose="Lymphknotenmetastase eines Mammakarzinoms (Makrometastase, > 2 mm)",
         label="tumor (Schnitt mit Metastase; Annotation Gruppe „Tumor“, 29 Herde, größter 2,31 × 2,65 mm)",
         beschreibung="Übersicht eines nierenförmig gebogenen Lymphknotens mit dünner Kapsel im perinodalen "
         "Fettgewebe. Erhaltenes lymphatisches Gewebe bildet einen breiten, dunkelblauen Saum am linken und unteren "
         "Rand; darin sind mehrere rundliche Lymphfollikel abgrenzbar. Die Mitte nimmt ein großer, verfetteter Hilus "
         "ein (Fettgewebe mit zarten Septen). Im rechten Knotenanteil liegt zum Hilus hin ein unregelmäßig begrenztes, "
         "blasser rosa-violettes Areal zwischen zahlreichen Fettvakuolen – laut Datensatz-Annotation der größte "
         "Metastasenherd. Rechts oben zieht faserreiches, rosafarbenes Bindegewebe aus dem Knoten heraus.",
         lernhinweise="Metastasen fallen in der Übersicht als hellere, eosinophilere Areale auf, die das dunkelblaue "
         "Lymphgewebe verdrängen. Eine Hilusverfettung (Lipomatose) ist häufig und harmlos, kann Tumorherde aber "
         "zwischen Fettzellen verstecken. Makrometastase: größter zusammenhängender Herd > 2 mm.",
         vielfalt="Anderer Schnitt als tumor_082: Die Metastase ersetzt den Knoten nicht kompakt, sondern liegt "
         "unregelmäßig zwischen Fettgewebe am verfetteten Hilus; der Knoten zeigt daneben noch viel Lymphgewebe mit "
         "Follikeln. Laut Annotation insgesamt 29 Herde, kleinere davon im zweiten Lymphknoten (nicht im Bild).",
         hinweis="Größter annotierter Herd ca. 2,31 × 2,65 mm (größter Durchmesser ca. 2,6 mm, aus der "
         "Pathologen-Annotation berechnet). Der Objektträger enthält zwei Lymphknoten; gezeigt ist der linke."),
    dict(name="tumor_075", level=1, box=(16604, 23723, 2048, 1536), geprueft=GEMEINSAM["geprueft"],
         befund_kurz="Tumorzellnester-Fettgewebe",
         titel="Makrometastase eines Mammakarzinoms – drüsenbildende Tumorzellnester zwischen Fettzellen "
         "(HE, mittlere bis starke Vergrößerung)",
         diagnose="Lymphknotenmetastase eines Mammakarzinoms (Makrometastase)",
         label="tumor (Ausschnitt um den Punkt mit größtem Randabstand in der annotierten Tumorfläche)",
         beschreibung="Diagonal durch die Bildmitte zieht ein Band aus faserreichem, rosafarbenem (desmoplastischem) "
         "Stroma mit welligen Kollagenfasern. Beidseits davon liegen zwischen großen, optisch leeren Fettzellen "
         "zahlreiche Nester, Stränge und kleine drüsenartige (tubuläre) Strukturen aus Tumorzellen mit vergrößerten, "
         "rund-ovalen, mäßig pleomorphen Kernen und blass eosinophilem Zytoplasma; einzelne Lumina enthalten "
         "eosinophiles Sekret. Auch im Stroma verlaufen schmale Tumorzellstränge. Am linken Bildrand liegt ein "
         "kleiner Rest dicht gepackter Lymphozyten.",
         lernhinweise="Drüsenlumina zeigen eine glanduläre Differenzierung (Adenokarzinom); ein lobuläres Karzinom "
         "würde eher diskohäsive Einzelzellen oder Zellreihen bilden. Der Primärtumortyp ist im Datensatz nicht "
         "angegeben. Tumor zwischen Fettzellen ist hier Teil des verfetteten Hilus – eine extranodale Ausbreitung "
         "lässt sich nur in der Übersicht mit Kapselbezug beurteilen.",
         vielfalt="Anderes Wachstumsmuster als tumor_082 (dort kompakte Nester im Stroma): drüsenbildende Nester und "
         "Stränge, die zwischen Fettzellen und in ein Stromaband infiltrieren; Zwischenvergrößerung (Level 1).",
         hinweis=""),
    dict(name="tumor_081", level=2, box=(9465, 10035, 2048, 1536),
         geprueft="Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung; Ausschnitt danach um 0,36 mm nach unten "
         "verschoben, Endfassung per Kontaktbogen geprüft), ärztliche Freigabe empfohlen",
         befund_kurz="Mikrometastase-subkapsulaer",
         titel="Mikrometastase im Randsinus eines Sentinel-Lymphknotens – Suchbild (HE, mittlere Vergrößerung)",
         diagnose="Lymphknotenmetastase eines Mammakarzinoms (Mikrometastase, > 0,2–2 mm)",
         label="tumor (Schnitt mit Metastase; einziger annotierter Herd 0,26 × 0,18 mm)",
         beschreibung="Oben verläuft die wellige, rosafarbene Lymphknotenkapsel, darüber (vor allem links) ein "
         "schmaler Streifen leerer Objektträger. Darunter folgt die Rinde mit dicht gelagerten, dunkelblauen Lymphozyten und zarten Gefäßen. "
         "Knapp unter der Kapsel, im oberen Bildviertel etwa in der Bildmitte, liegt im Randsinus ein kleines, rundes, blass "
         "rosafarbenes Nest großer Zellen – laut Datensatz-Annotation der einzige Metastasenherd dieses Schnitts "
         "(ca. 0,26 × 0,18 mm). Direkt darunter ein weißer Gewebeeinriss; zwei dunkle, senkrechte Linien sind "
         "Gewebefalten (Schneideartefakt).",
         lernhinweise="Mikrometastase: größter Herd > 0,2 bis 2 mm (pN1mi); ≤ 0,2 mm bzw. < 200 Zellen = isolierte "
         "Tumorzellen (pN0(i+)). Kleine Herde liegen typischerweise zuerst im subkapsulären Randsinus, wo die "
         "zuführende Lymphe ankommt – den Randsinus deshalb systematisch absuchen; Zytokeratin-Färbung hilft.",
         vielfalt="Gegenstück zu den großen Metastasen (tumor_082, tumor_075): einziger winziger Herd eines anderen "
         "Schnitts, bei mittlerer Vergrößerung leicht zu übersehen (Suchbild); typische Lage im Randsinus.",
         hinweis="Herdgröße aus der Pathologen-Annotation berechnet (größter Durchmesser ca. 0,28 mm); die Einordnung "
         "als Mikrometastase ist daraus abgeleitet (kein eigenes Datensatz-Label)."),
    dict(name="tumor_081", level=0, box=(40931, 40843, 2048, 1536), geprueft=GEMEINSAM["geprueft"],
         befund_kurz="Mikrometastase-Randsinus",
         titel="Mikrometastase eines Mammakarzinoms – Tumorzellnest im Randsinus unter der Kapsel "
         "(HE, starke Vergrößerung)",
         diagnose="Lymphknotenmetastase eines Mammakarzinoms (Mikrometastase, > 0,2–2 mm)",
         label="tumor (Ausschnitt um den einzigen annotierten Herd, 0,26 × 0,18 mm)",
         beschreibung="Oben die faserreiche, rosafarbene Kapsel, darunter der Randsinus mit locker liegenden Zellen. "
         "Rechts der Mitte liegt ein scharf begrenztes, kohäsives Nest aus mehreren Dutzend großen Tumorzellen mit "
         "runden, bläschenförmigen Kernen, deutlichen Nukleolen, blass eosinophilem Zytoplasma und erkennbaren "
         "Zellgrenzen. Links davon im Sinus kleinere Gruppen und einzelne große Zellen ähnlichen Aspekts. Ringsum "
         "dicht gepackte kleine Lymphozyten mit runden, dunklen Kernen, vereinzelt braunes Pigment. Unten ein weißer "
         "Gewebeeinriss und eine dunkle, gefaltete Gewebeplatte (Schneideartefakt).",
         lernhinweise="Tumorzellen sind deutlich größer als Lymphozyten und liegen kohäsiv mit scharfen Zellgrenzen. "
         "Sinushistiozyten liegen dagegen locker und haben kleinere, ovale bis nierenförmige Kerne ohne große "
         "Nukleolen; im Zweifel klärt eine Zytokeratin-Färbung.",
         vielfalt="Starke Vergrößerung eines sehr kleinen Herdes direkt unter der Kapsel – der Bestand zeigt nur "
         "Ausschnitte aus einer großen Metastase (tumor_082).",
         hinweis="Gewebefalte und Riss am Unterrand sind Schneideartefakte."),
    dict(name="normal_150", level=4, box=(600, 1400, 1420, 1760), geprueft=GEMEINSAM["geprueft"],
         befund_kurz="Lymphknoten-normal-Uebersicht",
         titel="Lymphknoten ohne Metastase – Übersicht mit Trabekeln, Hilus und Mark (HE)",
         diagnose="Lymphknoten ohne Metastase (tumorfrei)",
         label="normal (Schnitt ohne Metastase)",
         beschreibung="Übersicht eines großen, ovalen Lymphknotens mit dünner, rosafarbener Kapsel, umgeben von "
         "lockerem perinodalem Fettgewebe mit einzelnen Gefäßen (vor allem links). Das Parenchym ist dicht und "
         "dunkelblau; zarte bindegewebige Septen (Trabekel) gliedern es in Läppchen, Follikel sind bei dieser "
         "Vergrößerung nur undeutlich abgrenzbar. Im oberen Zentrum liegt der Hilusbereich mit rosafarbenem "
         "Bindegewebe, blutgefüllten Gefäßen und Fettvakuolen, darunter ein helleres, netzartiges Mark. Oben rechts "
         "schmale Gewebeeinrisse; am rechten und unteren Bildrand kleine abgetrennte Gewebefragmente.",
         lernhinweise="Ein tumorfreier Lymphknoten zeigt eine gleichmäßige, dunkelblaue Grundstruktur ohne blasse, "
         "kohäsive Fremdzellareale. Helles Mark (Sinus mit Histiozyten) und Hilusverfettung sind normal und dürfen "
         "nicht als Metastase fehlgedeutet werden.",
         vielfalt="Anderer tumorfreier Schnitt als normal_108: größerer, durch Trabekel gelappter Knoten mit deutlichem "
         "Hilus und hellem Mark, Follikel weniger ausgeprägt. Der Objektträger enthält einen zweiten tumorfreien "
         "Lymphknoten (nicht im Bild).",
         hinweis=""),
    dict(name="normal_150", level=2, box=(4677, 8408, 2048, 1536), geprueft=GEMEINSAM["geprueft"],
         befund_kurz="Lymphknoten-Mark",
         titel="Lymphknotenmark mit Marksträngen, Sinushistiozyten und Trabekeln (HE, mittlere Vergrößerung)",
         diagnose="Lymphknoten ohne Metastase (tumorfrei)",
         label="normal (Schnitt ohne Metastase)",
         beschreibung="Linke Bildhälfte: Mark mit dunkelblauen, gewundenen Marksträngen aus dicht liegenden "
         "Lymphozyten, dazwischen hellere, rosafarbene Marksinus mit locker gelagerten, blass eosinophilen Zellen "
         "(Sinushistiozyten). Mehrere rosafarbene, kollagenreiche Trabekel mit Gefäßen durchziehen das Bild, "
         "vereinzelt kleine Fettvakuolen. Die rechte Bildhälfte nimmt gleichförmig dichtes lymphatisches Gewebe ein, "
         "unten rechts begrenzt von einem bindegewebigen Septum mit einigen Fettzellen. Rechts der Mitte ein "
         "unscharfer dunkler Fleck (Staub- oder Fokusartefakt), oben rechts ein kleiner Gewebeeinriss.",
         lernhinweise="Fallstrick: Blasse Zellansammlungen in den Sinus (Sinushistiozytose) können bei schwacher "
         "Vergrößerung an Metastasen erinnern. Histiozyten liegen aber locker, haben kleine, ovale bis nierenförmige "
         "Kerne und reichlich Zytoplasma; Tumorzellen bilden kohäsive Verbände mit großen, atypischen Kernen.",
         vielfalt="Zeigt das Mark (Markstränge und Sinus) eines anderen tumorfreien Schnitts – der Bestand (normal_108) "
         "zeigt Rinde und Kapsel; Vergleichsbild zum Randsinus-Herd in tumor_081.",
         hinweis="Dunkler Fleck rechts der Mitte ist ein Artefakt (kein Gewebebefund)."),
]

VF_BESTAND = {  # Staging-Dateiname -> Feld „vielfalt“ der bestehenden Einträge (sonst nichts ändern)
    "CAMELYON_tumor_082_Lymphknotenmetastase-Uebersicht.jpg":
        "Typischer Fall: Makrometastase (ca. 3,6 × 2,8 mm), die den größten Teil des Lymphknotens ersetzt; "
        "Übersicht bei schwacher Vergrößerung.",
    "CAMELYON_tumor_082_Lymphknotenmetastase-Uebersicht_markiert.png":
        "Gleicher Ausschnitt wie die Übersicht von tumor_082, mit Tumorgrenze aus der Annotation – zum Einüben "
        "der Abgrenzung von Tumor und Lymphgewebe.",
    "CAMELYON_tumor_082_Lymphknotenmetastase-Grenzzone.jpg":
        "Grenze zwischen Metastase und erhaltenem Lymphgewebe (tumor_082) bei mittlerer Vergrößerung: Kapsel, "
        "Tumornester im Stroma, Lymphozyten.",
    "CAMELYON_tumor_082_Tumorzellen-Lymphozyten.jpg":
        "Starke Vergrößerung aus tumor_082: direkter Größenvergleich von Tumorzellen und Lymphozyten; leicht unscharf.",
    "CAMELYON_tumor_082_Tumorzellnester-Stroma.jpg":
        "Starke Vergrößerung aus tumor_082: kleine, kompakte Tumorzellnester mit Retraktionsspalten in dichtem "
        "desmoplastischem Stroma.",
    "CAMELYON_normal_108_Lymphknoten-normal-Uebersicht.jpg":
        "Typischer tumorfreier Lymphknoten mit zahlreichen Rindenfollikeln (Übersicht).",
    "CAMELYON_normal_108_Lymphknoten-Rinde.jpg":
        "Rinde mit Kapsel, Follikel und pigmentbeladenen Sinusmakrophagen bei mittlerer Vergrößerung.",
}


def vielfalt():
    m = kt.Manifest(KEY)
    neu = []
    for e in VF_AUSWAHL:
        s = schnitt(e["name"])
        lv = e["level"]
        x0, y0, w, h = e["box"]
        assert max(w, h) <= 2048
        arr = s.region(lv, x0, y0, w, h)
        mpp, f = s.mpp(lv), s.faktor(lv)
        scanner = "Hamamatsu" if "Hamamatsu" in (s.levels[0].description or "") else "unbekannt"
        out = STAGE / f"CAMELYON_{e['name']}_{kt.slug(e['befund_kurz'])}.jpg"
        Image.fromarray(arr).save(out, quality=92)
        feld = f"{w * mpp / 1000:.2f} × {h * mpp / 1000:.2f} mm".replace(".", ",")
        res = f"{mpp:.3f}".replace(".", ",")
        oid = (f"{e['name']} (Pyramidenebene {lv}, x={x0}–{x0 + w}, y={y0}–{y0 + h}; "
               f"Level 0: x={round(x0 * f)}, y={round(y0 * f)})")
        patient = ("unbekannt (anonymisiert; Patient/in mit Mammakarzinom, Sentinel-Lymphknoten"
                   + (" mit Metastase)" if e["name"].startswith("tumor") else " ohne Metastase)"))
        hinweise = (f"Ausschnitt aus Pyramidenebene {lv} des Ganzschnitts ({res} µm/px, Bildfeld ca. {feld}); "
                    "Pixel nicht skaliert. Quelle: JPEG-komprimierte 512-px-Kacheln, hier als JPEG (Qualität 92) "
                    f"gespeichert. Scanner {scanner} (Level 0: {str(round(s.mpp0, 3)).replace('.', ',')} µm/px). "
                    f"Herkunft und Metastasenstatus laut Datensatz (Dateiname {e['name']}).")
        hinweise += (" " + e["hinweis"] if e["hinweis"] else "") + _PATIENT_HINWEIS
        m.add(**dict(GEMEINSAM, geprueft=e["geprueft"]), staging_datei=str(out),
              modalitaet=("Histologie, HE-Färbung, digitalisierter Ganzschnitt (Whole-Slide-Image); "
                          f"Ausschnitt mit {res} µm/px"),
              patient=patient, befund_kurz=e["befund_kurz"], titel=e["titel"], diagnose=e["diagnose"],
              beschreibung=e["beschreibung"], lernhinweise=e["lernhinweise"], label_original=e["label"],
              original_id=oid, original_url=img_url(e["name"]),
              bearbeitung=(f"Ausschnitt (Crop {w} × {h} px) aus Pyramidenebene {lv}, ohne Skalierung und "
                           "ohne Farbänderung; JPEG-Neukodierung (Qualität 92)"),
              hinweise=hinweise, vielfalt=e["vielfalt"])
        neu.append(out)
        print("ok", out.name, arr.shape, flush=True)
    rows = m.entries()  # bestehende Einträge: nur Feld „vielfalt“ ergänzen (Reihenfolge bleibt)
    for r in rows:
        name = r["staging_datei"].rsplit("/", 1)[-1]
        if name in VF_BESTAND:
            r["vielfalt"] = VF_BESTAND[name]
    m.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    kt.contact_sheet(neu, INTERN / "vf_kontakt_final.jpg", cols=3, cell=330, labels=[p.stem[9:] for p in neu])
    print(len(rows), "Manifest-Einträge")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("schritt", choices=["erkunden", "erkunden_normal", "ausschnitte", "finalisieren",
                                        "vielfalt_kandidaten", "vielfalt"])
    ap.add_argument("--nur", default="", help="nur diese Kandidatennummern neu rendern, z. B. 11,12")
    a = ap.parse_args()
    {"erkunden": erkunden, "erkunden_normal": erkunden_normal, "ausschnitte": ausschnitte,
     # „finalisieren“ schreibt die Bestandseinträge neu (ohne „vielfalt“) – danach VIELFALT wieder anwenden
     "finalisieren": lambda: (finalisieren(), vielfalt()), "vielfalt": vielfalt,
     "vielfalt_kandidaten": lambda: vielfalt_kandidaten([int(i) for i in a.nur.split(",")] if a.nur else None),
     }[a.schritt]()
