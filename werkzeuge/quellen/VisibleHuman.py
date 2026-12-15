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
