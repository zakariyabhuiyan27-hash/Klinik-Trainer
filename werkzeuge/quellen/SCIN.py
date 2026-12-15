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
    python3 -I SCIN.py kandidaten_verpixeln / verpixeln   # Nachtrag 15.12.2026: gesichtsnahe Bilder
                                           # (vor Nutzung verpixeln), siehe Abschnitt am Dateiende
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
    teile.append(a.get("lizenzsatz") or "SCIN Data Use License: Weitergabe und Bearbeitung erlaubt (keine Beschränkung auf "
                 "nicht-kommerzielle Nutzung); Namensnennung mit Lizenzhinweis und Link erforderlich; Material "
                 "ohne Gewähr (Gewährleistungsausschluss, Section 5); Re-Identifizierung der abgebildeten Personen "
                 "verboten (Section 3(b)); Persönlichkeits- und Datenschutzrechte sind nicht mitlizenziert "
                 "(Section 2(b)(1)) – Bild deshalb streng auf identifizierende Merkmale gesichtet.")
    return " ".join(t for t in teile if t)


def cmd_staging():
    df = enrich(load_tables()).set_index("case_id")
    man = kt.Manifest(KEY)
    # inkl. Nachtrag „VERPIXELN“ (Abschnitt unten), damit ein voller Lauf diese Einträge nicht löscht
    keep = {f"SCIN_{a['case_id']}_bild{a['n']}" for a in AUSWAHL + AUSWAHL_VERPIXELN + VF_AUSWAHL}  # + VIELFALT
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
    _eintraege_verpixeln(man, df)  # Nachtrag 15.12.2026 (gesichtsnahe Bilder, vor Nutzung verpixeln)
    print(len(man.entries()), "Einträge in", man.path)


# =========================================================================================
# NACHTRAG 15.12.2026 – GESICHTSNAHE BILDER: VOR NUTZUNG VERPIXELN
# -----------------------------------------------------------------------------------------
# Auf ausdrücklichen Wunsch der Nutzerin/des Nutzers werden hier Bilder aufgenommen, die nach den Regeln
# der finalen Auswahl oben wegen erkennbarer Gesichtsanteile bzw. Schmuck grundsätzlich ausgeschlossen waren
# (Akne, seborrhoisches Ekzem, Rosazea, periorale Dermatitis, Herpes labialis). Die
# Nutzerin/der Nutzer verpixelt diese Teile vor jeder Verwendung selbst. Kennzeichnung je
# Eintrag: Feld ``achtung``, ``befund_kurz`` endet auf „-VERPIXELN“ (landet so im Dateinamen),
# Hinweis in ``hinweise``. Weiterhin ausgeschlossen: Kinder/Minderjährige – nur Fälle mit
# angegebener Altersgruppe ab 18 Jahren (age_group AGE_18_TO_29 … ; AGE_UNKNOWN = weggelassen).
# Diagnose-Kriterien wie oben: Hauptdiagnose im weighted_skin_condition_label >= 60 % und
# Konfidenz >= 4 (helle/mittlere Haut) bzw. >= 50 % und >= 3 (FST V–VI bzw. Monk >= 6),
# alle Dermatolog:innen „gradable“. Die bisherigen Einträge (AUSWAHL oben) bleiben unverändert.
#
#   python3 -I SCIN.py kandidaten_verpixeln   # Kandidaten wählen, alle Bilder laden, Kontaktbögen
#   python3 -I SCIN.py verpixeln              # nur die Einträge dieses Abschnitts -> Staging + Manifest
#
# Gesichtet (Kontaktbögen _intern/verpixeln/), bewusst NICHT verwendet:
#   - Akne: -209875406325111802 (DD irritatives Kontaktekzem 33 %, orangefarbene Verfärbung unklar),
#     6886983180384047204 (Farbstich, Befund unscharf), 6857595741723301953 (sehr diskret),
#     8370988571035598148 (Schulter, kaum Befund), -5764542088182767381 (Befund im Übersichtsbild nicht
#     erkennbar), 8573385645834705493 (Lokalisation unklar, keine Gesichtsanteile)
#   - Seborrhoisches Ekzem: -4299406694606216536 (Gesichtsbilder nur 254×297 bzw. 107×207 px),
#     1684728242534015864 (atypisch verkrustet, DD Pemphigus 33 %, Krankenhausbett mit Sauerstoffbrille),
#     -8368978379079502283 (Bart: Ekzem im Bild nicht sicher erkennbar)
#   - Rosazea: -8383395647445023205 (fast vollständig abgedeckt), -5091992507627486589 (Rosazea nur 67 %,
#     Befund diskret)
#   - Periorale Dermatitis: -3399323628854326999 (perorale Hyperpigmentierung, Label unsicher),
#     578470608580924545 (Schläfe, Label 55 %/Konfidenz 3, nicht perioral)
#   - Herpes simplex außerhalb der Lippe (Hals, Finger, Rumpf, Genitale) – kein Herpes labialis
#   - Impetigo im Gesicht: kein erwachsener Fall erfüllt die Label-Kriterien (einziger Fall am Bein)
ZIEL_GESICHT = ["Acne", "Seborrheic Dermatitis", "Rosacea", "Perioral Dermatitis", "Herpes Simplex", "Impetigo"]


def cmd_kandidaten_verpixeln():
    df = enrich(load_tables())
    erwachsen = df.age_group.isin(list(ALTER_DE))  # nur angegebene Altersgruppen ab 18 Jahren
    dunkel_maske = (df.fst >= 4.5) | (df.monk >= 6)
    label_ok = ((~dunkel_maske & (df.top_w >= 0.6) & (df.max_conf >= 4))
                | (dunkel_maske & (df.top_w >= 0.5) & (df.max_conf >= 3)))
    g = df[df.top.isin(ZIEL_GESICHT) & erwachsen & df.all_gradable & label_ok]
    vorhanden = {a["case_id"] for a in AUSWAHL}
    g = g[~g.case_id.isin(vorhanden)]
    g[["case_id", "top", "top_w", "max_conf", "age_group", "sex_at_birth", "fst", "monk"]].to_csv(
        RAW / "kandidaten_verpixeln.csv", index=False)
    print(g.top.value_counts().to_string(), flush=True)
    out = INTERN / "verpixeln"
    out.mkdir(parents=True, exist_ok=True)
    for cond, gg in g.groupby("top"):
        items = []
        for r in gg.to_dict("records"):
            for n, p, shot in image_paths(r):  # alle Bilder je Fall (Nah-, Schräg-, Übersichtsaufnahme)
                items.append((fetch(p), f"{r['case_id'][-6:]}:{n} {shot[:7]} {str(r['sex_at_birth'])[:1]} {r['age_group'][4:]}"))
        for k in range(0, len(items), 9):
            ch = items[k:k + 9]
            kt.contact_sheet([a for a, _ in ch], out / f"v_{kt.slug(cond, 20)}_{k // 9}.jpg", cols=3, cell=320,
                             labels=[b for _, b in ch])


F_AKNE = "Dermatologie; Allgemeinmedizin"
G_EINZEL = "Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"
G_BOGEN = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"

AUSWAHL_VERPIXELN = [
    # ------------------------------------------------------------------ Akne
    dict(
        case_id="8496458793428452573", n=3, befund_kurz="Akne-vulgaris-Wange-Mann-VERPIXELN", fachgebiet=F_AKNE,
        diagnose="Acne vulgaris (Acne comedonica et papulopustulosa)", koerperregion="Wange (Gesicht, Seitenansicht)",
        titel="Acne vulgaris an der Wange eines Mannes – Komedonen, Papeln und Pusteln",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto der Wange in Seitenansicht, intermediärer Hauttyp "
            "(Fitzpatrick III–IV), glänzende, seborrhoische Haut mit erweiterten Poren. Über Wange und Schläfe "
            "zahlreiche 1–2 mm kleine, hautfarbene bis weißliche Papeln (geschlossene Komedonen), dazwischen "
            "mehrere entzündlich gerötete Papeln – zwei größere unterhalb der Abdeckung – und eine kleine "
            "gelbliche Pustel an der unteren Wange. In der Wangen-Kiefer-Region bräunliche Flecken "
            "(postinflammatorische Hyperpigmentierung). Ohr, Oberlippenbart, Lippen und ein Finger am Mund sind "
            "sichtbar; Augen- und Nasenpartie sind vom SCIN-Team schwarz abgedeckt."),
        lernhinweise=(
            "Klassisches Nebeneinander von Komedonen (nicht entzündlich), Papeln und Pusteln (entzündlich) auf "
            "seborrhoischer Haut – die Komedonen unterscheiden die Akne von Rosazea und Follikulitis. Frühzeitig "
            "auf Narbenbildung achten; DD Pityrosporum-Follikulitis, steroidinduzierte Akne (monomorphe Papulopusteln)."),
        vielfalt=("Mann 30–39 Jahre, Diagnose von drei Dermatolog:innen übereinstimmend gestellt: bestes Beispiel für "
                  "das gemischte Bild aus Komedonen und entzündlichen Läsionen (Kernbild Akne)."),
        achtung_teile="Lippen, Oberlippenbart und Ohr", hinweise="", geprueft=G_EINZEL,
    ),
    dict(
        case_id="-141393122114413977", n=1, befund_kurz="Akne-papulopustuloes-dunkle-Haut-VERPIXELN", fachgebiet=F_AKNE,
        diagnose="Acne vulgaris (Acne papulopustulosa)", koerperregion="Wange und Unterkiefer (Gesicht)",
        titel="Acne papulopustulosa an Wange und Kiefer bei dunkler Haut mit postinflammatorischer Hyperpigmentierung",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto von unterer Wange und Kieferpartie bei dunkelbrauner Haut "
            "(Fitzpatrick V). Dicht verteilt zahlreiche 2–5 mm große, dunkelbraune bis violett-graue Flecken "
            "(postinflammatorische Hyperpigmentierung), dazwischen mehrere entzündliche, teils livide-rötliche "
            "Papeln, einzelne kleine Pusteln und punktförmige dunkle Follikelöffnungen (am ehesten offene "
            "Komedonen). Am linken Bildrand ist der Nasenflügel angeschnitten. Augenpartie und ein Querstreifen "
            "am Hals sind vom SCIN-Team schwarz abgedeckt; unten pinkfarbene Kleidung."),
        lernhinweise=(
            "Auf dunkler Haut hinterlassen Akneläsionen oft monatelang dunkle Flecken (postinflammatorische "
            "Hyperpigmentierung), die Betroffene häufig mehr belasten als die Papeln selbst – früh und konsequent "
            "behandeln, Lichtschutz. Typisch ist das Nebeneinander verschiedener Stadien; DD Rosazea (keine "
            "Komedonen), Pseudofollikulitis barbae, Follikulitis."),
        vielfalt=("Frau 18–29 Jahre mit dunkler Haut (Fitzpatrick V): Hyperpigmentierungen prägen das Bild, Rötung ist "
                  "kaum sichtbar – Gegenstück zu den Akne-Bildern heller Haut (Fälle …452573, …353715)."),
        achtung_teile="Wange, Kieferlinie und Nasenflügel", hinweise="", geprueft=G_BOGEN,
    ),
    dict(
        case_id="3265629636014353715", n=1, befund_kurz="Akne-papuloes-Wange-VERPIXELN", fachgebiet=F_AKNE,
        diagnose="Acne vulgaris (Acne papulopustulosa, leichte Ausprägung)", koerperregion="Wange und Kieferwinkel (Gesicht)",
        titel="Leichte papulöse Akne an der Wange mit rötlich-braunen Flecken",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto der seitlichen Wange bis zum Kieferwinkel, heller bis "
            "intermediärer Hauttyp (dermatologisch Fitzpatrick IV geschätzt). Locker verstreut etwa 20 kleine "
            "(1–4 mm), rötlich-braune Papeln und Flecken, vor allem in der Wangenmitte und vor dem Ohr; einzelne "
            "Läsionen leicht erhaben und entzündlich gerötet, andere flach als abheilende Rötung bzw. "
            "Pigmentierung. Keine Knoten, keine Narben erkennbar. Ohr und dunkles Haar rechts im Bild, am linken "
            "Rand der Nasenflügel angeschnitten."),
        lernhinweise=(
            "Leichte Akne mit wenigen entzündlichen Papeln und abheilenden Flecken. Schweregrad nach Art und Zahl der "
            "Läsionen einteilen (leicht: vorwiegend Komedonen/einzelne Papeln; mittel: zahlreiche Papulopusteln; "
            "schwer: Knoten, Narben); bei leichter bis mittlerer Akne topisches Retinoid plus Benzoylperoxid."),
        vielfalt=("Frau 30–39 Jahre, heller bis intermediärer Hauttyp: leichte Ausprägung mit überwiegend abheilenden "
                  "Läsionen – im Gegensatz zur ausgeprägten Akne auf dunkler Haut (…413977) und zu den entzündlichen "
                  "Knoten am Kinn (…063337)."),
        achtung_teile="Wange, Ohr, Haar und Nasenflügel", hinweise="", geprueft=G_BOGEN,
    ),
    dict(
        case_id="-5482041191223063337", n=2, befund_kurz="Akne-tarda-Kinn-Frau-VERPIXELN", fachgebiet=F_AKNE,
        diagnose="Acne vulgaris (klinisch Bild einer Spätakne der erwachsenen Frau, Acne tarda)",
        koerperregion="Kinn und Unterkieferrand (Gesicht, Untersicht)",
        titel="Spätakne am Kinn einer Frau – entzündliche Papeln und Knoten",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Foto von Kinn und Unterkieferrand in Untersicht, heller Hauttyp "
            "(Fitzpatrick II). Über Kinn und Kieferrand verteilt etwa zehn entzündliche, rot-livide Papeln und "
            "knotige Infiltrate von ca. 3–10 mm, teils mit zentraler Kruste oder Erosion (am ehesten aufgekratzt), "
            "dazwischen bräunlich-rote Flecken abheilender Läsionen; Komedonen sind nicht sicher erkennbar. "
            "Sichtbar sind außerdem Unterlippe, Hals mit Hautfalten, Ohrläppchen mit großen Creolen-Ohrringen, "
            "Haare und gemusterte Kleidung."),
        lernhinweise=(
            "Entzündliche Papeln und tiefe, schmerzhafte Knoten an Kinn und Kieferlinie bei Frauen über 25 sprechen "
            "für eine Spätakne (Acne tarda), oft prämenstruell verstärkt. An Hyperandrogenämie (z. B. PCOS: "
            "Zyklusstörungen, Hirsutismus) und Manipulation (Acne excoriée) denken; DD periorale Dermatitis, Rosazea."),
        vielfalt=("Frau 40–49 Jahre: Spätakne mit Betonung von Kinn und Kieferlinie und tiefer sitzenden Knoten – im "
                  "Unterschied zur Wangen-Akne jüngerer Personen (…353715, …452573)."),
        achtung_teile="Unterlippe, Kinnkontur und Ohrringe (Creolen)",
        hinweise="Subtyp „Spätakne“ aus Bild und Altersangabe abgeleitet; Datensatz-Label lautet nur „Acne“.",
        geprueft=G_BOGEN,
    ),
    dict(
        case_id="-7657236532842762375", n=3, befund_kurz="Akne-comedonica-dunkle-Haut-VERPIXELN", fachgebiet=F_AKNE,
        diagnose="Acne vulgaris (überwiegend Acne comedonica)", koerperregion="Schläfe und Wange (Gesicht)",
        titel="Komedonenbetonte Akne an Schläfe und Wange bei dunkler Haut",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto von Schläfe und Wange bei dunkelbrauner Haut (Fitzpatrick V). "
            "An Schläfe und oberer Wange zahlreiche dicht stehende, 1–2 mm kleine, hautfarbene bis etwas hellere, "
            "halbkugelige Papeln (geschlossene Komedonen), an der unteren Wange vereinzelte kleine Papeln; deutliche "
            "Entzündungszeichen oder Pusteln fehlen weitgehend. Haaransatz mit lockigem Haar, Ohr, Unterlippe und "
            "Kinn sind sichtbar; Augen-, Nasen- und Mundpartie überwiegend schwarz abgedeckt (SCIN-Anonymisierung)."),
        lernhinweise=(
            "Geschlossene Komedonen („Whiteheads“) sind kleine hautfarbene Papeln ohne sichtbare Öffnung – auf dunkler "
            "Haut leicht zu übersehen, im Streiflicht besser erkennbar. Mittel der Wahl sind topische Retinoide; nach "
            "okklusiven Haarprodukten fragen (Pomaden-Akne an Stirn und Schläfe)."),
        vielfalt=("Frau 18–29 Jahre mit dunkler Haut (Fitzpatrick V): fast rein komedonale Form ohne nennenswerte "
                  "Entzündung – Gegenstück zur entzündlichen Akne mit Hyperpigmentierung (…413977)."),
        achtung_teile="Ohr, Haaransatz, Unterlippe und Kinn", hinweise="", geprueft=G_BOGEN,
    ),
    # ------------------------------------------------------------------ Seborrhoisches Ekzem
    dict(
        case_id="-5641194784721271250", n=1, befund_kurz="Seborrhoisches-Ekzem-petaloid-Brust-VERPIXELN",
        fachgebiet=F_ALLG, diagnose="Seborrhoische Dermatitis (seborrhoisches Ekzem), petaloide Form am Rumpf",
        koerperregion="Vordere Brustwand, Schulter und Hals",
        titel="Petaloides seborrhoisches Ekzem an Brust und Hals",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Foto von oberer Brust, Schulter und seitlichem Hals eines Mannes, heller "
            "Hauttyp (Fitzpatrick II). Zahlreiche rundliche bis ovale, teils polyzyklisch-ringförmige, rosa-rote "
            "Flecken und flache Plaques von ca. 0,5–4 cm mit zarter Schuppung, einige mit blasserem Zentrum "
            "(blütenblattartig, „petaloid“), betont prästernal, unter dem Schlüsselbein und an der Schulter; am Hals "
            "eine flächige, unscharf begrenzte Rötung. Daneben mehrere hellbraune Flecken (Lentigines) und eine "
            "kleine hautfarbene Papel. Eine Halskette liegt auf der Haut, der Anhänger ist vom SCIN-Team schwarz "
            "abgedeckt."),
        lernhinweise=(
            "Das seborrhoische Ekzem bevorzugt talgdrüsenreiche Areale – Kopfhaut, Augenbrauen, Nasolabialfalten, "
            "Bart, aber auch die vordere und hintere „Schweißrinne“ des Rumpfes, dort oft als ringförmige, "
            "blütenblattartige Herde mit feiner Schuppung. DD Pityriasis versicolor (KOH-Präparat), Pityriasis rosea, "
            "Tinea corporis, Psoriasis; Therapie z. B. mit Ketoconazol-haltigen Waschlösungen oder Cremes."),
        vielfalt=("Mann 50–59 Jahre: Rumpf- und Halsmanifestation (petaloide Form) statt des klassischen Gesichtsbefalls "
                  "(Kernbild seborrhoisches Ekzem in diesem Nachtrag; die SCIN-Gesichtsbilder zu dieser Diagnose waren "
                  "zu klein oder unklar)."),
        achtung_teile="Halskette und Halspartie", hinweise="", geprueft=G_EINZEL,
    ),
    # ------------------------------------------------------------------ Rosazea
    dict(
        case_id="4243910607926677726", n=3, befund_kurz="Rosazea-papulopustuloes-Stirn-VERPIXELN", fachgebiet=F_ALLG,
        diagnose="Rosazea (papulopustulöse Rosazea)", koerperregion="Stirn und Haaransatz (Gesicht)",
        titel="Papulopustulöse Rosazea an der Stirn eines Mannes",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto der Stirn eines Mannes mit grauem Haar, heller Hauttyp "
            "(Fitzpatrick II). Fleckig-flächiges, unscharf begrenztes Erythem über der gesamten Stirn bis zum "
            "Haaransatz, darin zahlreiche 1–2 mm kleine rote Papeln, vereinzelte punktförmige Pusteln bzw. Krusten "
            "und feine rote Pünktchen; keine Komedonen, keine Schuppung. Unten ein schwarzer Abdeckbalken über der "
            "Augenpartie (SCIN-Anonymisierung) mit einer kleinen nicht abgedeckten Hautstelle; Haaransatz und "
            "Frisur vollständig sichtbar."),
        lernhinweise=(
            "Rosazea: zentrofaziales Erythem mit Papeln und Pusteln, aber ohne Komedonen (wichtigster Unterschied zur "
            "Akne), Beginn meist nach dem 30. Lebensjahr; Trigger wie Hitze, Alkohol, scharfe Speisen und UV-Licht "
            "erfragen. Augenbeteiligung (Blepharitis, Konjunktivitis) mitbeurteilen; DD Steroid-Rosazea, "
            "Lupus erythematodes, seborrhoisches Ekzem."),
        vielfalt=("Mann 50–59 Jahre: Rosazea mit Schwerpunkt an der Stirn – typisches Alter und Bild (Kernbild Rosazea)."),
        achtung_teile="Stirn, Haaransatz und Frisur", hinweise="", geprueft=G_EINZEL,
    ),
    dict(
        case_id="1253335730598037146", n=2, befund_kurz="Rosazea-Wange-junge-Frau-VERPIXELN", fachgebiet=F_ALLG,
        diagnose="Rosazea (papulopustulöse Rosazea)", koerperregion="Wange und Kieferwinkel (Gesicht)",
        titel="Rosazea an der Wange einer jungen Frau – Erythem mit kleinen Papeln",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto der seitlichen Wange bis zum Kieferwinkel, sehr heller Hauttyp "
            "(Fitzpatrick I). Unscharf begrenztes, fleckiges Erythem der Wange mit zahlreichen 1–2 mm kleinen, roten "
            "Papeln und feinen roten Pünktchen, vor allem in der Wangenmitte und zum Kieferwinkel hin; keine "
            "Komedonen, keine Schuppung. Ohr, langes Haar und Kinnkontur sind sichtbar, die Augen-/Nasenpartie ist "
            "schwarz abgedeckt; grauer Kapuzenpullover, grüner Hintergrund."),
        lernhinweise=(
            "Auch junge Frauen können an Rosazea erkranken; die Abgrenzung zur Akne gelingt über fehlende Komedonen, "
            "das flächige Erythem und Flush-Episoden in der Anamnese. Therapie: Trigger meiden, topisch Ivermectin, "
            "Metronidazol oder Azelainsäure, bei ausgeprägtem Befund niedrig dosiertes Doxycyclin."),
        vielfalt=("Frau 18–29 Jahre, sehr heller Hauttyp: ungewöhnlich junge Patientin mit Wangenbefall – im Gegensatz zu "
                  "den Stirnbefunden der 50- bis 59-Jährigen (…677726, …433016)."),
        achtung_teile="Wange, Ohr, Haar und Kinnkontur", hinweise="", geprueft=G_BOGEN,
    ),
    dict(
        case_id="7288202075299433016", n=1, befund_kurz="Rosazea-zentrofazial-Frau-VERPIXELN", fachgebiet=F_ALLG,
        diagnose="Rosazea (papulopustulöse Rosazea)", koerperregion="Stirn und Wangen (Gesicht, Frontalansicht)",
        titel="Papulopustulöse Rosazea an Stirn und Wangen einer Frau",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Foto des Gesichts von vorn, heller Hauttyp (Fitzpatrick II). An der Stirn "
            "locker verteilt etwa 15 kleine, rote Papeln, einzelne mit zentraler Pustel bzw. Kruste, auf leicht "
            "gerötetem Grund; beide Wangen flächig gerötet mit weiteren Papeln, das Kinn ist weitgehend ausgespart. "
            "Augen- und Nasenpartie sind vom SCIN-Team mit einem T-förmigen Balken abgedeckt; Mund, Kinn, Haaransatz "
            "und Frisur sind vollständig sichtbar."),
        lernhinweise=(
            "Das symmetrische Muster an den konvexen Gesichtspartien (Stirn, Wangen, Nase, Kinn) ist typisch für "
            "Rosazea. Abzugrenzen sind v. a. die Steroid-Rosazea nach topischen Kortikoiden und der kutane Lupus "
            "erythematodes (Schmetterlingserythem ohne Papeln und Pusteln)."),
        vielfalt=("Frau 50–59 Jahre in Frontalansicht: zeigt das zentrofaziale Verteilungsmuster (Stirn und beide Wangen) – "
                  "im Unterschied zu den Ausschnitten von Stirn (…677726) bzw. Wange (…037146)."),
        achtung_teile="Gesicht in Frontalansicht (Mund, Kinn, Haaransatz, Frisur)", hinweise="", geprueft=G_BOGEN,
    ),
    # ------------------------------------------------------------------ Periorale Dermatitis
    dict(
        case_id="8037566014716614102", n=2, befund_kurz="Periorale-Dermatitis-Kinn-VERPIXELN", fachgebiet=F_ALLG,
        diagnose="Periorale Dermatitis", koerperregion="Kinn und seitliche Mundregion (Gesicht)",
        titel="Periorale Dermatitis am Kinn – gruppierte Papeln auf gerötetem Grund",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto der unteren Gesichtshälfte in Schrägansicht, heller Hauttyp "
            "(Fitzpatrick II) mit Sommersprossen. Unterhalb des Mundwinkels am seitlichen Kinn zwei unscharf "
            "begrenzte, ca. 1,5–2 cm große, rote Plaques aus dicht gruppierten, 1–2 mm kleinen Papeln mit leicht "
            "glänzender, feinschuppiger Oberfläche; ein schmaler Saum direkt am Lippenrot bleibt frei. Lippen, "
            "Mundwinkel, Ohr mit kleinem Ohrstecker, Hals mit dünner Halskette und Haare sind sichtbar; die "
            "Nasen-/Augenpartie ist schwarz abgedeckt."),
        lernhinweise=(
            "Periorale Dermatitis: kleine Papeln und Papulopusteln auf gerötetem Grund um Mund und Kinn mit freiem Saum "
            "am Lippenrot, fast nur bei Frauen; oft ausgelöst durch topische Kortikoide oder viel Kosmetik. Therapie: "
            "„Nulltherapie“ (alle Cremes absetzen, Kortikoide ausschleichen), ggf. Metronidazol topisch oder "
            "Doxycyclin; DD Rosazea, Kontaktekzem, Akne."),
        vielfalt=("Frau 50–59 Jahre: umschriebener Befall des seitlichen Kinns mit zwei kräftig roten Papelgruppen "
                  "(Kernbild periorale Dermatitis)."),
        achtung_teile="Lippen, Ohr mit Ohrstecker und Halskette", hinweise="", geprueft=G_EINZEL,
    ),
    dict(
        case_id="-5006397032245534570", n=1, befund_kurz="Periorale-Dermatitis-junge-Frau-VERPIXELN", fachgebiet=F_ALLG,
        diagnose="Periorale Dermatitis", koerperregion="Mund-, Kinn- und Nasolabialregion (Gesicht, Untersicht)",
        titel="Periorale Dermatitis um Mund und Kinn bei einer jungen Frau",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Foto der unteren Gesichtshälfte in Untersicht (Kopf auf einem Handtuch), "
            "heller Hauttyp (Fitzpatrick III). Rund um den Mund zahlreiche 1–2 mm kleine, rote Papeln, betont am "
            "Kinn, seitlich der Mundwinkel und in den Nasolabialfalten unter der Nase, teils zu unscharf begrenzten "
            "roten Flecken gruppiert; das Lippenrot und ein schmaler Saum darum sind frei. Nase und Augen sind schwarz "
            "abgedeckt, die Nasenlöcher bleiben als Aussparungen sichtbar; Mund, Kinn, Hals mit Halskette und ein "
            "türkisfarbenes Handtuch sind abgebildet."),
        lernhinweise=(
            "Typisch ist die Anordnung um Mund, Kinn und Nasolabialfalten mit freiem Randsaum am Lippenrot; seltener "
            "zusätzlich um die Augen (periorifizielle Dermatitis). Nach Kortikoid-Cremes, Fluorid-Zahnpasta und "
            "okklusiver Kosmetik fragen; eher Brennen und Spannungsgefühl als Juckreiz."),
        vielfalt=("Frau 18–29 Jahre: ausgedehnteres Bild um Mund, Kinn und Nasolabialfalten (Untersicht) – im Vergleich "
                  "zum umschriebenen Kinnbefall (…614102) und zum dezenten Befund an der Nasolabialfalte (…846689)."),
        achtung_teile="Mund, Kinn, Nasenlöcher und Halskette", hinweise="", geprueft=G_BOGEN,
    ),
    dict(
        case_id="6296216387720846689", n=1, befund_kurz="Periorale-Dermatitis-Nasolabialfalte-VERPIXELN",
        fachgebiet=F_ALLG, diagnose="Periorale Dermatitis",
        koerperregion="Nasolabialfalte, Oberlippe und Mundwinkel (Gesicht)",
        titel="Dezente periorale Dermatitis an Nasolabialfalte und Mundwinkel",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto von Wange, Nasolabialfalte und Mund, heller Hauttyp "
            "(Fitzpatrick II), großporige Haut. Entlang der Nasolabialfalte und am Mundwinkel ein unscharf "
            "begrenztes, zartes Erythem mit feiner Schuppung und vereinzelten, sehr kleinen (≤ 1 mm) roten Papeln; "
            "ähnliche diskrete Rötung an Oberlippe und seitlichem Kinn; keine Pusteln. Lippen und Kinn sind "
            "sichtbar, die Nasen-/Augenpartie ist schwarz abgedeckt; unten ein blaues Oberteil."),
        lernhinweise=(
            "Milde Formen zeigen nur feine Papeln und Schuppung in den Nasolabialfalten – leicht mit dem seborrhoischen "
            "Ekzem zu verwechseln (dort fettige Schuppung auch an Augenbrauen und Haaransatz, keine Papeln). Topische "
            "Kortikoide konsequent absetzen; anfangs ist eine vorübergehende Verschlechterung möglich."),
        vielfalt=("Frau 30–39 Jahre: sehr milde, vorwiegend erythematosquamöse Ausprägung an der Nasolabialfalte – "
                  "Gegenpol zu den papulösen Bildern (…614102, …534570)."),
        achtung_teile="Lippen, Mund und Kinn", hinweise="", geprueft=G_BOGEN,
    ),
    # ------------------------------------------------------------------ Herpes labialis
    dict(
        case_id="3635622745075258323", n=1, befund_kurz="Herpes-labialis-Mundwinkel-VERPIXELN", fachgebiet=F_VIR,
        diagnose="Herpes labialis (Herpes-simplex-Infektion der Lippe)",
        koerperregion="Mundwinkel und Oberlippenrand (Gesicht)",
        titel="Herpes labialis am Mundwinkel bei dunkler Haut – gruppierte Bläschen",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto des Mundwinkels eines Mannes mit graumeliertem Vollbart, "
            "dunkelbraune Haut (Fitzpatrick V). Am Mundwinkel und am angrenzenden Oberlippenrand eine Gruppe aus "
            "etwa 6–8 dicht stehenden, 1–2 mm großen, prallen, weißlich-gelblichen Bläschen (herpetiforme "
            "Gruppierung) auf leicht geschwollenem Grund, daneben eine kleine gelbliche Kruste. Lippen (Mund leicht "
            "geöffnet) und Bart sind vollständig sichtbar; oben links ein kleiner schwarzer Abdeckbalken, unten ein "
            "weißes Oberteil."),
        lernhinweise=(
            "Herpes labialis: gruppierte Bläschen am Lippenrand nach Prodromi (Kribbeln, Brennen); Rezidive durch "
            "Fieber, UV-Licht, Stress oder Menstruation. Früher Therapiebeginn mit Aciclovir/Valaciclovir verkürzt "
            "die Episode; DD Impetigo contagiosa (honiggelbe Krusten), Mundwinkelrhagaden (Perlèche)."),
        vielfalt=("Mann 18–29 Jahre mit dunkler Haut: frisches Bläschenstadium am Mundwinkel (Kernbild Herpes labialis) – "
                  "im Vergleich zum dezenten Befund am Oberlippenrand einer Frau (…672214)."),
        achtung_teile="Mund mit Lippen und Bart", hinweise="", geprueft=G_EINZEL,
    ),
    dict(
        case_id="-8373370638802672214", n=3, befund_kurz="Herpes-labialis-Oberlippe-VERPIXELN", fachgebiet=F_VIR,
        diagnose="Herpes labialis (Herpes-simplex-Infektion der Lippe)",
        koerperregion="Oberlippenrand am Mundwinkel (Gesicht)",
        titel="Herpes labialis am Oberlippenrand – dezenter Befund",
        beschreibung=(
            "Selbst aufgenommenes Smartphone-Nahfoto von Mundwinkel und Wange einer Frau, intermediärer Hauttyp "
            "(Fitzpatrick IV). Am Lippenrand der Oberlippe nahe dem Mundwinkel ein ca. 5–8 mm großer, unscharf "
            "begrenzter roter Herd mit winzigen Bläschen bzw. Erosionen, ein weiterer punktförmiger roter Fleck am "
            "Unterlippenrand; insgesamt dezenter Befund. An der Wange zwei kleine, dunkelbraune, scharf begrenzte "
            "Pigmentmale (melanozytäre Nävi) als individuelle Merkmale; oben links ein schwarzer Abdeckbalken."),
        lernhinweise=(
            "Herpes labialis rezidiviert typischerweise an derselben Stelle am Übergang Lippenrot/Haut; im Frühstadium "
            "oft nur Rötung und Schwellung mit winzigen Bläschen. Laut Datensatz auch Differenzialdiagnose irritatives "
            "Kontaktekzem – Anamnese (Prodromi, Rezidivmuster) ist entscheidend, die PCR aus dem Bläscheninhalt sichert."),
        vielfalt=("Frau 30–39 Jahre, intermediärer Hauttyp: kleiner, dezenter Befund am Oberlippenrand – Gegenstück zur "
                  "ausgeprägten Bläschengruppe am Mundwinkel (…258323)."),
        achtung_teile="Lippen, Mundwinkel und zwei Pigmentmale an der Wange", hinweise="", geprueft=G_BOGEN,
    ),
]


def _achtungssatz(teile: str) -> str:
    return (f"ACHTUNG – vor Nutzung verpixeln: {teile} erkennbar. Bilder mit erkennbaren Gesichtsanteilen bzw. Schmuck "
            "wurden bisher grundsätzlich ausgeschlossen; dieses Bild wurde auf ausdrücklichen Wunsch mit diesem Vermerk "
            "aufgenommen.")


LIZENZSATZ_VERPIXELN = ("SCIN Data Use License: Weitergabe und "
            "Bearbeitung erlaubt (keine Beschränkung auf nicht-kommerzielle Nutzung); Namensnennung mit Lizenzhinweis "
            "und Link erforderlich; Material ohne Gewähr (Section 5); Versuche, die abgebildete Person zu "
            "re-identifizieren, sind verboten (Section 3(b)). Die Lizenz umfasst ausdrücklich KEINE Persönlichkeits-, "
            "Bild- oder Datenschutzrechte (Section 2(b)(1)) – deshalb Gesichtsanteile bzw. Schmuck vor jeder Nutzung "
            "unkenntlich machen. Nach dem Verpixeln die Datei als bearbeitet kennzeichnen: Feld bearbeitung um "
            "„Gesichtsanteile verpixelt“ ergänzen und Namensnennung mit „, bearbeitet“ (Section 3(a)(1)(B)).")


def _eintraege_verpixeln(man: "kt.Manifest", df: pd.DataFrame):
    for a in AUSWAHL_VERPIXELN:
        assert a["befund_kurz"].endswith("-VERPIXELN") and len(kt.slug(a["befund_kurz"], 99)) <= 48, a["befund_kurz"]
        r = df.loc[a["case_id"]]
        assert r["age_group"] in ALTER_DE, f"{a['case_id']}: keine Altersangabe ab 18 Jahren"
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
            bearbeitung=bearb, hinweise=_hinweise(a | {"hinweise": (_achtungssatz(a["achtung_teile"]) + " " + a["hinweise"]).strip(),
                                         "lizenzsatz": LIZENZSATZ_VERPIXELN}, r),
            geprueft=a["geprueft"], vielfalt=a["vielfalt"],
            achtung=f"{a['achtung_teile']} erkennbar – vor Nutzung verpixeln",
        )
        print("ok (verpixeln)", a["case_id"], a["n"], r["top"], bearb)


def cmd_verpixeln():
    df = enrich(load_tables()).set_index("case_id")
    man = kt.Manifest(KEY)
    _eintraege_verpixeln(man, df)
    print(len(man.entries()), "Einträge in", man.path)


# =========================================================================================
# VIELFALT 15.12.2026 – weitere Patient:innen je häufiger Diagnose, gestreut über Fitzpatrick-Hauttypen
# -----------------------------------------------------------------------------------------
# Nur ohne Gesichtsanteile (Kopf/Hals, Genital-/Leisten- und Gesäßregion ausgeschlossen wie oben), keine
# Tattoos/Schmuck/Kinder (Sichtprüfung). Label-Kriterien wie in cmd_kandidaten. Erwachsene mit angegebener
# Altersgruppe werden bevorzugt (unbekanntes Alter nur, wenn im Hauttyp-Bereich kein Fall mit Altersangabe).
# Bestehende Einträge bleiben unverändert; bei den 20 Einträgen der AUSWAHL wird nur „vielfalt“ ergänzt.
#   python3 -I SCIN.py vielfalt_kandidaten  -> _intern/vf_kontakt_<n>.jpg (≤ 12 Kacheln à 300 px, Fall-ID je Kachel)
#   python3 -I SCIN.py vielfalt             -> VF_AUSWAHL ins Staging + manifest.jsonl, VF_BESTAND ergänzen
VF_ZIEL = {  # Diagnose -> Kandidaten je Hauttyp-Bereich (I–II, III–IV, V–VI)
    "Eczema": (2, 2, 1), "Psoriasis": (0, 2, 2), "Urticaria": (1, 2, 0), "Tinea": (2, 1, 0),
    "Allergic Contact Dermatitis": (2, 0, 1), "Herpes Zoster": (2, 1, 0), "Pityriasis rosea": (0, 0, 2),
}
ERWACHSEN = ["AGE_18_TO_29", "AGE_30_TO_39", "AGE_40_TO_49", "AGE_50_TO_59", "AGE_60_TO_69", "AGE_70_TO_79",
             "AGE_80_OR_ABOVE"]


def _bereich(r) -> int:
    if (r["fst"] or 0) >= 4.5 or (r["monk"] or 0) >= 6:
        return 2
    return 0 if (r["fst"] or 0) < 2.5 else 1


def cmd_vielfalt_kandidaten():
    df = enrich(load_tables())
    bestand = {a["case_id"] for a in AUSWAHL + AUSWAHL_VERPIXELN}
    df = df[df.top.isin(list(VF_ZIEL)) & df.all_gradable & ~df.case_id.isin(bestand) & df.fst.notna()]
    df = df[~df[AUSSCHLUSS_KOERPER].apply(_ja).any(axis=1)]
    df = df[~df.age_group.isin(["AGE_0_TO_2", "AGE_3_TO_11", "AGE_12_TO_17"])]
    dunkel = (df.fst >= 4.5) | (df.monk >= 6)
    df = df[(dunkel & (df.top_w >= 0.5) & (df.max_conf >= 3)) | (~dunkel & (df.top_w >= 0.6) & (df.max_conf >= 4))].copy()
    df["bereich"] = df.apply(_bereich, axis=1)
    df["erwachsen"] = df.age_group.isin(ERWACHSEN)
    kand = []
    for cond, quoten in VF_ZIEL.items():
        for b, q in enumerate(quoten):
            g = df[(df.top == cond) & (df.bereich == b)].sample(frac=1.0, random_state=1512)
            g = g.sort_values(["erwachsen", "top_w", "max_conf", "n_labeler"], ascending=False)
            for r in g.head(q).to_dict("records"):
                bilder = image_paths(r)
                nah = [x for x in bilder if x[2] == "CLOSE_UP"] or [x for x in bilder if x[2] == "AT_AN_ANGLE"]
                for n, path, shot in nah[:1]:
                    kand.append(dict(case_id=r["case_id"], n=n, path=path, cond=cond, fst=r["fst"], monk=r["monk"],
                                     top_w=r["top_w"], age=r["age_group"], sex=r["sex_at_birth"]))
    pd.DataFrame(kand).to_csv(RAW / "vielfalt_kandidaten.csv", index=False)
    for k in kand:
        fetch(k["path"])
    for i in range(0, len(kand), 12):
        ks = kand[i:i + 12]
        kt.contact_sheet([local_image(k["path"]) for k in ks], INTERN / f"vf_kontakt_{i // 12 + 1}.jpg", cols=4, cell=300,
                         labels=[f"{k['cond'][:10]} {k['case_id'][-5:]}:{k['n']} F{k['fst']:.1f} {str(k['age'])[4:9]}"
                                 for k in ks])
    print(len(kand), "Kandidaten", flush=True)


VF_AUSWAHL = [  # nach Kontaktbogen-Sichtung (_intern/vf_kontakt_1/2.jpg) festgelegt; ohne Gesicht/Tattoo/Schmuck/Kind
    dict(case_id="-7776857652459777696", n=2, befund_kurz="Ekzem-chronisch-Arm-helle-Haut", fachgebiet=F_EKZEM,
         diagnose="Ekzem (Dermatitis), chronisch (Dermatolog:innen-Label „Eczema“ 100 %)", koerperregion="Arm (Selbstauskunft)",
         titel="Chronisches Ekzem am Arm bei sehr heller Haut",
         beschreibung=("Selbst aufgenommenes Smartphone-Foto des Arms bei sehr heller Haut (Fitzpatrick I–II), im Hintergrund "
                       "Rasen und Kleidung. Auf der Beugeseite ein großer, unscharf begrenzter, rötlich-bräunlicher Herd aus dicht "
                       "stehenden kleinen Papeln mit vergröberter, leicht schuppender Hautfelderung (beginnende Lichenifikation). "
                       "Zur Umgebung hin feine, verstreute rote Papeln; keine Bläschen, kein Nässen."),
         lernhinweise=("Chronische Ekzeme zeigen Lichenifikation, Schuppung und postinflammatorische Bräunung statt Bläschen. "
                       "Bei Beugenbefall an ein atopisches Ekzem denken; DD Kontaktekzem, Tinea (randbetont), Psoriasis "
                       "(scharf begrenzt, silbrige Schuppung)."),
         vielfalt="Mann, 40–49 Jahre, sehr heller Hauttyp (I–II), seit 1–3 Monaten: chronischer Herd – Gegenstück zum Ekzem auf dunkler Haut im Bestand.",
         hinweise=""),
    dict(case_id="3377584127732041409", n=1, befund_kurz="Ekzem-akut-Unterarm", fachgebiet=F_EKZEM,
         diagnose="Ekzem (Dermatitis), akut (Dermatolog:innen-Label „Eczema“ 100 %)", koerperregion="Unterarm",
         titel="Akutes Ekzem am Unterarm – fleckige Rötung mit Papeln",
         beschreibung=("Smartphone-Nahfoto eines behaarten Unterarms (Fitzpatrick II) vor dunklem Hintergrund. Unscharf begrenzte, "
                       "fleckig konfluierende Rötungen mit dicht stehenden, sehr kleinen erythematösen Papeln, vor allem im unteren "
                       "und rechten Bildteil; keine Krusten, keine Bläschen sichtbar."),
         lernhinweise=("Akute Ekzeme beginnen mit Erythem, Papeln und ggf. Papulovesikeln und jucken stark. Ohne Anamnese "
                       "(Auslöser, Atopie) ist die Abgrenzung zu Urtikaria (flüchtige Quaddeln) und Kontaktekzem schwierig."),
         vielfalt="Mann, 18–29 Jahre, Fitzpatrick II, Beginn vor einem Tag (Selbstauskunft): frühe, akute Phase im Unterschied zu den chronischen Herden.",
         hinweise=""),
    dict(case_id="-1440607007617551864", n=1, befund_kurz="Ekzem-Arm-mittlerer-Hauttyp", fachgebiet=F_EKZEM,
         diagnose="Ekzem (Dermatitis) (Dermatolog:innen-Label „Eczema“ 100 %)", koerperregion="Arm (Armbeuge und Unterarm)",
         titel="Ekzem am Arm bei mittelbraunem Hauttyp",
         beschreibung=("Smartphone-Foto des Arms bei mittelbrauner Haut (Fitzpatrick IV) vor rosafarbener Wand. Im Bereich der "
                       "Armbeuge und des Unterarms unscharf begrenzte, leicht hyperpigmentierte Areale mit betonter, vergröberter "
                       "Hautfelderung und dezenter rötlich-brauner Verfärbung; kaum Erhabenheit, keine Bläschen oder Krusten."),
         lernhinweise=("Auf mittelbrauner bis dunkler Haut erscheint Entzündung eher braun-violett oder grau statt rot; "
                       "Lichenifikation und Hyperpigmentierung sind oft die führenden Zeichen und können Monate bestehen bleiben."),
         vielfalt="Frau, 30–39 Jahre, Fitzpatrick IV: diskretes, flaches Bild mit Hyperpigmentierung – Zwischenstufe zwischen heller und dunkler Haut.",
         hinweise=""),
    dict(case_id="5655540960364786102", n=2, befund_kurz="Ekzem-lichenifiziert-dunkle-Haut", fachgebiet=F_EKZEM,
         diagnose="Ekzem (Dermatitis), chronisch-lichenifiziert (Dermatolog:innen-Label „Eczema“ 100 %)",
         koerperregion="Armbeuge", titel="Lichenifiziertes Ekzem in der Armbeuge bei dunkler Haut",
         beschreibung=("Smartphone-Foto der Armbeuge bei dunkler Haut (Fitzpatrick V) mit deutlichem violettem Farbstich durch "
                       "farbige Raumbeleuchtung. Flächige, unscharf begrenzte, dunkler pigmentierte Areale mit dicht stehenden "
                       "kleinen Papeln und rauer, vergröberter Oberfläche (Lichenifikation), besonders in der Beugefalte."),
         lernhinweise=("Bei dunkler Haut zeigt sich das chronische Ekzem oft follikulär-papulös und hyperpigmentiert, Rötung ist "
                       "kaum sichtbar. Farbige Beleuchtung verfälscht die Beurteilung – für die Diagnostik Tageslicht nutzen."),
         vielfalt="Mann, 18–29 Jahre, Fitzpatrick V, seit 1–3 Monaten: papulös-lichenifizierte Beugenform mit Farbstich – andere Person und Morphologie als das Ekzem auf dunkler Haut im Bestand.",
         hinweise="Violetter Farbstich durch Raumbeleuchtung."),
    dict(case_id="-500789885194928068", n=1, befund_kurz="Psoriasis-vulgaris-Unterschenkel", fachgebiet=F_PSO,
         diagnose="Psoriasis vulgaris (Plaque-Psoriasis; Dermatolog:innen-Label „Psoriasis“ 100 %)", koerperregion="Unterschenkel",
         titel="Psoriasis vulgaris am Unterschenkel – schuppende Plaques",
         beschreibung=("Smartphone-Foto des Unterschenkels (Fitzpatrick III) auf hellem Bettzeug. Mehrere scharf begrenzte, "
                       "rötliche, leicht erhabene Plaques unterschiedlicher Größe, teils konfluierend, mit festhaftender "
                       "weißlich-silbriger Schuppung; dazwischen normale Haut. Keine Bläschen oder Pusteln."),
         lernhinweise=("Scharfe Begrenzung, Erythem und silbrige Schuppung sind die Leitzeichen der Plaque-Psoriasis "
                       "(Auspitz-Phänomen). Chronischer Verlauf; an Psoriasis-Arthritis und kardiovaskuläre Komorbidität denken."),
         vielfalt="Frau, 60–69 Jahre, Fitzpatrick III, seit über einem Jahr: dicke, schuppende Plaques am Unterschenkel (Bestand: Fitzpatrick I–II, Streckseite bzw. guttata).",
         hinweise=""),
    dict(case_id="-6567195502359681708", n=1, befund_kurz="Psoriasis-Plaque-dunkle-Haut", fachgebiet=F_PSO,
         diagnose="Psoriasis bzw. Lichen simplex chronicus (Dermatolog:innen-Label je 50 %)",
         koerperregion="Rumpf, vorne (Selbstauskunft)",
         titel="Schuppende, grau-violette Plaque bei dunkler Haut (Psoriasis/Lichen simplex)",
         beschreibung=("Smartphone-Nahfoto der Rumpfvorderseite bei dunkler Haut (Fitzpatrick V), oben rechts Kleidung. Rechts "
                       "der Bildmitte eine unscharf begrenzte, leicht erhabene, grau-violett bis hellgrau schimmernde Plaque mit "
                       "feiner weißlicher Schuppung und vergröberter Oberfläche. Umgebende Haut mit betonten Follikelöffnungen, "
                       "kein Erythem erkennbar."),
         lernhinweise=("Auf dunkler Haut erscheinen Psoriasis-Plaques violett-grau bis braun mit silbriger Schuppung statt rot; "
                       "die Abgrenzung zu Lichen simplex chronicus (Lichenifikation durch Kratzen) und Ekzem ist schwierig. "
                       "Nach Abheilung bleibt oft eine Pigmentverschiebung."),
         vielfalt="Dunkler Hauttyp (Fitzpatrick V), Alter/Geschlecht nicht angegeben: Plaque ohne sichtbare Rötung; Label nur zu 50 % Psoriasis – geeignet als DD-Quizbild.",
         hinweise="Diagnose unsicher: Label je zur Hälfte Psoriasis und Lichen simplex chronicus."),
    dict(case_id="-2890762660858104434", n=1, befund_kurz="Urtikaria-Quaddeln-helle-Haut", fachgebiet=F_URT,
         diagnose="Urtikaria (Nesselsucht), akut (Dermatolog:innen-Label „Urticaria“ 100 %)",
         koerperregion="Oberarm (Selbstauskunft: auch Rumpf und Bein betroffen)",
         titel="Akute Urtikaria mit multiplen Quaddeln bei sehr heller Haut",
         beschreibung=("Smartphone-Foto des Oberarms bei sehr heller Haut (Fitzpatrick I) vor dunkler Kleidung. Zahlreiche "
                       "unterschiedlich große, blassrote, leicht erhabene Quaddeln, teils rundlich, teils konfluierend, vor allem "
                       "im unteren Bildteil; dazwischen normale Haut. Keine Schuppung, keine Krusten, keine Bläschen."),
         lernhinweise=("Quaddeln sind flüchtig (einzelne Quaddel < 24 h), jucken und heilen ohne Spuren – Fotos helfen, weil der "
                       "Befund beim Arztbesuch oft verschwunden ist. Bei Angioödem, Atemnot oder Kreislaufsymptomen an "
                       "Anaphylaxie denken."),
         vielfalt="Mann, 30–39 Jahre, sehr heller Hauttyp (I), seit einem Tag an Arm, Rumpf und Bein: gut sichtbares Erythem (Bestand: Fitzpatrick II/III und V).",
         hinweise=""),
    dict(case_id="-3674218230973070176", n=1, befund_kurz="Urtikaria-flaechig-Oberschenkel", fachgebiet=F_URT,
         diagnose="Urtikaria (Nesselsucht), akut (Dermatolog:innen-Label „Urticaria“ 100 %)",
         koerperregion="Oberschenkel (Selbstauskunft: auch Arme, Rumpf, Fußrücken)",
         titel="Ausgedehnte akute Urtikaria an den Oberschenkeln",
         beschreibung=("Smartphone-Übersicht der stehenden Beine (Fitzpatrick III) in einem Raum mit Fliesenboden, oben "
                       "Kleidung. Auf den Oberschenkeln flächige, unscharf begrenzte, rote, teils landkartenartig konfluierende "
                       "Quaddeln und Erytheme, zum Knie hin abnehmend; Unterschenkel weitgehend frei."),
         lernhinweise=("Großflächig konfluierende, landkartenartige Quaddeln sind typisch für die akute Urtikaria (Auslöser oft "
                       "Infekte, Medikamente, Nahrungsmittel). Therapie der Wahl: Antihistaminika der 2. Generation."),
         vielfalt="Frau, 18–29 Jahre, Fitzpatrick III: großflächige, landkartenartige Ausprägung in der Übersicht statt einzelner Quaddeln.",
         hinweise=""),
    dict(case_id="-2041150285640312578", n=2, befund_kurz="Tinea-pedis-plantar-Mokassin", fachgebiet=F_MYK,
         diagnose="Tinea pedis (Fußpilz), plantarer Mokassin-Typ (Dermatolog:innen-Label „Tinea“ 71 %)",
         koerperregion="Fußsohle und Ferse",
         titel="Tinea pedis vom Mokassin-Typ – Schuppung an Ferse und Fußsohle",
         beschreibung=("Smartphone-Foto der Fußsohle mit Ferse und Fußinnenrand vor dunklem Hintergrund (Fitzpatrick I–III). "
                       "Die Haut von Ferse und Sohle ist trocken mit feiner, weißlicher, mehlstaubartiger Schuppung und betonten "
                       "Hautlinien; am Fußinnenrand ein schwach geröteter Streifen mit einzelnen kleinen rötlichen Flecken. Am "
                       "Fußrücken durchscheinende Venen, keine Bläschen."),
         lernhinweise=("Der Mokassin-Typ (meist Trichophyton rubrum) zeigt eine diffuse, feine Schuppung der Fußsohle, oft "
                       "beidseitig und chronisch; Nachweis per Nativpräparat (KOH) und Kultur. DD dyshidrotisches Ekzem, "
                       "Psoriasis plantaris, Keratodermie."),
         vielfalt="Mann, 50–59 Jahre: Fußpilz an der Fußsohle – neue Lokalisation/Form neben den Tinea-corporis-Fällen (Kernbild einzeln gesichtet).",
         hinweise="", geprueft="Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"),
    dict(case_id="3774255705985758198", n=1, befund_kurz="Tinea-corporis-Ruecken", fachgebiet=F_MYK,
         diagnose="Tinea corporis (Dermatolog:innen-Label „Tinea“ 100 %)", koerperregion="Seitlicher Rücken/Flanke",
         titel="Tinea corporis am Rücken – querovaler Herd mit papulösem Rand",
         beschreibung=("Smartphone-Nahfoto der seitlichen Rücken- bzw. Flankenregion (Fitzpatrick III), oben links Kleidung. "
                       "Großer, querovaler Herd aus dicht stehenden roten Papeln, die am Rand betont sind; das Zentrum ist etwas "
                       "blasser. In der Umgebung einzelne verstreute rote Papeln."),
         lernhinweise=("Tinea corporis: anuläre Herde mit aktivem, schuppendem oder papulösem Randsaum und zentraler Abblassung; "
                       "Nachweis per KOH-Präparat vor Therapie. Kortisoncremes verschleiern das Bild (Tinea incognita)."),
         vielfalt="Frau, 18–29 Jahre, Fitzpatrick III, seit 1–3 Monaten, Rücken: großer querovaler Herd (Bestand: Unterschenkel bzw. Bein, Fitzpatrick IV–V).",
         hinweise=""),
    dict(case_id="255207051194135479", n=1, befund_kurz="Kontaktekzem-allergisch-streifig-Rumpf", fachgebiet=F_EKZEM,
         diagnose="Allergisches Kontaktekzem (Dermatolog:innen-Label 100 %)", koerperregion="Seitlicher Rumpf/Hüftregion",
         titel="Allergisches Kontaktekzem mit streifenförmigen Bläschen am Rumpf",
         beschreibung=("Smartphone-Nahfoto der seitlichen Rumpf-/Hüftregion bei heller Haut (Fitzpatrick II), unten ein "
                       "Hosenbund. Diagonal verlaufende, streifenförmig angeordnete rote Papeln und Papulovesikel, die zu "
                       "länglichen, leicht krustigen Strichen konfluieren; ringsum einzelne verstreute rote Papeln."),
         lernhinweise=("Lineare, streifige Bläschen sind typisch für eine Pflanzenkontaktdermatitis (z. B. Giftefeu in "
                       "Nordamerika): Der Pflanzensaft wird beim Streifen über die Haut verteilt. DD Herpes zoster "
                       "(dermatombezogen, gruppiert, schmerzhaft)."),
         vielfalt="Mann, 18–29 Jahre, Fitzpatrick II: gleiches streifiges Muster wie der Bestandsfall (Gelenkregion), aber am Rumpf und frisch vesikulös.",
         hinweise=""),
    dict(case_id="9096517364733500072", n=1, befund_kurz="Kontaktekzem-Handgelenk", fachgebiet=F_EKZEM,
         diagnose="Kontaktekzem, allergisch (67 %) bzw. irritativ (33 %) laut Dermatolog:innen-Label", koerperregion="Handgelenk",
         titel="Kontaktekzem am Handgelenk",
         beschreibung=("Smartphone-Foto von Unterarm und Handgelenk auf einem Holztisch, unten links ein Fuß im Hintergrund. "
                       "Auf der Streckseite des Handgelenks ein umschriebener, unscharf begrenzter rötlicher Herd aus kleinen, "
                       "dicht stehenden Papeln; übrige Haut unauffällig."),
         lernhinweise=("Umschriebene Herde an typischen Kontaktstellen (Handgelenk: Uhrarmband, Armband, Nickel, Leder) sprechen "
                       "für ein Kontaktekzem; die Form folgt oft dem Gegenstand. Epikutantest zur Allergensuche, irritative "
                       "Ursachen (Reibung, Schweiß) abgrenzen."),
         vielfalt="Handgelenk als typische Schmuck-/Uhrarmband-Stelle; Alter/Geschlecht nicht angegeben, Hauttyp uneinheitlich bewertet (Dermatolog:innen V, Monk-Skala hell-mittel).",
         hinweise=""),
    dict(case_id="-9203788839127520281", n=1, befund_kurz="Herpes-zoster-Flanke", fachgebiet=F_VIR,
         diagnose="Herpes zoster (Gürtelrose; Dermatolog:innen-Label 78 %)", koerperregion="Rumpf, Flanke/Unterbauch",
         titel="Herpes zoster am Rumpf – gruppierte Bläschen auf rotem Grund",
         beschreibung=("Smartphone-Foto der Flanke bzw. des seitlichen Unterbauchs (Fitzpatrick II–III), unten ein Jeansbund. "
                       "Mehrere Gruppen dicht stehender roter Papeln und Papulovesikel auf geröteter Haut, in zwei "
                       "übereinanderliegenden Clustern bandförmig angeordnet."),
         lernhinweise=("Herpes zoster: gruppierte Bläschen auf erythematösem Grund, halbseitig im Dermatom, oft nach "
                       "Prodromalschmerz; häufiger im Alter. Antivirale Therapie möglichst innerhalb von 72 h; Impfung "
                       "(Totimpfstoff) ab 60 Jahren empfohlen."),
         vielfalt="Frau, 60–69 Jahre (typisches Zoster-Alter), Fitzpatrick II–III, Flanke mit zwei Bläschengruppen (Bestand: Brustwand, oberer Rücken).",
         hinweise=""),
    dict(case_id="1310534854433007924", n=1, befund_kurz="Herpes-zoster-fruehe-Gruppe", fachgebiet=F_VIR,
         diagnose="Herpes zoster (Dermatolog:innen-Label 67 %, Ekzem 33 %)", koerperregion="Rumpf (behaart)",
         titel="Herpes zoster am behaarten Rumpf – kleine Bläschengruppe",
         beschreibung=("Smartphone-Foto des behaarten Rumpfes (Fitzpatrick II), im Hintergrund ein Waschbecken. Rechts oben "
                       "eine umschriebene Gruppe kleiner roter Papeln und Papulovesikel auf leicht gerötetem Grund; übrige "
                       "Haut mit einzelnen kleinen Pigmentmalen."),
         lernhinweise=("Im Frühstadium ist der Zoster oft nur eine kleine Bläschengruppe – entscheidend sind Schmerz oder "
                       "Brennen im Dermatom und die Gruppierung. DD Ekzem, Insektenstiche, Herpes simplex (Rezidive am selben Ort)."),
         vielfalt="Mann, 40–49 Jahre, Fitzpatrick II: frühe, kleine Läsionsgruppe; Label nur 67 % Zoster – Gegenstück zum ausgeprägten Band.",
         hinweise=""),
    dict(case_id="-352783143458693731", n=3, befund_kurz="Herpes-zoster-Band-mittlerer-Hauttyp", fachgebiet=F_VIR,
         diagnose="Herpes zoster (Dermatolog:innen-Label 100 %)", koerperregion="Rumpf, behaarte Region (genaue Stelle nicht angegeben)",
         titel="Herpes zoster – bandförmige Bläschen bei mittlerem Hauttyp",
         beschreibung=("Smartphone-Nahfoto behaarter Haut (Fitzpatrick IV). Quer durch das Bild zieht ein Band aus geröteten, "
                       "teils konfluierenden Papeln und klaren bis gelblichen Bläschen; einzelne Bläschen außerhalb des Bandes. "
                       "Umgebende Haut hellbraun mit dunklen Haaren."),
         lernhinweise=("Die bandförmige Anordnung entlang eines Dermatoms ist das Schlüsselzeichen; die Bläschen trüben sich "
                       "nach einigen Tagen ein und verkrusten. Bei Befall von Stirn/Nasenspitze (V1) augenärztliche Mitbeurteilung."),
         vielfalt="Mann, 40–49 Jahre, Fitzpatrick IV, Beginn vor einem Tag (Selbstauskunft): frische, klare Bläschen im Band.",
         hinweise=""),
]

VF_BESTAND = {  # case_id -> Feld „vielfalt“ der bestehenden AUSWAHL-Einträge
    "2600794538114860588": "Frau, 18–29 Jahre, Fitzpatrick V: akutes, nässendes Kontaktekzem am Arm – zeigt das fehlende Erythem auf dunkler Haut.",
    "-6776518044035331491": "Fitzpatrick III, Alter/Geschlecht nicht angegeben: streifenförmige Bläschen an einer Gelenkregion (Pflanzenkontakt-Muster).",
    "-5256429932634187395": "Typischer Fall Ekzem auf dunkler Haut (Fitzpatrick V) am Arm; Alter/Geschlecht nicht angegeben.",
    "-8754678083190860015": "Urtikaria auf dunkler Haut (Fitzpatrick V) – Quaddeln mit kaum sichtbarem Erythem; Alter/Geschlecht nicht angegeben.",
    "-4584149572849454443": "Frau, 30–39 Jahre, Fitzpatrick II/III: typische Urtikaria an Oberschenkel und Knie.",
    "-4696067359335613302": "Typischer Fall Plaque-Psoriasis an der Streckseite, sehr heller Hauttyp (Fitzpatrick I).",
    "159823969875349519": "Sonderform Psoriasis guttata (tropfenförmig) am Oberschenkel, Fitzpatrick II.",
    "3027955585096410174": "Mann, 18–29 Jahre, Fitzpatrick IV: typische Tinea corporis am Unterschenkel.",
    "-4436190302260486173": "Tinea corporis auf dunkler Haut (Fitzpatrick V) am Bein.",
    "-1805033066219157454": "Typischer Herpes zoster an der vorderen Brustwand, Fitzpatrick III.",
    "-4501267961056495678": "Herpes zoster auf dunkler Haut (Fitzpatrick V) am oberen Rücken.",
    "-1542593210179870498": "Einziger Impetigo-Fall (Arm, Fitzpatrick I).",
    "-4606009793409551660": "Frau, 40–49 Jahre, Fitzpatrick III: Insektenstiche an einer Extremität.",
    "3224954486122489674": "Frau, 18–29 Jahre, Fitzpatrick II: Primärmedaillon der Pityriasis rosea an der Flanke.",
    "-191075219310428463": "Frau, 18–29 Jahre, Fitzpatrick V: Pityriasis versicolor auf dunkler Haut.",
    "-5714067641256337982": "Einziger Molluscum-Fall (Arm, Fitzpatrick IV).",
    "-3518984822601104202": "Frau, 18–29 Jahre, Fitzpatrick V: Arzneimittelexanthem am Bein.",
    "1686314235700177799": "Mann, 40–49 Jahre, Fitzpatrick III: leukozytoklastische Vaskulitis (Purpura) an Knie und Unterschenkel.",
    "562561751881066366": "Frau, 18–29 Jahre, Fitzpatrick III: Herpes simplex am Bein (extralabiale Lokalisation).",
    "-1261265309605882327": "Mann, 40–49 Jahre, Fitzpatrick IV: Granuloma anulare am Handrücken.",
}


def cmd_vielfalt():
    df = enrich(load_tables()).set_index("case_id")
    man = kt.Manifest(KEY)
    for a in VF_AUSWAHL:
        r = df.loc[a["case_id"]]
        path, shot = r[f"image_{a['n']}_path"], r[f"image_{a['n']}_shot_type"]
        dst, bearb = prepare(a["case_id"], a["n"], path)
        nn = (f"Bild: SCIN-Datensatz, Google Research (Fall {a['case_id']}), SCIN Data Use License "
              f"({LIZENZ_URL}), ohne Gewähr") + (", bearbeitet" if bearb != "unverändert" else "")
        modal = {"CLOSE_UP": "Nahaufnahme", "AT_AN_ANGLE": "Schrägaufnahme", "AT_DISTANCE": "Übersichtsaufnahme"}[shot]
        man.add(
            staging_datei=str(dst), fachgebiet=a["fachgebiet"],
            modalitaet=f"Klinisches Hautfoto, von der betroffenen Person selbst mit dem Smartphone aufgenommen ({modal})",
            modalitaet_kurz="Hautfoto", koerperregion=a["koerperregion"], befund_kurz=a["befund_kurz"],
            titel=a["titel"], diagnose=a["diagnose"], beschreibung=a["beschreibung"],
            lernhinweise=a["lernhinweise"], patient=_patient(r), label_original=_label_original(r, a["n"]),
            original_id=f"case_id {a['case_id']}, image_{a['n']} ({Path(path).name})",
            original_url=BUCKET + path, datensatz_url=REPO_URL, lizenz="SCIN Data Use License", lizenz_url=LIZENZ_URL,
            urheber=URHEBER, namensnennung=nn, zitation=ZITATION, bearbeitung=bearb, hinweise=_hinweise(a, r),
            geprueft=a.get("geprueft", "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"),
            vielfalt=a["vielfalt"],
        )
        print("ok", a["case_id"], a["n"], r["top"], bearb)
    vf_bestand()


def vf_bestand():
    """Nur das Feld „vielfalt“ der bestehenden Einträge setzen (Reihenfolge und übrige Felder bleiben)."""
    man = kt.Manifest(KEY)
    rows = man.entries()
    for e in rows:
        cid = e["original_id"].split(",")[0].replace("case_id ", "")
        if cid in VF_BESTAND:
            e["vielfalt"] = VF_BESTAND[cid]
    man.path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rows), encoding="utf-8")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "staging"
    if cmd == "kandidaten":
        cmd_kandidaten()
    elif cmd == "kandidaten_verpixeln":
        cmd_kandidaten_verpixeln()
    elif cmd == "verpixeln":
        cmd_verpixeln()
    elif cmd == "vorbereiten":  # nur Bilddateien (zur Sichtung), ohne Manifest: <case_id>:<n>
        tab = enrich(load_tables()).set_index("case_id")
        for arg in sys.argv[2:]:
            cid, n = arg.rsplit(":", 1)
            print(arg, prepare(cid, int(n), tab.loc[cid][f"image_{n}_path"])[1])
    elif cmd == "staging":
        cmd_staging()
        cmd_vielfalt()  # VIELFALT 15.12.2026 wieder anhängen
    elif cmd == "vielfalt_kandidaten":
        cmd_vielfalt_kandidaten()
    elif cmd == "vielfalt":
        cmd_vielfalt()
