#!/usr/bin/env python3
"""Visible Human Project (U.S. National Library of Medicine) – Kryoschnitte und CT/MRT.

Quelle: https://data.lhncbc.nlm.nih.gov/public/Visible-Human/  (Verzeichnisseiten index.html)
  Male-Images/PNG_format/<region>/a_vmNNNN.png            Kryoschnitt Mann (24 bit, 1-mm-Raster)
  Female-Images/PNG_format/<region>/avfNNNN[abc].png      Kryoschnitt Frau (0,33-mm-Raster)
  <Male|Female>-Images/PNG_format/radiological/normalCT/  CT des unfixierten Körpers (16 bit)
  <Male|Female>-Images/PNG_format/radiological/frozenCT/  CT des gefrorenen Körpers (nur Mann)
  <Male|Female>-Images/PNG_format/radiological/mri/       MRT (T1 = ...1.png, T2 = ...t.png, PD = ...p.png)
  zu jeder CT/MRT-Datei ein Header-Text (…Headers/<name>.txt) mit Pixelgröße und Schichtlage.
Die Dateinummer NNNN ist bei den Kryoschnitten die Schichtposition in mm (1001 = Scheitel).

Lizenz: Jede README der Bilddaten (z. B. Male-Images/README, …/radiological/normalCT/README):
  „Image data usage is approved in accordance with the conditions as stated in the NLM Terms
   and Conditions at https://www.nlm.nih.gov/databases/download/terms_and_conditions.html“
  Pflicht: Namensnennung „Courtesy of the U.S. National Library of Medicine“, keine Andeutung
  einer Billigung durch die NLM; Weitergebende sollen aktuelle Daten nutzen bzw. darauf hinweisen.

Ablauf (Downloads gelten als nicht vertrauenswürdig -> immer ``python3 -I``):
    python3 -I VisibleHuman.py liste        # Dateilisten der benötigten Verzeichnisse -> raw/VisibleHuman/listen.json
    python3 -I VisibleHuman.py kandidaten   # Kryoschnitt-Kandidaten je Schlüsselhöhe + Kontaktbögen (_intern)
    python3 -I VisibleHuman.py render       # finale Bilder (BILDER unten) + manifest.jsonl
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

KEY = "VisibleHuman"
BASE = "https://data.lhncbc.nlm.nih.gov/public/Visible-Human/"
RAW = kt.raw_dir(KEY)
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"
LISTEN = RAW / "listen.json"

REGIONEN = ["head", "thorax", "abdomen", "pelvis", "thighs", "legs"]
VERZ = ([f"Male-Images/PNG_format/{r}/" for r in REGIONEN]
        + [f"Female-Images/PNG_format/{r}/" for r in REGIONEN]
        + [f"{g}-Images/PNG_format/radiological/{t}/" for g in ("Male", "Female") for t in ("normalCT", "mri")]
        + ["Male-Images/PNG_format/radiological/frozenCT/"])


# --------------------------------------------------------------------------- Listen und URLs
def cmd_liste():
    out = {}
    for d in VERZ:
        r = kt._sess().get(BASE + d + "index.html", timeout=60)
        r.raise_for_status()
        out[d] = [n for h, n in re.findall(r"<a href='([^']+)'>([^<]+)</a>", r.text) if not h.endswith("/index.html")]
        print(d, len(out[d]), flush=True)
    LISTEN.write_text(json.dumps(out))


def listen():
    if not LISTEN.exists():
        cmd_liste()
    return json.loads(LISTEN.read_text())


def finde(name: str) -> str:
    """Relativer Pfad (Verzeichnis + Dateiname) einer Datei laut Verzeichnislisten."""
    for d, namen in listen().items():
        if name in namen:
            return d + name
    raise FileNotFoundError(name)


def kryo_name(geschlecht: str, nr: int, sub: str = "a") -> str:
    return f"a_vm{nr}.png" if geschlecht == "m" else f"avf{nr}{sub}.png"


def hole(relpfad: str) -> Path:
    """Lädt eine Datei (bzw. den zugehörigen Header) nach raw/VisibleHuman/<relpfad>."""
    ziel = RAW / relpfad.replace(" ", "_")
    return kt.download(BASE + relpfad, ziel, timeout=300)


# --------------------------------------------------------------------------- Kandidaten
# Grobe Schlüsselhöhen (Schichtnummer = mm ab Scheitel), je 2–3 Kandidaten zur Sichtprüfung
KANDIDATEN = {
    "m": {"kopf": [1070, 1085, 1100], "hals": [1230, 1250, 1265], "thorax": [1390, 1410, 1430],
          "oberbauch": [1520, 1545, 1570], "becken": [1800, 1825, 1850], "knie": [2380, 2400, 2420]},
    "w": {"thorax": [1370, 1395], "becken": [1745, 1770, 1790]},
}


def vorschau(p: Path, breite: int = 1024) -> Path:
    """Verkleinerte JPEG-Ansicht in _intern (zur Sichtprüfung)."""
    INTERN.mkdir(parents=True, exist_ok=True)
    out = INTERN / (p.stem + "_v.jpg")
    if not out.exists():
        im = Image.open(p).convert("RGB")
        im.thumbnail((breite, breite))
        im.save(out, quality=88)
    return out


def cmd_kandidaten():
    from concurrent.futures import ThreadPoolExecutor
    jobs = [(g, h, nr) for g, hoehen in KANDIDATEN.items() for h, nrs in hoehen.items() for nr in nrs]
    with ThreadPoolExecutor(3) as ex:
        pfade = list(ex.map(lambda j: hole(finde(kryo_name(j[0], j[2]))), jobs))
    vs = [vorschau(p) for p in pfade]
    labels = [f"{g} {h} {nr}" for g, h, nr in jobs]
    for i in range(0, len(vs), 12):
        kt.contact_sheet(vs[i:i + 12], INTERN / f"k_kandidaten_{i // 12 + 1}.jpg", cols=4, cell=330,
                         labels=labels[i:i + 12])
    print("ok", len(vs), flush=True)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] in ("liste", "kandidaten"):
    {"liste": cmd_liste, "kandidaten": cmd_kandidaten}[sys.argv[1]]()


# --------------------------------------------------------------------------- Laden und Darstellen
def radiologie_pfad(geschlecht: str, art: str, nr: int, seq: str = "") -> tuple[str, str]:
    """(Bild, Header) relativ zu BASE. art: normalCT | mri | frozenCT; seq bei MRT: t (T1), 1 (T2), p (PD)."""
    g = "Male" if geschlecht == "m" else "Female"
    k = "vm" if geschlecht == "m" else "vf"
    d = f"{g}-Images/PNG_format/radiological/"
    if art == "mri":
        return d + f"mri/m{k}{nr}{seq}.png", d + f"mriHeaders/m{k}{nr}{seq}.txt"
    hdr = f"c{k}{nr}f.txt" if geschlecht == "m" else f"c_vf{nr}.txt"
    return d + f"{art}/c{k}{nr}f.png", d + f"{art}Headers/{hdr}"


def header(relpfad: str) -> dict:
    """GE-Header (Textfassung) -> {Schlüssel: Wert} (nur einfache 'Schlüssel....: Wert'-Zeilen)."""
    out = {}
    for z in hole(relpfad).read_text(errors="replace").splitlines():
        m = re.match(r"\s*(.+?)\.{2,}\s*:\s*(.*)$", z)
        if m:
            out.setdefault(m.group(1).strip(), m.group(2).strip())
    return out


def naechste(geschlecht: str, art: str, nr: int, seq: str = "") -> int:
    """Nächstgelegene vorhandene CT/MRT-Schichtnummer."""
    g = "Male" if geschlecht == "m" else "Female"
    namen = listen()[f"{g}-Images/PNG_format/radiological/{art}/"]
    pat = re.compile(r"^c v[mf](\d{4})f\.png$".replace(" ", "") if art != "mri" else rf"^mv[mf](\d{{4}}){re.escape(seq)}\.png$")
    nrs = [int(m.group(1)) for n in namen if (m := pat.match(n))]
    return min(nrs, key=lambda x: abs(x - nr))


def kryo_box(rgb: np.ndarray, rand: float = 0.025, n_komp: int | None = None):
    """Bounding-Box des Gewebes (rötlich/gelblich, nicht blaues Einbettmedium); unterer Bildrand
    (Graukeil, Farbkarte, handschriftliche Schichtnummer) wird ignoriert."""
    from skimage.measure import label, regionprops
    r, g, b = [rgb[..., i].astype(np.int16) for i in range(3)]
    m = (r > b + 25) & (r > 50)
    h, w = m.shape
    m[int(h * 0.83):] = False
    lab = label(m)
    regs = [p for p in regionprops(lab) if p.area > 0.0004 * h * w]
    if n_komp:
        regs = sorted(regs, key=lambda p: -p.area)[:n_komp]
    y0 = min(p.bbox[0] for p in regs); x0 = min(p.bbox[1] for p in regs)
    y1 = max(p.bbox[2] for p in regs); x1 = max(p.bbox[3] for p in regs)
    ry, rx = int(rand * h), int(rand * w)
    return max(0, y0 - ry), min(h, y1 + ry), max(0, x0 - rx), min(w, x1 + rx)


def kryo_bild(geschlecht: str, nr: int, sub: str = "a", n_komp: int | None = None):
    """Kryoschnitt: auf den Körper zugeschnitten, vertikal gespiegelt (Original: Blick von kranial,
    ventral unten) -> Blick von kaudal, ventral oben, Patient rechts = Bild links."""
    rel = finde(kryo_name(geschlecht, nr, sub))
    a = np.asarray(Image.open(hole(rel)).convert("RGB"))
    y0, y1, x0, x1 = kryo_box(a, n_komp=n_komp)
    aus = a[y0:y1, x0:x1][::-1]
    return Image.fromarray(np.ascontiguousarray(aus)), rel, (a.shape[1], a.shape[0]), (x0, y0, x1, y1)


def ct_bild(geschlecht: str, nr: int, L: int, W: int, art: str = "normalCT", faktor: int = 2, n_komp: int = 1):
    from skimage.measure import label
    rel, hrel = radiologie_pfad(geschlecht, art, nr)
    hu = np.asarray(Image.open(hole(rel))).astype(np.float32) - 1024.0
    hd = header(hrel)
    m = hu > -500
    lab = label(m)
    groessen = np.bincount(lab.ravel())[1:]
    gr = np.argsort(groessen)[::-1][:n_komp] + 1
    ys, xs = np.where(np.isin(lab, gr))
    r = 8
    y0, y1 = max(0, ys.min() - r), min(hu.shape[0], ys.max() + r + 1)
    x0, x1 = max(0, xs.min() - r), min(hu.shape[1], xs.max() + r + 1)
    g = kt.window(hu[y0:y1, x0:x1], L, W)
    img = Image.fromarray(g).resize((g.shape[1] * faktor, g.shape[0] * faktor), Image.LANCZOS)
    return img, rel, hrel, hd, (x0, y0, x1, y1)


def mr_bild(geschlecht: str, nr: int, seq: str, faktor: int = 4):
    rel, hrel = radiologie_pfad(geschlecht, "mri", nr, seq)
    a = np.asarray(Image.open(hole(rel))).astype(np.float32)
    hd = header(hrel)
    gew = a[a > 0.1 * np.percentile(a, 99)]
    lo, hi = np.percentile(gew, 0.5), np.percentile(gew, 99.5)
    g = (np.clip((a - lo) / (hi - lo), 0, 1) * 255 + 0.5).astype(np.uint8)
    ys, xs = np.where(a > 0.1 * np.percentile(a, 99))
    r = 6
    y0, y1 = max(0, ys.min() - r), min(a.shape[0], ys.max() + r + 1)
    x0, x1 = max(0, xs.min() - r), min(a.shape[1], xs.max() + r + 1)
    g = g[y0:y1, x0:x1]
    img = Image.fromarray(g).resize((g.shape[1] * faktor, g.shape[0] * faktor), Image.LANCZOS)
    return img, rel, hrel, hd, (x0, y0, x1, y1)


def cmd_paare():
    """Vergleichs-Komposita Kryoschnitt <-> CT/MRT zur Auswahl der passenden Schichten (nur _intern)."""
    def zeile(bilder, h=300):
        bs = [b.convert("RGB").resize((round(b.width * h / b.height), h)) for b in bilder]
        out = Image.new("RGB", (sum(b.width for b in bs) + 6 * len(bs), h), "white")
        x = 0
        for b in bs:
            out.paste(b, (x, 0)); x += b.width + 6
        return out

    def bogen(zeilen, name):
        w = max(z.width for z in zeilen)
        out = Image.new("RGB", (w, sum(z.height + 6 for z in zeilen)), "white")
        y = 0
        for z in zeilen:
            out.paste(z, (0, y)); y += z.height + 6
        out.thumbnail((1500, 1500)); out.save(INTERN / name, quality=85)
        print(name, out.size, flush=True)

    k = lambda g, n, s="a": kryo_bild(g, n, s)[0]  # noqa: E731
    c = lambda g, n, L=40, W=400: ct_bild(g, naechste(g, "normalCT", n), L, W)[0]  # noqa: E731
    m = lambda n, s: mr_bild("m", naechste("m", "mri", n, s), s)[0]  # noqa: E731
    bogen([zeile([k("m", 1085), m(1085, "t"), m(1085, "1")]),
           zeile([k("m", 1250), c("m", 1250), k("m", 1265), c("m", 1265)])], "p_kopf_hals.jpg")
    bogen([zeile([k("m", 1430), c("m", 1430)]), zeile([k("m", 1570), c("m", 1570)])], "p_thorax_bauch.jpg")
    bogen([zeile([k("m", 1850), c("m", 1850)]), zeile([k("m", 2440), k("m", 2455), k("m", 2470)])], "p_becken_knie.jpg")
    bogen([zeile([k("w", 1395), c("w", 1395)]), zeile([k("w", 1770), c("w", 1770), k("w", 1790), c("w", 1790)])],
          "p_frau.jpg")


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "paare":
    cmd_paare()


# =========================================================================== Finale Auswahl
# Schicht = Dateinummer (mm ab Scheitel). Kryoschnitt und CT/MRT derselben Nummer zeigen dieselbe Höhe
# (visuell geprüft: Hals 1265 beide mit linkem Humeruskopf, Oberbauch 1570 beide mit Gallenblase).
# Das männliche Kniegelenk fehlt in den Kryoschnitten (Blockgrenze: 2420 distaler Oberschenkel,
# 2500 Unterschenkel, 2440 abweichender Bildausschnitt) und im Normal-CT (Lücke 2263–2688) -> Knie der Frau.
BILDER = [
    dict(id="m1085_kopf_kryo", g="m", art="kryo", nr=1085, region="kopf"),
    dict(id="m1085_kopf_mrt_t2", g="m", art="mri", nr=1085, seq="1", region="kopf"),
    dict(id="m1265_hals_kryo", g="m", art="kryo", nr=1265, region="hals"),
    dict(id="m1265_hals_ct", g="m", art="ct", nr=1265, fenster=(40, 400), region="hals"),
    dict(id="m1430_thorax_kryo", g="m", art="kryo", nr=1430, region="thorax"),
    dict(id="m1430_thorax_ct", g="m", art="ct", nr=1430, fenster=(40, 400), region="thorax"),
    dict(id="m1570_oberbauch_kryo", g="m", art="kryo", nr=1570, region="oberbauch"),
    dict(id="m1570_oberbauch_ct", g="m", art="ct", nr=1570, fenster=(40, 400), region="oberbauch"),
    dict(id="m1880_becken_kryo", g="m", art="kryo", nr=1880, region="becken"),
    dict(id="m1880_becken_ct", g="m", art="ct", nr=1880, fenster=(40, 400), region="becken"),
    dict(id="w1395_thorax_kryo", g="w", art="kryo", nr=1395, region="thorax"),
    dict(id="w1840_becken_kryo", g="w", art="kryo", nr=1840, region="becken"),
    dict(id="w1840_becken_ct", g="w", art="ct", nr=1840, fenster=(40, 400), region="becken"),
    dict(id="w2240_knie_kryo", g="w", art="kryo", nr=2240, region="knie", n_komp=2),
    dict(id="w2240_knie_ct", g="w", art="ct", nr=2240, fenster=(40, 400), region="knie", n_komp=2),
]


def render_bild(b):
    """-> (PIL.Image, Bearbeitungstext, Original-Pfad relativ zu BASE, Header-Pfad oder None, Header-dict)"""
    if b["art"] == "kryo":
        img, rel, (w, h), (x0, y0, x1, y1) = kryo_bild(b["g"], b["nr"], n_komp=b.get("n_komp"))
        bearb = (f"Ausschnitt x {x0}–{x1}, y {y0}–{y1} aus dem Originalbild ({w} × {h} px; Einbettmedium, "
                 f"Graukeil/Farbkarte und handschriftliche Schichtnummer entfernt), vertikal gespiegelt "
                 f"(Original: Blick von kranial mit ventral unten -> Blick von kaudal, ventral oben, Patient "
                 f"rechts = Bild links, wie CT/MRT), Originalauflösung, verlustfrei als PNG gespeichert")
        return img, bearb, rel, None, {}
    if b["art"] == "ct":
        nr = naechste(b["g"], "normalCT", b["nr"])
        L, W = b["fenster"]
        img, rel, hrel, hd, (x0, y0, x1, y1) = ct_bild(b["g"], nr, L, W, n_komp=b.get("n_komp", 1))
        bearb = (f"aus 16-bit-Rohdaten (PNG) gerendert: HU = Rohwert − 1024 (laut Header), Fenster W{W}/L{L}, "
                 f"Ausschnitt x {x0}–{x1}, y {y0}–{y1} von 512 × 512 px (Körperkontur), 2-fach vergrößert "
                 f"(Lanczos), Orientierung wie gespeichert (radiologisch: Patient rechts = Bild links), 8-bit-PNG")
        return img, bearb, rel, hrel, hd
    if b["art"] == "mri":
        nr = naechste(b["g"], "mri", b["nr"], b["seq"])
        img, rel, hrel, hd, (x0, y0, x1, y1) = mr_bild(b["g"], nr, b["seq"])
        bearb = (f"aus 16-bit-Rohdaten (PNG) gerendert: Grauwerte linear zwischen 0,5. und 99,5. Perzentil des "
                 f"Gewebesignals, Ausschnitt x {x0}–{x1}, y {y0}–{y1} von 256 × 256 px, 4-fach vergrößert "
                 f"(Lanczos), Orientierung wie gespeichert (radiologisch), 8-bit-PNG")
        return img, bearb, rel, hrel, hd
    raise ValueError(b["art"])


def cmd_vorschau():
    """Rendert alle BILDER nach staging und legt Paar-Ansichten (Kryo | CT/MRT) in _intern ab."""
    paare = {}
    for b in BILDER:
        img, bearb, rel, hrel, hd = render_bild(b)
        p = kt.save_png(img, STAGE / f"VisibleHuman_{b['id']}.png")
        print(p.name, img.size, rel, hd.get("Image location", ""), hd.get("Image pixel size - X", ""),
              hd.get("Slice Thickness (mm)", ""), flush=True)
        paare.setdefault(f"{b['g']}{b['nr']}", []).append(img.convert("RGB"))
    for k, bs in paare.items():
        h = 560
        bs = [x.resize((round(x.width * h / x.height), h), Image.LANCZOS) for x in bs]
        out = Image.new("RGB", (sum(x.width for x in bs) + 8 * (len(bs) - 1), h), "white")
        xx = 0
        for x in bs:
            out.paste(x, (xx, 0)); xx += x.width + 8
        out.thumbnail((1500, 1500)); out.save(INTERN / f"v_{k}.jpg", quality=88)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "vorschau":
    cmd_vorschau()


# =========================================================================== Manifest
LIZENZ = "NLM Terms and Conditions"
LIZENZ_URL = "https://www.nlm.nih.gov/databases/download/terms_and_conditions.html"
DATENSATZ_URL = "https://www.nlm.nih.gov/research/visible/visible_human.html"
ZIT = {"m": ("Spitzer V, Ackerman MJ, Scherzinger AL, Whitlock D. The Visible Human Male: a technical report. "
             "J Am Med Inform Assoc 1996;3(2):118-130. doi:10.1136/jamia.1996.96236280. – U.S. National Library of "
             "Medicine. The Visible Human Project, https://www.nlm.nih.gov/research/visible/visible_human.html"),
       "w": ("Ackerman MJ. The Visible Human Project. Proc IEEE 1998;86(3):504-511. doi:10.1109/5.662875. – U.S. "
             "National Library of Medicine. The Visible Human Project, "
             "https://www.nlm.nih.gov/research/visible/visible_human.html")}
PATIENT = {"m": "männlich, 39 Jahre (Körperspender; Angabe laut NLM-Projektbeschreibung, nicht in den Bilddateien)",
           "w": "weiblich, 59 Jahre (Körperspenderin; Angabe laut NLM-Projektbeschreibung, nicht in den Bilddateien)"}
HINWEIS = ("NLM Terms and Conditions: Namensnennung „Courtesy of the U.S. National Library of Medicine“ erforderlich; "
           "keine Andeutung einer Billigung durch die NLM; Weitergebende sollen die aktuellen Daten der NLM nutzen bzw. "
           "darauf hinweisen. Postmortale Aufnahmen eines Körperspenders (keine Patientendaten): Gewebefarben im "
           "Kryoschnitt durch Gefrieren verändert, lufthaltige Hohlräume erscheinen blau, Lungen luftleer.")
GEPRUEFT = "Ja – Anatomie im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
MOD = {
    "kryo": "Anatomischer Kryoschnitt (Farbfotografie der Schnittfläche des gefrorenen Körpers), axial",
    "ct": "CT axial, nativ, postmortal vor dem Gefrieren, Weichteilfenster W400/L40",
    "mri": "MRT axial, T2-gewichtete Spinecho-Sequenz (TR 5500 ms, TE 102 ms, Schichtdicke 4 mm), postmortal",
}
T = {}
T["m1085_kopf_kryo"] = dict(
    fachgebiet="Anatomie; Neuroanatomie; Radiologie", modalitaet_kurz="Kryoschnitt-Kopf",
    koerperregion="Kopf/Gehirn, Höhe Basalganglien und Capsula interna", befund_kurz="Normalanatomie-Basalganglien",
    titel="Kryoschnitt des Kopfes auf Höhe der Basalganglien (Visible Human, Mann)",
    beschreibung=(
        "Farbfotografie eines axialen Kryoschnitts durch den Kopf des Visible-Human-Mannes (Schicht 1085), Ansicht von "
        "kaudal (ventral oben, Patient rechts = Bild links). Graue Substanz bräunlich, Marklager blassgelb; gut "
        "abgrenzbar sind Nucleus caudatus, Putamen und Globus pallidus, die V-förmige Capsula interna mit Crus "
        "anterius, Knie und Crus posterius, der Thalamus beidseits des schlitzförmigen III. Ventrikels sowie Inselrinde "
        "und Fissura lateralis. Vorderhörner und dorsal die Hinterhörner/Trigona der Seitenventrikel sind schmal "
        "angeschnitten. Frontal die paarige, lufthaltige Stirnhöhle mit Septum (blau), außen Schädelkalotte mit "
        "Diploe, seitlich die Mm. temporales und die Kopfschwarte."),
    lernhinweise=(
        "Klassische Ebene der Stammganglien: Die Capsula interna liegt zwischen Nucleus caudatus/Thalamus (medial) und "
        "Nucleus lentiformis (lateral) – Infarkte oder Blutungen hier verursachen eine kontralaterale Hemiparese. Der "
        "Vergleich mit der T2-MRT derselben Höhe übt das Übersetzen von Anatomie in Schnittbilder."),
    vielfalt="Typischer Lehrschnitt (Mann, 39 Jahre); Paar mit der T2-MRT derselben Höhe (VisibleHuman_m1085_kopf_mrt_t2).")
T["m1085_kopf_mrt_t2"] = dict(
    fachgebiet="Radiologie; Neuroradiologie; Anatomie", modalitaet_kurz="MRT-Kopf",
    modalitaet="MRT Kopf axial, T2-gewichtete Spinecho-Sequenz (TR 5500 ms, TE 102 ms, Schichtdicke 4 mm), postmortal",
    koerperregion="Kopf/Gehirn, Höhe Basalganglien", befund_kurz="Normalanatomie-Basalganglien",
    titel="MRT T2 axial auf Höhe der Basalganglien (Visible Human, Mann)",
    beschreibung=(
        "Axiale T2-gewichtete MRT des Kopfes, am Körperspender vor dem Gefrieren aufgenommen, radiologische "
        "Orientierung, auf Höhe der Basalganglien (entspricht dem Kryoschnitt 1085). Liquor ist hell: III. Ventrikel "
        "in der Mittellinie, dorsal die Hinterhörner/Trigona der Seitenventrikel, beidseits die Fissura lateralis und "
        "die kortikalen Sulci. Der Kontrast zwischen grauer und weißer Substanz ist postmortal nur schwach. Frontal "
        "die lufthaltige Stirnhöhle als signalfreies (schwarzes) Areal mit dünnem hellem Schleimhautsaum. Geringe "
        "Ortsauflösung (256er-Matrix, Pixel ca. 1 mm)."),
    lernhinweise=(
        "In T2 sind Liquor hell, Luft und Kortikalis schwarz – Ventrikel und Sulci dienen zur raschen Orientierung. "
        "Postmortal ist der Grau-Weiß-Kontrast geringer als beim Lebenden; der Kryoschnitt gleicher Höhe hilft bei "
        "der Zuordnung."),
    vielfalt="Gleiche Höhe wie VisibleHuman_m1085_kopf_kryo; Modalitätsvergleich Anatomie ↔ MRT (T2).",
    hinweis_extra=("Serienname laut Header „AXIAL T2“; Dateiendung „1“ = T2 (Endung „t“ = T1, „p“ = Protonendichte)."))
T["m1265_hals_kryo"] = dict(
    fachgebiet="Anatomie; HNO-Heilkunde; Anästhesiologie", modalitaet_kurz="Kryoschnitt-Hals",
    koerperregion="Hals/Schultergürtel, Höhe Ringknorpel (ca. HWK 6)", befund_kurz="Normalanatomie-Ringknorpel",
    titel="Kryoschnitt des Halses auf Höhe des Ringknorpels (Visible Human, Mann)",
    beschreibung=(
        "Axialer Kryoschnitt durch den unteren Hals (Schicht 1265), Ansicht von kaudal (ventral oben, Patient rechts = "
        "Bild links). Ventral der Kehlkopf auf Höhe des Ringknorpels mit dreieckigem, blau erscheinendem Lumen, "
        "beidseits flankiert von den Halsgefäßen (dunkle Lumina) und den Mm. sternocleidomastoidei. Dorsal davon der "
        "Halswirbelkörper mit Spinalkanal und Rückenmark, umgeben von tiefer Hals- und Nackenmuskulatur; breit nach "
        "lateral ziehen die Mm. trapezii. Die Haltung ist asymmetrisch: links (Bild rechts) ist bereits der "
        "Humeruskopf mit M. deltoideus angeschnitten, rechts noch nicht."),
    lernhinweise=(
        "Der Ringknorpel ist der einzige geschlossene Knorpelring der Atemwege und markiert etwa HWK 6 – "
        "Orientierungspunkt für Koniotomie (Lig. cricothyroideum unmittelbar darüber) und Tracheotomie. Die großen "
        "Halsgefäße liegen lateral des Kehlkopfs unter dem M. sternocleidomastoideus."),
    vielfalt="Mann, 39 Jahre; Paar mit dem CT derselben Höhe (VisibleHuman_m1265_hals_ct).")
T["m1265_hals_ct"] = dict(
    fachgebiet="Radiologie; HNO-Heilkunde; Anatomie", modalitaet_kurz="CT-Hals",
    koerperregion="Hals/Schultergürtel, Höhe Ringknorpel (ca. HWK 6)", befund_kurz="Normalanatomie-Ringknorpel",
    titel="CT des Halses auf Höhe des Ringknorpels (Visible Human, Mann)",
    beschreibung=(
        "Axiale native CT im Weichteilfenster, am Körperspender vor dem Gefrieren aufgenommen, radiologische "
        "Orientierung, auf Höhe des Ringknorpels (entspricht Kryoschnitt 1265). Der verkalkte, geschlossene "
        "Ringknorpel umgibt das lufthaltige (schwarze) Lumen; seitlich die Gefäß-Nerven-Straßen, dorsal der "
        "Halswirbelkörper mit Quer- und Dornfortsätzen. Nacken- und Schultermuskulatur sind homogen weichteildicht. "
        "Links (Bild rechts) ist der Humeruskopf angeschnitten, daneben ein heller Aufhärtungsartefakt."),
    lernhinweise=(
        "Verkalkte Kehlkopfknorpel sind im CT hell; die Verkalkung nimmt mit dem Alter zu und darf nicht mit "
        "Fremdkörpern verwechselt werden. Zusammen mit dem Kryoschnitt gleicher Höhe lässt sich die Lage von "
        "Kehlkopf, Gefäßen und Wirbelsäule üben."),
    vielfalt="Gleiche Höhe wie VisibleHuman_m1265_hals_kryo; Modalitätsvergleich Anatomie ↔ CT.")
T["m1430_thorax_kryo"] = dict(
    fachgebiet="Anatomie; Kardiologie; Pneumologie", modalitaet_kurz="Kryoschnitt-Thorax",
    koerperregion="Thorax, Höhe Lungenhili/Hauptbronchien", befund_kurz="Normalanatomie-Lungenhilus",
    titel="Kryoschnitt des Thorax auf Höhe der Lungenhili (Visible Human, Mann)",
    beschreibung=(
        "Axialer Kryoschnitt durch den Thorax (Schicht 1430), Ansicht von kaudal (ventral oben, Patient rechts = Bild "
        "links). Ventral Sternum mit Rippenknorpeln und Mm. pectorales; im Mediastinum die großen Gefäße (Aorta "
        "ascendens, Truncus pulmonalis, teils mit leerem, dunklem Lumen), dorsal davon Haupt- und Lappenbronchien "
        "(blau bzw. dunkel). Links neben dem Brustwirbelkörper die Aorta descendens, dorsal die autochthone "
        "Rückenmuskulatur. Die Lungen sind postmortal luftleer und dunkelrot-braun. Beidseits Oberarme mit "
        "Humerusschaft, Beuge- und Streckmuskulatur."),
    lernhinweise=(
        "Die Hilusebene ist zentral für die Mediastinal-Anatomie (Aorta ascendens, Truncus pulmonalis, "
        "Hauptbronchien, Aorta descendens). Die luftleeren Lungen des Kryoschnitts sind ein Präparationseffekt und "
        "kein pathologischer Befund."),
    vielfalt="Mann, 39 Jahre; Paar mit dem CT derselben Höhe (VisibleHuman_m1430_thorax_ct).")
T["m1430_thorax_ct"] = dict(
    fachgebiet="Radiologie; Kardiologie; Pneumologie", modalitaet_kurz="CT-Thorax",
    koerperregion="Thorax, Höhe Lungenhili/Hauptbronchien", befund_kurz="Normalanatomie-Lungenhilus",
    titel="CT des Thorax auf Höhe der Lungenhili (Visible Human, Mann)",
    beschreibung=(
        "Axiale native CT des Thorax im Weichteilfenster, radiologische Orientierung, auf Höhe der Lungenhili "
        "(entspricht Kryoschnitt 1430). Im Mediastinum Aorta ascendens und Truncus pulmonalis mit Abgang der "
        "Pulmonalarterien, dahinter die lufthaltigen Hauptbronchien; links paravertebral die Aorta descendens. "
        "Sternum, Rippen und Brustwirbelkörper hell, die Lungen im Weichteilfenster schwarz mit diskreten dorsalen "
        "Verdichtungen. Die Arme liegen seitlich und sind am Bildrand teils abgeschnitten (Messfeld)."),
    lernhinweise=(
        "Ohne Kontrastmittel haben Herz und Gefäße dieselbe Dichte – die Zuordnung erfolgt über Form und Lage. Dorsale "
        "Verdichtungen beim Körperspender sind am ehesten postmortal (Hypostase); für die Lunge wäre zusätzlich ein "
        "Lungenfenster nötig."),
    vielfalt="Gleiche Höhe wie VisibleHuman_m1430_thorax_kryo; Modalitätsvergleich Anatomie ↔ CT.")
T["m1570_oberbauch_kryo"] = dict(
    fachgebiet="Anatomie; Gastroenterologie; Viszeralchirurgie", modalitaet_kurz="Kryoschnitt-Abdomen",
    koerperregion="Oberbauch, Höhe Pankreas/obere Lendenwirbelsäule", befund_kurz="Normalanatomie-Oberbauch",
    titel="Kryoschnitt des Oberbauchs mit Leber, Gallenblase und Pankreas (Visible Human, Mann)",
    beschreibung=(
        "Axialer Kryoschnitt durch den Oberbauch (Schicht 1570), Ansicht von kaudal (ventral oben, Patient rechts = "
        "Bild links). Rechts nimmt die Leber den größten Teil ein, an ihrem Vorderrand die gelbgrüne Gallenblase. "
        "Ventral und links liegen gashaltige Darmabschnitte (blau; Magen bzw. Kolon) und zahlreiche "
        "Dünndarmschlingen, zentral das blassgelbe, lobulierte Pankreas vor den großen Gefäßen. Dorsal Wirbelkörper "
        "mit Spinalkanal, Zwerchfellschenkel und links dorsolateral dunkelrote Parenchymorgane (Milz bzw. linke "
        "Niere), dahinter die Rückenmuskulatur. Beidseits Unterarme; am oberen Bildrand ein schmaler Streifen des "
        "Einbettblocks."),
    lernhinweise=(
        "Typische Oberbauchebene: Leber rechts, Magen und Milz links, Pankreas vor Aorta und V. cava inferior. "
        "Lufthaltige Darmabschnitte erscheinen im Kryoschnitt blau, im CT schwarz."),
    vielfalt="Mann, 39 Jahre; Paar mit dem CT derselben Höhe (VisibleHuman_m1570_oberbauch_ct).")
T["m1570_oberbauch_ct"] = dict(
    fachgebiet="Radiologie; Gastroenterologie; Viszeralchirurgie", modalitaet_kurz="CT-Abdomen",
    koerperregion="Oberbauch, Höhe Pankreas/obere Lendenwirbelsäule", befund_kurz="Normalanatomie-Oberbauch",
    titel="CT des Oberbauchs mit Leber, Pankreas und linker Niere (Visible Human, Mann)",
    beschreibung=(
        "Axiale native CT des Oberbauchs im Weichteilfenster, radiologische Orientierung (entspricht Kryoschnitt "
        "1570). Rechts die große, homogene Leber, ventral und links gasgefüllte (schwarze) Darmabschnitte mit "
        "Stuhl-Luft-Gemisch, zentral Pankreas und Dünndarmschlingen vor Aorta und V. cava inferior. Links dorsal die "
        "Niere mit Nierensinus, in der Mitte der Lendenwirbelkörper. Ausgeprägte horizontale Streifenartefakte durch "
        "die neben dem Rumpf liegenden Arme."),
    lernhinweise=(
        "Streifenartefakte entstehen, wenn die Arme im Messfeld neben dem Rumpf liegen – für Abdomen-CTs werden die "
        "Arme deshalb möglichst über den Kopf gelagert. Nativ ist das Pankreas nur über Lage und Form gegen Darm und "
        "Gefäße abzugrenzen."),
    vielfalt="Gleiche Höhe wie VisibleHuman_m1570_oberbauch_kryo; Modalitätsvergleich Anatomie ↔ CT.")
T["m1880_becken_kryo"] = dict(
    fachgebiet="Anatomie; Urologie; Orthopädie", modalitaet_kurz="Kryoschnitt-Becken",
    koerperregion="Männliches Becken, Höhe Hüftgelenke/Femurköpfe", befund_kurz="Normalanatomie-Becken-Hueftkoepfe",
    titel="Kryoschnitt des männlichen Beckens auf Höhe der Hüftköpfe (Visible Human, Mann)",
    beschreibung=(
        "Axialer Kryoschnitt durch das männliche Becken (Schicht 1880), Ansicht von kaudal (ventral oben, Patient "
        "rechts = Bild links). Beidseits sind Femurkopf und Acetabulum mit Gelenkknorpel quer getroffen, medial davon "
        "die Mm. obturatorii interni. In der Mittellinie ventral die birnenförmige Harnblase mit gelblichem Inhalt, "
        "dorsal davon die Region der Samenbläschen mit Venenplexus und das Rektum (blaues Lumen), ganz dorsal die "
        "Steißbeinspitze. Ventral M. iliopsoas und Femoralgefäße, lateral und dorsal die Glutealmuskulatur; vor dem "
        "Becken sind die Finger der aufliegenden Hände quer angeschnitten."),
    lernhinweise=(
        "Standardebene der Beckenanatomie: Harnblase ventral, Rektum dorsal, dazwischen beim Mann Samenbläschen bzw. "
        "Prostatabasis. Die Femoralgefäße liegen ventral des Hüftgelenks – relevant für Leistenpunktionen."),
    vielfalt=("Mann, 39 Jahre; männliches Gegenstück zum weiblichen Becken (VisibleHuman_w1840_becken_kryo); Paar mit "
              "dem CT derselben Höhe (VisibleHuman_m1880_becken_ct)."))
T["m1880_becken_ct"] = dict(
    fachgebiet="Radiologie; Urologie; Orthopädie", modalitaet_kurz="CT-Becken",
    koerperregion="Männliches Becken, Höhe Hüftgelenke/Femurköpfe", befund_kurz="Normalanatomie-Becken-Hueftkoepfe",
    titel="CT des männlichen Beckens auf Höhe der Hüftköpfe (Visible Human, Mann)",
    beschreibung=(
        "Axiale native CT des Beckens im Weichteilfenster, radiologische Orientierung (entspricht Kryoschnitt 1880). "
        "Beide Femurköpfe liegen zentriert in den Acetabula, die Knochen sind hell mit erkennbarer Spongiosa. In der "
        "Mitte die flüssigkeitsdichte Harnblase, dorsal das Rektum mit kleinen Luftblasen und dahinter das Steißbein. "
        "Iliopsoas-, Gluteal- und Obturatormuskulatur sind gut vom Fettgewebe abgrenzbar; am oberen Bildrand sind die "
        "Hände angeschnitten, in der rechten Leiste kleine Gaseinschlüsse."),
    lernhinweise=(
        "Die Harnblase ist nativ flüssigkeitsdicht (etwa 0–20 HU); Wanddicke und Füllung mitbeurteilen. Hüftgelenke "
        "immer im Seitenvergleich betrachten (Gelenkspalt, Kopfform, Pfannendach)."),
    vielfalt="Gleiche Höhe wie VisibleHuman_m1880_becken_kryo; Modalitätsvergleich Anatomie ↔ CT.")
T["w1395_thorax_kryo"] = dict(
    fachgebiet="Anatomie; Kardiologie", modalitaet_kurz="Kryoschnitt-Thorax",
    koerperregion="Thorax, Höhe Herzbasis", befund_kurz="Normalanatomie-Herzbasis",
    titel="Kryoschnitt des weiblichen Thorax auf Höhe der Herzbasis (Visible Human, Frau)",
    beschreibung=(
        "Axialer Kryoschnitt durch den Thorax der Visible-Human-Frau (Schicht 1395a), Ansicht von kaudal (ventral "
        "oben, Patient rechts = Bild links). Im Mediastinum das Herz mit der kräftigen Muskelwand des linken "
        "Ventrikels (Bild rechts) und dunklen, leeren Lumina der Herzbasis (Aortenwurzel, Vorhöfe), an den Hili "
        "Pulmonalgefäße und Bronchien. Links neben dem Brustwirbelkörper die Aorta descendens mit kräftiger, gelblicher "
        "Wand. Die Lungen sind luftleer und dunkelbraun. Ventral und an den Oberarmen reichlich subkutanes "
        "Fettgewebe (Brustregion überwiegend fettig); beidseits Oberarme mit Humerus."),
    lernhinweise=(
        "Auf Höhe der Herzbasis liegen Aortenwurzel, linker Vorhof und Pulmonalvenen dicht beieinander. Der linke "
        "Vorhof grenzt dorsal an den Ösophagus – Grundlage der transösophagealen Echokardiographie."),
    vielfalt=("Frau, 59 Jahre: weiblicher Thorax mit reichlich Fettgewebe, etwas tiefer als der männliche Hilusschnitt "
              "(VisibleHuman_m1430_thorax_kryo)."))
T["w1840_becken_kryo"] = dict(
    fachgebiet="Anatomie; Gynäkologie; Orthopädie", modalitaet_kurz="Kryoschnitt-Becken",
    koerperregion="Weibliches Becken, Höhe Hüftgelenke/Femurköpfe", befund_kurz="Normalanatomie-Becken-Hueftkoepfe",
    titel="Kryoschnitt des weiblichen Beckens auf Höhe der Hüftköpfe (Visible Human, Frau)",
    beschreibung=(
        "Axialer Kryoschnitt durch das weibliche Becken (Schicht 1840a), Ansicht von kaudal (ventral oben, Patient "
        "rechts = Bild links). Beidseits Femurkopf im Acetabulum mit rötlichem Knochenmark und Gelenkknorpel, umgeben "
        "von Hüft- und Glutealmuskulatur. In der Mittellinie ventral rundliche, blass-rosa bis gelbliche "
        "Weichteilstrukturen (Harnblase bzw. kaudale Uterusanteile), dahinter quer verlaufend Vagina/Zervix mit "
        "Bindegewebe und Venenplexus, dorsal das Rektum mit Stuhl und blau erscheinendem Gas. Breites subkutanes "
        "Fettgewebe; ventral rechts sind Finger angeschnitten."),
    lernhinweise=(
        "Im weiblichen Becken liegen von ventral nach dorsal Harnblase, Uterus/Vagina und Rektum – Grundlage für die "
        "Beurteilung von Beckenorganen und Douglas-Raum in CT, MRT und Sonographie. Das weibliche kleine Becken ist "
        "weiter als das männliche."),
    vielfalt=("Frau, 59 Jahre: weibliches Gegenstück zum männlichen Becken (VisibleHuman_m1880_becken_kryo); Paar mit "
              "dem CT derselben Höhe (VisibleHuman_w1840_becken_ct)."),
    hinweis_extra=("Zuordnung der Mittellinienorgane (Harnblase/Uterus) auf dieser Höhe im Kryoschnitt nicht sicher – "
                   "ärztliche Prüfung empfohlen."))
T["w1840_becken_ct"] = dict(
    fachgebiet="Radiologie; Gynäkologie; Orthopädie", modalitaet_kurz="CT-Becken",
    koerperregion="Weibliches Becken, Höhe Hüftgelenke/Femurköpfe", befund_kurz="Normalanatomie-Becken-Hueftkoepfe",
    titel="CT des weiblichen Beckens auf Höhe der Hüftköpfe (Visible Human, Frau)",
    beschreibung=(
        "Axiale native CT des weiblichen Beckens im Weichteilfenster, radiologische Orientierung (entspricht "
        "Kryoschnitt 1840). Beidseits Femurköpfe in den Acetabula; in der Mitte die flüssigkeitsdichte, gelappt "
        "konturierte Harnblase mit ventral angrenzender rundlicher Weichteilstruktur, dorsal das Rektum mit "
        "Stuhl-Luft-Gemisch und das Steißbein. Deutliches Bildrauschen mit feinen Streifen; ventral rechts ist eine "
        "Hand mit Fingerknochen angeschnitten."),
    lernhinweise=(
        "Nativ sind Uterus, Blasenwand und Darm ähnlich dicht – die Abgrenzung gelingt über Lage, Form und Luft- bzw. "
        "Stuhlgehalt. Das Bildrauschen nimmt mit dem Körperdurchmesser zu."),
    vielfalt="Gleiche Höhe wie VisibleHuman_w1840_becken_kryo; weibliches Gegenstück zu VisibleHuman_m1880_becken_ct.")
T["w2240_knie_kryo"] = dict(
    fachgebiet="Anatomie; Orthopädie; Unfallchirurgie", modalitaet_kurz="Kryoschnitt-Knie",
    koerperregion="Beide Kniegelenke, Höhe Femurkondylen", befund_kurz="Normalanatomie-Knie-Femurkondylen",
    titel="Kryoschnitt beider Kniegelenke auf Höhe der Femurkondylen (Visible Human, Frau)",
    beschreibung=(
        "Axialer Kryoschnitt durch beide Knie (Schicht 2240a), Ansicht von kaudal (ventral oben, rechtes Knie im Bild "
        "links). Quer getroffen sind mediale und laterale Femurkondyle mit weißem Gelenkknorpel, dazwischen die Fossa "
        "intercondylaris mit den Kreuzbändern. Dorsal die Kniekehle mit den Poplitealgefäßen und die beiden "
        "Gastrocnemiusköpfe (dunkelrot), ventral der Streckapparat; die Patella ist auf dieser Höhe nicht "
        "angeschnitten. Reichlich subkutanes Fettgewebe."),
    lernhinweise=(
        "In der Fossa intercondylaris verlaufen vorderes und hinteres Kreuzband – zentrale Strukturen der Knie-MRT. "
        "Die Poplitealgefäße liegen dorsal direkt am Gelenk und sind bei Knieluxationen gefährdet."),
    vielfalt=("Frau, 59 Jahre; beide Knie im Seitenvergleich (das Knie des Mannes fehlt im Datensatz an einer "
              "Blockgrenze); Paar mit dem CT annähernd gleicher Höhe (VisibleHuman_w2240_knie_ct)."))
T["w2240_knie_ct"] = dict(
    fachgebiet="Radiologie; Orthopädie; Unfallchirurgie", modalitaet_kurz="CT-Knie",
    koerperregion="Beide Kniegelenke, Höhe Femurkondylen", befund_kurz="Normalanatomie-Knie-Femurkondylen",
    titel="CT beider Kniegelenke auf Höhe der Femurkondylen (Visible Human, Frau)",
    beschreibung=(
        "Axiale native CT beider Knie im Weichteilfenster, radiologische Orientierung (rechtes Knie im Bild links), "
        "Schichtnummer 2240. Wegen unterschiedlicher Beinstellung bei CT und Kryoschnitt ist die Höhe nur annähernd "
        "gleich: rechts sind Patella und Femurkondylen, links die Kondylen mit knöchernen Anteilen in der Fossa "
        "intercondylaris angeschnitten. Dorsal die Muskulatur der Kniekehle, ringsum breites subkutanes Fettgewebe."),
    lernhinweise=(
        "Im Weichteilfenster ist der Knochen überstrahlt; für Frakturen oder Knochenstruktur wäre ein Knochenfenster "
        "(W2000/L500) zu wählen. Lagerungsunterschiede (Rotation, Beugung) verändern die Anschnitte im Seitenvergleich."),
    vielfalt="Annähernd gleiche Höhe wie VisibleHuman_w2240_knie_kryo; Modalitätsvergleich Anatomie ↔ CT.")


def cmd_render():
    man = kt.Manifest(KEY)
    for b in BILDER:
        img, bearb, rel, hrel, hd = render_bild(b)
        p = kt.save_png(img, STAGE / f"VisibleHuman_{b['id']}.png")
        t = dict(T[b["id"]])
        extra = t.pop("hinweis_extra", "")
        name = rel.split("/")[-1]
        mensch = "Male" if b["g"] == "m" else "Female"
        if b["art"] == "kryo":
            label = (f"Visible Human {mensch}, anatomischer Kryoschnitt {name} (Verzeichnis {rel.rsplit('/', 1)[0]}/); "
                     f"Dateinummer = Schichtposition in mm ab Scheitel")
            url = BASE + rel
        else:
            art = "Normal CT" if b["art"] == "ct" else "MRI"
            label = (f"Visible Human {mensch}, {art} {name}; Header: Series Description „{hd.get('Series Description', '')}“, "
                     f"Image location {hd.get('Image location', '?')} mm, Slice Thickness "
                     f"{hd.get('Slice Thickness (mm)', '?')} mm, Pixelgröße {hd.get('Image pixel size - X', '?')} mm")
            url = f"{BASE}{rel} (Header: {BASE}{hrel})"
        t.setdefault("modalitaet", MOD[b["art"]] + (", Schichtdicke " + hd.get("Slice Thickness (mm)", "?") + " mm"
                                                    if b["art"] == "ct" else ""))
        man.add(
            quelle_key=KEY, staging_datei=str(p), **t,
            diagnose="Normalanatomie (Körperspender des Visible Human Project, Lehrschnitt ohne pathologischen Befund)",
            patient=PATIENT[b["g"]], label_original=label, original_id=name, original_url=url,
            datensatz_url=DATENSATZ_URL, lizenz=LIZENZ, lizenz_url=LIZENZ_URL,
            urheber="U.S. National Library of Medicine (NLM), Visible Human Project",
            namensnennung="Bild: Courtesy of the U.S. National Library of Medicine (Visible Human Project), bearbeitet",
            zitation=ZIT[b["g"]], bearbeitung=bearb, hinweise=HINWEIS + (" " + extra if extra else ""),
            geprueft=GEPRUEFT,
        )
        print("ok", p.name, img.size, flush=True)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "render":
    cmd_render()
