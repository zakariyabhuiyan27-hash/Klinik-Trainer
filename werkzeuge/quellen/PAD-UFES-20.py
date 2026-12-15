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
    keep = {f"PAT_{a['id']}" for a in AUSWAHL + AUSWAHL_VERPIXELN}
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
# Lippe, Nase und Kopfhaut aufgenommen, die oben (finale Auswahl) nur wegen erkennbarer
# Gesichtsanteile ausgeschlossen wurden. Die Nutzerin/der Nutzer verpixelt die Gesichtsanteile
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


AUSWAHL_VERPIXELN: list[dict] = []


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
            f"ACHTUNG – vor Nutzung verpixeln: {a['achtung_teile']} erkennbar. Das Bild wurde nur wegen "
            "dieser Gesichtsanteile bisher ausgeschlossen und auf ausdrücklichen Wunsch mit diesem Vermerk "
            "aufgenommen. Datenschutz: Die Fotos stammen von Patient:innen mit Einwilligung (Ethikvotum UFES "
            "Nr. 500002/478, Plattform Brasil); CC BY 4.0 lizenziert keine Persönlichkeits-, Bild- oder "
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
