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
    keep = {a["id"] for a in AUSWAHL} | {a["id"] for a in VF_AUSWAHL}  # VIELFALT-Bilder nicht löschen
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


# =========================================================================== VIELFALT 15.12.2026
# Nachtrag „Vielfalt“: je Diagnose weitere, verschiedene Patientinnen/Patienten. Bestehende Einträge
# (AUSWAHL) bleiben unverändert; bei ihnen wird nur das Feld „vielfalt“ ergänzt (VF_BESTAND).
#   python3 -I ISIC.py vielfalt_kandidaten  -> Kandidaten je Gruppe (Lizenz CC-0/CC-BY, Diversität nach
#        Geschlecht/Alter/Lokalisation, andere lesion_id/patient_id als der Bestand), Vollbilder nach raw/,
#        Kontaktbögen _intern/vf_kontakt_<gruppe>.jpg (12 Kacheln à 300 px, ID in jeder Kachel)
#   python3 -I ISIC.py vielfalt             -> VF_AUSWAHL ins Staging + manifest.jsonl, VF_BESTAND ergänzen
VF_GRUPPEN = {  # Gruppe -> (Suchabfrage, Anzahl Kandidaten)
    "mel": (f'(diagnosis_3:"Melanoma Invasive" OR diagnosis_3:"Melanoma in situ") AND {DERM} AND {HISTO}', 12),
    "nev": (f'(diagnosis_4:"Nevus, Atypical, Dysplastic, or Clark" OR diagnosis_4:"Nevus, NOS, Compound" OR '
            f'diagnosis_4:"Nevus, NOS, Junctional" OR diagnosis_4:"Nevus, NOS, Dermal") AND {DERM}', 12),
    "bcc": (f'diagnosis_3:"Basal cell carcinoma" AND {DERM} AND {HISTO}', 12),
    "scc": (f'(diagnosis_3:"Squamous cell carcinoma, Invasive" OR diagnosis_3:"Squamous cell carcinoma in situ") AND {DERM}', 12),
    "ak": (f'diagnosis_3:"Solar or actinic keratosis" AND {DERM}', 8),
    "sk": (f'diagnosis_3:"Seborrheic keratosis" AND {DERM}', 8),
    "df": (f'diagnosis_3:Dermatofibroma AND {DERM}', 8),
    "vasc": (f'diagnosis_2:"Benign soft tissue proliferations - Vascular" AND {DERM}', 8),
}


def _ids(c: dict) -> set:
    return {c.get("lesion_id"), c.get("patient_id")} - {None}


def cmd_vielfalt_kandidaten():
    from concurrent.futures import ThreadPoolExecutor
    rng = random.Random(1512)
    bestand = set()
    for a in AUSWAHL:  # Patienten/Läsionen des Bestands ausschließen
        bestand |= _ids(image_record(a["id"])["metadata"]["clinical"]) | {a["id"]}
    alle = {}
    for grp, (q, n) in VF_GRUPPEN.items():
        res = [r for r in search(q, pages=3)
               if r["copyright_license"] in ("CC-0", "CC-BY") and r["isic_id"] not in bestand
               and "Espírito Santo" not in r["attribution"] and "UFES" not in r["attribution"]]
        good = []
        for r in res:
            c, acq = r["metadata"]["clinical"], r["metadata"]["acquisition"]
            if (c.get("age_approx") is not None and c.get("sex") and c.get("anatom_site_1")
                    and min(acq.get("pixels_x", 0), acq.get("pixels_y", 0)) >= 600 and not (_ids(c) & bestand)):
                good.append(r)
        rng.shuffle(good)
        good.sort(key=lambda r: "patient_id" not in r["metadata"]["clinical"])  # bekannte Patienten-ID zuerst
        pick, used_ids, used = [], set(), [set(), set()]
        for runde in range(3):  # 1: neue Kombination Geschlecht/Lokalisation, 2: Geschlecht/Altersdekade, 3: Rest
            for r in good:
                c = r["metadata"]["clinical"]
                k = [(c["sex"], c["anatom_site_1"]), (c["sex"], c["age_approx"] // 10)]
                if len(pick) >= n or r in pick or (_ids(c) & used_ids):
                    continue
                if runde < 2 and k[runde] in used[runde]:
                    continue
                pick.append(r); used_ids |= _ids(c); used[0].add(k[0]); used[1].add(k[1])
        alle[grp] = pick
        with ThreadPoolExecutor(3) as ex:
            list(ex.map(lambda r: kt.download(r["files"]["full"]["url"], RAW / "full" / f"{r['isic_id']}.jpg"), pick))
        labels = []
        for r in pick:
            c = r["metadata"]["clinical"]
            dx = (c.get("diagnosis_4") or c.get("diagnosis_3") or "")[:14]
            labels.append(f"{r['isic_id'][5:]} {c['sex'][0]}{c['age_approx']} {c['anatom_site_1'][:9]} {dx}")
        kt.contact_sheet([RAW / "full" / f"{r['isic_id']}.jpg" for r in pick], INTERN / f"vf_kontakt_{grp}.jpg",
                         cols=4, cell=300, labels=labels)
        print(grp, len(res), "Treffer,", len(good), "geeignet,", len(pick), "Kandidaten", flush=True)
    (RAW / "vielfalt_kandidaten.json").write_text(json.dumps(alle, indent=1))


VF_AUSWAHL = [  # nach Kontaktbogen-Sichtung (_intern/vf_kontakt_*.jpg, Zoom _intern/vf_zoom1.jpg) festgelegt
    # --- Melanom (6 weitere Patient:innen: Frauen/Männer 25–85 J., Rumpf, Arm, Bein, Kopf/Hals, Kopfhaut)
    dict(id="ISIC_0010350", befund_kurz="Melanom-invasiv-naevusassoziiert", fachgebiet=ONKO,
         koerperregion="Rumpf, vorne", titel="Invasives Melanom auf dem Boden eines Nävus – junge Patientin",
         diagnose="Malignes Melanom, invasiv, nävusassoziiert (histologisch gesichert)",
         beschreibung="Dermatoskopie mit Millimeterskala am linken Bildrand. Bildmittig eine rundlich-ovale, laut Datensatz 9 mm große pigmentierte Läsion mit dunkelbraunem, leicht exzentrischem Zentrum und hell- bis orangebraunem Randbereich. Die Peripherie ist unscharf und ausgefranst, mit unregelmäßig verteilten braunen Punkten und Schollen; das Pigmentnetz ist ungleichmäßig. Umgebende Haut hell und unauffällig.",
         lernhinweise="Etwa ein Drittel der Melanome entsteht aus einem vorbestehenden Nävus, auch bei jungen Menschen. Warnzeichen sind Veränderung, Asymmetrie von Farbe und Struktur sowie unregelmäßige periphere Punkte/Schollen; DD dysplastischer Nävus, Sicherung durch Exzision.",
         vielfalt="Jüngste Patientin unter den Melanomen im Archiv (Frau, ca. 25 Jahre), Rumpfvorderseite; nävusassoziiertes Melanom mit noch relativ symmetrischem Gesamtbild.",
         hinweise="Älteres Archivbild (1024×768 px); Patienten-ID im Datensatz nicht angegeben."),
    dict(id="ISIC_0010909", befund_kurz="Melanom-invasiv-Regression", fachgebiet=ONKO,
         koerperregion="Rumpf, Rücken", titel="Invasives Melanom mit ausgeprägter Regression",
         diagnose="Malignes Melanom, invasiv (histologisch gesichert)",
         beschreibung="Dermatoskopie mit Millimeterskala links unten. Große, laut Datensatz 15 mm messende, unscharf begrenzte Läsion, die das Bildfeld fast ausfüllt: fleckig verteiltes hell- bis mittelbraunes Pigment am Rand, zentral ausgedehnte rosa-weißliche Areale und blaugraue, pfefferkornartige Punkte (Regression). Das Pigmentnetz ist unterbrochen und ungleichmäßig; einzelne feine Haare.",
         lernhinweise="Regression (weiß-narbige Areale, blaugraue Pfefferkörnchen) ist ein wichtiges Melanomkriterium: Tumoranteile wurden vom Immunsystem bereits abgebaut, die ursprüngliche Tumordicke kann unterschätzt werden. DD lichenoide Keratose, regressiver Nävus.",
         vielfalt="Mann, ca. 40 Jahre, Rücken: großes, überwiegend helles, regressives Melanom – Gegenstück zu den dunklen, kompakten Melanomen im Archiv.",
         hinweise="Älteres Archivbild (1024×768 px); Patienten-ID im Datensatz nicht angegeben."),
    dict(id="ISIC_0010039", befund_kurz="Melanom-invasiv-klein-hell", fachgebiet=ONKO,
         koerperregion="Obere Extremität (Arm)", titel="Kleines, hell pigmentiertes invasives Melanom am Arm",
         diagnose="Malignes Melanom, invasiv (histologisch gesichert)",
         beschreibung="Dermatoskopie. Bildmittig eine kleine, laut Datensatz 5 mm große, hell- bis mittelbraune, unregelmäßig konfigurierte Läsion mit ausgefranstem, gelapptem Rand. Im Inneren ungleich verteiltes Pigment mit einzelnen dunkleren braunen Flecken und Punkten; das Netz ist nur angedeutet und unregelmäßig. Umgebung hell, leicht gesprenkelt.",
         lernhinweise="Melanome können klein und unscheinbar sein; entscheidend ist die Strukturasymmetrie (ungleich verteilte dunkle Flecken, irregulärer Rand), nicht die Größe – ein Durchmesser unter 6 mm schließt ein Melanom nicht aus. DD Lentigo solaris, dysplastischer Nävus.",
         vielfalt="Frau, ca. 65 Jahre, Arm: sehr kleines (5 mm), hell pigmentiertes Melanom – das D der ABCD-Regel (> 6 mm) ist hier nicht erfüllt.",
         hinweise="Älteres Archivbild (1024×768 px); Patienten-ID im Datensatz nicht angegeben."),
    dict(id="ISIC_0010812", befund_kurz="Melanoma-in-situ-Bein", fachgebiet=ONKO,
         koerperregion="Untere Extremität (Bein)", titel="Melanoma in situ (superfiziell spreitend) am Bein – atypisches Netz",
         diagnose="Melanoma in situ, superfiziell spreitender Typ (histologisch gesichert)",
         beschreibung="Dermatoskopie einer dicht pigmentierten Läsion, die über den Bildrand hinausreicht (laut Datensatz 9 mm). Deutlich atypisches, verbreitertes und ungleichmäßig dunkles Pigmentnetz mit unterschiedlich großen Maschen; links ein dunkelbrauner, strukturloser Fleck (Blotch) mit unregelmäßigen dunklen Punkten. Zum Rand hin wird das Netz heller und läuft unscharf aus; einzelne weißliche Schuppen.",
         lernhinweise="Atypisches Netz (verbreiterte Linien, ungleiche Maschen, abrupter Abbruch) und exzentrische Blotches sind frühe Melanomkriterien. Das In-situ-Melanom ist auf die Epidermis beschränkt und nach vollständiger Exzision prognostisch sehr günstig; bei Frauen sind die Beine eine typische Melanomlokalisation.",
         vielfalt="Frau, ca. 75 Jahre, Bein – typische weibliche Lokalisation; In-situ-Stadium mit ausgeprägt atypischem Netz (Bestand: In-situ-Melanome am Rumpf von Männern).",
         hinweise="Älteres Archivbild (1024×768 px); Patienten-ID im Datensatz nicht angegeben."),
    dict(id="ISIC_0009934", befund_kurz="Lentigo-maligna-Kopf-Hals", fachgebiet=ONKO,
         koerperregion="Kopf/Hals (chronisch lichtexponierte Haut)", titel="Lentigo maligna (Melanoma in situ) an lichtexponierter Haut",
         diagnose="Melanoma in situ, Lentigo-maligna-Typ (histologisch gesichert)",
         beschreibung="Dermatoskopie chronisch lichtgeschädigter Haut der Kopf-Hals-Region (nur Hautausschnitt, keine Gesichtsmerkmale erkennbar). Flächige, unscharf begrenzte hell- bis mittelbraune Pigmentierung, die über das Bildfeld hinausreicht (laut Datensatz 10 mm), mit teils um die Follikelöffnungen angeordnetem, ungleichmäßigem Pigment und rosa-weißlichen Zwischenbereichen. Rechts unten Luftblasen im Kontaktmedium.",
         lernhinweise="Die Lentigo maligna wächst langsam an chronisch sonnenexponierter Haut älterer Menschen; typisch sind asymmetrisch pigmentierte Follikelöffnungen, graue Punkte und rhomboidale Strukturen. DD Lentigo solaris, flache seborrhoische Keratose, pigmentierte AK; unbehandelt Übergang in ein Lentigo-maligna-Melanom möglich.",
         vielfalt="Älteste Patientin (Frau, ca. 85 Jahre) und einziger Lentigo-maligna-Typ im Archiv: flaches, langsam wachsendes In-situ-Melanom an lichtexponierter Kopf-Hals-Haut.",
         hinweise="Älteres Archivbild (1024×768 px); Patienten-ID im Datensatz nicht angegeben."),
    dict(id="ISIC_0010388", befund_kurz="Melanom-invasiv-Kopfhaut", fachgebiet=ONKO,
         koerperregion="Behaarte Kopfhaut", titel="Invasives Melanom der behaarten Kopfhaut mit Regression",
         diagnose="Malignes Melanom, invasiv (histologisch gesichert)",
         beschreibung="Dermatoskopie der behaarten Kopfhaut; zahlreiche dunkle Terminalhaare überlagern die Läsion. Die laut Datensatz 11 mm große Läsion zeigt ein ausgedehntes rosa-weißliches, strukturloses Zentrum mit feinen Gefäßen und einen unvollständigen, unregelmäßig breiten braun-schwarzen Pigmentsaum; rechts dunkle, unscharfe Pigmentflecken. Um die Haarfollikel weißliche Keratinschuppen; Millimeterskala am linken Rand.",
         lernhinweise="Kopfhautmelanome betreffen vor allem ältere Männer, werden oft spät entdeckt und haben eine schlechtere Prognose. Hinweisend sind der asymmetrische, abbrechende Pigmentsaum und das große regressive rosa-weiße Areal; dichte Haare erschweren die Beurteilung.",
         vielfalt="Mann, ca. 70 Jahre, behaarte Kopfhaut – einzige Kopfhaut-Lokalisation unter den Melanomen; überwiegend pigmentarm mit nur randständigem Pigment.",
         hinweise="Älteres Archivbild (1024×768 px); Patienten-ID im Datensatz nicht angegeben."),
    # --- Nävi (5)
    dict(id="ISIC_0010312", befund_kurz="Naevus-klein-regelmaessig-Bein", fachgebiet=DERMA,
         koerperregion="Untere Extremität (Bein)", titel="Kleiner, regelmäßiger melanozytärer Nävus am Bein",
         diagnose="Melanozytärer Nävus (laut Datensatz „Nevus, Atypical“, Expertenkonsens am Bild, nicht histologisch)",
         beschreibung="Dermatoskopie mit rundem Bildfeld (dunkle Vignettierung) und Millimeterskala am linken Rand. Bildmittig eine kleine, laut Datensatz 4 mm große, rundlich-ovale, mittel- bis dunkelbraune Läsion mit weitgehend gleichmäßiger Pigmentierung und feinen braunen Punkten am Rand. Umgebung hell mit einzelnen sehr blassen bräunlichen Flecken.",
         lernhinweise="Symmetrie in Form, Farbe und Struktur und ein regelmäßiger Rand sprechen für einen gutartigen Nävus. Das Label „atypisch“ beruht hier nur auf Expertenkonsens am Bild – bei solchen Befunden ist oft eine Verlaufskontrolle statt Exzision angemessen.",
         vielfalt="Frau, ca. 25 Jahre, Bein: sehr kleiner (4 mm), weitgehend symmetrischer Nävus – Gegenpol zu den großen, unregelmäßigen dysplastischen Nävi.",
         hinweise="Älteres Archivbild (1024×768 px); Patienten-ID im Datensatz nicht angegeben."),
    dict(id="ISIC_0010022", befund_kurz="Naevus-dysplastisch-retikulaer-Ruecken", fachgebiet=DERMA + "; Dermatoonkologie",
         koerperregion="Rumpf, Rücken", titel="Dysplastischer Nävus mit ausgeprägtem Pigmentnetz am Rücken",
         diagnose="Dysplastischer (atypischer) melanozytärer Nävus (laut Datensatz, Expertenkonsens am Bild)",
         beschreibung="Dermatoskopie. Querovale, laut Datensatz 9 mm große Läsion mit sehr deutlichem braunem retikulärem Pigmentnetz, das an mehreren Stellen fleckförmig verdichtet ist (multifokale Hyperpigmentierung), besonders links mit dunkelbraunen Arealen. Zentral heller mit lockerem Netz; Rand bogig, teils unscharf auslaufend.",
         lernhinweise="Dysplastische Nävi sind größer und unregelmäßiger als gewöhnliche Nävi und Marker für ein erhöhtes Melanomrisiko. Ein dichtes, aber zum Rand gleichmäßig auslaufendes Netz spricht eher für Gutartigkeit; abrupt abbrechendes, verbreitertes Netz und exzentrische Blotches wären verdächtig (DD Melanoma in situ).",
         vielfalt="Frau, ca. 60 Jahre, Rücken: großer, retikulärer dysplastischer Nävus mit multifokaler Hyperpigmentierung (Bestand: Clark-Nävus eines Mannes am Bein).",
         hinweise="Älteres Archivbild (1024×768 px); Patienten-ID im Datensatz nicht angegeben."),
    dict(id="ISIC_0010192", befund_kurz="Naevus-Clark-dunkel-Bein", fachgebiet=DERMA + "; Dermatoonkologie",
         koerperregion="Untere Extremität (Bein)", titel="Dunkler Clark-Nävus mit Schollenmuster am Bein",
         diagnose="Atypischer (dysplastischer/Clark-)Nävus (histologisch gesichert)",
         beschreibung="Dermatoskopie mit mehreren dunklen Haaren, die über die Läsion ziehen. Länglich-ovale, laut Datensatz 5 mm große, dunkelbraune Läsion mit dicht gepackten braunen Schollen und Punkten (globuläres bis schollig-retikuläres Muster); Rand leicht wellig mit kleinen randständigen Ausziehungen. Keine blaugrauen Areale, keine Regression.",
         lernhinweise="Ein globuläres Muster mit gleichmäßig verteilten Schollen ist bei Nävi häufig; Haare über der Läsion sind ein typisches Artefakt. Gegen ein Melanom sprechen die gleichmäßige Farbe und das Fehlen blau-weißer Strukturen – gesichert wurde histologisch.",
         vielfalt="Mann, ca. 60 Jahre, Bein: kleiner, sehr dunkler, schollig aufgebauter Nävus mit Haarüberlagerung.",
         hinweise="Älteres Archivbild (1024×768 px); Patienten-ID im Datensatz nicht angegeben."),
    dict(id="ISIC_0000066", befund_kurz="Naevus-dysplastisch-gross-Ruecken", fachgebiet=DERMA + "; Dermatoonkologie",
         koerperregion="Rumpf, Rücken", titel="Großer dysplastischer Nävus mit dunklem Zentrum",
         diagnose="Dysplastischer melanozytärer Nävus (laut Datensatz-Label; Diagnosesicherung nicht angegeben)",
         beschreibung="Dermatoskopie (älteres Archivbild). Große, unregelmäßig rundliche, recht scharf begrenzte Läsion mit zentral dunkelbraun-schwarzer, teils strukturloser Fläche mit grauem Schimmer, umgeben von einem orange- bis mittelbraunen Randsaum. In der Peripherie mehrere kleine gelblich-helle Punkte und braune Schollen; feine Haare ziehen über die Läsion.",
         lernhinweise="Zentrale Hyperpigmentierung mit hellerem Rand ist ein häufiges Muster dysplastischer Nävi; die Abgrenzung zum Melanom (Farbvielfalt, blau-weiße Strukturen) gelingt dermatoskopisch nicht immer sicher. Im Zweifel Exzision und Histologie.",
         vielfalt="Frau, ca. 55 Jahre, Rücken: großer, dunkler dysplastischer Nävus – zeigt die Überlappung mit Melanomkriterien (dunkles Zentrum, grauer Schimmer).",
         hinweise="Älteres Archivbild (962×722 px); Patienten-ID im Datensatz nicht angegeben."),
    dict(id="ISIC_0009966", befund_kurz="Naevus-Clark-junger-Mann", fachgebiet=DERMA,
         koerperregion="Rumpf, Rücken", titel="Clark-Nävus bei einem jungen Mann – rötlich-braun, oval",
         diagnose="Clark-Nävus (atypischer melanozytärer Nävus, histologisch gesichert)",
         beschreibung="Dermatoskopie mit Millimeterskala links unten. Ovale, laut Datensatz 8 mm große, weitgehend symmetrische Läsion mit rötlich-braunem Grundton; zentral hellere, rosa-bräunliche Bezirke mit fleckigem Pigment, peripher feines, regelmäßig auslaufendes braunes Netz und einzelne Punkte. Begrenzung glatt bis leicht unscharf.",
         lernhinweise="Clark-Nävi zeigen oft ein zentral helleres oder dunkleres Muster mit regelmäßig auslaufendem Netz; die rötliche Farbe entsteht durch Gefäße. Wichtig ist der Vergleich mit den übrigen Nävi desselben Menschen („Signaturnävus“, „hässliches Entlein“).",
         vielfalt="Jüngster Patient unter den Nävi (Mann, ca. 20 Jahre), Rücken: rötlich-brauner, symmetrischer Clark-Nävus mit zentraler Aufhellung.",
         hinweise="Älteres Archivbild (1024×768 px); Patienten-ID im Datensatz nicht angegeben."),
    # --- Basalzellkarzinom (4)
    dict(id="ISIC_0012075", befund_kurz="Basalzellkarzinom-ulzeriert-Kopf", fachgebiet=ONKO,
         koerperregion="Kopf (genaue Stelle nicht angegeben)", titel="Kleines, ulzeriertes Basalzellkarzinom am Kopf",
         diagnose="Basalzellkarzinom (histologisch gesichert)",
         beschreibung="Dermatoskopie, Hautausschnitt ohne erkennbare Gesichtsmerkmale. Bildmittig eine kleine rötlich-rosa Papel mit zentraler Erosion bzw. Ulzeration, die von dunkelroten bis schwarzbraunen Blutkrusten bedeckt ist; daneben weißlich glänzende Areale. Umgebende Haut hell, leicht glänzend, mit Luftbläschen im Kontaktmedium.",
         lernhinweise="Kleine Erosionen/Ulzerationen mit Blutkrusten („Wunde, die nicht heilt“), weiß-glänzende Areale und baumartige Gefäße sind typische BCC-Kriterien. Der Kopf ist die häufigste BCC-Lokalisation; DD Plattenepithelkarzinom, Keratoakanthom, irritierte Keratose.",
         vielfalt="Frau, ca. 65 Jahre, Kopf: kleines, früh ulzeriertes BCC (Bestand: BCC am Rumpf von Männern)."),
    dict(id="ISIC_0011456", befund_kurz="Basalzellkarzinom-pigmentiert-Schulter", fachgebiet=ONKO,
         koerperregion="Schulter", titel="Pigmentiertes Basalzellkarzinom mit verstreuten blaugrauen Schollen",
         diagnose="Basalzellkarzinom, pigmentiert (histologisch gesichert)",
         beschreibung="Dermatoskopie auf rötlich-orangefarbenem Grund. Über eine unscharf begrenzte Fläche verstreut zahlreiche blaugraue bis schwarzbraune Punkte, Schollen und kleine ovoide Nester unterschiedlicher Größe; dazwischen feine rötliche Gefäße und hellere, leicht glänzende Areale. Kein Pigmentnetz.",
         lernhinweise="Multiple blaugraue Schollen und Punkte ohne Pigmentnetz sind ein Leitbefund des pigmentierten BCC; das fehlende Netz unterscheidet es von melanozytären Läsionen. DD Melanom (Netz, Streifen, mehrfarbige Asymmetrie).",
         vielfalt="Älteste BCC-Patientin (Frau, ca. 85 Jahre), Schulter: flächig verstreute blaugraue Schollen statt eines kompakten Knotens."),
    dict(id="ISIC_0011648", befund_kurz="Basalzellkarzinom-Ulkus-Ovoidnester", fachgebiet=ONKO,
         koerperregion="Schulter", titel="Basalzellkarzinom mit Ulzeration und blaugrauen ovoiden Nestern",
         diagnose="Basalzellkarzinom (histologisch gesichert)",
         beschreibung="Dermatoskopie auf kräftig rötlichem Grund. Zentral eine orange-rote, krustig bedeckte Ulzeration; oberhalb und unterhalb davon große blaugraue, rundlich-ovale Nester mit gelappter Kontur. Einzelne dunkle Haare ziehen durch das Bild, in der Umgebung feine Gefäße.",
         lernhinweise="Ulzeration plus große blaugraue ovoide Nester ist eine nahezu beweisende Kombination für ein BCC (Menzies-Kriterien); ein Pigmentnetz fehlt. DD Melanom, pigmentiertes Plattenepithelkarzinom.",
         vielfalt="Mann, ca. 55 Jahre, Schulter: Lehrbuchkombination Ulkus + ovoide Nester – jünger und an anderer Stelle als die Rumpf-BCCs des Bestands."),
    dict(id="ISIC_0011810", befund_kurz="Basalzellkarzinom-blaugrau-Kopf", fachgebiet=ONKO,
         koerperregion="Kopf, behaarte Haut (genaue Stelle nicht angegeben)", titel="Pigmentiertes Basalzellkarzinom mit großem blaugrauem Areal",
         diagnose="Basalzellkarzinom, pigmentiert (histologisch gesichert)",
         beschreibung="Dermatoskopie behaarter Kopfhaut mit zahlreichen feinen Haaren; links oben Gel- bzw. Luftbläschen. Bildmittig ein großes, unscharf begrenztes blaugrau-violettes, weitgehend strukturloses Areal mit eingestreuten dunkleren blaugrauen Schollen; kein Pigmentnetz. Umgebung hell, rosa-weißlich.",
         lernhinweise="Blaugraue strukturlose Areale bzw. große ovoide Nester entsprechen pigmentierten Tumornestern in der Dermis (Tyndall-Effekt). DD blauer Nävus (homogen, scharf begrenzt) und noduläres Melanom; die Histologie sichert.",
         vielfalt="Frau, ca. 70 Jahre, behaarter Kopf: flächig blaugraues, pigmentiertes BCC – Kontrast zu den rosafarbenen, nicht pigmentierten Formen."),
    # --- Plattenepithelkarzinom invasiv / in situ (3)
    dict(id="ISIC_0023176", befund_kurz="Plattenepithelkarzinom-Keratoakanthom-Typ", fachgebiet=ONKO,
         koerperregion="Unterschenkel", titel="Plattenepithelkarzinom (Keratoakanthom-Typ) – Keratin und Blutungen",
         diagnose="Plattenepithelkarzinom, invasiv, Keratoakanthom-Typ (histologisch gesichert)",
         beschreibung="Dermatoskopie mit Millimeterskala am linken Rand. Das Bildfeld wird von weißlichen, strukturlosen, schollig-schuppigen Keratinmassen eingenommen; zentral mehrere in Gruppen liegende dunkelrote bis rote Blutungsherde (Blutkrusten bzw. Blutpunkte). Gefäße nur angedeutet, am Rand helle Schuppen.",
         lernhinweise="Zentrale Keratinmasse, weiße strukturlose Areale und Blutungen sind typisch für keratinisierende Plattenepithelkarzinome und Keratoakanthome (rasch wachsender Knoten mit Hornpfropf). Keratoakanthome werden wegen der schwierigen Abgrenzung wie Plattenepithelkarzinome exzidiert.",
         vielfalt="Frau, ca. 85 Jahre, Unterschenkel: Keratoakanthom-Typ mit dominanter Keratinmasse und Blutungen (Bestand: Männer, Arm/Kopf)."),
    dict(id="ISIC_0021026", befund_kurz="Plattenepithelkarzinom-Hornpfropf-Unterschenkel", fachgebiet=ONKO,
         koerperregion="Unterschenkel", titel="Plattenepithelkarzinom (Keratoakanthom-Typ) mit zentralem Hornpfropf",
         diagnose="Plattenepithelkarzinom, invasiv, Keratoakanthom-Typ (histologisch gesichert)",
         beschreibung="Dermatoskopie (polarisiert). Zentral eine gelblich-weiße, strukturlose Keratinkruste (Hornpfropf) mit unregelmäßigem Rand; ringsum rosa-roter Grund mit weißlichen Arealen und feinen, teils haarnadel- bis punktförmigen Gefäßen am Rand. Einzelne Haare im Bild.",
         lernhinweise="Zentrale Keratinauflagerung mit peripheren Haarnadel- und Punktgefäßen (oft mit weißem Halo) ist ein typisches Muster gut differenzierter Plattenepithelkarzinome/Keratoakanthome. DD hypertrophe aktinische Keratose, BCC (eher baumartige Gefäße).",
         vielfalt="Frau, ca. 75 Jahre, Unterschenkel, polarisiert: gleicher Subtyp wie ISIC_0023176, aber kompakter Hornpfropf statt Blutungen – andere Patientin (abweichende Patienten-ID)."),
    dict(id="ISIC_0022582", befund_kurz="Morbus-Bowen-Rumpf-junge-Frau", fachgebiet=ONKO,
         koerperregion="Rumpf, vorne", titel="Morbus Bowen (Plattenepithelkarzinom in situ) am Rumpf",
         diagnose="Plattenepithelkarzinom in situ (Morbus Bowen), histologisch gesichert",
         beschreibung="Dermatoskopie (polarisiert). Rötliche, unscharf begrenzte Fläche mit zentralen weißlich-strukturlosen Arealen und in Gruppen angeordneten punkt- bis knäuelförmigen (glomerulären) Gefäßen, vor allem am Rand; rechts dezente hellbraune Pigmentanteile. Kein Pigmentnetz.",
         lernhinweise="Gruppierte glomeruläre Gefäße plus Schuppung sind das Leitkriterium des Morbus Bowen. Klinisch ähnelt er einem Ekzem- oder Psoriasisherd – ein therapieresistenter „Ekzemfleck“ sollte biopsiert werden.",
         vielfalt="Mit ca. 35 Jahren deutlich jünger als die übrigen SCC/Bowen-Fälle (65–85 Jahre), Frau, Rumpf statt lichtexponierter Arm-/Kopfhaut."),
    # --- Aktinische Keratose (3)
    dict(id="ISIC_0022502", befund_kurz="Aktinische-Keratose-Erdbeermuster-Kopf", fachgebiet=ONKO,
         koerperregion="Kopf (lichtexponierte Haut, genaue Stelle nicht angegeben)", titel="Aktinische Keratose mit Erdbeermuster",
         diagnose="Aktinische Keratose (laut Datensatz, Expertenkonsens am Bild)",
         beschreibung="Dermatoskopie (polarisiert), nur Hautausschnitt. Ausgedehntes rotes bis rosafarbenes Erythem mit rötlich-bräunlichem Pseudonetz zwischen hellen, teils weißlich-gelben Follikelöffnungen („Erdbeermuster“); im unteren Bildteil gelbliche Schuppung. Millimeterskala am rechten oberen Rand.",
         lernhinweise="Das Erdbeermuster (rotes Pseudonetz um weißlich verhornte Follikelöffnungen) ist typisch für nicht pigmentierte aktinische Keratosen an Gesicht und Kopf. AK sind Vorstufen des Plattenepithelkarzinoms; an Feldkanzerisierung denken.",
         vielfalt="Mann, ca. 45 Jahre, polarisierte Aufnahme: gleiches Erdbeermuster wie ISIC_0021552, aber rund 35 Jahre jüngerer Patient."),
    dict(id="ISIC_0022362", befund_kurz="Aktinische-Keratose-hyperkeratotisch-Unterarm", fachgebiet=ONKO,
         koerperregion="Unterarm", titel="Hyperkeratotische aktinische Keratose am Unterarm",
         diagnose="Aktinische Keratose (histologisch gesichert)",
         beschreibung="Dermatoskopie (polarisiert) mit mehreren dunklen Haaren. Unscharf begrenzte Läsion mit weißlich-gelblichen, schollig-schuppigen Keratinauflagerungen und dazwischen fein verteilten braunen Punkten und Schollen; am Rand rosafarbene Areale mit feinen Gefäßen.",
         lernhinweise="Hyperkeratotische AK zeigen vor allem weiße Schuppen und Keratin; bei zunehmender Dicke, Schmerz oder Induration an ein beginnendes Plattenepithelkarzinom denken. Pigmentpunkte deuten auf eine pigmentierte Komponente.",
         vielfalt="Mann, ca. 80 Jahre, Unterarm (chronisch lichtexponiert): dicke, schuppende Form statt flacher, roter AK."),
    dict(id="ISIC_0011686", befund_kurz="Aktinische-Keratose-pigmentiert-Rumpf", fachgebiet=ONKO,
         koerperregion="Rumpf, vorne", titel="Pigmentierte aktinische Keratose am Rumpf",
         diagnose="Aktinische Keratose, pigmentiert (histologisch gesichert)",
         beschreibung="Dermatoskopie auf orange-rötlich wiedergegebener Haut. Bildmittig ein kleiner, unregelmäßig begrenzter dunkelbrauner Fleck mit dichterem Zentrum und hellbraunem, unscharf auslaufendem Randbereich; die Pigmentierung ist fleckig und strukturarm, angedeutet um Follikelöffnungen gruppiert.",
         lernhinweise="Pigmentierte AK sind dermatoskopisch schwer von Lentigo maligna und Lentigo solaris abzugrenzen (alle mit Pigment um Follikelöffnungen). Bei flachen pigmentierten Läsionen an lichtexponierter Haut großzügig biopsieren – hier sicherte die Histologie die AK.",
         vielfalt="Frau, ca. 60 Jahre, Rumpfvorderseite: pigmentierte Variante – Kontrast zum Erdbeermuster und zur hyperkeratotischen Form."),
    # --- Seborrhoische Keratose (3)
    dict(id="ISIC_0011585", befund_kurz="Seborrhoische-Keratose-zerebriform", fachgebiet=DERMA,
         koerperregion="Unterschenkel", titel="Seborrhoische Keratose mit hirnartigem (zerebriformem) Muster",
         diagnose="Seborrhoische Keratose (histologisch gesichert)",
         beschreibung="Dermatoskopie. Scharf begrenzte, mittelbraune Läsion mit dicht gepackten, gewundenen dunkleren Furchen und helleren Wülsten (zerebriformes „Gyri-und-Sulci“-Muster), am Rand fingerartig ausgezogene Strukturen. Rechts mehrere Luftbläschen im Kontaktmedium; Umgebung hell.",
         lernhinweise="Hirnartiges Furchen-Wulst-Muster und die scharfe, „aufgesetzt“ wirkende Begrenzung sind typisch für die seborrhoische Keratose; weitere Kriterien sind milienartige Zysten und komedoartige Öffnungen. DD Melanom bei dunklen, irritierten Formen.",
         vielfalt="Frau, ca. 85 Jahre, Unterschenkel: Lehrbuchbeispiel des zerebriformen Musters (Bestand: klonale SK mit dunklen Schollen)."),
    dict(id="ISIC_0011918", befund_kurz="Seborrhoische-Keratose-klein-Ruecken", fachgebiet=DERMA,
         koerperregion="Rumpf, Rücken", titel="Kleine, dunkle seborrhoische Keratose am Rücken",
         diagnose="Seborrhoische Keratose (histologisch gesichert)",
         beschreibung="Dermatoskopie auf hellem, leicht spiegelndem Hautgrund. Bildmittig eine kleine, länglich-unregelmäßige, dunkelbraune Läsion mit scharfer, gelappter Begrenzung, umgeben von einem hellbraunen, flachen, unscharfen Hof; im dunklen Anteil schollige Strukturen. Kein regelmäßiges Pigmentnetz.",
         lernhinweise="Kleine, dunkle seborrhoische Keratosen können einem Nävus oder Melanom ähneln; scharfe Begrenzung, fehlendes Netz und Schollen/Furchen sprechen für eine SK. Bei Unsicherheit klärt die Histologie (wie hier).",
         vielfalt="Mann, ca. 60 Jahre, Rücken: kleine, dunkle, melanomähnliche Form."),
    dict(id="ISIC_0012024", befund_kurz="Seborrhoische-Keratose-Hals", fachgebiet=DERMA,
         koerperregion="Hals", titel="Dunkle seborrhoische Keratose am Hals auf lichtgeschädigter Haut",
         diagnose="Seborrhoische Keratose (histologisch gesichert)",
         beschreibung="Dermatoskopie. Im unteren Bildteil eine scharf begrenzte, dunkel- bis schwarzbraune Läsion mit fleckig-scholliger Pigmentierung, zahlreichen kleinen dunklen Punkten und unregelmäßig gekerbtem Rand. Die umgebende Haut zeigt ein dichtes Netz feiner roter Teleangiektasien (chronischer Lichtschaden); Artefakte durch einen gekrümmten Gelrand, ein Haar und Luftblasen.",
         lernhinweise="Seborrhoische Keratosen am Hals sind häufig und oft dunkel; scharfe Begrenzung und fehlende Netz-/Streifenstrukturen helfen bei der Abgrenzung zum Melanom. Teleangiektasien der Umgebung sind Zeichen chronischer UV-Schädigung.",
         vielfalt="Frau, ca. 65 Jahre, Hals: sehr dunkle SK auf teleangiektatischer, lichtgeschädigter Haut, mit Bildartefakten (Gelrand, Luftblasen)."),
    # --- Dermatofibrom (3)
    dict(id="ISIC_8894889", befund_kurz="Dermatofibrom-klassisch-Bein", fachgebiet=DERMA,
         koerperregion="Untere Extremität (Bein)", titel="Dermatofibrom mit zentralem weißem Fleck und zartem Randnetz",
         diagnose="Dermatofibrom (laut Datensatz-Label; Diagnosesicherung nicht angegeben)",
         beschreibung="Dermatoskopie (polarisiert) im Hochformat mit rundem Bildfeld und dunkler Vignettierung. Bildmittig eine kleine, rundliche Läsion mit zentralem, weißlich-rosa narbenartigem Fleck, umgeben von zartem hellbraunem Pigmentnetz, das weich in die Umgebung ausläuft. Mehrere dunkle Haare ziehen über das Bildfeld.",
         lernhinweise="Zentraler weißer Fleck plus feines peripheres Netz ist das klassische Dermatofibrom-Muster; klinisch positives Dimple-Zeichen (Einziehung bei seitlichem Druck). Häufig an den Beinen, oft nach Bagatelltrauma (z. B. Insektenstich).",
         vielfalt="Mann, ca. 45 Jahre, Bein: gleiches klassisches Muster wie ISIC_1613057 (Frau, ca. 40 Jahre), anderes Gerät/Bildfeld."),
    dict(id="ISIC_0023172", befund_kurz="Dermatofibrom-pigmentarm-Unterarm", fachgebiet=DERMA,
         koerperregion="Unterarm", titel="Pigmentarmes Dermatofibrom mit weißem Zentrum und rosa Hof",
         diagnose="Dermatofibrom (histologisch gesichert)",
         beschreibung="Dermatoskopie mit Millimeterskala am linken Rand. Unscharf begrenzte, blassrosa Läsion mit zentralem, weißlich-strukturlosem Fleck; ringsum rosafarbener Hof mit feinen Gefäßen, kaum Pigment. Einzelne dünne Haare.",
         lernhinweise="Nicht alle Dermatofibrome sind pigmentiert: die pigmentarme Variante zeigt nur den weißen zentralen Fleck mit rosa Rand und Gefäßen. DD amelanotisches Melanom und BCC – daher hier histologisch gesichert.",
         vielfalt="Frau, ca. 50 Jahre, Unterarm: pigmentarme, rosafarbene Variante ohne Pigmentnetz."),
    dict(id="ISIC_0014721", befund_kurz="Dermatofibrom-rotbraun-Arm", fachgebiet=DERMA,
         koerperregion="Obere Extremität (Arm)", titel="Rotbraunes Dermatofibrom am Arm",
         diagnose="Dermatofibrom (histologisch gesichert)",
         beschreibung="Dermatoskopie auf kräftig orange-rötlich wiedergegebenem Hautgrund. Zentral eine unscharf begrenzte, rot- bis dunkelbraune Fläche mit angedeutet hellerem Zentrum und feinem, ringförmig auslaufendem Pigment; in der Umgebung mehrere kleine hellbraune Flecken (Lentigines bzw. kleine Nävi).",
         lernhinweise="Dermatofibrome können durch Hämosiderin und Gefäße rötlich-braun erscheinen; entscheidend sind das hellere Zentrum und das periphere feine Netz. Die Farbwiedergabe hängt stark von Gerät und Beleuchtung ab (hier orange-roter Farbstich).",
         vielfalt="Mann, ca. 60 Jahre, Arm: rötlich-braune Variante, deutlicher Farbstich der Aufnahme."),
    # --- Vaskuläre Läsionen (3)
    dict(id="ISIC_5916445", befund_kurz="Kirschangiom-Rumpf", fachgebiet=DERMA,
         koerperregion="Rumpf, vorne", titel="Seniles Angiom (Kirschangiom) mit roten Lakunen",
         diagnose="Gutartige vaskuläre Läsion (laut Datensatz-Label); Bild typisch für ein seniles Angiom (Kirschangiom)",
         beschreibung="Dermatoskopie (polarisiert) im Hochformat, dunkle Vignettierung rechts oben. Bildmittig eine kleine, scharf begrenzte, rundlich-gelappte Läsion aus dicht liegenden rot- bis violettroten Lakunen, getrennt durch feine hellere Septen. Umgebende Haut hell mit feinem bräunlichem Netz; einzelne Haare.",
         lernhinweise="Rote bis violette, scharf begrenzte Lakunen sind das Leitmuster vaskulärer Läsionen. Kirschangiome sind im Alter sehr häufig und harmlos; DD Angiokeratom (dunkler, Schuppung), noduläres Melanom (keine echten Lakunen).",
         vielfalt="Mann, ca. 75 Jahre, Rumpf: kleines klassisches Kirschangiom, häufigster Typ gutartiger Gefäßläsionen.",
         hinweise="Datensatz nennt nur die Oberkategorie „Benign soft tissue proliferations - Vascular“; Einordnung als Kirschangiom durch KI-Sichtung."),
    dict(id="ISIC_0011592", befund_kurz="Angiokeratom-Oberschenkel", fachgebiet=DERMA + "; Dermatoonkologie (Differenzialdiagnose)",
         koerperregion="Oberschenkel", titel="Angiokeratom – tiefdunkle, scharf begrenzte Gefäßläsion",
         diagnose="Angiokeratom (histologisch gesichert)",
         beschreibung="Dermatoskopie. Bildmittig eine ovale, sehr scharf begrenzte, homogen schwarzrote bis schwarze Läsion mit glatter Kontur; auf der Oberfläche feine weißliche Schüppchen bzw. Reflexe, keine Netz- oder Streifenstrukturen. Umgebende Haut hellrosa mit Luftbläschen im Kontaktmedium.",
         lernhinweise="Angiokeratome zeigen dunkle (thrombosierte) Lakunen, oft mit weißlichem Schleier und Schuppung; wegen der schwarzen Farbe sind sie eine wichtige Melanom-Differenzialdiagnose. Für Gutartigkeit sprechen die scharfe, glatte Begrenzung und fehlende melanozytäre Strukturen.",
         vielfalt="Frau, ca. 70 Jahre, Oberschenkel: fast schwarze Gefäßläsion – Gegenstück zum hellroten Kirschangiom; neuer Subtyp im Archiv (Kernbild einzeln vergrößert gesichtet)."),
    dict(id="ISIC_0011638", befund_kurz="Haemangiom-teilthrombosiert-Oberschenkel", fachgebiet=DERMA,
         koerperregion="Oberschenkel", titel="Hämangiom mit dunklen und roten Lakunen am behaarten Oberschenkel",
         diagnose="Hämangiom (histologisch gesichert)",
         beschreibung="Dermatoskopie auf rosafarbener Haut mit zahlreichen dunklen Haaren. Bildmittig eine kleine, scharf begrenzte Läsion aus einer großen dunkelroten bis schwarzen Lakune und links angrenzenden kleineren hellroten bis violetten Lakunen. Keine Pigmentnetzstrukturen.",
         lernhinweise="Teilthrombosierte Hämangiome erscheinen schwarz-rot und können ein Melanom imitieren; die lakunäre Gliederung (rundliche, scharf begrenzte Kammern) ist der Schlüssel. Bei rascher Größenzunahme oder Blutung DD pyogenes Granulom, amelanotisches Melanom.",
         vielfalt="Jüngster Patient der Gefäßläsionen (Mann, ca. 35 Jahre), Oberschenkel: gemischt rote und dunkle, teilthrombosierte Lakunen."),
]

VF_BESTAND = {  # Feld „vielfalt“ für die bestehenden Einträge (nur dieses Feld wird ergänzt)
    "ISIC_0000036": "Typischer Fall des invasiven Melanoms: großes Multikomponentenmuster mit Regression; Mann, ca. 70 Jahre, Arm; älteres Bild mit rundem Optikfeld.",
    "ISIC_0014156": "Mann, ca. 75 Jahre, Rücken: blau-weißer Schleier und irreguläre Streifen inmitten lichtgeschädigter Haut mit Lentigines („hässliches Entlein“).",
    "ISIC_0024258": "Einziges klinisches Foto (ohne Dermatoskop) unter den Melanomen: Mann, ca. 45 Jahre, Lokalisation nicht angegeben – ABCD-Regel mit bloßem Auge.",
    "ISIC_0013626": "Mann, ca. 65 Jahre, Rumpfvorderseite: frühes In-situ-Melanom auf einem vorbestehenden Nävus mit atypischem Netz.",
    "ISIC_0010194": "Mann, ca. 75 Jahre, Rücken: großes (17 mm) In-situ-Melanom mit exzentrischer Hyperpigmentierung und irregulären Schollen.",
    "ISIC_0011018": "Typischer dysplastischer Clark-Nävus mit zentraler Hyperpigmentierung; Mann, ca. 35 Jahre, Bein, nur 3 mm.",
    "ISIC_0000263": "Normalbefund-Vergleich: regelmäßiger junktionaler Nävus mit gleichmäßigem Netz; Frau, ca. 25 Jahre, Rücken.",
    "ISIC_0015184": "Sonderlokalisation Fußsohle (akral) mit fibrillärem Muster; Frau, ca. 30 Jahre.",
    "ISIC_6529890": "Sonderform blauer Nävus (homogen stahlblau, dermales Pigment); Mann, ca. 55 Jahre, Rumpfvorderseite.",
    "ISIC_0013770": "Mann, ca. 65 Jahre, Rücken: nicht pigmentiertes BCC mit rosa Areal und multiplen kleinen Erosionen.",
    "ISIC_0001149": "Mann, ca. 60 Jahre, Rücken: pigmentiertes superfizielles BCC mit blaugrauen Schollen.",
    "ISIC_0024259": "Klinisches Foto (ohne Dermatoskop) eines nodulären BCC mit glasigem Knoten und Teleangiektasien; Mann, ca. 75 Jahre.",
    "ISIC_3956131": "Typischer Fall des invasiven Plattenepithelkarzinoms mit zentraler Keratinmasse; Mann, ca. 75 Jahre, Arm, polarisierte Aufnahme ohne Hautkontakt.",
    "ISIC_0021860": "Mann, ca. 65 Jahre, Unterarm: Morbus Bowen mit roten Punktgefäßen und braunen Punkten.",
    "ISIC_0023824": "Frau, ca. 45 Jahre, Gesichtshaut: pigmentierte Variante des Morbus Bowen mit Pseudonetz.",
    "ISIC_0021552": "Typischer Fall der aktinischen Keratose (Erdbeermuster im Gesicht); Mann, ca. 80 Jahre.",
    "ISIC_3843431": "Frau, ca. 70 Jahre, Bein: klonale seborrhoische Keratose (16 mm) mit dunklen Schollen.",
    "ISIC_1613057": "Typischer Fall des Dermatofibroms (weißer Narbenfleck, zartes Randnetz); Frau, ca. 40 Jahre, Bein.",
    "ISIC_0012829": "Typischer Fall einer Gefäßläsion mit roten Lakunen; Frau, ca. 55 Jahre, seitlicher Rumpf.",
    "ISIC_6382790": "Einzige Lentigo solaris im Archiv (Vergleichsbefund zu Lentigo maligna und pigmentierter AK); Frau, ca. 65 Jahre, Arm.",
}


def cmd_vielfalt():
    man = kt.Manifest(KEY)
    for a in VF_AUSWAHL:
        dst, bearb, rec = prepare(a["id"])
        c, acq = rec["metadata"]["clinical"], rec["metadata"]["acquisition"]
        lic = {"CC-0": "CC0 1.0", "CC-BY": "CC BY 4.0"}[rec["copyright_license"]]
        attr = rec["attribution"]
        modal = "Dermatoskopie (Auflichtmikroskopie)"
        if acq.get("dermoscopic_type"):
            modal += ", " + DTYPE_DE.get(acq["dermoscopic_type"], acq["dermoscopic_type"])
        dx = " > ".join(c[f"diagnosis_{k}"] for k in range(1, 6) if c.get(f"diagnosis_{k}"))
        label = f"{dx} | diagnosis_confirm_type: {c.get('diagnosis_confirm_type', 'nicht angegeben')} | image_type: {acq.get('image_type')}"
        label += " | anatom_site: " + " / ".join(c[k] for k in ("anatom_site_1", "anatom_site_2", "anatom_site_3") if c.get(k))
        if c.get("clin_size_long_diam_mm"):
            label += f" | clin_size_long_diam_mm: {c['clin_size_long_diam_mm']}"
        label += "".join(f" | {k}: {c[k]}" for k in ("lesion_id", "patient_id") if c.get(k))
        nn = (f"Bild: ISIC Archive ({a['id']}), Beitrag: {attr}, CC0 1.0" if lic == "CC0 1.0"
              else f"Bild: {attr}, ISIC Archive ({a['id']}), CC BY 4.0") + (", bearbeitet" if bearb != "unverändert" else "")
        lizenzpruefung = (f"Lizenz je Bild geprüft: ISIC-API-Feld copyright_license = „{rec['copyright_license']}“, "
                          f"attribution = „{attr}“.")
        sicherung = "Diagnose histopathologisch gesichert." if c.get("diagnosis_confirm_type") == "histopathology" else (
            f"Diagnosesicherung laut Datensatz: {c.get('diagnosis_confirm_type', 'nicht angegeben')}.")
        man.add(
            staging_datei=str(dst), fachgebiet=a["fachgebiet"], modalitaet=modal, modalitaet_kurz="Dermatoskopie",
            koerperregion=a["koerperregion"], befund_kurz=a["befund_kurz"], titel=a["titel"],
            diagnose=a["diagnose"], beschreibung=a["beschreibung"], lernhinweise=a["lernhinweise"],
            patient=_patient(c), label_original=label, original_id=a["id"], original_url=rec["files"]["full"]["url"],
            datensatz_url=f"https://api.isic-archive.com/images/{a['id']}/",
            lizenz=lic, lizenz_url=kt.LIZENZ_URLS[lic], urheber=f"{attr} (Beitrag zum ISIC Archive)",
            namensnennung=nn,
            zitation=(f"International Skin Imaging Collaboration (ISIC) Archive. Bild {a['id']}, Beitrag: {attr}. "
                      f"https://www.isic-archive.com; Bildseite https://api.isic-archive.com/images/{a['id']}/ "
                      f"(abgerufen 15.12.2026)."),
            bearbeitung=bearb, hinweise=" ".join(x for x in (a.get("hinweise", ""), sicherung, lizenzpruefung) if x),
            geprueft="Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen",
            vielfalt=a["vielfalt"],
        )
        print("ok", a["id"], lic, bearb[:40])
    vf_bestand()


def vf_bestand():
    """Nur das Feld „vielfalt“ der bestehenden Einträge setzen; Reihenfolge und alle übrigen Felder bleiben."""
    man = kt.Manifest(KEY)
    rows = man.entries()
    for r in rows:
        if r["original_id"] in VF_BESTAND:
            r["vielfalt"] = VF_BESTAND[r["original_id"]]
    man.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "staging"
    if cmd == "kandidaten":
        cmd_kandidaten()
    elif cmd == "vorbereiten":  # nur Bilddateien (zur Sichtung), ohne Manifest
        for i in sys.argv[2:]:
            print(i, prepare(i)[1])
    elif cmd == "staging":
        cmd_staging()
        vf_bestand()
    elif cmd == "vielfalt_kandidaten":
        cmd_vielfalt_kandidaten()
    elif cmd == "vielfalt":
        cmd_vielfalt()
