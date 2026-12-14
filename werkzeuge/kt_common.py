"""Gemeinsame Hilfsfunktionen für die Klinik-Trainer-Bildkuration.

Wird von allen Quellskripten in werkzeuge/quellen/ importiert. Da diese Skripte
mit ``python3 -I`` laufen (heruntergeladene Daten gelten als nicht vertrauenswürdig),
muss der Pfad explizit gesetzt werden::

    import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge")
    import kt_common as kt

Inhalt:
- Pfade (STAGING_ROOT, RAW_ROOT) und Quellen-Schlüssel (QUELLEN)
- HTTP: session(), download(), HttpRangeFile, remote_zip()
- Bildverarbeitung: window(), to_uint8(), fit_max(), save_png(), contact_sheet()
- Manifest: Manifest(quelle_key).add(...)  -> staging/<key>/manifest.jsonl
"""
from __future__ import annotations

import io
import json
import os
import re
import threading
import time
import unicodedata
import zipfile
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont

REPO = Path("/home/user/Klinik-Trainer")
SCRATCH = Path("/tmp/claude-0/s/057991551089/scratchpad")
STAGING_ROOT = SCRATCH / "staging"   # vorbereitete Bilder + manifest.jsonl je Quelle
RAW_ROOT = SCRATCH / "raw"           # Rohdownloads (nicht vertrauenswürdig), je Quelle eigener Ordner

USER_AGENT = "KT-Bildkuration/1.0 (educational medical image curation; python-requests)"

# Quellen-Schlüssel -> (Ordnernummer, Anzeigename wie in der Excel-Liste)
QUELLEN = {
    "NIH-CXR14": (1, "NIH ChestX-ray14"),
    "TCIA": (2, "TCIA (The Cancer Imaging Archive), über NCI Imaging Data Commons"),
    "TotalSegmentator": (3, "TotalSegmentator CT-Datensatz"),
    "FracAtlas": (4, "FracAtlas"),
    "OpenNeuro": (5, "OpenNeuro"),
    "MSD": (6, "Medical Segmentation Decathlon"),
    "Kermany": (7, "Kermany: OCT und Kinder-Röntgen-Thorax (Version 2)"),
    "FetalPlanes": (8, "FETAL_PLANES_DB"),
    "HC18": (9, "HC18 (fetaler Kopfumfang)"),
    "PAD-UFES-20": (10, "PAD-UFES-20"),
    "SCIN": (11, "SCIN (Google)"),
    "ISIC": (12, "ISIC Archive"),
    "IDRiD": (13, "IDRiD"),
    "CAMELYON": (14, "CAMELYON16/17"),
    "NCT-CRC": (15, "NCT-CRC-HE-100K"),
    "PBC": (16, "PBC Blutzellen (Acevedo)"),
    "HyperKvasir": (17, "HyperKvasir"),
    "PTB-XL": (18, "PTB-XL"),
    "MIT-BIH": (19, "MIT-BIH Arrhythmia Database"),
    "CirCor": (20, "CirCor DigiScope (Herztöne)"),
    "CHB-MIT": (21, "CHB-MIT Scalp EEG Database"),
    "VisibleHuman": (22, "Visible Human Project (NLM)"),
    "Servier": (23, "Servier Medical Art"),
    "OpenStax": (24, "OpenStax Anatomy & Physiology 2e"),
    "BioArt": (25, "NIH BioArt Source"),
    "CDC-PHIL": (26, "CDC Public Health Image Library (PHIL)"),
    "PMC-OA": (27, "PMC Open Access Subset (gesucht über Open-i)"),
    "Wikimedia": (29, "Wikimedia Commons"),
    "PhysioNet": (30, "PhysioNet (offene Datenbanken)"),
    "GRAZPEDWRI-DX": (32, "GRAZPEDWRI-DX"),
}

LIZENZ_URLS = {
    "CC0 1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
    "CC BY 3.0": "https://creativecommons.org/licenses/by/3.0/",
    "CC BY 4.0": "https://creativecommons.org/licenses/by/4.0/",
    "CC BY-SA 3.0": "https://creativecommons.org/licenses/by-sa/3.0/",
    "CC BY-SA 4.0": "https://creativecommons.org/licenses/by-sa/4.0/",
    "CC BY 2.0": "https://creativecommons.org/licenses/by/2.0/",
    "CC BY-SA 2.0": "https://creativecommons.org/licenses/by-sa/2.0/",
    "CC BY 2.5": "https://creativecommons.org/licenses/by/2.5/",
    "CC BY-SA 2.5": "https://creativecommons.org/licenses/by-sa/2.5/",
    "CC BY-ND 4.0": "https://creativecommons.org/licenses/by-nd/4.0/",
    "ODC-BY 1.0": "https://opendatacommons.org/licenses/by/1-0/",
    "ODbL 1.0": "https://opendatacommons.org/licenses/odbl/1-0/",
    "Public Domain": "https://creativecommons.org/publicdomain/mark/1.0/",
}

# Lizenzen, die kommerzielle Nutzung UND Weitergabe erlauben (siehe Blatt "Lizenzen erklärt")
ERLAUBTE_LIZENZ_PRAEFIXE = (
    "Public Domain", "Gemeinfrei", "CC0", "CC BY ", "CC BY-SA", "CC BY-ND",
    "ODC-BY", "ODbL", "NLM Terms", "NIH Clinical Center", "SCIN Data Use License",
    "Keine Nutzungsbeschränkung", "U.S. Government Work",
)

PFLICHTFELDER = [
    "quelle_key", "staging_datei", "fachgebiet", "modalitaet", "modalitaet_kurz",
    "koerperregion", "befund_kurz", "titel", "diagnose", "beschreibung", "lernhinweise",
    "patient", "label_original", "original_id", "original_url", "datensatz_url",
    "lizenz", "lizenz_url", "urheber", "namensnennung", "zitation", "bearbeitung",
    "hinweise", "geprueft",
]


# --------------------------------------------------------------------------- Pfade
def staging_dir(key: str) -> Path:
    d = STAGING_ROOT / key
    d.mkdir(parents=True, exist_ok=True)
    return d


def raw_dir(key: str) -> Path:
    d = RAW_ROOT / key
    d.mkdir(parents=True, exist_ok=True)
    return d


# --------------------------------------------------------------------------- Text
_UMLAUTE = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}


def slug(text: str, maxlen: int = 48) -> str:
    """ASCII-Dateinamen-Baustein: 'Pneumothorax rechts (groß)' -> 'Pneumothorax-rechts-gross'."""
    for k, v in _UMLAUTE.items():
        text = text.replace(k, v)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")
    text = re.sub(r"-{2,}", "-", text)
    return text[:maxlen].rstrip("-")


# --------------------------------------------------------------------------- HTTP
def session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    adapter = requests.adapters.HTTPAdapter(max_retries=3, pool_connections=4, pool_maxsize=4)
    s.mount("https://", adapter)
    return s


_SESSION = None


def _sess() -> requests.Session:
    global _SESSION
    if _SESSION is None:
        _SESSION = session()
    return _SESSION


def download(url: str, dest: Path | str, *, retries: int = 4, chunk: int = 1 << 20,
             headers: dict | None = None, timeout: int = 120) -> Path:
    """Lädt url nach dest (atomar über .part). Überspringt, wenn dest schon existiert."""
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    last = None
    for attempt in range(retries):
        try:
            with _sess().get(url, stream=True, timeout=timeout, headers=headers or {}) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for block in r.iter_content(chunk):
                        f.write(block)
            tmp.replace(dest)
            return dest
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Download fehlgeschlagen: {url}: {last}")


def get_json(url: str, params: dict | None = None, retries: int = 4, timeout: int = 60):
    last = None
    for attempt in range(retries):
        try:
            r = _sess().get(url, params=params, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"JSON-Abruf fehlgeschlagen: {url}: {last}")


class HttpRangeFile(io.RawIOBase):
    """Seekbare, nur lesbare Datei über HTTP-Range-Requests (mit Blockcache).

    Für ZIP-, TIFF-, EDF-Dateien u. a., von denen nur Teile gebraucht werden.
    ``url`` darf auf eine Weiterleitung zeigen (Figshare/Mendeley/OSF): jede Anfrage
    folgt der Umleitung neu, damit kurzlebige signierte URLs kein Problem sind.
    ``offset``/``length`` erlauben ein Fenster innerhalb einer größeren Datei.
    """

    def __init__(self, url: str, offset: int = 0, length: int | None = None,
                 block_size: int = 1 << 20, max_blocks: int = 64, resolve_once: bool = False):
        super().__init__()
        self.url = url
        self.base = offset
        self.block_size = block_size
        self.max_blocks = max_blocks
        self._cache: dict[int, bytes] = {}
        self._order: list[int] = []
        self._lock = threading.Lock()
        self._pos = 0
        self._resolved = None
        if resolve_once:
            r = _sess().get(url, headers={"Range": "bytes=0-0"}, timeout=60, allow_redirects=True)
            self._resolved = r.url
        if length is None:
            length = self._total_size() - offset
        self.length = length

    def _target(self) -> str:
        return self._resolved or self.url

    def _total_size(self) -> int:
        r = _sess().get(self._target(), headers={"Range": "bytes=0-0"}, timeout=60)
        r.raise_for_status()
        cr = r.headers.get("Content-Range")
        if not cr:
            raise RuntimeError(f"Server unterstützt keine Range-Requests: {self.url}")
        return int(cr.split("/")[-1])

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self._pos

    def seek(self, pos, whence=io.SEEK_SET):
        if whence == io.SEEK_SET:
            self._pos = pos
        elif whence == io.SEEK_CUR:
            self._pos += pos
        elif whence == io.SEEK_END:
            self._pos = self.length + pos
        return self._pos

    def _fetch(self, start: int, end: int) -> bytes:
        """Bytes [start, end] relativ zum Fenster (inklusive end)."""
        last = None
        for attempt in range(5):
            try:
                hdr = {"Range": f"bytes={self.base + start}-{self.base + end}"}
                r = _sess().get(self._target(), headers=hdr, timeout=120)
                if r.status_code != 206:
                    raise RuntimeError(f"HTTP {r.status_code} für Range-Request")
                return r.content
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"Range-Request fehlgeschlagen ({self.url}): {last}")

    def _block(self, idx: int) -> bytes:
        with self._lock:
            if idx in self._cache:
                return self._cache[idx]
        start = idx * self.block_size
        end = min(start + self.block_size, self.length) - 1
        data = self._fetch(start, end)
        with self._lock:
            self._cache[idx] = data
            self._order.append(idx)
            while len(self._order) > self.max_blocks:
                self._cache.pop(self._order.pop(0), None)
        return data

    def read(self, size=-1):
        if size is None or size < 0:
            size = self.length - self._pos
        size = max(0, min(size, self.length - self._pos))
        if size == 0:
            return b""
        # große Lesezugriffe direkt holen (ohne Cache), kleine über Blöcke
        if size > 4 * self.block_size:
            data = self._fetch(self._pos, self._pos + size - 1)
            self._pos += len(data)
            return data
        out = bytearray()
        pos = self._pos
        while len(out) < size:
            idx = pos // self.block_size
            blk = self._block(idx)
            off = pos - idx * self.block_size
            take = blk[off: off + (size - len(out))]
            if not take:
                break
            out += take
            pos += len(take)
        self._pos = pos
        return bytes(out)

    def readinto(self, b):
        data = self.read(len(b))
        b[: len(data)] = data
        return len(data)


def remote_zip(url: str, **kw) -> zipfile.ZipFile:
    """ZIP-Archiv auf einem Server lesen, ohne es komplett zu laden."""
    return zipfile.ZipFile(io.BufferedReader(HttpRangeFile(url, **kw), buffer_size=1 << 16))


# --------------------------------------------------------------------------- Bilder
def window(arr: np.ndarray, center: float, width: float) -> np.ndarray:
    """Fensterung (z. B. CT in HU) -> uint8."""
    lo, hi = center - width / 2.0, center + width / 2.0
    a = np.clip((arr.astype(np.float32) - lo) / (hi - lo), 0, 1)
    return (a * 255.0 + 0.5).astype(np.uint8)


def to_uint8(arr: np.ndarray, p_lo: float = 0.5, p_hi: float = 99.5) -> np.ndarray:
    """Perzentil-Normalisierung -> uint8 (für MRT, 16-bit-Röntgen u. a.)."""
    a = arr.astype(np.float32)
    lo, hi = np.percentile(a, [p_lo, p_hi])
    if hi <= lo:
        hi = lo + 1
    a = np.clip((a - lo) / (hi - lo), 0, 1)
    return (a * 255.0 + 0.5).astype(np.uint8)


def fit_max(img: Image.Image, max_side: int = 2048) -> Image.Image:
    """Verkleinert proportional, falls die längere Seite > max_side ist."""
    w, h = img.size
    m = max(w, h)
    if m <= max_side:
        return img
    s = max_side / m
    return img.resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)


def save_png(img_or_arr, path: Path | str, max_side: int | None = 2048) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.fromarray(img_or_arr) if isinstance(img_or_arr, np.ndarray) else img_or_arr
    if max_side:
        img = fit_max(img, max_side)
    img.save(path, format="PNG", optimize=True)
    return path


def _font(size: int):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def contact_sheet(paths, out_path, cols: int = 4, cell: int = 400, labels=None) -> Path:
    """Kontaktbogen zur visuellen Vorauswahl (nur intern, wird nicht veröffentlicht)."""
    paths = [Path(p) for p in paths]
    rows = (len(paths) + cols - 1) // cols
    lab_h = 22
    sheet = Image.new("RGB", (cols * cell, rows * (cell + lab_h)), "white")
    draw = ImageDraw.Draw(sheet)
    font = _font(14)
    for i, p in enumerate(paths):
        try:
            im = Image.open(p)
            im = im.convert("RGB") if im.mode not in ("RGB", "L") else im
            im.thumbnail((cell, cell))
            x, y = (i % cols) * cell, (i // cols) * (cell + lab_h)
            sheet.paste(im.convert("RGB"), (x + (cell - im.width) // 2, y + lab_h + (cell - im.height) // 2))
            lab = (labels[i] if labels else f"{i}: {p.name}")[:60]
            draw.text((x + 4, y + 3), lab, fill="black", font=font)
        except Exception as e:  # noqa: BLE001
            draw.text(((i % cols) * cell + 4, (i // cols) * (cell + lab_h) + 3), f"{i}: FEHLER {e}"[:60], fill="red", font=font)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=85)
    return out_path


# --------------------------------------------------------------------------- Manifest
class Manifest:
    """Schreibt Glossar-Einträge nach staging/<key>/manifest.jsonl (ein JSON-Objekt pro Zeile)."""

    def __init__(self, quelle_key: str):
        if quelle_key not in QUELLEN:
            raise ValueError(f"Unbekannter quelle_key {quelle_key!r}")
        self.key = quelle_key
        self.path = staging_dir(quelle_key) / "manifest.jsonl"

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(l) for l in self.path.read_text(encoding="utf-8").splitlines() if l.strip()]

    def add(self, **e) -> dict:
        e.setdefault("quelle_key", self.key)
        missing = [k for k in PFLICHTFELDER if not str(e.get(k, "")).strip()]
        if missing:
            raise ValueError(f"Pflichtfelder fehlen: {missing}")
        p = Path(e["staging_datei"])
        if not p.is_absolute() or not p.exists():
            raise ValueError(f"staging_datei existiert nicht/ist nicht absolut: {p}")
        if not str(p).startswith(str(staging_dir(self.key))):
            raise ValueError("staging_datei muss im Staging-Ordner dieser Quelle liegen")
        if not e["lizenz"].startswith(ERLAUBTE_LIZENZ_PRAEFIXE):
            raise ValueError(f"Lizenz nicht auf der Positivliste: {e['lizenz']}")
        if "NC" in e["lizenz"].replace("NCI", ""):
            raise ValueError(f"Nicht-kommerzielle Lizenz ist ausgeschlossen: {e['lizenz']}")
        e["modalitaet_kurz"] = slug(e["modalitaet_kurz"], 32)
        e["befund_kurz"] = slug(e["befund_kurz"], 48)
        with Image.open(p) as im:
            e["breite_px"], e["hoehe_px"] = im.size
        # Doppelte Einträge (gleiche Datei) ersetzen statt anhängen
        rows = [r for r in self.entries() if r.get("staging_datei") != e["staging_datei"]]
        rows.append(e)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        tmp.replace(self.path)
        return e

    def remove(self, staging_datei: str):
        rows = [r for r in self.entries() if r.get("staging_datei") != str(staging_datei)]
        self.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
