"""SCIN – Skin Condition Image Network (Google Research / Stanford Medicine), SCIN Data Use License.

Herkunft der Bilder
-------------------
Repository (Doku, Lizenz):  https://github.com/google-research-datasets/scin
Daten: öffentlicher Google-Cloud-Storage-Bucket ``dx-scin-public-data``
    Liste:  https://storage.googleapis.com/storage/v1/b/dx-scin-public-data/o?prefix=dataset/&delimiter=/
    Dateien: https://storage.googleapis.com/dx-scin-public-data/<objekt>
    dataset/scin_cases.csv   – Fälle mit Selbstauskunft (Alter, Geschlecht, Hauttyp, Symptome, Bildpfade)
    dataset/scin_labels.csv  – Dermatolog:innen-Labels (Differenzialdiagnosen mit Konfidenz 1–5,
                               weighted_skin_condition_label, Fitzpatrick-Schätzung, Monk Skin Tone)
    dataset/images/<id>.png  – Bilder (bis zu 3 je Fall)

Lizenz: SCIN Data Use License (https://github.com/google-research-datasets/scin/blob/main/LICENSE),
vollständig gelesen. Section 2(a)(1): weltweite, gebührenfreie, unwiderrufliche Lizenz, das Material
zu vervielfältigen und zu teilen sowie bearbeitetes Material herzustellen und zu teilen – ohne
Einschränkung auf nicht-kommerzielle Nutzung. Bedingungen (Section 3): Namensnennung inkl. Hinweis
auf die SCIN-Lizenz, Gewährleistungsausschluss und Link; Bearbeitungen kenntlich machen;
Re-Identifizierungsversuche verboten (3(b)). Persönlichkeits-/Datenschutzrechte sind nicht
mitlizenziert (2(b)(1)) -> besonders strenge Sichtung (keine Gesichter, Tattoos, Schmuck,
Hintergründe, Kleidung mit Aufdruck o. ä.).

Aufruf (immer mit -I, da heruntergeladene Daten nicht vertrauenswürdig sind):
    python3 -I SCIN.py kandidaten          # CSVs laden, Kandidaten wählen, Bilder laden, Kontaktbögen
    python3 -I SCIN.py vorbereiten <case_id>:<n> ...   # einzelne Bilder zur Sichtung nach Staging
    python3 -I SCIN.py staging             # finale Auswahl (AUSWAHL unten) -> Staging + manifest.jsonl
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401,E702

import ast
import json
import random
import shutil
from pathlib import Path

import pandas as pd
from PIL import Image

KEY = "SCIN"
BUCKET = "https://storage.googleapis.com/dx-scin-public-data/"
LIZENZ_URL = "https://github.com/google-research-datasets/scin/blob/main/LICENSE"
REPO_URL = "https://github.com/google-research-datasets/scin"
DOI_URL = "https://doi.org/10.5281/zenodo.10819503"

RAW = kt.raw_dir(KEY)
IMG = RAW / "images"
STAGING = kt.staging_dir(KEY)
INTERN = STAGING / "_intern"

ZITATION = ("Ward A, Li J, Wang J, Lakshminarasimhan S, Carrick A, Campana B, Hartford J, Sreenivasaiah PK, "
            "Tiyasirisokchai T, Virmani S, Wong R, Matias Y, Corrado GS, Webster DR, Smith MA, Siegel D, Lin S, Ko J, "
            "Karthikesalingam A, Semturs C, Rao P. Creating an Empirical Dermatology Dataset Through "
            "Crowdsourcing With Web Search Advertisements. JAMA Netw Open 2024;7(11):e2446615. "
            "doi:10.1001/jamanetworkopen.2024.46615. Datensatz: SCIN (Skin Condition Image Network), "
            "Google Research, https://github.com/google-research-datasets/scin, doi:10.5281/zenodo.10819503")
URHEBER = ("SCIN-Projekt, Google Research (in Zusammenarbeit mit Ärzt:innen der Stanford Medicine); "
           "Foto von einer anonymen, freiwillig spendenden Person aufgenommen")

# Häufige, gut erkennbare Krankheitsbilder (Namen wie in weighted_skin_condition_label)
ZIEL = [
    "Allergic Contact Dermatitis", "Eczema", "Urticaria", "Psoriasis", "Tinea", "Herpes Zoster",
    "Impetigo", "Acne", "Insect Bite", "Pityriasis rosea", "Folliculitis", "Scabies",
    "Seborrheic Dermatitis", "Herpes Simplex", "Tinea Versicolor", "Molluscum Contagiosum",
    "Varicella", "Lichen planus/lichenoid eruption", "Stasis Dermatitis", "Irritant Contact Dermatitis",
    "Pigmented purpuric eruption", "Erythema multiforme", "Intertrigo", "Keratosis pilaris",
    "Leukocytoclastic Vasculitis", "Vitiligo", "Drug Rash", "Viral Exanthem", "Granuloma annulare",
    "Prurigo nodularis", "Hidradenitis", "Cellulitis", "Abscess", "Miliaria", "Lichen Simplex Chronicus",
]


# --------------------------------------------------------------------------- Metadaten
def load_tables() -> pd.DataFrame:
    for name in ("scin_cases.csv", "scin_labels.csv", "scin_app_questions.csv", "scin_label_questions.csv"):
        kt.download(BUCKET + "dataset/" + name, RAW / name)
    cases = pd.read_csv(RAW / "scin_cases.csv", dtype={"case_id": str})
    labels = pd.read_csv(RAW / "scin_labels.csv", dtype={"case_id": str})
    return cases.merge(labels, on="case_id", how="inner")


def _parse(v):
    if isinstance(v, str) and v.strip():
        try:
            return ast.literal_eval(v)  # nur Literale (Listen/Dicts), kein Code
        except (ValueError, SyntaxError):
            return None
    return None


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["wlabel"] = df["weighted_skin_condition_label"].map(_parse)
    df["top"] = df["wlabel"].map(lambda d: max(d, key=d.get) if isinstance(d, dict) and d else None)
    df["top_w"] = df["wlabel"].map(lambda d: max(d.values()) if isinstance(d, dict) and d else 0.0)
    # Spaltenname im CSV lautet ..._on_label_name (in dataset_schema.md: ..._label_name)
    df["names"] = df["dermatologist_skin_condition_on_label_name"].map(_parse)
    df["confs"] = df["dermatologist_skin_condition_confidence"].map(_parse)
    df["max_conf"] = df["confs"].map(lambda c: max(c) if isinstance(c, list) and c else 0)
    grad = [f"dermatologist_gradable_for_skin_condition_{k}" for k in (1, 2, 3)]
    df["n_labeler"] = df[grad].notna().sum(axis=1)
    df["all_gradable"] = df[grad].apply(
        lambda r: all(str(v).startswith("DEFAULT_YES") for v in r if isinstance(v, str)) and r.notna().any(), axis=1)
    fst = [f"dermatologist_fitzpatrick_skin_type_label_{k}" for k in (1, 2, 3)]
    df["fst_derm"] = df[fst].apply(lambda r: [str(v) for v in r if isinstance(v, str)], axis=1)
    df["fst"] = df.apply(fst_num, axis=1)
    df["monk"] = df[["monk_skin_tone_label_us", "monk_skin_tone_label_india"]].mean(axis=1)
    return df


def fst_num(row) -> float | None:
    """Mittelwert der Dermatolog:innen-Fitzpatrick-Schätzungen (FST1..FST6)."""
    vals = [int(s[-1]) for s in row["fst_derm"] if s.startswith("FST") and s[-1].isdigit()]
    return sum(vals) / len(vals) if vals else None


def image_paths(row) -> list[tuple[int, str, str]]:
    out = []
    for n in (1, 2, 3):
        p = row.get(f"image_{n}_path")
        if isinstance(p, str) and p:
            out.append((n, p, str(row.get(f"image_{n}_shot_type", ""))))
    return out


def local_image(path: str) -> Path:
    return IMG / Path(path).name  # nur Basisname -> kein Pfad-Traversal


def fetch(path: str) -> Path:
    return kt.download(BUCKET + path, local_image(path))


# Körperstellen, die aus Datenschutz-/Würdegründen von vornherein ausgeschlossen werden
AUSSCHLUSS_KOERPER = ["body_parts_head_or_neck", "body_parts_genitalia_or_groin", "body_parts_buttocks"]


def _ja(series: pd.Series) -> pd.Series:
    return series.astype(str).str.upper().isin(["YES", "TRUE"])


def cmd_kandidaten(pro_gruppe: int = 3):
    df = enrich(load_tables())
    df = df[df.top.isin(ZIEL) & df.all_gradable]
    df = df[~df[AUSSCHLUSS_KOERPER].apply(_ja).any(axis=1)]
    dunkel_maske = (df.fst >= 4.5) | (df.monk >= 6)
    # helle/mittlere Hauttypen: strenge Label-Kriterien; dunkle Hauttypen (FST V–VI bzw. Monk >= 6) sind
    # seltener -> etwas gelockert (Hauptdiagnose >= 50 % Gewicht, Konfidenz >= 3)
    hell = df[~dunkel_maske & (df.top_w >= 0.6) & (df.max_conf >= 4)]
    dunkel = df[dunkel_maske & (df.top_w >= 0.5) & (df.max_conf >= 3)]
    kand = []
    for pool in (dunkel, hell):
        for cond, g in pool.groupby("top"):
            g = g.sample(frac=1.0, random_state=7).sort_values(["top_w", "max_conf", "n_labeler"], ascending=False)
            for r in g.head(pro_gruppe).to_dict("records"):
                bilder = image_paths(r)
                nah = [b for b in bilder if b[2] == "CLOSE_UP"] or [b for b in bilder if b[2] == "AT_AN_ANGLE"]
                for n, p, shot in nah[:1]:  # je Fall ein Bild, Nahaufnahme bevorzugt
                    kand.append(dict(case_id=r["case_id"], n=n, path=p, shot=shot, cond=cond, top_w=r["top_w"],
                                     max_conf=r["max_conf"], fst=r["fst"], monk=r["monk"]))
    pd.DataFrame(kand).to_csv(RAW / "kandidaten.csv", index=False)
    print(len(kand), "Kandidatenbilder", flush=True)
    for k in kand:
        fetch(k["path"])
    INTERN.mkdir(parents=True, exist_ok=True)
    by = {}
    for k in kand:
        by.setdefault(k["cond"], []).append(k)
    for cond, ks in by.items():
        paths = [local_image(k["path"]) for k in ks]
        labels = [f"{k['case_id'][-5:]}:{k['n']} FST{(k['fst'] or 0):.1f} M{(k['monk'] or 0):.0f} w{k['top_w']:.2f}"
                  for k in ks]
        kt.contact_sheet(paths, INTERN / f"kontakt_{kt.slug(cond, 30)}.jpg", cols=3, cell=360, labels=labels)


# --------------------------------------------------------------------------- Vorbereitung
def prepare(case_id: str, n: int, path: str):
    """Bild nach Staging. Rückgabe (Pfad, bearbeitung). RGB-PNG ohne Text-Chunks <= 2048 px: Byte-Kopie."""
    src = fetch(path)
    with Image.open(src) as im:
        im.load()
        w, h = im.size
        dst_png = STAGING / f"SCIN_{case_id}_bild{n}.png"
        if im.format == "PNG" and im.mode == "RGB" and max(w, h) <= 2048 and not im.info:
            shutil.copyfile(src, dst_png)
            return dst_png, "unverändert"
        if max(w, h) > 2048:
            dst = STAGING / f"SCIN_{case_id}_bild{n}.jpg"
            im2 = kt.fit_max(im.convert("RGB"), 2048)
            im2.save(dst, format="JPEG", quality=92)
            return dst, (f"proportional verkleinert von {w}×{h} px auf {im2.width}×{im2.height} px "
                         f"(längste Seite 2048 px), als JPEG Qualität 92 gespeichert")
        im.convert("RGB").save(dst_png, format="PNG", optimize=True)
        return dst_png, "Pixel unverändert; verlustfrei als RGB-PNG ohne Metadaten neu gespeichert"


# --------------------------------------------------------------------------- finale Auswahl
# Alle Kandidaten über Kontaktbögen und JEDES gewählte Bild einzeln (Read-Tool) gesichtet.
# Bewusst NICHT verwendet (Persönlichkeitsrechte/Würde, streng ausgelegt):
#   - Gesichter/Gesichtsteile, Bart, Ohr, Haaransatz: alle Akne-, Seborrhoische-Dermatitis-Kandidaten,
#     22232 (Drug Rash, Ohr), 38389/26903 (Irritant CD, Kinn/Gesicht), 17847 (KP, Kopf/Haar)
#   - Tattoo: 99915 (Granuloma anulare, Handgelenk-Tattoo)
#   - Schmuck: 93459 (Bauchnabel-Piercing), 76717 (Ehering), 66556 (Armbanduhr), 34260 (Fußkettchen)
#   - Kinder/Säuglinge oder Kinderkleidung/-umgebung: 85850 (Säugling, Ohr), 50225 (Kinderwäsche),
#     28845 (Kinderbeine), 30311 (Spielmatten)
#   - Intimnahe Regionen (Gesäß, Leiste, Unterwäsche im Bild): 94074, 66019, 71562, 10268
#   - zu unscharf/zu unspezifisch: diverse (siehe Kontaktbögen in _intern/)
F_EKZEM = "Dermatologie; Allergologie; Allgemeinmedizin"
F_URT = "Dermatologie; Allergologie; Allgemeinmedizin; Notfallmedizin"
F_PSO = "Dermatologie; Rheumatologie; Allgemeinmedizin"
F_MYK = "Dermatologie; Infektiologie (Mykologie); Allgemeinmedizin"
F_VIR = "Dermatologie; Infektiologie; Allgemeinmedizin"
F_ALLG = "Dermatologie; Allgemeinmedizin"

AUSWAHL = [
    dict(
        case_id="2600794538114860588", n=2, befund_kurz="Kontaktekzem-allergisch-dunkle-Haut", fachgebiet=F_EKZEM,
        diagnose="Allergisches Kontaktekzem (allergische Kontaktdermatitis)", koerperregion="Arm",
        titel="Akutes allergisches Kontaktekzem am Arm bei dunkler Haut",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto des Arms bei dunkelbrauner Haut (Fitzpatrick V). Über eine "
            "größere Fläche dicht stehende, 1–2 mm kleine, hautfarbene bis leicht glänzende Papeln und "
            "Papulovesikel, die stellenweise zu einer unscharf begrenzten, rauen Fläche zusammenfließen. Die "
            "Oberfläche glänzt teilweise (Nässen), links oben eine kleine gelbliche Kruste. Eine Rötung ist "
            "auf der stark pigmentierten Haut kaum zu erkennen. Hintergrund unscharf (Möbel, Stoff)."),
        lernhinweise=(
            "Auf dunkler Haut fehlt das typische Erythem oft: Das akute Kontaktekzem zeigt sich dann als dichte, "
            "hautfarbene bis glänzende Papulovesikel mit Nässen und Krusten. Anamnese (neues Produkt, Pflanzen, "
            "Metalle) und Begrenzung auf die Kontaktstelle weisen den Weg, der Epikutantest sichert das "
            "Allergen; DD atopisches Ekzem, Skabies, Miliaria."),
        hinweise="",
    ),
    dict(
        case_id="-6776518044035331491", n=3, befund_kurz="Kontaktekzem-allergisch-linear", fachgebiet=F_EKZEM,
        diagnose="Allergisches Kontaktekzem (allergische Kontaktdermatitis)",
        koerperregion="Extremität, rundliche Gelenkregion (Körperstelle im Datensatz nicht angegeben)",
        titel="Allergisches Kontaktekzem mit streifenförmig angeordneten Bläschen",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto bei violettstichiger Beleuchtung, heller Hauttyp. Zentral "
            "ein länglicher, streifenförmiger, scharf begrenzter erythematöser Herd mit dicht gruppierten "
            "kleinen Bläschen und Erosionen; die Oberfläche nässt, seröse Tropfen laufen über die umgebende "
            "Haut ab. Um den Streifen eine diskrete, unscharf begrenzte Rötung, keine Krusten."),
        lernhinweise=(
            "Streifige (lineare) Bläschenanordnung ist typisch für Pflanzenkontakt – das Allergen (z. B. Urushiol "
            "des Giftsumachs in Nordamerika) wird beim Vorbeistreifen auf der Haut verteilt; Auslöser hier nicht "
            "angegeben. DD Phytophotodermatitis, Herpes zoster (Dermatom, Schmerz), bullöse Impetigo."),
        hinweise="Farbstich durch Raumbeleuchtung (violett).",
    ),
    dict(
        case_id="-5256429932634187395", n=3, befund_kurz="Ekzem-dunkle-Haut", fachgebiet=F_EKZEM,
        diagnose="Ekzem (ekzematöse Dermatitis)", koerperregion="Arm",
        titel="Ekzem am Arm bei dunkler Haut – Schuppung, Kratzspuren und Hyperpigmentierung",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto des Arms bei dunkelbrauner Haut (Fitzpatrick V). Mehrere "
            "unscharf begrenzte Herde mit feiner weißlicher Schuppung und leicht violett-rötlichem Farbton, "
            "dazwischen punktförmige Exkoriationen und kleine Krusten. Mittig ein dunklerer, grau-bräunlich "
            "verfärbter Bezirk (postinflammatorische Hyperpigmentierung); die Hautfelderung ist leicht vergröbert "
            "(beginnende Lichenifikation). Hintergrund unscharf (Haushaltsgegenstände)."),
        lernhinweise=(
            "Auf dunkler Haut wirkt Ekzem-Rötung violett-grau oder ist kaum sichtbar; Schuppung, Kratzspuren, "
            "Lichenifikation und postinflammatorische Hyperpigmentierung sind verlässlichere Zeichen. Die "
            "Pigmentverschiebung überdauert das Ekzem oft um Monate – wichtig für die Aufklärung."),
        hinweise="",
    ),
    dict(
        case_id="-8754678083190860015", n=1, befund_kurz="Urtikaria-dunkle-Haut", fachgebiet=F_URT,
        diagnose="Urtikaria", koerperregion="Körperstelle im Datensatz nicht angegeben (Rumpf oder Oberschenkel)",
        titel="Urtikaria bei dunkler Haut – hautfarbene Quaddeln",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto dunkelbrauner Haut (Fitzpatrick V). Zahlreiche scharf "
            "begrenzte, erhabene, hautfarbene bis etwas hellere Quaddeln unterschiedlicher Größe, teils rund und "
            "einzeln stehend, teils zu einer größeren Plaque mit betonten Follikelöffnungen (Orangenhaut-Aspekt) "
            "zusammenfließend. Kein sichtbares Erythem. Nebenbefundlich zwei kleine dunkle Flecken/Papeln; am "
            "unteren Rand blauer Stoff."),
        lernhinweise=(
            "Quaddeln sind auf dunkler Haut oft hautfarben oder heller statt rot – entscheidend sind die "
            "ödematöse Erhabenheit, die Orangenhaut-Oberfläche und die Flüchtigkeit (Einzelquaddel < 24 h). "
            "DD Insektenstiche, Urtikariavaskulitis (> 24 h, Residualpigment), Prurigo."),
        hinweise="",
    ),
    dict(
        case_id="-4584149572849454443", n=2, befund_kurz="Urtikaria", fachgebiet=F_URT,
        diagnose="Urtikaria", koerperregion="Oberschenkel und Knie",
        titel="Akute Urtikaria am Oberschenkel – konfluierende Quaddeln",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Foto des Beins (Oberschenkel bis Knie) im Freien, heller bis "
            "intermediärer Hauttyp. Zahlreiche leicht erhabene, blassrosa bis hautfarbene Quaddeln von wenigen "
            "Millimetern bis mehreren Zentimetern, die seitlich am Oberschenkel und oberhalb des Knies zu "
            "landkartenartigen Plaques zusammenfließen. Am oberen Rand Hosensaum, unten Asphalt und ein Schuh."),
        lernhinweise=(
            "Juckende, flüchtige Quaddeln, die innerhalb von Stunden wandern und konfluieren, sind typisch für die "
            "akute Urtikaria (< 6 Wochen). Auslöser (Infekte, Medikamente, Nahrungsmittel) erfragen und auf "
            "Angioödem und Anaphylaxie-Zeichen achten."),
        hinweise="",
    ),
    dict(
        case_id="-4696067359335613302", n=3, befund_kurz="Psoriasis-vulgaris", fachgebiet=F_PSO,
        diagnose="Psoriasis (Plaque-Psoriasis, Psoriasis vulgaris)",
        koerperregion="Streckseite einer Extremität (Körperstelle im Datensatz nicht angegeben)",
        titel="Plaque-Psoriasis mit silbrig-weißer Schuppung",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto der Streckseite einer Extremität, sehr heller Hauttyp "
            "(Fitzpatrick I). Großflächige, scharf begrenzte, kräftig rote, leicht erhabene Plaques mit dicker, "
            "silbrig-weißer, lamellärer Schuppung und feinen Einrissen, die zu einer polyzyklisch begrenzten "
            "Fläche zusammenfließen; rechts eine zweite Plaque. Umgebende Haut normal, fein behaart. Rechts "
            "unten eine schwarze Abdeckfläche (Anonymisierung durch das SCIN-Team), Hintergrund Fenster."),
        lernhinweise=(
            "Leitbild der Plaque-Psoriasis: scharf begrenzte, erythematöse Plaques mit silbrig-weißer Schuppung "
            "an Streckseiten. Auspitz-Phänomen, Nagel- und Gelenkbeteiligung (Psoriasis-Arthritis) prüfen; "
            "DD nummuläres Ekzem, Tinea corporis, Lichen simplex chronicus."),
        hinweise="Schwarze Abdeckfläche rechts unten stammt aus der Anonymisierung des Originaldatensatzes.",
    ),
    dict(
        case_id="159823969875349519", n=2, befund_kurz="Psoriasis-guttata", fachgebiet=F_PSO,
        diagnose="Psoriasis (klinisch Bild einer Psoriasis guttata)", koerperregion="Bein (Oberschenkel)",
        titel="Psoriasis guttata – tropfenförmige Papeln am Bein",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto des Beins bei sehr heller Haut (Fitzpatrick II). Verstreut "
            "zahlreiche tropfenförmige, 2–8 mm große, scharf begrenzte, rosa-rote Papeln und kleine Plaques, "
            "einige mit feiner weißlicher Schuppenauflage; unregelmäßige Verteilung ohne Gruppierung. Im "
            "Hintergrund gemusterter Stoff und dunkle Kleidung."),
        lernhinweise=(
            "Viele kleine, tropfenförmige, schuppende Papeln an Rumpf und Extremitäten – oft 1–3 Wochen nach "
            "einem Streptokokkeninfekt (Angina) bei jungen Menschen. Nach Infekt fragen; DD Pityriasis rosea, "
            "sekundäre Syphilis, Pityriasis lichenoides."),
        hinweise="Subtyp „guttata“ aus dem Bild abgeleitet; Datensatz-Label lautet nur „Psoriasis“.",
    ),
    dict(
        case_id="3027955585096410174", n=2, befund_kurz="Tinea-corporis", fachgebiet=F_MYK,
        diagnose="Tinea (Dermatophytose der Haut, Tinea corporis)", koerperregion="Unterschenkel",
        titel="Tinea corporis am Unterschenkel",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto des kräftig behaarten Unterschenkels, intermediärer Hauttyp "
            "(Fitzpatrick IV). Große, rundlich-ovale, scharf begrenzte, rötlich-braune Plaque mit feiner weißer "
            "Schuppung über der gesamten Fläche und kleinen Papeln, vor allem am leicht erhabenen Rand; das "
            "Zentrum ist kaum abgeblasst. Umgebende Haut unauffällig."),
        lernhinweise=(
            "Juckende, schuppende Plaque mit randbetontem, papulösem Saum: an Tinea denken und mit KOH-Präparat "
            "und Pilzkultur sichern. Vorbehandlung mit Kortison verschleiert das Bild (Tinea incognito); "
            "DD nummuläres Ekzem, Psoriasis."),
        hinweise="",
    ),
    dict(
        case_id="-4436190302260486173", n=3, befund_kurz="Tinea-corporis-dunkle-Haut", fachgebiet=F_MYK,
        diagnose="Tinea (Dermatophytose der Haut, anuläre Tinea corporis)", koerperregion="Bein",
        titel="Anuläre Tinea corporis bei dunkler Haut",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto dunkelbrauner Haut am Bein (Fitzpatrick V). Ringförmige, "
            "nach oben teilweise offene Läsion aus dicht stehenden, kleinen, hautfarbenen bis zart rosa "
            "glänzenden Papeln, die einen erhabenen Randsaum bilden; das Zentrum ist leicht hyperpigmentiert "
            "und fein schuppend. Keine Bläschen, keine Krusten."),
        lernhinweise=(
            "Auf dunkler Haut ist der aktive Tinea-Rand oft nur als hautfarbener bis rötlich-brauner Papelsaum "
            "erkennbar, das Zentrum hyperpigmentiert. Die Dermatolog:innen nannten auch Lichen planus und Ekzem "
            "– daher Pilzdiagnostik (KOH-Präparat); DD Granuloma anulare (ohne Schuppung)."),
        hinweise="Label mit mittlerer Sicherheit (Hauptdiagnose Tinea nur 55 %).",
    ),
    dict(
        case_id="-1805033066219157454", n=2, befund_kurz="Herpes-zoster", fachgebiet=F_VIR + "; Neurologie",
        diagnose="Herpes zoster (Gürtelrose)", koerperregion="Vordere Thoraxwand",
        titel="Herpes zoster am Thorax – gruppierte Bläschen in einem Dermatom",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Foto der behaarten vorderen Thoraxwand. Einseitig, von der "
            "Mittellinie nach lateral reichend, mehrere bandförmig angeordnete Gruppen klarer, praller Bläschen "
            "auf gerötetem, leicht ödematösem Grund, teils zu Plaques zusammengeflossen; die Anordnung folgt "
            "horizontal einem thorakalen Dermatom. Nebenbefundlich ein kleiner dunkler Nävus links."),
        lernhinweise=(
            "Gruppierte Bläschen auf gerötetem Grund, streng einseitig in einem Dermatom, oft nach "
            "Prodromalschmerz: klassischer Herpes zoster. Frühe antivirale Therapie (≤ 72 h) und Analgesie; an "
            "Post-Zoster-Neuralgie und die Impfprävention denken; DD zosteriformer Herpes simplex, Kontaktekzem."),
        hinweise="",
    ),
    dict(
        case_id="-4501267961056495678", n=1, befund_kurz="Herpes-zoster-dunkle-Haut", fachgebiet=F_VIR + "; Neurologie",
        diagnose="Herpes zoster (Gürtelrose)", koerperregion="Oberer Rücken/Schulterblattregion",
        titel="Herpes zoster am Rücken bei dunkler Haut",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Foto des behaarten oberen Rückens bei mittel- bis dunkelbrauner "
            "Haut (Fitzpatrick V). Schräg bandförmig angeordnete Gruppen kleiner Bläschen und Papulovesikel auf "
            "violett-rosa Grund, teils konfluierend; mittig eine größere dunkelrot-violette, verkrustete Läsion. "
            "Am oberen Bildrand ein Kleidungskragen."),
        lernhinweise=(
            "Auf dunkler Haut wirkt der entzündliche Grund violett-braun statt rot; gruppierte Bläschen und die "
            "einseitige, bandförmige Anordnung bleiben die Schlüsselbefunde. Schmerz (hier angegeben) geht oft "
            "voraus; nach Abheilung häufig länger anhaltende Hyper- oder Hypopigmentierung."),
        hinweise="",
    ),
    dict(
        case_id="-1542593210179870498", n=1, befund_kurz="Impetigo", fachgebiet=F_VIR + "; Pädiatrie",
        diagnose="Impetigo contagiosa", koerperregion="Arm",
        titel="Impetigo contagiosa – Erosion mit honiggelber Kruste",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto des Arms bei sehr heller Haut (Fitzpatrick I) mit einzelnen "
            "Sommersprossen. Rundliche, scharf begrenzte, rote, nässend glänzende Erosion mit randständiger "
            "Schuppenkrause (abgelöste Epidermis) und einer honiggelben Kruste am oberen Rand; schmaler "
            "geröteter Saum. Keine weiteren Herde im Bildausschnitt."),
        lernhinweise=(
            "Honiggelbe Krusten auf erodiertem, gerötetem Grund sind typisch für die nicht-bullöse Impetigo "
            "(Staphylococcus aureus, Streptococcus pyogenes); hoch ansteckend. Kleine Herde lokal, ausgedehnte "
            "systemisch behandeln; DD Herpes simplex (gruppierte Bläschen), superinfiziertes Ekzem."),
        hinweise="",
    ),
    dict(
        case_id="-4606009793409551660", n=1, befund_kurz="Insektenstiche", fachgebiet=F_ALLG,
        diagnose="Insektenstiche", koerperregion="Arm oder Bein",
        titel="Insektenstiche – gerötete Papeln mit zentralem Einstichpunkt",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto (geringe Auflösung) heller Haut (Fitzpatrick III). Sechs "
            "unregelmäßig verteilte, teils paarweise stehende, rundliche, unscharf begrenzte erythematöse "
            "Papeln bzw. Flecken; mehrere zeigen einen zentralen rotbraunen Punkt (Einstichstelle bzw. kleine "
            "Kruste). Keine Bläschen, keine Gangstrukturen."),
        lernhinweise=(
            "Juckende, urtikarielle Papeln mit zentralem Einstichpunkt, oft in Gruppen oder Reihen an "
            "unbedeckter Haut (Bettwanzen: „Frühstück–Mittagessen–Abendessen“). DD Urtikaria (keine "
            "Einstichstelle, flüchtig), Skabies (Gänge, Prädilektionsstellen), Follikulitis."),
        hinweise="Kleines Originalbild (393 × 654 px).",
    ),
    dict(
        case_id="3224954486122489674", n=3, befund_kurz="Pityriasis-rosea-Primaermedaillon", fachgebiet=F_ALLG,
        diagnose="Pityriasis rosea (Primärmedaillon)", koerperregion="Rumpf (Flanke)",
        titel="Pityriasis rosea – Primärmedaillon am Rumpf",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Foto der Flanke bei heller Haut (Fitzpatrick II), oben und unten "
            "ein Handtuch. Einzelner ovaler, scharf begrenzter, lachsrosa Fleck von mehreren Zentimetern mit "
            "kräftiger gerötetem Randsaum und hellerem, fein schuppendem Zentrum (Schuppenkrause nach innen); "
            "die Längsachse verläuft schräg. Keine weiteren Herde im Bildausschnitt."),
        lernhinweise=(
            "Das ovale, lachsfarbene Primärmedaillon mit randständiger Schuppenkrause geht dem Exanthem um 1–2 "
            "Wochen voraus; danach kleinere ovale Herde entlang der Hautspaltlinien („Tannenbaummuster“). "
            "Selbstlimitierend; DD Tinea corporis (KOH-Präparat), sekundäre Syphilis, Erythema anulare centrifugum."),
        hinweise="",
    ),
    dict(
        case_id="-191075219310428463", n=1, befund_kurz="Pityriasis-versicolor-dunkle-Haut", fachgebiet=F_MYK,
        diagnose="Pityriasis versicolor (Tinea versicolor), hypopigmentierte Form",
        koerperregion="Schulter/Schlüsselbeinregion und obere Brust",
        titel="Pityriasis versicolor (hypopigmentierte Form) bei dunkler Haut",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Foto von Schulter, Schlüsselbeinregion und oberer Brust bei "
            "dunkelbrauner Haut (Fitzpatrick V), rechts oben angeschnitten der Hals. Zahlreiche runde, scharf "
            "begrenzte, hellere (hypopigmentierte) Flecken von wenigen Millimetern bis etwa 1 cm, teils zu "
            "größeren unregelmäßigen Herden konfluierend, mit feiner kleieartiger Schuppung. Hintergrund Holztür."),
        lernhinweise=(
            "Malassezia-Hefen hemmen die Melaninbildung – auf dunkler Haut fallen helle, fein (kleie-)schuppende "
            "Flecken an Brust, Rücken und Schultern auf; Hobelspanphänomen, Wood-Licht und KOH-Präparat "
            "(„Spaghetti und Fleischbällchen“) sichern. DD Vitiligo (keine Schuppung), Pityriasis alba."),
        hinweise="Laut Selbstauskunft seit mehr als 5 Jahren bestehend (rezidivierender Verlauf typisch).",
    ),
    dict(
        case_id="-5714067641256337982", n=1, befund_kurz="Molluscum-contagiosum", fachgebiet=F_VIR,
        diagnose="Molluscum contagiosum (Dellwarze)", koerperregion="Arm",
        titel="Molluscum contagiosum – genabelte Papel",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto des Arms, intermediärer Hauttyp (Fitzpatrick IV), mit feinen "
            "Härchen und betonten Follikeln (Gänsehaut). Zentral eine einzelne kleine, halbkugelige, glatte, "
            "glänzende, rosa-hautfarbene Papel mit zentraler Eindellung (Nabelung). Umgebende Haut unauffällig."),
        lernhinweise=(
            "Glänzende, hautfarbene bis rosa Papeln mit zentraler Delle durch das Molluscum-contagiosum-Virus "
            "(Pockenvirus); bei Erwachsenen mit vielen oder großen Läsionen an Immunsuppression denken. Meist "
            "spontane Abheilung über Monate; DD Basalzellkarzinom, Keratoakanthom, Follikulitis."),
        hinweise="",
    ),
    dict(
        case_id="-3518984822601104202", n=1, befund_kurz="Arzneimittelexanthem-dunkle-Haut",
        fachgebiet="Dermatologie; Allergologie; Klinische Pharmakologie; Allgemeinmedizin",
        diagnose="Arzneimittelexanthem (Datensatz-Label „Drug Rash“; klinisch Bild eines fixen Arzneimittelexanthems)",
        koerperregion="Bein",
        titel="Arzneimittelreaktion bei dunkler Haut – scharf begrenzte Plaque mit dunkler Mitte",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto des Beins bei mittel- bis dunkelbrauner Haut (Fitzpatrick V). "
            "Eine scharf begrenzte, ovale Plaque von mehreren Zentimetern mit dunkelbraunem, leicht glänzendem, "
            "fein gefälteltem und schuppendem Zentrum und einem hellroten, leicht erhabenen Randsaum. In der "
            "Umgebung einzelne kleine rosa Flecken; links oben angeschnitten eine weitere Extremitätenpartie (gebeugtes Bein)."),
        lernhinweise=(
            "Eine runde bis ovale, scharf begrenzte Plaque mit lividbrauner Mitte, die bei erneuter Einnahme "
            "desselben Medikaments an derselben Stelle wiederkehrt, entspricht einem fixen Arzneimittelexanthem "
            "(typisch: NSAR, Cotrimoxazol, Tetrazykline, Paracetamol). Medikamentenanamnese; bleibende "
            "Hyperpigmentierung ist bei dunkler Haut häufig. DD Tinea, Erythema multiforme."),
        hinweise="Laut Selbstauskunft seit 1–3 Monaten, mit Nachdunkeln.",
    ),
    dict(
        case_id="1686314235700177799", n=1, befund_kurz="Leukozytoklastische-Vaskulitis",
        fachgebiet="Dermatologie; Rheumatologie; Nephrologie; Allgemeinmedizin",
        diagnose="Leukozytoklastische Vaskulitis (Kleingefäßvaskulitis)", koerperregion="Knie und Unterschenkel",
        titel="Leukozytoklastische Vaskulitis – palpable Purpura am Bein",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Foto (geringe Auflösung) eines Beins von Knie bis Unterschenkel, "
            "heller Hauttyp (Fitzpatrick III). Zahlreiche rote bis violette, punktförmige bis linsengroße "
            "Flecken und Papeln (Purpura), am dichtesten über Knie und proximaler Wade, dort zu einer größeren "
            "rot-violetten Fläche mit kleiner zentraler Kruste konfluierend; distal am Schienbein einzelne "
            "kleinere Herde. Hintergrund graue Decke."),
        lernhinweise=(
            "Palpable Purpura (tastbare, nicht wegdrückbare rot-violette Papeln) an den abhängigen Partien der "
            "Beine ist das Leitsymptom der Kleingefäßvaskulitis. Glasspateltest, Urinstatus (Nierenbeteiligung) "
            "und Auslöser (Infekte, Medikamente, IgA-Vaskulitis) abklären; DD Pigmentpurpura, Thrombozytopenie."),
        hinweise="Kleines Originalbild (370 × 769 px).",
    ),
    dict(
        case_id="562561751881066366", n=1, befund_kurz="Herpes-simplex", fachgebiet=F_VIR,
        diagnose="Herpes simplex", koerperregion="Bein",
        titel="Herpes simplex – gruppierte Bläschen auf gerötetem Grund",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto, leicht unscharf, heller Haut am Bein (Fitzpatrick III). "
            "Eine Gruppe von etwa 15–20 dicht stehenden, teils konfluierenden, kleinen Bläschen und Pusteln mit "
            "klarem bis weißlichem Inhalt auf gerötetem, leicht ödematösem Grund (herpetiforme Gruppierung), "
            "daneben einzelne Satellitenbläschen."),
        lernhinweise=(
            "Herpetiform gruppierte Bläschen auf gerötetem Grund mit Brennen oder Schmerz sind typisch für Herpes "
            "simplex; außerhalb von Lippen und Genitale oft rezidivierend an derselben Stelle. Abgrenzung zum "
            "Zoster: kein Dermatombezug, Rezidive; Sicherung per PCR aus dem Bläschenabstrich."),
        hinweise="Foto leicht unscharf.",
    ),
    dict(
        case_id="-1261265309605882327", n=1, befund_kurz="Granuloma-anulare", fachgebiet=F_ALLG,
        diagnose="Granuloma anulare", koerperregion="Handrücken",
        titel="Granuloma anulare am Handrücken",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto des Handrückens, intermediärer Hauttyp (Fitzpatrick IV). "
            "Mittig eine ringförmige (anuläre) Plaque mit leicht erhabenem, hautfarben-rosa, perlschnurartig "
            "papulösem Rand und flachem, etwas hellerem Zentrum ohne Schuppung; proximal der Fingergrundgelenke "
            "eine zweite, schwächer ausgeprägte Ringstruktur. Nebenbefundlich ein kleiner brauner Fleck, am "
            "oberen Rand ein weißes Kabel."),
        lernhinweise=(
            "Hautfarbene bis rötliche Ringe aus dicht stehenden Papeln ohne Schuppung, bevorzugt an Hand- und "
            "Fußrücken und meist symptomlos: Granuloma anulare. Wichtigste DD ist die Tinea corporis (schuppender, "
            "juckender Rand – KOH-Präparat); häufig spontane Rückbildung."),
        hinweise="",
    ),
]

SEX_DE = {"FEMALE": "weiblich", "MALE": "männlich"}
ALTER_DE = {"AGE_18_TO_29": "18–29 Jahre", "AGE_30_TO_39": "30–39 Jahre", "AGE_40_TO_49": "40–49 Jahre",
            "AGE_50_TO_59": "50–59 Jahre", "AGE_60_TO_69": "60–69 Jahre", "AGE_70_TO_79": "70–79 Jahre",
            "AGE_80_OR_ABOVE": "80 Jahre oder älter"}
ROEM = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI"}
KOERPER_DE = {"head_or_neck": "Kopf/Hals", "arm": "Arm", "palm": "Handfläche", "back_of_hand": "Handrücken",
              "torso_front": "Rumpf vorne", "torso_back": "Rumpf hinten", "genitalia_or_groin": "Genital/Leiste",
              "buttocks": "Gesäß", "leg": "Bein", "foot_top_or_side": "Fußrücken/-seite", "foot_sole": "Fußsohle",
              "other": "andere Stelle"}
TEXTUR_DE = {"raised_or_bumpy": "erhaben/uneben", "flat": "flach", "rough_or_flaky": "rau/schuppend",
             "fluid_filled": "flüssigkeitsgefüllt"}
SYMPT_DE = {"bothersome_appearance": "störendes Aussehen", "bleeding": "Blutung", "increasing_size": "Größenzunahme",
            "darkening": "Nachdunkeln", "itching": "Juckreiz", "burning": "Brennen", "pain": "Schmerz",
            "no_relevant_experience": "keine Beschwerden"}
ALLG_DE = {"fever": "Fieber", "chills": "Schüttelfrost", "fatigue": "Abgeschlagenheit", "joint_pain": "Gelenkschmerzen",
           "mouth_sores": "wunde Stellen im Mund", "shortness_of_breath": "Atemnot",
           "no_relevant_symptoms": "keine Allgemeinsymptome"}
DAUER_DE = {"ONE_DAY": "1 Tag", "LESS_THAN_ONE_WEEK": "unter 1 Woche", "ONE_TO_FOUR_WEEKS": "1–4 Wochen",
            "ONE_TO_THREE_MONTHS": "1–3 Monate", "THREE_TO_TWELVE_MONTHS": "3–12 Monate",
            "MORE_THAN_ONE_YEAR": "über 1 Jahr", "MORE_THAN_FIVE_YEARS": "über 5 Jahre",
            "SINCE_CHILDHOOD": "seit der Kindheit", "UNKNOWN": "unbekannt"}
LABEL_DE = {"Allergic Contact Dermatitis": "Allergisches Kontaktekzem", "Eczema": "Ekzem", "Urticaria": "Urtikaria",
            "Psoriasis": "Psoriasis", "Tinea": "Tinea", "Herpes Zoster": "Herpes zoster", "Impetigo": "Impetigo",
            "Insect Bite": "Insektenstich", "Pityriasis rosea": "Pityriasis rosea",
            "Tinea Versicolor": "Pityriasis versicolor", "Molluscum Contagiosum": "Molluscum contagiosum",
            "Drug Rash": "Arzneimittelexanthem", "Leukocytoclastic Vasculitis": "Leukozytoklastische Vaskulitis",
            "Herpes Simplex": "Herpes simplex", "Granuloma annulare": "Granuloma anulare",
            "Erythema annulare centrifugum": "Erythema anulare centrifugum",
            "Lichen planus/lichenoid eruption": "Lichen planus/lichenoide Eruption"}


def _ja_liste(r, prefix: str, uebers: dict) -> list[str]:
    return [uebers.get(c[len(prefix):], c[len(prefix):]) for c in r.index
            if c.startswith(prefix) and str(r[c]).upper() in ("YES", "TRUE")]


def _patient(r) -> str:
    sex, alter = SEX_DE.get(r["sex_at_birth"]), ALTER_DE.get(r["age_group"])
    if sex or alter:
        s = f"{sex or 'Geschlecht nicht angegeben'}, {alter or 'Alter nicht angegeben'} (Selbstauskunft)"
    else:
        s = "Geschlecht und Alter nicht angegeben"
    fst = sorted({x[-1] for x in r["fst_derm"] if x.startswith("FST")})
    if fst:
        s += "; Fitzpatrick-Hauttyp " + "/".join(ROEM[x] for x in fst) + " (dermatologische Schätzung)"
        selbst = str(r["fitzpatrick_skin_type"])
        if selbst.startswith("FST"):
            s += f", selbst angegeben {ROEM[selbst[-1]]}"
    monk = [f"{int(r[c])} ({land})" for c, land in (("monk_skin_tone_label_us", "US"),
                                                     ("monk_skin_tone_label_india", "Indien")) if not pd.isna(r[c])]
    if monk:
        s += "; Monk Skin Tone " + " bzw. ".join(monk)
    return s


def _label_original(r, n: int) -> str:
    grad = [r[f"dermatologist_gradable_for_skin_condition_{k}"] for k in (1, 2, 3)]
    return (f"case_id: {r.name}; image_{n}_shot_type: {r[f'image_{n}_shot_type']}; "
            f"weighted_skin_condition_label: {r['weighted_skin_condition_label']}; "
            f"dermatologist_skin_condition_on_label_name: {r['dermatologist_skin_condition_on_label_name']}; "
            f"dermatologist_skin_condition_confidence: {r['dermatologist_skin_condition_confidence']}; "
            f"dermatologist_gradable_for_skin_condition: {[g for g in grad if isinstance(g, str)]}; "
            f"dermatologist_fitzpatrick_skin_type_label: {r['fst_derm']}; "
            f"monk_skin_tone_label_us/india: {r['monk_skin_tone_label_us']}/{r['monk_skin_tone_label_india']}; "
            f"fitzpatrick_skin_type (self): {r['fitzpatrick_skin_type']}")


def _hinweise(a: dict, r) -> str:
    w = r["wlabel"] or {}
    haupt = max(w, key=w.get)
    dd = [f"{LABEL_DE.get(k, k)} {v:.0%}".replace("%", " %") for k, v in sorted(w.items(), key=lambda kv: -kv[1]) if k != haupt]
    n_lab = int(r["n_labeler"])
    teile = [a["hinweise"],
             f"Diagnose = Einschätzung {'von ' + str(n_lab) + ' Dermatolog:innen' if n_lab > 1 else 'einer Dermatologin/eines Dermatologen'} anhand der Fotos "
             f"(keine Histologie, kein Labor); gewichtetes Label: {LABEL_DE.get(haupt, haupt)} "
             f"{w[haupt]:.0%}".replace("%", " %") + (f"; weitere Differenzialdiagnosen: {', '.join(dd)}." if dd else ".")]
    sa = []
    for titel, liste in (("betroffene Körperstellen", _ja_liste(r, "body_parts_", KOERPER_DE)),
                         ("Beschaffenheit", _ja_liste(r, "textures_", TEXTUR_DE)),
                         ("Beschwerden", _ja_liste(r, "condition_symptoms_", SYMPT_DE)),
                         ("Allgemeinsymptome", _ja_liste(r, "other_symptoms_", ALLG_DE))):
        if liste:
            sa.append(f"{titel}: {', '.join(liste)}")
    if isinstance(r["condition_duration"], str):
        sa.append(f"Dauer: {DAUER_DE.get(r['condition_duration'], r['condition_duration'])}")
    teile.append("Selbstauskunft: " + "; ".join(sa) + "." if sa else "Keine Selbstauskunft zu Ort, Symptomen und Dauer.")
    teile.append("Foto von der betroffenen Person selbst mit dem Smartphone aufgenommen (Bildspende an das "
                 "SCIN-Projekt, USA 2023); ohne Maßstab, Beleuchtung und Farbwiedergabe variieren.")
    teile.append("SCIN Data Use License: Weitergabe und Bearbeitung erlaubt (keine Beschränkung auf "
                 "nicht-kommerzielle Nutzung); Namensnennung mit Lizenzhinweis und Link erforderlich; Material "
                 "ohne Gewähr (Gewährleistungsausschluss, Section 5); Re-Identifizierung der abgebildeten Personen "
                 "verboten (Section 3(b)); Persönlichkeits- und Datenschutzrechte sind nicht mitlizenziert "
                 "(Section 2(b)(1)) – Bild deshalb streng auf identifizierende Merkmale gesichtet.")
    return " ".join(t for t in teile if t)


def cmd_staging():
    df = enrich(load_tables()).set_index("case_id")
    man = kt.Manifest(KEY)
    keep = {f"SCIN_{a['case_id']}_bild{a['n']}" for a in AUSWAHL}
    for f in STAGING.glob("SCIN_*"):  # nicht ausgewählte Sichtungs-Kopien entfernen
        if f.stem not in keep:
            f.unlink()
    for e in man.entries():  # veraltete Manifest-Einträge entfernen
        if Path(e["staging_datei"]).stem not in keep:
            man.remove(e["staging_datei"])
    for a in AUSWAHL:
        r = df.loc[a["case_id"]]
        path = r[f"image_{a['n']}_path"]
        shot = r[f"image_{a['n']}_shot_type"]
        dst, bearb = prepare(a["case_id"], a["n"], path)
        nn = (f"Bild: SCIN-Datensatz, Google Research (Fall {a['case_id']}), SCIN Data Use License "
              f"({LIZENZ_URL}), ohne Gewähr")
        nn += ", bearbeitet" if bearb != "unverändert" else ""
        modal = {"CLOSE_UP": "Nahaufnahme", "AT_AN_ANGLE": "Schrägaufnahme", "AT_DISTANCE": "Übersichtsaufnahme"}[shot]
        man.add(
            staging_datei=str(dst), fachgebiet=a["fachgebiet"],
            modalitaet=f"Klinisches Hautfoto, von der betroffenen Person selbst mit dem Smartphone aufgenommen ({modal})",
            modalitaet_kurz="Hautfoto", koerperregion=a["koerperregion"], befund_kurz=a["befund_kurz"],
            titel=a["titel"], diagnose=a["diagnose"], beschreibung=a["beschreibung"],
            lernhinweise=a["lernhinweise"], patient=_patient(r), label_original=_label_original(r, a["n"]),
            original_id=f"case_id {a['case_id']}, image_{a['n']} ({Path(path).name})",
            original_url=BUCKET + path, datensatz_url=REPO_URL,
            lizenz="SCIN Data Use License", lizenz_url=LIZENZ_URL,
            urheber=URHEBER, namensnennung=nn, zitation=ZITATION,
            bearbeitung=bearb, hinweise=_hinweise(a, r),
            geprueft="Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen",
        )
        print("ok", a["case_id"], a["n"], r["top"], bearb)
    print(len(man.entries()), "Einträge in", man.path)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "staging"
    if cmd == "kandidaten":
        cmd_kandidaten()
    elif cmd == "vorbereiten":  # nur Bilddateien (zur Sichtung), ohne Manifest: <case_id>:<n>
        tab = enrich(load_tables()).set_index("case_id")
        for arg in sys.argv[2:]:
            cid, n = arg.rsplit(":", 1)
            print(arg, prepare(cid, int(n), tab.loc[cid][f"image_{n}_path"])[1])
    elif cmd == "staging":
        cmd_staging()
