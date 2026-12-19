#!/usr/bin/env python3
"""Wikimedia Commons – kuratierte klassische Blickdiagnosen, Röntgen- und Mikroskopie-Klassiker.

Quelle: https://commons.wikimedia.org (API ``/w/api.php``), Dateien auf upload.wikimedia.org.

Lizenz wird **je Datei** aus den Metadaten der Commons-API gelesen (``extmetadata``: LicenseShortName,
LicenseUrl, UsageTerms, Artist, Credit, Restrictions, NonFree). Akzeptiert werden ausschließlich
„Public domain“, „CC0“, „CC BY x.x“ und „CC BY-SA x.x“ (keine GFDL-only-, NC-, ND-, Fair-Use- oder
unklaren Dateien). CC BY-SA wird im Manifest mit Share-Alike-Hinweis versehen.

Höflicher API-Client: Anfragen strikt nacheinander, mindestens 3 s Abstand, ``maxlag=5``; bei HTTP 429
wird die vom Server genannte Wartezeit (``Retry-After``) abgewartet (die Commons-API drosselt stark).
Downloads ebenfalls nacheinander.

Aufrufe (immer mit ``python3 -I``):
  --suchen "Begriff" ...      Kandidaten (Volltextsuche im Datei-Namensraum) + Kontaktbogen in _intern/
  --kategorie "Category:X"    Dateien einer Kategorie + Kontaktbogen
  --info "File:..." ...       Metadaten/Lizenz einzelner Dateien anzeigen
  --laden "File:..." ...      Original laden und Vorschau in _intern/ erzeugen (zur Sichtung)
  (ohne Argumente)            AUSWAHL verarbeiten: Lizenz live prüfen, Original laden, aufbereiten,
                              Manifest schreiben.
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401,E702

import hashlib
import html
import json
import re
import shutil
import time
from pathlib import Path

import requests
from PIL import Image

KEY = "Wikimedia"
API = "https://commons.wikimedia.org/w/api.php"
RAW = kt.raw_dir(KEY)
STAGING = kt.staging_dir(KEY)
INTERN = STAGING / "_intern"

EXT_FELDER = ("LicenseShortName|LicenseUrl|License|UsageTerms|AttributionRequired|Copyrighted|Restrictions|"
              "NonFree|Artist|Credit|Attribution|ImageDescription|ObjectName|DateTimeOriginal|Categories")

_letzter = [0.0]
_API_S = None


# --------------------------------------------------------------------------- höflicher API-Client
def _api_sess() -> requests.Session:
    """Eigene Session OHNE urllib3-Auto-Retry (seit 19.12.2026): ``kt._sess()`` würde bei HTTP 429 den
    ``Retry-After`` still abwarten und wiederholen. Hier wird jede Drosselung sichtbar protokolliert."""
    global _API_S
    if _API_S is None:
        _API_S = requests.Session()
        _API_S.headers["User-Agent"] = kt.USER_AGENT   # ohne Kontaktdaten
    return _API_S


def api(params: dict) -> dict:
    p = {"format": "json", "formatversion": "2", "maxlag": "5", **params}
    for versuch in range(6):
        warte = 3.0 - (time.time() - _letzter[0])
        if warte > 0:
            time.sleep(warte)
        r = _api_sess().get(API, params=p, timeout=60)
        _letzter[0] = time.time()
        if r.status_code == 429 or (r.status_code == 200 and r.text.startswith('{"error":{"code":"maxlag"')):
            ra = r.headers.get("retry-after", "")
            sek = int(ra) if ra.isdigit() else 30
            if sek > 900:
                raise RuntimeError(f"Commons-API: HTTP {r.status_code}, Retry-After {sek} s – aufgegeben")
            print(f"  API drosselt (HTTP {r.status_code}), warte {sek + 2} s", flush=True)
            time.sleep(sek + 2)
            continue
        if r.status_code in (403, 407):
            raise RuntimeError(f"Zugriff verweigert (HTTP {r.status_code}) – nicht umgehen")
        r.raise_for_status()
        d = r.json()
        code = (d.get("error") or {}).get("code", "")
        if code in ("cirrussearch-too-busy-error", "maxlag", "ratelimited"):
            print(f"  API meldet {code!r}, warte 45 s", flush=True)
            time.sleep(45)
            continue
        if code:
            raise RuntimeError(f"API-Fehler {code}: {d['error'].get('info', '')}")
        return d
    raise RuntimeError("Commons-API dauerhaft gedrosselt/ausgelastet")


def _strip(s: str) -> str:
    s = re.sub(r"<br\s*/?>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _eintrag(page: dict) -> dict | None:
    ii = (page.get("imageinfo") or [None])[0]
    if not ii:
        return None
    em = {k: v.get("value", "") for k, v in (ii.get("extmetadata") or {}).items()}
    return {
        "titel": page["title"], "index": page.get("index", 0),
        "url": ii.get("url", "").split("?")[0], "seite": ii.get("descriptionurl", "").split("?")[0],  # ohne utm_-Parameter
         "thumb": ii.get("thumburl", ""),
        "breite": ii.get("width"), "hoehe": ii.get("height"), "bytes": ii.get("size"), "mime": ii.get("mime", ""),
        "lizenz_kurz": _strip(em.get("LicenseShortName", "")), "lizenz_url": em.get("LicenseUrl", ""),
        "lizenz_code": em.get("License", ""), "usage_terms": _strip(em.get("UsageTerms", "")),
        "attribution_required": em.get("AttributionRequired", ""), "copyrighted": em.get("Copyrighted", ""),
        "restrictions": em.get("Restrictions", ""), "nonfree": em.get("NonFree", ""),
        "artist": _strip(em.get("Artist", "")), "credit": _strip(em.get("Credit", "")),
        "attribution": _strip(em.get("Attribution", "")),
        "beschreibung": _strip(em.get("ImageDescription", ""))[:1500], "objekt": _strip(em.get("ObjectName", "")),
        "datum": _strip(em.get("DateTimeOriginal", "")), "kategorien": em.get("Categories", ""),
    }


def _abfrage(extra: dict, thumb: int = 330) -> list[dict]:
    q = {"action": "query", "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
         "iiextmetadatafilter": EXT_FELDER, "iiextmetadatalanguage": "en", **extra}
    if thumb:
        q["iiurlwidth"] = str(thumb)
    d = api(q)
    pages = d.get("query", {}).get("pages", [])
    out = [e for e in (_eintrag(p) for p in pages) if e]
    return sorted(out, key=lambda e: e["index"])


def info(titel: list[str]) -> list[dict]:
    out = []
    for i in range(0, len(titel), 20):
        out += _abfrage({"titles": "|".join(titel[i:i + 20])}, thumb=0)
    return out


# --------------------------------------------------------------------------- Lizenzprüfung je Datei
def lizenz(e: dict) -> tuple[str | None, str]:
    """-> (normierte Lizenz | None, Begründung). Nur PD, CC0, CC BY x.x, CC BY-SA x.x."""
    kurz = e["lizenz_kurz"].strip()
    k = kurz.replace("-", " ").upper()
    if e.get("nonfree", "").lower() in ("true", "1"):
        return None, "NonFree"
    if re.search(r"\bNC\b|\bND\b|FAIR USE|GFDL", k) and not re.match(r"CC BY", kurz):
        return None, f"nicht zulässig: {kurz}"
    if "personality" in e.get("restrictions", "").lower():
        return None, "Persönlichkeitsrechte-Hinweis (identifizierbare Person)"
    m = re.fullmatch(r"CC BY(-SA)? (\d\.\d)", kurz)
    if m:
        return kurz, "ok"
    if re.fullmatch(r"CC0( 1\.0)?", kurz, re.I):
        return "CC0 1.0", "ok"
    if kurz.lower() in ("public domain", "pd"):
        return "Public Domain", "ok"
    return None, f"Lizenz nicht auf der Positivliste: {kurz!r}"


def lizenz_url(liz: str, e: dict) -> str:
    return kt.LIZENZ_URLS.get(liz) or e.get("lizenz_url") or ""


# --------------------------------------------------------------------------- Vorauswahl
def _sheet(res: list[dict], name: str, k: int = 4):
    """Kontaktbogen zur Sichtung. thumb.wikimedia.org ist über den Proxy nicht erreichbar, daher werden die
    ORIGINALE (upload.wikimedia.org) der ersten ``k`` lizenzkonformen Kandidaten (≤ 15 MB, Rastergrafik)
    geladen und lokal verkleinert."""
    paths, labels = [], []
    for i, e in enumerate(res):
        if len(paths) >= k:
            break
        if not lizenz(e)[0] or (e.get("bytes") or 0) > 15_000_000 or \
                e.get("mime") not in ("image/jpeg", "image/png", "image/gif", "image/tiff"):
            continue
        try:
            paths.append(original_laden(e))
            labels.append(f"{name[6:20]}#{i} {lizenz(e)[0]} {e['breite']}x{e['hoehe']}")
        except Exception as ex:  # noqa: BLE001
            print("  Original fehlt:", e["titel"], ex)
    if paths:
        Image.MAX_IMAGE_PIXELS = 300_000_000
        kt.contact_sheet(paths, INTERN / f"{name}.jpg", cols=min(4, len(paths)), cell=330, labels=labels)


def _ausgabe(name: str, res: list[dict], k: int = 4):
    (RAW / "suche").mkdir(parents=True, exist_ok=True)
    (RAW / "suche" / f"{name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    ok = [(i, e) for i, e in enumerate(res) if lizenz(e)[0]]
    print(f"== {name}: {len(res)} Dateien, {len(ok)} lizenzkonform")
    for i, e in ok[:8]:
        print(f"  {i:2} {e['lizenz_kurz'][:13]:13} {e['breite']}x{e['hoehe']} {e['titel'][5:70]} | {e['artist'][:30]}")
    _sheet(res, name, k)


def suchen(begriffe: list[str], n: int = 12, k: int = 4):
    """Volltextsuche im Datei-Namensraum (nur Rastergrafiken); Kontaktbogen aus den Originalen."""
    for b in begriffe:
        res = _abfrage({"generator": "search", "gsrsearch": f"{b} filetype:bitmap", "gsrnamespace": "6",
                        "gsrlimit": str(n)}, thumb=0)
        _ausgabe("suche_" + kt.slug(b), res, k)


def katsuche(prefixe: list[str]):
    """Kategorienamen per Präfix finden (Datenbankabfrage, unabhängig von der Volltextsuche)."""
    for pre in prefixe:
        d = api({"action": "query", "list": "allcategories", "acprefix": pre, "aclimit": "40", "acprop": "size"})
        for c in d.get("query", {}).get("allcategories", []):
            if c.get("files") or c.get("subcats"):
                print(f"  Category:{c['category']}  (Dateien {c.get('files')}, Unterkat. {c.get('subcats')})")


def praefix(pre: str, n: int = 30):
    """Dateien, deren Titel mit ``pre`` beginnt (Datenbankabfrage, unabhängig von der Volltextsuche)."""
    res = _abfrage({"generator": "allpages", "gapnamespace": "6", "gapprefix": pre, "gaplimit": str(n)})
    _ausgabe("pre_" + kt.slug(pre), res)


def kategorie(kat: str, n: int = 40):
    res = _abfrage({"generator": "categorymembers", "gcmtitle": kat, "gcmtype": "file", "gcmlimit": str(n)})
    _ausgabe("kat_" + kt.slug(kat.replace("Category:", "")), res)


# --------------------------------------------------------------------------- Aufbereitung
def _jpeg_ohne_metadaten(src: Path, dst: Path) -> bool:
    """Entfernt EXIF/XMP/IPTC/Kommentare (APP1, APP12–APP15, COM) verlustfrei; Bilddaten bleiben bitgleich.
    ICC-Profil (APP2) und JFIF (APP0) bleiben erhalten. -> True, wenn Metadaten entfernt wurden."""
    b = src.read_bytes()
    if b[:2] != b"\xff\xd8":
        raise ValueError("kein JPEG")
    out, i, entfernt = bytearray(b[:2]), 2, False
    while i < len(b):
        if b[i] != 0xFF:
            raise ValueError("JPEG-Struktur unerwartet")
        marker = b[i + 1]
        if marker == 0xDA:          # Start of Scan: Rest unverändert übernehmen
            out += b[i:]
            break
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            out += b[i:i + 2]
            i += 2
            continue
        laenge = int.from_bytes(b[i + 2:i + 4], "big")
        seg = b[i:i + 2 + laenge]
        if marker in (0xE1, 0xEC, 0xED, 0xEE, 0xEF, 0xFE):
            entfernt = True
        else:
            out += seg
        i += 2 + laenge
    dst.write_bytes(bytes(out))
    return entfernt


def _rohname(e: dict) -> str:
    """Dateiname im Rohordner; Titel ohne lateinische Zeichen (z. B. kyrillisch) -> stabiler Hash-Name."""
    s = kt.slug(Path(e["titel"][5:]).stem, 90) or "datei-" + hashlib.sha1(e["titel"].encode()).hexdigest()[:10]
    return s + Path(e["url"]).suffix.lower()


_UPLOAD = None
_letzter_dl = [0.0]
_abstand = [12.0]   # Mindestabstand zwischen Downloads; wird nach HTTP 429 auf den Retry-After-Wert angehoben


def original_laden(e: dict) -> Path:
    """Original von upload.wikimedia.org laden (übersprungen, wenn schon im Rohordner).

    Schonend (Dezember 2026 antwortete der Server zeitweise mit HTTP 429, ``Retry-After: 600``): eigene Session
    OHNE urllib3-Auto-Retry, Dateien strikt nacheinander mit ≥ 12 s Abstand, bei 429 wird ``Retry-After``
    abgewartet (mindestens 30 s bzw. 60 s), höchstens 3 Versuche je Datei, danach Abbruch mit Fehlermeldung.
    Seit 19.12.2026: Nach einem 429 gilt der Retry-After-Wert auch als Mindestabstand vor der nächsten Datei
    (der Server ließ etwa einen Download je 10 min zu), Zeitüberschreitungen zählen als Fehlversuch."""
    global _UPLOAD
    dst = RAW / "orig" / _rohname(e)
    if dst.exists() and dst.stat().st_size > 0:
        return dst
    if _UPLOAD is None:
        _UPLOAD = requests.Session()
        _UPLOAD.headers["User-Agent"] = kt.USER_AGENT
    dst.parent.mkdir(parents=True, exist_ok=True)
    for versuch in range(3):
        warte = (_abstand[0] if versuch == 0 else 12) - (time.time() - _letzter_dl[0])
        if warte > 0:
            if warte > 15:
                print(f"  schonender Abstand: warte {warte:.0f} s vor dem nächsten Download", flush=True)
            time.sleep(warte)
        try:
            r = _UPLOAD.get(e["url"], timeout=(30, 120))
        except requests.RequestException as ex:      # Zeitüberschreitung/Verbindungsabbruch = Fehlversuch
            _letzter_dl[0] = time.time()
            if versuch == 2:
                raise RuntimeError(f"Download {e['url']}: {type(ex).__name__} – aufgegeben") from ex
            print(f"  upload.wikimedia.org: {type(ex).__name__}, warte {(30, 60)[versuch]} s "
                  f"(Versuch {versuch + 1}/3)", flush=True)
            time.sleep((30, 60)[versuch])
            continue
        _letzter_dl[0] = time.time()
        if r.status_code == 200 and r.content:
            tmp = dst.with_suffix(dst.suffix + ".part")
            tmp.write_bytes(r.content)
            tmp.replace(dst)
            return dst
        ra = r.headers.get("retry-after", "")
        if r.status_code != 429 or versuch == 2 or (ra.isdigit() and int(ra) > 900):
            raise RuntimeError(f"Download {e['url']}: HTTP {r.status_code} (Retry-After {ra!r}) – aufgegeben")
        sek = max((30, 60)[versuch], int(ra) if ra.isdigit() else 0)
        _abstand[0] = max(_abstand[0], float(sek))   # gelernten Abstand auch vor der nächsten Datei einhalten
        print(f"  upload.wikimedia.org: HTTP 429, warte {sek} s (Versuch {versuch + 1}/3)", flush=True)
        time.sleep(sek)
    raise RuntimeError("unerreichbar")


def aufbereiten(src: Path, stem: str, art: str, crop=None) -> tuple[Path, str]:
    """art: 'foto' (JPEG Q92) | 'roentgen'/'grafik' (PNG). Originale ≤ 2048 px ohne Zuschnitt bleiben bitgleich
    (JPEG nur ohne Metadaten). Gibt Zielpfad + Bearbeitungsnotiz zurück."""
    Image.MAX_IMAGE_PIXELS = 300_000_000
    with Image.open(src) as im:
        fmt, (w, h), mode = im.format, im.size, im.mode
        gross = max(w, h) > 2048
        if not gross and not crop and fmt == "JPEG":
            dst = STAGING / f"{stem}.jpg"
            weg = _jpeg_ohne_metadaten(src, dst)
            return dst, ("unverändert (Original-JPEG, Bildpixel bitgleich"
                         + ("; eingebettete EXIF/XMP-Metadaten entfernt)" if weg else ")"))
        if not gross and not crop and fmt == "PNG":
            dst = STAGING / f"{stem}.png"
            shutil.copyfile(src, dst)
            return dst, "unverändert (Original-PNG)"
        notiz = [f"Original {fmt} {w}×{h} px"]
        im.load()
        if mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            if im.getchannel("A").getextrema()[0] < 255:
                bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
                im = Image.alpha_composite(bg, im)
                notiz.append("Transparenz auf Weiß gelegt")
        if crop:
            im = im.crop(crop)
            notiz.append(f"Ausschnitt {crop[2] - crop[0]}×{crop[3] - crop[1]} px (x={crop[0]}, y={crop[1]})")
        im2 = kt.fit_max(im, 2048)
        if im2.size != im.size:
            notiz.append(f"auf {im2.size[0]}×{im2.size[1]} px verkleinert")
        if art == "foto":
            dst = STAGING / f"{stem}.jpg"
            im2.convert("RGB").save(dst, "JPEG", quality=92, optimize=True)
            notiz.append("als JPEG (Qualität 92) gespeichert, Metadaten nicht übernommen")
        else:
            rgb = im2.convert("RGB")
            r_, g_, b_ = rgb.split()
            grau = r_.tobytes() == g_.tobytes() == b_.tobytes()
            dst = STAGING / f"{stem}.png"
            (rgb.convert("L") if grau else rgb).save(dst, "PNG", optimize=True)
            notiz.append("als PNG gespeichert" + (" (Graustufen)" if grau else ""))
    return dst, "; ".join(notiz)


def laden_und_vorschau(titel: list[str]):
    for e in info(titel):
        liz, grund = lizenz(e)
        print(json.dumps({k: e[k] for k in ("titel", "lizenz_kurz", "usage_terms", "artist", "credit", "breite",
                                             "hoehe", "bytes", "restrictions")}, ensure_ascii=False), liz, grund)
        if not liz:
            continue
        p = original_laden(e)
        with Image.open(p) as im:
            im = kt.fit_max(im.convert("RGB"), 1600)
            INTERN.mkdir(parents=True, exist_ok=True)
            im.save(INTERN / f"pruef_{kt.slug(e['titel'][5:], 70)}.jpg", quality=90)


def vorladen(args: list[str]):
    """Kandidaten schonend vorladen (19.12.2026): strikt eine Datei nach der anderen; je Datei die Lizenz
    unmittelbar vorher live aus der Commons-API prüfen, dann ``original_laden`` (≥ 12 s Abstand, Retry-After
    beachten, höchstens 3 Versuche). Bleibt upload.wikimedia.org dabei (HTTP 429) -> gesamten Lauf abbrechen
    (aufgeben und melden). Sichtkopie ≤ 1024 px nach _intern/sicht_<rohname>.jpg.
    Argumente: „File:…“-Titel oder Indizes in raw/Wikimedia/suche/meta_kat.json (Kandidatenliste vom 15.12.2026)."""
    meta = None
    for a in args:
        if a.isdigit():
            if meta is None:
                meta = json.loads((RAW / "suche" / "meta_kat.json").read_text())
            titel = meta[int(a)]["titel"]
        else:
            titel = a
        e = (info([titel]) or [None])[0]
        if not e:
            print("NICHT GEFUNDEN", titel, flush=True)
            continue
        liz, grund = lizenz(e)
        print(f"[{time.strftime('%H:%M:%S')}] #{a} {titel} | LIZENZ live: {e['lizenz_kurz']!r} | UsageTerms "
              f"{e['usage_terms']!r} | Artist {e['artist']!r} | Credit {e['credit'][:120]!r} | Restr "
              f"{e['restrictions']!r} -> {liz} ({grund})", flush=True)
        if not liz:
            continue
        try:
            p = original_laden(e)
        except RuntimeError as ex:
            print(f"ABBRUCH: {ex}", flush=True)
            sys.exit(3)
        with Image.open(p) as im:
            Image.MAX_IMAGE_PIXELS = 300_000_000
            print(f"   OK {p.name} {im.format} {im.size} {im.mode} ({p.stat().st_size} B)", flush=True)
            im = im.convert("RGB")
            im.thumbnail((1024, 1024))
            INTERN.mkdir(parents=True, exist_ok=True)
            im.save(INTERN / f"sicht_{p.stem[:60]}.jpg", quality=85)
    print("FERTIG", flush=True)


# --------------------------------------------------------------------------- Auswahl + Manifest
G_EINZELN = "Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
G_BOGEN = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"

# Feste Auswahl (Dezember 2026). Kandidaten aus Commons-Kategorien (Datenbankabfrage „categorymembers“, da die
# Volltextsuche dauerhaft „cirrussearch-too-busy“ meldete); Kontaktbögen _intern/kand_*.jpg.
AUSWAHL: list[dict] = [
    dict(**{'datei': 'File:ENlegs.JPG',
 'art': 'foto',
 'geprueft': G_EINZELN,
 'fachgebiet': 'Dermatologie; Rheumatologie; Innere Medizin',
 'modalitaet': 'Klinisches Farbfoto (beide Unterschenkel von vorn, Herde mit Stift umrandet)',
 'modalitaet_kurz': 'Hautfoto',
 'koerperregion': 'Unterschenkel beidseits (prätibial)',
 'befund_kurz': 'Erythema-nodosum',
 'titel': 'Erythema nodosum an beiden Schienbeinen (Herde mit Stift markiert)',
 'diagnose': 'Erythema nodosum',
 'beschreibung': 'Klinisches Farbfoto beider Unterschenkel, die quer auf einer weißen Unterlage liegen (Knie '
                 'links, Sprunggelenke rechts). Über den Schienbeinvorderseiten mehrere unscharf begrenzte, '
                 'rötlich-livide, leicht erhabene, flächige Knoten von etwa 2 bis 8 cm Größe: am unteren Bein '
                 'zwei große, nebeneinanderliegende Herde in Unterschenkelmitte, kleinere Herde in Kniehöhe '
                 'und eine zarte Rötung oberhalb des Sprunggelenks, am oberen Bein zwei Herde unterhalb des '
                 'Knies. Die Herde sind mit Kugelschreiber umrandet (Verlaufskontrolle). Hautoberfläche '
                 'intakt, ohne Ulzeration oder Schuppung; helle Haut mit feiner Behaarung.',
 'lernhinweise': 'Erythema nodosum ist eine septale Pannikulitis: schmerzhafte, überwärmte, rot-livide Knoten '
                 'typischerweise prätibial, die ohne Narben über Blau-Grün-Gelb abheilen. Ursachen abklären: '
                 'Streptokokkeninfekt, Sarkoidose (Löfgren-Syndrom), chronisch-entzündliche Darmerkrankungen, '
                 'Medikamente, Tuberkulose, Schwangerschaft.',
 'patient': 'unbekannt',
 'extra': 'Die Kugelschreiber-Umrandungen der Herde stammen aus dem Originalfoto.',
 'vielfalt': 'Typischer Fall: mehrere prätibiale Knoten an beiden Beinen bei heller Haut; Ausdehnung per Stift '
             'markiert.'}),
    # ---- Ergänzung 15.12.2026 (Abend): Original-Downloads einzeln, Lizenz unmittelbar vorher live geprüft ----
    {'datei': 'File:Neuropathic heel ulcer diabetic.jpg',
     'art': 'foto',
     'geprueft': G_EINZELN,
     'fachgebiet': 'Diabetologie; Chirurgie; Wundversorgung',
     'modalitaet': 'Klinisches Farbfoto (Ferse von plantar; Fuß von behandschuhter Hand mit Gazetupfer gehalten)',
     'modalitaet_kurz': 'Hautfoto',
     'koerperregion': 'Ferse (plantar), Fuß',
     'befund_kurz': 'Neuropathisches-Fersenulkus',
     'titel': 'Neuropathisches Fersenulkus bei Diabetes mellitus',
     'diagnose': 'Neuropathisches Ulkus der Ferse bei diabetischem Fußsyndrom',
     'beschreibung': 'Klinisches Farbfoto der Fußsohle im Fersenbereich; der Fuß wird von einer behandschuhten Hand '
                     'mit Gazetupfer gehalten, im Hintergrund ein Behandlungsraum. Am plantaren Fersenpol ein rundes, '
                     'scharf begrenztes, wie ausgestanztes Ulkus von etwa 1,5 bis 2 cm Durchmesser mit hellrotem, '
                     'feucht glänzendem Granulationsgewebe am Grund. Das Ulkus ist von einem weißlich-gelblichen, '
                     'mazerierten Hornhautwall (Kallus) umgeben; am unteren Rand frische Blutauflagerungen. Die '
                     'umgebende Fersenhaut ist feucht glänzend, ohne flächige Rötung, Nekrose oder Eiter.',
     'lernhinweise': 'Neuropathische Ulzera entstehen an druckbelasteten Stellen (Ferse, Metatarsalköpfchen, '
                     'Großzehe) bei gestörter Schutzsensibilität: schmerzarm, wie ausgestanzt, mit Kallusrand. '
                     'Abgrenzung zum ischämischen Ulkus (Akren, fehlende Fußpulse, blasser oder nekrotischer Grund); '
                     'Einteilung nach Wagner bzw. University of Texas, Therapie: Druckentlastung, Débridement, '
                     'Infektkontrolle, Durchblutung prüfen.',
     'patient': 'unbekannt',
     'vielfalt': 'Typischer Fall eines neuropathischen Ulkus an der Ferse mit Kallusrand; andere Lokalisation als '
                 'die häufigeren Vorfußulzera.'},
    # ---- Ergänzung 19.12.2026: Originale einzeln und schonend vorgeladen (--vorladen), Lizenz je Datei live ----
    {'datei': 'File:Chest radiograph of a lung with Kerley B lines - annotated.jpg',
     'art': 'roentgen',
     'geprueft': G_EINZELN,
     'fachgebiet': 'Radiologie; Kardiologie; Innere Medizin',
     'modalitaet': 'Röntgen-Thorax p.a. (Thoraxübersicht); Pfeile aus der Originaldatei',
     'modalitaet_kurz': 'Roentgen-Thorax',
     'koerperregion': 'Thorax',
     'befund_kurz': 'Kerley-B-Linien',
     'titel': 'Kerley-B-Linien bei Herzinsuffizienz (Röntgen-Thorax, Pfeile)',
     'diagnose': 'Interstitielle Lungenstauung mit Kerley-B-Linien bei kongestiver Herzinsuffizienz (laut '
                 'Dateibeschreibung Stadium II)',
     'beschreibung': 'Posterior-anteriore Thoraxübersicht (Patient links = Bild rechts). Über dem oberen Mediastinum '
                     'projizieren sich mehrere Drahtcerclagen nach medianer Sternotomie (Zustand nach '
                     'Bypassoperation). Das Herz ist deutlich vergrößert, die Lungengefäße sind perihilär betont und '
                     'die Lungenzeichnung ist beidseits vermehrt netzig-interstitiell. In der linken Lungenperipherie '
                     'basal-lateral feine, kurze, waagerechte Linien, die bis an die Pleura heranreichen '
                     '(Kerley-B-Linien); vier schwarze Pfeile am rechten Bildrand zeigen auf sie. Rechts ist die kleine '
                     'Fissur als feine Linie verdickt abgrenzbar (laut Dateibeschreibung wenig Flüssigkeit im '
                     'Interlobärspalt).',
     'lernhinweise': 'Kerley-B-Linien sind 1–2 cm lange, waagerechte Linien in der basal-lateralen Lungenperipherie, '
                     'die bis zur Pleura reichen: verdickte, flüssigkeitsgefüllte interlobuläre Septen beim '
                     'interstitiellen Lungenödem. Stadien der Lungenstauung: Gefäßumverteilung, dann interstitielles '
                     'Ödem (Kerley-Linien, verdickte Fissuren, peribronchiale Manschetten), dann alveoläres Ödem; '
                     'Differenzialdiagnose u. a. Lymphangiosis carcinomatosa.',
     'patient': 'männlich, 83 Jahre (laut Dateibeschreibung)',
     'extra': 'Die vier Pfeile stammen aus der Originaldatei („annotated“).',
     'vielfalt': 'Typischer Fall: Kerley-B-Linien links basal-lateral bei Kardiomegalie, Zustand nach '
                 'Bypassoperation (Sternalcerclagen).'},
]  # AUSWAHL-ENDE


def _stem(a: dict) -> str:
    return a.get("stem") or "WM-" + kt.slug(a["datei"][5:].rsplit(".", 1)[0], 60)


def main(alle: bool = False):
    """AUSWAHL verarbeiten. Einträge, deren Staging-Datei schon im Manifest steht, bleiben unverändert
    (sonst würden Abrufdatum in ``hinweise``/``zitation`` und die Reihenfolge neu geschrieben); mit ``--alle``
    werden alle Einträge neu geprüft und geschrieben."""
    datum = time.strftime("%d.%m.%Y")
    m = kt.Manifest(KEY)
    vorhanden = {r["staging_datei"] for r in m.entries() if Path(r["staging_datei"]).exists()}
    offen = [a for a in AUSWAHL if alle or not any(str(STAGING / f"{_stem(a)}{x}") in vorhanden
                                                   for x in (".jpg", ".png"))]
    print(f"{len(AUSWAHL) - len(offen)} Einträge bereits im Manifest (unverändert), {len(offen)} zu verarbeiten")
    meta = {e["titel"]: e for e in info([a["datei"] for a in offen])} if offen else {}
    n = 0
    for a in offen:
        e = meta.get(a["datei"])
        stem = _stem(a)
        liz, grund = lizenz(e) if e else (None, "Datei nicht gefunden")
        if not liz:
            print(f"{a['datei']}: VERWORFEN – {grund}")
            for ext in (".jpg", ".png"):
                m.remove(str(STAGING / f"{stem}{ext}"))
            continue
        src = original_laden(e)
        dst, notiz = aufbereiten(src, stem, a["art"], a.get("crop"))
        # Urheber exakt aus extmetadata (Artist, sonst Credit); fest hinterlegte Angabe nur, wenn beide fehlen/unbrauchbar
        urheber = a.get("urheber") or e["artist"] or e["credit"] or "unbekannt"
        # verlangt die Lizenzvorlage eine bestimmte Namensnennung (Feld Attribution), wird genau diese verwendet
        nennung = e.get("attribution") or urheber
        bearb = not notiz.startswith("unverändert")
        hinweise = [f"Lizenz dieser Datei aus der Commons-API geprüft (extmetadata, abgerufen {datum}): "
                    f"LicenseShortName „{e['lizenz_kurz']}“, UsageTerms „{e['usage_terms']}“, "
                    f"Artist „{e['artist']}“, Credit „{e['credit'][:200]}“"
                    + (f", Attribution „{e['attribution']}“" if e.get("attribution") else "") + "."]
        if liz.startswith("CC BY-SA"):
            hinweise.append("CC BY-SA: Bearbeitungen wieder unter CC BY-SA.")
        if a.get("extra"):
            hinweise.append(a["extra"])
        hinweise.append("Datenschutz geprüft: kein Gesicht, keine Namen/Daten/IDs im Bild.")
        zusatz = {k: a[k] for k in ("vielfalt", "achtung") if a.get(k)}
        m.add(**zusatz,
              staging_datei=str(dst), fachgebiet=a["fachgebiet"], modalitaet=a["modalitaet"],
              modalitaet_kurz=a["modalitaet_kurz"], koerperregion=a["koerperregion"], befund_kurz=a["befund_kurz"],
              titel=a["titel"], diagnose=a["diagnose"], beschreibung=a["beschreibung"],
              lernhinweise=a["lernhinweise"], patient=a["patient"],
              label_original=(e["beschreibung"] or e["objekt"] or a["datei"])[:600],
              original_id=a["datei"], original_url=e["url"], datensatz_url=e["seite"],
              lizenz=liz, lizenz_url=lizenz_url(liz, e), urheber=urheber,
              namensnennung=f"Bild: {nennung}, Wikimedia Commons, {liz}{', bearbeitet' if bearb else ''}",
              zitation=(f"{urheber}{' (' + e['datum'][:10] + ')' if e['datum'] else ''}. {a['datei'][5:]}. "
                        f"Wikimedia Commons. {e['seite']} (abgerufen am {datum})."),
              bearbeitung=notiz, hinweise=" ".join(hinweise), geprueft=a.get("geprueft") or G_EINZELN)
        n += 1
    print(f"{n} Einträge geschrieben; Manifest {m.path}: {len(m.entries())} Einträge")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--suchen":
        suchen(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "--mix":
        # gemischte Warteschlange: kat:Category:X | pre:Dateinamenpräfix | such:Volltext
        for a in sys.argv[2:]:
            art, _, wert = a.partition(":")
            try:
                {"kat": kategorie, "pre": praefix, "such": lambda w: suchen([w])}[art](wert)
            except Exception as ex:  # noqa: BLE001
                print(f"!! {a}: {ex}", flush=True)
    elif len(sys.argv) > 1 and sys.argv[1] == "--katsuche":
        katsuche(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "--kategorie":
        for k in sys.argv[2:]:
            kategorie(k)
    elif len(sys.argv) > 1 and sys.argv[1] == "--info":
        for e in info(sys.argv[2:]):
            print(json.dumps(e, ensure_ascii=False, indent=1), lizenz(e))
    elif len(sys.argv) > 1 and sys.argv[1] == "--laden":
        laden_und_vorschau(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "--vorladen":
        vorladen(sys.argv[2:])
    else:
        main(alle="--alle" in sys.argv[1:])
