"""HC18 (van den Heuvel et al. 2018): fetaler Kopfumfang im 2D-Ultraschall, verschiedene Schwangerschaftsalter.

Quelle:   Zenodo-Record 1327317 (DOI 10.5281/zenodo.1327317): training_set.zip (133 MB, 999 Bilder + je eine
          Annotation „<name>_Annotation.png“ mit der von Experten gezeichneten Kopfumfang-Ellipse) und
          training_set_pixel_size_and_HC.csv (Pixelgröße in mm, Kopfumfang in mm).
Lizenz:   CC BY 4.0 – Zenodo-API, Feld metadata.license = {"id": "cc-by-4.0"} (geprüft am 15.12.2026).

Ablauf:
1. CSV laden; Bilder und Annotationen gezielt per HTTP-Range-Request aus dem ZIP lesen (kt.remote_zip).
2. Auswahl (feste Liste): 5 verschiedene Schwangere (verschiedene Nummern im Dateinamen) über die ganze
   Spannweite des Kopfumfangs (57–289 mm, spätes 1. bis 3. Trimenon); Kandidaten je Zielwert per Kontaktbogen
   gesichtet (staging/HC18/_intern/). Die Bilder sind vom Datensatz bereits anonymisiert (schwarze
   Abdeckfelder); sichtbar bleibt nur eine schwache Gerätebezeichnung links oben.
3. Original unverändert übernehmen (PNG 800 × 540, 8 bit) und je eine „_markiert“-Fassung mit der
   Experten-Ellipse (grün) aus der Annotation erzeugen.
4. Manifest; Schwangerschaftsalter ist im Datensatz nicht angegeben und wird nur rechnerisch aus dem
   Kopfumfang geschätzt (Hadlock 1984: SSW = 8,96 + 0,540·KU + 0,0003·KU³, KU in cm).

Aufruf:  python3 -I HC18.py
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge")
import kt_common as kt

import numpy as np
import pandas as pd
from PIL import Image
from scipy import ndimage

KEY = "HC18"
ZIP = "https://zenodo.org/api/records/1327317/files/training_set.zip/content"
CSV = "https://zenodo.org/api/records/1327317/files/training_set_pixel_size_and_HC.csv/content"
DATENSATZ_URL = "https://doi.org/10.5281/zenodo.1327317"
URHEBER = "van den Heuvel TLA, de Bruijn D, de Korte CL, van Ginneken B (Radboud University Medical Center, Nijmegen)"
NAMENSNENNUNG = "Bild: van den Heuvel et al., HC18, Zenodo (2018), CC BY 4.0"
ZITATION = ("van den Heuvel TLA, de Bruijn D, de Korte CL, van Ginneken B. Automated measurement of fetal head "
            "circumference using 2D ultrasound images. PLoS ONE 2018;13(8):e0200412. doi:10.1371/journal.pone.0200412. "
            "– Datensatz: Zenodo 2018, doi:10.5281/zenodo.1327317.")
LERN = ("Der Kopfumfang (KU/HC) wird in der transthalamischen Ebene als Ellipse entlang der äußeren Schädelkontur "
        "gemessen und mit Perzentilenkurven verglichen; zusammen mit BPD, Abdomenumfang und Femurlänge dient er der "
        "Schätzung von Gewicht und Wachstum. KU < 3. Perzentile: Mikrozephalie abklären; im ersten Trimenon wird das "
        "Gestationsalter besser über die Scheitel-Steiß-Länge bestimmt.")

AUSWAHL = [
    ("001_HC.png",
     "Kleiner, rundlicher Kopfquerschnitt mit dünnem, echoreichem Schädelknochen und Mittellinienecho; die echoreichen "
     "Plexus choroidei füllen die Seitenventrikel weitgehend aus. Links des Kopfes die echofreie Fruchthöhle, darunter "
     "Plazenta bzw. Uteruswand.",
     "Frühester Fall der Reihe (spätes erstes Trimenon): kleiner runder Kopf, im Verhältnis große Plexus choroidei."),
    ("185_HC.png",
     "Ovaler Kopfquerschnitt mit kräftigem Schädelecho, das seitlich durch Schallauslöschung unterbrochen erscheint; "
     "zarte Mittellinie und echoarmes Hirngewebe, der Kopf füllt einen Großteil des Bildes. Umgebend Fruchtwasser und "
     "Uteruswand.",
     "Frühes zweites Trimenon: Schädelknochen schon kräftig echogen, Hirnstrukturen noch wenig differenziert."),
    ("288_HC.png",
     "Ovaler Kopf mit durchgehendem Schädelecho, Mittellinienecho und angrenzenden zentralen Strukturen; im Hirnparenchym "
     "echoreiche Plexus-Anteile. Oberhalb mütterliche Bauchwand, seitlich Fruchtwasser.",
     "Typisches Zweittrimester-Screening (um 20 SSW): vollständige, glatte Schädelellipse."),
    ("703_HC.png",
     "Großer, bildfüllender ovaler Kopf mit durchgehendem Schädelecho; zentral die Mittellinie mit kastenförmigem, "
     "echofreiem Cavum septi pellucidi und den Thalami. Die schallkopfnahe Hemisphäre ist durch Reverberationen "
     "aufgehellt.",
     "Spätes zweites/frühes drittes Trimenon: Kopf füllt das Bild, Cavum septi pellucidi gut sichtbar."),
    ("735_HC.png",
     "Kopfquerschnitt mit lateral oben lückenhafter Schädelkontur (Schallauslöschung durch die verknöcherte Kalotte); "
     "die schallkopfnahe Hemisphäre ist überlagert, in der schallkopffernen Hemisphäre sind Gyri und Sulci als "
     "echoreiche Linien erkennbar. Unterhalb des Schädels Schallschatten.",
     "Drittes Trimenon: fortgeschrittene Gyrierung und zunehmende Schallschatten der Kalotte erschweren die Messung."),
]


def hadlock(hc_mm: float) -> float:
    c = hc_mm / 10.0
    return 8.96 + 0.540 * c + 0.0003 * c ** 3


def main():
    raw = kt.raw_dir(KEY)
    st = kt.staging_dir(KEY)
    df = pd.read_csv(kt.download(CSV, raw / "training_set_pixel_size_and_HC.csv")).set_index("filename")
    z = None
    man = kt.Manifest(KEY)
    erzeugt, nummern = set(), set()
    for name, text, vielfalt in AUSWAHL:
        nr = name.split("_")[0]
        assert nr not in nummern
        nummern.add(nr)
        hc, px = float(df.loc[name, "head circumference (mm)"]), float(df.loc[name, "pixel size(mm)"])
        for suf in ("", "_Annotation"):
            p = raw / name.replace(".png", suf + ".png")
            if not p.exists():
                z = z or kt.remote_zip(ZIP, resolve_once=True, block_size=1 << 18)
                p.write_bytes(z.read("training_set/" + p.name))
        ssw = hadlock(hc)
        ssw_txt = ("spätes erstes Trimenon (rechnerisch ca. 11.–12. SSW, Formel unterhalb 14 SSW nur grob)"
                   if hc < 80 else f"rechnerisch ca. {ssw:.0f}. SSW")
        hc_txt = f"{hc:.1f}".replace(".", ",")
        stamm = f"hc18_{name[:-4]}_Fetaler-Kopfumfang-{hc:.0f}mm"
        out = st / f"{stamm}.png"
        out.write_bytes((raw / name).read_bytes())                   # Original unverändert
        # markierte Fassung: Experten-Ellipse grün, 2 px breit
        img = np.array(Image.open(raw / name).convert("L"))
        ann = np.array(Image.open(raw / name.replace(".png", "_Annotation.png")).convert("L")) > 127
        assert ann.shape == img.shape and ann.sum() > 100
        linie = ndimage.binary_dilation(ann, iterations=1)
        rgb = np.stack([img] * 3, axis=-1)
        rgb[linie] = (40, 220, 60)
        out_m = st / f"{stamm}_markiert.png"
        Image.fromarray(rgb).save(out_m, optimize=True)
        gemeinsam = dict(
            quelle_key=KEY, fachgebiet="Gynäkologie und Geburtshilfe; Pränatalmedizin",
            modalitaet="Ultraschall transabdominal, 2D-B-Bild, axialer Schnitt des fetalen Kopfes (Kopfumfang-Ebene)",
            modalitaet_kurz="Sono-Fetal", koerperregion="Fetaler Kopf",
            diagnose=f"Fetale Kopfbiometrie, Kopfumfang laut Datensatz {hc_txt} mm (kein pathologischer Befund angegeben)",
            lernhinweise=LERN,
            patient=f"Schwangere, Alter nicht angegeben; Gestationsalter nicht angegeben ({ssw_txt} aus dem Kopfumfang)",
            label_original=f"{name}: pixel size(mm)={px:.6f}; head circumference (mm)={hc:.2f}; Annotation: {name[:-4]}_Annotation.png",
            original_id=f"training_set/{name}", original_url=f"{ZIP}#training_set/{name}", datensatz_url=DATENSATZ_URL,
            lizenz="CC BY 4.0", lizenz_url=kt.LIZENZ_URLS["CC BY 4.0"], urheber=URHEBER, zitation=ZITATION,
            hinweise=("Kopfumfang laut Datensatz (von einer erfahrenen Sonographerin gezeichnete Ellipse); Gestationsalter "
                      "nicht im Datensatz, nur rechnerische Schätzung nach Hadlock. Vom Datensatz anonymisiert: schwarze "
                      "Abdeckfelder rechts oben/unten, schwach sichtbare Gerätebezeichnung links oben, keine Patientendaten."),
            geprueft="Ja – Bild visuell geprüft (KI-Sichtung, Kontaktbogen 640 px), ärztliche Freigabe empfohlen",
        )
        man.add(staging_datei=str(out), befund_kurz=f"Fetaler-Kopfumfang-{hc:.0f}mm",
                titel=f"Fetaler Kopf: Kopfumfang {hc:.0f} mm ({'1. Trimenon' if hc < 80 else f'ca. {ssw:.0f}. SSW'})",
                beschreibung=(f"Axialer Ultraschallschnitt des fetalen Kopfes (Pixelgröße {px:.3f} mm). " + text
                              + f" Kopfumfang laut Datensatz {hc_txt} mm."),
                namensnennung=NAMENSNENNUNG, bearbeitung="unverändert", vielfalt=vielfalt, **gemeinsam)
        man.add(staging_datei=str(out_m), befund_kurz=f"Fetaler-Kopfumfang-{hc:.0f}mm-markiert",
                titel=f"Fetaler Kopf: Kopfumfang-Ellipse eingezeichnet ({hc:.0f} mm)",
                beschreibung=(f"Gleiches Bild wie die unmarkierte Fassung, zusätzlich die grüne Experten-Ellipse entlang der "
                              f"äußeren Schädelkontur (Kopfumfang {hc_txt} mm). " + text),
                namensnennung=NAMENSNENNUNG + ", bearbeitet",
                bearbeitung=("Kopfumfang-Ellipse aus der Experten-Annotation (" + name[:-4] + "_Annotation.png) grün "
                             "eingezeichnet (Linie um 1 px verbreitert), Bild dafür in RGB umgewandelt, sonst unverändert"),
                vielfalt="Markierte Lernfassung zum gleichen Bild: zeigt, wo die Kopfumfang-Ellipse anzulegen ist.",
                **gemeinsam)
        erzeugt |= {str(out), str(out_m)}
    for row in man.entries():
        if row["staging_datei"] not in erzeugt:
            man.remove(row["staging_datei"])
    print("Manifest:", len(man.entries()), "Einträge")


if __name__ == "__main__":
    main()
