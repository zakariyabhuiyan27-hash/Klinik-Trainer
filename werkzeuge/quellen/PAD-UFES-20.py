"""PAD-UFES-20 – Smartphone-Fotos von Hautläsionen (Pacheco et al., Mendeley Data 2020, CC BY 4.0).

Herkunft der Bilder
-------------------
Einzige Bezugsquelle: der öffentliche ZIP-Endpunkt von Mendeley Data
    https://data.mendeley.com/public-api/zip/zr7vgbcyr2/download/1
(302-Weiterleitung auf eine signierte, Range-fähige S3-URL; ``kt.remote_zip`` folgt der
Weiterleitung bei jeder Anfrage neu). Die Einzeldatei-Links („file_downloaded“) liegen hinter
einer Cloudflare-Bot-Prüfung und werden bewusst NICHT verwendet.

Aufbau des äußeren ZIP:
    images/imgs_part_1.zip, images/imgs_part_2.zip, images/imgs_part_3.zip  (je ~1,2 GB, DEFLATE)
    metadata.csv  (patient_id, lesion_id, age, gender, region, diameter_1/2, diagnostic,
                   itch, grew, hurt, changed, bleed, elevation, img_id, biopsed, fitspatrick …)
Weil die inneren ZIPs im äußeren ZIP komprimiert sind, kann man in ihnen nicht springen:
sie werden einzeln sequentiell nach raw/ gestreamt, die gewünschten PNGs werden gezielt
(nur über den Basisnamen, kein blindes Entpacken) herausgeholt, danach wird das Teil-ZIP gelöscht.

Lizenz: CC BY 4.0, verifiziert über
    https://data.mendeley.com/public-api/datasets/zr7vgbcyr2?version=1  (Feld data_licence)

Aufruf (immer mit -I, da heruntergeladene Daten nicht vertrauenswürdig sind):
    python3 -I PAD-UFES-20.py kandidaten   # Metadaten laden, Kandidaten wählen, PNGs extrahieren,
                                           # Kontaktbögen nach staging/PAD-UFES-20/_intern/
    python3 -I PAD-UFES-20.py vorbereiten 340_714_314 ...   # einzelne Bilder zur Sichtung nach Staging
    python3 -I PAD-UFES-20.py staging      # finale Auswahl (AUSWAHL unten) -> Staging + manifest.jsonl
    python3 -I PAD-UFES-20.py kandidaten_verpixeln / verpixeln   # Nachtrag 15.12.2026: gesichtsnahe
                                           # Läsionen (vor Nutzung verpixeln), siehe Dateiende
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401,E702

import json
import zipfile
import shutil
from pathlib import Path

import pandas as pd
from PIL import Image

KEY = "PAD-UFES-20"
ZIP_URL = "https://data.mendeley.com/public-api/zip/zr7vgbcyr2/download/1"
META_URL = "https://data.mendeley.com/public-api/datasets/zr7vgbcyr2?version=1"
DATASET_URL = "https://doi.org/10.17632/zr7vgbcyr2.1"
PARTS = ["images/imgs_part_1.zip", "images/imgs_part_2.zip", "images/imgs_part_3.zip"]

RAW = kt.raw_dir(KEY)
KAND = RAW / "kandidaten"
STAGING = kt.staging_dir(KEY)
INTERN = STAGING / "_intern"

ZITATION = ("Pacheco AGC, Lima GR, Salomão AS, Krohling B, Biral IP, de Angelo GG, Alves FCR Jr, "
            "Esgario JGM, Simora AC, Castro PBC, Rodrigues FB, Frasson PHL, Krohling RA, Knidel H, "
            "Santos MCS, Espírito Santo RB, Macedo TLSG, Canuto TRP, de Barros LFS. PAD-UFES-20: "
            "A skin lesion dataset composed of patient data and clinical images collected from "
            "smartphones. Data Brief 2020;32:106221. doi:10.1016/j.dib.2020.106221. "
            "Datensatz: Mendeley Data, V1, doi:10.17632/zr7vgbcyr2.1")
URHEBER = ("Pacheco AGC et al., Programa de Assistência Dermatológica e Cirúrgica (PAD), "
           "Universidade Federal do Espírito Santo (UFES), Brasilien")

DX_DE = {
    "BCC": "Basalzellkarzinom",
    "SCC": "Plattenepithelkarzinom der Haut (inkl. M. Bowen)",
    "ACK": "Aktinische Keratose",
    "SEK": "Seborrhoische Keratose",
    "MEL": "Malignes Melanom",
    "NEV": "Melanozytärer Nävus",
}
REGION_DE = {
    "FACE": "Gesicht", "FOREARM": "Unterarm", "CHEST": "Brust", "BACK": "Rücken", "ARM": "Oberarm/Arm",
    "NOSE": "Nase", "HAND": "Hand", "NECK": "Hals", "THIGH": "Oberschenkel", "EAR": "Ohr",
    "ABDOMEN": "Bauch", "LIP": "Lippe", "SCALP": "Kopfhaut", "FOOT": "Fuß",
}


# --------------------------------------------------------------------------- Metadaten
def load_meta() -> pd.DataFrame:
    p = RAW / "metadata.csv"
    if not p.exists():
        z = kt.remote_zip(ZIP_URL)
        p.write_bytes(z.read("metadata.csv"))
    return pd.read_csv(p)


def choose_candidates(df: pd.DataFrame) -> pd.DataFrame:
    """Breite Vorauswahl (je Läsion nur ein Bild), anschließend visuelle Sichtung per Kontaktbogen.

    Bevorzugt histologisch gesicherte Läsionen (biopsed=True) mit vollständigen Patientendaten
    und verteilt die Auswahl über verschiedene Körperregionen.
    """
    df = df.copy()
    df["complete"] = df.gender.notna()
    one = df.sort_values("img_id").drop_duplicates("lesion_id")
    picks = []
    for dx, n_per_region, extra_unbiopsied in [
        ("MEL", 99, False), ("NEV", 4, False), ("SEK", 99, True),
        ("BCC", 2, False), ("SCC", 2, False), ("ACK", 2, False),
    ]:
        s = one[(one.diagnostic == dx) & one.biopsed & one.complete]
        s = s.groupby("region", group_keys=False).apply(lambda g: g.sample(min(len(g), n_per_region), random_state=20))
        # neuere pandas-Versionen lassen die Gruppenspalte weg -> aus den Metadaten zurückholen
        s = s.drop(columns=[c for c in ("region",) if c in s.columns]).merge(df[["img_id", "region"]], on="img_id")
        picks.append(s)
        if extra_unbiopsied:
            picks.append(one[(one.diagnostic == dx) & ~one.biopsed & one.complete])
    return pd.concat(picks)


# --------------------------------------------------------------------------- Extraktion
def extract(img_ids: set[str]) -> dict:
    """Streamt die inneren ZIPs nacheinander nach raw/, holt gezielt die gewünschten PNGs heraus."""
    KAND.mkdir(parents=True, exist_ok=True)
    index_path = RAW / "part_index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    missing = {i for i in img_ids if not (KAND / i).exists()}
    if not missing:
        return index
    outer = kt.remote_zip(ZIP_URL)
    for part in PARTS:
        part_indexed = any(v.startswith(part + "#") for v in index.values())
        if part_indexed and not any(index.get(i, "").startswith(part + "#") for i in missing):
            continue  # Teil schon bekannt und enthält keines der fehlenden Bilder
        local = RAW / Path(part).name
        print("streame", part, "->", local, flush=True)
        with outer.open(part) as src, open(local, "wb") as dst:
            while True:
                b = src.read(16 << 20)
                if not b:
                    break
                dst.write(b)

        with zipfile.ZipFile(local) as inner:
            for zi in inner.infolist():
                base = Path(zi.filename).name
                if not base.lower().endswith(".png"):
                    continue
                index[base] = part + "#" + zi.filename
                if base in missing:
                    (KAND / base).write_bytes(inner.read(zi))  # nur Basisname -> kein Pfad-Traversal
                    missing.discard(base)
        local.unlink()  # ~1,2 GB Rohdatei sofort wieder löschen
        index_path.write_text(json.dumps(index, indent=0))
        print("  extrahiert, noch fehlend:", len(missing), flush=True)
        if not missing:
            break
    return index


def cmd_kandidaten():
    df = load_meta()
    cand = choose_candidates(df)
    cand.to_csv(RAW / "kandidaten.csv", index=False)
    print(cand.diagnostic.value_counts())
    extract(set(cand.img_id))
    INTERN.mkdir(parents=True, exist_ok=True)
    for dx, g in cand.groupby("diagnostic"):
        rows = g.to_dict("records")
        for k in range(0, len(rows), 20):
            chunk = rows[k:k + 20]
            paths = [KAND / r["img_id"] for r in chunk]
            labels = [f"{r['img_id'][4:-4]} {r['region']} {r['gender'] or ''} {r['age']}" for r in chunk]
            kt.contact_sheet(paths, INTERN / f"kontakt_{dx}_{k // 20}.jpg", cols=5, cell=300, labels=labels)


def prepare(img_id: str):
    """PNG aus raw/kandidaten nach Staging bringen. Rückgabe: (Pfad, bearbeitung).

    - längste Seite <= 2048 px, RGB ohne Text-Chunks: byte-identische Kopie ("unverändert")
    - RGBA mit vollständig deckendem Alphakanal und/oder PNG-Text-Chunks (Datei-Zeitstempel):
      verlustfrei als RGB-PNG neu gespeichert (Pixelwerte identisch, Metadaten entfernt)
    - längste Seite > 2048 px: auf 2048 px verkleinert, als JPEG (Qualität 92) gespeichert
    """
    import numpy as np
    src = KAND / img_id
    if not src.exists():
        extract({img_id})
    with Image.open(src) as im:
        im.load()  # Text-Chunks hinter IDAT werden erst beim Laden gelesen
        w, h = im.size
        mode = im.mode
        has_text = any(k.startswith("date:") or k in ("Comment", "Description") for k in im.info)
        if mode == "RGBA":
            alpha = np.asarray(im)[..., 3]
            if alpha.min() < 255:
                raise ValueError(f"{img_id}: Alphakanal nicht vollständig deckend")
        if max(w, h) > 2048:
            dst = STAGING / (Path(img_id).stem + ".jpg")
            im2 = kt.fit_max(im.convert("RGB"), 2048)
            im2.save(dst, format="JPEG", quality=92)
            return dst, (f"proportional verkleinert von {w}×{h} px auf {im2.width}×{im2.height} px "
                         f"(längste Seite 2048 px), von PNG in JPEG (Qualität 92) umgewandelt"
                         + (", PNG-Metadaten (Datei-Zeitstempel) entfernt" if has_text else ""))
        dst = STAGING / img_id
        if mode == "RGB" and not has_text:
            shutil.copyfile(src, dst)
            return dst, "unverändert"
        im.convert("RGB").save(dst, format="PNG", optimize=True)
        teile = []
        if mode == "RGBA":
            teile.append("vollständig deckenden Alphakanal entfernt (RGBA → RGB)")
        if has_text:
            teile.append("PNG-Text-Metadaten (Datei-Zeitstempel) entfernt")
        return dst, "Pixel unverändert; verlustfrei als PNG neu gespeichert: " + ", ".join(teile)


# --------------------------------------------------------------------------- finale Auswahl
# Nach Sichtung der Kontaktbögen und JEDES Einzelbilds (Read-Tool) ausgewählt: je Diagnose 3 Bilder,
# bevorzugt histologisch gesichert (Ausnahme: 650_3858_329, klinische Diagnose), verschiedene
# Körperregionen und Hauttypen (Fitzpatrick I–VI).
# Bewusst NICHT verwendet:
#   - Bilder mit Ohr, Auge, Lippe/Mund, Nase mit Lidwinkel, Bart/Gesichtskontur oder langem Kopfhaar
#     (z. B. 966_1825_546, 710_1330_243, 815_1534_411, 753_1428_451, 464_899_646, 220_338_339,
#     844_1605_308, 377_1580_429, 155_238_413, 862_1643_386, 987_1859_724, 210_316_401,
#     819_1541_727, 343_717_927, 220_1343_489) -> Persönlichkeitsrechte
#   - 471_909_344: großer kongenitaler Nävus einer 13-Jährigen (markantes, potentiell
#     wiedererkennbares Körpermerkmal einer Minderjährigen) -> vorsorglich ersetzt durch 403_804_994
#   - 486_929_274 und 621_1182_456: zu unscharf
FACH_MALIGNE = "Dermatologie; Dermatoonkologie; Allgemeinmedizin (Hautkrebs-Screening)"
FACH_AK = "Dermatologie; Dermatoonkologie (Präkanzerose); Allgemeinmedizin"
FACH_BENIGNE = "Dermatologie; Allgemeinmedizin (Hautkrebs-Screening)"

AUSWAHL = [
    # ------------------------------------------------------------------ Melanom
    dict(
        id="340_714_314", befund_kurz="Melanom-blauschwarz-erhaben", fachgebiet=FACH_MALIGNE,
        titel="Malignes Melanom am Rücken mit blau-schwarzem, erhabenem Anteil",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone, ohne Dermatoskop) einer etwa 14 × 12 mm großen, deutlich "
            "asymmetrischen Pigmentläsion am Rücken; das Foto ist leicht verwackelt. Zentral ein "
            "blau-schwarzer, erhabener Anteil mit rissig-krustiger Oberfläche, umgeben von stahlblau-grauen, "
            "schleierartigen Arealen; peripher gelappte schwarzbraune Anteile und rotbraunes Pigment am "
            "rechten oberen Rand. Die Begrenzung ist unregelmäßig mit Ausläufern und Einkerbungen, links "
            "unten ein kleiner knospenartiger Vorsprung. Die umgebende Haut ist hell mit diskreter Rötung."),
        lernhinweise=(
            "ABCDE-Kriterien fast vollständig erfüllt: Asymmetrie, unregelmäßige Begrenzung, mehrere Farben "
            "(braun, schwarz, blaugrau), Durchmesser > 6 mm und Evolution (laut Anamnese gewachsen, "
            "verändert, juckend). Blau-schwarze, erhabene Anteile sprechen für eine vertikal wachsende, "
            "dickere Tumorkomponente; DD pigmentiertes Basalzellkarzinom, thrombosiertes Angiom, blauer Nävus."),
        hinweise="Foto leicht bewegungsunscharf; Feinstrukturen der Oberfläche daher nur eingeschränkt beurteilbar.",
    ),
    dict(
        id="746_1407_708", befund_kurz="Melanom-mehrfarbig", fachgebiet=FACH_MALIGNE,
        titel="Malignes Melanom am Rücken – mehrfarbig und unregelmäßig begrenzt",
        beschreibung=(
            "Scharfes klinisches Nahfoto (Smartphone) einer großen, ca. 20 × 17 mm messenden, asymmetrischen "
            "Pigmentläsion am Rücken. Zentral eine schwarze bis blauschwarze, flach erhabene Plaque mit "
            "betonten Hautfurchen, peripher dunkel- bis mittelbraune Anteile mit polyzyklischer, gekerbter "
            "Begrenzung. Am oberen Rand ein rosa-hautfarbenes Areal mit Resten bräunlichen Pigments "
            "(Regression oder amelanotischer Anteil). Links daneben eine kleine, separate rosa-hautfarbene "
            "Papel sowie in der Umgebung mehrere kleine hellbraune Flecken (Lentigines) auf lichtgeschädigter Haut."),
        lernhinweise=(
            "Klinisch das Bild eines superfiziell spreitenden Melanoms mit beginnendem erhabenem Anteil "
            "(Subtyp im Datensatz nicht angegeben): Farbvielfalt, Kerbungen und eine helle Regressionszone "
            "sind Warnzeichen. Patientin mit Hautkrebs in der Vorgeschichte – Ganzkörperuntersuchung und "
            "Nachsorge sind bei solchen Risikopatienten zentral."),
        hinweise="",
    ),
    dict(
        id="614_1166_885", befund_kurz="Melanom-flach", fachgebiet=FACH_MALIGNE,
        titel="Flaches malignes Melanom an der Brust (Ugly-Duckling-Zeichen)",
        beschreibung=(
            "Scharfes klinisches Nahfoto (Smartphone) einer flachen (nicht erhabenen), asymmetrischen "
            "Pigmentläsion an der Brust, laut Datensatz 18 × 6 mm. Die Läsion ist zentral dunkelbraun bis "
            "schwarz mit grau-bläulichem Schimmer und zum Rand hin heller braun; die Begrenzung ist "
            "unregelmäßig, gezackt und stellenweise unscharf. Oberhalb und rechts unterhalb liegen zwei kleine, "
            "gleichmäßig hellbraune, regelmäßig begrenzte Flecken (am ehesten gutartige Nävi/Lentigines). "
            "Umgebende Haut hell mit feiner Hautfelderung."),
        lernhinweise=(
            "Gutes Beispiel für das Ugly-Duckling-Zeichen: Die dunkle, unregelmäßige Läsion weicht deutlich "
            "von den benachbarten gleichförmigen Pigmentflecken ab. Auch flache Läsionen ohne Knoten können "
            "Melanome sein; Wachstum und Veränderung (hier anamnestisch angegeben) sind wichtige Hinweise."),
        hinweise="",
    ),
    # ------------------------------------------------------------------ Basalzellkarzinom
    dict(
        id="567_1078_978", befund_kurz="Basalzellkarzinom-ulzeriert", fachgebiet=FACH_MALIGNE,
        titel="Basalzellkarzinom am Bauch – Knoten mit Teleangiektasien und zentraler Ulzeration",
        beschreibung=(
            "Scharfes klinisches Nahfoto (Smartphone) eines ovalen, leicht erhabenen, rötlichen Knotens am "
            "Bauch (ca. 12 × 9 mm). Die Oberfläche glänzt, der Rand ist wallartig aufgeworfen und "
            "perlmuttartig-rosa; über die gesamte Läsion ziehen auffällige, baumartig verzweigte "
            "Teleangiektasien. Zentral eine dunkelrote bis schwarze Kruste über einer Erosion/Ulzeration mit "
            "gelblich-weißlichen Belägen, umgeben von einem livid-rötlichen Saum. Umgebende helle Haut mit "
            "einzelnen Sommersprossen, am oberen Bildrand eine Hautfalte."),
        lernhinweise=(
            "Leitbefunde des nodulären, ulzerierten Basalzellkarzinoms: perlmuttartiger Randwall, baumartig "
            "verzweigte Gefäße und zentrale Ulzeration mit Kruste (Ulcus rodens); die Läsion blutet leicht. "
            "DD amelanotisches Melanom, Plattenepithelkarzinom, Keratoakanthom."),
        hinweise="",
    ),
    dict(
        id="264_405_118", befund_kurz="Basalzellkarzinom-nodulaer", fachgebiet=FACH_MALIGNE,
        titel="Basalzellkarzinom am Hals – perlmuttartig glänzender Knoten",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone) eines halbkugelig erhabenen, hautfarbenen bis zart rosafarbenen "
            "Knotens am Hals (ca. 17 × 15 mm). Die Oberfläche ist glatt und perlmuttartig glänzend, mit "
            "feinen, verzweigten Teleangiektasien; der Rand ist scharf und leicht wallartig. Ein heller "
            "Lichtreflex (Blitz) liegt auf der Kuppe. Die umgebende Haut ist faltig und lichtgeschädigt "
            "(aktinische Elastose) mit feinen Härchen."),
        lernhinweise=(
            "Perlmuttglanz und feine Teleangiektasien auf einem hautfarbenen Knoten an lichtexponierter Haut "
            "sind die Schlüsselzeichen des nodulären Basalzellkarzinoms. DD dermaler Nävus, "
            "Talgdrüsenhyperplasie, amelanotisches Melanom, Merkelzellkarzinom, epidermale Zyste."),
        hinweise="Lichtreflex des Blitzes auf der Knotenkuppe.",
    ),
    dict(
        id="994_1866_730", befund_kurz="Basalzellkarzinom-flach", fachgebiet=FACH_MALIGNE,
        titel="Basalzellkarzinom am Oberschenkel – flacher, schuppender roter Herd",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone), leicht unscharf, von hellbrauner, fein behaarter Haut am "
            "Oberschenkel. Zentral ein unregelmäßig geformter, flacher, rosa-roter Herd (ca. 11 × 8 mm) mit "
            "feiner weißlicher, randbetonter Schuppung und fadenförmig leicht erhabenem Saum. Einzelne "
            "punktförmige dunkelrote Krüstchen/Erosionen im Zentrum; kein Knoten, keine Pigmentierung."),
        lernhinweise=(
            "Klinisch das Bild eines superfiziellen Basalzellkarzinoms (Subtyp im Datensatz nicht angegeben): "
            "flach, rötlich, leicht schuppend, mit feinem perlartigem Randsaum – leicht mit Ekzem, Psoriasis, "
            "M. Bowen oder aktinischer Keratose zu verwechseln. Therapieresistente „Ekzemherde“ biopsieren."),
        hinweise="Foto leicht unscharf.",
    ),
    # ------------------------------------------------------------------ Plattenepithelkarzinom
    dict(
        id="219_336_376", befund_kurz="Plattenepithelkarzinom-verhornend", fachgebiet=FACH_MALIGNE,
        titel="Plattenepithelkarzinom der Kopfhaut mit zentralem Hornpfropf",
        beschreibung=(
            "Scharfes klinisches Nahfoto (Smartphone) der kurz geschorenen Kopfhaut mit zahlreichen dunklen "
            "Haarstoppeln. Zentral ein großer, runder, erhabener Tumor (laut Datensatz 30 × 25 mm), dessen "
            "Zentrum von einer gelblich-weißen bis cremefarbenen, krümeligen Keratinmasse mit bräunlichen "
            "Krusten ausgefüllt ist (kraterförmiger Hornpfropf). Der Tumor wird von einem schmalen "
            "erythematösen Randsaum umgeben; längere Haare ziehen über die Läsion. In der Umgebung "
            "vereinzelte kleine blaue Punkte (am ehesten Markierungsstift)."),
        lernhinweise=(
            "Zentral verhornender Knoten mit Keratinpfropf: Bild eines gut differenzierten "
            "Plattenepithelkarzinoms; klinisch ist die Abgrenzung zum Keratoakanthom oft nicht möglich, daher "
            "Exzision mit histologischer Sicherung. Die Kopfhaut älterer Menschen ist chronisch "
            "UV-exponiert (Feldkanzerisierung)."),
        hinweise="Nur Kopfhaut im Bildausschnitt, keine Gesichtsanteile.",
    ),
    dict(
        id="630_1196_710", befund_kurz="Plattenepithelkarzinom-Knoten", fachgebiet=FACH_MALIGNE,
        titel="Plattenepithelkarzinom am Arm – Knoten mit zentraler Delle",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone), leicht unscharf, von lichtgeschädigter, behaarter Haut am Arm "
            "mit fleckig-bräunlicher Pigmentierung. Zentral ein runder, halbkugeliger, rot- bis "
            "livid-rötlicher Knoten (ca. 9 × 9 mm) mit kleiner zentraler Delle bzw. Krater und dunkelroter "
            "Kruste. Der Knoten ist von einer weißlichen, schuppig-hyperkeratotischen Krause umgeben, "
            "angrenzend diskretes Erythem."),
        lernhinweise=(
            "Verletzlicher, blutender Knoten mit zentraler Delle und Schuppenkrause auf lichtgeschädigter "
            "Haut: an ein Plattenepithelkarzinom (DD Keratoakanthom, noduläres Basalzellkarzinom, "
            "amelanotisches Melanom) denken. Risikofaktoren laut Datensatz: Pestizidkontakt, Rauchen, "
            "Hautkrebs in der Vorgeschichte."),
        hinweise="Foto leicht unscharf.",
    ),
    dict(
        id="338_710_319", befund_kurz="Plattenepithelkarzinom-flach-schuppend", fachgebiet=FACH_MALIGNE,
        titel="Plattenepithelkarzinom am Oberschenkel – flache, schuppende Plaque",
        beschreibung=(
            "Scharfes klinisches Nahfoto (Smartphone) heller, lichtgeschädigter Haut am Oberschenkel mit "
            "einzelnen Haaren. Zentral eine scharf begrenzte, unregelmäßig geformte, flache, lachsrote "
            "Plaque (ca. 15 × 12 mm) mit fleckförmig aufgelagerter, weißer, festhaftender Schuppung und "
            "leicht erhabenem Rand. Keine Ulzeration, kein Knoten, keine Pigmentierung."),
        lernhinweise=(
            "Scharf begrenzte, schuppende, erythematöse Plaque: klinisch das Bild eines "
            "Plattenepithelkarzinoms in situ (M. Bowen) – der Datensatz unterscheidet nicht zwischen in situ "
            "und invasiv. DD superfizielles Basalzellkarzinom, Psoriasis, nummuläres Ekzem, Tinea corporis, "
            "aktinische Keratose."),
        hinweise="Datensatzklasse SCC umfasst auch M. Bowen (Carcinoma in situ).",
    ),
    # ------------------------------------------------------------------ Aktinische Keratose
    dict(
        id="983_1854_274", befund_kurz="Aktinische-Keratose-hypertroph", fachgebiet=FACH_AK,
        titel="Hypertrophe aktinische Keratose am Arm mit Hornauflagerung",
        beschreibung=(
            "Scharfes klinisches Nahfoto (Smartphone) stark lichtgeschädigter Haut am Arm. Zentral eine dicke, "
            "gelblich-braune bis graue, geschichtete Hornauflagerung (ca. 10 × 6 mm), die einem kleinen "
            "Hauthorn ähnelt und einem geröteten Grund fest aufsitzt. Die Umgebung zeigt diffuse Rötung, "
            "feine weißliche Schuppung, fleckige Hyper- und Hypopigmentierung und feine Härchen "
            "(Zeichen chronischer UV-Schädigung)."),
        lernhinweise=(
            "Hypertrophe aktinische Keratose mit Cornu-cutaneum-artiger Hornbildung. Unter einem Hauthorn "
            "kann sich ein Plattenepithelkarzinom verbergen – Schmerz (hier angegeben), Induration der Basis "
            "und rasches Wachstum sind Warnzeichen, daher histologische Abklärung. Die umgebende "
            "Lichtschädigung entspricht einer Feldkanzerisierung."),
        hinweise="",
    ),
    dict(
        id="961_1818_992", befund_kurz="Aktinische-Keratose-Plaque", fachgebiet=FACH_AK,
        titel="Aktinische Keratose am Oberschenkel – erythematös-schuppende Plaque",
        beschreibung=(
            "Scharfes klinisches Nahfoto (Smartphone) gebräunter, behaarter Haut am Oberschenkel mit "
            "verstreuten kleinen braunen Flecken. Zentral eine unregelmäßig geformte, scharf begrenzte, "
            "rosa-rote, leicht erhabene Plaque (laut Datensatz 21 × 20 mm) mit feiner, weißlich-rauer, "
            "körniger Schuppung. Am linken Rand ein kleiner dunkler Punkt, unterhalb der Läsion ein "
            "separater kleiner dunkelgrauer Fleck (Nebenbefunde)."),
        lernhinweise=(
            "Aktinische Keratosen können als größere, erythematös-schuppende Plaques auftreten und sind dann "
            "klinisch kaum von M. Bowen oder superfiziellem Basalzellkarzinom zu unterscheiden; typisch ist "
            "die raue „Sandpapier“-Oberfläche beim Tasten. Bei ungewöhnlicher Größe ist eine Biopsie "
            "sinnvoll (hier erfolgt)."),
        hinweise="",
    ),
    dict(
        id="457_890_255", befund_kurz="Aktinische-Keratose", fachgebiet=FACH_AK,
        titel="Aktinische Keratose am Unterarm mit präoperativer Markierung",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone), leicht unscharf, von lichtgeschädigter Haut am Unterarm. "
            "Innerhalb einer mit violettem Hautmarker gezogenen ovalen Schnittlinie liegt eine weißlich-gelbe, "
            "festhaftende, unregelmäßig begrenzte Hyperkeratose (ca. 7 × 4 mm) auf einem unscharf "
            "begrenzten, geröteten Grund. Die Umgebung zeigt fleckige bräunliche Pigmentierung, "
            "teleangiektatische Rötung und einzelne Haare."),
        lernhinweise=(
            "Typische aktinische Keratose: weißlich-gelbe, fest haftende Schuppe auf gerötetem Grund an "
            "chronisch lichtexponierter Haut, oft besser tastbar als sichtbar. Die violette Linie ist eine "
            "präoperative Schnittmarkierung und kein Befund."),
        hinweise="Violette Schnittmarkierung (Hautmarker) im Bild; Foto leicht unscharf.",
    ),
    # ------------------------------------------------------------------ Nävus
    dict(
        id="627_1188_503", befund_kurz="Naevus-melanozytaer", fachgebiet=FACH_BENIGNE,
        titel="Melanozytärer Nävus am Oberschenkel (exzidiert wegen Veränderung)",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone), leicht unscharf, von heller Haut am Oberschenkel. Zentral ein "
            "flacher, ovaler, mittel- bis dunkelbrauner Pigmentfleck (ca. 7 × 7 mm) mit fein gesprenkeltem, "
            "überwiegend gleichmäßigem Pigment und zentral etwas dunklerem Farbton. Die Begrenzung ist "
            "leicht unregelmäßig und stellenweise gekerbt; keine blauen, grauen oder schwarzen Anteile. Am "
            "oberen Bildrand ein blauer Strich (Hautmarker)."),
        lernhinweise=(
            "Wegen Juckreiz, Wachstum und Veränderung sowie Hautkrebs in der Vorgeschichte exzidiert – "
            "histologisch gutartiger Nävus. Zeigt die diagnostische Grauzone: eine leichte "
            "Randunregelmäßigkeit allein beweist kein Melanom; entscheidend sind Gesamtbild, Farbvielfalt, "
            "Dynamik und ggf. Dermatoskopie bzw. Verlaufskontrolle."),
        hinweise="Blaue Hautmarker-Linie am oberen Bildrand; Foto leicht unscharf.",
    ),
    dict(
        id="897_1704_988", befund_kurz="Naevus-akral", fachgebiet=FACH_BENIGNE,
        titel="Akraler melanozytärer Nävus am Fuß",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone), deutlich unscharf, von akraler Haut (Leistenhaut) am Fuß mit "
            "kräftigen Hautfurchen. Zentral ein kleiner, flacher, hell- bis mittelbrauner, länglicher Fleck "
            "(laut Datensatz 8 × 4 mm), dessen Pigment entlang der Hautlinien ausgerichtet erscheint. Die "
            "Läsion ist von einer blauen, ovalen Schnittmarkierung (Hautmarker) umrandet."),
        lernhinweise=(
            "Akrale Nävi zeigen dermatoskopisch Pigment in den Hautfurchen (Parallel-Furchen-Muster); "
            "Pigment auf den Leisten (Parallel-Leisten-Muster) spricht dagegen für ein akrolentiginöses "
            "Melanom, das bei dunkler Haut der häufigste Melanomtyp ist. Neu aufgetretene oder sich "
            "verändernde akrale Pigmentflecken bei Erwachsenen abklären."),
        hinweise="Blaue Schnittmarkierung im Bild; Foto deutlich unscharf, Feinstruktur nicht beurteilbar.",
    ),
    dict(
        id="403_804_994", befund_kurz="Naevus-blaugrau", fachgebiet=FACH_BENIGNE,
        titel="Blaugrauer melanozytärer Nävus am Arm",
        beschreibung=(
            "Scharfes klinisches Nahfoto (Smartphone) gebräunter Haut am Arm mit vergröberter, rautenförmiger "
            "Hautfelderung (chronische Lichtschädigung). Zentral eine kleine, kuppelförmig erhabene, scharf "
            "begrenzte Papel (ca. 6 × 4 mm) von homogen blaugrauer bis stahlblauer Farbe mit glatter, leicht "
            "glänzender Oberfläche, über die die Hautlinien hinwegziehen. Am Rand ein schmaler, unscharfer "
            "hellbräunlicher Saum."),
        lernhinweise=(
            "Ein scharf begrenzter, homogen blaugrauer Knoten entspricht klinisch am ehesten einem blauen "
            "Nävus (Datensatz-Label nur „NEV“); die Blaufärbung entsteht durch tief dermal gelegenes Melanin "
            "(Tyndall-Effekt). DD noduläres Melanom, pigmentiertes Basalzellkarzinom, thrombosiertes "
            "Angiom – neue oder sich verändernde blaue Knoten exzidieren."),
        hinweise="",
    ),
    # ------------------------------------------------------------------ Seborrhoische Keratose
    dict(
        id="650_3858_329", befund_kurz="Seborrhoische-Keratose", fachgebiet=FACH_BENIGNE,
        titel="Seborrhoische Keratose am Rücken – verruköse „Stuck-on“-Plaque",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone), leicht unscharf, von heller Haut am Rücken. Zentral eine scharf "
            "begrenzte, ovale, plateauartig erhabene Plaque (ca. 8 × 6 mm) von grau-brauner bis "
            "grau-grünlicher Farbe mit rauer, warziger (verruköser) Oberfläche und hirnwindungsartigen "
            "Furchen und Leisten. Die Läsion wirkt wie auf die Haut aufgeklebt; die Umgebung ist rosig mit "
            "zarter bräunlicher Fleckung."),
        lernhinweise=(
            "Leitbefunde der seborrhoischen Keratose: wie aufgeklebt („stuck-on“), scharf begrenzt, matte "
            "verruköse Oberfläche mit Furchen und Hornpfropfen; Juckreiz und Größenzunahme kommen vor. "
            "DD pigmentiertes Basalzellkarzinom, Melanom (bei unregelmäßigem Pigment), Verruca vulgaris."),
        hinweise="Klinische Diagnose, laut Datensatz nicht biopsiert (biopsed = False). Foto leicht unscharf.",
    ),
    dict(
        id="649_1233_229", befund_kurz="Seborrhoische-Keratose-dunkle-Haut", fachgebiet=FACH_BENIGNE,
        titel="Seborrhoische Keratose auf dunkler Haut (Fitzpatrick VI)",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone), leicht unscharf, von dunkelbrauner Haut (Fitzpatrick-Hauttyp VI) "
            "am Arm. Zentral eine scharf begrenzte, flach erhabene, grau- bis grauschwarze Plaque "
            "(ca. 15 × 15 mm) mit polyzyklisch-unregelmäßigem Umriss; über die Oberfläche ziehen mehrere "
            "parallele, lineare Furchen, dazwischen kleine weißliche Schuppenauflagerungen. Die Läsion wirkt "
            "aufgesetzt; in der Umgebung einzelne kleine dunkle Punkte."),
        lernhinweise=(
            "Auf dunkler Haut erscheint die seborrhoische Keratose grau-schwarz statt hellbraun; die scharfe "
            "Begrenzung, das aufgesetzte Relief und die Furchung helfen bei der Abgrenzung vom Melanom. "
            "Wichtig für das Training der Hautbefundung bei allen Hauttypen."),
        hinweise="Foto leicht unscharf.",
    ),
    dict(
        id="616_1169_3", befund_kurz="Seborrhoische-Keratose-klein-dunkel", fachgebiet=FACH_BENIGNE,
        titel="Kleine dunkle seborrhoische Keratose an der Brust",
        beschreibung=(
            "Scharfes klinisches Nahfoto (Smartphone) leicht gebräunter Haut an der Brust. Zentral eine "
            "kleine, runde bis ovale, scharf begrenzte, leicht erhabene Papel (ca. 5 × 3 mm) von "
            "dunkelbrauner bis grauschwarzer Farbe mit dunklerem Randsaum und fein körnig-weißlicher "
            "Oberfläche, vor allem am unteren Rand. Das Pigment ist weitgehend homogen; die umgebende Haut "
            "zeigt eine feine Hautfelderung ohne weitere Auffälligkeiten."),
        lernhinweise=(
            "Kleine, dunkle, scharf begrenzte Papel – klinisch nicht sicher von einem melanozytären Nävus "
            "oder Melanom abzugrenzen, daher exzidiert; histologisch seborrhoische Keratose. Dermatoskopisch "
            "helfen milienartige Zysten, komedoartige Öffnungen und Furchen bei der Einordnung."),
        hinweise="",
    ),
]

ROEMISCH = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI"}
KOERPER_DE = {
    "BACK": "Rücken", "CHEST": "Brust (vordere Thoraxwand)", "ABDOMEN": "Bauch", "NECK": "Hals",
    "THIGH": "Oberschenkel", "SCALP": "Kopfhaut", "ARM": "Arm", "FOREARM": "Unterarm",
    "FOOT": "Fuß (akrale Haut)",
}
DIAGNOSE_DE = {
    "MEL": "Malignes Melanom", "BCC": "Basalzellkarzinom",
    "SCC": "Plattenepithelkarzinom der Haut (Datensatzklasse SCC, schließt M. Bowen ein)",
    "ACK": "Aktinische Keratose", "NEV": "Melanozytärer Nävus", "SEK": "Seborrhoische Keratose",
}
JN = {"True": "ja", "False": "nein", "UNK": "unbekannt", True: "ja", False: "nein"}
LAND_DE = {"GERMANY": "Deutschland", "POMERANIA": "Pommern", "ITALY": "Italien", "BRAZIL": "Brasilien",
           "PORTUGAL": "Portugal", "NETHERLANDS": "Niederlande", "SPAIN": "Spanien", "AUSTRIA": "Österreich",
           "POLAND": "Polen", "UNK": "unbekannt"}


def _jn(v) -> str:
    if isinstance(v, float) and pd.isna(v):
        return "unbekannt"
    return JN.get(v, JN.get(str(v), str(v)))


def _patient(r) -> str:
    sex = {"FEMALE": "weiblich", "MALE": "männlich"}.get(r["gender"], "Geschlecht unbekannt")
    s = f"{sex}, {int(r['age'])} Jahre"
    if not pd.isna(r["fitspatrick"]):
        s += f"; Fitzpatrick-Hauttyp {ROEMISCH[int(r['fitspatrick'])]}"
    return s


def _klinik(r) -> str:
    """Anamnese/Risikofaktoren aus metadata.csv als deutscher Satz."""
    d1, d2 = r["diameter_1"], r["diameter_2"]
    groesse = f"Durchmesser {d1:g} × {d2:g} mm" if not (pd.isna(d1) or pd.isna(d2)) else "Größe nicht angegeben"
    eltern = " / ".join(LAND_DE.get(str(r[k]), str(r[k]).title()) for k in ("background_father", "background_mother"))
    return (f"Klinische Angaben laut Datensatz: {groesse}; Juckreiz: {_jn(r['itch'])}, gewachsen: {_jn(r['grew'])}, "
            f"schmerzhaft: {_jn(r['hurt'])}, verändert: {_jn(r['changed'])}, blutet: {_jn(r['bleed'])}, "
            f"erhaben: {_jn(r['elevation'])}. Vorgeschichte/Risikofaktoren: Hautkrebs: {_jn(r['skin_cancer_history'])}, "
            f"andere Krebserkrankung: {_jn(r['cancer_history'])}, Rauchen: {_jn(r['smoke'])}, "
            f"Alkohol: {_jn(r['drink'])}, Pestizidkontakt: {_jn(r['pesticide'])}; Herkunft der Eltern "
            f"(Vater / Mutter): {eltern}.")


def _label(r) -> str:
    felder = ["diagnostic", "biopsed", "region", "diameter_1", "diameter_2", "itch", "grew", "hurt", "changed",
              "bleed", "elevation", "fitspatrick", "age", "gender", "skin_cancer_history", "cancer_history",
              "smoke", "drink", "pesticide", "background_father", "background_mother", "patient_id",
              "lesion_id", "img_id"]
    return "; ".join(f"{k}: {r[k]}" for k in felder if not (isinstance(r[k], float) and pd.isna(r[k])))


def cmd_staging():
    df = load_meta().set_index("img_id")
    index = json.loads((RAW / "part_index.json").read_text())
    man = kt.Manifest(KEY)
    # inkl. Nachtrag „VERPIXELN“ (Abschnitt unten), damit ein voller Lauf diese Einträge nicht löscht
    keep = {f"PAT_{a['id']}" for a in AUSWAHL + AUSWAHL_VERPIXELN + VF_AUSWAHL}  # + VIELFALT
    for f in STAGING.glob("PAT_*"):  # nicht ausgewählte Sichtungs-Kopien entfernen
        if f.stem not in keep:
            f.unlink()
    for e in man.entries():  # veraltete Manifest-Einträge entfernen
        if Path(e["staging_datei"]).stem not in keep:
            man.remove(e["staging_datei"])
    for a in AUSWAHL:
        img_id = f"PAT_{a['id']}.png"
        r = df.loc[img_id]
        dst, bearb = prepare(img_id)
        biopsiert = bool(r["biopsed"])
        diagnose = DIAGNOSE_DE[r["diagnostic"]] + (" (histologisch gesichert)" if biopsiert
                                                    else " (klinische Diagnose, nicht biopsiert)")
        sicherung = ("Diagnose histopathologisch gesichert (biopsed = True)." if biopsiert
                     else "Diagnose klinisch gestellt, nicht biopsiert (biopsed = False).")
        hinweise = " ".join(x for x in (
            a["hinweise"], sicherung, _klinik(r),
            "Smartphone-Foto ohne Maßstab; Schärfe, Ausleuchtung und Farbwiedergabe variieren je nach Gerät.",
            f"Bild liegt im inneren Archiv {index[img_id].split('#')[0]} des Mendeley-Gesamtarchivs.",
            "Lizenz CC BY 4.0 laut Mendeley-Data-API (Feld data_licence) verifiziert.",
        ) if x)
        nn = "Bild: Pacheco et al., PAD-UFES-20, Mendeley Data (2020), CC BY 4.0"
        nn += ", bearbeitet" if bearb != "unverändert" else ""
        part, inner = index[img_id].split("#", 1)
        man.add(
            staging_datei=str(dst), fachgebiet=a["fachgebiet"],
            modalitaet="Klinisches Foto mit Smartphone-Kamera, Nahaufnahme der Läsion ohne Dermatoskop",
            modalitaet_kurz="Hautfoto",
            koerperregion=KOERPER_DE.get(r["region"], REGION_DE.get(r["region"], r["region"])),
            befund_kurz=a["befund_kurz"], titel=a["titel"], diagnose=diagnose,
            beschreibung=a["beschreibung"], lernhinweise=a["lernhinweise"],
            patient=_patient(r), label_original=_label(r.to_dict() | {"img_id": img_id}),
            original_id=img_id,
            original_url=f"{ZIP_URL}#{part}/{inner}",
            datensatz_url=DATASET_URL,
            lizenz="CC BY 4.0", lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"],
            urheber=URHEBER, namensnennung=nn, zitation=ZITATION,
            bearbeitung=bearb, hinweise=hinweise,
            geprueft="Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen",
        )
        print("ok", img_id, r["diagnostic"], bearb[:50])
    _eintraege_verpixeln(man, df, index)  # Nachtrag 15.12.2026 (gesichtsnahe Bilder, vor Nutzung verpixeln)
    print(len(man.entries()), "Einträge in", man.path)


# =========================================================================================
# NACHTRAG 15.12.2026 – GESICHTSNAHE LÄSIONEN: VOR NUTZUNG VERPIXELN
# -----------------------------------------------------------------------------------------
# Auf ausdrücklichen Wunsch der Nutzerin/des Nutzers werden hier Läsionen an Gesicht, Ohr,
# Lippe, Nase und Kopfhaut aufgenommen, die nach den Regeln der finalen Auswahl oben wegen erkennbarer
# Gesichtsanteile grundsätzlich ausgeschlossen waren. Die Nutzerin/der Nutzer verpixelt die Gesichtsanteile
# vor jeder Verwendung selbst. Kennzeichnung je Eintrag: Feld ``achtung``, ``befund_kurz`` endet
# auf „-VERPIXELN“ (landet so im Dateinamen), Hinweis in ``hinweise``.
# Weiterhin ausgeschlossen: Minderjährige (age < 18 laut metadata.csv).
# Die bisherigen Einträge (AUSWAHL oben) bleiben unverändert.
#
#   python3 -I PAD-UFES-20.py kandidaten_verpixeln   # Kandidaten wählen, PNGs extrahieren, Kontaktbögen
#   python3 -I PAD-UFES-20.py verpixeln              # nur die Einträge dieses Abschnitts -> Staging + Manifest
# =========================================================================================
REGIONEN_GESICHT = ["FACE", "EAR", "LIP", "NOSE", "SCALP"]
# oben wegen Gesichtsanteilen ausgeschlossene Bilder -> hier erneut Kandidaten
BISHER_AUSGESCHLOSSEN_GESICHT = [
    "966_1825_546", "710_1330_243", "815_1534_411", "753_1428_451", "464_899_646", "220_338_339",
    "844_1605_308", "377_1580_429", "155_238_413", "862_1643_386", "987_1859_724", "210_316_401",
    "819_1541_727", "343_717_927", "220_1343_489",
]


def choose_candidates_gesicht(df: pd.DataFrame) -> pd.DataFrame:
    """Gesichtsnahe Läsionen erwachsener Patient:innen (age >= 18), histologisch gesichert, je Läsion
    ein Bild, je Diagnose verschiedene Patient:innen, gestreut über die Regionen. Nur Bilder aus den
    inneren Archiven imgs_part_1/2 (bereits indiziert) -> Teil 3 (1,2 GB) muss nicht gestreamt werden."""
    index = json.loads((RAW / "part_index.json").read_text())
    d = df[df.region.isin(REGIONEN_GESICHT) & (df.age >= 18)].copy()
    d["part"] = d.img_id.map(lambda i: index.get(i, "#").split("#")[0])
    d = d[d.part.isin(PARTS[:2])]
    one = d.sort_values("img_id").drop_duplicates("lesion_id")
    gesichert = one[one.biopsed & one.gender.notna()]
    picks = []
    for dx, n_region in [("MEL", 99), ("NEV", 99), ("SEK", 99), ("BCC", 2), ("SCC", 2), ("ACK", 2)]:
        s = gesichert[gesichert.diagnostic == dx].sample(frac=1.0, random_state=15).drop_duplicates("patient_id")
        for _, g in s.groupby("region"):
            picks.append(g.head(n_region))
    frueher = one[one.img_id.isin([f"PAT_{i}.png" for i in BISHER_AUSGESCHLOSSEN_GESICHT])]
    return pd.concat(picks + [frueher]).drop_duplicates("img_id")


def cmd_kandidaten_verpixeln():
    df = load_meta()
    cand = choose_candidates_gesicht(df)
    cand.to_csv(RAW / "kandidaten_verpixeln.csv", index=False)
    print(cand.groupby(["diagnostic", "region"]).size().to_string(), flush=True)
    extract(set(cand.img_id))
    out = INTERN / "verpixeln"
    out.mkdir(parents=True, exist_ok=True)
    for dx, g in cand.groupby("diagnostic"):
        rows = g.to_dict("records")
        for k in range(0, len(rows), 9):
            chunk = rows[k:k + 9]
            labels = [f"{r['img_id'][4:-4]} {r['region']} {str(r['gender'])[:1]} {r['age']} {'B' if r['biopsed'] else 'kB'}"
                      for r in chunk]
            kt.contact_sheet([KAND / r["img_id"] for r in chunk], out / f"v_{dx}_{k // 9}.jpg", cols=3, cell=320,
                             labels=labels)


# Gesichtet (Kontaktbögen _intern/verpixeln/ und Einzelansichten), bewusst NICHT verwendet:
#   - 219_337_358 (SCC Nase): gleiche Patientin wie der bestehende SCC-Eintrag PAT_219_336_376
#   - 155_238_413 (AK Ohr): nur 235 × 235 px; 753_1428_451 (BCC Nase): Tumor im Bild nicht sicher abgrenzbar
#   - 220_1343_489 (NEV Lippe): Bild (Kruste am Lippenrot) passt nicht zum Label Nävus
#   - reine Hautausschnitte ohne erkennbare Gesichtsmerkmale (kein Verpixeln nötig, gehören nicht in diesen
#     Nachtrag): u. a. 112_168_360, 563_1070_63, 256_394_449, 197_301_198, 491_934_46, 571_1097_652,
#     921_1750_313, 920_1748_942, 320_681_410, 109_868_113, 352_729_947, 425_841_644, 672_1272_705,
#     213_328_117, 958_1812_62, 625_1184_412, 504_953_569, 939_1791_329
#   - unscharf/Befund überdeckt: 369_755_391, 361_1568_456, 437_857_425, 928_1764_426, 205_311_255 (zu klein)
#   -> Nävus: kein erwachsener, histologisch gesicherter Nävus der Kopf-/Gesichtsregion mit
#      Gesichtsanteilen im Bild vorhanden (Teil 1/2 des Archivs)
G_EINZEL = "Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
G_BOGEN = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"

AUSWAHL_VERPIXELN: list[dict] = [
    # ------------------------------------------------------------------ Basalzellkarzinom
    dict(
        id="681_1299_458", befund_kurz="Basalzellkarzinom-nodulaer-Oberlippe-VERPIXELN", fachgebiet=FACH_MALIGNE,
        koerperregion="Oberlippe (Hautanteil unter dem Schnurrbart)",
        titel="Noduläres, teils pigmentiertes Basalzellkarzinom an der Oberlippe",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone, ohne Dermatoskop) der behaarten Oberlippe eines Mannes. Unter grau-weißen "
            "Schnurrbarthaaren eine etwa 5 mm große, kuppelförmige, glatte, rosa-violette Papel mit perlmuttartigem "
            "Glanz und feinen Gefäßen am Rand; zentral eine grau-blaue Verfärbung mit feiner Schuppung bzw. Kruste "
            "(Pigment oder Kruste). Die umgebende Haut ist gerötet und lichtgeschädigt. Kleiner, aber scharfer "
            "Bildausschnitt (360 × 360 px)."),
        lernhinweise=(
            "Perlmuttartig glänzende Papel mit randständigen Teleangiektasien ist das Leitbild des nodulären "
            "Basalzellkarzinoms; grau-blaue Anteile sprechen für eine pigmentierte Variante (DD Melanom, blauer Nävus). "
            "Im Gesicht ist die mikrographisch kontrollierte Exzision Standard."),
        vielfalt=("Mann 71 Jahre, Fitzpatrick II: kleines noduläres BCC an der behaarten Oberlippe (Kernbild BCC im "
                  "Gesicht) – im Unterschied zum ulzerierten Lippen-BCC (464_899_646) und den Krusten am Ohr (299_1455_759)."),
        achtung_teile="Oberlippe und Schnurrbart", hinweise="", geprueft=G_EINZEL,
    ),
    dict(
        id="464_899_646", befund_kurz="Basalzellkarzinom-ulzeriert-Lippe-VERPIXELN", fachgebiet=FACH_MALIGNE,
        koerperregion="Lippe (Übergang Lippenrot/Haut)",
        titel="Ulzeriertes, blutendes Basalzellkarzinom am Lippenrand",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone) der Lippenregion einer Frau. Am Übergang vom Lippenrot zur Haut eine "
            "etwa 7 × 5 mm große, unregelmäßig begrenzte Ulzeration mit dunkelroter, hämorrhagischer Kruste, frischem "
            "Blut und glänzendem Fibrin, umgeben von einem schmalen, leicht erhabenen, rosafarbenen Randsaum. Oben "
            "feine helle Härchen der Hautlippe, unten der Lippenschluss mit Lippenrot. Kleiner Bildausschnitt "
            "(352 × 352 px)."),
        lernhinweise=(
            "Ein nicht heilendes, immer wieder blutendes „Geschwür“ im Gesicht ist bis zum Beweis des Gegenteils ein "
            "Basalzellkarzinom (Ulcus rodens) oder Plattenepithelkarzinom – Biopsie! Am Lippenrot selbst ist das "
            "Plattenepithelkarzinom häufiger, Basalzellkarzinome sitzen typischerweise im Hautanteil der Oberlippe."),
        vielfalt=("Frau 74 Jahre, Fitzpatrick III: ulzerierte, blutende Form an der Lippe – im Gegensatz zum geschlossenen, "
                  "glänzenden Knötchen (681_1299_458)."),
        achtung_teile="Lippen und Mundschluss", hinweise="", geprueft=G_BOGEN,
    ),
    dict(
        id="299_1455_759", befund_kurz="Basalzellkarzinom-Ohr-VERPIXELN", fachgebiet=FACH_MALIGNE,
        koerperregion="Ohrmuschel",
        titel="Basalzellkarzinom an der Ohrmuschel mit Krusten und Teleangiektasien",
        beschreibung=(
            "Klinisches Foto (Smartphone) der Ohrmuschel eines Mannes in Seitenansicht, im Hintergrund unscharf ein "
            "Fenster. Auf lichtgeschädigter, rötlicher Haut zwei bräunlich-rote, flache Krusten bzw. oberflächliche "
            "Erosionen von ca. 3 und 8 mm, daneben feine, verzweigte Teleangiektasien; kein deutlicher Knoten. "
            "Ohrkontur und Hautfalten sind gut sichtbar."),
        lernhinweise=(
            "Die Ohrmuschel ist eine Sonnenterrasse – Basalzell- und Plattenepithelkarzinome sind hier häufig und "
            "rezidivieren leichter. Flache, krustige Erosionen mit Teleangiektasien, die nicht abheilen, sind verdächtig; "
            "DD aktinische Keratose, Chondrodermatitis nodularis helicis (schmerzhafter Knoten)."),
        vielfalt="Mann 78 Jahre: flaches, krustiges BCC am Ohr – andere Lokalisation und Morphologie als die Lippen-BCC.",
        achtung_teile="Ohrmuschel", hinweise="", geprueft=G_BOGEN,
    ),
    # ------------------------------------------------------------------ Plattenepithelkarzinom
    dict(
        id="844_1605_308", befund_kurz="Plattenepithelkarzinom-Unterlippe-VERPIXELN", fachgebiet=FACH_MALIGNE,
        koerperregion="Unterlippe (Lippenrot)",
        titel="Verhornendes Plattenepithelkarzinom am Unterlippenrot",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone) des Mundes eines Mannes mit grau-weißem Bartschatten. Auf dem Lippenrot "
            "der Unterlippe eine etwa 8 × 7 mm große, flach erhabene, gelblich-bräunliche, verhornte Plaque mit "
            "krustiger Oberfläche und schmalem rosafarbenem Randsaum; die Lippenrot-Haut-Grenze ist dort verstrichen. "
            "Oberlippe mit Schnurrbart und Kinnstoppeln sind sichtbar. Kleiner Bildausschnitt (305 × 305 px)."),
        lernhinweise=(
            "Das Lippenkarzinom ist fast immer ein Plattenepithelkarzinom und sitzt überwiegend an der Unterlippe "
            "(UV-Licht, Rauchen); Vorläufer ist die aktinische Cheilitis. Jede persistierende Kruste oder Verhornung am "
            "Lippenrot biopsieren und die Lymphknoten submental/submandibulär tasten."),
        vielfalt=("Mann 63 Jahre: umschriebene, verhornte Plaque (Kernbild Lippen-SCC) – vgl. großflächig erodierte Form "
                  "(220_338_339), multifokale Form bei aktinischer Cheilitis (989_1861_156) und SCC am Ohr (500_947_77)."),
        achtung_teile="Mund (Ober- und Unterlippe), Schnurrbart und Bartstoppeln", hinweise="", geprueft=G_EINZEL,
    ),
    dict(
        id="220_338_339", befund_kurz="Plattenepithelkarzinom-Lippe-erodiert-VERPIXELN", fachgebiet=FACH_MALIGNE,
        koerperregion="Unterlippe (Lippenrot)",
        titel="Erosives Plattenepithelkarzinom der Unterlippe mit Krusten",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone) des Mundes einer Frau. Fast das gesamte sichtbare Unterlippenrot wird von "
            "einer etwa 17 × 15 mm großen, scharf begrenzten, roten, feucht glänzenden Erosion eingenommen, mit "
            "gelblichen Krusten und weißlichen Schuppen am Rand und leicht erhabenem Randwall. Die Oberlippe zeigt "
            "feine Schuppung und Fältelung (aktinische Cheilitis); unten die Haut des Kinns."),
        lernhinweise=(
            "Ausgedehnte, nicht heilende Erosionen am Unterlippenrot mit Krusten bei älteren, lichtexponierten Menschen: "
            "an ein Plattenepithelkarzinom auf dem Boden einer aktinischen Cheilitis denken; DD Herpes labialis "
            "(Bläschen, rasche Abheilung), Lichen planus, Pemphigus vulgaris – Histologie sichern."),
        vielfalt=("Frau 67 Jahre: großflächige, erodierte Variante an der Unterlippe – im Unterschied zur kleinen "
                  "verhornten Plaque (844_1605_308)."),
        achtung_teile="Mund (Ober- und Unterlippe)", hinweise="", geprueft=G_BOGEN,
    ),
    dict(
        id="989_1861_156", befund_kurz="Plattenepithelkarzinom-Lippe-Cheilitis-VERPIXELN", fachgebiet=FACH_MALIGNE,
        koerperregion="Unterlippe (Lippenrot)",
        titel="Plattenepithelkarzinom der Unterlippe auf dem Boden einer aktinischen Cheilitis",
        beschreibung=(
            "Klinisches Foto (Smartphone) von Oberlippe, Mund und Unterlippe eines Mannes mit dunklem Schnurrbart; oben "
            "ist der Naseneingang angeschnitten. Das Unterlippenrot ist auf ca. 18 mm Breite weißlich-grau verfärbt, "
            "unscharf begrenzt und von mehreren gelb-braunen Krusten und kleinen Erosionen durchsetzt; die "
            "Lippenrot-Haut-Grenze ist verwaschen. Kinnhaut mit hellen Bartstoppeln."),
        lernhinweise=(
            "Aktinische Cheilitis (weißlich, schuppend, verwaschene Lippengrenze) ist eine Präkanzerose; neue Krusten, "
            "Erosionen oder Verhärtungen sprechen für den Übergang in ein Plattenepithelkarzinom. Auch jüngere Männer "
            "mit viel Sonnenexposition sind betroffen – Lippenschutz mit UV-Filter empfehlen."),
        vielfalt=("Mann 41 Jahre – jüngster Patient der Lippenkarzinome: multifokale, flache Läsionen auf aktinischer "
                  "Cheilitis statt eines umschriebenen Tumors."),
        achtung_teile="Mund, Lippen, Schnurrbart und Naseneingang", hinweise="", geprueft=G_BOGEN,
    ),
    dict(
        id="500_947_77", befund_kurz="Plattenepithelkarzinom-Ohr-VERPIXELN", fachgebiet=FACH_MALIGNE,
        koerperregion="Ohrmuschel (Helix)",
        titel="Plattenepithelkarzinom an der Helix mit zentraler, blutender Ulzeration",
        beschreibung=(
            "Klinisches Foto (Smartphone) der Ohrmuschel einer Frau; am oberen Bildrand eine weiße Haarschutzhaube "
            "(Klinikumgebung). An der Helix eine etwa 13 × 8 mm große, gerötete, leicht erhabene Plaque mit zentraler, "
            "hellroter, blutender Erosion bzw. Ulzeration und feinen weißlichen Schuppen am Rand. Ohrkontur und "
            "angrenzende Haut sind sichtbar."),
        lernhinweise=(
            "Plattenepithelkarzinome am Ohr metastasieren häufiger als an anderen Hautstellen – rasch wachsende, "
            "verhornende oder ulzerierende Knoten an der Helix zügig exzidieren. DD Chondrodermatitis nodularis "
            "helicis, Keratoakanthom, Basalzellkarzinom."),
        vielfalt="Frau 67 Jahre: SCC am Ohr statt an der Lippe; ulzerierte Plaque an der Helix.",
        achtung_teile="Ohrmuschel", hinweise="", geprueft=G_BOGEN,
    ),
    # ------------------------------------------------------------------ Aktinische Keratose
    dict(
        id="883_1682_256", befund_kurz="Aktinische-Keratose-Lippe-VERPIXELN", fachgebiet=FACH_AK,
        koerperregion="Oberlippe (Übergang Hautlippe/Lippenrot)",
        titel="Hypertrophe aktinische Keratose am Oberlippenrand",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone) der Mundregion eines Mannes mit grau-weißem Bartschatten. Am Übergang von "
            "der Hautlippe zum Lippenrot der Oberlippe, unmittelbar über dem Lippenschluss, eine etwa 6 × 5 mm große, "
            "erhabene, hornartige, gelblich-braune Keratose mit rötlich-brauner, teils hämorrhagischer Kruste. "
            "Umgebende Haut gerötet und lichtgeschädigt; Unterlippe und Kinnstoppeln im unteren Bildteil."),
        lernhinweise=(
            "Hypertrophe aktinische Keratosen bilden dicke Hornauflagen und sind klinisch nicht sicher vom beginnenden "
            "Plattenepithelkarzinom zu unterscheiden – bei Verhärtung, Schmerz oder Blutung biopsieren. Am Lippenrot "
            "heißt die flächige Variante aktinische Cheilitis."),
        vielfalt=("Mann 71 Jahre, Fitzpatrick II: dicke, hornartige Keratose an der Lippe (Kernbild AK im Gesicht) – im "
                  "Unterschied zur flächigen AK der Kopfhaut (880_1675_704) und zur kleinen Kruste an der Helix (224_1340_142)."),
        achtung_teile="Mund (Ober- und Unterlippe) und Bartstoppeln", hinweise="", geprueft=G_EINZEL,
    ),
    dict(
        id="880_1675_704", befund_kurz="Aktinische-Keratose-Kopfhaut-VERPIXELN", fachgebiet=FACH_AK,
        koerperregion="Kopfhaut",
        titel="Flächige aktinische Keratose der Kopfhaut mit gelblichen Hornauflagen",
        beschreibung=(
            "Klinisches Foto (Smartphone) der Kopfhaut einer Frau mit lichtem, grau-blondem Haar. Ein unscharf "
            "begrenzter, rosa-roter, rauer Herd (laut Datensatz 35 × 40 mm) mit festhaftenden, gelblichen "
            "Schuppenkrusten und kleinen hellen Hornauflagen in der Mitte, am Rand feinere Schuppung. Die Haare liegen "
            "locker über dem Herd; die Kopfhaut ist dazwischen gut einsehbar."),
        lernhinweise=(
            "Bei gelichtetem Haar ist die Kopfhaut eine Sonnenterrasse; großflächige, schuppende Herde entsprechen oft "
            "einer Feldkanzerisierung, die flächig behandelt wird (z. B. photodynamische Therapie, 5-Fluorouracil, "
            "Imiquimod). Rauigkeit beim Tasten („Sandpapier“) ist ein frühes Zeichen."),
        vielfalt=("Frau 83 Jahre: großflächige AK an der Kopfhaut (Feldkanzerisierung) – flacher und ausgedehnter als die "
                  "hypertrophe Lippen-AK (883_1682_256)."),
        achtung_teile="Kopfhaar und Frisur", hinweise="", geprueft=G_BOGEN,
    ),
    dict(
        id="224_1340_142", befund_kurz="Aktinische-Keratose-Helix-VERPIXELN", fachgebiet=FACH_AK,
        koerperregion="Ohrmuschel (Helixrand)",
        titel="Aktinische Keratose am Helixrand mit kleiner Kruste",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone) des Helixrandes eines Mannes; im unteren Bildteil grau-weiße Bart- bzw. "
            "Kotelettenhaare. Auf geröteter, lichtgeschädigter Haut des Helixrandes eine kleine (ca. 3 mm), "
            "dunkelrot-braune, hämorrhagische Kruste, die umgebende Haut ist leicht rau und gerötet. Laut Datensatz "
            "misst der Herd 30 × 20 mm; im Foto ist die Ausdehnung nur als diffuse Rötung zu erkennen."),
        lernhinweise=(
            "Der Helixrand ist bei Männern eine typische Lokalisation aktinischer Keratosen; immer wiederkehrende kleine "
            "Krusten sollten auch an ein beginnendes Plattenepithel- oder Basalzellkarzinom denken lassen. "
            "Lichtschutz (Hut mit Krempe) empfehlen."),
        vielfalt=("Mann 71 Jahre: unscheinbare AK am Ohr mit kleiner Kruste – zeigt, wie dezent aktinische Keratosen "
                  "aussehen können (vgl. hypertrophe Lippen-AK 883_1682_256)."),
        achtung_teile="Ohrmuschel und Barthaare", hinweise="", geprueft=G_BOGEN,
    ),
    # ------------------------------------------------------------------ Melanom
    dict(
        id="710_1330_243", befund_kurz="Melanom-schwarz-praeaurikulaer-VERPIXELN", fachgebiet=FACH_MALIGNE,
        koerperregion="Wange vor dem Ohr (präaurikulär)",
        titel="Malignes Melanom vor dem Ohr – blauschwarze, rundliche Läsion",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone) der präaurikulären Wange einer Frau; am linken Bildrand ist der vordere "
            "Ohrrand angeschnitten, oben einzelne graue Haare. Etwa 10 × 9 mm große, rundliche, scharf begrenzte, "
            "homogen blauschwarze bis schwarze Läsion mit leicht welliger, buckeliger Kontur, flach erhaben. "
            "Umgebende Haut lichtgeschädigt mit Sommersprossen und feinen hellen Vellushaaren."),
        lernhinweise=(
            "Nicht jedes Melanom ist mehrfarbig: Eine neu aufgetretene, gleichmäßig blauschwarze Läsion erfüllt die "
            "ABCD-Kriterien kaum, wohl aber „E“ (Evolution) und das „Ugly-Duckling“-Zeichen. DD blauer Nävus, "
            "pigmentiertes Basalzellkarzinom, thrombosiertes Angiom, pigmentierte seborrhoische Keratose – "
            "Dermatoskopie und Exzision."),
        vielfalt=("Frau 53 Jahre, Fitzpatrick III: dunkle, eher symmetrische Form (Kernbild Melanom im Gesicht) – im "
                  "Gegensatz zur unregelmäßigen, mehrfarbigen Läsion am Ohr (966_1825_546)."),
        achtung_teile="Ohrrand und Haare", hinweise="", geprueft=G_EINZEL,
    ),
    dict(
        id="966_1825_546", befund_kurz="Melanom-unregelmaessig-Ohr-VERPIXELN", fachgebiet=FACH_MALIGNE,
        koerperregion="Haut neben der Ohrmuschel (laut Datensatz Gesicht)",
        titel="Malignes Melanom neben dem Ohr – unregelmäßig begrenzt und mehrfarbig",
        beschreibung=(
            "Klinisches Foto (Smartphone) der Region neben der Ohrmuschel einer Frau; links die Ohrmuschel, oben dunkles "
            "Kopfhaar. Unmittelbar neben dem Ohr eine längliche, etwa 12 × 5 mm große, asymmetrische Pigmentläsion mit "
            "unregelmäßiger, gezackter Begrenzung und mehreren Brauntönen bis grau-schwarz sowie streifigen "
            "Pigmentausläufern nach oben. Umgebende Haut hell mit feinen Vellushaaren."),
        lernhinweise=(
            "Asymmetrie, unregelmäßige Begrenzung und mehrere Farben – klassische ABCD-Kriterien; im Gesicht auch an die "
            "Lentigo maligna (Melanoma in situ) mit langsamem horizontalem Wachstum denken. DD pigmentierte "
            "seborrhoische Keratose, solare Lentigo; Dermatoskopie, Exzision."),
        vielfalt=("Frau 46 Jahre: unregelmäßige, mehrfarbige, streifige Form (laut Datensatz gewachsen) – Gegenstück zur "
                  "kompakten, blauschwarzen Läsion (710_1330_243)."),
        achtung_teile="Ohrmuschel und Kopfhaar", hinweise="", geprueft=G_BOGEN,
    ),
    # ------------------------------------------------------------------ Seborrhoische Keratose
    dict(
        id="819_1541_727", befund_kurz="Seborrhoische-Keratose-Ohrmuschel-VERPIXELN", fachgebiet=FACH_BENIGNE,
        koerperregion="Ohrmuschel (Concha)",
        titel="Flache seborrhoische Keratose in der Ohrmuschel (Concha)",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone) der Ohrmuschel einer Frau mit Blick in die Concha; die Knorpelfalten "
            "(Anthelix, Crus helicis) sind gut erkennbar. In der Concha eine etwa 15 × 10 mm große, scharf begrenzte, "
            "flache, weißlich-rosa Plaque mit feiner, rissiger, weißlicher Hornschicht („Craquelé“-Muster) und einer "
            "kleinen dunkelbraunen Kruste im unteren Anteil. Umgebende Haut rosig, einzelne feine Härchen."),
        lernhinweise=(
            "Seborrhoische Keratosen können flach, hell und schuppend sein und dann einer aktinischen Keratose oder einem "
            "M. Bowen ähneln – hier erst histologisch gesichert (laut Datensatz blutend und erhaben). Hinweise sind die "
            "scharfe, „aufgeklebte“ Begrenzung und die stumpfe, rissige Oberfläche."),
        vielfalt=("Frau 77 Jahre: flache, helle, schuppende Variante in der Ohrmuschel (Kernbild SK im Gesicht) – "
                  "Gegenstück zur kleinen dunklen, warzigen SK im Bartbereich (701_1321_156)."),
        achtung_teile="Ohrmuschel", hinweise="", geprueft=G_EINZEL,
    ),
    dict(
        id="701_1321_156", befund_kurz="Seborrhoische-Keratose-Bartbereich-VERPIXELN", fachgebiet=FACH_BENIGNE,
        koerperregion="Gesicht, behaarter Wangen-/Schläfenbereich",
        titel="Kleine dunkle seborrhoische Keratose zwischen Barthaaren",
        beschreibung=(
            "Klinisches Nahfoto (Smartphone) behaarter Gesichtshaut eines Mannes mit dichten, grau-weißen Bart- bzw. "
            "Kotelettenhaaren in der linken Bildhälfte. Zentral eine etwa 5 mm große, scharf begrenzte, leicht "
            "erhabene, dunkelgrau-schwarze Papel mit warzig-körniger Oberfläche; rechts oben zwei hellbraune, flache, "
            "verruköse Papeln (am ehesten ebenfalls seborrhoische Keratosen) und ein kleiner roter Punkt (am ehesten "
            "Angiom). Umgebende Haut großporig und lichtgeschädigt."),
        lernhinweise=(
            "Dunkle, warzige, „aufgeklebt“ wirkende Papeln bei älteren Menschen sind meist seborrhoische Keratosen; bei "
            "sehr dunkler Farbe ist die Abgrenzung zum Melanom klinisch schwierig – Dermatoskopie (Hornperlen, "
            "komedoartige Öffnungen) bzw. Histologie. Ein plötzlicher eruptiver Ausbruch vieler SK (Leser-Trélat-"
            "Zeichen) kann paraneoplastisch sein."),
        vielfalt=("Mann 69 Jahre, Fitzpatrick II: kleine, dunkle, warzige SK zwischen Barthaaren mit weiteren SK in der "
                  "Umgebung – im Unterschied zur hellen, flachen SK in der Ohrmuschel (819_1541_727)."),
        achtung_teile="Bart- und Kotelettenhaare", hinweise="", geprueft=G_BOGEN,
    ),
]


def _eintraege_verpixeln(man: "kt.Manifest", df: pd.DataFrame, index: dict):
    for a in AUSWAHL_VERPIXELN:
        assert a["befund_kurz"].endswith("-VERPIXELN") and len(kt.slug(a["befund_kurz"], 99)) <= 48, a["befund_kurz"]
        img_id = f"PAT_{a['id']}.png"
        r = df.loc[img_id]
        assert r["region"] in REGIONEN_GESICHT and r["age"] >= 18, img_id
        dst, bearb = prepare(img_id)
        biopsiert = bool(r["biopsed"])
        diagnose = DIAGNOSE_DE[r["diagnostic"]] + (" (histologisch gesichert)" if biopsiert
                                                    else " (klinische Diagnose, nicht biopsiert)")
        sicherung = ("Diagnose histopathologisch gesichert (biopsed = True)." if biopsiert
                     else "Diagnose klinisch gestellt, nicht biopsiert (biopsed = False).")
        datenschutz = (
            f"ACHTUNG – vor Nutzung verpixeln: {a['achtung_teile']} erkennbar. Bilder mit erkennbaren "
            "Gesichtsanteilen wurden bisher grundsätzlich ausgeschlossen; dieses Bild wurde auf ausdrücklichen "
            "Wunsch mit diesem Vermerk aufgenommen. Datenschutz: Die Fotos stammen von Patient:innen mit Einwilligung (Ethikvotum UFES "
            "Nr. 500002/478, Plataforma Brasil); CC BY 4.0 lizenziert keine Persönlichkeits-, Bild- oder "
            "Datenschutzrechte (Lizenztext Abschnitt 2(b)(1)). Keine Versuche, die Person zu re-identifizieren "
            "oder das Bild mit anderen Daten zu verknüpfen (Re-Identifizierungsverbot, LGPD/DSGVO). Nach dem "
            "Verpixeln die Datei als bearbeitet kennzeichnen: Feld bearbeitung um „Gesichtsanteile verpixelt“ "
            "ergänzen und Namensnennung mit „, bearbeitet“ (CC BY 4.0 Abschnitt 3(a)(1)(B)).")
        hinweise = " ".join(x for x in (
            datenschutz, a.get("hinweise", ""), sicherung, _klinik(r),
            "Smartphone-Foto ohne Maßstab; Schärfe, Ausleuchtung und Farbwiedergabe variieren je nach Gerät.",
            f"Bild liegt im inneren Archiv {index[img_id].split('#')[0]} des Mendeley-Gesamtarchivs.",
            "Lizenz CC BY 4.0 laut Mendeley-Data-API (Feld data_licence) verifiziert.",
        ) if x)
        nn = "Bild: Pacheco et al., PAD-UFES-20, Mendeley Data (2020), CC BY 4.0"
        nn += ", bearbeitet" if bearb != "unverändert" else ""
        part, inner = index[img_id].split("#", 1)
        man.add(
            staging_datei=str(dst), fachgebiet=a["fachgebiet"],
            modalitaet="Klinisches Foto mit Smartphone-Kamera, Nahaufnahme der Läsion ohne Dermatoskop",
            modalitaet_kurz="Hautfoto",
            koerperregion=a.get("koerperregion") or REGION_DE.get(r["region"], r["region"]),
            befund_kurz=a["befund_kurz"], titel=a["titel"], diagnose=diagnose,
            beschreibung=a["beschreibung"], lernhinweise=a["lernhinweise"],
            patient=_patient(r), label_original=_label(r.to_dict() | {"img_id": img_id}),
            original_id=img_id,
            original_url=f"{ZIP_URL}#{part}/{inner}",
            datensatz_url=DATASET_URL,
            lizenz="CC BY 4.0", lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"],
            urheber=URHEBER, namensnennung=nn, zitation=ZITATION,
            bearbeitung=bearb, hinweise=hinweise, geprueft=a["geprueft"],
            vielfalt=a["vielfalt"],
            achtung=f"{a['achtung_teile']} erkennbar – vor Nutzung verpixeln",
        )
        print("ok (verpixeln)", img_id, r["diagnostic"], r["region"], bearb[:40])


def cmd_verpixeln():
    df = load_meta().set_index("img_id")
    index = json.loads((RAW / "part_index.json").read_text())
    man = kt.Manifest(KEY)
    _eintraege_verpixeln(man, df, index)
    print(len(man.entries()), "Einträge in", man.path)


# =========================================================================================
# VIELFALT 15.12.2026 – weitere Patient:innen je Klasse, nur ohne Gesichtsanteile
# -----------------------------------------------------------------------------------------
# Nur Rumpf/Extremitäten (keine Regionen FACE/EAR/LIP/NOSE/SCALP/NECK), nur Erwachsene, nur Patient:innen,
# die noch nicht im Archiv sind (patient_id), ein Bild je Patient:in; bevorzugt biopsiert; gestreut nach
# Geschlecht/Region. Damit nur EIN Teilarchiv (~1,2 GB, danach gelöscht) gestreamt werden muss, stammen alle
# Kandidaten aus imgs_part_1.zip. Bestehende Einträge bleiben unverändert; bei der AUSWAHL wird nur „vielfalt“ ergänzt.
#   python3 -I PAD-UFES-20.py vielfalt_kandidaten  -> _intern/vf_kontakt_<n>.jpg (≤ 12 Kacheln à 300 px, ID je Kachel)
#   python3 -I PAD-UFES-20.py vielfalt             -> VF_AUSWAHL ins Staging + manifest.jsonl, VF_BESTAND ergänzen
VF_N = {"MEL": 4, "BCC": 4, "SCC": 4, "ACK": 4, "NEV": 4, "SEK": 4}


def cmd_vielfalt_kandidaten():
    df = load_meta()
    index = json.loads((RAW / "part_index.json").read_text())
    bestand = {f"PAT_{a['id']}.png" for a in AUSWAHL + AUSWAHL_VERPIXELN}
    pats = set(df[df.img_id.isin(bestand)].patient_id)
    d = df[~df.region.isin(REGIONEN_GESICHT + ["NECK"]) & ~df.patient_id.isin(pats) & (df.age >= 18)
           & df.gender.notna() & df.img_id.map(lambda i: index.get(i, "").startswith(PARTS[0]))]
    d = d.sort_values("img_id").drop_duplicates("patient_id")
    picks = []
    for dx, n in VF_N.items():
        g = d[d.diagnostic == dx]
        g = (g[g.biopsed] if g.biopsed.sum() >= n else g).sample(frac=1.0, random_state=1512)
        wahl, gesehen = [], set()
        for runde in (0, 1):
            for r in g.to_dict("records"):
                k = (r["gender"], r["region"])
                if len(wahl) >= n or r in wahl or (runde == 0 and k in gesehen):
                    continue
                wahl.append(r); gesehen.add(k)
        picks += wahl
    pd.DataFrame(picks).to_csv(RAW / "vielfalt_kandidaten.csv", index=False)
    extract({r["img_id"] for r in picks})
    for k in range(0, len(picks), 12):
        teil = picks[k:k + 12]
        kt.contact_sheet([KAND / r["img_id"] for r in teil], INTERN / f"vf_kontakt_{k // 12 + 1}.jpg", cols=4, cell=300,
                         labels=[f"{r['diagnostic']} {r['img_id'][4:-4]} {r['gender'][0]}{r['age']} {r['region'][:7]} "
                                 f"F{r['fitspatrick']}" for r in teil])
    print(len(picks), "Kandidaten")


_FOTO = "Smartphone-Nahfoto ohne Dermatoskop. "
VF_AUSWAHL = [  # nach Kontaktbogen-Sichtung (_intern/vf_kontakt_1/2.jpg); verworfen: 486_929_274 (unscharf),
    # 323_686_356/537_1014_452/400_801_376/579_1099_551 (Befund unklar), 87_133_159 (Brustregion/Dekolleté-Falte)
    dict(id="115_1138_870", befund_kurz="Melanom-Ruecken-lichtgeschaedigt", fachgebiet=FACH_MALIGNE,
         titel="Kleines, unregelmäßiges Melanom am Rücken auf lichtgeschädigter Haut",
         beschreibung=_FOTO + ("Rötlich-braune, lichtgeschädigte Rückenhaut mit vielen kleinen Pigmentflecken. Bildmittig eine "
                               "kleine, asymmetrische, unregelmäßig begrenzte Läsion, zentral dunkelbraun bis schwarz verdichtet, "
                               "randlich hellbraun auslaufend. Geringe Bildauflösung."),
         lernhinweise=("Inmitten vieler Lentigines fällt das Melanom als „hässliches Entlein“ auf: dunkler, unregelmäßiger, "
                       "mehrfarbig. Der Rücken ist bei Männern die häufigste Melanomlokalisation."),
         vielfalt="Mann, 70 Jahre, Fitzpatrick II, Rücken: kleines Melanom auf lichtgeschädigter Haut (Bestand: Frauen 54–71 Jahre)."),
    dict(id="70_107_155", befund_kurz="Melanom-knotig-Oberschenkel", fachgebiet=FACH_MALIGNE,
         titel="Knotiges Melanom am Oberschenkel mit Blutungspunkt",
         beschreibung=_FOTO + ("Großer, asymmetrischer, erhabener Tumor mit blauschwarzen und grauen Anteilen; rechts ein "
                               "rot glänzender Blutungspunkt (Erosion). Ringförmige blaue Hautmarkierung (OP-Planung) um die Läsion."),
         lernhinweise=("Erhabene blauschwarze Knoten mit Blutung zeigen ein fortgeschrittenes, dickes Melanom an (EFG-Regel: "
                       "elevated, firm, growing). Prognostisch entscheidend ist die Tumordicke nach Breslow."),
         vielfalt="Mann, 67 Jahre, Oberschenkel: fortgeschrittene, knotige Form mit Blutung – Gegenstück zu flachen Melanomen.",
         hinweise="Blaue präoperative Hautmarkierung im Bild."),
    dict(id="262_402_14", befund_kurz="Melanom-Regression-Arm", fachgebiet=FACH_MALIGNE,
         titel="Melanom am Arm mit Regressionszone",
         beschreibung=_FOTO + ("Unregelmäßig begrenzte, flache Läsion mit großem rosa-weißlichem Areal (Regression) und "
                               "randständigen dunkelbraunen bis blaugrauen Flecken; leicht glänzende Oberfläche."),
         lernhinweise=("Weiß-rosa Regressionsareale neben blaugrauen und braunen Flecken sprechen für ein Melanom mit teilweiser "
                       "Rückbildung; die ursprüngliche Ausdehnung ist dann schwer abschätzbar. DD seborrhoische Keratose, "
                       "pigmentiertes BCC."),
         vielfalt="Jüngste Melanom-Patientin (41 Jahre), Arm: mehrfarbige Läsion mit Regression."),
    dict(id="63_1075_331", befund_kurz="Basalzellkarzinom-nodulaer-Brust", fachgebiet=FACH_MALIGNE,
         titel="Noduläres Basalzellkarzinom an der Brust einer jungen Frau",
         beschreibung=_FOTO + ("Ovaler, erhabener, glasig-glänzender, rosa bis hautfarbener Knoten mit perlmuttartigem Randwall, "
                               "feinen Teleangiektasien und kleinen dunklen Krusten am unteren Rand; umgebende Haut hell."),
         lernhinweise=("Glasiger, perlmuttartiger Knoten mit Teleangiektasien = klassisches noduläres BCC; auch bei jüngeren "
                       "Menschen mit heller Haut und starker UV-Exposition. Lokal destruierend, Metastasen extrem selten."),
         vielfalt="Frau, 36 Jahre – jüngste BCC-Patientin im Archiv –, Brust."),
    dict(id="97_151_503", befund_kurz="Basalzellkarzinom-erosiv-Brust", fachgebiet=FACH_MALIGNE,
         titel="Basalzellkarzinom an der Brust – rote Plaque mit Erosionen und Krusten",
         beschreibung=_FOTO + ("Unscharf begrenzte, kräftig rote Plaque mit mehreren kleinen Erosionen und gelblich-weißen "
                               "Krusten; einzelne Haare, Umgebung gerötet und lichtgeschädigt."),
         lernhinweise=("Rote, leicht schuppende Plaques mit kleinen Erosionen am Rumpf entsprechen oft einem superfiziellen BCC – "
                       "DD Ekzem, Psoriasis, Morbus Bowen. Therapie auch topisch (Imiquimod) oder photodynamisch möglich."),
         vielfalt="Mann, 47 Jahre, Brust: flächige, erosiv-krustige Form (Bildeindruck superfiziell).",
         hinweise="Subtyp im Datensatz nicht angegeben; „superfiziell“ ist Bildeindruck."),
    dict(id="467_904_235", befund_kurz="Basalzellkarzinom-klein-Ruecken", fachgebiet=FACH_MALIGNE,
         titel="Kleines Basalzellkarzinom am Rücken mit Randwall und zentraler Erosion",
         beschreibung=_FOTO + ("Kleine, ovale, rosa Plaque mit leicht erhabenem, perlmuttartigem Rand und zentraler Erosion mit "
                               "feiner Kruste; umgebende Haut hell."),
         lernhinweise=("Perlschnurartiger Randwall mit zentraler Einsenkung/Erosion ist typisch für das BCC (fortgeschritten: "
                       "Ulcus rodens). Am Rücken werden kleine BCC oft lange übersehen."),
         vielfalt="Frau, 46 Jahre, Rücken: kleine Läsion mit Randwall – früheres Stadium als die ulzerierte Bestandsform."),
    dict(id="365_750_854", befund_kurz="Plattenepithelkarzinom-Ruecken-Kruste", fachgebiet=FACH_MALIGNE,
         titel="Plattenepithelkarzinom am Rücken mit gelblicher Hornauflage",
         beschreibung=_FOTO + ("Rötliche, unregelmäßig begrenzte Plaque mit zentraler gelblicher, festhaftender Keratin- bzw. "
                               "Krustenauflage und erosivem Rand; Umgebung bräunlich, lichtgeschädigt."),
         lernhinweise=("Hyperkeratose, Krusten und Erosionen auf geröteter Basis sind typisch; Wachstum und Schmerz sprechen gegen "
                       "eine AK. Metastasierungsrisiko v. a. bei Dicke > 6 mm, Immunsuppression, Lippe/Ohr."),
         vielfalt="Mann, 70 Jahre, Rücken (lichtexponierter Rumpf): krustig-keratotische Plaque."),
    dict(id="164_255_119", befund_kurz="Plattenepithelkarzinom-Oberschenkel-Plaque", fachgebiet=FACH_MALIGNE,
         titel="Plattenepithelkarzinom am Oberschenkel als rote, schuppende Plaque",
         beschreibung=_FOTO + ("Rote, unscharf begrenzte, flach erhabene Plaque mit feiner Schuppung und kleinen Erosionen; "
                               "umgebende Haut faltig-atroph mit glänzender Oberfläche."),
         lernhinweise=("Flache, rote, schuppende Plaques können einem Morbus Bowen oder einem frühinvasiven SCC entsprechen – "
                       "nur die Histologie unterscheidet. DD Ekzem, Psoriasis, superfizielles BCC."),
         vielfalt="Frau, 77 Jahre, Oberschenkel: flache, erythematosquamöse Form an wenig lichtexponierter Stelle."),
    dict(id="126_190_376", befund_kurz="Aktinische-Keratose-Brust", fachgebiet=FACH_AK,
         titel="Aktinische Keratose an der Brust – gerötete Papel mit Hornkruste",
         beschreibung=_FOTO + ("Kleine, gerötete Papel mit zentraler gelblicher Kruste bzw. Hornauflage und umgebendem Erythem; "
                               "feine weiße Schuppen am Rand."),
         lernhinweise=("AK: raue, rote, schuppende Papeln an lichtexponierter Haut, oft besser tast- als sichtbar "
                       "(„Sandpapier“). Bei Fitzpatrick I besonders häufig; bei multiplen Herden Feldtherapie."),
         vielfalt="Mann, 48 Jahre, sehr heller Hauttyp (I), Brust: deutlich jünger als die Bestandsfälle (71–78 Jahre)."),
    dict(id="104_1754_276", befund_kurz="Aktinische-Keratose-hypertroph-Arm", fachgebiet=FACH_AK,
         titel="Hypertrophe aktinische Keratose am Arm",
         beschreibung=_FOTO + ("Rosafarbene, unscharf begrenzte Fläche mit dicker, weißlich-gelber, festhaftender Hornauflage im "
                               "Zentrum; Umgebung mit Lentigines (lichtgeschädigte Haut)."),
         lernhinweise=("Hypertrophe AK sind klinisch nicht sicher von einem beginnenden Plattenepithelkarzinom abzugrenzen; bei "
                       "Induration, Schmerz oder raschem Wachstum biopsieren."),
         vielfalt="Frau, 79 Jahre, Arm: dicke Hornauflage wie bei der hypertrophen Bestands-AK, aber andere Patientin und Region."),
    dict(id="202_308_692", befund_kurz="Aktinische-Keratose-Unterarm-markiert", fachgebiet=FACH_AK,
         titel="Flache aktinische Keratose am Unterarm",
         beschreibung=_FOTO + ("Innerhalb einer kreisförmigen violetten Hautmarkierung eine unscharf begrenzte rote Makula bzw. "
                               "flache Papel mit zentralem dunkelrotem Punkt und feiner Schuppung; umgebende Haut hell."),
         lernhinweise=("Flache, erythematöse AK sind oft unscheinbar; die Diagnose stützt sich auf Rauigkeit, Lichtschaden der "
                       "Umgebung und Dermatoskopie (Erdbeermuster). Die Markierung kennzeichnet die Biopsie-/Exzisionsstelle."),
         vielfalt="Frau, 77 Jahre, Fitzpatrick III, Unterarm: flache, rote Form.",
         hinweise="Violette Hautmarkierung im Bild."),
    dict(id="29_40_561", befund_kurz="Naevus-Ruecken-gleichmaessig", fachgebiet=FACH_BENIGNE,
         titel="Melanozytärer Nävus am Rücken – gleichmäßig braun, scharf begrenzt",
         beschreibung=_FOTO + ("Ovaler, scharf begrenzter, gleichmäßig mittelbrauner, leicht erhabener Nävus mit glatter "
                               "Oberfläche; ringsum eine ovale violette Hautmarkierung."),
         lernhinweise=("Symmetrie, gleichmäßige Farbe und scharfe Begrenzung sprechen für einen gutartigen Nävus – gutes "
                       "Vergleichsbild zur ABCDE-Regel. Die Markierung zeigt die geplante Exzision."),
         vielfalt="Frau, 41 Jahre, Rücken: lehrbuchartig regelmäßiger Nävus (Bestand: akral, blaugrau, junge Frau).",
         hinweise="Violette Hautmarkierung im Bild."),
    dict(id="341_715_180", befund_kurz="Naevus-blaugrau-Hand", fachgebiet=FACH_BENIGNE,
         titel="Blaugraue Pigmentierung (Nävus) an der Hand bei mittlerem Hauttyp",
         beschreibung=_FOTO + ("Auf gelblich-brauner, deutlich gefelderter Haut der Hand eine unscharf begrenzte, blaugraue, "
                               "flache Pigmentierung ohne Erhabenheit."),
         lernhinweise=("Blaugraue Farbe entsteht durch Melanin in der tiefen Dermis (Tyndall-Effekt), z. B. beim blauen Nävus. "
                       "An Händen und Füßen sind Melanome bei dunklerem Hauttyp relativ häufig (akrolentiginös) – neue oder "
                       "sich verändernde Flecken dort abklären."),
         vielfalt="Frau, 27 Jahre, Fitzpatrick IV, Hand: blaugraue akrale Pigmentierung."),
    dict(id="373_2598_235", befund_kurz="Seborrhoische-Keratose-warzig-Unterarm", fachgebiet=FACH_BENIGNE,
         titel="Seborrhoische Keratose am Unterarm – „aufgeklebte“ warzige Papel",
         beschreibung=_FOTO + ("Erhabene, scharf begrenzte, bräunlich-graue Papel mit zerklüfteter, warzig-höckriger Oberfläche, "
                               "die der Haut wie aufgeklebt wirkt; umgebende Haut behaart, rötlich-braun."),
         lernhinweise=("Typisch ist das „Stuck-on“-Aussehen mit warziger Oberfläche; seborrhoische Keratosen sind harmlos und "
                       "ab 50 Jahren häufig. Plötzliches Auftreten vieler SK (Leser-Trélat-Zeichen) kann paraneoplastisch sein."),
         vielfalt="Ältester SK-Patient (Mann, 80 Jahre), Fitzpatrick IV, Unterarm: erhabene, warzige Form (Bestand: Frauen, flachere Formen)."),
    dict(id="90_219_648", befund_kurz="Seborrhoische-Keratose-flach-Oberschenkel", fachgebiet=FACH_BENIGNE,
         titel="Flache seborrhoische Keratose am Oberschenkel",
         beschreibung=_FOTO + ("Flache, leicht erhabene, hellbraune, ovale Plaque mit rauer, feinkörniger Oberfläche und scharfer "
                               "Begrenzung; umgebende Haut mit einzelnen Pigmentflecken."),
         lernhinweise=("Flache, hellbraune SK können einer Lentigo solaris oder einem Melanoma in situ ähneln; raue Oberfläche "
                       "und scharfe Begrenzung helfen, Dermatoskopie (milienartige Zysten, Furchen) sichert."),
         vielfalt="Frau, 74 Jahre, Oberschenkel: flache, hellbraune Frühform – Gegenstück zur warzigen SK."),
]

VF_BESTAND = {  # img_id -> Feld „vielfalt“ der bestehenden AUSWAHL-Einträge
    "PAT_340_714_314.png": "Frau, 54 Jahre, Fitzpatrick IV: blauschwarzes, erhabenes Melanom.",
    "PAT_746_1407_708.png": "Typischer Fall: mehrfarbiges Melanom; Frau, 71 Jahre, Fitzpatrick III.",
    "PAT_614_1166_885.png": "Frau, 56 Jahre, Fitzpatrick III: flaches Melanom.",
    "PAT_567_1078_978.png": "Mann, 44 Jahre, Fitzpatrick I: ulzeriertes Basalzellkarzinom.",
    "PAT_264_405_118.png": "Typischer Fall: noduläres Basalzellkarzinom; Frau, 83 Jahre, Fitzpatrick II.",
    "PAT_994_1866_730.png": "Frau, 52 Jahre, Fitzpatrick III: flaches Basalzellkarzinom.",
    "PAT_219_336_376.png": "Typischer Fall: verhornendes Plattenepithelkarzinom; Frau, 85 Jahre, Fitzpatrick II.",
    "PAT_630_1196_710.png": "Mann, 63 Jahre, Fitzpatrick II: knotiges Plattenepithelkarzinom.",
    "PAT_338_710_319.png": "Frau, 81 Jahre, Fitzpatrick I: flach-schuppendes Plattenepithelkarzinom.",
    "PAT_983_1854_274.png": "Frau, 78 Jahre, Fitzpatrick II: hypertrophe aktinische Keratose.",
    "PAT_961_1818_992.png": "Mann, 71 Jahre, Fitzpatrick IV: plaqueförmige aktinische Keratose.",
    "PAT_457_890_255.png": "Typischer Fall: aktinische Keratose; Frau, 77 Jahre, Fitzpatrick II.",
    "PAT_627_1188_503.png": "Typischer melanozytärer Nävus; Frau, 32 Jahre, Fitzpatrick II.",
    "PAT_897_1704_988.png": "Frau, 49 Jahre, Fitzpatrick II: akraler Nävus.",
    "PAT_403_804_994.png": "Mann, 58 Jahre, Fitzpatrick IV: blaugrauer Nävus.",
    "PAT_650_3858_329.png": "Typischer Fall: seborrhoische Keratose (klinische Diagnose); Frau, 73 Jahre, Fitzpatrick II.",
    "PAT_649_1233_229.png": "Frau, 67 Jahre, Fitzpatrick VI: seborrhoische Keratose auf sehr dunkler Haut.",
    "PAT_616_1169_3.png": "Frau, 52 Jahre, Fitzpatrick IV: kleine, dunkle seborrhoische Keratose.",
}


def cmd_vielfalt():
    df = load_meta().set_index("img_id")
    index = json.loads((RAW / "part_index.json").read_text())
    man = kt.Manifest(KEY)
    for a in VF_AUSWAHL:
        img_id = f"PAT_{a['id']}.png"
        r = df.loc[img_id]
        dst, bearb = prepare(img_id)
        biopsiert = bool(r["biopsed"])
        diagnose = DIAGNOSE_DE[r["diagnostic"]] + (" (histologisch gesichert)" if biopsiert
                                                    else " (klinische Diagnose, nicht biopsiert)")
        sicherung = ("Diagnose histopathologisch gesichert (biopsed = True)." if biopsiert
                     else "Diagnose klinisch gestellt, nicht biopsiert (biopsed = False).")
        hinweise = " ".join(x for x in (
            a.get("hinweise", ""), sicherung, _klinik(r),
            "Smartphone-Foto ohne Maßstab; Schärfe, Ausleuchtung und Farbwiedergabe variieren je nach Gerät.",
            f"Bild liegt im inneren Archiv {index[img_id].split('#')[0]} des Mendeley-Gesamtarchivs.",
            "Lizenz CC BY 4.0 laut Mendeley-Data-API (Feld data_licence) verifiziert.") if x)
        nn = "Bild: Pacheco et al., PAD-UFES-20, Mendeley Data (2020), CC BY 4.0" + (", bearbeitet" if bearb != "unverändert" else "")
        part, inner = index[img_id].split("#", 1)
        man.add(
            staging_datei=str(dst), fachgebiet=a["fachgebiet"],
            modalitaet="Klinisches Foto mit Smartphone-Kamera, Nahaufnahme der Läsion ohne Dermatoskop",
            modalitaet_kurz="Hautfoto", koerperregion=KOERPER_DE.get(r["region"], REGION_DE.get(r["region"], r["region"])),
            befund_kurz=a["befund_kurz"], titel=a["titel"], diagnose=diagnose,
            beschreibung=a["beschreibung"], lernhinweise=a["lernhinweise"],
            patient=_patient(r), label_original=_label(r.to_dict() | {"img_id": img_id}), original_id=img_id,
            original_url=f"{ZIP_URL}#{part}/{inner}", datensatz_url=DATASET_URL,
            lizenz="CC BY 4.0", lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"], urheber=URHEBER, namensnennung=nn,
            zitation=ZITATION, bearbeitung=bearb, hinweise=hinweise,
            geprueft="Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen", vielfalt=a["vielfalt"],
        )
        print("ok", img_id, r["diagnostic"], bearb[:50])
    rows = man.entries()  # nur Feld „vielfalt“ der bestehenden Einträge setzen (Reihenfolge bleibt)
    for e in rows:
        if e["original_id"] in VF_BESTAND:
            e["vielfalt"] = VF_BESTAND[e["original_id"]]
    man.path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rows), encoding="utf-8")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "staging"
    if cmd == "kandidaten":
        cmd_kandidaten()
    elif cmd == "kandidaten_verpixeln":
        cmd_kandidaten_verpixeln()
    elif cmd == "verpixeln":
        cmd_verpixeln()
    elif cmd == "vorbereiten":  # nur Bilddateien (zur Sichtung), ohne Manifest
        for i in sys.argv[2:]:
            print(i, prepare(f"PAT_{i}.png")[1])
    elif cmd == "staging":
        cmd_staging()
        cmd_vielfalt()  # VIELFALT 15.12.2026 wieder anhängen
    elif cmd == "vielfalt_kandidaten":
        cmd_vielfalt_kandidaten()
    elif cmd == "vielfalt":
        cmd_vielfalt()
