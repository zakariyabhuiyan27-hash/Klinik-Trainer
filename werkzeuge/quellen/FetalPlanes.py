"""FETAL_PLANES_DB (Burgos-Artizzu et al. 2020): kuratierte fetale Standardebenen im Ultraschall.

Quelle:   Zenodo-Record 3904280 (DOI 10.5281/zenodo.3904280), Archiv FETAL_PLANES_ZENODO.zip (2,1 GB).
Lizenz:   CC BY 4.0 – Zenodo-API, Feld metadata.license = {"id": "cc-by-4.0"} (geprüft am 15.12.2026).

Ablauf:
1. Metadaten FETAL_PLANES_DB_data.csv (Image_name; Patient_num; Plane; Brain_plane; Operator; US_Machine;
   Train) und README.md per HTTP-Range-Request aus dem ZIP lesen (kt.remote_zip, Blockgröße 256 kB) –
   das Archiv wird NICHT komplett geladen.
2. Kandidaten (intern): je Klasse 12 Bilder von 12 verschiedenen Patientinnen, über die Geräte (Voluson E6,
   Aloka, Voluson S10) gestreut, fester Zufallsstartwert; Kontaktbögen in staging/FetalPlanes/_intern/.
3. Endauswahl (AUSWAHL, feste Liste) nach Sichtung: 8 Klassen (Gehirn transthalamisch, transcerebellär,
   transventrikulär; Abdomen; Femur; Thorax; mütterliche Zervix; Sonstige), je 3–4 verschiedene Patientinnen.
   Ausgeschlossen: Bilder mit Messkalipern/Messwerten, Farbdoppler, Beschriftungen wie „feto b“; keine
   eingebrannten Namen, Daten oder IDs (nur Geräteparameter wie Voreinstellung, Frequenz, Verstärkung).
4. PNG-Dateien unverändert übernehmen (8 bit, max. 961 px), Manifest schreiben.

Aufruf:  python3 -I FetalPlanes.py
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge")
import kt_common as kt

import pandas as pd

KEY = "FetalPlanes"
URL = "https://zenodo.org/api/records/3904280/files/FETAL_PLANES_ZENODO.zip/content"
DATENSATZ_URL = "https://doi.org/10.5281/zenodo.3904280"
URHEBER = ("Burgos-Artizzu XP, Coronado-Gutiérrez D, Valenzuela-Alcaraz B, Bonet-Carne E, Eixarch E, Crispi F, "
           "Gratacós E (BCNatal – Hospital Clínic und Hospital Sant Joan de Déu, Barcelona)")
NAMENSNENNUNG = "Bild: Burgos-Artizzu et al., FETAL_PLANES_DB, Zenodo (2020), CC BY 4.0"
ZITATION = ("Burgos-Artizzu XP, Coronado-Gutiérrez D, Valenzuela-Alcaraz B, et al. Evaluation of deep convolutional "
            "neural networks for automatic classification of common maternal fetal ultrasound planes. Sci Rep "
            "2020;10:10200. doi:10.1038/s41598-020-67076-5. – Datensatz: FETAL_PLANES_DB: Common maternal-fetal "
            "ultrasound images, Zenodo 2020, doi:10.5281/zenodo.3904280.")
PATIENT = "Schwangere, Alter und Gestationsalter im Datensatz nicht angegeben"
GEPRUEFT_KERN = "Ja – Einzelbild visuell geprüft (KI-Sichtung), ärztliche Freigabe empfohlen"
GEPRUEFT_BOGEN = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"
FACH = "Gynäkologie und Geburtshilfe; Pränatalmedizin; Radiologie"

# Klassentexte: (Plane, Brain_plane) -> Titel, Diagnose, Modalität, Körperregion, Lernhinweise, Basissatz
K = {
    "TT": dict(plane=("Fetal brain", "Trans-thalamic"), kurz="Fetales-Gehirn-transthalamisch",
               titel="Fetaler Kopf: transthalamische Ebene",
               diagnose="Standardebene fetales Gehirn, transthalamisch (Normalbefund laut Klassenlabel)",
               mod="Ultraschall transabdominal, 2D-B-Bild, axialer Schnitt des fetalen Kopfes", reg="Fetaler Kopf/Gehirn",
               lern=("Transthalamische Ebene = Messebene für biparietalen Durchmesser (BPD) und Kopfumfang: ovaler "
                     "Schädel, Mittellinie, Cavum septi pellucidi und Thalami sichtbar, Kleinhirn NICHT im Bild. "
                     "Asymmetrie oder fehlendes Cavum septi pellucidi sind abklärungsbedürftig.")),
    "TC": dict(plane=("Fetal brain", "Trans-cerebellum"), kurz="Fetales-Gehirn-transcerebellaer",
               titel="Fetaler Kopf: transcerebelläre Ebene",
               diagnose="Standardebene fetales Gehirn, transcerebellär (Normalbefund laut Klassenlabel)",
               mod="Ultraschall transabdominal, 2D-B-Bild, schräg-axialer Schnitt durch die hintere Schädelgrube",
               reg="Fetaler Kopf/hintere Schädelgrube",
               lern=("Transcerebelläre Ebene: Kleinhirnhemisphären („Hantelform“) mit Vermis und Cisterna magna "
                     "(normal ca. 2–10 mm) – wichtig für Neuralrohrdefekt-Screening (Banana-/Lemon-Sign bei Spina "
                     "bifida) und Dandy-Walker-Fehlbildungen.")),
    "TV": dict(plane=("Fetal brain", "Trans-ventricular"), kurz="Fetales-Gehirn-transventrikulaer",
               titel="Fetaler Kopf: transventrikuläre Ebene",
               diagnose="Standardebene fetales Gehirn, transventrikulär (Normalbefund laut Klassenlabel)",
               mod="Ultraschall transabdominal, 2D-B-Bild, axialer Schnitt des fetalen Kopfes", reg="Fetaler Kopf/Seitenventrikel",
               lern=("Transventrikuläre Ebene: Messung der Seitenventrikel-Weite am Atrium (Hinterhorn, normal "
                     "< 10 mm); der echoreiche Plexus choroideus füllt das Atrium normalerweise weitgehend aus. "
                     "Ventrikulomegalie ist ein wichtiger Marker für ZNS-Fehlbildungen.")),
    "AB": dict(plane=("Fetal abdomen", "Not A Brain"), kurz="Fetales-Abdomen-Querschnitt",
               titel="Fetales Abdomen: Querschnitt (Bauchumfang-Ebene)",
               diagnose="Standardebene fetales Abdomen (Normalbefund laut Klassenlabel)",
               mod="Ultraschall transabdominal, 2D-B-Bild, Querschnitt des fetalen Abdomens", reg="Fetales Abdomen",
               lern=("Messebene für den Abdomenumfang (AC): runder Querschnitt mit Magen links, Nabelvene im Sinus "
                     "portae („J-Form“), Wirbelsäule; Nieren und Herz dürfen NICHT angeschnitten sein. Der AC ist der "
                     "empfindlichste Parameter für Wachstumsrestriktion und Makrosomie.")),
    "FE": dict(plane=("Fetal femur", "Not A Brain"), kurz="Fetaler-Femur-laengs",
               titel="Fetaler Femur: Längsschnitt",
               diagnose="Standardebene fetaler Femur (Normalbefund laut Klassenlabel)",
               mod="Ultraschall transabdominal, 2D-B-Bild, Längsschnitt des fetalen Oberschenkels", reg="Fetaler Oberschenkel (Femur)",
               lern=("Femurlänge (FL): Messung der verknöcherten Diaphyse von Ende zu Ende, Schallstrahl möglichst "
                     "senkrecht zum Knochen. Verkürzte Femora können auf Skelettdysplasie, Wachstumsrestriktion "
                     "oder Chromosomenstörungen hinweisen.")),
    "TH": dict(plane=("Fetal thorax", "Not A Brain"), kurz="Fetaler-Thorax-Vierkammerblick",
               titel="Fetaler Thorax: Vierkammerblick",
               diagnose="Standardebene fetaler Thorax/Herz (Normalbefund laut Klassenlabel)",
               mod="Ultraschall transabdominal, 2D-B-Bild, Querschnitt des fetalen Thorax", reg="Fetaler Thorax/Herz",
               lern=("Vierkammerblick: Herz nimmt ca. ein Drittel des Thorax ein, Herzachse ca. 45° nach links, zwei "
                     "gleich große Vorhöfe und Kammern, intaktes Kammerseptum, Foramen ovale. Viele schwere "
                     "Herzfehler fallen bereits hier auf (z. B. hypoplastisches Linksherz, AV-Kanal).")),
    "CX": dict(plane=("Maternal cervix", "Not A Brain"), kurz="Muetterliche-Zervix-transvaginal",
               titel="Mütterliche Zervix: transvaginaler Längsschnitt",
               diagnose="Standardebene mütterliche Zervix (Zervixlängenmessung), Klassenlabel ohne Befundangabe",
               mod="Ultraschall transvaginal, 2D-B-Bild, sagittaler Längsschnitt der Zervix", reg="Mütterliche Zervix uteri",
               lern=("Zervixlänge transvaginal vom inneren zum äußeren Muttermund entlang des Zervikalkanals messen; "
                     "< 25 mm vor 24 SSW gilt als Risikomarker für Frühgeburt. Trichterbildung (Funneling) am inneren "
                     "Muttermund beachten.")),
    "OT": dict(plane=("Other", "Not A Brain"), kurz="Sonstige-fetale-Ebene",
               titel="Sonstige fetale Ultraschallebene",
               diagnose="Klasse „Other“ (keine der Standardebenen der Studie), Normalbefund nicht angegeben",
               mod="Ultraschall transabdominal, 2D-B-Bild", reg="Fet (siehe Beschreibung)",
               lern=("Neben den Biometrie-Ebenen gehören Wirbelsäule, Extremitäten, Gesicht, Nieren und Herz-"
                     "Ausflusstrakte zum Organscreening (ca. 20 SSW). Die Zuordnung der Ebene ist Voraussetzung für "
                     "jede Messung.")),
}

# Endauswahl: (Klasse, Bildname, Kernbild?, spezifische Beschreibung, Vielfalt)
AUSWAHL = [
    ("TT", "Patient00767_Plane3_1_of_3", True,
     "Ovaler, glatt begrenzter Schädel; durchgehendes Mittellinienecho (Falx), zentral die echoarmen Thalami und davor das "
     "kleine, kastenförmige echofreie Cavum septi pellucidi. Die schallkopfnahe Hemisphäre ist durch Reverberationen "
     "überlagert, die schallkopfferne gut beurteilbar. Am linken Bildrand angeschnittene fetale Körperanteile.",
     "Typischer Fall (Voluson E6, Voreinstellung „2. Trim.“): großer, bildfüllender Kopf mit gut sichtbarem Cavum septi pellucidi."),
    ("TT", "Patient01022_Plane3_5_of_5", False,
     "Ovaler Schädel in der Bildmitte mit Mittellinienecho und zentral gelegenen Strukturen (Thalami), darüber "
     "Uteruswand und Fruchtwasser. Laut Kontaktbogen symmetrische Ebene ohne Kleinhirnanschnitt.",
     "Andere Patientin, gleiches Gerät (Voluson E6), Kopf etwas kleiner im Bild, Sektorbild mit Fruchtwasser oberhalb."),
    ("TT", "Patient01486_Plane3_3_of_3", False,
     "Kleiner, rundlich-ovaler Kopf rechts im Bild mit deutlichem Mittellinienecho; links Plazenta bzw. Uteruswand. Rechts "
     "oben eingeblendeter Bildzähler und Bildrate (Aloka).",
     "Anderes Gerät (Aloka) und kleinerer Kopf (früheres Gestationsalter oder geringere Vergrößerung), Kopf exzentrisch."),
    ("TT", "Patient01718_Plane3_2_of_4", False,
     "Kräftiges Schädelecho, Mittellinie und zentrale echoarme Thalami; links fetaler Körper bzw. Plazenta. Rechts oben "
     "Geräteparameter (Voluson S10).",
     "Drittes Gerät (Voluson S10) mit kontrastreicherer Darstellung; Kopf leicht schräg angeschnitten."),
    ("TC", "Patient01028_Plane3_3_of_3", True,
     "Kleines Sektorbild: Schädel quer angeschnitten, Mittellinienecho; schallkopffern in der hinteren Schädelgrube "
     "echoreiche Strukturen von Kleinhirn und Vermis mit Schallschatten der Schädelbasis darunter, seitlich echofreie "
     "Liquorräume. Rechts oben Bildzähler/Bildrate (Aloka). Bildqualität mittel.",
     "Typischer Fall laut Expertenlabel; kleines Sektorbild (Aloka) mit deutlichem Schallschatten der Schädelbasis."),
    ("TC", "Patient01712_Plane3_5_of_5", False,
     "Ovaler Schädel mit Mittellinienecho und deutlich abgrenzbaren, echoreichen Strukturen der hinteren Schädelgrube; "
     "umgebendes Fruchtwasser. Geräteparameter rechts oben (Voluson S10).",
     "Anderes Gerät (Voluson S10), kontrastreiche Darstellung der Hirnstrukturen, Kopf zentral im Bild."),
    ("TC", "Patient01044_Plane3_3_of_5", False,
     "Großer ovaler Schädel, Mittellinie; Strukturen der hinteren Schädelgrube am rechten Kopfpol. Rechts oben "
     "Geräteeinblendung (Voluson E6).",
     "Voluson E6, Kopf quer liegend und bildfüllend – Orientierung der hinteren Schädelgrube zur Seite statt nach unten."),
    ("TC", "Patient01675_Plane3_2_of_2", False,
     "Rundlicher Schädel im Sektorbild mit Mittellinie und echoreichen Strukturen der hinteren Schädelgrube; Bildrand mit "
     "Uteruswand. Bildzähler rechts oben (Aloka).",
     "Aloka, kleinerer Kopf (früheres Gestationsalter oder geringere Vergrößerung)."),
    ("TV", "Patient00789_Plane3_3_of_3", True,
     "Vergrößerter Ausschnitt: ovaler Schädel mit Mittellinienecho; im Hinterhorn (Atrium) des Seitenventrikels der "
     "echoreiche, ovale Plexus choroideus (Bildmitte rechts), umgeben von echofreiem Liquor, Ventrikelwände als helle "
     "Linien. Bildzähler rechts oben (Aloka).",
     "Typischer Fall mit gezoomter Darstellung (Aloka): Plexus choroideus im Atrium besonders gut sichtbar."),
    ("TV", "Patient01151_Plane3_7_of_13", False,
     "Ovaler Schädel mit Mittellinie; im Fernfeld echofreier Seitenventrikel (Hinterhorn) mit Plexus choroideus. "
     "Geräteeinblendung rechts oben (Voluson E6).",
     "Voluson E6, nicht gezoomt; Seitenventrikel im schallkopffernen Hemisphärenanteil."),
    ("TV", "Patient00804_Plane3_1_of_5", False,
     "Großer ovaler Schädel, Mittellinienecho, im hinteren Anteil echofreier Seitenventrikel mit Plexus. Rechts oben "
     "Geräteparameter (Voluson E6).",
     "Voluson E6, Kopf bildfüllend; andere Patientin, andere Kopfposition."),
    ("TV", "Patient01410_Plane3_1_of_1", False,
     "Ovaler Schädel im Sektorbild mit kontrastreich abgebildeten Hirnstrukturen und Seitenventrikel; Geräteparameter "
     "rechts oben (Voluson S10).",
     "Drittes Gerät (Voluson S10), schmalerer Sektor, Kopf kleiner im Bild."),
    ("AB", "Patient01775_Plane2_1_of_1", True,
     "Runder Querschnitt des fetalen Abdomens mit glatter Bauchwand: links oben der echofreie Magen, mittig die "
     "bogenförmige Nabelvene im Übergang zum Sinus portae („J-Form“), umgebendes homogenes Leberparenchym, am Rand "
     "Rippenanschnitte. Oberhalb die mütterliche Bauchwand. Geräteeinblendung „2. Trim.“ (Voluson E6).",
     "Typischer Fall der AC-Messebene mit Magen und Nabelvene (Voluson E6)."),
    ("AB", "Patient01545_Plane2_2_of_2", False,
     "Rundlicher Abdomenquerschnitt mit echofreiem Magen und Nabelvene; angrenzende fetale Extremitäten am rechten Rand. "
     "Bildzähler rechts oben (Aloka).",
     "Anderes Gerät (Aloka), Magen größer, benachbarte Extremitäten im Bild."),
    ("AB", "Patient01509_Plane2_1_of_1", False,
     "Kleiner runder Abdomenquerschnitt mit Magenblase, umgeben von Fruchtwasser und Uteruswand; Geräteparameter "
     "rechts oben (Voluson S10).",
     "Voluson S10, Abdomen klein im Bild (frühere Schwangerschaftswoche oder geringe Vergrößerung)."),
    ("AB", "Patient01299_Plane2_1_of_1", False,
     "Runder Querschnitt mit großem echofreiem Magen und Lebergewebe, umgeben von Fruchtwasser; Geräteeinblendung "
     "rechts oben (Voluson E6).",
     "Voluson E6, auffallend großer, gut gefüllter Magen – normale Variante der Magenfüllung."),
    ("FE", "Patient00775_Plane5_1_of_1", True,
     "Längsschnitt des Femurs: lange, gerade, echoreiche Diaphyse mit Schallschatten, leicht schräg im Bild verlaufend, "
     "umgeben von den Weichteilen des Oberschenkels; Knochenenden unscharf. Rechts oben Voreinstellung „3. Trim.“ "
     "(Voluson E6).",
     "Typischer Fall aus dem dritten Trimenon (Geräte-Voreinstellung), langer Femur, bildfüllend."),
    ("FE", "Patient01001_Plane5_1_of_1", False,
     "Echoreicher, gerader Femurschaft schräg im Bild mit dorsalem Schallschatten; darunter Fruchtwasser. "
     "Geräteeinblendung rechts oben (Voluson E6).",
     "Voluson E6, Femur schräg ansteigend; andere Patientin."),
    ("FE", "Patient00768_Plane5_1_of_2", False,
     "Waagrecht liegender Femurschaft mit Schallschatten, umgebende Weichteile; Bildzähler rechts oben (Aloka).",
     "Anderes Gerät (Aloka), Femur nahezu horizontal – ideale Messposition."),
    ("FE", "Patient00855_Plane5_3_of_3", False,
     "Femurschaft schräg im Bild unterhalb von Fruchtwasser, Weichteile des Oberschenkels; Bildzähler rechts oben (Aloka).",
     "Aloka, Femur von Fruchtwasser umgeben, schräge Lage."),
    ("TH", "Patient01737_Plane6_1_of_1", True,
     "Querschnitt des fetalen Thorax im Vierkammerblick: Herz mit zwei Vorhöfen und zwei Kammern, Kammerseptum und "
     "AV-Klappenebene erkennbar; umgebendes, mäßig echoreiches Lungengewebe, im Fernfeld Rippen und Wirbelsäule. "
     "Geräteeinblendung „2. Trim.“ (Voluson E6).",
     "Typischer Fall des Vierkammerblicks (Voluson E6)."),
    ("TH", "Patient01356_Plane6_1_of_4", False,
     "Vierkammerblick mit echofreien Herzhöhlen und Septum, umgeben von Lungengewebe; Geräteeinblendung rechts oben "
     "(Voluson E6).",
     "Andere Patientin, Herz größer im Bild (stärkere Vergrößerung)."),
    ("TH", "Patient00739_Plane6_1_of_2", False,
     "Thoraxquerschnitt im Sektorbild mit Herz im Vierkammerblick; rechts oben Spalte mit Geräteparametern (Aloka, "
     "kardiale Voreinstellung).",
     "Anderes Gerät (Aloka) mit kardialer Voreinstellung, schmaler Sektor."),
    ("TH", "Patient01408_Plane6_1_of_2", False,
     "Thoraxquerschnitt mit Herz (Vierkammerblick) und umgebender Lunge, Wirbelsäulenanschnitt; Geräteparameter rechts "
     "oben (Voluson S10).",
     "Drittes Gerät (Voluson S10), Thorax kleiner im Bild, Wirbelsäule gut sichtbar."),
    ("CX", "Patient01679_Plane4_1_of_9", True,
     "Transvaginaler Längsschnitt: oben die Schallkopfspitze (halbkreisförmig), darunter das Zervixgewebe mit einer "
     "echoreichen Linie entlang des Zervikalkanals; links ein echofreier Raum (Fruchtwasser bzw. Blase, im Einzelbild "
     "nicht sicher zuzuordnen), rechts ein kräftiges bogenförmiges Grenzecho. Voreinstellung „Cervix“ (Voluson E6).",
     "Typischer Fall der Zervixlängenmessung (Voluson E6, Cervix-Voreinstellung); Messung selbst nicht eingezeichnet."),
    ("CX", "Patient00261_Plane4_1_of_1", False,
     "Transvaginales Sektorbild mit Schallkopfspitze oben und homogen echogenem Zervixgewebe; links oben Einblendung "
     "„IM: 0.6“ (Geräteparameter).",
     "Anderes Gerät (Aloka), breiter Sektor; Zervix gleichmäßig echogen."),
    ("CX", "Patient01610_Plane4_2_of_2", False,
     "Transvaginaler Längsschnitt mit Zervixgewebe; entlang des Kanals kleine rundliche echofreie Strukturen (am "
     "ehesten Retentionszysten/Ovula Nabothi). Geräteparameter rechts oben (Voluson S10).",
     "Voluson S10; Besonderheit: kleine zystische Strukturen in der Zervix (häufige Normvariante)."),
    ("OT", "Patient00832_Plane1_21_of_21", True,
     "Längsschnitt (sagittal) durch den fetalen Rumpf mit der Wirbelsäule: perlschnurartige Reihe echoreicher "
     "Wirbelkörper-Ossifikationszentren im Bogen, davor die Rumpforgane. Bildzähler rechts oben (Aloka).",
     "Typischer Fall der Klasse „Other“: Wirbelsäule längs – nicht Teil der Biometrie, aber Standard im Organscreening."),
    ("OT", "Patient01757_Plane1_1_of_1", False,
     "Anschnitt einer fetalen Extremität mit langem, echoreichem Röhrenknochen und weiteren Knochenanteilen im "
     "Fruchtwasser; genaue Ebene im Datensatz nicht angegeben. Geräteeinblendung rechts oben (Voluson E6).",
     "Extremität statt Rumpf (Klasse „Other“), Voluson E6."),
    ("OT", "Patient01326_Plane1_1_of_1", False,
     "Fetale Extremität mit langem Röhrenknochen und angrenzenden Weichteilen bzw. Gelenkanteilen; genaue Ebene im "
     "Datensatz nicht angegeben. Geräteeinblendung rechts oben (Voluson E6).",
     "Weitere Patientin, Extremitätenanschnitt in anderer Lage (Klasse „Other“)."),
]


def main():
    raw = kt.raw_dir(KEY)
    st = kt.staging_dir(KEY)
    csv = raw / "FETAL_PLANES_DB_data.csv"
    z = kt.remote_zip(URL, resolve_once=True, block_size=1 << 18)
    if not csv.exists():
        csv.write_bytes(z.read("FETAL_PLANES_DB_data.csv"))
    df = pd.read_csv(csv, sep=";")
    df.columns = [c.strip() for c in df.columns]
    df = df.set_index("Image_name")
    kand = st / "_intern" / "kand"
    man = kt.Manifest(KEY)
    patienten = set()
    erzeugt = set()
    for kl, name, kern, text, vielfalt in AUSWAHL:
        k = K[kl]
        r = df.loc[name]
        assert (r.Plane, r.Brain_plane) == k["plane"], (name, r.Plane, r.Brain_plane)
        assert r.Patient_num not in patienten, f"Patientin doppelt: {r.Patient_num}"
        patienten.add(r.Patient_num)
        quelle = kand / f"{kl}_{name}.png"
        daten = quelle.read_bytes() if quelle.exists() else z.read(f"Images/{name}.png")
        out = st / f"fetalplanes_{name}_{k['kurz']}.png"
        out.write_bytes(daten)                      # unverändert
        erzeugt.add(str(out))
        sono = "transvaginal" if kl == "CX" else "transabdominal"
        man.add(
            quelle_key=KEY, staging_datei=str(out), fachgebiet=FACH, modalitaet=k["mod"],
            modalitaet_kurz="Sono-Zervix" if kl == "CX" else "Sono-Fetal", koerperregion=k["reg"],
            befund_kurz=k["kurz"], titel=k["titel"], diagnose=k["diagnose"],
            beschreibung=(f"Ultraschall ({sono}, 2D-B-Bild, Gerät {r.US_Machine}). " + text),
            lernhinweise=k["lern"], patient=PATIENT,
            label_original=(f"Plane={r.Plane}; Brain_plane={r.Brain_plane}; Patient_num={r.Patient_num}; "
                            f"Operator={r.Operator}; US_Machine={r.US_Machine}"),
            original_id=f"Images/{name}.png", original_url=f"{URL}#Images/{name}.png", datensatz_url=DATENSATZ_URL,
            lizenz="CC BY 4.0", lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"], urheber=URHEBER,
            namensnennung=NAMENSNENNUNG, zitation=ZITATION, bearbeitung="unverändert (PNG aus dem ZIP-Archiv extrahiert)",
            hinweise=("Ebenenklasse laut Expertenlabel des Datensatzes (eine Fachärztin für Pränatalmedizin); keine "
                      "Befund- oder Messangaben im Datensatz. Im Bild eingeblendete Geräteparameter (z. B. Voreinstellung, "
                      "Verstärkung, Bildrate), keine Namen, Daten oder IDs. Gestationsalter nicht angegeben."),
            geprueft=GEPRUEFT_KERN if kern else GEPRUEFT_BOGEN, vielfalt=vielfalt,
        )
    for row in man.entries():
        if row["staging_datei"] not in erzeugt:
            man.remove(row["staging_datei"])
    print("Manifest:", len(man.entries()), "Einträge,", len(patienten), "Patientinnen")


if __name__ == "__main__":
    main()
