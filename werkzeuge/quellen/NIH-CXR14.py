"""NIH ChestX-ray14 (NIH Clinical Center) – kuratierte Auswahl für Klinik Trainer.

Herkunft aller Bilder: Box-Freigabe des NIH Clinical Center
    https://nihcc.app.box.com/v/ChestXray-NIHCC
Einzeldateien werden über den öffentlichen Box-Download-Link geladen:
    https://nihcc.app.box.com/index.php?rm=box_download_shared_file&vanity_name=ChestXray-NIHCC&file_id=f_<ID>
(Weiterleitung auf public.boxcloud.com, Range-fähig).

Lizenz (verifiziert in FAQ_CHESTXRAY.pdf, Q04, file_id f_249502714403):
    "The usage of the data set is unrestricted. But you should provide the link to our
     original download site, acknowledge the NIH Clinical Center and provide a citation
     to our CVPR 2017 paper."

Ablauf (Aufruf immer mit ``python3 -I``):
    python3 -I NIH-CXR14.py meta      # CSV/PDF-Metadaten laden
    python3 -I NIH-CXR14.py extract   # Kandidaten aus images_006 (und ggf. images_001) streamen
    python3 -I NIH-CXR14.py sheets    # Kontaktbögen zur Vorauswahl (staging/_intern)
    python3 -I NIH-CXR14.py build     # ausgewählte Bilder + markierte Fassungen + manifest.jsonl

Die tar.gz-Teile (2–4 GB) werden NICHT gespeichert: sie werden per HTTP gestreamt
(bei Abbruch Fortsetzung per Range-Request) und nur die Kandidaten-PNGs werden
nach raw/NIH-CXR14/kandidaten/ geschrieben.
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E401

import io
import json
import shutil
import tarfile
import time
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw

KEY = "NIH-CXR14"
RAW = kt.raw_dir(KEY)
KAND = RAW / "kandidaten"
STAGE = kt.staging_dir(KEY)
INTERN = STAGE / "_intern"

BOX = ("https://nihcc.app.box.com/index.php?rm=box_download_shared_file"
       "&vanity_name=ChestXray-NIHCC&file_id=")
DATENSATZ_URL = "https://nihcc.app.box.com/v/ChestXray-NIHCC"
META_FILES = {
    "BBox_List_2017.csv": "f_219760940956",
    "Data_Entry_2017_v2020.csv": "f_219760887468",
    "README_CHESTXRAY.pdf": "f_220660789610",
    "FAQ_CHESTXRAY.pdf": "f_249502714403",
    "LOG_CHESTXRAY.pdf": "f_249505703122",
}
# file_ids der Bildarchive (aus dem JSON der Ordnerseite .../folder/37178474737)
TAR_IDS = {
    1: "f_219764235225", 2: "f_219767703471", 3: "f_219770039352", 4: "f_221185642661",
    5: "f_219776556743", 6: "f_219777758783", 7: "f_220610700915", 8: "f_219776273384",
    9: "f_219782291318", 10: "f_219781375034", 11: "f_219777519815", 12: "f_219778785923",
}
TEILE = [6, 1]  # gestreamte Archivteile (max. 2); Teil 1 ist mit 2 GB der kleinste
# zusätzliche Einzel-Label-Klassen je Teil (Teil 6 enthielt nur einen klar sichtbaren Pneumothorax)
EXTRA_EINZEL = {1: ["Pneumothorax"]}

# Laut LOG_CHESTXRAY.pdf (10/09/2026) pixelidentische Duplikate -> meiden
DUPLIKATE = {
    "00005681_024.png", "00027864_003.png", "00012388_000.png", "00017214_007.png",
    "00027864_000.png", "00028328_000.png", "00012388_001.png", "00005403_024.png",
    "00005537_011.png", "00007108_008.png", "00027864_002.png", "00008182_001.png",
    "00011504_008.png", "00027864_001.png", "00028591_002.png", "00029402_001.png",
    "00029476_004.png",
}


def tar_url(part: int) -> str:
    return BOX + TAR_IDS[part]


def tar_teil(sorted_index: int) -> int:
    """Archivteil eines Bildes: Teil 1 = erste 4999 Bilder (sortiert), danach je 10 000."""
    return 1 if sorted_index < 4999 else 2 + (sorted_index - 4999) // 10000


# --------------------------------------------------------------------------- Metadaten
def meta():
    for name, fid in META_FILES.items():
        kt.download(BOX + fid, RAW / name)
    print("Metadaten geladen:", sorted(p.name for p in RAW.iterdir()))


def tabellen():
    de = pd.read_csv(RAW / "Data_Entry_2017_v2020.csv").sort_values("Image Index").reset_index(drop=True)
    de["teil"] = [tar_teil(i) for i in range(len(de))]
    de["nlab"] = de["Finding Labels"].str.count(r"\|") + 1
    bb = pd.read_csv(RAW / "BBox_List_2017.csv")
    bb = bb.iloc[:, :6]
    bb.columns = ["img", "finding", "x", "y", "w", "h"]
    return de, bb


# --------------------------------------------------------------------------- Streaming
class ResumableStream(io.RawIOBase):
    """Liest eine große HTTP-Datei sequenziell; bei Verbindungsabbruch wird per Range fortgesetzt."""

    def __init__(self, url: str, retries: int = 8):
        super().__init__()
        self.url, self.pos, self.retries = url, 0, retries
        self._open()

    def _open(self):
        hdr = {"Range": f"bytes={self.pos}-"} if self.pos else {}
        self.r = kt._sess().get(self.url, stream=True, timeout=120, headers=hdr)
        if self.pos and self.r.status_code != 206:
            raise RuntimeError(f"Fortsetzung nicht möglich (HTTP {self.r.status_code})")
        self.r.raise_for_status()

    def readable(self):
        return True

    def readinto(self, b):
        for attempt in range(self.retries):
            try:
                data = self.r.raw.read(len(b), decode_content=False)
                n = len(data)
                b[:n] = data
                self.pos += n
                return n
            except Exception as e:  # noqa: BLE001
                print(f"  Abbruch bei Byte {self.pos}: {e} -> setze fort", flush=True)
                time.sleep(3 * (attempt + 1))
                self._open()
        raise RuntimeError("Stream mehrfach abgebrochen")


def kandidaten_liste(de: pd.DataFrame, bb: pd.DataFrame, teil: int) -> list[str]:
    """Kandidaten für die visuelle Vorauswahl in einem Archivteil."""
    d = de[de.teil == teil]
    d = d[~d["Image Index"].isin(DUPLIKATE)]
    namen = set(bb[bb.img.isin(d["Image Index"])].img)            # alle Bilder mit Radiologen-Box
    selten = ["Consolidation", "Edema", "Emphysema", "Fibrosis", "Pleural_Thickening", "Hernia"]
    for cls in selten + EXTRA_EINZEL.get(teil, []):                                                # Einzel-Label-Bilder seltener Klassen
        s = d[(d["Finding Labels"] == cls)].copy()
        s["pa"] = (s["View Position"] == "PA").astype(int)
        s = s.sort_values(["pa", "Patient Age"], ascending=[False, True])
        namen |= set(s.head(60)["Image Index"])
    nf = d[(d["Finding Labels"] == "No Finding") & (d["View Position"] == "PA")
           & d["Patient Age"].between(20, 65) & (d["Follow-up #"] == 0)]
    namen |= set(nf.sample(30, random_state=1)["Image Index"])
    return sorted(namen)


def extract():
    de, bb = tabellen()
    KAND.mkdir(parents=True, exist_ok=True)
    for teil in TEILE:
        want = {n for n in kandidaten_liste(de, bb, teil) if not (KAND / n).exists()}
        print(f"Teil {teil}: {len(want)} Kandidaten zu extrahieren", flush=True)
        if not want:
            continue
        stream = io.BufferedReader(ResumableStream(tar_url(teil)), buffer_size=1 << 20)
        with tarfile.open(fileobj=stream, mode="r|gz") as tf:
            for m in tf:
                name = Path(m.name).name
                if m.isfile() and name in want:
                    data = tf.extractfile(m).read()
                    (KAND / name).write_bytes(data)   # nur PNG-Bytes, keine tar-Pfade übernommen
                    want.discard(name)
                    if not want:
                        break
        print(f"Teil {teil}: fertig, fehlend: {len(want)}", flush=True)


# --------------------------------------------------------------------------- Kontaktbögen
def mit_box(name: str, boxes: list, width: int = 4) -> Image.Image:
    """RGB-Kopie mit eingezeichneten Radiologen-Boxen (nur Rahmen, keine Beschriftung)."""
    im = Image.open(KAND / name).convert("RGB")
    dr = ImageDraw.Draw(im)
    for (x, y, w, h) in boxes:
        dr.rectangle([x, y, x + w, y + h], outline=(255, 210, 0), width=width)
    return im


def sheets():
    de, bb = tabellen()
    have = {p.name for p in KAND.glob("*.png")}
    d = de[de["Image Index"].isin(have)].set_index("Image Index")
    INTERN.mkdir(parents=True, exist_ok=True)
    tmpdir = INTERN / "tmp_box"
    tmpdir.mkdir(exist_ok=True)
    gruppen = {}
    for f, g in bb[bb.img.isin(have)].groupby("finding"):
        imgs = list(dict.fromkeys(g.img))
        paths = []
        for n in imgs:      # Vorschau mit Box
            p = tmpdir / f"{f}_{n}"
            mit_box(n, bb[(bb.img == n) & (bb.finding == f)][["x", "y", "w", "h"]].values.tolist()).save(p)
            paths.append(p)
        gruppen[f"bbox_{f}"] = (imgs, paths)
    for cls in ["Consolidation", "Edema", "Emphysema", "Fibrosis", "Pleural_Thickening", "Hernia", "No Finding",
                "Pneumothorax"]:
        s = d[d["Finding Labels"] == cls].copy()
        s["pa"] = (s["View Position"] == "PA").astype(int)
        imgs = list(s.sort_values(["pa", "Patient Age"], ascending=[False, True]).index)
        gruppen[f"single_{cls}"] = (imgs, [KAND / n for n in imgs])
    for gname, (imgs, paths) in gruppen.items():
        for k in range(0, len(imgs), 16):
            chunk = imgs[k:k + 16]
            labels = [f"{n[:12]} {d.loc[n, 'View Position']} {d.loc[n, 'Patient Sex']}{d.loc[n, 'Patient Age']} "
                      f"{d.loc[n, 'Finding Labels'][:22]}" for n in chunk]
            out = INTERN / f"sheet_{kt.slug(gname)}_{k // 16}.jpg"
            kt.contact_sheet(paths[k:k + 16], out, cols=4, cell=300, labels=labels)
            print(out)




# --------------------------------------------------------------------------- Auswahl + Texte
# Jede Auswahl wurde einzeln visuell geprüft (Einzelbild, bei feinen Befunden vergrößerter Ausschnitt).
# "markiert": zusätzliche Fassung mit der Radiologen-Box aus BBox_List_2017.csv.
FACH_STD = "Radiologie; Pneumologie"
AUSWAHL = [
    dict(id="00013209_018", befund="Pneumothorax-rechts-apikal", markiert=True,
         fach="Radiologie; Pneumologie; Notfallmedizin; Thoraxchirurgie",
         titel="Pneumothorax rechts apikal mit Pigtail-Drainage",
         diagnose="Pneumothorax rechts (apikal)",
         beschreibung="Posterior-anteriore Thoraxaufnahme. Rechts apikal und im lateralen Oberfeld eine vermehrt strahlentransparente Zone ohne Lungengefäßzeichnung; kaudal davon ist die zurückgewichene Lungenoberfläche (viszerale Pleura) als feine bogige Linie abgrenzbar – apikaler Pneumothorax rechts. Im rechten Mittelfeld projiziert sich eine Pigtail-Drainage mit eingerollter Spitze, deren Schlauch nach kaudal über das rechte Unterfeld verläuft. Mehrere kleine metallische Clips rechts paramediastinal/hilär weisen auf eine Voroperation hin; rechts basal flaue Transparenzminderung. Linke Lunge regelrecht belüftet, keine Mediastinalverlagerung.",
         lernhinweise="Entscheidend ist die feine Pleuralinie mit fehlender Lungenzeichnung peripher davon; im Stehen sammelt sich die Luft apikal. Fallstricke sind Hautfalten und der Skapularand (Linie läuft über die Thoraxgrenze hinaus, Gefäße jenseits sichtbar). Bei liegender Drainage den Restpneumothorax im Verlauf beurteilen."),
    dict(id="00013337_000", befund="Pleuraerguss-rechts", markiert=True,
         fach="Radiologie; Pneumologie; Innere Medizin",
         titel="Großer Pleuraerguss rechts",
         diagnose="Pleuraerguss rechts",
         beschreibung="Posterior-anteriore Thoraxaufnahme. Rechts homogene Verschattung des Unter- und Mittelfeldes mit nach lateral ansteigender, bogig-welliger Oberkante und Auslöschung von rechter Zwerchfellkontur, Randwinkel und rechtem Herzrand (Silhouettenzeichen) – großer rechtsseitiger Pleuraerguss, die wellige Begrenzung spricht für eine teilweise Kammerung. Entlang der lateralen Thoraxwand zieht ein schmaler pleuraler Saum bis nach apikal. Links ein Portkatheter-System über dem lateralen Mittelfeld mit nach kranial ziehendem Katheter; linke Lunge frei, linker Randwinkel spitz.",
         lernhinweise="Typische Ergusszeichen sind die nach lateral ansteigende Oberkante (Meniskus) und der verstrichene Randwinkel; im p.a.-Bild werden Ergüsse ab etwa 200–300 ml sichtbar. Wellige, gekammerte Ränder oder pleurale Knoten lassen an einen entzündlichen oder malignen Erguss denken (Sonographie, Punktion, CT)."),
    dict(id="00012288_000", befund="Kardiomegalie", markiert=False,
         fach="Radiologie; Kardiologie",
         titel="Kardiomegalie bei einer 65-jährigen Patientin",
         diagnose="Kardiomegalie",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau mit Mammaschatten über beiden Unterfeldern. Die Herzsilhouette ist deutlich verbreitert und lädt nach links weit aus; der Herz-Thorax-Quotient liegt geschätzt deutlich über 0,5. Aortenbogen gut abgrenzbar, Mediastinum sonst schlank. Lungen ohne Infiltrate oder Stauungszeichen, Randwinkel beidseits frei. Unter dem linken Zwerchfell eine große Magenblase.",
         lernhinweise="Ein Herz-Thorax-Quotient > 0,5 im p.a.-Bild spricht für eine Kardiomegalie; im a.p.-Liegendbild erscheint das Herz projektionsbedingt größer. Differenzialdiagnostisch an einen Perikarderguss denken; die Echokardiographie klärt Ursache und Funktion."),
    dict(id="00012793_000", befund="Kardiomegalie-linksventrikulaer", markiert=False,
         fach="Radiologie; Kardiologie",
         titel="Vergrößertes Herz mit linksventrikulärer Konfiguration",
         diagnose="Kardiomegalie",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines Mannes in guter Inspiration. Die Herzsilhouette ist nach links verbreitert mit gerundetem, ausladendem linkem Herzrand und tief stehender Herzspitze; der Herz-Thorax-Quotient liegt bei etwa 0,55. Mediastinum und Aortenbogen normal breit, Hili regelrecht. Lungen frei belüftet ohne Stauungszeichen, Zwerchfelle glatt, Randwinkel spitz.",
         lernhinweise="HTQ = größter Transversaldurchmesser des Herzens / größter innerer Thoraxdurchmesser. Ein gerundeter, nach links-kaudal ausladender Herzrand passt zur linksventrikulären Vergrößerung (z. B. arterielle Hypertonie, Aortenvitium, Kardiomyopathie)."),
    dict(id="00012892_010", befund="Raumforderung-rechts-Oberfeld", markiert=True,
         fach="Radiologie; Pneumologie; Onkologie",
         titel="Rundliche Raumforderung im rechten Oberfeld bei liegendem Langzeitkatheter",
         diagnose="Pulmonale Raumforderung rechts",
         beschreibung="Posterior-anteriore Thoraxaufnahme. Im medialen rechten Oberfeld eine glatt begrenzte, homogen dichte, rundlich-ovale Raumforderung von etwa 3–4 cm Durchmesser. Ein getunnelter zentraler Venenkatheter verläuft bogenförmig über die rechte Lungenspitze nach mediastinal; seine extrakorporalen Anteile mit Verzweigungsstück und Verschlüssen projizieren sich über das rechte Mittel- und Unterfeld. Übrige Lunge ohne weitere Herde, Herz normal groß, Randwinkel frei.",
         lernhinweise="Rundliche Verdichtungen > 3 cm werden als Raumforderung (Mass), ≤ 3 cm als Rundherd (Nodule) bezeichnet. Bei liegendem Langzeitkatheter (z. B. Chemotherapie) ist eine Metastase eine wichtige Differenzialdiagnose; Abklärung mittels CT, ggf. Biopsie."),
    dict(id="00012374_000", befund="Rundherd-links-Oberfeld", markiert=True,
         fach="Radiologie; Pneumologie; Onkologie",
         titel="Rundherd im linken Oberfeld",
         diagnose="Pulmonaler Rundherd links",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines jungen Mannes. Im linken Oberfeld lateral, auf Höhe der vorderen zweiten/dritten Rippe, ein etwa 2 cm großer, rundlicher, glatt begrenzter Weichteilherd mittlerer Dichte, der teilweise von einer Rippe überlagert wird. Übrige Lunge frei, Herz und Mediastinum normal konfiguriert, Randwinkel spitz. Am oberen Bildrand kleine metallische Clips in den rechten Halsweichteilen (Hinweis auf eine Voroperation).",
         lernhinweise="Rundherde werden leicht übersehen, wenn Rippen oder Klavikula sie überlagern – beide Lungen systematisch vergleichen. Abklärung nach Größe und Risikoprofil (Voraufnahmen, CT, Fleischner-Kriterien); Differenzialdiagnosen u. a. Granulom, Hamartom, Bronchialkarzinom, Metastase."),
    dict(id="00013673_001", befund="Rundherd-rechts-Mittelfeld", markiert=True,
         fach="Radiologie; Pneumologie; Onkologie",
         titel="Diskreter Rundherd im rechten Mittelfeld",
         diagnose="Pulmonaler Rundherd rechts",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines Mannes. Im lateralen rechten Mittelfeld, nahe der Thoraxwand, ein etwa 2 cm großer, rundlicher, unscharf begrenzter Herd mittlerer Dichte, der sich mit einer Rippe überlagert und dadurch nur diskret abgrenzbar ist. Übrige Lungenabschnitte frei, Hili und Herz normal konfiguriert. Zwerchfelle glatt, Randwinkel beidseits spitz.",
         lernhinweise="Peripher gelegene Herde hinter Rippen sind ein klassischer 'blinder Fleck'. Im Quiz zuerst die unmarkierte Fassung zeigen; die markierte Fassung löst auf. Bei unklarem Befund CT zur Abklärung."),
    dict(id="00013685_000", befund="Plattenatelektase-rechts", markiert=True,
         fach="Radiologie; Pneumologie",
         titel="Plattenatelektase im rechten Unterfeld",
         diagnose="Plattenatelektase rechts (Label zusätzlich: Pleuraerguss)",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau mit Mammaschatten. Im rechten Unterfeld oberhalb des Zwerchfells eine wenige Millimeter breite, mehrere Zentimeter lange, horizontal verlaufende streifige Verdichtung – typische Platten-(Dys-)Atelektase. Beidseits basal diskrete Transparenzminderung mit nicht scharf abgrenzbaren Randwinkeln, vereinbar mit kleinen Ergüssen (Datensatz-Label 'Effusion'). In der rechten Axilla zahlreiche metallische Clips (Z. n. axillärer Operation). Herz normal groß.",
         lernhinweise="Plattenatelektasen sind dünne, meist horizontale Streifen in den Unterfeldern bei Minderbelüftung (postoperativ, schmerzbedingte Schonatmung, Ergüsse). Sie sind meist harmlos; abzugrenzen sind Narbenstränge und der kleine Lappenspalt."),
    dict(id="00000808_002", befund="Unterlappenatelektase-links", markiert=True,
         fach="Radiologie; Pneumologie; Herzchirurgie",
         titel="Linksbasale Atelektase nach Sternotomie",
         diagnose="Atelektase/Konsolidierung links basal",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau nach Herz-/Thoraxoperation: Drahtcerclagen des Sternums im oberen Mediastinum sowie einzelne Clips rechts hilär. Links basal eine flächige, dichte Verschattung lateral und hinter dem Herzen bis zum Hilus mit Auslöschung der linken Zwerchfellkontur (Silhouettenzeichen), vereinbar mit einer Unterlappenatelektase bzw. Konsolidierung. Rechte Lunge frei, rechter Randwinkel spitz. Mammaschatten beidseits.",
         lernhinweise="Nach Herzoperationen ist die linksseitige Unterlappenatelektase sehr häufig. Zeichen: retrokardiale Verdichtung, Verlust der medialen Zwerchfellkontur, Volumenminderung. Differenzialdiagnosen sind Pneumonie und Pleuraerguss."),
    dict(id="00013391_005", befund="Pneumonie-rechts", markiert=False,
         fach="Radiologie; Pneumologie; Infektiologie",
         titel="Ausgedehnte Pneumonie im rechten Mittel- und Unterfeld",
         diagnose="Pneumonie rechts",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau (Mammaschatten, Seitenmarker L). Im rechten Mittel- und Unterfeld ausgedehnte, fleckig-konfluierende, unscharf begrenzte alveoläre Verdichtungen, die bis an den rechten Herzrand und das Zwerchfell reichen; das rechte Oberfeld ist nur gering betroffen. Die linke Lunge ist weitgehend frei. Eine dünne, schräg über die rechte Thoraxhälfte ziehende Linie entspricht am ehesten einer Leitung bzw. einem Katheter. Magenblase unter dem linken Zwerchfell.",
         lernhinweise="Pneumonische Infiltrate sind unscharf begrenzte, teils konfluierende Verdichtungen, oft mit Aerobronchogramm. Mit dem Silhouettenzeichen lokalisieren (Mittellappen → rechter Herzrand, Unterlappen → Zwerchfell); Befund immer mit Klinik und Labor bewerten."),
    dict(id="00011583_000", befund="Pneumonie-links-basal", markiert=True,
         fach="Radiologie; Pneumologie; Infektiologie",
         titel="Infiltrat im linken Unterfeld",
         diagnose="Pneumonie links basal",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines älteren Mannes mit aufgeklebten EKG-Elektroden. Im linken Unterfeld, lateral des Herzens und oberhalb des Zwerchfells, eine flaue, unscharf begrenzte, fleckige Transparenzminderung (Infiltrat); die linke Zwerchfellkontur ist lateral unscharf. Herzsilhouette breit, rechte Lunge ohne Infiltrat, rechter Randwinkel frei.",
         lernhinweise="Linksbasale Infiltrate werden hinter dem Herzen und über der Magenblase leicht übersehen – auf die Abgrenzbarkeit der Zwerchfellkontur und der Wirbelkörper hinter dem Herzen achten. Eine seitliche Aufnahme hilft bei der Lokalisation."),
    dict(id="00012364_045", befund="Infiltrate-beidseits-Intensiv", markiert=False,
         fach="Radiologie; Pneumologie; Intensivmedizin",
         titel="Bilaterale Infiltrate auf einer Intensiv-Bettaufnahme",
         diagnose="Bilaterale Infiltrate",
         beschreibung="Anterior-posteriore Bettaufnahme einer Intensivpatientin (Beschriftung 'PORTABLE', 'AP', 'Icu Am Port.', Seitenmarker L). Beidseits diffuse, fleckige und teils konfluierende Verdichtungen, betont perihilär sowie in den Mittel- und Unterfeldern; die Zwerchfellkonturen sind beidseits unscharf. Mehrere EKG-Elektroden mit Kabeln über dem Thorax. Die Herzgröße ist in der a.p.-Liegendprojektion nicht sicher beurteilbar.",
         lernhinweise="Bilaterale Infiltrate auf Intensiv-Bettaufnahmen: Differenzialdiagnosen sind Pneumonie, ARDS, kardiales Lungenödem und Blutung – Verteilung, Herzgröße, Ergüsse und Klinik helfen. Das NIH-Label 'Infiltration' ist unspezifisch."),
    dict(id="00012028_006", befund="Konsolidierung-rechter-Unterlappen", markiert=False,
         fach=FACH_STD + "; Infektiologie",
         titel="Konsolidierung im rechten Unterfeld",
         diagnose="Konsolidierung rechts basal",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer älteren Frau. Im rechten Unterfeld eine dichte, inhomogene, flächige Verdichtung (Konsolidierung) mit unscharfer Begrenzung nach kranial und Auslöschung der rechten Zwerchfellkontur, während der rechte Herzrand weitgehend abgrenzbar bleibt – Lage im rechten Unterlappen. Links retrokardial und basal flaue Transparenzminderung, in beiden Oberfeldern vermehrte, grobe Lungenzeichnung. Lateral links eine außen verlaufende Infusionsleitung mit Konnektor.",
         lernhinweise="Konsolidierung bedeutet Ersatz der Alveolarluft durch Flüssigkeit, Eiter, Blut oder Zellen (typisch: Aerobronchogramm). Ist das Zwerchfell ausgelöscht, der Herzrand aber erhalten, liegt der Prozess im Unterlappen und nicht im Mittellappen."),
    dict(id="00000491_020", befund="Konsolidierung-rechts", markiert=False,
         fach=FACH_STD + "; Infektiologie",
         titel="Konsolidierung im rechten Mittel-/Unterfeld bei einem jungen Mann",
         diagnose="Konsolidierung rechts",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines jungen Mannes. Im rechten Mittel- bis oberen Unterfeld, perihilär bis lateral, eine unscharf begrenzte, fleckig-konfluierende Verdichtung von etwa Handtellergröße. Das rechte Zwerchfell und der rechte Herzrand bleiben abgrenzbar. Linke Lunge frei, Herz normal groß, Randwinkel beidseits spitz.",
         lernhinweise="Eine umschriebene Konsolidierung bei jungen Patienten spricht am ehesten für eine bakterielle Pneumonie. Nach Therapie Verlaufskontrolle, um eine persistierende Verdichtung (z. B. Tumor, Fremdkörper, Sequester) nicht zu übersehen."),
    dict(id="00012626_014", befund="Lungenoedem", markiert=False,
         fach="Radiologie; Kardiologie; Intensivmedizin",
         titel="Lungenödem auf einer Bettaufnahme",
         diagnose="Lungenödem",
         beschreibung="Anterior-posteriore Bettaufnahme (Beschriftung 'AP', 'PORTABLE'). Beidseits symmetrische, diffuse retikuläre und fleckig-konfluierende Transparenzminderungen mit perihilärer und basaler Betonung, unscharfen Gefäßkonturen und verwaschenen Hili – Bild eines interstitiell-alveolären Lungenödems. Ein zentraler Venenkatheter von links verläuft mit der Spitze ins obere Mediastinum. In der rechten lateralen Thoraxwand eine Reihe metallischer Hautklammern (Z. n. Operation). Die Herzgröße ist im Liegen nicht sicher beurteilbar.",
         lernhinweise="Ödemzeichen: Gefäßumverteilung, unscharfe Hili, Kerley-B-Linien, peribronchiale Manschetten, perihiläre ('schmetterlingsförmige') Verdichtungen und Ergüsse. Bei normaler Herzgröße auch an nichtkardiale Ursachen denken (ARDS, Überwässerung, Niereninsuffizienz)."),
    dict(id="00011619_009", befund="Lungenoedem-beatmet", markiert=False,
         fach="Radiologie; Kardiologie; Intensivmedizin",
         titel="Lungenödem bei einem beatmeten Intensivpatienten",
         diagnose="Lungenödem",
         beschreibung="Anterior-posteriore Bettaufnahme eines beatmeten Patienten: Endotrachealtubus, Magensonde und zentraler Venenkatheter in situ, EKG-Elektroden über dem Thorax. Die Herzsilhouette ist deutlich verbreitert; beidseits perihilär betonte, fleckig-konfluierende Verdichtungen mit unscharfen Gefäßen. Die Unterfelder und Zwerchfelle sind beidseits durch Verschattung (Minderbelüftung/Erguss) nicht abgrenzbar. Gesamtbild passend zu einem Lungenödem.",
         lernhinweise="Auf Intensiv-Bettaufnahmen zuerst die Lage des Fremdmaterials prüfen (Tubusspitze einige Zentimeter oberhalb der Carina, ZVK-Spitze in der oberen Hohlvene, Magensonde unterhalb des Zwerchfells), dann den Lungenbefund. Verbreitertes Herz plus perihiläre Verdichtung spricht für ein kardiales Ödem."),
    dict(id="00012710_000", befund="Lungenemphysem", markiert=False,
         fach="Radiologie; Pneumologie",
         titel="Lungenemphysem mit Zwerchfelltiefstand",
         diagnose="Lungenemphysem",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines älteren Mannes. Deutlich überblähte, vermehrt strahlentransparente Lungen mit rarefizierter peripherer Gefäßzeichnung; die Zwerchfelle stehen beidseits tief und sind abgeflacht, die Interkostalräume erscheinen weit. Das Herz ist schmal und steilgestellt ('Tropfenherz'), der Aortenbogen prominent. Keine Infiltrate, keine Ergüsse.",
         lernhinweise="Röntgenzeichen des Emphysems: tiefstehende, abgeflachte Zwerchfelle, vermehrte Transparenz, Gefäßrarefizierung, schmales Herz; im Seitbild vergrößerter Retrosternalraum. Das Röntgenbild ist für leichte Formen unempfindlich – die COPD wird lungenfunktionell diagnostiziert."),
    dict(id="00000334_002", befund="Lungenemphysem", markiert=False,
         fach="Radiologie; Pneumologie",
         titel="Lungenemphysem bei einer 66-jährigen Patientin",
         diagnose="Lungenemphysem",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau (Mammaschatten beidseits). Die Lungen sind überbläht mit tiefstehenden, abgeflachten Zwerchfellkuppeln und vermehrter Strahlentransparenz, besonders in den Ober- und Mittelfeldern; die periphere Gefäßzeichnung ist rarefiziert, die Hili wirken durch kräftige zentrale Pulmonalarterien prominent. Schmales, steilgestelltes Herz. Einzelne kleine metallische Clips in den rechten Thoraxweichteilen.",
         lernhinweise="Kräftige zentrale Pulmonalarterien bei rarefizierter Peripherie können auf eine pulmonale Hypertonie bei fortgeschrittenem Emphysem hinweisen. Zum Vergleich der Zwerchfellform den Normalbefund heranziehen."),
    dict(id="00013429_000", befund="Lungenfibrose", markiert=False,
         fach="Radiologie; Pneumologie",
         titel="Lungenfibrose mit grobretikulärem Muster",
         diagnose="Lungenfibrose",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau (Bild in einem schwarzen Rahmen digitalisiert, Mammaschatten). Beidseits ausgedehnte, grobretikuläre Zeichnungsvermehrung mit kleinzystischen Aufhellungen (wabenartiges Muster), betont in den Mittel- und Unterfeldern und peripher. Herz- und Zwerchfellkonturen wirken dadurch unscharf ('struppig'). Keine Ergüsse, keine Fremdmaterialien.",
         lernhinweise="Lungenfibrose zeigt sich als retikuläre Zeichnungsvermehrung, später mit Honigwaben und Volumenverlust; die idiopathische Lungenfibrose (UIP-Muster) ist typischerweise basal und subpleural betont. Die Diagnose wird per HRCT gestellt, das Röntgenbild ist für frühe Stadien wenig sensitiv."),
    dict(id="00013471_026", befund="Lungenfibrose", markiert=False,
         fach="Radiologie; Pneumologie",
         titel="Retikuläre Fibrosezeichen beidseits",
         diagnose="Lungenfibrose",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines älteren Mannes. Beidseits vermehrte, grobe retikuläre und streifige Lungenzeichnung, links betont im lateralen Mittel- und Oberfeld, rechts im Unterfeld; dazwischen überblähte, strukturarme Areale. Ein Portsystem projiziert sich über das rechte Oberfeld, sein Katheter zieht nach medial in das Mediastinum. Zwerchfelle glatt begrenzt.",
         lernhinweise="Die Verteilung hilft bei der Differenzialdiagnose: oberfeldbetonte Fibrose eher nach Tuberkulose, bei Sarkoidose oder nach Bestrahlung, basal-subpleurale eher bei UIP. Bei liegendem Port auch an therapieassoziierte Lungenschäden denken."),
    dict(id="00013164_000", befund="Pleuraschwarte-rechts", markiert=False,
         fach="Radiologie; Pneumologie; Thoraxchirurgie",
         titel="Ausgedehnte Pleuraverdickung rechts nach Herzoperation",
         diagnose="Pleuraverdickung (Pleuraschwarte) rechts",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines älteren Mannes nach Herzoperation: Drahtcerclagen des Sternums und eine ringförmige Herzklappenprothese bzw. ein Klappenring projizieren sich über das Herz. Die rechte Thoraxhälfte ist volumengemindert mit breiter, lobulierter pleuraler Verdichtung entlang der lateralen Thoraxwand von apikal bis basal und Ausfüllung des rechten Unterfeldes; die belüftete rechte Lunge ist nach medial gedrängt. Linke Lunge frei, linker Randwinkel spitz.",
         lernhinweise="Eine ausgedehnte Pleuraschwarte (Fibrothorax) entsteht z. B. nach Empyem, Hämatothorax oder Thoraxchirurgie und verursacht eine restriktive Ventilationsstörung. Abgrenzung zum Erguss: Volumenminderung, fehlende Lageabhängigkeit; im Zweifel Sonographie oder CT."),
    dict(id="00000138_006", befund="Pleuraverdickung-rechts", markiert=False,
         fach="Radiologie; Pneumologie",
         titel="Pleuraverdickung rechts lateral",
         diagnose="Pleuraverdickung rechts",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer älteren Frau. Rechts eine glatte bis leicht wellige pleurale Verdichtung entlang der lateralen Thoraxwand von apikal bis zum Zwerchfell mit stumpfem rechtem Randwinkel; perihilär rechts etwas vermehrte Zeichnung. Mehrere metallische Operationsclips in der rechten Axilla und lateralen Thoraxwand. Links infraklavikulär ein Portkatheter-System mit nach zentral ziehendem Katheter; linke Lunge frei.",
         lernhinweise="Einseitige Pleuraverdickungen nach Operation oder Bestrahlung sind häufig. Neu aufgetretene, knotige, zirkuläre oder > 1 cm dicke Verdickungen sollten an eine Pleurakarzinose oder ein Mesotheliom denken lassen (CT)."),
    dict(id="00000111_000", befund="Hiatushernie-mit-Spiegel", markiert=False,
         fach="Radiologie; Gastroenterologie; Viszeralchirurgie",
         titel="Hiatushernie mit retrokardialem Luft-Flüssigkeits-Spiegel",
         diagnose="Hiatushernie",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer hochbetagten Frau mit ausgedehnter dorsaler Spondylodese (Pedikelschrauben-Stab-System) der Brust- und Lendenwirbelsäule sowie Osteosynthesematerial der Halswirbelsäule am oberen Bildrand. Retrokardial, über der unteren Brustwirbelsäule, eine gashaltige Struktur mit scharfem horizontalem Luft-Flüssigkeits-Spiegel – typisches Zeichen einer Hiatushernie mit intrathorakalem Magenanteil. Herzsilhouette breit, Lungen ohne Infiltrat.",
         lernhinweise="Eine Luftblase oder ein Spiegel hinter dem Herzen ist der klassische Röntgenhinweis auf eine Hiatushernie; nicht mit Lungenabszess oder Ösophagusdivertikel verwechseln. Bestätigung mittels Seitaufnahme, Breischluck oder CT."),
    dict(id="00013716_000", befund="Hiatushernie-retrokardial", markiert=False,
         fach="Radiologie; Gastroenterologie",
         titel="Retrokardiale Raumforderung bei Hiatushernie",
         diagnose="Hiatushernie",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau (Mammaschatten). Retrokardial eine ovale, glatt begrenzte Weichteilverdichtung, die sich beidseits der Wirbelsäule über die Herzsilhouette projiziert und rechts parakardial eine Doppelkontur bildet – passend zu einer gasarmen Hiatushernie. Am oberen Bildrand ventrale Platten-Schrauben-Osteosynthese der Halswirbelsäule. Lungen frei, Randwinkel spitz; am unteren Bildrand ein bogenförmiger externer Gegenstand.",
         lernhinweise="Nicht jede Hiatushernie enthält Luft: Auch eine retrokardiale Raumforderung mit Doppelkontur kann einer Hernie entsprechen. Differenzialdiagnosen sind Ösophagusprozesse, Aortenaneurysma und andere Tumoren des hinteren Mediastinums."),
    dict(id="00013277_000", befund="Normalbefund", markiert=False,
         fach="Radiologie; Pneumologie",
         titel="Normaler Röntgen-Thorax eines jungen Mannes",
         diagnose="Normalbefund (Label 'No Finding')",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines jungen Mannes in guter Inspiration. Lungen seitengleich belüftet mit regelrechter, nach peripher abnehmender Gefäßzeichnung, keine Infiltrate oder Rundherde. Herz normal groß (Herz-Thorax-Quotient < 0,5), schlankes Mediastinum, Trachea mittelständig. Zwerchfelle glatt, Randwinkel spitz, Magenblase unter dem linken Zwerchfell; Skelett unauffällig.",
         lernhinweise="Vergleichsbild für die systematische Befundung (Technik, Fremdmaterial, Mediastinum/Herz, Hili, Lungen, Pleura/Zwerchfell, Skelett/Weichteile). 'No Finding' bedeutet im NIH-Datensatz nur, dass keiner der 14 Befunde im Bericht genannt wurde."),
    dict(id="00013023_000", befund="Normalbefund", markiert=False,
         fach="Radiologie; Pneumologie",
         titel="Normaler Röntgen-Thorax einer jungen Frau",
         diagnose="Normalbefund (Label 'No Finding')",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer jungen Frau. Lungen beidseits regelrecht belüftet mit normaler Gefäßzeichnung, keine Verdichtungen. Herz und Mediastinum normal konfiguriert, Hili regelrecht. Zwerchfelle glatt begrenzt, Randwinkel frei, Magenblase links. Die Mammaschatten überlagern beide Unterfelder symmetrisch.",
         lernhinweise="Mammaschatten verursachen eine symmetrische Transparenzminderung der Unterfelder und dürfen nicht als Infiltrat fehlgedeutet werden; eine Asymmetrie kann auf eine Mastektomie hinweisen."),
]

URHEBER = "NIH Clinical Center (Wang X, Peng Y, Lu L, Lu Z, Bagheri M, Summers RM)"
ZITATION = ("Wang X, Peng Y, Lu L, Lu Z, Bagheri M, Summers RM. ChestX-ray8: Hospital-scale Chest X-ray "
            "Database and Benchmarks on Weakly-Supervised Classification and Localization of Common Thorax "
            "Diseases. IEEE CVPR 2017, S. 3462–3471. doi:10.1109/CVPR.2017.369. "
            "Datensatz: NIH Clinical Center, https://nihcc.app.box.com/v/ChestXray-NIHCC")
LIZENZ = "Keine Nutzungsbeschränkung (NIH Clinical Center)"
LIZENZ_URL = "https://nihcc.app.box.com/v/ChestXray-NIHCC/file/249502714403"   # FAQ_CHESTXRAY.pdf, Q04
NAMENSNENNUNG = ("Bild: NIH Clinical Center, ChestX-ray14 (Wang et al., CVPR 2017), "
                 "https://nihcc.app.box.com/v/ChestXray-NIHCC")
GEPRUEFT = "Ja – Befund im Bild visuell nachvollzogen (KI-Sichtung), ärztliche Freigabe empfohlen"


def build():
    de, bb = tabellen()
    d = de.set_index("Image Index")
    man = kt.Manifest(KEY)
    for a in AUSWAHL:
        name = a["id"] + ".png"
        r = d.loc[name]
        src = KAND / name
        teil = int(r["teil"])
        sex = {"M": "männlich", "F": "weiblich"}[r["Patient Sex"]]
        patient = f"{sex}, {int(r['Patient Age'])} Jahre"
        view = r["View Position"]
        modal = ("Röntgen-Thorax p.a. (posterior-anterior, im Stehen)" if view == "PA"
                 else "Röntgen-Thorax a.p. (anterior-posterior, mobile Bettaufnahme)")
        boxes = bb[bb.img == name]
        box_txt = "; ".join(f"BBox {b.finding} [x={b.x:.0f}, y={b.y:.0f}, w={b.w:.0f}, h={b.h:.0f} px]"
                            for b in boxes.itertuples())
        label = f"Finding Labels: {r['Finding Labels']}; View Position: {view}" + (f"; {box_txt}" if box_txt else "")
        hinweis = ("Labels per NLP aus den Befundberichten extrahiert (laut Datensatz > 90 % korrekt, Fehler möglich); "
                   "Befund visuell plausibilisiert. ")
        hinweis += ("Radiologen-Bounding-Box vorhanden (BBox_List_2017.csv). " if box_txt else
                    "Keine Radiologen-Box; Einzel-Label-Bild. ")
        hinweis += ("Im Bild nur technische Beschriftungen (Seitenmarker, MTRA-Kürzel bzw. 'PORTABLE/AP'), "
                    "keine Patientendaten. Quelle muss mit Link, Dank an das NIH Clinical Center und Zitat des "
                    "CVPR-2017-Artikels genannt werden (FAQ Q04).")
        orig_url = f"{tar_url(teil)}#images/{name}"
        base = dict(
            quelle_key=KEY, fachgebiet=a["fach"], modalitaet=modal, modalitaet_kurz="Roentgen-Thorax",
            koerperregion="Thorax", diagnose=a["diagnose"], lernhinweise=a["lernhinweise"],
            patient=patient, label_original=label,
            original_id=f"{name} (Patient ID {int(r['Patient ID'])}, Follow-up #{int(r['Follow-up #'])}, Archiv images_{teil:03d}.tar.gz)",
            original_url=orig_url, datensatz_url=DATENSATZ_URL, lizenz=LIZENZ, lizenz_url=LIZENZ_URL,
            urheber=URHEBER, zitation=ZITATION, geprueft=GEPRUEFT,
        )
        # 1) Originalbild unverändert (8-bit-PNG, 1024 x 1024) übernehmen
        dst = STAGE / f"NIH-CXR14_{a['id']}_{a['befund']}.png"
        shutil.copyfile(src, dst)
        man.add(**base, staging_datei=str(dst), befund_kurz=a["befund"], titel=a["titel"],
                beschreibung=a["beschreibung"], namensnennung=NAMENSNENNUNG,
                bearbeitung="unverändert (Original-PNG des Datensatzes, 1024 × 1024 px, 8 bit Graustufen)",
                hinweise=hinweis)
        # 2) optionale markierte Fassung mit Radiologen-Box
        if a["markiert"] and len(boxes):
            dstm = STAGE / f"NIH-CXR14_{a['id']}_{a['befund']}_markiert.png"
            im = mit_box(name, boxes[["x", "y", "w", "h"]].values.tolist(), width=3)
            kt.save_png(im, dstm)
            man.add(**base, staging_datei=str(dstm), befund_kurz=a["befund"] + "-markiert",
                    titel=a["titel"] + " (markiert)",
                    beschreibung=a["beschreibung"] + " In dieser Fassung ist die vom Radiologen gesetzte "
                                 "Befund-Box (" + ", ".join(sorted(set(boxes.finding))) + ") als gelber Rahmen eingezeichnet.",
                    namensnennung=NAMENSNENNUNG + ", bearbeitet",
                    bearbeitung="Radiologen-Bounding-Box aus BBox_List_2017.csv als gelber Rahmen (3 px) "
                                "eingezeichnet, dafür in RGB umgewandelt; sonst unverändert (1024 × 1024 px)",
                    hinweise=hinweis + " Markierte Lösungsfassung zum Originalbild.")
    print(f"{len(man.entries())} Manifest-Einträge in {man.path}")



# =========================================================================== VIELFALT 15.12.2026
# Erweiterung nach Nachtrag „Vielfalt“: weitere, verschiedene Patientinnen/Patienten je Befund.
# Quelle sind ausschließlich die bereits extrahierten Kandidaten aus images_001/images_006
# (raw/NIH-CXR14/kandidaten/, siehe extract()); es wurde kein weiteres Archiv gestreamt.
# Bestehende Einträge (AUSWAHL oben) bleiben unverändert; ergänzt wird bei ihnen nur das Feld
# „vielfalt“ (VIELFALT_ALT). Aufruf:
#     python3 -I NIH-CXR14.py vielfalt_sheets   # Kontaktbögen (je 12 Kacheln, ID in jeder Kachel)
#     python3 -I NIH-CXR14.py vielfalt          # neue Einträge + Feld „vielfalt“ (idempotent)
# Vollständiger Neuaufbau: erst „build“, dann „vielfalt“.
V_BOX_KLASSEN = ["Pneumothorax", "Effusion", "Cardiomegaly", "Pneumonia", "Mass", "Nodule", "Atelectasis"]
V_EINZEL_KLASSEN = ["Pneumothorax", "Consolidation", "Edema", "Emphysema", "Fibrosis", "Hernia",
                    "Pleural_Thickening", "No Finding"]


def vielfalt_kandidaten() -> dict:
    """Deterministische Kandidatenlisten (je Patient höchstens ein Bild, keine Patienten aus AUSWAHL)."""
    de, bb = tabellen()
    have = {p.name for p in KAND.glob("*.png")}
    alt_pid = set(de[de["Image Index"].isin({a["id"] + ".png" for a in AUSWAHL})]["Patient ID"])
    d = de[de["Image Index"].isin(have) & ~de["Patient ID"].isin(alt_pid) & ~de["Image Index"].isin(DUPLIKATE)]
    out = {}
    for cls in V_BOX_KLASSEN:                       # Bilder mit Radiologen-Box dieser Klasse
        s = d[d["Image Index"].isin(set(bb[bb.finding == cls].img))].drop_duplicates("Patient ID")
        if len(s) > 12:
            s = s.sample(12, random_state=15)
        out[f"box_{cls}"] = sorted(s["Image Index"])
    for cls in V_EINZEL_KLASSEN:                    # Einzel-Label-Bilder, über das Alter gestreut
        s = d[d["Finding Labels"] == cls].drop_duplicates("Patient ID").sort_values(["Patient Age", "Image Index"])
        if len(s) > 12:
            idx = np.linspace(0, len(s) - 1, 12).round().astype(int)
            s = s.iloc[idx]
        out[f"einzel_{cls}"] = list(s["Image Index"])
    return out


def vielfalt_sheets():
    de, bb = tabellen()
    d = de.set_index("Image Index")
    tmpdir = INTERN / "tmp_vielfalt"
    tmpdir.mkdir(parents=True, exist_ok=True)
    for gname, imgs in vielfalt_kandidaten().items():
        cls = gname.split("_", 1)[1]
        paths = []
        for n in imgs:
            if gname.startswith("box_"):
                p = tmpdir / f"{cls}_{n}"
                mit_box(n, bb[(bb.img == n) & (bb.finding == cls)][["x", "y", "w", "h"]].values.tolist(), 5).save(p)
                paths.append(p)
            else:
                paths.append(KAND / n)
        labels = [f"{n[:12]} {d.loc[n, 'View Position']} {d.loc[n, 'Patient Sex']}{d.loc[n, 'Patient Age']} "
                  f"{d.loc[n, 'Finding Labels'][:28]}" for n in imgs]
        out = INTERN / f"vielfalt_{kt.slug(gname)}.jpg"
        kt.contact_sheet(paths, out, cols=4, cell=330, labels=labels)
        print(out, len(imgs))


GEPRUEFT_BOGEN = "Ja – Kontaktbogen-Sichtung (KI), ärztliche Freigabe empfohlen"
# Feste Auswahl (Sichtung: _intern/vielfalt_*.jpg, vergrößerte Bögen vielfalt_zoom_*.jpg und Ausschnitte in
# Originalauflösung vielfalt_pnx_crops.jpg / vielfalt_detail_crops.jpg). 20 neue Patienten, keine Überschneidung
# mit den Patienten-IDs aus AUSWAHL.
AUSWAHL_VIELFALT = [
    dict(id="00000827_017", befund="Pneumothorax-links-ausgedehnt", markiert=False, geprueft=GEPRUEFT,
         fach="Radiologie; Pneumologie; Notfallmedizin; Thoraxchirurgie",
         titel="Ausgedehnter Pneumothorax links mit dünnlumiger Drainage",
         diagnose="Pneumothorax links (ausgedehnt)",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines jungen Mannes. Die linke Lunge ist weitgehend zum Hilus hin kollabiert; lateral und apikal davon ist der linke Hemithorax vermehrt strahlentransparent ohne Lungengefäßzeichnung, die zurückgewichene Lungenoberfläche ist parahilär als bogige Linie abgrenzbar. Von lateral-kaudal zieht ein dünner Drainageschlauch (Kleinlumen-/Pigtail-Drainage) nach medial. Mediastinum mittelständig, rechte Lunge regelrecht belüftet; im linken Oberbauch gasgefüllte Darmschlingen. Seitenmarker 'L' mit MTRA-Kürzel oben rechts.",
         lernhinweise="Beim ausgedehnten Pneumothorax liegt die kollabierte Lunge als Weichteilschatten am Hilus; entscheidend ist die fehlende Gefäßzeichnung peripher der viszeralen Pleuralinie. Immer nach Spannungszeichen suchen (Mediastinalverlagerung zur Gegenseite, tiefstehendes Zwerchfell) – hier ohne Hinweis darauf. Junge, schlanke Männer sind typisch für den primären Spontanpneumothorax.",
         vielfalt="Linksseitiger, ausgedehnter Pneumothorax (Lunge bis zum Hilus kollabiert) bei einem 31-jährigen Mann, bereits mit dünnlumiger Drainage – im Gegensatz zum kleinen apikalen rechtsseitigen Pneumothorax der 74-jährigen Patientin."),
    dict(id="00001248_038", befund="Pneumothorax-links-apikal", markiert=True, geprueft=GEPRUEFT,
         fach="Radiologie; Pneumologie; Notfallmedizin; Thoraxchirurgie",
         titel="Apikaler Pneumothorax links mit basaler Verschattung",
         diagnose="Pneumothorax links (apikal)",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer jungen Frau. Links apikal, paramediastinal betont, eine vermehrt strahlentransparente Zone ohne Lungenzeichnung, nach kaudal-lateral begrenzt durch den bogigen Rand der zurückgewichenen Lunge – apikaler Pneumothorax links (Radiologen-Box an der linken Lungenspitze). Im linken Unterfeld eine flaue, unscharfe Verschattung mit verwaschener Zwerchfellkontur (laut Datensatz-Label Erguss, Atelektase, Infiltrat). In der rechten Axilla mehrere kleine metallische Clips nach Voroperation; rechte Lunge frei.",
         lernhinweise="Im Stehen sammelt sich die Luft apikal, oft auch paramediastinal – die Lungenspitzen immer gezielt im Seitenvergleich ansehen. Bei gleichzeitigem Erguss an einen Hydropneumothorax denken (horizontaler Flüssigkeitsspiegel). Im Quiz zuerst die unmarkierte Fassung zeigen; die markierte Fassung löst auf.",
         vielfalt="Apikal-paramediastinal gelegener Pneumothorax links bei einer 33-jährigen Frau, kombiniert mit basaler Verschattung links; mit Radiologen-Box (markierte Fassung) – ergänzt den rechtsseitigen apikalen und den ausgedehnten linksseitigen Pneumothorax."),
    dict(id="00011857_001", befund="Pleuraerguss-links-klein", markiert=True, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie; Innere Medizin",
         titel="Kleiner Pleuraerguss links mit basaler Atelektase",
         diagnose="Pleuraerguss links (klein) mit Begleitatelektase",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines Mannes mittleren Alters. Links basal eine homogene Verschattung, die den lateralen Randwinkel und die Zwerchfellkontur auslöscht und nach lateral leicht ansteigt – kleiner linksseitiger Pleuraerguss; darüber eine streifige Verdichtung im Sinne einer Begleitatelektase (Radiologen-Boxen für Erguss und Atelektase links basal). Herz normal groß, rechte Lunge frei, rechter Randwinkel spitz. Seitenmarkierung 'LT' mit Kürzel oben rechts.",
         lernhinweise="Kleine Ergüsse zeigen sich zuerst als verstrichener Randwinkel (im p.a.-Bild ab ca. 200 ml, im Seitbild dorsal früher). Erguss und Atelektase treten oft gemeinsam auf; die Sonographie trennt Flüssigkeit von verdichteter Lunge und steuert die Punktion.",
         vielfalt="Kleiner, linksseitiger Erguss mit Begleitatelektase bei einem 45-jährigen Mann – Gegenstück zum großen, gekammerten rechtsseitigen Erguss (Mann, 65 J.); mit Radiologen-Boxen (markierte Fassung)."),
    dict(id="00000377_004", befund="Kardiomegalie-nach-Herzoperation", markiert=False, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Kardiologie; Herzchirurgie",
         titel="Kardiomegalie nach Herzoperation mit Klappenmaterial",
         diagnose="Kardiomegalie",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau. Die Herzsilhouette ist nach beiden Seiten deutlich verbreitert, der Herz-Thorax-Quotient liegt klar über 0,5. In der Mittellinie Drahtcerclagen nach medianer Sternotomie; über dem Herzschatten eine ringförmige metallische Struktur (am ehesten Herzklappenprothese bzw. Anuloplastiering) und dünne, geschlängelte Drähte. Mehrere EKG-Elektroden über beiden Lungen, Mammaschatten beidseits; Lungen ohne größere Infiltrate.",
         lernhinweise="Nach Klappenoperationen bleibt das Herz oft vergrößert (vorbestehende Volumen- oder Druckbelastung). Fremdmaterial systematisch benennen: Sternalcerclagen, Klappenprothese/Ring, Schrittmacher- oder Epikarddrähte, EKG-Elektroden.",
         vielfalt="Kardiomegalie nach Herzoperation mit Sternalcerclagen und Klappenmaterial (Frau, 57 J., p.a.) – im Unterschied zu den nicht operierten Kardiomegalie-Fällen im Archiv."),
    dict(id="00000661_000", befund="Kardiomegalie-nach-Sternotomie", markiert=False, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Kardiologie; Herzchirurgie",
         titel="Global vergrößertes Herz nach Sternotomie",
         diagnose="Kardiomegalie",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines Mannes. Die Herzsilhouette ist global verbreitert und lädt sowohl nach rechts als auch nach links aus; der Herz-Thorax-Quotient liegt deutlich über 0,5. In der Mittellinie Drahtcerclagen nach medianer Sternotomie sowie einzelne kleine Gefäßclips (z. B. nach Bypass-Operation). Lungen ohne Infiltrate, Zwerchfelle glatt; Bildkontrast insgesamt etwas flau.",
         lernhinweise="Eine nach beiden Seiten ausladende Herzsilhouette kann Ausdruck einer Mehrhöhlenvergrößerung oder eines Perikardergusses sein ('Bocksbeutel-Form') – die Echokardiographie klärt das. Sternalcerclagen und Clips verraten eine frühere Herzoperation.",
         vielfalt="Globale, beidseits ausladende Herzvergrößerung bei einem 57-jährigen Mann nach Sternotomie mit Clips – im Gegensatz zur linksventrikulären Konfiguration (Mann, 54 J.) und zur Patientin mit Klappenmaterial."),
    dict(id="00013721_005", befund="Pneumonie-rechts-basal-Jugendliche", markiert=True, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie; Pädiatrie; Orthopädie",
         titel="Pneumonie rechts basal bei einer Jugendlichen nach Skoliose-Operation",
         diagnose="Pneumonie rechts (Unterfeld)",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer 15-jährigen Patientin. Über Brust- und Lendenwirbelsäule eine dorsale Spondylodese mit zwei Längsstäben sowie Pedikelschrauben und Haken (Zustand nach Skoliose-Operation). Im rechten Unterfeld eine flächige, unscharf begrenzte Transparenzminderung, die die rechte Zwerchfellkontur medial verwischt – laut Datensatz Pneumonie mit Atelektase (Radiologen-Box rechts basal). Linke Lunge regelrecht belüftet, Herz normal groß.",
         lernhinweise="Bei Jugendlichen sind bakterielle Pneumonien häufig segmental/lobär; nach Skoliose-Operation begünstigt eine eingeschränkte Atemmechanik Atelektasen und Infekte. Metallimplantate können Befunde überlagern – beide Seiten konsequent vergleichen.",
         vielfalt="Jüngste Patientin der Pneumonie-Gruppe (15 J.), rechts basal, mit Wirbelsäulenimplantat nach Skoliose-Operation – andere Bildmorphologie als die Erwachsenen-Pneumonien; mit Radiologen-Box (markierte Fassung)."),
    dict(id="00013625_069", befund="Pneumonie-beidseits-Bettaufnahme", markiert=False, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie; Intensivmedizin; Infektiologie",
         titel="Beidseitige Pneumonie in der Bettaufnahme",
         diagnose="Pneumonie beidseits",
         beschreibung="Anterior-posteriore Bettaufnahme eines älteren Mannes. In beiden Lungen, betont in den Mittel- und Unterfeldern, fleckig-retikuläre, unscharf begrenzte Verdichtungen; die Radiologen-Box des Datensatzes umfasst nahezu beide Lungen. EKG-Elektroden mit Kabeln über dem oberen Thorax, Infusionsleitung am rechten Arm, Seitenmarker 'L' oben rechts. Herzschatten projektionsbedingt breit, Zwerchfellkonturen basal unscharf.",
         lernhinweise="Beidseitige, fleckige Verdichtungen sind unspezifisch: Differenzialdiagnosen sind Lungenödem, ARDS, Aspiration und atypische/virale Pneumonie – Klinik, Entzündungswerte und Verlauf entscheiden. In der a.p.-Liegendaufnahme wirken Herz und Mediastinum breiter.",
         vielfalt="Beidseitiger, diffuser Befall in der a.p.-Bettaufnahme bei einem 65-jährigen Mann – im Gegensatz zu den einseitigen Lappen- und Segmentpneumonien im Archiv."),
    dict(id="00001075_024", befund="Raumforderung-rechts-hilaer", markiert=True, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie; Onkologie",
         titel="Raumforderung am rechten Hilus",
         diagnose="Pulmonale Raumforderung rechts (hilär/perihilär)",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau. Am rechten Hilus eine mehrere Zentimeter große, lobuliert begrenzte, dichte Weichteilverschattung, die den Hilus verbreitert und nach lateral in das rechte Mittelfeld reicht (Radiologen-Box). Übrige Lungenabschnitte ohne Herde, Herz normal groß, Zwerchfelle glatt; Mammaschatten beidseits über den Unterfeldern.",
         lernhinweise="Eine einseitige, lobulierte Hilusvergrößerung ist verdächtig auf ein zentrales Bronchialkarzinom oder Lymphknotenmetastasen; Differenzialdiagnosen sind u. a. Lymphom, Sarkoidose (meist beidseits) und erweiterte Pulmonalarterien. Abklärung mit CT und Bronchoskopie.",
         vielfalt="Zentrale (hiläre) Raumforderung rechts bei einer 59-jährigen Frau – ergänzt die periphere Raumforderung im rechten Oberfeld (Mann, 42 J.); mit Radiologen-Box (markierte Fassung)."),
    dict(id="00013051_000", befund="Multiple-Rundherde-beidseits", markiert=True, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie; Onkologie",
         titel="Multiple Rundherde beider Lungen bei Portkatheter",
         diagnose="Multiple pulmonale Rundherde/Raumforderungen beidseits (metastasenverdächtig)",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines Mannes. In beiden Lungen zahlreiche rundliche, unterschiedlich große Herde, betont in den Mittel- und Unterfeldern und teils konfluierend; die Radiologen-Box markiert einen Herd im rechten Unterfeld. Über dem linken Mittelfeld lateral eine ringförmige metallische Struktur (am ehesten Port-Reservoir). Herz normal groß, Zwerchfellkonturen teils unscharf.",
         lernhinweise="Multiple, unterschiedlich große Rundherde sprechen in erster Linie für hämatogene Metastasen; Differenzialdiagnosen sind septische Embolien, Granulomatosen (z. B. Tuberkulose, Granulomatose mit Polyangiitis) und Pilzinfektionen. Ein Portkatheter weist auf eine Tumortherapie hin.",
         vielfalt="Multiple Herde in beiden Lungen statt eines solitären Rundherdes (Mann, 55 J.); die Radiologen-Box der markierten Fassung erfasst nur einen der Herde."),
    dict(id="00011832_002", befund="Rundherd-links-Oberfeld-ap", markiert=True, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie; Onkologie",
         titel="Rundherd im linken Oberfeld in a.p.-Technik",
         diagnose="Pulmonaler Rundherd links",
         beschreibung="Anterior-posteriore Thoraxaufnahme eines älteren Mannes, Seitenbeschriftung 'RIGHT' am rechten Bildrand. Im linken Oberfeld, kranial-lateral des Hilus, ein etwa 1,5–2 cm großer, rundlicher, relativ scharf begrenzter Herd, der sich mit einer Rippe überlagert (Radiologen-Box). Übrige Lunge ohne Herde, Herzschatten in der a.p.-Projektion normal breit, Zwerchfelle glatt.",
         lernhinweise="Rundherde hinter Rippen oder Klavikula werden leicht übersehen – systematisch Feld für Feld beide Seiten vergleichen. Abklärung nach Größe, Morphologie und Risikoprofil (Voraufnahmen, CT, Fleischner-Kriterien).",
         vielfalt="Rundherd links in a.p.-Technik bei einem 64-jährigen Mann – die übrigen Rundherd-Bilder im Archiv sind p.a.-Aufnahmen jüngerer Männer; mit Radiologen-Box (markierte Fassung)."),
    dict(id="00000149_006", befund="Plattenatelektase-links-basal", markiert=True, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie; Anästhesiologie",
         titel="Plattenatelektase links basal in der Bettaufnahme",
         diagnose="Plattenatelektase links basal",
         beschreibung="Anterior-posteriore Bettaufnahme ('AP PORTABLE') eines älteren Mannes. Im linken Unterfeld oberhalb der Zwerchfellkuppel eine horizontal verlaufende, streifenförmige Verdichtung von mehreren Zentimetern Länge – Plattenatelektase (Radiologen-Box). EKG-Elektroden über beiden Oberfeldern und dem Oberbauch, Seitenmarker 'L' oben rechts. Übrige Lunge ohne Infiltrate, Herz in a.p.-Projektion normal breit.",
         lernhinweise="Plattenatelektasen entstehen bei Minderbelüftung (Schonatmung nach Operation, Schmerz, Zwerchfellhochstand) und sind meist harmlos; sie verlaufen horizontal und ändern sich rasch. Abgrenzung zu Narben (konstant) und Infiltraten (flächig, unscharf).",
         vielfalt="Linksseitige basale Plattenatelektase in der a.p.-Bettaufnahme eines 70-jährigen Mannes – das andere Plattenatelektasen-Bild (Frau, 49 J.) zeigt die rechte Seite in p.a.-Technik; mit Radiologen-Box (markierte Fassung)."),
    dict(id="00011885_005", befund="Lungenoedem-interstitiell", markiert=False, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Kardiologie; Intensivmedizin",
         titel="Interstitielles Lungenödem in der Bettaufnahme",
         diagnose="Lungenödem",
         beschreibung="Anterior-posteriore Bettaufnahme ('PORTABLE') einer Frau. Beidseits annähernd symmetrisch vermehrte, unscharfe retikuläre Lungenzeichnung, betont perihilär und in den Mittel- und Unterfeldern, mit unscharf begrenzten Hili – Bild eines interstitiellen Lungenödems. Ein von rechts eingebrachter Katheter bildet eine Schlinge über dem rechten Oberfeld; EKG-Elektrode über dem linken Mittelfeld. Herzschatten nicht wesentlich verbreitert.",
         lernhinweise="Zeichen des interstitiellen Ödems: unscharfe Gefäße und Hili, perihiläre Zeichnungsvermehrung, Kerley-B-Linien, peribronchiales Cuffing; später alveoläres Ödem mit Schmetterlingsmuster. Bei normal großem Herzen auch an nicht-kardiale Ursachen denken (Überwässerung, Niereninsuffizienz, ARDS).",
         vielfalt="Interstitielles Ödemmuster bei normal großem Herzen bei einer 52-jährigen Frau – die beiden älteren Ödem-Bilder stammen von jungen Männern."),
    dict(id="00000938_002", befund="Lungenoedem-intubiert", markiert=False, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Intensivmedizin; Kardiologie",
         titel="Lungenödem bei einer intubierten Intensivpatientin",
         diagnose="Lungenödem",
         beschreibung="Anterior-posteriore Bettaufnahme einer Frau mit zahlreichem Fremdmaterial: Tubus in Projektion auf die Trachea (am ehesten Endotrachealtubus), mehrere EKG-Elektroden und Kabel über Thorax und Hals. Beide Lungen zeigen eine diffuse, annähernd symmetrische retikulär-fleckige Transparenzminderung mit unscharfen Gefäßen, betont perihilär und basal. Mammaschatten links; Seitenmarker 'L' rechts im Bild.",
         lernhinweise="Bei beatmeten Patientinnen und Patienten immer Tubuslage (Spitze ca. 3–5 cm oberhalb der Carina), Katheterlagen und einen Pneumothorax mitbeurteilen. Ödem, ARDS und beidseitige Pneumonie sind im Liegendbild oft nicht sicher zu unterscheiden.",
         vielfalt="Ausgeprägtes beidseitiges Ödemmuster unter Beatmung bei einer 58-jährigen Frau mit viel Fremdmaterial – Intensiv-Variante im Vergleich zum interstitiellen Ödem ohne Tubus."),
    dict(id="00011723_000", befund="Lungenemphysem-Tropfenherz", markiert=False, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie",
         titel="Lungenemphysem mit Überblähung und schmalem Herzen",
         diagnose="Lungenemphysem",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines älteren Mannes. Beide Lungen sind überbläht und vermehrt strahlentransparent mit rarefizierter peripherer Gefäßzeichnung; die Zwerchfelle stehen tief und sind abgeflacht. Das Herz ist schmal und steil gestellt ('Tropfenherz'). Hili regelrecht, keine Infiltrate; unter dem linken Zwerchfell Magen- und Kolonluft.",
         lernhinweise="Radiologische Emphysemzeichen: Überblähung, tiefstehende abgeflachte Zwerchfelle, schmales Herz, vermehrte Transparenz und im Seitbild ein vergrößerter Retrosternalraum. Für frühe Stadien ist das Röntgenbild unempfindlich – Lungenfunktion und CT sind genauer.",
         vielfalt="Klassische Überblähung mit Tropfenherz bei einem 61-jährigen Mann (p.a.) – ergänzt die beiden älteren Emphysem-Fälle (Mann 73 J., Frau 66 J.)."),
    dict(id="00013111_057", befund="Weichteilemphysem-links-Drainage", markiert=False, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Thoraxchirurgie; Notfallmedizin",
         titel="Weichteilemphysem der linken Thoraxwand bei liegender Thoraxdrainage",
         diagnose="Weichteil-/Hautemphysem links (Datensatz-Label 'Emphysema')",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines jungen Mannes. In den Weichteilen der linken lateralen Thoraxwand, der linken Axilla und supraklavikulär streifige und fleckige Luftansammlungen, die die Muskelfasern nachzeichnen (Hautemphysem). Eine Thoraxdrainage zieht von links lateral-kaudal bis in die Lungenspitze; zusätzlich ein EKG-Kabel mit Elektrode links basal. Linke Lunge weitgehend entfaltet, ein kleiner Restpneumothorax ist in der Übersicht nicht sicher abgrenzbar; rechte Lunge und Herz regelrecht.",
         lernhinweise="Das NIH-Label 'Emphysema' umfasst auch das Weichteil-(Haut-)Emphysem – Labels immer am Bild prüfen. Hautemphysem tritt nach Thoraxtrauma, Pneumothorax oder Drainageanlage auf; bei Zunahme Drainagefunktion und Leck prüfen.",
         vielfalt="Kein Lungenemphysem, sondern Luft in den Weichteilen bei einem 20-jährigen Mann mit Thoraxdrainage – zeigt die Mehrdeutigkeit des Datensatz-Labels 'Emphysema'."),
    dict(id="00000024_000", befund="Lungenfibrose-retikulaer", markiert=False, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie",
         titel="Retikuläres Muster bei Lungenfibrose",
         diagnose="Lungenfibrose",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines Mannes mittleren Alters. In beiden Lungen eine vermehrte, grobe retikuläre (netzartige) Zeichnung, betont in den Mittel- und Unterfeldern und links ausgeprägter als rechts. Lungenvolumen erhalten, Zwerchfelle glatt, Herz normal groß. Seitenmarker 'L' mit Kürzel oben rechts.",
         lernhinweise="Retikuläre Verdichtungen mit basaler Betonung sind typisch für fibrosierende interstitielle Lungenerkrankungen (z. B. idiopathische Lungenfibrose); Referenzmethode ist das hochauflösende CT. Frühe Fibrosen sind im Röntgenbild oft kaum sichtbar.",
         vielfalt="Deutliches retikuläres Muster bei erhaltenem Lungenvolumen bei einem 52-jährigen Mann – im Vergleich zu den anderen Fibrose-Fällen (Frau 58 J., Mann 65 J.)."),
    dict(id="00001314_000", befund="Pleuraverdickung-rechts-ausgedehnt", markiert=False, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie; Thoraxchirurgie",
         titel="Ausgedehnte Pleuraverdickung rechts mit Volumenminderung",
         diagnose="Pleuraverdickung rechts (ausgedehnt)",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines jungen Mannes. Rechts eine ausgedehnte, unregelmäßige pleurale Verdickung lateral und apikal, die die volumengeminderte rechte Lunge mantelartig umgibt; die Lunge selbst ist inhomogen mit fleckigen Verdichtungen und Aufhellungen. Linke Lunge frei. Am oberen Bildrand ist der Unterkiefer angeschnitten, oben rechts ein schwarzer Balken im Originalbild.",
         lernhinweise="Ausgedehnte Pleuraverdickungen mit Volumenminderung (Fibrothorax) entstehen z. B. nach Empyem, Hämatothorax oder Tuberkulose; Differenzialdiagnosen sind gekammerter Erguss und Pleuratumoren (Mesotheliom). Die CT klärt Ausdehnung und Ursache.",
         vielfalt="Ausgedehnte, mantelartige Pleuraverdickung mit Volumenminderung bei einem 34-jährigen Mann – deutlich jünger und ausgedehnter als die beiden rechtsseitigen Pleuraverdickungen älterer Patienten im Archiv."),
    dict(id="00013552_000", befund="Normalbefund-junger-Mann", markiert=False, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie",
         titel="Normaler Röntgen-Thorax eines jungen Mannes",
         diagnose="Normalbefund (Label 'No Finding')",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines jungen Mannes in guter Inspiration. Lungen beidseits regelrecht belüftet mit normaler, nach peripher abnehmender Gefäßzeichnung, keine Verdichtungen. Herz schlank und normal groß, Mediastinum mittelständig, Hili regelrecht. Zwerchfelle glatt, Randwinkel spitz; Seitenmarker 'L' oben rechts.",
         lernhinweise="Systematik der Befundung: Technik – Fremdmaterial – Atemwege – Lungen – Pleura – Herz/Mediastinum – Zwerchfell – Knochen/Weichteile. Bei jungen Erwachsenen ist das Herz oft schlank und steil gestellt.",
         vielfalt="Jüngster Normalbefund im Archiv (Mann, 21 J.)."),
    dict(id="00000584_000", befund="Normalbefund-Clips-Oberbauch", markiert=False, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie; Chirurgie",
         titel="Normaler Thorax mit Clips nach Gallenblasenoperation",
         diagnose="Normalbefund (Label 'No Finding')",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines Mannes mittleren Alters. Lungen regelrecht belüftet ohne Verdichtungen, Herz und Mediastinum normal konfiguriert, Zwerchfelle glatt, Randwinkel frei; Magenblase links. Im rechten Oberbauch unterhalb des Zwerchfells mehrere kleine metallische Clips, am ehesten nach Cholezystektomie – ein Nebenbefund außerhalb des Thorax.",
         lernhinweise="Auch Normalbefunde enthalten Nebenbefunde: Metallclips im rechten Oberbauch sprechen für eine frühere Gallenblasenentfernung. Bildränder und Oberbauch immer mitbeurteilen.",
         vielfalt="Normalbefund eines 55-jährigen Mannes mit postoperativem Nebenbefund im Oberbauch."),
    dict(id="00000288_001", befund="Normalbefund-aeltere-Frau", markiert=False, geprueft=GEPRUEFT_BOGEN,
         fach="Radiologie; Pneumologie",
         titel="Normaler Röntgen-Thorax einer älteren Frau",
         diagnose="Normalbefund (Label 'No Finding')",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer älteren Frau. Lungen beidseits ohne Infiltrate oder Rundherde, Gefäßzeichnung regelrecht. Herz normal groß, Aortenbogen gut abgrenzbar; Mammaschatten überlagern beide Unterfelder. Zwerchfelle glatt, Randwinkel frei; Seitenmarker 'L' oben rechts.",
         lernhinweise="Im höheren Alter sind ein etwas prominenter Aortenbogen und Mammaschatten normal; sie dürfen nicht als Raumforderung oder Infiltrat fehlgedeutet werden.",
         vielfalt="Ältester Normalbefund im Archiv (Frau, 62 J.)."),
]

# Feld „vielfalt“ für die bestehenden Einträge (Schlüssel = Bild-ID; markierte Fassung erhält denselben Text + Zusatz)
VIELFALT_ALT = {
    "00013209_018": "Kleiner apikaler Pneumothorax rechts bei einer 74-jährigen Frau, bereits mit Pigtail-Drainage und Clips nach Voroperation – im Archiv daneben ein ausgedehnter (Mann, 31 J.) und ein apikal-paramediastinaler Pneumothorax links (Frau, 33 J.).",
    "00013337_000": "Typischer großer, teils gekammerter Pleuraerguss rechts bei einem 65-jährigen Mann mit Portkatheter – Gegenstück zum kleinen linksseitigen Erguss (Mann, 45 J.).",
    "00012288_000": "Kardiomegalie ohne Fremdmaterial bei einer 65-jährigen Frau (p.a., Mammaschatten) – im Archiv daneben linksventrikuläre Konfiguration und zwei Fälle nach Herzoperation.",
    "00012793_000": "Linksventrikuläre Konfiguration (ausladender linker Herzrand) bei einem 54-jährigen Mann mit moderatem HTQ um 0,55 – im Gegensatz zur globalen Vergrößerung nach Sternotomie.",
    "00012892_010": "Periphere, glatt begrenzte Raumforderung im rechten Oberfeld bei einem 42-jährigen Mann mit getunneltem Katheter – ergänzt die hiläre Raumforderung (Frau, 59 J.).",
    "00012374_000": "Solitärer Rundherd im linken Oberfeld bei einem 34-jährigen Mann (p.a.), teils von einer Rippe überlagert – jüngster Rundherd-Fall.",
    "00013673_001": "Diskreter, peripherer Rundherd im rechten Mittelfeld bei einem 46-jährigen Mann – schwierig zu erkennen (Rippenüberlagerung).",
    "00013685_000": "Plattenatelektase rechts in p.a.-Technik bei einer 49-jährigen Frau – das zweite Plattenatelektasen-Bild zeigt die linke Seite in a.p.-Bettaufnahme (Mann, 70 J.).",
    "00000808_002": "Unterlappenatelektase links (retrokardial) bei einer 50-jährigen Frau – lappenbezogener Kollaps statt streifiger Plattenatelektase.",
    "00013391_005": "Pneumonie rechts bei einer 45-jährigen Frau (p.a.) – erwachsene Patientin mit einseitigem Befall.",
    "00011583_000": "Linksbasale Pneumonie bei einem 67-jährigen Mann mit Radiologen-Box – einzige linksseitige Pneumonie im Archiv.",
    "00012364_045": "Beidseitige Infiltrate bei einer 53-jährigen Intensivpatientin in a.p.-Technik – Intensiv-Variante neben der beidseitigen Pneumonie eines 65-jährigen Mannes.",
    "00012028_006": "Konsolidierung im rechten Unterlappen bei einer 68-jährigen Frau (p.a.).",
    "00000491_020": "Konsolidierung rechts bei einem 26-jährigen Mann – jüngster Erwachsener der Konsolidierungs-Gruppe.",
    "00012626_014": "Lungenödem bei einem 30-jährigen Mann in a.p.-Bettaufnahme ohne Beatmung.",
    "00011619_009": "Lungenödem bei einem beatmeten 29-jährigen Mann (a.p.) – im Archiv daneben zwei Frauen (52 und 58 J.).",
    "00012710_000": "Emphysem bei einem 73-jährigen Mann (p.a.) – ältester Emphysem-Patient.",
    "00000334_002": "Emphysem bei einer 66-jährigen Frau (p.a.) – einzige Frau der Emphysem-Gruppe.",
    "00013429_000": "Lungenfibrose bei einer 58-jährigen Frau (p.a.) – einzige Frau der Fibrose-Gruppe.",
    "00013471_026": "Lungenfibrose bei einem 65-jährigen Mann (p.a.) – ältester Fibrose-Patient.",
    "00013164_000": "Pleuraschwarte rechts bei einem 78-jährigen Mann – ältester Patient mit Pleuraverdickung.",
    "00000138_006": "Pleuraverdickung rechts bei einer 68-jährigen Frau – einzige Frau der Gruppe; die ausgedehnteste Verdickung zeigt ein 34-jähriger Mann.",
    "00000111_000": "Hiatushernie mit Luft-Flüssigkeits-Spiegel bei einer 86-jährigen Frau – mit Spiegel als Leitzeichen.",
    "00013716_000": "Retrokardiale Hiatushernie ohne deutlichen Spiegel bei einer 54-jährigen Frau.",
    "00013277_000": "Normalbefund eines 34-jährigen Mannes – im Archiv daneben Normalbefunde von 21 bis 62 Jahren.",
    "00013023_000": "Normalbefund einer 33-jährigen Frau mit symmetrischen Mammaschatten.",
}


def vielfalt():
    """Ergänzt das Feld „vielfalt“ bei bestehenden Einträgen und baut AUSWAHL_VIELFALT (idempotent)."""
    de, bb = tabellen()
    d = de.set_index("Image Index")
    man = kt.Manifest(KEY)
    # 1) bestehende Einträge: nur Feld „vielfalt“ ergänzen, Reihenfolge und alle übrigen Felder bleiben
    rows = man.entries()
    for r in rows:
        bid = Path(r["staging_datei"]).name.split("_")[1] + "_" + Path(r["staging_datei"]).name.split("_")[2]
        if bid in VIELFALT_ALT:
            r["vielfalt"] = VIELFALT_ALT[bid] + (" Markierte Lösungsfassung mit Radiologen-Box."
                                                 if r["staging_datei"].endswith("_markiert.png") else "")
    man.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    # 2) neue Einträge (gleiche Felder und Konventionen wie build())
    for a in AUSWAHL_VIELFALT:
        name = a["id"] + ".png"
        r = d.loc[name]
        src = KAND / name
        teil = int(r["teil"])
        sex = {"M": "männlich", "F": "weiblich"}[r["Patient Sex"]]
        view = r["View Position"]
        modal = ("Röntgen-Thorax p.a. (posterior-anterior, im Stehen)" if view == "PA"
                 else "Röntgen-Thorax a.p. (anterior-posterior, mobile Bettaufnahme)")
        boxes = bb[bb.img == name]
        box_txt = "; ".join(f"BBox {b.finding} [x={b.x:.0f}, y={b.y:.0f}, w={b.w:.0f}, h={b.h:.0f} px]"
                            for b in boxes.itertuples())
        label = f"Finding Labels: {r['Finding Labels']}; View Position: {view}" + (f"; {box_txt}" if box_txt else "")
        hinweis = ("Labels per NLP aus den Befundberichten extrahiert (laut Datensatz > 90 % korrekt, Fehler möglich); "
                   "Befund visuell plausibilisiert. ")
        hinweis += ("Radiologen-Bounding-Box vorhanden (BBox_List_2017.csv). " if box_txt else
                    "Keine Radiologen-Box; Einzel-Label-Bild. ")
        hinweis += ("Im Bild nur technische Beschriftungen (Seitenmarker, MTRA-Kürzel bzw. 'PORTABLE/AP'), "
                    "keine Patientendaten. Quelle muss mit Link, Dank an das NIH Clinical Center und Zitat des "
                    "CVPR-2017-Artikels genannt werden (FAQ Q04). Vielfalts-Erweiterung vom 15.12.2026.")
        base = dict(
            quelle_key=KEY, fachgebiet=a["fach"], modalitaet=modal, modalitaet_kurz="Roentgen-Thorax",
            koerperregion="Thorax", diagnose=a["diagnose"], lernhinweise=a["lernhinweise"],
            patient=f"{sex}, {int(r['Patient Age'])} Jahre", label_original=label,
            original_id=f"{name} (Patient ID {int(r['Patient ID'])}, Follow-up #{int(r['Follow-up #'])}, Archiv images_{teil:03d}.tar.gz)",
            original_url=f"{tar_url(teil)}#images/{name}", datensatz_url=DATENSATZ_URL, lizenz=LIZENZ,
            lizenz_url=LIZENZ_URL, urheber=URHEBER, zitation=ZITATION, geprueft=a["geprueft"],
        )
        dst = STAGE / f"NIH-CXR14_{a['id']}_{a['befund']}.png"
        shutil.copyfile(src, dst)
        man.add(**base, staging_datei=str(dst), befund_kurz=a["befund"], titel=a["titel"],
                beschreibung=a["beschreibung"], namensnennung=NAMENSNENNUNG, vielfalt=a["vielfalt"],
                bearbeitung="unverändert (Original-PNG des Datensatzes, 1024 × 1024 px, 8 bit Graustufen)",
                hinweise=hinweis)
        if a["markiert"] and len(boxes):
            dstm = STAGE / f"NIH-CXR14_{a['id']}_{a['befund']}_markiert.png"
            im = mit_box(name, boxes[["x", "y", "w", "h"]].values.tolist(), width=3)
            kt.save_png(im, dstm)
            man.add(**base, staging_datei=str(dstm), befund_kurz=a["befund"] + "-markiert",
                    titel=a["titel"] + " (markiert)",
                    beschreibung=a["beschreibung"] + " In dieser Fassung ist die vom Radiologen gesetzte "
                                 "Befund-Box (" + ", ".join(sorted(set(boxes.finding))) + ") als gelber Rahmen eingezeichnet.",
                    namensnennung=NAMENSNENNUNG + ", bearbeitet", vielfalt=a["vielfalt"] + " Markierte Lösungsfassung.",
                    bearbeitung="Radiologen-Bounding-Box aus BBox_List_2017.csv als gelber Rahmen (3 px) "
                                "eingezeichnet, dafür in RGB umgewandelt; sonst unverändert (1024 × 1024 px)",
                    hinweise=hinweis + " Markierte Lösungsfassung zum Originalbild.")
    print(f"{len(man.entries())} Manifest-Einträge in {man.path}")

# =========================================================================== VIELFALT 19.12.2026
# Zweite Erweiterung: eindeutige Beispiele für Hiatushernie und Konsolidierung (höchstens 8 neue Einträge).
# Dafür wurde zusätzlich der Archivteil images_004.tar.gz (3,84 GB) gestreamt – unter den noch nicht genutzten
# Teilen der mit den meisten Einzel-Label-Hernien in p.a.-Technik (12 Bilder von 11 Patienten) und 26 p.a.-Bildern
# mit Einzel-Label „Consolidation“. Das Archiv wird NICHT gespeichert; nur die Kandidaten-PNGs landen in
# raw/NIH-CXR14/kandidaten/. Bestehende Einträge bleiben unverändert, nur ihr Feld „vielfalt“ wird bei Bedarf
# aktualisiert (VIELFALT_UPDATE_1912). Aufruf:
#     python3 -I NIH-CXR14.py v1912_extract   # images_004 streamen und Kandidaten entnehmen
#     python3 -I NIH-CXR14.py v1912_sheets    # Kontaktbögen (≤ 12 Kacheln, ID in jeder Kachel)
#     python3 -I NIH-CXR14.py vielfalt        # Erweiterungen vom 15.12. und 19.12.2026 (idempotent)
V2_TEIL = 4


def v1912_kandidaten() -> dict:
    """Deterministische Kandidaten aus images_004: alle Bilder mit Label „Hernia“ (auch Mehrfach-Labels),
    alle p.a.-Bilder mit Einzel-Label „Consolidation“, höchstens 12 a.p.-Bilder (über das Alter gestreut) und –
    zweiter Durchlauf, weil unter den Einzel-Label-Bildern keine eindeutige Lappenkonsolidierung war – alle
    p.a.-Bilder mit „Consolidation“ plus genau einem weiteren Label."""
    de, _ = tabellen()
    d = de[(de.teil == V2_TEIL) & ~de["Image Index"].isin(DUPLIKATE)]
    hern = d[d["Finding Labels"].str.contains("Hernia")].sort_values(["Patient ID", "Image Index"])
    kons = d[d["Finding Labels"] == "Consolidation"]
    kpa = kons[kons["View Position"] == "PA"].sort_values(["Patient Age", "Image Index"])
    kap = kons[kons["View Position"] == "AP"].sort_values(["Patient Age", "Image Index"])
    if len(kap) > 12:
        kap = kap.iloc[np.linspace(0, len(kap) - 1, 12).round().astype(int)]
    k2 = d[d["Finding Labels"].str.contains("Consolidation") & (d.nlab == 2) & (d["View Position"] == "PA")]
    k2 = k2.sort_values(["Finding Labels", "Patient Age", "Image Index"])
    return {"hernie": list(hern["Image Index"]), "konsolidierung_pa": list(kpa["Image Index"]),
            "konsolidierung_ap": list(kap["Image Index"]), "konsolidierung_2label_pa": list(k2["Image Index"])}


def v1912_extract():
    want = {n for v in v1912_kandidaten().values() for n in v if not (KAND / n).exists()}
    print(f"Teil {V2_TEIL}: {len(want)} Kandidaten zu extrahieren", flush=True)
    if not want:
        return
    stream = io.BufferedReader(ResumableStream(tar_url(V2_TEIL)), buffer_size=1 << 20)
    with tarfile.open(fileobj=stream, mode="r|gz") as tf:
        for m in tf:
            name = Path(m.name).name
            if m.isfile() and name in want:
                (KAND / name).write_bytes(tf.extractfile(m).read())   # nur PNG-Bytes, keine tar-Pfade übernommen
                want.discard(name)
                print("  ", name, "– offen:", len(want), flush=True)
                if not want:
                    break
    print(f"Teil {V2_TEIL}: fertig, fehlend: {len(want)}", flush=True)


def v1912_sheets():
    de, _ = tabellen()
    d = de.set_index("Image Index")
    for gname, imgs in v1912_kandidaten().items():
        imgs = [n for n in imgs if (KAND / n).exists()]
        for k in range(0, len(imgs), 12):
            chunk = imgs[k:k + 12]
            labels = [f"{n[:12]} {d.loc[n, 'View Position']} {d.loc[n, 'Patient Sex']}{d.loc[n, 'Patient Age']} "
                      f"{d.loc[n, 'Finding Labels'][:26]}" for n in chunk]
            out = INTERN / f"v1912_{gname}_{k // 12}.jpg"
            kt.contact_sheet([KAND / n for n in chunk], out, cols=4, cell=330, labels=labels)
            print(out, len(chunk))


# Feste Auswahl. Sichtung: Kontaktbögen _intern/v1912_*.jpg, Ausschnitte der Retrokardialregion
# (v1912_hernie_ausschnitt.jpg) bzw. der Unterfelder (v1912_konsolidierung_ausschnitt.jpg), danach jedes ausgewählte
# Bild einzeln in voller Auflösung. Verworfen u. a.: Hernien 00008015_000, 00006713_017, 00006868_009, 00007712_002,
# 00007894_005, 00008350_000, 00008694_000, 00008885_007, 00008994_000 (retrokardialer Befund nicht eindeutig),
# 00008447_001 (Jugendliche), 00008508_003/004 (Kolon rechts subphrenisch, Abgrenzung zur Interposition unklar);
# Konsolidierungen 00008369_000 (multifokal mit Herden/Katheter, unklar), 00006833_003, 00008295_033, 00009073_001
# (eher Erguss bzw. Zwerchfellhochstand), 00009212_002 (unscharf, nicht eindeutig), 00008468_002, 00006763_007,
# 00007520_004 (Minderjährige). Bei 00008678_006 und 00007534_034 ragen Kinn bzw. Unterkieferkontur in den oberen
# Bildrand: die oberen 125 bzw. 100 Pixelzeilen werden abgeschnitten (keine Gesichtsanteile; Grenze in 4×-Vergrößerung
# bestimmt, _intern/v1912_kinn_zoom*.png), sonst bleiben die Pixel unverändert.
AUSWAHL_1912 = [
    dict(id="00008328_000", befund="Hiatushernie-gross-mit-Spiegel", geprueft=GEPRUEFT,
         fach="Radiologie; Gastroenterologie; Viszeralchirurgie",
         titel="Große Hiatushernie mit Luft-Flüssigkeits-Spiegel hinter dem Herzen",
         diagnose="Hiatushernie (große retrokardiale Hernie mit Spiegel)",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau. Hinter dem Herzschatten projiziert sich eine große, rundlich-ovale, glatt begrenzte Verschattung, die den rechten Herzrand nach rechts überragt; in ihrem oberen Anteil ein scharfer horizontaler Luft-Flüssigkeits-Spiegel mit schmaler Luftsichel darüber – typisch für eine große Hiatushernie mit intrathorakal gelegenem Magenanteil. Der Aortenbogen ist prominent. Beide Lungen sind belüftet und eher transparent, ohne Infiltrate (laut Datensatz-Label zusätzlich Emphysem und Pleuraverdickung, im Bild nicht führend); Mammaschatten überlagern beide Unterfelder. Am unteren Bildrand ein runder Kleidungsknopf außerhalb des Körpers, Seitenmarker „L“ mit MTRA-Kürzel oben rechts.",
         lernhinweise="Leitzeichen der Hiatushernie im p.a.-Bild ist eine retrokardiale Struktur mit Luft oder Luft-Flüssigkeits-Spiegel in Projektion auf die Mittellinie. Große (paraösophageale) Hernien bis zum „Upside-down-Magen“ können zu Volvulus oder Inkarzeration führen. Differenzialdiagnosen: epiphrenisches Divertikel, Achalasie mit Spiegel im Ösophagus, Mediastinalabszess – Klärung durch Seitbild, Breischluck oder CT.",
         vielfalt="Größte Hernie im Archiv (Frau, 59 J.): ovale Verschattung, die den rechten Herzrand überragt, mit Spiegel im oberen Anteil – im Gegensatz zu den kleineren retrokardialen Hernien mit Spiegel (Mann 56 J., Frauen 55 und 86 J.) und der Hernie ohne Spiegel (Frau 54 J.)."),
    dict(id="00007352_000", befund="Hiatushernie-Spiegel-Port", geprueft=GEPRUEFT,
         fach="Radiologie; Gastroenterologie; Viszeralchirurgie",
         titel="Hiatushernie mit Luft-Flüssigkeits-Spiegel bei einem Mann mit Portkatheter",
         diagnose="Hiatushernie",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines Mannes. Hinter dem Herzschatten, in Projektion auf die untere Herzhälfte links paravertebral, eine gasgefüllte Struktur mit scharfem horizontalem Luft-Flüssigkeits-Spiegel – typischer Befund einer Hiatushernie. Im rechten Mittelfeld projiziert sich die Kammer eines Portkatheter-Systems; der Katheter zieht bogenförmig nach kranial zur rechten Lungenspitze und von dort nach zentral. Lungen ohne Infiltrate, Herz nicht vergrößert, Zwerchfelle glatt begrenzt. Seitenmarker „L“ mit MTRA-Kürzel oben rechts.",
         lernhinweise="Ein Luft-Flüssigkeits-Spiegel in der Mittellinie hinter dem Herzen spricht zuerst für eine Hiatushernie – nicht mit einem Lungenabszess oder einer Kaverne verwechseln, die im Lungenparenchym liegen. Klinisch oft Reflux, Völlegefühl oder retrosternaler Druck; Bestätigung durch Seitbild, Breischluck oder CT.",
         vielfalt="Einziger Mann der Hernien-Gruppe (56 J.): mittelgroße retrokardiale Hernie mit scharfem Spiegel, zusätzlich Portkatheter als Fremdmaterial."),
    dict(id="00006624_000", befund="Hiatushernie-Spiegel-Kolon", geprueft=GEPRUEFT,
         fach="Radiologie; Gastroenterologie; Viszeralchirurgie",
         titel="Hiatushernie mit Spiegel und geblähten Kolonschlingen im linken Oberbauch",
         diagnose="Hiatushernie",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau. Hinter dem Herzen, in Projektion auf die Herzmitte, ein querer Luft-Flüssigkeits-Spiegel in einer retrokardialen, gashaltigen Struktur – Hinweis auf eine Hiatushernie. Im linken Oberbauch unmittelbar unter der linken Zwerchfellkuppel stark gasgefüllte Kolonschlingen mit Haustrierung bis an den linken Bildrand. Lungen beidseits ohne Infiltrate (laut Datensatz-Label zusätzlich Atelektase, im Bild nicht eindeutig abgrenzbar), Herz nicht vergrößert; Mammaschatten beidseits. Seitenmarker „L“ mit MTRA-Kürzel oben rechts.",
         lernhinweise="Retrokardiale Spiegel gehören zur Hiatushernie; geblähte Kolonschlingen unter dem linken Zwerchfell sind dagegen meist ein abdomineller Nebenbefund. Entscheidend ist, ob Darmschlingen oberhalb oder unterhalb der Zwerchfellkontur liegen (Zwerchfellhernie bzw. Interposition vs. normale Lage) – bei Zweifel Seitbild oder CT.",
         vielfalt="Hernie mit Spiegel bei einer 55-jährigen Frau, kombiniert mit stark geblähtem Kolon im linken Oberbauch – Lernbild für die Abgrenzung retrokardialer Hernie vs. subphrenischer Darmgasfüllung."),
    dict(id="00008678_006", befund="Konsolidierung-links-ausgedehnt", geprueft=GEPRUEFT, oben_px=125,
         fach="Radiologie; Pneumologie; Infektiologie",
         titel="Ausgedehnte Konsolidierung der linken Lunge mit Silhouettenzeichen",
         diagnose="Konsolidierung links (Mittel- und Unterfeld; laut Datensatz-Label mit Atelektase)",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau (oberer Bildrand mit Kinnschatten abgeschnitten). Die linke Lunge ist im Mittel- und Unterfeld und teilweise im Oberfeld fleckig-konfluierend verdichtet; linker Herzrand und linke Zwerchfellkontur sind nicht mehr abgrenzbar (Silhouettenzeichen), innerhalb der Verdichtung einzelne lufthaltige Aussparungen im Sinne eines Aerobronchogramms. Die rechte Lunge ist frei belüftet. Rechts infraklavikulär ein Portkatheter-System mit nach zentral ziehendem Katheter; an der linken lateralen Thoraxwand bzw. Axilla kleine metallische Clips (Hinweis auf eine Voroperation). Im linken Oberbauch gasgefüllte Darmschlingen.",
         lernhinweise="Konsolidierung bedeutet Ersatz der Alveolarluft durch Flüssigkeit, Zellen oder Gewebe; typisch sind Aerobronchogramm und Silhouettenzeichen (verlorener linker Herzrand → Lingula, verlorene Zwerchfellkontur → Unterlappen). Kommt eine Atelektase hinzu, zeigt sich zusätzlich Volumenminderung. Ursachen u. a. Pneumonie, tumoröse Bronchusobstruktion, Einblutung – bei liegendem Port an Grunderkrankung und Infektion denken.",
         vielfalt="Ausgedehnteste und einzige linksseitige Konsolidierung im Archiv (Frau, 52 J., p.a.) mit Silhouettenzeichen an Herz und Zwerchfell – im Gegensatz zu den umschriebenen rechtsseitigen Konsolidierungen (Frau 68 J., Mann 26 J.)."),
    dict(id="00007191_012", befund="Konsolidierung-rechts-mit-Erguss", geprueft=GEPRUEFT,
         fach="Radiologie; Pneumologie; Infektiologie",
         titel="Konsolidierung rechts mit Begleiterguss bei einem jungen Mann",
         diagnose="Konsolidierung rechts mit Pleuraerguss",
         beschreibung="Posterior-anteriore Thoraxaufnahme eines jungen Mannes. Die rechte Lunge ist ab dem Mittelfeld nach kaudal verschattet: perihilär und im Mittelfeld fleckig-konfluierende, unscharf begrenzte Verdichtungen (Konsolidierung), nach basal eine homogene dichte Verschattung, die rechte Zwerchfellkontur, Randwinkel und rechten Herzrand auslöscht (Begleiterguss). Rechts apikal-paramediastinal ein dünner, bogig verlaufender Katheter (am ehesten zentraler Venenkatheter). Die linke Lunge ist frei; unter dem linken Zwerchfell eine große Magenblase mit Luft-Flüssigkeits-Spiegel. Seitenmarker „L“ mit MTRA-Kürzel oben rechts.",
         lernhinweise="Konsolidierung und Erguss treten oft gemeinsam auf (parapneumonischer Erguss): die Konsolidierung ist fleckig und unscharf, der Erguss homogen, basal betont und löscht Zwerchfell und Randwinkel aus. Die Sonographie klärt Ergussmenge und Punktionsbedarf; bei Verdacht auf Empyem punktieren.",
         vielfalt="Mischbild aus Konsolidierung und Begleiterguss rechts bei einem 30-jährigen Mann – im Gegensatz zu den Konsolidierungen ohne Erguss."),
    dict(id="00008701_003", befund="Konsolidierungen-multifokal-beidseits", geprueft=GEPRUEFT,
         fach="Radiologie; Pneumologie; Infektiologie",
         titel="Multifokale Konsolidierungen beider Lungen",
         diagnose="Multifokale Konsolidierungen beidseits (laut Datensatz-Label mit Infiltraten)",
         beschreibung="Posterior-anteriore Thoraxaufnahme einer Frau. In beiden Lungen ausgedehnte fleckige bis konfluierende, unscharf begrenzte Verdichtungen, betont in den Mittel- und Unterfeldern beidseits; auch die Oberfelder sind teilweise betroffen. Rechts apikal ein schlingenförmig verlaufender dünner Katheter (am ehesten zentraler Venenkatheter) mit kleinem metallischem Verbindungsstück, im linken Oberfeld lateral mehrere kleine metallische Clips bzw. Klammernahtmaterial (Voroperation). Herz nicht vergrößert, Mammaschatten beidseits, unter dem linken Zwerchfell die Magenblase. Am unteren Bildrand auf der rechten Patientenseite ein gebogener Schlauch außerhalb des Thorax; Seitenmarker „L“ mit MTRA-Kürzel oben rechts.",
         lernhinweise="Multifokale beidseitige Konsolidierungen haben eine breite Differenzialdiagnose: Bronchopneumonie (bei Immunsuppression auch opportunistische Erreger), organisierende Pneumonie, Aspiration, Vaskulitis mit Einblutung. Klinik, Immunstatus und Verlauf entscheiden; die CT hilft bei der Einordnung.",
         vielfalt="Multifokale Konsolidierungen beider Lungen bei einer 46-jährigen Frau in p.a.-Technik mit Katheter und Clips nach Voroperation – im Gegensatz zur diffusen Intensiv-Variante (a.p., beatmet) und zu den einseitigen Konsolidierungen."),
    dict(id="00007534_034", befund="Konsolidierungen-beidseits-beatmet", geprueft=GEPRUEFT, oben_px=100,
         fach="Radiologie; Pneumologie; Intensivmedizin",
         titel="Beidseitige Konsolidierungen beim beatmeten Intensivpatienten",
         diagnose="Konsolidierungen beidseits",
         beschreibung="Anterior-posteriore Bettaufnahme eines Mannes (oberer Bildrand mit Kinnschatten abgeschnitten). Beide Lungen zeigen ausgedehnte, fleckig-konfluierende, unscharf begrenzte Verdichtungen, betont in den Mittel- und Unterfeldern; die Zwerchfellkonturen sind nur unscharf abgrenzbar, die Herzgröße ist im Liegen nicht sicher beurteilbar. In der Trachea ein Endotrachealtubus, in der Mittellinie eine nach kaudal ziehende Sonde (am ehesten Magensonde); EKG-Elektroden und Kabel projizieren sich über Schultern und Thorax. Der Seitenmarker „R“ oben links ist durch den Zuschnitt bis auf einen Rest des Halters entfallen.",
         lernhinweise="Beidseitige diffuse Konsolidierungen beim beatmeten Patienten sind vieldeutig: ARDS, beidseitige Pneumonie, Lungenödem oder Einblutung. Hilfreich sind Verteilung (zentral vs. peripher), Herzgröße, Ergüsse und Verlauf; Tubus-, Sonden- und Katheterlage immer mitbefunden.",
         vielfalt="Einzige diffuse beidseitige Konsolidierung im Archiv: beatmeter 54-jähriger Mann in a.p.-Bettaufnahme mit Tubus und Sonde – Gegenstück zu den einseitigen p.a.-Befunden."),
]

# Aktualisierter Text im Feld „vielfalt“ bestehender Einträge (Schlüssel = Bild-ID), weil neue Vergleichsbilder
# hinzugekommen sind. Ein vorhandener Zusatz zur markierten Fassung bleibt erhalten.
VIELFALT_UPDATE_1912 = {
    "00000111_000": "Hiatushernie mit Luft-Flüssigkeits-Spiegel bei einer 86-jährigen Frau – älteste Patientin der Hernien-Gruppe; weitere Hernien mit Spiegel zeigen ein 56-jähriger Mann mit Port, eine 55-Jährige mit geblähtem Kolon und eine sehr große Hernie einer 59-Jährigen.",
    "00013716_000": "Retrokardiale Hiatushernie ohne deutlichen Spiegel bei einer 54-jährigen Frau – einzige Hernie der Gruppe ohne Spiegel und daher am schwersten zu erkennen.",
    "00012028_006": "Umschriebene Konsolidierung im rechten Unterlappen bei einer 68-jährigen Frau (p.a.) – im Archiv daneben eine ausgedehnte linksseitige, eine multifokale und eine beidseitige Intensiv-Konsolidierung sowie ein Mischbild mit Erguss.",
}


def _vielfalt_neu(alt: str, text: str) -> str:
    for zusatz in (" Markierte Lösungsfassung mit Radiologen-Box.", " Markierte Lösungsfassung."):
        if alt.endswith(zusatz):
            return text + zusatz
    return text


def vielfalt_1912():
    """Baut AUSWAHL_1912 (gleiche Felder/Konventionen wie vielfalt()) und aktualisiert „vielfalt“ (idempotent)."""
    de, bb = tabellen()
    d = de.set_index("Image Index")
    man = kt.Manifest(KEY)
    rows = man.entries()
    for r in rows:
        bid = "_".join(Path(r["staging_datei"]).name.split("_")[1:3])
        if bid in VIELFALT_UPDATE_1912:
            r["vielfalt"] = _vielfalt_neu(r.get("vielfalt", ""), VIELFALT_UPDATE_1912[bid])
    man.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    alt_pid = set(de[de["Image Index"].isin({a["id"] + ".png" for a in AUSWAHL + AUSWAHL_VIELFALT})]["Patient ID"])
    for a in AUSWAHL_1912:
        name = a["id"] + ".png"
        r = d.loc[name]
        assert int(r["Patient ID"]) not in alt_pid, ("Patient schon im Archiv", name)
        assert int(r["teil"]) == V2_TEIL and name not in DUPLIKATE
        src = KAND / name
        with Image.open(src) as im:
            assert im.size == (1024, 1024) and im.mode == "L", (name, im.size, im.mode)
        sex = {"M": "männlich", "F": "weiblich"}[r["Patient Sex"]]
        view = r["View Position"]
        modal = ("Röntgen-Thorax p.a. (posterior-anterior, im Stehen)" if view == "PA"
                 else "Röntgen-Thorax a.p. (anterior-posterior, mobile Bettaufnahme)")
        boxes = bb[bb.img == name]
        box_txt = "; ".join(f"BBox {b.finding} [x={b.x:.0f}, y={b.y:.0f}, w={b.w:.0f}, h={b.h:.0f} px]"
                            for b in boxes.itertuples())
        label = f"Finding Labels: {r['Finding Labels']}; View Position: {view}" + (f"; {box_txt}" if box_txt else "")
        hinweis = ("Labels per NLP aus den Befundberichten extrahiert (laut Datensatz > 90 % korrekt, Fehler möglich); "
                   "Befund visuell plausibilisiert. ")
        hinweis += ("Radiologen-Bounding-Box vorhanden (BBox_List_2017.csv). " if box_txt else
                    "Keine Radiologen-Box; Einzel-Label-Bild. " if "|" not in r["Finding Labels"] else
                    "Keine Radiologen-Box; Mehrfach-Label-Bild. ")
        hinweis += ("Im Bild nur technische Beschriftungen (Seitenmarker, MTRA-Kürzel bzw. 'PORTABLE/AP'), "
                    "keine Patientendaten. Quelle muss mit Link, Dank an das NIH Clinical Center und Zitat des "
                    "CVPR-2017-Artikels genannt werden (FAQ Q04). Vielfalts-Erweiterung vom 19.12.2026 "
                    "(Archivteil images_004).")
        base = dict(
            quelle_key=KEY, fachgebiet=a["fach"], modalitaet=modal, modalitaet_kurz="Roentgen-Thorax",
            koerperregion="Thorax", diagnose=a["diagnose"], lernhinweise=a["lernhinweise"],
            patient=f"{sex}, {int(r['Patient Age'])} Jahre", label_original=label,
            original_id=f"{name} (Patient ID {int(r['Patient ID'])}, Follow-up #{int(r['Follow-up #'])}, Archiv images_{V2_TEIL:03d}.tar.gz)",
            original_url=f"{tar_url(V2_TEIL)}#images/{name}", datensatz_url=DATENSATZ_URL, lizenz=LIZENZ,
            lizenz_url=LIZENZ_URL, urheber=URHEBER, zitation=ZITATION, geprueft=a["geprueft"],
        )
        dst = STAGE / f"NIH-CXR14_{a['id']}_{a['befund']}.png"
        if a.get("oben_px"):            # Kinnschatten am oberen Rand entfernen (keine Gesichtsanteile)
            with Image.open(src) as im:
                zuschnitt = im.crop((0, a["oben_px"], im.width, im.height))
                zuschnitt.load()
            kt.save_png(zuschnitt, dst)
            bearb = (f"oberer Bildrand ({a['oben_px']} Pixelzeilen mit Kinnschatten) abgeschnitten, damit keine "
                     f"Gesichtsanteile im Bild sind; sonst unverändert (Original-PNG, 8 bit Graustufen), neue Größe "
                     f"{zuschnitt.width} × {zuschnitt.height} px")
            namens = NAMENSNENNUNG + ", bearbeitet"
        else:
            shutil.copyfile(src, dst)
            bearb = "unverändert (Original-PNG des Datensatzes, 1024 × 1024 px, 8 bit Graustufen)"
            namens = NAMENSNENNUNG
        man.add(**base, staging_datei=str(dst), befund_kurz=a["befund"], titel=a["titel"],
                beschreibung=a["beschreibung"], namensnennung=namens, vielfalt=a["vielfalt"], bearbeitung=bearb,
                hinweise=hinweis + (" " + a["extra"] if a.get("extra") else ""))
    print(f"{len(man.entries())} Manifest-Einträge in {man.path}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    {"meta": meta, "extract": extract, "sheets": sheets, "build": build,
     "vielfalt_sheets": vielfalt_sheets, "vielfalt": lambda: (vielfalt(), vielfalt_1912()),
     "v1912_extract": v1912_extract, "v1912_sheets": v1912_sheets}[cmd]()
