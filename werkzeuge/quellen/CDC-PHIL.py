#!/usr/bin/env python3
"""CDC Public Health Image Library (PHIL) – kuratierte Auswahl klassischer Infektions-Blickdiagnosen.

Quelle: https://wwwn.cdc.gov/phil/ (phil.cdc.gov leitet dorthin um).

Ablauf
------
1. ``--suchen BEGRIFF [BEGRIFF ...]``: Schnellsuche (ASP.NET-Formular ``QuickSearch.aspx``, nur „Photos“),
   Umschalten auf die Ergebnisansicht „Full“ (zeigt Bildunterschriften), Kandidaten mit Caption nach
   ``raw/CDC-PHIL/suche/<begriff>.json``; Vorschaubilder (``<id>_lores.jpg``, 700 px) und Kontaktbögen nach
   ``staging/CDC-PHIL/_intern/``. Nur zur Vorauswahl.
2. Ohne Argumente: für jede Bild-ID in ``AUSWAHL``
   - Detailseite ``Details.aspx?pid=<id>`` laden und die Lizenz **dieses Bildes** prüfen
     (Feld „Copyright Restrictions“, ``lblCopyRight``). Akzeptiert wird nur der Gemeinfrei-Text
     („Permission is not required for public domain images …“); Bilder mit „This image is copyright
     protected …“ oder mit Copyright-/Fremdrechte-Hinweisen in der Caption werden verworfen.
   - Hochauflösende Originaldatei ``PHIL_Images/<id>/<id>.tif`` (Link „Click here for hi-resolution image“)
     nach ``raw/CDC-PHIL/`` laden, in RGB umwandeln, ggf. auf 2048 px (längste Seite) verkleinern und als
     JPEG (Qualität 92) nach ``staging/CDC-PHIL/`` schreiben.
   - Manifest-Eintrag (deutsche Texte aus ``AUSWAHL``) über ``kt.Manifest("CDC-PHIL").add``.

Hinweis zur Lizenzprüfung (Stand Dezember 2026): Die PHIL-Detailseiten verwenden für gemeinfreie Bilder
nicht mehr den früheren Wortlaut „None - This image is in the public domain and thus free of any copyright
restrictions“, sondern „Permission is not required for public domain images, however, these images are
provided by CDC …“. Urheberrechtlich geschützte Bilder tragen dagegen „This image is copyright protected …“.
Das Feld ist bildspezifisch (geprüft an IDs 25327, 22523, 14384, 5290, 5269 = geschützt).
Laut PHIL-FAQ zeigt genau dieses Feld an, ob ein Bild gemeinfrei oder geschützt ist.

Aufruf: ``python3 -I /home/user/Klinik-Trainer/werkzeuge/quellen/CDC-PHIL.py [--suchen ...]``
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401,E702

import html
import json
import re
import time
from pathlib import Path

from PIL import Image

KEY = "CDC-PHIL"
BASE = "https://wwwn.cdc.gov/phil/"
RAW = kt.raw_dir(KEY)
STAGING = kt.staging_dir(KEY)
INTERN = STAGING / "_intern"

PD_MARKER = "Permission is not required for public domain images"
CR_MARKER = "copyright protected"
VERDAECHTIG = re.compile(r"copyright|property of|with permission|permission of|courtesy of .*journal|©",
                         re.I)


# --------------------------------------------------------------------------- HTTP-Helfer
def _sess():
    return kt._sess()


def _hidden(t: str) -> dict:
    """Versteckte ASP.NET-Formularfelder (__VIEWSTATE, __EVENTVALIDATION …)."""
    return {m.group(1): html.unescape(m.group(2)) for m in
            re.finditer(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"', t)}


def _text(fragment: str) -> str:
    fragment = re.sub(r"<br\s*/?>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _post(url, data):
    for attempt in range(4):
        try:
            r = _sess().post(url, data=data, timeout=120)
            r.raise_for_status()
            return r
        except Exception:  # noqa: BLE001
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"POST fehlgeschlagen: {url}")


def _get(url):
    for attempt in range(4):
        try:
            r = _sess().get(url, timeout=120)
            r.raise_for_status()
            return r
        except Exception:  # noqa: BLE001
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"GET fehlgeschlagen: {url}")


# --------------------------------------------------------------------------- Suche (Vorauswahl)
QS = "ctl00$contentArea2$ucQuickSearch$"


def _parse_full_view(t: str) -> list[dict]:
    """Ergebniszeilen der Ansicht „Full“: ID, Caption, Datum, Content Provider, Photo Credit."""
    out = []
    for blk in t.split('<td class="attribute-label">ID#</td>')[1:]:
        vals = re.findall(r'<td class="attribute-label">([^<]+)</td>\s*<td[^>]*class="attribute-value">(.*?)</td>',
                          '<td class="attribute-label">ID#</td>' + blk, re.S)
        d = {k.strip(): _text(v) for k, v in vals}
        if d.get("ID#"):
            out.append({"id": int(d["ID#"]), "caption": d.get("Description", "").replace("Caption: ", "", 1),
                        "datum": d.get("Creation Date", ""), "provider": d.get("Content Provider", ""),
                        "credit": d.get("Photo Credit", "")})
    return out


def suche(begriff: str, seiten: int = 2) -> list[dict]:
    """Schnellsuche (nur Fotos) -> Ergebnisansicht „Full“ -> bis zu ``seiten`` Ergebnisseiten."""
    r = _get(BASE + "QuickSearch.aspx")
    d = _hidden(r.text)
    d.update({QS + "txtQuickKeywords": begriff, QS + "bntSearch": "Search",
              QS + "chkTypes$chkTypes_0": "Photo"})
    r = _post(BASE + "QuickSearch.aspx", d)
    m = re.search(r"__doPostBack\(&#39;([^&]*hlViewTypes)&#39;", r.text)
    if not m:
        return []
    d = _hidden(r.text)
    d.update({"__EVENTTARGET": m.group(1), "__EVENTARGUMENT": ""})
    r = _post(r.url, d)
    d = _hidden(r.text)
    d.update({QS + "ucDisplayImages1$btnFull.x": "5", QS + "ucDisplayImages1$btnFull.y": "5",
              QS + "txtQuickKeywords": begriff, QS + "chkTypes$chkTypes_0": "Photo"})
    r = _post(r.url, d)
    treffer = _parse_full_view(r.text)
    for seite in range(2, seiten + 1):
        # Blättern in der Ansicht „Full“: __doPostBack('...$gvFull', 'Page$<n>')
        m = re.search(r"__doPostBack\(&#39;([^&]+gvFull)&#39;,&#39;Page\$%d&#39;\)" % seite, r.text)
        if not m:
            break
        d = _hidden(r.text)
        d.update({"__EVENTTARGET": m.group(1), "__EVENTARGUMENT": f"Page${seite}"})
        r = _post(r.url, d)
        treffer += _parse_full_view(r.text)
        time.sleep(1)
    return treffer


def suchen(begriffe: list[str], seiten: int = 2):
    """Kandidatenlisten + Vorschau-Kontaktbögen (nur intern)."""
    (RAW / "suche").mkdir(parents=True, exist_ok=True)
    for b in begriffe:
        res = suche(b, seiten)
        (RAW / "suche" / f"{kt.slug(b)}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
        paths, labels = [], []
        for e in res:
            p = RAW / "lores" / f"{e['id']}_lores.jpg"
            try:
                kt.download(f"{BASE}PHIL_Images/{e['id']}/{e['id']}_lores.jpg", p)
                paths.append(p)
                labels.append(f"{e['id']} {e['provider'][:30]}")
            except Exception as ex:  # noqa: BLE001
                print("Vorschau fehlt", e["id"], ex)
        if paths:
            kt.contact_sheet(paths, INTERN / f"suche_{kt.slug(b)}.jpg", cols=4, cell=360, labels=labels)
        print(f"{b}: {len(res)} Treffer")
        for e in res:
            print(f"  {e['id']:>6} | {e['datum'][:10]:10} | {e['provider'][:40]:40} | {e['caption'][:230]}")
        time.sleep(1)


# --------------------------------------------------------------------------- Detailseite + Lizenz
def details(pid: int) -> dict:
    t = _get(f"{BASE}Details.aspx?pid={pid}").text

    def span(sid):
        m = re.search(r'<span id="%s"[^>]*>(.*?)</span>\s*</td>' % sid, t, re.S)
        return _text(m.group(1)) if m else ""

    hires = re.search(r'id="hlHighResDownload"[^>]*>([^<]*)<', t)
    # Vorschaubild-URL der Detailseite; die hochauflösende TIFF-Datei liegt im selben Ordner
    # (teils PHIL_Images/<id>/, teils PHIL_Images/<datum>/<hash>/)
    lores = re.search(r'id="imgURL2"[^>]*src="([^"]+)"', t)
    lores_url = re.sub(r"(?<!:)/{2,}", "/", lores.group(1)) if lores else ""
    return {"id": span("lblID"), "caption": span("lblDesc"), "provider": span("lblContprov"),
            "datum": span("lblCretDt"), "credit": span("lblPhotoCredit"), "copyright": span("lblCopyRight"),
            "hires": hires.group(1).strip() if hires else "", "lores_url": lores_url,
            "tif_url": lores_url.replace("_lores.jpg", ".tif") if lores_url else "",
            "detail_url": f"{BASE}Details.aspx?pid={pid}"}


def lizenz_ok(d: dict) -> tuple[bool, str]:
    cr = d.get("copyright", "")
    if not cr.startswith(PD_MARKER):
        return False, f"Copyright-Feld nicht gemeinfrei: {cr[:80]!r}"
    if CR_MARKER in cr.lower():
        return False, "als copyright protected markiert"
    if VERDAECHTIG.search(d.get("caption", "")) or VERDAECHTIG.search(d.get("provider", "")):
        return False, "Caption/Provider erwähnt Copyright/Fremdrechte"
    return True, "ok"


# --------------------------------------------------------------------------- Aufbereitung
def hires_laden(d: dict) -> Path:
    return kt.download(d["tif_url"], RAW / "hires" / f"{d['id']}.tif", timeout=300)


def als_jpeg(src: Path, dst: Path, crop=None) -> tuple[Path, str]:
    """TIFF -> RGB-JPEG (Q92), längste Seite max. 2048 px. Gibt Pfad + Bearbeitungsnotiz zurück."""
    Image.MAX_IMAGE_PIXELS = 400_000_000
    with Image.open(src) as im:
        im.load()
        w0, h0 = im.size
        mode0 = im.mode
        # PHIL liefert unter der .tif-URL teils PNG-Dateien aus (Dezember 2026) -> tatsächliches Format nennen
        fmt0 = "TIFF" if im.format == "TIFF" else f"{im.format} (unter .tif-URL ausgeliefert)"
        notiz = [f"Original-{fmt0} {w0}×{h0} px ({mode0}) in RGB-JPEG (Qualität 92) umgewandelt"]
        if mode0 in ("RGBA", "LA"):
            a_min, a_max = im.getchannel("A").getextrema()
            if a_min == 255:
                notiz.append("Alphakanal (vollständig deckend, ohne Bildinhalt) entfernt")
            else:   # teiltransparent -> auf Weiß legen (kam in der Auswahl nicht vor)
                bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
                im = Image.alpha_composite(bg, im.convert("RGBA"))
                notiz.append("teiltransparente Bereiche auf weißen Hintergrund gelegt")
        im = im.convert("RGB")
        if crop:
            if all(isinstance(c, float) for c in crop):      # relativer Ausschnitt (Anteile von Breite/Höhe)
                W, H = im.size
                crop = (round(crop[0] * W), round(crop[1] * H), round(crop[2] * W), round(crop[3] * H))
            im = im.crop(crop)
            notiz.append(f"Bildausschnitt {crop[2]-crop[0]}×{crop[3]-crop[1]} px (x={crop[0]}, y={crop[1]})")
        im2 = kt.fit_max(im, 2048)
        if im2.size != im.size:
            notiz.append(f"auf {im2.size[0]}×{im2.size[1]} px verkleinert")
        dst.parent.mkdir(parents=True, exist_ok=True)
        im2.save(dst, "JPEG", quality=92, optimize=True)
    return dst, "; ".join(notiz)


def vorbereiten(pid: int, crop=None) -> dict:
    """Lizenz der Einzeldatei prüfen, Original-TIFF laden, Staging-JPEG erzeugen."""
    d = details(pid)
    ok, grund = lizenz_ok(d)
    d["lizenz_ok"], d["lizenz_grund"] = ok, grund
    if not ok:
        print(f"PHIL {pid}: VERWORFEN – {grund}")
        return d
    tif = hires_laden(d)
    dst = STAGING / f"PHIL-{pid}.jpg"
    dst, notiz = als_jpeg(tif, dst, crop)
    d["staging"], d["bearbeitung"] = str(dst), notiz
    (RAW / "details").mkdir(parents=True, exist_ok=True)
    (RAW / "details" / f"{pid}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
    return d


# Jede Zeile: PHIL-ID + deutsche Glossartexte. Beschreibungen beruhen auf der visuellen Sichtung der
# vorbereiteten Bilder (KI-Sichtung) und den Angaben der PHIL-Detailseite.
G_EINZELN = "Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
G_BOGEN = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"

AUSWAHL: list[dict] = [
    dict(pid=9875, jahr="2007", historisch=False,
         fachgebiet="Infektiologie; Dermatologie; Allgemeinmedizin",
         modalitaet="Klinisches Farbfoto (Nahaufnahme der Haut)", modalitaet_kurz="Hautfoto",
         koerperregion="Oberarm, Rückseite", befund_kurz="Erythema-migrans",
         titel="Erythema migrans (Lyme-Borreliose) am Oberarm",
         diagnose="Erythema migrans bei Lyme-Borreliose (Borrelia burgdorferi) nach Zeckenstich",
         beschreibung=(
             "Klinisches Farbfoto der Rückseite des Oberarms einer erwachsenen Frau im Hochformat. "
             "In der Bildmitte ein großes, ovales Erythem mit Zielscheibenmuster (bull's eye): kräftig rotes, "
             "unscharf begrenztes Zentrum an der Stelle des Zeckenstichs, darum eine blassere, fast hautfarbene "
             "Zone und außen ein breiter rosaroter Ring, der nicht überall gleich kräftig ausgeprägt ist. "
             "Bläschen, Krusten oder Schuppung sind nicht zu erkennen, die übrige Haut ist unauffällig. "
             "Am unteren Bildrand blaues Untersuchungshemd, links dunkler Hintergrund; kein Gesicht im Bild."),
         lernhinweise=(
             "Erythema migrans ist eine Blickdiagnose des Frühstadiums der Lyme-Borreliose (typisch ≥ 5 cm, "
             "zentrifugal wandernd, Tage bis Wochen nach dem Stich) und wird ohne Serologie antibiotisch behandelt "
             "(z. B. Doxycyclin). Abgrenzen: lokale Stichreaktion (< 5 cm, innerhalb von 48 h), Erysipel, "
             "Tinea corporis (schuppender Rand)."),
         patient="weiblich, erwachsen (Alter unbekannt)", extra=""),
    dict(pid=3168, jahr="1958", historisch=True,
         fachgebiet="Infektiologie; Pädiatrie; Dermatologie",
         modalitaet="Klinisches Farbfoto (historisches Diapositiv, Nahaufnahme der Haut)", modalitaet_kurz="Hautfoto",
         koerperregion="Abdomen (Bauchhaut)", befund_kurz="Masern-Exanthem",
         titel="Masernexanthem am Bauch (3. Exanthemtag)",
         diagnose="Masern (Morbilli) – makulopapulöses Exanthem am 3. Tag",
         beschreibung=(
             "Historisches klinisches Farbfoto (1958) der Bauchhaut drei Tage nach Beginn des Masernexanthems, "
             "Querformat, Nahaufnahme. Dicht stehende, kleine rötliche Makulae und Papeln, die stellenweise zu "
             "größeren, unregelmäßig begrenzten Flecken konfluieren (grobfleckig-makulopapulöses, morbilliformes "
             "Exanthem); dazwischen Inseln normal gefärbter Haut. Am linken Bildrand im unteren Drittel ist der "
             "Nabel angeschnitten. Bläschen, Pusteln oder Krusten fehlen. Aufnahme aus dem New York "
             "Hospital–Cornell Medical Center."),
         lernhinweise=(
             "Das Masernexanthem beginnt am 3.–5. Krankheitstag hinter den Ohren/im Gesicht, breitet sich "
             "kraniokaudal aus und konfluiert; voraus gehen hohes Fieber, Konjunktivitis, Schnupfen, Husten und "
             "Koplik-Flecken. DD: Röteln (feinfleckig, nicht konfluierend), Exanthema subitum, Scharlach, "
             "Arzneimittelexanthem; Meldepflicht schon bei Verdacht."),
         patient="unbekannt", extra=""),
    dict(pid=6111, jahr="1958", historisch=True,
         fachgebiet="Infektiologie; Pädiatrie; Mund-Kiefer-Gesichtschirurgie/HNO",
         modalitaet="Klinisches Farbfoto der Mundhöhle (historisches Diapositiv)", modalitaet_kurz="Mundhoehle-Foto",
         koerperregion="Mundhöhle, Wangenschleimhaut", befund_kurz="Koplik-Flecken",
         titel="Koplik-Flecken an der Wangenschleimhaut (Masern, präeruptiv)",
         diagnose="Masern – Koplik-Flecken am 3. präeruptiven Tag",
         beschreibung=(
             "Historisches klinisches Farbfoto (1958) mit Blick in die geöffnete Mundhöhle auf die "
             "Wangenschleimhaut am dritten Tag vor Ausbruch des Masernexanthems. Die Wange wird rechts im Bild mit "
             "einem dunklen, durchscheinenden Spatel abgehalten; links die Zunge, in der Mitte zwei Backenzähne mit "
             "dunkel verfärbten Fissuren (Karies), oben und unten die Lippen. Die Wangenschleimhaut ist gerötet und "
             "zeigt mehrere "
             "kleine, hellrote Flecken, auf denen vereinzelt winzige weißliche Pünktchen zu erkennen sind; "
             "daneben feucht glänzende Lichtreflexe des Speichels. Die klassischen kalkspritzerartigen weißen "
             "Punkte sind in dieser Aufnahme nur zart ausgeprägt; kein Gesicht über die Lippen hinaus im Bild."),
         lernhinweise=(
             "Koplik-Flecken sind pathognomonisch für Masern und erscheinen 1–2 Tage vor dem Exanthem an der "
             "Wangenschleimhaut gegenüber den Molaren (weiße Pünktchen auf rotem Grund, nicht abwischbar). "
             "DD: Soor (abwischbare Beläge), Aphthen, Fordyce-Drüsen."),
         patient="unbekannt",
         extra="Befund fein: weiße Pünktchen nur bei Vergrößerung erkennbar; kariöse Zähne als Nebenbefund."),
    dict(pid=712, jahr="1978", historisch=True,
         fachgebiet="Infektiologie; Pädiatrie; Dermatologie",
         modalitaet="Klinisches Farbfoto (historisches Diapositiv)", modalitaet_kurz="Hautfoto",
         koerperregion="Rücken, rechte Flanke und Gesäß (Kleinkind)", befund_kurz="Roeteln-Exanthem",
         titel="Rötelnexanthem am Rücken eines Kleinkindes",
         diagnose="Röteln (Rubella) – Exanthem",
         beschreibung=(
             "Klinisches Farbfoto (1978) des Rumpfes eines sitzenden Kleinkindes von rechts hinten (Rücken, "
             "rechte Flanke, rechter Arm angeschnitten, unten Gesäß), Hochformat. Über die gesamte sichtbare Haut "
             "verteilt kleine, blass- bis hellrote Makulae und flache Papeln, überwiegend einzeln stehend und "
             "nicht konfluierend; über der rechten Flanke und dem unteren Rücken dichter stehend mit flächiger "
             "Rötung. Keine Bläschen, Pusteln oder Krusten. Weiße Unterlage; kein Gesicht im Bild."),
         lernhinweise=(
             "Das Rötelnexanthem ist feinfleckig, hellrot und konfluiert meist nicht (anders als Masern); "
             "typisch sind nuchale und retroaurikuläre Lymphknotenschwellungen und ein milder Verlauf. "
             "Klinisch nicht sicher von anderen Virusexanthemen abzugrenzen – Labordiagnostik, v. a. wegen der "
             "Rötelnembryopathie bei Infektion in der Schwangerschaft."),
         patient="Kleinkind, Geschlecht unbekannt", extra=""),
    dict(pid=25240, jahr="1962", historisch=True,
         fachgebiet="Infektiologie; Dermatologie",
         modalitaet="Klinisches Farbfoto (historisches Diapositiv)", modalitaet_kurz="Hautfoto",
         koerperregion="Rumpfrückseite (Rücken, Flanke, Hüftregion)", befund_kurz="Varizellen-Erwachsene",
         titel="Varizellen (Windpocken) am Rücken einer Erwachsenen, Tag 6",
         diagnose="Varizellen (Windpocken) am 6. Krankheitstag, Varizella-Zoster-Virus",
         beschreibung=(
             "Historisches klinisches Farbfoto (1962) der Rumpfrückseite einer auf der Seite liegenden erwachsenen "
             "Frau mit dunkler Hautfarbe am 6. Krankheitstag, weiße Unterlage. In der oberen Bildmitte quer "
             "verlaufende Hautfalten, rechts eine gerundete Körperpartie mit feinen Dehnungsstreifen (Striae), um die "
             "das heruntergezogene blaue Hemd liegt (am ehesten Hüft-/Gesäßregion; Perspektive nicht ganz eindeutig). "
             "Über die gesamte sichtbare Haut verstreut zahlreiche Effloreszenzen "
             "verschiedener Stadien nebeneinander: kleine Papeln, einzelne weißliche Bläschen und vor allem "
             "dunkle, teils von einem hellen Hof umgebene Krusten. Die Läsionen sind locker und relativ "
             "gleichmäßig verteilt, ohne dermatombezogene Anordnung. Kein Gesicht im Bild."),
         lernhinweise=(
             "Typisch für Varizellen ist der „Sternenhimmel“: Papeln, Bläschen und Krusten gleichzeitig, "
             "stammbetont, mit Befall von Kopfhaut und Schleimhäuten. Abgrenzung zu Pocken/Mpox (Läsionen im "
             "gleichen Stadium, zentrifugal) und zum dermatomgebundenen Zoster; Erwachsene haben ein höheres "
             "Risiko für eine Varizellenpneumonie."),
         patient="weiblich, erwachsen (Alter unbekannt)", extra=""),
    dict(pid=21507, jahr="1966", historisch=True,
         fachgebiet="Infektiologie; Dermatologie; Neurologie",
         modalitaet="Klinisches Farbfoto (historisches Diapositiv)", modalitaet_kurz="Hautfoto",
         koerperregion="Rumpf (Dermatome Th10–Th11)", befund_kurz="Herpes-zoster-Th10-Th11",
         titel="Herpes zoster im Bereich der Dermatome Th10–Th11",
         diagnose="Herpes zoster (Gürtelrose), Varizella-Zoster-Virus, Dermatome Th10–Th11",
         beschreibung=(
             "Historisches klinisches Farbfoto (1966) eines Ausschnitts der Rumpfhaut im Hochformat. "
             "Gruppiert stehende, teils konfluierende rötlich-livide Papeln und Bläschen auf gerötetem Grund, "
             "angeordnet in einem quer bis leicht schräg verlaufenden, bandförmigen Areal, das laut "
             "Originalbeschreibung den Dermatomen Th10–Th11 entspricht. Oberhalb und unterhalb des Bandes ist die "
             "Haut unauffällig. Am unteren Bildrand ist ein dunkler Hosenbund angeschnitten; kein Gesicht im Bild."),
         lernhinweise=(
             "Herpes zoster: einseitige, dermatombezogene Gruppen von Bläschen auf gerötetem Grund, die die "
             "Mittellinie nicht überschreiten; oft gehen Schmerzen oder Parästhesien voraus. Frühe antivirale "
             "Therapie (innerhalb von 72 h) und Schmerztherapie; bei mehreren Dermatomen oder Dissemination an "
             "Immunsuppression denken."),
         patient="unbekannt", extra="Originalbeschreibung nennt den Ausschlag „maculopapular“; vgl. PHIL 21505 (Detailaufnahme)."),
    dict(pid=12763, jahr="1997", historisch=False,
         fachgebiet="Infektiologie; Tropenmedizin; Dermatologie",
         modalitaet="Klinisches Farbfoto (Feldaufnahme bei Ausbruchsuntersuchung)", modalitaet_kurz="Hautfoto",
         koerperregion="Handrücken und Unterarme beidseits", befund_kurz="Mpox-Haende",
         titel="Mpox-Exanthem an beiden Handrücken (Abheilungsphase)",
         diagnose="Mpox (Affenpocken), Orthopoxvirus – Exanthem im Abheilungsstadium",
         beschreibung=(
             "Klinisches Farbfoto (1997) aus einer Ausbruchsuntersuchung in der Demokratischen Republik Kongo: "
             "Handrücken beider Hände und distale Unterarme einer Person mit dunkler Hautfarbe, die Hände werden "
             "vor den Körper gehalten; im Hintergrund unbekleideter Bauch (Nabel angeschnitten), helle Hose und "
             "Erdboden. Auf Handrücken, "
             "Fingern und Unterarmen zahlreiche, ähnlich große, erhabene Papeln und Pusteln, teils mit zentraler "
             "Delle (Nabelung) oder Krusten, überwiegend im gleichen Entwicklungsstadium. Laut Datensatz "
             "Abheilungsstadium. Alter nicht angegeben; die Körperproportionen sprechen eher für ein Kind oder eine "
             "jugendliche Person. Kein Gesicht im Bild."),
         lernhinweise=(
             "Mpox: Läsionen durchlaufen weitgehend synchron die Stadien Makula–Papel–Vesikel–Pustel–Kruste, "
             "häufig mit Handflächen-/Fußsohlenbefall und ausgeprägter Lymphadenopathie (Unterschied zu Pocken). "
             "DD Varizellen (Läsionen verschiedener Stadien nebeneinander); seit 2022 weltweite Ausbrüche, oft mit "
             "genitaler/perianaler Lokalisation."),
         patient="unbekannt (Alter nicht angegeben, möglicherweise Kind/Jugendliche:r; Ausbruchsuntersuchung DR Kongo, 1997)", extra=""),
    dict(pid=15381, jahr="1977", historisch=True,
         fachgebiet="Dermatologie; Infektiologie",
         modalitaet="Klinisches Farbfoto (historisches Diapositiv, Nahaufnahme)", modalitaet_kurz="Hautfoto",
         koerperregion="Handrücken, Interdigitalfalte zwischen Zeige- und Mittelfinger", befund_kurz="Skabies-Interdigital",
         titel="Skabies in der Fingerzwischenfalte",
         diagnose="Skabies (Krätze), Sarcoptes scabiei var. hominis",
         beschreibung=(
             "Klinisches Farbfoto (1977), Nahaufnahme des Handrückens einer Person mit dunkler Hautfarbe, "
             "fokussiert auf die Zwischenfingerfalte zwischen Zeige- und Mittelfinger (Hochformat, Finger nach "
             "unten). In der Interdigitalfalte und angrenzend kleine, teils hautfarbene, teils dunklere Papeln mit "
             "feinen Krusten bzw. Kratzspuren. Typische Milbengänge sind auf dem Foto nicht sicher abgrenzbar; "
             "der Befund ist insgesamt dezent. Kein Gesicht im Bild."),
         lernhinweise=(
             "Skabies: stark juckende, nachts betonte Papeln und Gänge an Prädilektionsstellen "
             "(Fingerzwischenräume, Handgelenkbeugen, Axillen, Mamillen, Genitale); Nachweis per Dermatoskopie "
             "(Delta-Zeichen) oder Milbennachweis. Kontaktpersonen mitbehandeln; auf dunkler Haut ist das "
             "Erythem oft kaum sichtbar."),
         patient="unbekannt", extra="Befund dezent, eher als Lokalisationsbeispiel geeignet."),
    dict(pid=22843, jahr="1964", historisch=True,
         fachgebiet="Dermatologie; Infektiologie (Mykologie)",
         modalitaet="Klinisches Farbfoto (historisches Diapositiv)", modalitaet_kurz="Hautfoto",
         koerperregion="Linke Schulter/Oberarm", befund_kurz="Tinea-corporis",
         titel="Tinea corporis (Trichophyton rubrum) an der linken Schulter",
         diagnose="Tinea corporis durch Trichophyton rubrum",
         beschreibung=(
             "Historisches klinisches Farbfoto (1964) der linken Schulter in vorderer Schrägansicht bei einer "
             "Person mit dunkler Hautfarbe (laut Datensatz aus Neuguinea), Hochformat. Große, scharf begrenzte, "
             "bogig-polyzyklische Plaque über Schulter und proximalem Oberarm mit erhabenem, weißlich "
             "schuppendem Randsaum und bräunlich-rötlich abgesetztem, weitgehend schuppenfreiem Zentrum. Die "
             "angrenzende Haut ist bis auf zwei kleine Papeln am Brustansatz unauffällig; deutlicher Blaustich des "
             "historischen Diapositivs. Kein Gesicht im Bild."),
         lernhinweise=(
             "Tinea corporis: randbetonte, zentrifugal wachsende, schuppende Herde mit zentraler Abheilung "
             "(„Ringelflechte“); Sicherung durch Nativpräparat (KOH) und Kultur vom Rand. DD: nummuläres Ekzem, "
             "Psoriasis, Erythema migrans (keine Schuppung), Granuloma anulare; Steroide verschleiern das Bild "
             "(Tinea incognita)."),
         patient="unbekannt", extra=""),
    dict(pid=32409, jahr="1972", historisch=True,
         fachgebiet="Infektiologie; Dermatologie/Venerologie; Urologie",
         modalitaet="Klinisches Schwarz-Weiß-Foto (historisch)", modalitaet_kurz="Hautfoto",
         koerperregion="Penis, äußeres Präputium", befund_kurz="Syphilis-Primaeraffekt",
         titel="Primäraffekt (Ulcus durum) am Präputium",
         diagnose="Primäre Syphilis – Primäraffekt (Ulcus durum), Treponema pallidum",
         beschreibung=(
             "Historisches Schwarz-Weiß-Foto (1972), Nahaufnahme des Penis, der mit den Fingern gehalten wird; "
             "darunter Skrotum und Oberschenkel, oben links Schambehaarung. Auf der Außenseite der Vorhaut ein "
             "rundlich-ovales, laut Datensatz "
             "1 × 1,5 cm großes Ulkus mit leicht erhabenem, wallartigem Rand und dunklem, teils glänzendem, krustig wirkendem Grund; die "
             "umgebende Haut zeigt keine weiteren Läsionen. Die Aufnahme entstand fünf Tage nach Beginn der "
             "Penicillintherapie; Dunkelfeldmikroskopie positiv, Serologie zu diesem Zeitpunkt negativ. "
             "Kein Gesicht im Bild."),
         lernhinweise=(
             "Primäraffekt: meist solitäres, schmerzloses, derbes Ulkus mit sauberem Grund etwa 3 Wochen nach "
             "Infektion, dazu indolente Leistenlymphknoten. In der Frühphase kann die Serologie noch negativ sein "
             "– Erregernachweis (Dunkelfeld/PCR) und Kontrollserologie; DD Herpes genitalis (schmerzhafte "
             "gruppierte Erosionen), Ulcus molle (schmerzhaft, weich)."),
         patient="männlich, Alter unbekannt", extra="Genitalbefund – in der App ggf. als sensibler Inhalt kennzeichnen."),
    dict(pid=16975, jahr="1973", historisch=True,
         fachgebiet="Dermatologie/Venerologie; Infektiologie",
         modalitaet="Klinisches Farbfoto (historisches Diapositiv, Nahaufnahme)", modalitaet_kurz="Hautfoto",
         koerperregion="Handflächen beidseits", befund_kurz="Syphilis-II-Palmar",
         titel="Palmare Syphilide bei Syphilis II",
         diagnose="Sekundäre Syphilis – papulöse palmare Syphilide",
         beschreibung=(
             "Klinisches Farbfoto (1973), Nahaufnahme beider Handflächen nebeneinander mit den Fingern zum "
             "oberen Bildrand. Über Handteller und Fingerbeugeseiten verteilt zahlreiche runde bis ovale, "
             "rötlich-braune („kupferfarbene“), leicht erhabene Flecken und Papeln, teils mit feiner, "
             "randständiger Schuppenkrause (Collerette). Die Beugefalten sind deutlich sichtbar, die Haut "
             "dazwischen unauffällig. Kein Gesicht im Bild."),
         lernhinweise=(
             "Palmoplantare Syphilide sind ein Leitbefund der Syphilis II (Wochen nach dem Primäraffekt), oft mit "
             "generalisiertem Exanthem, Condylomata lata, Plaques muqueuses und Lymphadenopathie; die Serologie ist "
             "in diesem Stadium praktisch immer positiv. DD: Psoriasis palmaris, Erythema multiforme, "
             "dyshidrotisches Ekzem."),
         patient="unbekannt", extra=""),
    dict(pid=3508, jahr="1971", historisch=True,
         fachgebiet="Dermatologie/Venerologie; Infektiologie",
         modalitaet="Klinisches Farbfoto (historisches Diapositiv)", modalitaet_kurz="Hautfoto",
         koerperregion="Fußsohlen beidseits", befund_kurz="Syphilis-II-Plantar",
         titel="Plantare papulosquamöse Syphilide bei Syphilis II",
         diagnose="Sekundäre Syphilis – papulosquamöse plantare Syphilide",
         beschreibung=(
             "Klinisches Farbfoto (1971) beider Fußsohlen von plantar, die Füße liegen auf einer weißen Unterlage. "
             "Auf beiden Sohlen zahlreiche unregelmäßig verteilte, runde bis ovale, bräunliche, teils leicht "
             "erhabene Flecken und Papeln mit feiner Schuppung (papulosquamöse Syphilide), verteilt über "
             "Zehenballen, Fußgewölbe und Ferse. Die übrige Sohlenhaut ist hell-gelblich, trocken und von feinen, "
             "netzartigen Schuppenrissen durchzogen, ohne Bläschen oder Pusteln. Kein Gesicht im Bild."),
         lernhinweise=(
             "Bräunlich-schuppende Herde an Fußsohlen und Handflächen bei Exanthem sollten immer an Syphilis II "
             "denken lassen – serologische Abklärung (TPPA/TPHA, VDRL/RPR) plus HIV-Test. DD: Psoriasis plantaris, "
             "Tinea pedis, Keratoderma blennorrhagicum bei reaktiver Arthritis."),
         patient="unbekannt", extra=""),
    dict(pid=1941, jahr="", historisch=True,
         fachgebiet="Infektiologie; Dermatologie; Tropenmedizin",
         modalitaet="Klinisches Farbfoto (älteres Diapositiv, Aufnahmejahr unbekannt)", modalitaet_kurz="Hautfoto",
         koerperregion="Unterschenkel", befund_kurz="Hautdiphtherie-Ulkus",
         titel="Hautdiphtherie: Ulkus am Unterschenkel",
         diagnose="Hautdiphtherie (Corynebacterium diphtheriae) – Ulkus",
         beschreibung=(
             "Klinisches Farbfoto eines behaarten Unterschenkels im Querformat (Aufnahmejahr unbekannt). In der "
             "Bildmitte ein rundliches, wie ausgestanzt wirkendes Ulkus mit dunkel-rotbraunem, belegtem Grund und "
             "breitem, erhabenem, rosa-rotem Randwall; am äußeren Rand abgelöste, weißliche Epidermis "
             "(Schuppenkrause). Die umgebende Haut zeigt keine ausgedehnte Rötung. Kein Gesicht im Bild."),
         lernhinweise=(
             "Hautdiphtherie zeigt sich als chronisches, scharf begrenztes, „ausgestanztes“ Ulkus mit grau-braunem "
             "Belag, oft bei Reiserückkehrenden, Obdachlosen oder Geflüchteten und häufig mit Staphylokokken/"
             "Streptokokken koinfiziert. Abstrich mit Kultur und Toxinnachweis; Impfstatus und Kontaktpersonen "
             "prüfen, Meldepflicht."),
         patient="unbekannt", extra=""),
    dict(pid=26960, jahr="", historisch=True,
         fachgebiet="Infektiologie; Dermatologie; Tropenmedizin",
         modalitaet="Klinisches Farbfoto (älteres Diapositiv, Aufnahmejahr unbekannt)", modalitaet_kurz="Hautfoto",
         koerperregion="Rumpf/Schulter (laut Datensatz Brust, Ansicht von vorn)", befund_kurz="Lepra-tuberkuloid",
         titel="Tuberkuloide Lepra: große zirzinäre Hautherde am Rumpf",
         diagnose="Lepra (Mycobacterium leprae), tuberkuloide Form – zirzinäre Hautläsion",
         beschreibung=(
             "Klinisches Farbfoto (Aufnahmejahr unbekannt) der Rumpfhaut mit angeschnittener Schulter und "
             "herabhängendem Arm rechts im Bild; laut Datensatz vordere Brustwand. Großflächige, bogig-"
             "girlandenförmige (zirzinäre) Herde mit schmalem, erhabenem, rötlichem Randwall und hellerem Zentrum, "
             "die große Hautfelder landkartenartig umgrenzen. Links und rechts schwarze Bildränder (Dia-Rahmen). "
             "Kein Gesicht im Bild."),
         lernhinweise=(
             "Tuberkuloide Lepra: wenige, scharf begrenzte erythematöse oder hypopigmentierte Herde mit erhabenem "
             "Rand und Sensibilitätsverlust; verdickte periphere Nerven tasten. Diagnose klinisch plus "
             "Abstrich/Biopsie (paucibazillär, säurefeste Stäbchen spärlich); DD Tinea corporis, Granuloma "
             "anulare, Sarkoidose."),
         patient="unbekannt", extra="Schwarze Dia-Ränder des Originals belassen."),
    dict(pid=1962, jahr="", historisch=True,
         fachgebiet="Infektiologie; Pädiatrie; Reisemedizin",
         modalitaet="Klinisches Farbfoto (älteres Diapositiv, Aufnahmejahr unbekannt)", modalitaet_kurz="Hautfoto",
         koerperregion="Rechte Hand, Handgelenk und Unterarm (Kind)", befund_kurz="Rocky-Mountain-Fleckfieber",
         titel="Exanthem bei Rocky-Mountain-Fleckfieber an Hand und Unterarm",
         diagnose="Rocky-Mountain-Fleckfieber (Rickettsia rickettsii) – makulöses/petechiales Exanthem",
         beschreibung=(
             "Klinisches Farbfoto (Aufnahmejahr unbekannt) der rechten Hand (zur Faust geschlossen), des "
             "Handgelenks und des Unterarms eines Kindes von dorsal, Querformat. Auf Handrücken, Fingern, "
             "Handgelenk und Unterarm zahlreiche kleine, rote bis rot-violette, nicht erhabene Flecken "
             "(makulöses, teils petechiales Exanthem), am Unterarm dichter stehend und fleckig konfluierend. "
             "Am oberen Bildrand eine weitere Extremität mit geripptem Stoffbündchen. Kein Gesicht im Bild."),
         lernhinweise=(
             "Rocky-Mountain-Fleckfieber (Zeckenübertragung, Amerika): Exanthem beginnt an Handgelenken und "
             "Knöcheln, breitet sich zentripetal aus, befällt Handflächen/Fußsohlen und wird petechial. Bei Fieber "
             "nach Zeckenstich sofort empirisch Doxycyclin – auch bei Kindern; DD Meningokokkensepsis, Masern, "
             "andere Rickettsiosen."),
         patient="Kind, Geschlecht und Alter unbekannt", extra=""),
    dict(pid=2033, jahr="1962", historisch=True,
         fachgebiet="Infektiologie; Dermatologie; Arbeitsmedizin",
         modalitaet="Klinisches Farbfoto (historisches Diapositiv, Nahaufnahme)", modalitaet_kurz="Hautfoto",
         koerperregion="Unterarm", befund_kurz="Hautmilzbrand-Eschar",
         titel="Hautmilzbrand: schwarzer Schorf (Eschar) am Unterarm",
         diagnose="Hautmilzbrand (Bacillus anthracis) – Eschar",
         beschreibung=(
             "Historisches klinisches Farbfoto (1962), Nahaufnahme der Haut eines Unterarms. Zentral ein "
             "rundlich-unregelmäßiger, schwarz-grauer, trockener Schorf (Eschar) mit leicht erhabenem Rand, "
             "umgeben von einem schmalen Saum kleiner Krusten und einer rötlich-bräunlichen, ödematös wirkenden "
             "Umgebungsreaktion. Die übrige Haut ist unauffällig. Kein Gesicht im Bild."),
         lernhinweise=(
             "Hautmilzbrand: aus einer juckenden Papel entsteht über ein Bläschen ein schmerzloses Ulkus mit "
             "schwarzem Eschar und ausgeprägtem Ödem (griech. anthrax = Kohle); Risiko bei Tierhaar-/"
             "Fellverarbeitung, Landwirtschaft und Heroininjektion. DD: Ekthyma, Spinnenbiss, Tularämie, "
             "Rickettsien-Eschar; Meldepflicht."),
         patient="unbekannt", extra=""),
    dict(pid=1669, jahr="", historisch=False,
         fachgebiet="Infektiologie; Parasitologie/Entomologie; Allgemeinmedizin",
         modalitaet="Makrofoto eines Krankheitsüberträgers (Vektor)", modalitaet_kurz="Makrofoto-Vektor",
         koerperregion="nicht zutreffend (Zecke)", befund_kurz="Ixodes-scapularis",
         titel="Schildzecke Ixodes scapularis (adultes Weibchen)",
         diagnose="Ixodes scapularis (Black-legged tick), Vektor von Borrelia burgdorferi",
         beschreibung=(
             "Makrofoto einer adulten weiblichen Schildzecke (Ixodes scapularis) in Rückenansicht auf einem "
             "grünen Grashalm vor blauem Hintergrund, Querformat. Gut zu erkennen sind das kleine, dunkle "
             "Rückenschild (Scutum) im vorderen Körperdrittel, der nicht bedeckte, rotbraune Hinterleib "
             "(Alloscutum), die nach vorn gerichteten, langen Mundwerkzeuge (Capitulum) und vier dunkle Beinpaare. "
             "Die Zecke ist nicht vollgesogen."),
         lernhinweise=(
             "Ixodes-Zecken (in Europa v. a. I. ricinus) übertragen Borrelien, Anaplasmen, Babesien und das "
             "FSME-Virus; Nymphen werden oft übersehen. Zecke rasch hautnah mit Pinzette entfernen – das "
             "Borrelien-Übertragungsrisiko steigt mit der Saugdauer; danach Stichstelle wochenlang auf ein "
             "Erythema migrans beobachten."),
         patient="kein Patient (Zecke)", extra="Keine Patientendaten (Tieraufnahme)."),
    dict(pid=9534, jahr="2007", historisch=False,
         fachgebiet="Tropenmedizin; Infektiologie; Entomologie",
         modalitaet="Makrofoto eines Krankheitsüberträgers (Vektor)", modalitaet_kurz="Makrofoto-Vektor",
         koerperregion="nicht zutreffend (Stechmücke auf menschlicher Haut)", befund_kurz="Aedes-aegypti",
         titel="Gelbfiebermücke Aedes aegypti beim Blutsaugen",
         diagnose="Aedes aegypti (Weibchen), Vektor von Dengue-, Zika-, Chikungunya- und Gelbfiebervirus",
         beschreibung=(
             "Makrofoto (2007) einer weiblichen Gelbfiebermücke (Aedes aegypti, Laborstamm LVP-IB12) beim "
             "Blutsaugen auf menschlicher Haut, Ansicht von links schräg vorn, Querformat. Erkennbar sind die "
             "weißen, leierförmigen Schuppenzeichnungen auf dem dunklen Thoraxrücken, die schwarz-weiß "
             "geringelten Beine und der rot durchschimmernde, blutgefüllte Hinterleib; der Stechrüssel steckt in "
             "der Haut. Hintergrund unscharf grün."),
         lernhinweise=(
             "Aedes aegypti (und die Tigermücke Ae. albopictus) überträgt Dengue-, Zika-, Chikungunya- und "
             "Gelbfiebervirus; die Mücken stechen tagsüber. Erkennungsmerkmal von Ae. aegypti ist die "
             "Leierzeichnung, von Ae. albopictus ein einzelner weißer Mittelstreifen; Expositionsprophylaxe auch "
             "am Tag."),
         patient="kein Patient (Stechmücke)", extra="Keine Patientendaten (Insektenaufnahme)."),
    dict(pid=17696, jahr="2014", historisch=False,
         fachgebiet="Tropenmedizin; Infektiologie; Entomologie",
         modalitaet="Makrofoto eines Krankheitsüberträgers (Vektor)", modalitaet_kurz="Makrofoto-Vektor",
         koerperregion="nicht zutreffend (Stechmücke auf menschlicher Haut)", befund_kurz="Anopheles-gambiae",
         titel="Malariamücke Anopheles gambiae beim Blutsaugen",
         diagnose="Anopheles gambiae (Weibchen), Vektor der Malaria",
         beschreibung=(
             "Makrofoto (2014) einer weiblichen Anopheles-gambiae-Mücke in Seitenansicht beim Blutsaugen auf der "
             "Haut des Fotografen, Querformat. Der Stechrüssel steckt in der Haut und ist rot gefüllt, neben ihm "
             "die langen Palpen; der Hinterleib ist durch die Blutmahlzeit prall gefüllt und leuchtend rot, aus "
             "der Hinterleibsspitze tritt ein Bluttropfen aus. Erkennbar sind außerdem die schlanken Beine und die "
             "Flügel. Hintergrund unscharf grün."),
         lernhinweise=(
             "Anopheles-Weibchen übertragen Malaria (Plasmodium spp.) und stechen vorwiegend in der Dämmerung und "
             "nachts; typisch sind lange, dem Rüssel anliegende Palpen. Bei Fieber nach Tropenaufenthalt immer an "
             "Malaria denken (Notfall: dicker Tropfen/Ausstrich und Schnelltest)."),
         patient="kein Patient (Stechmücke)", extra="Keine Patientendaten (Insektenaufnahme)."),
    dict(pid=5856, jahr="1979", historisch=True,
         fachgebiet="Tropenmedizin; Infektiologie; Labormedizin/Hämatologie",
         modalitaet="Lichtmikroskopie, dünner Blutausstrich, Giemsa-Färbung", modalitaet_kurz="Blutausstrich",
         koerperregion="Peripheres Blut", befund_kurz="P-falciparum-Ringformen-Gametozyten",
         titel="Plasmodium falciparum im dünnen Blutausstrich: Ringformen und Gametozyten",
         diagnose="Malaria tropica (Plasmodium falciparum) – Ringformen und Gametozyten",
         beschreibung=(
             "Lichtmikroskopisches Bild (1979) eines Giemsa-gefärbten dünnen Blutausstrichs. Zahlreiche "
             "Erythrozyten normaler Größe, viele davon mit zarten, ringförmigen Trophozoiten (Ringformen) mit "
             "einem oder zwei Chromatinpunkten; mehrere Erythrozyten sind mehrfach befallen, einzelne Ringe "
             "liegen dem Zellrand an (Accolé-Formen). Daneben zwei bananen- bzw. sichelförmige, violette "
             "Gametozyten sowie links der Bildmitte ein kleines blauviolettes Körperchen (am ehesten Thrombozyt). Die "
             "befallenen Erythrozyten sind nicht vergrößert und zeigen keine Tüpfelung."),
         lernhinweise=(
             "Hinweise auf P. falciparum: viele kleine Ringformen, Mehrfachbefall, Doppelchromatinpunkte, "
             "Accolé-Formen, normal große Erythrozyten und Sichelgametozyten. Parasitämie bestimmen – hohe "
             "Parasitämie oder Organbeteiligung bedeuten komplizierte Malaria (i. v. Artesunat)."),
         patient="unbekannt", extra=""),
    dict(pid=5789, jahr="1979", historisch=True,
         fachgebiet="Mikrobiologie; Infektiologie; Pneumologie",
         modalitaet="Lichtmikroskopie, Ziehl-Neelsen-Färbung, 1000×", modalitaet_kurz="Mikroskopie-Ziehl-Neelsen",
         koerperregion="nicht zutreffend (mikrobiologisches Präparat)", befund_kurz="M-tuberculosis-saeurefest",
         titel="Säurefeste Stäbchen (Mycobacterium tuberculosis) in der Ziehl-Neelsen-Färbung",
         diagnose="Mycobacterium tuberculosis – säurefeste Stäbchen",
         beschreibung=(
             "Lichtmikroskopisches Bild (1979) eines Ziehl-Neelsen-gefärbten Präparats bei 1000-facher "
             "Vergrößerung. Auf blau gegengefärbtem (Methylenblau-)Hintergrund liegen zahlreiche schlanke, leicht "
             "gebogene, rot gefärbte (säurefeste) Stäbchen, teils einzeln, teils paarweise oder winklig "
             "aneinandergelagert; einige erscheinen perlschnurartig granuliert. Zelluläre Strukturen sind im "
             "Hintergrund nur schemenhaft erkennbar."),
         lernhinweise=(
             "Säurefeste Stäbchen im Sputum sprechen für Mykobakterien, unterscheiden aber nicht zwischen "
             "M. tuberculosis und nichttuberkulösen Mykobakterien – Bestätigung durch PCR und Kultur mit "
             "Resistenztestung. Die Mikroskopie wird erst ab etwa 5.000–10.000 Bakterien/ml positiv; ein negativer "
             "Befund schließt eine Tuberkulose nicht aus."),
         patient="unbekannt", extra=""),
    dict(pid=4085, jahr="1979", historisch=True,
         fachgebiet="Mikrobiologie; Infektiologie; Urologie/Venerologie",
         modalitaet="Lichtmikroskopie, Gram-Färbung (Urethralabstrich)", modalitaet_kurz="Mikroskopie-Gram",
         koerperregion="Urethra (Abstrich)", befund_kurz="Gonokokken-intrazellulaer",
         titel="Gramnegative intrazelluläre Diplokokken bei Gonokokken-Urethritis",
         diagnose="Akute Gonokokken-Urethritis (Neisseria gonorrhoeae)",
         beschreibung=(
             "Lichtmikroskopisches Bild (1979) eines Gram-gefärbten Urethralabstrichs bei akuter "
             "Gonokokken-Urethritis. Das Gesichtsfeld ist dicht mit segmentkernigen neutrophilen Granulozyten "
             "gefüllt (gelappte, rot-violette Kerne auf rosa Grund). In mehreren Granulozyten, v. a. oben links "
             "und in der Bildmitte, liegen zahlreiche kleine, rot gefärbte, paarig angeordnete Kokken "
             "(gramnegative Diplokokken); einzelne Diplokokken auch extrazellulär. Die Erreger sind ungleichmäßig "
             "auf die Granulozyten verteilt."),
         lernhinweise=(
             "Gramnegative intrazelluläre Diplokokken in Granulozyten aus dem Urethralsekret eines Mannes mit "
             "Ausfluss sichern praktisch die Gonorrhö (beim Zervixabstrich deutlich weniger sensitiv). Heute meist "
             "NAAT; vor Therapie Kultur zur Resistenztestung anstreben, Partner mitbehandeln und auf Chlamydien, "
             "HIV und Syphilis testen."),
         patient="unbekannt", extra=""),
    # ---- Vielfalts-Erweiterung (Nachtrag Vielfalt §2, Dezember 2026): weitere Patienten/Manifestationen bzw.
    # neue Erreger. Kernbilder (neue Erreger) einzeln gesichtet, übrige über Kontaktbögen _intern/vielfalt_kand1.jpg und vielfalt_kand2.jpg
    # (verworfen: 24432 unscharf; 32392 vermutlich gleicher Patient wie 32391; 14479/14482 Studienetikett im Bild).
    dict(pid=32391, jahr="1972", historisch=True, geprueft=G_BOGEN,
         fachgebiet="Infektiologie; Dermatologie; Venerologie",
         modalitaet="Klinisches Schwarz-Weiß-Foto (Rumpf von hinten)", modalitaet_kurz="Hautfoto",
         koerperregion="Rücken, Gesäß und Arme (Ansicht von hinten)", befund_kurz="Syphilis-II-generalisiert",
         titel="Generalisiertes Exanthem bei Syphilis II (Rückenansicht)",
         diagnose="Sekundäre Syphilis mit generalisiertem Exanthem pigmentierter Syphilide (Treponema pallidum)",
         beschreibung=(
             "Historisches Schwarz-Weiß-Foto (1972) des Rumpfes von hinten: Rücken, Gesäß und beide Arme einer "
             "stehenden Person; der Kopf ist nicht abgebildet. Über Rücken, Flanken, Gesäß und Arme verteilt "
             "zahlreiche dicht stehende, dunkle, runde bis ovale Flecken und Papeln (pigmentierte Syphilide), "
             "stellenweise zu größeren Arealen zusammenfließend; dazwischen Inseln unauffälliger heller Haut. Die "
             "Verteilung ist symmetrisch und generalisiert. Heller, neutraler Hintergrund."),
         lernhinweise=(
             "Das Exanthem der Syphilis II ist vielgestaltig („großer Imitator“), meist symmetrisch und nicht "
             "juckend, oft mit Befall von Handflächen und Fußsohlen. Diagnose serologisch (TPPA/TPHA, VDRL/RPR); "
             "hochinfektiöses Stadium."),
         patient="unbekannt", extra="",
         vielfalt=("Generalisierte Form des Syphilis-II-Exanthems am ganzen Rumpf (Schwarz-Weiß, 1972) – im "
                   "Gegensatz zu den auf Handflächen (PHIL 16975) und Fußsohlen (PHIL 3508) begrenzten Bildern "
                   "anderer Patienten.")),
    dict(pid=32375, jahr="1972", historisch=True, geprueft=G_BOGEN,
         fachgebiet="Infektiologie; Dermatologie; Venerologie",
         modalitaet="Klinisches Schwarz-Weiß-Foto (Nahaufnahme der Bauchwand)", modalitaet_kurz="Hautfoto",
         koerperregion="Bauchnabel und Unterbauch", befund_kurz="Condylomata-lata",
         titel="Condylomata lata am Bauchnabel bei Syphilis II",
         diagnose="Sekundäre Syphilis: Condylomata lata (Treponema pallidum)",
         beschreibung=(
             "Historisches Schwarz-Weiß-Foto (1972), Nahaufnahme der vorderen Bauchwand im Hochformat. Im Nabel "
             "eine erhabene, feucht glänzende, rundlich-wulstige Papel mit glatter Oberfläche (Condyloma latum), "
             "umgeben von dunkel pigmentierter, leicht zerklüfteter Haut; etwas darunter eine zweite, kleinere, "
             "flach erhabene Läsion mit unregelmäßiger, krustig-schuppiger Oberfläche. Die übrige Bauchhaut zeigt "
             "nur einzelne kleine dunkle Flecken. Kein Gesicht im Bild."),
         lernhinweise=(
             "Condylomata lata sind breitbasige, nässende Papeln der Syphilis II in feuchten, intertriginösen "
             "Regionen (Anogenitalregion, Nabel, Achseln) und enthalten massenhaft Treponemen – hochinfektiös. "
             "Abgrenzung zu den spitzen Condylomata acuminata (HPV)."),
         patient="unbekannt", extra="Ob derselbe Patient wie in PHIL 32391 abgebildet ist, gibt PHIL nicht an.",
         vielfalt=("Feuchte Sonderform der Syphilis II an ungewöhnlicher Stelle (Nabel); erweitert die "
                   "Syphilis-Reihe (PHIL 32409, 16975, 3508, 32391) um eine weitere Manifestation.")),
    dict(pid=25253, jahr="1963", historisch=True, geprueft=G_BOGEN,
         fachgebiet="Dermatologie; Infektiologie; Allgemeinmedizin",
         modalitaet="Klinisches Farbfoto (Nahaufnahme, sepiafarbener Farbstich)", modalitaet_kurz="Hautfoto",
         koerperregion="Unterschenkel oberhalb des Sockenrands", befund_kurz="Skabies-Unterschenkel",
         titel="Skabies: rauer, makulöser Herd am Unterschenkel",
         diagnose="Skabies (Sarcoptes scabiei var. hominis)",
         beschreibung=(
             "Historisches Farbfoto (1963) mit sepiafarbenem Farbstich, Nahaufnahme des Unterschenkels; am unteren "
             "Bildrand der dunkle Sockenrand. In der unteren Bildhälfte ein etwa münzgroßer, unscharf begrenzter, "
             "flach erhabener Herd mit rauer, körnig-schuppiger Oberfläche, etwas heller als die Umgebung. Die "
             "übrige Haut ist glatt und unauffällig. Kein Gesicht im Bild."),
         lernhinweise=(
             "Skabies zeigt sich nicht nur an den Prädilektionsstellen (Fingerzwischenräume, Handgelenke, Axillen, "
             "Genitale), sondern auch als unspezifische, zerkratzte Herde; nächtlicher Juckreiz und Mitbetroffene im "
             "Umfeld sind wichtige Hinweise."),
         patient="unbekannt (laut Datensatz Fall aus Decatur, Georgia, 1963)", extra="",
         vielfalt=("Andere Lokalisation (Unterschenkel) und anderes Erscheinungsbild (einzelner rauer Herd) als die "
                   "Interdigitalpapeln in PHIL 15381; anderer Patient.")),
    dict(pid=25504, jahr="1964", historisch=True, geprueft=G_BOGEN,
         fachgebiet="Dermatologie; Dermatopathologie; Infektiologie",
         modalitaet="Histologischer Hautschnitt (Färbung nicht angegeben, rosarot), 100×", modalitaet_kurz="Histologie",
         koerperregion="Haut (Epidermis)", befund_kurz="Skabies-Histologie",
         titel="Skabies histologisch: Milben im Bohrgang unter der Hornschicht",
         diagnose="Skabies (Sarcoptes scabiei) – histopathologischer Befund",
         beschreibung=(
             "Lichtmikroskopisches Bild (1964) eines Hautschnitts bei 100-facher Vergrößerung, rosarot gefärbt. "
             "Unter der Hornschicht (oben im Bild) liegen rundlich-ovale Hohlräume (Bohrgänge) mit Anschnitten von "
             "Milben und ihren inneren Strukturen – einer in der Bildmitte, weitere am oberen Bildrand. Die "
             "Epidermis ist unregelmäßig verbreitert (Hyperplasie) mit zapfenförmigen Ausläufern in die Dermis."),
         lernhinweise=(
             "Die Skabies wird meist klinisch, dermatoskopisch („Drachenflieger-Zeichen“) oder mikroskopisch im "
             "Hautgeschabsel gesichert; histologisch beweisend sind Milben, Eier oder Kotballen im Stratum corneum."),
         patient="unbekannt", extra="",
         vielfalt=("Histologische Darstellung des Erregers im Gewebe – ergänzt die klinischen Skabiesbilder "
                   "PHIL 15381 und PHIL 25253.")),
    dict(pid=32294, jahr="1972", historisch=True, geprueft=G_BOGEN,
         fachgebiet="Dermatologie; Infektiologie; Tropenmedizin",
         modalitaet="Klinisches Schwarz-Weiß-Foto (Rumpf von vorn)", modalitaet_kurz="Hautfoto",
         koerperregion="Brust, Bauch und beide Arme", befund_kurz="Tinea-imbricata",
         titel="Tinea imbricata (Tokelau) an Rumpf und Armen",
         diagnose="Tinea imbricata durch Trichophyton concentricum",
         beschreibung=(
             "Historisches Schwarz-Weiß-Foto (1972) einer Person aus Fidschi in Vorderansicht: Brust, Bauch und vor "
             "dem Körper verschränkte Arme; der Kopf ist nicht abgebildet, unten ein heller Hosenbund. Die Haut von "
             "Rumpf und Armen ist großflächig von feiner, heller, bogig angeordneter Schuppung überzogen, am "
             "deutlichsten an den Unterarmen; einzelne Herde lassen sich kaum abgrenzen. Das konzentrische "
             "Ringmuster ist bei dieser Aufnahme nur angedeutet erkennbar."),
         lernhinweise=(
             "Tinea imbricata ist eine chronische Dermatophytose der Tropen (Südpazifik, Südostasien, Südamerika) "
             "mit konzentrischen, dachziegelartig schuppenden Ringen; im Unterschied zur Tinea corporis kaum "
             "entzündlich und oft sehr ausgedehnt."),
         patient="unbekannt (laut Datensatz aus Fidschi)", extra="",
         vielfalt=("Andere Tinea-Form und anderer Patient als PHIL 22843: ausgedehnte, wenig entzündliche Schuppung "
                   "statt einzelner Ringplaque.")),
    dict(pid=28369, jahr="2023", historisch=False, geprueft=None,
         fachgebiet="Infektiologie; Tropenmedizin; Allgemeinmedizin",
         modalitaet="Makrofoto (Rückenansicht)", modalitaet_kurz="Makrofoto",
         koerperregion="nicht zutreffend (Zecke)", befund_kurz="Amblyomma-americanum",
         titel="Lone-Star-Zecke Amblyomma americanum (adultes Weibchen)",
         diagnose="Amblyomma americanum (Lone-Star-Zecke), Überträger u. a. von Ehrlichiose und Tularämie, "
                  "Auslöser des Alpha-Gal-Syndroms",
         beschreibung=(
             "Makrofoto (2023) eines adulten Zeckenweibchens in Rückenansicht auf einem grünen Grashalm, Querformat. "
             "Der rotbraune, ovale Körper trägt vorn ein kleines, dunkleres Rückenschild (Scutum) mit einem "
             "einzelnen, auffälligen silbrig-weißen Fleck – dem namensgebenden „Lone Star“; die Mundwerkzeuge zeigen "
             "nach rechts. Vier Beinpaare mit hellen Ringen an den Gelenken; die Zecke ist nicht vollgesogen. "
             "Hintergrund unscharf grün."),
         lernhinweise=(
             "Amblyomma americanum (Nordamerika) überträgt u. a. Ehrlichia chaffeensis und Francisella tularensis "
             "und kann das Alpha-Gal-Syndrom (verzögerte Allergie auf rotes Fleisch) auslösen. Abgrenzung zu Ixodes "
             "scapularis (PHIL 1669, Lyme-Borreliose) über den weißen Rückenfleck."),
         patient="kein Patient (Zecke)", extra="",
         vielfalt=("Weitere Zeckenart: im Unterschied zu Ixodes scapularis (PHIL 1669) mit weißem Scutumfleck und hell "
                   "geringelten Beinen.")),
    dict(pid=26014, jahr="1961", historisch=True, geprueft=None,
         fachgebiet="Mikrobiologie; Pathologie; Infektiologie",
         modalitaet="Lichtmikroskopie eines Gewebeschnitts, Brown-Brenn-Färbung (Gram-Färbung für Gewebe), 1280×",
         modalitaet_kurz="Mikroskopie-Gram-Gewebe", koerperregion="Gewebeschnitt (Organ nicht angegeben)",
         befund_kurz="Staphylococcus-aureus-Gewebe",
         titel="Staphylococcus aureus im Gewebe (Brown-Brenn-Färbung, 1280×)",
         diagnose="Staphylococcus-aureus-Infektion im Gewebe (grampositive Haufenkokken)",
         beschreibung=(
             "Lichtmikroskopisches Bild (1961) eines Gewebeschnitts in der Brown-Brenn-Färbung bei 1280-facher "
             "Vergrößerung. Auf gelbem Hintergrund (Gegenfärbung des Bindegewebes) liegen zahlreiche kleine, runde, "
             "gleich große Kokken einzeln, paarweise und in traubenartigen Haufen entlang von Gewebespalten und "
             "Faserzügen. Die Kokken erscheinen dunkelviolett bis bräunlich (grampositiv); helle, spaltförmige "
             "Aussparungen entsprechen Gewebelücken bzw. Schrumpfungsartefakten. Bild leicht unscharf."),
         lernhinweise=(
             "Grampositive Haufenkokken sprechen für Staphylokokken (Ketten eher für Streptokokken). S. aureus ist der "
             "häufigste Erreger von Haut-/Weichteilabszessen, Osteomyelitis und Endokarditis bei i.v.-Drogenkonsum."),
         patient="unbekannt", extra="",
         vielfalt=("Neuer Erreger im Archiv: grampositive Haufenkokken im Gewebe – Kontrast zu den gramnegativen "
                   "intrazellulären Diplokokken (PHIL 4085) und den säurefesten Stäbchen (PHIL 5789).")),
    dict(pid=14480, jahr="", historisch=False, geprueft=G_EINZELN, crop=(0.0, 0.03, 1.0, 0.70),
         fachgebiet="Infektiologie; Dermatologie; Allgemeinmedizin",
         modalitaet="Klinisches Farbfoto (linke Brustwand und Schulter, Bildausschnitt)", modalitaet_kurz="Hautfoto",
         koerperregion="Linke vordere Brustwand und Schulter", befund_kurz="Erythema-migrans-Brustwand",
         titel="Erythema migrans an der linken Brustwand (homogene Form ohne Zielscheibe)",
         diagnose="Erythema migrans bei Lyme-Borreliose (Borrelia burgdorferi)",
         beschreibung=(
             "Klinisches Farbfoto der linken vorderen Brustwand und Schulter eines erwachsenen Mannes (Bildausschnitt). "
             "Über Brustmuskel und Schulter ein großes, rundlich-ovales, gleichmäßig hellrotes Erythem mit unscharfem "
             "Rand und ohne deutliche zentrale Abblassung; in seiner Mitte ein kleiner, ringförmig schuppender Herd mit "
             "dunklerem Zentrum (am ehesten die Stichstelle). Im unteren Bildteil Brustwarze und Brustbehaarung, sonst helle, leicht gebräunte Haut. Kein "
             "Gesicht im Bild."),
         lernhinweise=(
             "Erythema migrans ist häufig homogen gerötet ohne zentrale Abblassung – das Zielscheibenmuster fehlt oft. "
             "Diagnostisch reicht ein sich ausbreitendes Erythem ≥ 5 cm nach Zeckenstich; die Serologie ist im "
             "Frühstadium oft noch negativ und nicht erforderlich."),
         patient="männlich, erwachsen (Alter unbekannt)",
         extra="Bildausschnitt: Ein Studienetikett mit Studiennummer am unteren Rand und der Kinnschatten am oberen Rand des "
               "Originals wurden weggeschnitten.",
         vielfalt=("Anderer Patient als PHIL 9875: homogenes Erythema migrans ohne Zielscheibenmuster an der Brustwand "
                   "eines Mannes – die häufige „untypische“ Form.")),
    dict(pid=32303, jahr="1973", historisch=True, geprueft=G_BOGEN,
         fachgebiet="Infektiologie; Dermatologie; Venerologie",
         modalitaet="Klinisches Schwarz-Weiß-Foto (rechte Hand von dorsal)", modalitaet_kurz="Hautfoto",
         koerperregion="Rechte Hand, Ringfinger (Streckseite)", befund_kurz="Syphilis-Primaeraffekt-Finger",
         titel="Extragenitaler Primäraffekt der Syphilis am Ringfinger",
         diagnose="Primäre Syphilis: extragenitaler Primäraffekt (Ulcus durum) am rechten Ringfinger",
         beschreibung=(
             "Historisches Schwarz-Weiß-Foto (1973) der rechten Hand von dorsal auf dunkler Kleidung; oben links hält "
             "eine zweite Hand das Handgelenk. Auf der Streckseite des Ringfingers über Grund- bis Mittelglied eine "
             "erhabene, ulzerierte Läsion mit unregelmäßiger, krustig-zerklüfteter Oberfläche und wallartigem Rand. "
             "Die übrigen Finger und der Handrücken sind unauffällig; kein Schmuck an der Hand."),
         lernhinweise=(
             "Ein Primäraffekt kann extragenital liegen (Finger, Lippe, Mundhöhle, Mamille): Bei schmerzlosem, derbem, "
             "nicht abheilendem Ulkus mit regionaler Lymphknotenschwellung an Syphilis denken (Dunkelfeld, PCR, "
             "Serologie)."),
         patient="unbekannt", extra="",
         vielfalt=("Extragenitale Lokalisation des Primäraffekts (Finger) – im Unterschied zum genitalen Ulcus durum in "
                   "PHIL 32409 (anderer Patient).")),
    dict(pid=22320, jahr="1964", historisch=True, geprueft=G_BOGEN,
         fachgebiet="Infektiologie; Rheumatologie; Allgemeinmedizin",
         modalitaet="Klinisches Farbfoto (rechte Hand von dorsal)", modalitaet_kurz="Hautfoto",
         koerperregion="Rechte Hand (Fingergelenke)", befund_kurz="Roeteln-Arthritis",
         titel="Arthritis nach Röteln: Schwellung der Fingergelenke",
         diagnose="Postinfektiöse Arthritis nach Röteln (Rubellavirus)",
         beschreibung=(
             "Klinisches Farbfoto (1964) der rechten Hand von dorsal mit gespreizten Fingern vor hellem, "
             "bläulich-weißem Hintergrund. Die Fingergelenke, v. a. die Mittelgelenke, wirken diskret spindelförmig "
             "aufgetrieben; Rötung oder Hautveränderungen sind nicht erkennbar, die Nägel unauffällig. Der Befund ist "
             "dezent und erschließt sich erst zusammen mit der Datensatzangabe (laut PHIL: Schwellung der "
             "Fingergelenke nach Röteln)."),
         lernhinweise=(
             "Arthralgien und Arthritis der kleinen Finger- und Handgelenke treten nach Röteln (und nach Rötelnimpfung) "
             "vor allem bei erwachsenen Frauen auf und klingen meist binnen Wochen ab; Differenzialdiagnosen: "
             "Parvovirus-B19-Arthritis, beginnende rheumatoide Arthritis."),
         patient="unbekannt", extra="",
         vielfalt=("Komplikation statt Exanthem: ergänzt das Rötelnexanthem beim Kleinkind (PHIL 712) um die "
                   "Gelenkbeteiligung bei einem anderen Patienten.")),
    dict(pid=26432, jahr="2022", historisch=False, geprueft=G_EINZELN,
         fachgebiet="Mikrobiologie; Virologie; Infektiologie",
         modalitaet="Rasterelektronenmikroskopie (REM), nachträglich eingefärbt", modalitaet_kurz="Elektronenmikroskopie",
         koerperregion="nicht zutreffend (Zellkultur)", befund_kurz="Mpox-Virus-REM",
         titel="Mpox-Viren auf infizierten Zellen (Rasterelektronenmikroskopie, eingefärbt)",
         diagnose="Mpox-Virus (Orthopoxvirus) auf infizierten VERO-E6-Zellen",
         beschreibung=(
             "Nachträglich eingefärbte rasterelektronenmikroskopische Aufnahme (2022) der Oberfläche infizierter "
             "Zellen aus der Zellkultur (VERO E6, grün). Die Zelloberfläche ist von zahlreichen fingerförmigen und "
             "gewundenen Ausstülpungen bedeckt; dazwischen liegen viele kleine, rundlich-ovale Viruspartikel (orange), "
             "einzeln verstreut. Die Farben sind künstlich und dienen nur der Unterscheidung von Zellen und Viren."),
         lernhinweise=(
             "Pockenviren gehören zu den größten Viren (ca. 200–300 nm). Mpox wird durch engen Haut- und "
             "Schleimhautkontakt übertragen; seit 2022 weltweite Ausbrüche (Klade IIb), in Zentralafrika Klade I."),
         patient="kein Patient (Zellkultur)", extra="",
         vielfalt="Erregerbild in neuer Modalität (REM) – ergänzt das klinische Mpox-Bild PHIL 12763."),
    # ---- Ergänzung 19.12.2026: fehlende Erreger/Krankheitsbilder (Filariose, Leishmaniose, Amöbiasis, Pneumocystis).
    # Suche über --suchen bzw. werk/oc2/cdc_such.py, Lizenz je Bild live geprüft, Kernbilder einzeln gesichtet.
    # Verworfen: PHIL 28600 (hochauflösende Datei serverseitig defekt: erste 512 KB Null-Bytes, zweimal identisch
    # geladen), 28881 (gleicher Patient wie 28880), 27274 (weniger eindeutig als 28678), 21112 (Alternative zu 26051).
    dict(pid=27002, jahr="1946", historisch=True, geprueft=G_EINZELN,
         fachgebiet="Infektiologie; Tropenmedizin; Angiologie (Lymphologie)",
         modalitaet="Klinisches Farbfoto, historisches Diapositiv (hochgelagertes Bein, Blick von der Fußseite)",
         modalitaet_kurz="Hautfoto", koerperregion="Bein (Unterschenkel und Fuß), Seite nicht angegeben",
         befund_kurz="Elephantiasis-Filariose",
         titel="Elephantiasis des Beins bei lymphatischer Filariose (historisches Foto)",
         diagnose="Lymphatische Filariose mit Elephantiasis (chronisches Lymphödem) des Beins",
         beschreibung=(
             "Historisches, farblich stark verblasstes Diapositiv (1946): ein auf weißen Tüchern und Kissen "
             "hochgelagertes Bein, in Längsrichtung von der Fußseite aufgenommen. Unterschenkel und Fuß sind massiv, "
             "säulenartig verdickt; die Haut ist derb, grob höckerig-verrukös und schuppig verändert (Pachydermie). "
             "Über dem Sprunggelenk und am Fuß tiefe, quer verlaufende Hautfalten zwischen wulstigen Hautpolstern; die "
             "Zehen wirken im Verhältnis klein und gedrungen. Vom Patienten ist außer dem Bein nichts zu sehen."),
         lernhinweise=(
             "Lymphatische Filariose (Wuchereria bancrofti, Brugia spp.; Übertragung durch Stechmücken) schädigt die "
             "Lymphgefäße; nach Jahren entsteht ein chronisches Lymphödem mit Hautverdickung, Faltenbildung und "
             "verruköser Oberfläche (Elephantiasis), oft mit wiederkehrenden Erysipelen. Nachweis: Mikrofilarien im "
             "nachts entnommenen Blut bzw. Antigentest; Differenzialdiagnosen: Podokoniose, primäres Lymphödem, "
             "chronisch-venöse Insuffizienz."),
         patient="unbekannt",
         extra="Farben des historischen Diapositivs stark verblasst; der Befund ist dennoch eindeutig erkennbar.",
         vielfalt=("Typischer Fall einer fortgeschrittenen Elephantiasis des Beins mit Hautfalten und verruköser Haut; "
                   "historisches Foto (1946).")),
    dict(pid=28880, jahr="", historisch=True, geprueft=G_EINZELN,
         fachgebiet="Infektiologie; Tropenmedizin; Dermatologie",
         modalitaet="Klinisches Farbfoto, älteres Diapositiv (linker Arm von lateral)", modalitaet_kurz="Hautfoto",
         koerperregion="Linker Ober- und Unterarm (lateral)", befund_kurz="Kutane-Leishmaniose",
         titel="Kutane Leishmaniose: mehrere ulzerierte Knoten am linken Arm",
         diagnose="Kutane Leishmaniose (Neuwelt-Leishmaniose aus Mittelamerika, Art nicht angegeben)",
         beschreibung=(
             "Klinisches Farbfoto (älteres Diapositiv) des linken Arms eines sitzenden Mannes von lateral; zwei Hände "
             "halten Hemd und Ärmel zurück, im Hintergrund Holzstuhl und Fliesenboden, kein Gesicht im Bild. Entlang "
             "der Außenseite von Oberarm, Ellenbogen und Unterarm liegen mehrere linsen- bis münzgroße, rötlich-livide "
             "Knoten und Plaques hintereinander; mehrere sind zentral ulzeriert und mit kleinen dunklen Krusten bedeckt, "
             "mit erhabenem Randwall. Die Haut dazwischen ist leicht gerötet und glänzend, sonst gebräunt."),
         lernhinweise=(
             "Kutane Leishmaniose (Übertragung durch Sandmücken) beginnt als Papel an der Stichstelle und entwickelt "
             "sich über Wochen zu einem schmerzlosen Ulkus mit erhabenem Randwall; mehrere Herde entstehen durch "
             "mehrere Stiche oder lymphogene („sporotrichoide“) Ausbreitung. Diagnose durch Erregernachweis aus dem "
             "Ulkusrand (Abstrich, Biopsie, PCR); bei Neuwelt-Arten wie L. braziliensis auf Schleimhautbefall achten. "
             "Differenzialdiagnosen: Sporotrichose, atypische Mykobakteriose, Ekthyma."),
         patient="männlich, erwachsen (Alter unbekannt)",
         extra="Gleicher Patient wie PHIL 28881 (Ansicht von medial); nur diese Ansicht aufgenommen.",
         vielfalt=("Typischer Fall mehrerer ulzerierter Herde in Reihe am Arm (Neuwelt-Leishmaniose, Mittelamerika) "
                   "bei gebräunter Haut.")),
    dict(pid=28678, jahr="1967", historisch=True, geprueft=G_EINZELN,
         fachgebiet="Mikrobiologie; Parasitologie; Infektiologie; Gastroenterologie",
         modalitaet="Lichtmikroskopie, Trichrom-Färbung, 1150×", modalitaet_kurz="Mikroskopie-Trichrom",
         koerperregion="nicht zutreffend (Trichrom-gefärbtes Präparat, laut PHIL nicht näher bezeichnet)",
         befund_kurz="Entamoeba-histolytica-Trophozoit",
         titel="Entamoeba histolytica: Trophozoit mit phagozytierten Erythrozyten (Trichrom-Färbung)",
         diagnose="Amöbiasis – Trophozoit von Entamoeba histolytica mit Erythrophagozytose",
         beschreibung=(
             "Lichtmikroskopische Aufnahme (1967) eines Trichrom-gefärbten Präparats bei 1150-facher Vergrößerung, "
             "Hintergrund bläulich-grau mit feinem Detritus. Bildmittig ein länglich-ovaler, amöboid geformter "
             "Trophozoit mit fein granuliertem, blaugrünem Zytoplasma. Im rechten Abschnitt liegt ein runder, "
             "ringförmig begrenzter Kern (laut Legende ein großer Einzelkern); im Zytoplasma fünf bis sechs dunkle, "
             "runde Einschlüsse (phagozytierte Erythrozyten). Links oberhalb ein kleinerer, blasser ovaler Körper ohne "
             "Einschlüsse. Das Bild ist leicht unscharf, die Merkmale sind aber erkennbar."),
         lernhinweise=(
             "Phagozytierte Erythrozyten (Erythrophagozytose) sprechen für die pathogene E. histolytica und gegen die "
             "morphologisch gleiche, harmlose E. dispar; typisch ist ein Kern mit feinem peripherem Chromatin und "
             "zentralem Karyosom. Klinisch: Amöbenruhr mit blutig-schleimigen Durchfällen, als Komplikation "
             "Amöbenleberabszess; Diagnostik heute v. a. Antigen- bzw. PCR-Nachweis im Stuhl."),
         patient="unbekannt (mikroskopisches Präparat)", extra="",
         vielfalt=("Typischer Fall: einzelner Trophozoit mit mehreren phagozytierten Erythrozyten; historische "
                   "Aufnahme (1967).")),
    dict(pid=26051, jahr="1961", historisch=True, geprueft=G_EINZELN,
         fachgebiet="Mikrobiologie; Pathologie; Infektiologie; Pneumologie",
         modalitaet="Histologie, Methenamin-Silber-Färbung mit grüner Gegenfärbung, 512×",
         modalitaet_kurz="Histologie-Silber",
         koerperregion="Lunge (Alveolen; laut Bild – Gewebeart in PHIL nicht näher bezeichnet)",
         befund_kurz="Pneumocystis-jirovecii-Zysten",
         titel="Pneumocystis jirovecii: Zystennester im alveolären Exsudat (Silberfärbung)",
         diagnose="Pneumocystis-Pneumonie (PcP) – Zysten von Pneumocystis jirovecii (früher P. carinii)",
         beschreibung=(
             "Mikroskopische Aufnahme (1961) eines mit Methenamin-Silber gefärbten Gewebeschnitts bei 512-facher "
             "Vergrößerung, Gegenfärbung blassgrün. Die Alveolarräume sind von schaumig-wabigem, blassgrünem Material "
             "ausgefüllt; darin liegen mehrere Nester dunkelbrauner bis schwarzer, runder bis becher- und "
             "sichelförmiger Zysten, teils eingedellt („zerdrückter Tischtennisball“). Dazwischen zarte Alveolarsepten; "
             "am unteren Bildrand schwarz imprägnierte Bindegewebsfasern."),
         lernhinweise=(
             "Pneumocystis jirovecii ist ein atypischer Pilz und verursacht bei Immunsuppression (HIV mit CD4 < 200/µl, "
             "Transplantation, Steroide) eine interstitielle Pneumonie mit Belastungsdyspnoe, trockenem Husten und "
             "Hypoxämie. Nachweis in BAL oder induziertem Sputum (Grocott-Silberfärbung, Immunfluoreszenz, PCR); "
             "Therapie und Prophylaxe mit Cotrimoxazol."),
         patient="unbekannt (Gewebepräparat)", extra="",
         vielfalt=("Typischer Fall: Zystennester im schaumigen alveolären Exsudat in der Silberfärbung; historische "
                   "Aufnahme (1961).")),
    # ------------------------------------------------------------------ Ergänzung 19.12.2026 (Zielliste: fehlende Infektionskrankheiten)
    # Suche über die PHIL-Schnellsuche (1 Ergebnisseite), Lizenz je Bild live geprüft (Feld „Copyright Restrictions“),
    # jedes Bild einzeln gesichtet. Bewusst NICHT übernommen: Kinderfotos (z. B. Meningokokkämie bei Säuglingen,
    # Scharlach-Exanthem am Unterarm unbekannten Alters PHIL 5163) und Gesichtsbilder (Erysipel im Gesicht).
    dict(pid=14805, jahr="1972", historisch=True,
         fachgebiet="Infektiologie; Pneumologie; Radiologie",
         modalitaet="Röntgen-Thorax a.p. (historische Aufnahme, Reproduktion des Röntgenfilms)", modalitaet_kurz="Roentgen-Thorax",
         koerperregion="Thorax", befund_kurz="Lungentuberkulose-Kaverne",
         titel="Fortgeschrittene beidseitige Lungentuberkulose mit Kaverne rechts apikal (Röntgen a.p.)",
         diagnose="Weit fortgeschrittene beidseitige Lungentuberkulose (Mycobacterium tuberculosis) mit Kavernenbildung rechts apikal",
         beschreibung=(
             "Historische anterior-posteriore Thoraxaufnahme (1972) als Reproduktion des Röntgenfilms; der rechte "
             "Thoraxrand ist am linken Bildrand angeschnitten. In beiden Oberfeldern fleckig-streifige, teils konfluierende "
             "Verschattungen; rechts apikal und im rechten Oberfeld mehrere rundliche Aufhellungen mit verdichtetem Randsaum "
             "(Kavernen) inmitten der Infiltrate. Links streifig-fleckige Verdichtungen im Ober- und Mittelfeld, rechts "
             "parakardial flaue Infiltrate im Unterfeld; der Mittelschatten ist in der a.p.-Projektion verbreitert. Über der "
             "oberen Trachea projiziert sich eine ovale, ringförmige Verdichtung (am ehesten Trachealkanüle bzw. "
             "Fremdmaterial). Keine Beschriftungen im Bild."),
         lernhinweise=(
             "Die postprimäre Tuberkulose bevorzugt die apikalen und posterioren Oberlappensegmente: fleckig-noduläre "
             "Infiltrate, Kavernen, später Fibrose, Hilusraffung und Verkalkungen. Kavernen bedeuten hohe Infektiosität "
             "(offene Tuberkulose): Isolation, Sputum auf säurefeste Stäbchen, PCR und Kultur. DD: abszedierende Pneumonie, "
             "kavernisierendes Bronchialkarzinom, Granulomatose mit Polyangiitis."),
         patient="unbekannt",
         extra=("Die ringförmige Verdichtung über der oberen Trachea wird in der PHIL-Beschreibung nicht erklärt (am ehesten "
                "Trachealkanüle). Historische Filmreproduktion mit eingeschränkter Bildqualität."),
         vielfalt=("Erstes Röntgenbild zur Lungentuberkulose im Archiv: typischer fortgeschrittener Oberfeldbefund mit "
                   "Kaverne; ergänzt das Ziehl-Neelsen-Präparat (PHIL 5789).")),
    dict(pid=17528, jahr="1963", historisch=True,
         fachgebiet="Infektiologie; Dermatologie; Allgemeinmedizin",
         modalitaet="Klinisches Farbfoto (historisches Diapositiv, Nahaufnahme der Haut)", modalitaet_kurz="Hautfoto",
         koerperregion="Rechter Oberschenkel, Außenseite", befund_kurz="Erysipel",
         titel="Erysipel am rechten Oberschenkel: scharf begrenzte, flammenförmige Rötung",
         diagnose="Erysipel (Streptokokkeninfektion der Dermis und Lymphgefäße)",
         beschreibung=(
             "Historisches klinisches Farbfoto (1963) der Außenseite eines rechten Oberschenkels im Querformat. Links im Bild "
             "eine großflächige, kräftig hochrote, glänzende und leicht erhabene Rötung mit gespannter, ödematöser Haut; sie "
             "ist scharf gegen die gesunde Haut abgegrenzt und läuft nach rechts in unregelmäßigen, zungen- bzw. "
             "flammenförmigen Ausläufern aus. Am Rand einzelne kleine, gerötete Papeln bzw. Bläschen. Rechts normal "
             "gefärbte Haut, am unteren Bildrand helles Laken; kein Gesicht im Bild."),
         lernhinweise=(
             "Erysipel: scharf begrenzte, überwärmte, flammenförmige Rötung mit Fieber und Schüttelfrost; Erreger meist "
             "β-hämolysierende Streptokokken der Gruppe A, Eintrittspforte oft Interdigitalmykose oder kleine Wunden. "
             "Therapie Penicillin; DD Phlegmone (unscharf, tiefer), Beinvenenthrombose, Kontaktekzem, Stauungsdermatitis."),
         patient="unbekannt", extra="",
         vielfalt="Erstes Bild zum Erysipel im Archiv: typischer Befund mit scharf begrenzter, glänzender Rötung und zungenförmigen Ausläufern."),
    dict(pid=14430, jahr="1986", historisch=True,
         fachgebiet="Infektiologie; Dermatologie; Onkologie",
         modalitaet="Klinisches Farbfoto (Diapositiv, Nahaufnahme der Haut)", modalitaet_kurz="Hautfoto",
         koerperregion="Rechte Ferse, Innenseite", befund_kurz="Kaposi-Sarkom",
         titel="Kaposi-Sarkom: livide Flecken, Plaques und Knoten an der Ferse",
         diagnose="Kaposi-Sarkom (HHV-8-assoziierter Gefäßtumor, typischerweise bei HIV/AIDS)",
         beschreibung=(
             "Klinisches Farbfoto (1986) der Innenseite einer rechten Ferse im Hochformat vor hellem Laken. Auf der Haut "
             "mehrere unscharf begrenzte, livide bis violett-braune Flecken und flache Plaques unterschiedlicher Größe, teils "
             "konfluierend, vor allem an der Fersenrundung. Links unten ein schärfer begrenzter, leicht erhabener, "
             "dunkelbrauner Knoten, in der Bildmitte ein kleinerer ovaler Herd mit hellem Zentrum. Die Hautfelderung der "
             "Fußsohle ist gut erkennbar; keine Ulzeration, keine identifizierenden Merkmale."),
         lernhinweise=(
             "Kaposi-Sarkom: livide Flecken, Plaques und Knoten an Haut (bevorzugt Beine/Füße), Schleimhaut (Gaumen) und "
             "inneren Organen; AIDS-definierende Erkrankung, ausgelöst durch HHV-8. Therapie vor allem antiretroviral "
             "(Immunrekonstitution). DD: Hämatom, Angiom, bazilläre Angiomatose, Akroangiodermatitis."),
         patient="unbekannt", extra="",
         vielfalt="Erstes Bild zum Kaposi-Sarkom: akrale Manifestation mit Flecken, Plaques und Knoten nebeneinander (verschiedene Stadien)."),
    dict(pid=6065, jahr="1987", historisch=True,
         fachgebiet="Infektiologie; Zahnmedizin/Mund-Kiefer-Gesichtschirurgie; HNO",
         modalitaet="Klinisches Farbfoto der Mundhöhle (intraoral, Diapositiv)", modalitaet_kurz="Mundhoehle-Foto",
         koerperregion="Mundhöhle (Wangenschleimhaut, Zunge)", befund_kurz="Orale-Candidose-HIV",
         titel="Mundsoor bei HIV-Infektion: weißliche Beläge auf der Wangenschleimhaut",
         diagnose="Pseudomembranöse orale Candidose (Mundsoor) als opportunistische Infektion bei HIV/AIDS",
         beschreibung=(
             "Klinisches Farbfoto (1987) mit Blick in die weit geöffnete Mundhöhle; links unten der Zungenrücken, links oben "
             "Schneidezähne, oben und unten rechts je ein Zahn mit Metallkrone. Auf der geröteten Wangenschleimhaut und am "
             "Übergang zum Mundboden zahlreiche kleine, weißlich-cremige Beläge, teils punktförmig, teils streifig "
             "konfluierend; dazwischen Speichelbläschen. Die Zungenoberfläche ist rosig mit feiner Papillenzeichnung. Keine "
             "Lippen- oder Gesichtsanteile im Bild."),
         lernhinweise=(
             "Mundsoor: weißliche, abwischbare Beläge auf gerötetem Grund (DD Leukoplakie und orale Haarleukoplakie: nicht "
             "abwischbar). Bei Erwachsenen ohne Risikofaktoren (inhalative Steroide, Antibiotika, Prothese, Diabetes) an eine "
             "Immunschwäche denken und einen HIV-Test anbieten; Soorösophagitis ist AIDS-definierend. Therapie lokal "
             "(Amphotericin B, Nystatin) oder Fluconazol."),
         patient="36 Jahre, HIV-positiv (laut PHIL-Beschreibung), Geschlecht nicht angegeben", extra="",
         vielfalt="Erstes Bild zur Candidose im Archiv: typischer pseudomembranöser Mundsoor bei HIV-Infektion."),
    dict(pid=4151, jahr="1972", historisch=True,
         fachgebiet="Infektiologie; Dermatologie/Venerologie; Proktologie",
         modalitaet="Klinisches Farbfoto (historisches Diapositiv mit Farbstich), Perianalregion", modalitaet_kurz="Hautfoto",
         koerperregion="Perianalregion", befund_kurz="Condylomata-acuminata-perianal",
         titel="Perianale Condylomata acuminata (Feigwarzen)",
         diagnose="Condylomata acuminata (Feigwarzen) perianal, HPV-Infektion",
         beschreibung=(
             "Historisches klinisches Farbfoto (1972) der Perianalregion eines Mannes; die Gesäßhälften werden von der Hand "
             "des Untersuchers gespreizt (rechts im Bild Finger sichtbar). Am oberen Bildrand in der Analfalte ein Beet aus "
             "zahlreichen weißlich-gelben, papillomatösen, blumenkohlartigen Papeln, die länglich zusammenfließen. Darunter "
             "dunkle Behaarung, am unteren Bildrand unscharf eine rosafarbene Rundung (am ehesten Skrotum). Deutlicher "
             "violett-gelber Farbstich des alten Diapositivs; keine Gesichter oder Beschriftungen."),
         lernhinweise=(
             "Condylomata acuminata: weiche, hautfarbene bis weißliche, blumenkohlartige Papeln anogenital, meist durch "
             "Niedrigrisiko-HPV (Typ 6/11); Sexualpartner mituntersuchen, bei Analbefall Proktoskopie. DD Condylomata lata "
             "der sekundären Syphilis (breitbasig, nässend – vgl. PHIL 32375), Mollusken, Marisken. Prävention: HPV-Impfung."),
         patient="männlich, Alter unbekannt",
         extra="Intimbereich – nur im medizinischen Lehrkontext verwenden; keine identifizierenden Merkmale.",
         vielfalt=("Erstes Bild zu Condylomata acuminata: klassischer blumenkohlartiger Befund perianal – Gegenstück zu den "
                   "Condylomata lata der Syphilis im Archiv.")),
    dict(pid=6423, jahr="1966", historisch=True,
         fachgebiet="Infektiologie; Mikrobiologie; Neurologie",
         modalitaet="Lichtmikroskopie, Gram-Färbung, Ölimmersion (ca. 1150×), Präparat aus Bakterienkultur",
         modalitaet_kurz="Mikroskopie-Gram", koerperregion="Bakterienkultur (Erreger)", befund_kurz="Neisseria-meningitidis-Gram",
         titel="Neisseria meningitidis: gramnegative Diplokokken (Gram-Färbung)",
         diagnose="Neisseria meningitidis (Meningokokken) – gramnegative Diplokokken, Erreger von Meningitis und Sepsis",
         beschreibung=(
             "Historische lichtmikroskopische Aufnahme (1966) eines Gram-gefärbten Kulturpräparats bei etwa 1150-facher "
             "Vergrößerung. Auf blass-rosafarbenem Hintergrund liegen verstreut zahlreiche kleine, rot-rosa angefärbte "
             "(gramnegative) Kokken, überwiegend paarig als Diplokokken mit einander zugewandten, abgeflachten Seiten "
             "(Kaffeebohnen- bzw. Semmelform), vereinzelt in kleinen Gruppen. Körperzellen fehlen, da es sich um ein "
             "Kultur- und kein Liquorpräparat handelt."),
         lernhinweise=(
             "Gramnegative Diplokokken im Liquor (oft in Granulozyten) sprechen bei Meningitis für Meningokokken; Leitsymptome "
             "Fieber, Kopfschmerz, Meningismus, Petechien bis Waterhouse-Friderichsen-Syndrom. Sofort Blutkulturen, "
             "Dexamethason und Ceftriaxon (Therapie nicht wegen der Lumbalpunktion verzögern), Umgebungsprophylaxe, "
             "Meldepflicht. DD gramnegativer Diplokokken: Neisseria gonorrhoeae, Moraxella catarrhalis."),
         patient="unbekannt (Kulturpräparat)", extra="",
         vielfalt=("Erstes Bild zu Meningokokken im Archiv: Kultur-Gram-Präparat mit typischen Diplokokken; Gegenstück zu den "
                   "grampositiven Haufenkokken (Staphylococcus aureus, PHIL 26014).")),
]

# Feld `vielfalt` (Nachtrag Vielfalt §1): Was unterscheidet das Bild von anderen Bildern derselben Diagnose?
# Beruht auf der Einzelsichtung jedes Bildes (Dezember 2026) und den PHIL-Angaben.
VIELFALT: dict[int, str] = {
    9875: "Typischer Fall: klassisches Zielscheiben-Erythem (bull's eye) mit kräftigem Zentrum und äußerem Ring "
          "bei einer erwachsenen Frau mit heller Haut, Oberarm-Rückseite; Farbfoto 2007.",
    3168: "Typischer Fall: grobfleckig konfluierendes makulopapulöses Exanthem am 3. Exanthemtag, helle Haut, "
          "Bauch; historisches Diapositiv (1958).",
    6111: "Enanthem des Prodromalstadiums (3. präeruptiver Tag) an der Wangenschleimhaut; ergänzt das "
          "Masernexanthem PHIL 3168 (anderer Patient). Befund hier eher zart ausgeprägt.",
    712: "Typischer Fall bei einem Kleinkind (kein Gesicht im Bild): feinfleckiges, kaum konfluierendes Exanthem "
         "am Rücken, helle Haut; Vergleichsbild zum gröber konfluierenden Masernexanthem PHIL 3168.",
    25240: "Erwachsene Patientin mit dunkler Hautfarbe am 6. Krankheitstag: Läsionen verschiedener Stadien "
           "(„Sternenhimmel“) auf dunkler Haut, auf der die Rötung kaum sichtbar ist.",
    21507: "Typischer Fall: gruppierte Bläschen in einem Dermatomband (Th10–Th11) bei heller Haut; im Gegensatz "
           "zu den disseminierten Varizellen (PHIL 25240) streng segmental.",
    12763: "Mpox aus dem Kongobecken (Ausbruch 1997) bei dunkler Haut: monomorphe Läsionen an beiden Händen im "
           "Abheilungsstadium; Person vermutlich Kind oder jugendlich (Alter nicht angegeben).",
    15381: "Typischer Prädilektionsort (Interdigitalfalte) bei dunkler Haut; dezenter Befund, der zeigt, wie "
           "unscheinbar Skabies-Papeln sein können.",
    22843: "Typischer Fall: große anuläre Plaque mit schuppendem Randwall bei dunkler Haut (Schulter); "
           "historisches Diapositiv (1964) mit Blaustich.",
    32409: "Primärstadium (Ulcus durum) beim Mann, Schwarz-Weiß-Foto (1972); bildet mit PHIL 16975 (Handflächen) "
           "und PHIL 3508 (Fußsohlen) eine Stadienreihe der Syphilis an drei verschiedenen Patienten.",
    16975: "Sekundärstadium an den Handflächen (papulöse Syphilide mit Schuppenkrause), Farbfoto 1973; anderer "
           "Patient als PHIL 32409 (Primäraffekt) und PHIL 3508 (Fußsohlen).",
    3508: "Sekundärstadium an den Fußsohlen: bräunliche papulosquamöse Herde auf trockener, rissig schuppender "
          "Haut, Farbfoto 1971; ergänzt PHIL 16975 (Handflächen, anderer Patient).",
    1941: "Typischer Fall: ausgestanztes Ulkus mit breitem Randwall und Schuppenkrause am behaarten Unterschenkel, "
          "helle Haut.",
    26960: "Typischer Fall der tuberkuloiden Lepra: sehr große, zirzinäre Herde mit schmalem Randwall am Rumpf, "
           "helle Haut; Diapositiv mit schwarzen Rändern.",
    1962: "Typischer Fall bei einem Kind (kein Gesicht im Bild): makulös-petechiales Exanthem an Hand und "
          "Unterarm, helle Haut.",
    2033: "Typischer Fall: schwarzer, trockener Schorf mit livide-rötlicher Umgebung am Unterarm, helle Haut; "
          "historisches Foto (1962).",
    1669: "Vektor-Referenzbild: adultes, nicht vollgesogenes Weibchen von Ixodes scapularis in Rückenansicht.",
    9534: "Vektor-Referenzbild: weibliche Aedes aegypti beim Blutsaugen mit weißer Leierzeichnung auf dem Thorax; "
          "Gegenstück zu Anopheles gambiae (PHIL 17696).",
    17696: "Vektor-Referenzbild: weibliche Anopheles gambiae in Seitenansicht, prall mit Blut gefüllt; zum "
           "Vergleich mit Aedes aegypti (PHIL 9534).",
    5856: "Typischer Fall: dünner Ausstrich mit hoher Parasitendichte – Ringformen (Mehrfachbefall, "
          "Accolé-Formen) und sichelförmige Gametozyten in einem Gesichtsfeld.",
    5789: "Typischer Fall: schlanke, teils granulierte säurefeste Stäbchen in der Ziehl-Neelsen-Färbung bei 1000×.",
    4085: "Typischer Fall: Gram-gefärbter Urethralabstrich mit dicht gepackten Granulozyten, nur einzelne davon "
          "mit vielen intrazellulären Diplokokken.",
}


LIZENZ_HINWEIS = (
    "Lizenz dieser Datei einzeln geprüft (PHIL-Detailseite, Feld „Copyright Restrictions“, abgerufen {datum}): "
    "„Permission is not required for public domain images, however, these images are provided by CDC …“ – "
    "gemeinfrei (geschützte PHIL-Bilder tragen stattdessen „This image is copyright protected …“; der frühere "
    "Wortlaut „None – This image is in the public domain and thus free of any copyright restrictions“ wird auf "
    "PHIL nicht mehr angezeigt). CDC erbittet bei Weitergabe die Nennung von CDC, ggf. der Fotografin/des "
    "Fotografen und der CDC-Website als kostenlose Quelle.")


def _urheber(d: dict) -> str:
    prov = re.sub(r"\s*/\s*", "/", d["provider"]).strip()
    credit = d.get("credit", "").strip()
    if credit and credit.split()[-1] not in prov:
        prov += f"; Foto: {credit}"
    return prov


def main(alle: bool = False):
    """AUSWAHL verarbeiten. Einträge, deren Staging-Datei schon im Manifest steht, bleiben unverändert (sonst würden
    Abrufdatum in ``hinweise``/``zitation`` und die Reihenfolge neu geschrieben); ``--alle`` prüft und schreibt alle
    neu (Lizenz jeder Datei erneut live)."""
    datum = time.strftime("%d.%m.%Y")
    m = kt.Manifest(KEY)
    vorhanden = {r["staging_datei"] for r in m.entries() if Path(r["staging_datei"]).exists()}
    n = 0
    for a in AUSWAHL:
        pid = a["pid"]
        if not alle and str(STAGING / f"PHIL-{pid}.jpg") in vorhanden:
            continue                       # bestehender Eintrag bleibt unverändert
        d = vorbereiten(pid, a.get("crop"))  # Lizenz dieser Datei erneut live prüfen
        if not d.get("lizenz_ok"):
            m.remove(str(STAGING / f"PHIL-{pid}.jpg"))
            continue
        urheber = _urheber(d)
        jahr = d["datum"] or a["jahr"]
        hinweise = [LIZENZ_HINWEIS.format(datum=datum)]
        if a["historisch"]:
            hinweise.append(f"Historische Aufnahme ({jahr})." if jahr else
                            "Historische Aufnahme (älteres Diapositiv, Aufnahmejahr nicht angegeben).")
        if a["extra"]:
            hinweise.append(a["extra"])
        hinweise.append("Datenschutz geprüft: kein Gesicht, keine Tätowierungen, keine Beschriftungen/IDs im Bild.")
        if "Kind" in a["patient"]:
            hinweise.append("Kind (laut Datensatz bzw. Körperproportionen): nur eine Körperregion ohne Gesicht "
                            "abgebildet, nicht identifizierbar.")
        zusatz = {}                        # optionale Felder laut Nachtrag Vielfalt
        if a.get("vielfalt") or VIELFALT.get(pid):
            zusatz["vielfalt"] = a.get("vielfalt") or VIELFALT[pid]
        if a.get("achtung"):
            zusatz["achtung"] = a["achtung"]
        m.add(**zusatz,
            staging_datei=d["staging"], fachgebiet=a["fachgebiet"], modalitaet=a["modalitaet"],
            modalitaet_kurz=a["modalitaet_kurz"], koerperregion=a["koerperregion"], befund_kurz=a["befund_kurz"],
            titel=a["titel"], diagnose=a["diagnose"], beschreibung=a["beschreibung"],
            lernhinweise=a["lernhinweise"], patient=a["patient"],
            label_original=d["caption"], original_id=f"PHIL-ID {pid}", original_url=d["tif_url"],
            datensatz_url=d["detail_url"], lizenz="Public Domain", lizenz_url=kt.LIZENZ_URLS["Public Domain"],
            urheber=urheber,
            namensnennung=f"Bild: {urheber}, PHIL-ID {pid} (CDC Public Health Image Library, phil.cdc.gov), "
                          f"Public Domain",
            zitation=(f"{urheber}{' (' + jahr + ')' if jahr else ''}. {a['titel']}. Public Health Image Library "
                      f"(PHIL), Centers for Disease Control and Prevention, PHIL-ID {pid}. "
                      f"{d['detail_url']} (abgerufen am {datum})."),
            bearbeitung=d["bearbeitung"], hinweise=" ".join(hinweise),
            geprueft=a.get("geprueft") or G_EINZELN,
        )
        n += 1
        time.sleep(1)                      # Server schonen
    print(f"{n} Einträge geschrieben; Manifest {m.path}: {len(m.entries())} Einträge")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--suchen":
        suchen(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "--vorbereiten":
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(3) as ex:   # höchstens 3 parallele Downloads
            for d in ex.map(lambda a: vorbereiten(int(a)), sys.argv[2:]):
                print(d.get("id"), d.get("lizenz_grund"), d.get("bearbeitung", ""))
    elif len(sys.argv) > 1 and sys.argv[1] == "--details":
        for a in sys.argv[2:]:
            d = details(int(a))
            print(json.dumps(d, ensure_ascii=False), lizenz_ok(d))
            time.sleep(0.5)
    else:
        main(alle="--alle" in sys.argv[1:])
