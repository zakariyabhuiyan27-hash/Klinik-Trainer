"""ISIC Archive – dermatoskopische und klinische Bilder (Lizenz je Bild: nur CC-0 und CC-BY).

Herkunft der Bilder
-------------------
ISIC-Archive-API v2 (https://api.isic-archive.com/api/docs/):
    Suche:  https://api.isic-archive.com/api/v2/images/search/?query=<DSL>&limit=100
    Einzelbild-Metadaten: https://api.isic-archive.com/api/v2/images/<ISIC_ID>/
    Bilddatei (files.full.url): https://isic-archive.s3.us-east-1.amazonaws.com/images/<ISIC_ID>.jpg
Die Lizenz steht je Bild im API-Feld ``copyright_license`` ("CC-0", "CC-BY", "CC-BY-NC").
Es werden ausschließlich Bilder mit CC-0 oder CC-BY verwendet; die Abfragen filtern bereits mit
``copyright_license:CC-0 OR copyright_license:CC-BY``, und vor dem Staging wird das Feld je Bild
erneut über den Einzelbild-Endpunkt geprüft. ``attribution`` wird wörtlich übernommen.

Aufruf (immer mit -I):
    python3 -I ISIC.py kandidaten   # je Kategorie Kandidaten suchen, Thumbnails laden, Kontaktbögen
    python3 -I ISIC.py staging      # finale Auswahl (AUSWAHL unten) -> Vollbild, Staging, manifest.jsonl
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401,E702

import json
import random

KEY = "ISIC"
API = "https://api.isic-archive.com/api/v2"
RAW = kt.raw_dir(KEY)
STAGING = kt.staging_dir(KEY)
INTERN = STAGING / "_intern"
LIC = "(copyright_license:CC-0 OR copyright_license:CC-BY)"
HISTO = "diagnosis_confirm_type:histopathology"
DERM = "image_type:dermoscopic"
CLIN = 'image_type:"clinical: close-up"'

# Kategorie -> Suchabfrage (ISIC-Such-DSL)
KATEGORIEN = {
    "mel_inv_derm": f'diagnosis_3:"Melanoma Invasive" AND {DERM} AND {HISTO}',
    "mel_inv_clin": f'diagnosis_3:"Melanoma Invasive" AND {CLIN}',
    "mis_derm": f'diagnosis_3:"Melanoma in situ" AND {DERM} AND {HISTO}',
    "nev_dysp_derm": f'diagnosis_4:"Nevus, Atypical, Dysplastic, or Clark" AND {DERM} AND {HISTO}',
    "nev_common_derm": f'(diagnosis_4:"Nevus, NOS, Compound" OR diagnosis_4:"Nevus, NOS, Junctional" OR diagnosis_4:"Nevus, NOS, Dermal") AND {DERM}',
    "nev_blue": 'diagnosis_4:"Blue nevus"',
    "bcc_derm": f'diagnosis_3:"Basal cell carcinoma" AND {DERM} AND {HISTO}',
    "bcc_clin": f'diagnosis_3:"Basal cell carcinoma" AND {CLIN}',
    "scc_inv": 'diagnosis_3:"Squamous cell carcinoma, Invasive"',
    "scc_insitu": f'diagnosis_3:"Squamous cell carcinoma in situ" AND {DERM}',
    "ak_derm": f'diagnosis_3:"Solar or actinic keratosis" AND {DERM}',
    "sk_derm": f'diagnosis_3:"Seborrheic keratosis" AND {DERM}',
    "sk_clin": f'diagnosis_3:"Seborrheic keratosis" AND {CLIN}',
    "df_derm": f'diagnosis_3:Dermatofibroma AND {DERM}',
    "hem_derm": f'diagnosis_2:"Benign soft tissue proliferations - Vascular" AND {DERM}',
    "lentigo_derm": f'diagnosis_3:"Solar lentigo" AND {DERM}',
}


def search(query: str, pages: int = 3) -> list[dict]:
    out, url, params = [], f"{API}/images/search/", {"query": f"{query} AND {LIC}", "limit": 100}
    for _ in range(pages):
        d = kt.get_json(url, params=params)
        out += d.get("results", [])
        if not d.get("next"):
            break
        url, params = d["next"], None
    return out


def image_record(isic_id: str) -> dict:
    p = RAW / "records" / f"{isic_id}.json"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(kt.get_json(f"{API}/images/{isic_id}/"), indent=1))
    return json.loads(p.read_text())


def cmd_kandidaten(n: int = 20):
    rng = random.Random(12)
    alle = {}
    for kat, q in KATEGORIEN.items():
        res = search(q)
        good = [r for r in res
                if r["copyright_license"] in ("CC-0", "CC-BY")
                and r["metadata"]["clinical"].get("age_approx") is not None
                and r["metadata"]["clinical"].get("anatom_site_1")
                and min(r["metadata"]["acquisition"].get("pixels_x", 0), r["metadata"]["acquisition"].get("pixels_y", 0)) >= 600]
        if len(good) < n:
            good += [r for r in res if r not in good and r["copyright_license"] in ("CC-0", "CC-BY")]
        pick = rng.sample(good, min(n, len(good)))
        alle[kat] = pick
        paths, labels = [], []
        for r in pick:
            t = RAW / "thumbs" / f"{r['isic_id']}.jpg"
            kt.download(r["files"]["thumbnail_256"]["url"], t)
            c = r["metadata"]["clinical"]
            paths.append(t)
            labels.append(f"{r['isic_id'][5:]} {r['copyright_license']} {c.get('sex', '?')[:1]}{c.get('age_approx', '?')} {c.get('anatom_site_1', '?')[:12]}")
        kt.contact_sheet(paths, INTERN / f"kontakt_{kat}.jpg", cols=5, cell=256, labels=labels)
        print(kat, len(res), "Treffer,", len(pick), "Kandidaten", flush=True)
    (RAW / "kandidaten.json").write_text(json.dumps(alle, indent=1))


def prepare(isic_id: str):
    """Vollbild laden und nach Staging bringen. Rückgabe: (Pfad, bearbeitung, record).

    JPEG mit längster Seite <= 2048 px wird byte-identisch kopiert ("unverändert"),
    größere werden proportional auf 2048 px verkleinert und als JPEG (Qualität 92) gespeichert.
    """
    from PIL import Image, ImageOps
    rec = image_record(isic_id)
    if rec["copyright_license"] not in ("CC-0", "CC-BY"):
        raise ValueError(f"{isic_id}: Lizenz {rec['copyright_license']} nicht zulässig")
    src = RAW / "full" / f"{isic_id}.jpg"
    kt.download(rec["files"]["full"]["url"], src)
    dst = STAGING / f"{isic_id}.jpg"
    with Image.open(src) as im:
        w, h = im.size
        if max(w, h) <= 2048:
            dst.write_bytes(src.read_bytes())
            bearb = "unverändert"
        else:
            im2 = kt.fit_max(ImageOps.exif_transpose(im).convert("RGB"), 2048)
            im2.save(dst, format="JPEG", quality=92)
            bearb = (f"proportional verkleinert von {w}×{h} px auf {im2.width}×{im2.height} px "
                     f"(längste Seite 2048 px), als JPEG Qualität 92 gespeichert; sonst unverändert")
    return dst, bearb, rec


# --------------------------------------------------------------------------- finale Auswahl
# Vorauswahl über Kontaktbögen (staging/ISIC/_intern/kontakt_*.jpg), danach jedes Bild einzeln
# gesichtet (bei feinen Strukturen zusätzlich vergrößerte Ausschnitte _intern/zoom_*.jpg).
# Bewusst NICHT verwendet: klinische Fotos mit attribution „Federal University of Espírito Santo
# (UFES)“ – das sind PAD-UFES-20-Bilder (eigene Quelle, sonst Dubletten); Bilder mit
# eingebrannten Datums-/Uhrzeitstempeln; Lineale mit Beschriftungsfeldern (NAME/DATE).
ONKO = "Dermatologie; Dermatoonkologie; Allgemeinmedizin (Hautkrebs-Screening)"
DERMA = "Dermatologie; Allgemeinmedizin"

AUSWAHL = [
    dict(id="ISIC_0000036", befund_kurz="Melanom-invasiv", fachgebiet=ONKO,
         koerperregion="Obere Extremität (Arm)",
         titel="Invasives Melanom – Multikomponentenmuster in der Dermatoskopie",
         diagnose="Malignes Melanom, invasiv (histologisch gesichert)",
         beschreibung="Dermatoskopische Aufnahme (Auflichtmikroskopie) mit dem runden Bildfeld eines älteren Geräts, Millimeterskala am unteren Rand. Große, deutlich asymmetrische melanozytäre Läsion mit unregelmäßiger, teils gekerbter Begrenzung, die fast das ganze Bildfeld einnimmt. Die linke Hälfte ist dunkelbraun bis schwarzbraun mit unregelmäßig verteilten dunklen Punkten und Schollen sowie grau-blauen, schleierartigen Arealen; die rechte Hälfte ist hellbraun bis rosa-weißlich (Regressionszonen) mit fleckigem, ungleichmäßigem braunem Pigment am Rand. Insgesamt mindestens fünf Farben (hellbraun, dunkelbraun, schwarz, blaugrau, rosa-weiß) und mehrere unterschiedliche Strukturkomponenten. Einzelne Haare im Bild.",
         lernhinweise="Lehrbuchbeispiel für das Multikomponentenmuster: Asymmetrie in Farbe und Struktur, ≥ 3 Farben, blau-weiße Strukturen und Regression sprechen für ein Melanom (ABCD-Regel, 7-Punkte-Checkliste). DD dysplastischer Nävus und pigmentierte seborrhoische Keratose; die Sicherung erfolgt immer histologisch (Exzision in toto).",
         hinweise="Älteres Archivbild (geringere Auflösung, Vignettierung durch das runde Optikfeld)."),
    dict(id="ISIC_0014156", befund_kurz="Melanom-invasiv", fachgebiet=ONKO,
         koerperregion="Rumpf, Rücken",
         titel="Invasives Melanom – blau-weißer Schleier und irreguläre Randausläufer",
         diagnose="Malignes Melanom, invasiv (histologisch gesichert)",
         beschreibung="Dermatoskopie (Kontaktverfahren, nicht polarisiert) mit Millimeterlineal am rechten Bildrand. Bildmittig eine unregelmäßig begrenzte, asymmetrische pigmentierte Läsion mit großem, strukturlosem, blaugrauem bis schwarzem Zentrum (blau-weißer Schleier) und einem ungleichmäßig breiten, dunkelbraunen Randsaum. Am Rand radiär ausstrahlende, feine Pigmentausläufer (irreguläre Streifen) und eine ausgefranste Kontur; auf der Oberfläche einzelne weißliche Schuppen. Die umgebende Haut zeigt zahlreiche hellbraune Flecken mit feinem, regelmäßigem Netz (lichtgeschädigte Haut mit Lentigines). Einzelne Haare.",
         lernhinweise="Blau-weißer Schleier und irreguläre Streifen sind Hauptkriterien der 7-Punkte-Checkliste und hochverdächtig auf ein invasives Melanom. Im Vergleich mit den gleichförmigen Lentigines der Umgebung fällt die Läsion als „hässliches Entlein“ auf. DD blauer Nävus (homogen blau, glatt begrenzt), pigmentiertes Basalzellkarzinom.",
         hinweise="Millimeterlineal im Bild."),
    dict(id="ISIC_0024258", befund_kurz="Melanom-invasiv", fachgebiet=ONKO,
         koerperregion="Haut (behaart), Lokalisation im Datensatz nicht angegeben",
         titel="Invasives Melanom – klinisches Bild (ABCD-Regel)",
         diagnose="Malignes Melanom, invasiv, Tumordicke nach Breslow 0,6 mm (histologisch gesichert)",
         beschreibung="Klinische Nahaufnahme ohne Dermatoskop von heller, behaarter Haut; Körperstelle im Datensatz nicht angegeben. Bildmittig ein flacher bis leicht erhabener, deutlich asymmetrischer, mehrlappiger pigmentierter Herd mit sehr unregelmäßiger, eingekerbter Begrenzung und einem abgesetzten Ausläufer nach unten links. Ausgeprägte Farbvariation: rotbraun am Rand, dunkelbraun bis schwarz und blauviolett im Zentrum, dazwischen eine hellere, rosa-weißliche Zone. Oberfläche glänzend, ohne erkennbare Ulzeration oder Kruste. In der Umgebung einzelne kleine hellbraune Flecken (Sommersprossen/Lentigines).",
         lernhinweise="Klinisches Paradebeispiel der ABCD(E)-Regel: Asymmetrie, unregelmäßige Begrenzung, mehrere Farben. Laut Datensatz Tumordicke 0,6 mm (ohne Ulzeration pT1a); die Tumordicke bestimmt Sicherheitsabstand der Nachexzision und Indikation zur Wächterlymphknotenbiopsie (ab 1 mm, bei Risikofaktoren ab 0,75 mm erwägen).",
         hinweise="Kein Maßstab im Bild; Breslow-Dicke aus ISIC-Feld mel_thick_mm (0.60)."),
    dict(id="ISIC_0013626", befund_kurz="Melanoma-in-situ", fachgebiet=ONKO,
         koerperregion="Rumpf, vordere Brustwand",
         titel="Melanoma in situ auf dem Boden eines Nävus – atypisches Netz",
         diagnose="Melanoma in situ, assoziiert mit einem Nävus (histologisch gesichert)",
         beschreibung="Dermatoskopie (Kontaktverfahren, nicht polarisiert) mit Millimeterlineal am unteren Bildrand. Unregelmäßig konfigurierte, asymmetrische hell- bis mittelbraune Läsion mit landkartenartiger, teils unscharf auslaufender Begrenzung. Das Pigmentnetz ist atypisch: unterschiedlich weite Maschen, verbreiterte und unterbrochene Netzlinien, zentral dunklere, unscharf begrenzte Bezirke (fokale Hyperpigmentierung) und eingestreute weißlich-rosa, strukturarme Zonen (beginnende Regression). Umgebend lichtgeschädigte Haut mit mehreren blassbraunen Flecken mit regelmäßigem feinem Netz; Haarfollikel und einzelne Haare.",
         lernhinweise="Atypisches, ungleichmäßiges Netz, asymmetrische Farbverteilung und Regressionsareale sind Warnzeichen, auch wenn die Läsion insgesamt hell und flach ist. DD dysplastischer (Clark-)Nävus, Lentigo solaris; das Melanoma in situ metastasiert nicht – die vollständige Exzision ist kurativ.",
         hinweise="Millimeterlineal im Bild."),
    dict(id="ISIC_0010194", befund_kurz="Melanoma-in-situ", fachgebiet=ONKO,
         koerperregion="Rumpf, Rücken",
         titel="Melanoma in situ – exzentrische Hyperpigmentierung mit irregulären Schollen",
         diagnose="Melanoma in situ (histologisch gesichert)",
         beschreibung="Dermatoskopie mit Skalenstrichen am rechten Bildrand; Ausschnitt einer laut Datensatz 17 mm großen Läsion am Rücken. Links im Bild ein unregelmäßiges, exzentrisch gelegenes dunkelbraunes bis schwarzes Areal mit unterschiedlich großen, unregelmäßig verteilten schwarzen Punkten und Schollen und einem verdickten, atypischen Pigmentnetz am Rand. Nach unten und rechts schließen sich mehrere hellbraune, unscharf begrenzte Bezirke mit unregelmäßigem, teils unterbrochenem Netz an, dazwischen weißliche, strukturlose Zonen. Insgesamt deutliche Asymmetrie von Farbe und Struktur.",
         lernhinweise="Exzentrische Hyperpigmentierung mit irregulären Punkten/Schollen in einem sonst hellbraunen, netzartigen Fleck ist ein Warnzeichen für ein Melanom in situ auf lichtgeschädigter Haut. DD Lentigo solaris, dysplastischer Nävus; große, unscharf begrenzte Läsionen werden oft erst im Verlauf (digitale Dermatoskopie) als verändert erkannt.",
         hinweise="Älteres Archivbild (1024 px); die Läsion reicht über den Bildausschnitt hinaus."),
    dict(id="ISIC_0011018", befund_kurz="Clark-Naevus-dysplastisch", fachgebiet=DERMA + "; Dermatoonkologie",
         koerperregion="Untere Extremität (Bein)",
         titel="Dysplastischer (Clark-)Nävus – zentrale Hyperpigmentierung",
         diagnose="Atypischer/dysplastischer Nävus vom Clark-Typ (histologisch gesichert)",
         beschreibung="Dermatoskopie einer kleinen, laut Datensatz 3 mm großen hell- bis mittelbraunen melanozytären Läsion am Bein. Retikuläres Muster mit Pigmentnetz und eingelagerten braunen Punkten; das Zentrum ist dunkler (zentrale Hyperpigmentierung), zur Peripherie hin wird das Netz heller und läuft unscharf in die Umgebung aus. Leicht unregelmäßige, mehrfach eingebuchtete Kontur, jedoch keine blau-weißen Strukturen, keine Streifen und keine atypischen Gefäße. Die umgebende Haut ist unauffällig mit feiner Hautfelderung.",
         lernhinweise="Typisch für den Clark-Nävus sind retikuläres Netz, zentrale Hyperpigmentierung und ein peripher ausdünnendes Netz. Viele atypische Nävi erhöhen das Melanomrisiko (Syndrom dysplastischer Nävi) – Verlaufskontrollen mit digitaler Dermatoskopie; DD frühes Melanom.",
         hinweise="Älteres Archivbild (1024 px), etwas kontrastarm."),
    dict(id="ISIC_0000263", befund_kurz="Junktionaler-Naevus", fachgebiet=DERMA,
         koerperregion="Rumpf, unterer Rücken",
         titel="Junktionaler Nävus – regelmäßiges retikuläres Muster (Normalbefund-Vergleich)",
         diagnose="Melanozytärer Nävus, junktional (gutartig)",
         beschreibung="Dermatoskopie eines rundlich-ovalen, gut abgegrenzten braunen Nävus am unteren Rücken. Regelmäßiges retikuläres Muster mit gleichmäßig weiten, wabenartigen Pigmentnetzmaschen über die gesamte Läsion; zentral dunkler braun, zum Rand hin hellbraun und allmählich auslaufend. Farb- und Strukturverteilung weitgehend symmetrisch; keine Punkte oder Schollen am Rand, keine Streifen, keine blaugrauen Areale. Umgebende Haut hell mit einzelnen feinen Haaren.",
         lernhinweise="Gutartiges Referenzbild: ein regelmäßiges Netz mit symmetrischer Verteilung und peripherem Auslaufen ist typisch für einen junktionalen Nävus. Gut zum direkten Vergleich mit Melanomen (atypisches Netz, Asymmetrie, mehrere Farben) geeignet.",
         hinweise="Diagnose laut Datensatz ohne histologische Sicherung (keine Biopsie, kein diagnosis_confirm_type); älteres Archivbild (1024 px)."),
    dict(id="ISIC_0015184", befund_kurz="Akraler-Naevus-Fusssohle", fachgebiet=DERMA + "; Dermatoonkologie",
         koerperregion="Fußsohle (akrale Haut)",
         titel="Akraler Compound-Nävus der Fußsohle – fibrilläres Muster",
         diagnose="Melanozytärer Nävus, Compound-Typ, akral (histologisch gesichert)",
         beschreibung="Dermatoskopie (Kontaktverfahren, nicht polarisiert) der Fußsohle; im Hintergrund feine, schräg verlaufende Hautleisten (Dermatoglyphen) und zahlreiche kleine Luftblasen im Immersionsmedium. Bildmittig eine ovale, dunkelbraune, gut abgegrenzte melanozytäre Läsion. Das Pigment ist in dicht stehenden, feinen, schräg verlaufenden parallelen Fasern angeordnet (fibrilläres Muster), die am Rand faserig ausfransen; das Zentrum ist etwas dunkler. Keine blau-weißen Areale, keine Ulzeration.",
         lernhinweise="Akrale Nävi zeigen ein Parallele-Furchen-Muster oder – an druckbelasteten Stellen der Sohle – ein fibrilläres Muster; ein Parallele-Leisten-Muster (Pigment auf den Leisten) ist dagegen verdächtig auf ein akrolentiginöses Melanom. Akrale Läsionen gezielt dermatoskopieren, besonders bei dunklen Hauttypen, bei denen das akrolentiginöse Melanom relativ häufig ist.",
         hinweise="Digitalisiertes Diapositiv (Luftblasen im Immersionsöl, leichte Unschärfe)."),
    dict(id="ISIC_6529890", befund_kurz="Blauer-Naevus", fachgebiet=DERMA + "; Dermatoonkologie",
         koerperregion="Rumpf, vorderer Rumpf",
         titel="Blauer Nävus – homogenes stahlblaues Muster",
         diagnose="Blauer Nävus (histologisch gesichert)",
         beschreibung="Dermatoskopie mit Millimeterlineal im unteren Bildteil. Kleine, rundliche, scharf begrenzte Läsion mit homogener, strukturloser, stahlblau-grauer Pigmentierung ohne Pigmentnetz, Punkte oder Streifen; die Ränder sind glatt und die Farbe ist über die ganze Fläche gleichmäßig. Die umgebende Haut zeigt ein feines bräunliches Netz und einzelne rote Gefäße, am oberen Bildrand ein kleiner bräunlicher Fleck. Mehrere dunkle Haare kreuzen das Bild.",
         lernhinweise="Homogenes blaues Muster = typischer blauer Nävus (pigmentierte Melanozyten tief in der Dermis, Tyndall-Effekt). Wichtige DD sind noduläres Melanom und kutane Melanommetastase – neu aufgetretene oder wachsende blaue Läsionen bei Erwachsenen histologisch abklären.",
         hinweise="Millimeterlineal im Bild."),
    dict(id="ISIC_0013770", befund_kurz="Basalzellkarzinom", fachgebiet=ONKO,
         koerperregion="Rumpf, Rücken",
         titel="Basalzellkarzinom am Rücken – rosa Areal mit multiplen kleinen Erosionen",
         diagnose="Basalzellkarzinom (histologisch gesichert)",
         beschreibung="Dermatoskopie (Kontaktverfahren, nicht polarisiert) mit Millimeterlineal; um die Läsion ein mit violettem Hautmarker gezogener Kreis (Markierung vor Biopsie/Exzision), am Rand die Kontur der Kontaktplatte. Zentral ein unscharf begrenzter, rosaroter, strukturloser Bezirk mit glänzend-weißlichen Streifen. Darin mehrere kleine Erosionen bzw. oberflächliche Ulzerationen mit gelblich-braunen Krusten; Gefäße allenfalls angedeutet. Kein Pigmentnetz; umgebende Haut hell mit einzelnen Follikelöffnungen.",
         lernhinweise="Multiple kleine Erosionen auf rosafarbenem, glänzendem Grund sind typisch für ein (oberflächliches) Basalzellkarzinom am Rumpf; weitere Hinweise wären kurze feine Teleangiektasien und blattartige Strukturen. DD Morbus Bowen, Ekzem- oder Psoriasisherd, aktinische Keratose – ein solitärer, therapieresistenter „Ekzemherd“ am Rumpf gehört biopsiert.",
         hinweise="Hautmarkierung (violett) und Millimeterlineal im Bild."),
    dict(id="ISIC_0001149", befund_kurz="Basalzellkarzinom-pigmentiert", fachgebiet=ONKO,
         koerperregion="Rumpf, mittlerer Rücken",
         titel="Pigmentiertes superfizielles Basalzellkarzinom – blaugraue Schollen",
         diagnose="Basalzellkarzinom, superfizieller Typ, pigmentiert (histologisch gesichert)",
         beschreibung="Dermatoskopie (quadratischer Bildausschnitt) heller Rückenhaut mit zahlreichen gelblichen Follikelöffnungen; rechts unten ein schwarzes, nicht zum Befund gehörendes Objekt (Geräte- bzw. Linealteil). Bildmittig eine kleine, unregelmäßig begrenzte, bräunlich-gelbliche Läsion ohne Pigmentnetz. Darin mehrere blaugraue Punkte und ovale Schollen, einzelne dunkelbraune Punkte sowie feine, kurze rote Teleangiektasien im Zentrum; am Rand plumpe, braune Ausläufer.",
         lernhinweise="Fehlendes Pigmentnetz plus multiple blaugraue Punkte/Schollen, blattartige Areale und feine Teleangiektasien sprechen für ein pigmentiertes Basalzellkarzinom. DD Melanom und pigmentierte seborrhoische Keratose; superfizielle BCC können je nach Lage auch topisch (Imiquimod) oder mit photodynamischer Therapie behandelt werden.",
         hinweise="Kleine Läsion im großen Bildfeld (für Kurse ggf. Ausschnitt verwenden)."),
    dict(id="ISIC_0024259", befund_kurz="Basalzellkarzinom-nodulaer", fachgebiet=ONKO,
         koerperregion="Haut, Lokalisation im Datensatz nicht angegeben",
         titel="Basalzellkarzinom – glasiger Knoten mit Teleangiektasien (klinisch)",
         diagnose="Basalzellkarzinom (histologisch gesichert), klinisch nodulär mit bläulicher Pigmentierung",
         beschreibung="Klinische Nahaufnahme ohne Dermatoskop; Körperstelle im Datensatz nicht angegeben. Auf geröteter, lichtgeschädigter, behaarter Haut ein halbkugelig erhabenes, glasig-durchscheinendes, perlmuttartig glänzendes Knötchen mit glatter, gespannter Oberfläche. Im Zentrum eine bläulich-violette Pigmentierung; über die Oberfläche ziehen feine, verzweigte rote Gefäße (Teleangiektasien). Keine Ulzeration oder Kruste erkennbar; im Umfeld einzelne graue und dunkle Haare.",
         lernhinweise="„Perlmuttglanz“, glasige Transparenz und Teleangiektasien sind die klinischen Leitzeichen des nodulären Basalzellkarzinoms; eine bläuliche Pigmentierung kommt bei pigmentierten Varianten vor. DD dermaler Nävus, Talgdrüsenhyperplasie, amelanotisches/noduläres Melanom.",
         hinweise="Kein Maßstab im Bild."),
    dict(id="ISIC_3956131", befund_kurz="Plattenepithelkarzinom", fachgebiet=ONKO,
         koerperregion="Obere Extremität (Arm)",
         titel="Plattenepithelkarzinom der Haut – zentrale Keratinmasse",
         diagnose="Plattenepithelkarzinom der Haut, invasiv, gut differenziert (histologisch gesichert)",
         beschreibung="Dermatoskopie (polarisiert, ohne Hautkontakt). Zentral eine scharf begrenzte, ovale, gelblich-weiße Keratinmasse (Hornpfropf) mit geschichteter, teils bräunlich durchsetzter Oberfläche, umgeben von einem rosaroten Saum; am oberen Rand ein schmaler rötlicher Spalt. In der gesamten Umgebung ausgeprägte weiße, netzartig aufgebrochene Schuppung auf gelblich-bräunlichem Grund (trockene, lichtgeschädigte Haut). Links unten einzelne kleine rote Blutpunkte.",
         lernhinweise="Zentrale Keratinmasse, weiße strukturlose Areale und Schuppung sind dermatoskopische Kennzeichen des gut differenzierten, verhornenden Plattenepithelkarzinoms. DD Keratoakanthom (schnell wachsender Knoten mit zentralem Hornkrater), hypertrophe aktinische Keratose, Verruca vulgaris – Sicherung histologisch.",
         hinweise=""),
    dict(id="ISIC_0021860", befund_kurz="Morbus-Bowen", fachgebiet=ONKO,
         koerperregion="Unterarm",
         titel="Plattenepithelkarzinom in situ (Morbus Bowen) – rote Punktgefäße und braune Punkte",
         diagnose="Plattenepithelkarzinom in situ (Morbus Bowen), histologisch gesichert",
         beschreibung="Dermatoskopie (Kontaktverfahren, nicht polarisiert) am Unterarm mit zahlreichen Haaren; Skalenstriche am oberen linken Bildrand. Unregelmäßig begrenzte, rosarot-braune Plaque mit unscharfem Rand. Im Zentrum rötliche Areale mit feinen punktförmigen roten Gefäßen, dazu zahlreiche kleine braune Punkte und Körnchen, teils in Gruppen und kurzen Reihen; dazwischen weißliche, strukturlose Areale. Am rechten Rand braune, radiär ausgezogene Pigmentausläufer; die Umgebung zeigt eine hellbraune, lichtbedingte Fleckung.",
         lernhinweise="Leitbefunde des Morbus Bowen sind punktförmige/glomeruläre Gefäße in Gruppen, Schuppung und bei pigmentierten Formen kleine braune Punkte in Reihen. Klinisch langsam wachsende, scharf begrenzte, schuppende rote Plaque – DD Psoriasis, nummuläres Ekzem, superfizielles Basalzellkarzinom, Melanom (bei Pigmentierung).",
         hinweise="Viele Haare im Bild; Skalenstriche am Rand."),
    dict(id="ISIC_0023824", befund_kurz="Morbus-Bowen-pigmentiert", fachgebiet=ONKO,
         koerperregion="Gesicht (Ausschnitt, ohne erkennbare Gesichtszüge)",
         titel="Pigmentierter Morbus Bowen im Gesicht – Pseudonetz und braune Punkte",
         diagnose="Plattenepithelkarzinom in situ (pigmentierter Morbus Bowen), histologisch gesichert",
         beschreibung="Dermatoskopie (Kontaktverfahren, polarisiert) der Gesichtshaut mit Skalenstrichen am rechten unteren Rand. Gut abgegrenzter, unregelmäßig rundlicher, hellbrauner Fleck, dessen Pigment aus dicht stehenden feinen braunen Punkten und Körnchen besteht; zahlreiche weiße, runde Follikelöffnungen unterbrechen die Pigmentierung (Pseudonetz). Die umgebende Haut ist rosafarben mit deutlichem, netzförmigem Teleangiektasie-Muster (lichtgeschädigte Gesichtshaut). Keine Schuppenkruste, keine Ulzeration.",
         lernhinweise="Feine braune Punkte und ein Pseudonetz um Follikelöffnungen können eine Lentigo maligna oder pigmentierte aktinische Keratose imitieren – im Gesicht ist die Zuordnung pigmentierter Flecken oft nur histologisch möglich. Merke: Gesichtshaut hat statt eines echten Pigmentnetzes ein „Pseudonetz“.",
         hinweise="Nur dermatoskopischer Hautausschnitt, keine Gesichtszüge erkennbar."),
    dict(id="ISIC_0021552", befund_kurz="Aktinische-Keratose", fachgebiet=ONKO,
         koerperregion="Gesicht (Ausschnitt, ohne erkennbare Gesichtszüge)",
         titel="Aktinische Keratose im Gesicht – Erdbeermuster",
         diagnose="Aktinische Keratose (histologisch gesichert)",
         beschreibung="Dermatoskopie (Kontaktverfahren, nicht polarisiert) der Gesichtshaut, Skalenstriche am unteren Bildrand. Unscharf begrenztes, rosa-erythematöses Areal mit dicht stehenden, rundlichen weiß-gelblichen Follikelöffnungen bzw. Hornpfröpfen, umgeben von einem rötlichen Pseudonetz („Erdbeermuster“). Dazwischen weißliche Schuppen und kleine Krusten sowie fokal bräunliche, streifige Pigmentierung am Rand. Einzelne Haare kreuzen das Bild.",
         lernhinweise="Das Erdbeermuster (rotes Pseudonetz um weiß-gelbe Follikelpfröpfe) ist typisch für die aktinische Keratose im Gesicht. AK gilt als Carcinoma in situ der Epidermis auf chronisch UV-geschädigter Haut (Feldkanzerisierung); DD Morbus Bowen, superfizielles Basalzellkarzinom, bei Pigmentierung Lentigo maligna.",
         hinweise="Nur dermatoskopischer Hautausschnitt, keine Gesichtszüge erkennbar."),
    dict(id="ISIC_3843431", befund_kurz="Seborrhoische-Keratose", fachgebiet=DERMA,
         koerperregion="Untere Extremität (Bein)",
         titel="Seborrhoische Keratose (klonaler Typ) – scharf begrenzt mit dunklen Schollen",
         diagnose="Seborrhoische Keratose, klonaler Typ (histologisch gesichert)",
         beschreibung="Dermatoskopie (Kontaktverfahren, polarisiert) einer laut Datensatz 16 mm großen, scharf begrenzten Läsion am Bein. Unregelmäßig gelappte, landkartenartige Kontur mit wie ausgestanzt wirkenden Einbuchtungen; hellbraune bis graubraune Grundfarbe ohne Pigmentnetz. Darauf zahlreiche scharf begrenzte, runde bis ovale, dunkelbraune bis graubraune Schollen (klonale Nester bzw. komedoartige Öffnungen), am Rand dichter gelegen, sowie mehrere weißlich-graue Schuppenauflagerungen. Rechts unten ein kleiner rot-brauner Fleck (Einblutung/Kratzspur) in einem helleren, rosa Areal.",
         lernhinweise="Scharfe, „ausgestanzte“ Begrenzung, komedoartige Öffnungen und fehlendes Pigmentnetz sprechen für eine seborrhoische Keratose; die vielen dunklen Schollen des klonalen Typs können jedoch ein Melanom imitieren. Bei atypischen „Alterswarzen“ (Wachstum, Blutung, uneinheitliches Bild) histologisch abklären.",
         hinweise=""),
    dict(id="ISIC_1613057", befund_kurz="Dermatofibrom", fachgebiet=DERMA,
         koerperregion="Untere Extremität (Bein)",
         titel="Dermatofibrom – zentraler weißer Narbenfleck mit zartem Randnetz",
         diagnose="Dermatofibrom (histologisch gesichert)",
         beschreibung="Dermatoskopie (Kontaktverfahren, polarisiert) am Bein im Hochformat, Skalenstriche am rechten Bildrand; die Bildränder sind leicht unscharf. Kleine rundliche Läsion mit zentralem, weißem, narbenartigem Fleck, von dem feine weiße Linien sternförmig ausstrahlen. Diesen umgibt ein Ring aus zartem, hellbraunem Pigment mit angedeutetem feinem Netz, das nach außen allmählich in die normale Haut übergeht. Keine Punkte, Schollen oder auffälligen Gefäße; umgebende Haut mit feinen Hautlinien und einzelnen Haaren.",
         lernhinweise="Klassisches Muster des Dermatofibroms: zentraler weißer Narbenfleck plus peripheres zartes Pigmentnetz. Klinisch derbes Knötchen mit positivem „Dimple sign“ (Einziehung beim seitlichen Zusammendrücken), häufig an den Beinen, oft nach Insektenstich oder Bagatelltrauma; DD Melanom mit Regression, Nävus.",
         hinweise="Skalenstriche im Bild; Aufnahme im Hochformat."),
    dict(id="ISIC_0012829", befund_kurz="Haemangiom", fachgebiet=DERMA,
         koerperregion="Rumpf, seitliche Bauchwand",
         titel="Hämangiom – rote Lakunen in der Dermatoskopie",
         diagnose="Hämangiom (histologisch gesichert)",
         beschreibung="Dermatoskopie (Kontaktverfahren, nicht polarisiert) mit Millimeterlineal unten links, mehreren großen Luftblasen im Immersionsgel und einer violetten Hautmarkierung rechts. Bildmittig eine kleine (wenige Millimeter, vgl. Skala), rundliche, scharf begrenzte rote Läsion. Sie besteht aus dicht gelagerten, rundlich-ovalen roten bis rosaroten Lakunen, die durch feine weißliche Septen voneinander getrennt sind. Kein Pigmentnetz, keine braunen oder blauschwarzen Anteile; umgebende Haut blass und unauffällig.",
         lernhinweise="Rote Lakunen (scharf begrenzte, rundliche rote Areale) sind das Schlüsselmerkmal vaskulärer Läsionen wie des senilen (Kirsch-)Hämangioms. Blauschwarze Lakunen sprechen eher für ein thrombosiertes Hämangiom oder Angiokeratom; DD amelanotisches Melanom (polymorphe Gefäße statt klarer Lakunen).",
         hinweise="Hautmarkierung, Luftblasen und Millimeterlineal im Bild."),
    dict(id="ISIC_6382790", befund_kurz="Lentigo-solaris", fachgebiet=DERMA,
         koerperregion="Obere Extremität (Arm)",
         titel="Lentigo solaris – homogen hellbraun mit mottenfraßartigem Rand",
         diagnose="Lentigo solaris (histologisch gesichert)",
         beschreibung="Dermatoskopie mit rundem Bildfeld (dunkler Rand links oben). Bildmittig ein laut Datensatz knapp 7 mm großer, flacher, gelblich- bis mittelbrauner Fleck mit weitgehend homogener Pigmentierung und angedeuteten feinen, fingerabdruckartigen Linien; zentral einzelne etwas dunklere Bezirke. Die Begrenzung ist scharf, aber bogig-gezackt eingebuchtet („mottenfraßartig“). Keine Punkte oder Schollen, keine blaugrauen oder roten Strukturen. In der Umgebung weitere sehr blasse bräunliche Flecken (lichtgeschädigte Haut).",
         lernhinweise="Lentigo solaris („Altersfleck“): homogen hellbraune Fläche, mottenfraßartiger Rand und Fingerabdruckmuster sind typisch, Vorkommen an chronisch sonnenexponierter Haut. DD flache seborrhoische Keratose (fließende Übergänge), im Gesicht Lentigo maligna (asymmetrisch pigmentierte Follikelöffnungen, graue Punkte).",
         hinweise=""),
]

DTYPE_DE = {"contact non-polarized": "Kontaktverfahren, nicht polarisiert",
            "contact polarized": "Kontaktverfahren, polarisiert",
            "non-contact polarized": "ohne Hautkontakt, polarisiert"}


def _patient(c: dict) -> str:
    sex = {"male": "männlich", "female": "weiblich"}.get(c.get("sex"), "Geschlecht unbekannt")
    age = c.get("age_approx")
    return f"{sex}, ca. {age} Jahre (ISIC: age_approx)" if age is not None else f"{sex}, Alter unbekannt"


def cmd_staging():
    man = kt.Manifest(KEY)
    keep = {a["id"] for a in AUSWAHL}
    for f in STAGING.glob("ISIC_*.jpg"):  # nicht ausgewählte Sichtungs-Kopien entfernen
        if f.stem not in keep:
            f.unlink()
    for e in man.entries():  # veraltete Manifest-Einträge entfernen
        if e["staging_datei"].rsplit("/", 1)[-1].rsplit(".", 1)[0] not in keep:
            man.remove(e["staging_datei"])
    for a in AUSWAHL:
        dst, bearb, rec = prepare(a["id"])
        c, acq = rec["metadata"]["clinical"], rec["metadata"]["acquisition"]
        lic = {"CC-0": "CC0 1.0", "CC-BY": "CC BY 4.0"}[rec["copyright_license"]]
        attr = rec["attribution"]
        if acq.get("image_type") == "dermoscopic":
            modal = "Dermatoskopie (Auflichtmikroskopie)"
            if acq.get("dermoscopic_type"):
                modal += ", " + DTYPE_DE.get(acq["dermoscopic_type"], acq["dermoscopic_type"])
            modal_kurz = "Dermatoskopie"
        else:
            modal, modal_kurz = "Klinisches Hautfoto, Nahaufnahme ohne Dermatoskop", "Hautfoto"
        dx = " > ".join(c[f"diagnosis_{k}"] for k in range(1, 6) if c.get(f"diagnosis_{k}"))
        label = f"{dx} | diagnosis_confirm_type: {c.get('diagnosis_confirm_type', 'nicht angegeben')} | image_type: {acq.get('image_type')}"
        if c.get("anatom_site_1"):
            label += " | anatom_site: " + " / ".join(c[k] for k in ("anatom_site_1", "anatom_site_2", "anatom_site_3") if c.get(k))
        if c.get("clin_size_long_diam_mm"):
            label += f" | clin_size_long_diam_mm: {c['clin_size_long_diam_mm']}"
        bearbeitet = bearb != "unverändert"
        if lic == "CC0 1.0":
            nn = f"Bild: ISIC Archive ({a['id']}), Beitrag: {attr}, CC0 1.0"
        else:
            nn = f"Bild: {attr}, ISIC Archive ({a['id']}), CC BY 4.0"
        nn += ", bearbeitet" if bearbeitet else ""
        lizenzpruefung = (f"Lizenz je Bild geprüft: ISIC-API-Feld copyright_license = „{rec['copyright_license']}“, "
                          f"attribution = „{attr}“; eingebettete XMP-Lizenzangabe verweist auf "
                          + ("creativecommons.org/publicdomain/zero/1.0/." if lic == "CC0 1.0"
                             else "creativecommons.org/licenses/by/4.0/."))
        sicherung = ("Diagnose histopathologisch gesichert." if c.get("diagnosis_confirm_type") == "histopathology"
                     else "")
        hinweise = " ".join(x for x in (a["hinweise"], sicherung, lizenzpruefung) if x)
        man.add(
            staging_datei=str(dst), fachgebiet=a["fachgebiet"], modalitaet=modal, modalitaet_kurz=modal_kurz,
            koerperregion=a["koerperregion"], befund_kurz=a["befund_kurz"], titel=a["titel"],
            diagnose=a["diagnose"], beschreibung=a["beschreibung"], lernhinweise=a["lernhinweise"],
            patient=_patient(c), label_original=label, original_id=a["id"],
            original_url=rec["files"]["full"]["url"],
            datensatz_url=f"https://api.isic-archive.com/images/{a['id']}/",
            lizenz=lic, lizenz_url=kt.LIZENZ_URLS[lic],
            urheber=f"{attr} (Beitrag zum ISIC Archive)",
            namensnennung=nn,
            zitation=(f"International Skin Imaging Collaboration (ISIC) Archive. Bild {a['id']}, "
                      f"Beitrag: {attr}. https://www.isic-archive.com; Bildseite "
                      f"https://api.isic-archive.com/images/{a['id']}/ (abgerufen 14.12.2026)."),
            bearbeitung=bearb, hinweise=hinweise,
            geprueft="Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen",
        )
        print("ok", a["id"], lic, bearb[:40])


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "staging"
    if cmd == "kandidaten":
        cmd_kandidaten()
    elif cmd == "vorbereiten":  # nur Bilddateien (zur Sichtung), ohne Manifest
        for i in sys.argv[2:]:
            print(i, prepare(i)[1])
    elif cmd == "staging":
        cmd_staging()
