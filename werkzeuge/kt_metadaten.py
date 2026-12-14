"""Verlustfreies Einbetten von Klinik-Trainer-Metadaten in PNG- und JPEG-Dateien.

- PNG: vorhandene Text-/EXIF-/Zeit-Chunks (tEXt, zTXt, iTXt, eXIf, tIME) werden entfernt,
  dann iTXt-Chunks (Title, Description, Author, Copyright, Source, Comment, Software) und ein
  XMP-Paket ("XML:com.adobe.xmp") direkt hinter IHDR eingefügt. Pixeldaten bleiben unverändert.
- JPEG: vorhandene APP1 (EXIF/XMP), APP13 (IPTC) und COM-Segmente werden entfernt (Datenschutz,
  z. B. GPS-Daten aus Smartphone-Fotos), dann ein neues EXIF-Segment (ASCII-Felder, Ausrichtung
  bleibt erhalten) und ein XMP-Segment eingefügt. Die komprimierten Bilddaten bleiben unverändert.
"""
from __future__ import annotations

import struct
import zlib
from xml.sax.saxutils import escape

from PIL import Image

from kt_common import slug  # noqa: F401  (für ASCII-Transliteration genutzt)

_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_DROP_PNG = {b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"tIME"}
XMP_NS_KT = "urn:klinik-trainer:bildarchiv:1.0"


def _ascii(text: str, maxlen: int = 1800) -> str:
    repl = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss",
            "–": "-", "—": "-", "„": '"', "“": '"', "”": '"', "’": "'", "‚": "'", "×": "x",
            "µ": "u", "°": " Grad", "≥": ">=", "≤": "<=", "→": "->", "±": "+/-"}
    for k, v in repl.items():
        text = text.replace(k, v)
    out = text.encode("ascii", "replace").decode("ascii").replace("?", "?")
    return out[:maxlen]


def build_xmp(m: dict) -> str:
    def alt(v):
        return f'<rdf:Alt><rdf:li xml:lang="x-default">{escape(v)}</rdf:li></rdf:Alt>'

    def bag(vals):
        return "<rdf:Bag>" + "".join(f"<rdf:li>{escape(v)}</rdf:li>" for v in vals if v) + "</rdf:Bag>"

    return (
        '<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about=""'
        ' xmlns:dc="http://purl.org/dc/elements/1.1/"'
        ' xmlns:xmpRights="http://ns.adobe.com/xap/1.0/rights/"'
        ' xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/"'
        f' xmlns:kt="{XMP_NS_KT}">'
        f"<dc:identifier>{escape(m['kt_id'])}</dc:identifier>"
        f"<dc:title>{alt(m['titel'])}</dc:title>"
        f"<dc:description>{alt(m['beschreibung'])}</dc:description>"
        f"<dc:creator><rdf:Seq><rdf:li>{escape(m['urheber'])}</rdf:li></rdf:Seq></dc:creator>"
        f"<dc:rights>{alt(m['lizenz'] + ' – ' + m['namensnennung'])}</dc:rights>"
        f"<dc:source>{escape(m['datensatz_url'])}</dc:source>"
        f"<dc:subject>{bag([m['fachgebiet'], m['modalitaet'], m['diagnose']])}</dc:subject>"
        f"<xmpRights:Marked>{'False' if m['lizenz'].startswith(('Public Domain', 'CC0')) else 'True'}</xmpRights:Marked>"
        f"<xmpRights:UsageTerms>{alt(m['namensnennung'] + ' | Lizenz: ' + m['lizenz'] + ' ' + m['lizenz_url'])}</xmpRights:UsageTerms>"
        f"<xmpRights:WebStatement>{escape(m['lizenz_url'])}</xmpRights:WebStatement>"
        f"<photoshop:Credit>{escape(m['namensnennung'])}</photoshop:Credit>"
        f"<photoshop:Source>{escape(m['datenbank'])}</photoshop:Source>"
        f"<kt:ID>{escape(m['kt_id'])}</kt:ID>"
        f"<kt:Quelle>{escape(m['datenbank'])}</kt:Quelle>"
        f"<kt:Diagnose>{escape(m['diagnose'])}</kt:Diagnose>"
        f"<kt:Modalitaet>{escape(m['modalitaet'])}</kt:Modalitaet>"
        f"<kt:OriginalID>{escape(m['original_id'])}</kt:OriginalID>"
        f"<kt:Bearbeitung>{escape(m['bearbeitung'])}</kt:Bearbeitung>"
        "</rdf:Description></rdf:RDF></x:xmpmeta>"
        '<?xpacket end="w"?>'
    )


# ----------------------------------------------------------------------------- PNG
def _png_chunk(ctype: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)


def _itxt(keyword: str, text: str, lang: str = "de") -> bytes:
    data = keyword.encode("latin-1") + b"\x00" + b"\x00\x00" + lang.encode("ascii") + b"\x00" + b"\x00" + text.encode("utf-8")
    return _png_chunk(b"iTXt", data)


def embed_png(src_bytes: bytes, m: dict) -> bytes:
    if not src_bytes.startswith(_PNG_SIG):
        raise ValueError("keine PNG-Datei")
    pos = 8
    chunks = []
    while pos < len(src_bytes):
        (length,) = struct.unpack(">I", src_bytes[pos:pos + 4])
        ctype = src_bytes[pos + 4:pos + 8]
        end = pos + 12 + length
        chunks.append((ctype, src_bytes[pos:end]))
        pos = end
        if ctype == b"IEND":
            break
    new = [
        _itxt("Title", f"{m['kt_id']} – {m['titel']}"),
        _itxt("Description", m["beschreibung"]),
        _itxt("Author", m["urheber"]),
        _itxt("Copyright", f"{m['lizenz']} – {m['namensnennung']} ({m['lizenz_url']})"),
        _itxt("Source", m["datensatz_url"]),
        _itxt("Comment", f"Klinik Trainer Bildarchiv {m['kt_id']} | Quelle: {m['datenbank']} | Bearbeitung: {m['bearbeitung']}"),
        _itxt("Software", "Klinik Trainer Bildarchiv"),
        _png_chunk(b"iTXt", b"XML:com.adobe.xmp\x00\x00\x00\x00\x00" + build_xmp(m).encode("utf-8")),
    ]
    out = [_PNG_SIG]
    for ctype, raw in chunks:
        if ctype in _DROP_PNG:
            continue
        out.append(raw)
        if ctype == b"IHDR":
            out.extend(new)
    return b"".join(out)


# ----------------------------------------------------------------------------- JPEG
def _exif_bytes(m: dict, orientation: int | None) -> bytes:
    ex = Image.Exif()
    ex[0x010E] = _ascii(f"{m['kt_id']} - {m['titel']}: {m['diagnose']}", 1000)  # ImageDescription
    ex[0x013B] = _ascii(m["urheber"], 300)                                          # Artist
    ex[0x8298] = _ascii(f"{m['lizenz']} - {m['namensnennung']}", 1000)              # Copyright
    ex[0x0131] = "Klinik Trainer Bildarchiv"                                        # Software
    if orientation and orientation != 1:
        ex[0x0112] = orientation
    data = ex.tobytes()
    if not data.startswith(b"Exif\x00\x00"):
        data = b"Exif\x00\x00" + data
    return data


def _segment(marker: int, payload: bytes) -> bytes:
    if len(payload) + 2 > 0xFFFF:
        raise ValueError("JPEG-Segment zu groß")
    return bytes([0xFF, marker]) + struct.pack(">H", len(payload) + 2) + payload


def embed_jpeg(src_bytes: bytes, m: dict, orientation: int | None) -> bytes:
    if not src_bytes.startswith(b"\xff\xd8"):
        raise ValueError("keine JPEG-Datei")
    pos = 2
    kept = []
    while pos < len(src_bytes):
        if src_bytes[pos] != 0xFF:
            raise ValueError("JPEG-Struktur unerwartet")
        marker = src_bytes[pos + 1]
        if marker == 0xFF:  # Füllbyte
            pos += 1
            continue
        if marker == 0xDA:  # SOS: Rest unverändert übernehmen
            rest = src_bytes[pos:]
            break
        if 0xD0 <= marker <= 0xD7 or marker == 0x01:
            kept.append(src_bytes[pos:pos + 2])
            pos += 2
            continue
        (length,) = struct.unpack(">H", src_bytes[pos + 2:pos + 4])
        seg = src_bytes[pos:pos + 2 + length]
        pos += 2 + length
        if marker in (0xE1, 0xED, 0xFE):  # APP1 (EXIF/XMP), APP13 (IPTC), COM -> entfernen
            continue
        kept.append(seg)
    else:
        raise ValueError("kein SOS-Marker gefunden")
    xmp = b"http://ns.adobe.com/xap/1.0/\x00" + build_xmp(m).encode("utf-8")
    new_segments = [_segment(0xE1, _exif_bytes(m, orientation)), _segment(0xE1, xmp)]
    # nach APP0 (JFIF) einfügen, sonst direkt hinter SOI
    out = [b"\xff\xd8"]
    inserted = False
    for seg in kept:
        out.append(seg)
        if not inserted and seg[:2] == b"\xff\xe0":
            out.extend(new_segments)
            inserted = True
    if not inserted:
        out.insert(1, b"".join(new_segments))
    out.append(rest)
    return b"".join(out)
