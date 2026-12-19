# Bildkataloge – alle zugänglichen Bilder je Datenbank

Stand: 19.12.2026 · erzeugt mit `python3 -I werkzeuge/katalog.py alle` und `… readme`.
Die Kataloge listen **jedes verfügbare Bild** der Datensätze aus deren Metadaten – es wurden dafür **keine Bilder
geladen**. Sie dienen dazu, gezielt weitere Patientinnen/Patienten derselben Diagnose (Vielfalt) auszuwählen und die
Bilder bei Bedarf vollständig herunterzuladen. Insgesamt **751,580 Zeilen** in 19 Dateien
(99.7 MB, .gz-Dateien komprimiert gezählt).

## Dateiformat
`<Nr>_<key>_katalog.csv` (Nr = Ordnernummer im Bildarchiv), UTF-8 mit BOM, Trennzeichen `;`, eine Zeile je Bild.
Sehr große Kataloge sind geteilt: der Teilkatalog `<Nr>_<key>_<Teil>_katalog.csv.gz` hat dasselbe Format, ist aber
gzip-komprimiert – erst entpacken (Mac: Doppelklick im Finder oder `gunzip -k <datei>.csv.gz`; Windows: 7-Zip
„Hier entpacken“), dann die `.csv` wie gewohnt in Excel öffnen; in Python/Colab direkt lesbar mit
`pandas.read_csv("<datei>.csv.gz", sep=";")`. Spalten:

| Spalte | Inhalt |
|---|---|
| quelle_key | Quellen-Schlüssel wie in `bildindex.csv` |
| bild_id | Dateiname/ID im Datensatz |
| patient_id | Patienten-/Fall-ID laut Datensatz (leer = vom Datensatz nicht angegeben) |
| diagnose_original | Original-Label(s) des Datensatzes |
| diagnose_de | deutsche Übertragung (feste Zuordnungstabelle je Quelle in `katalog.py`) |
| merkmale | was der Datensatz hergibt: Alter, Geschlecht, Seite/Region, Projektion/Ansicht, Hauttyp, Gerät, Symptome … |
| lizenz | Lizenz laut Datensatz |
| download | Pfad im Archiv (erste Komponente = Archivdatei, s. u.) oder direkte URL |
| im_archiv | KT-ID(s), falls das Bild schon im Bildarchiv liegt (Abgleich über die Original-ID in `bildindex.csv`) |

Zeilen mit **„ACHTUNG“** in `merkmale` (SCIN: Kopf/Hals; PAD-UFES-20: Gesicht, Nase, Ohr, Lippe, Hals, Kopfhaut;
ISIC: Lokalisation Kopf/Hals sowie klinische Übersichtsaufnahmen) können Gesichtsanteile zeigen – vor Nutzung prüfen
und ggf. verpixeln. Alters­angaben < 18 J. kennzeichnen Kinder (bei
Gesichtsbildern ausschließen).

## Umfang je Quelle
| Nr | Quelle | Datei | Bilder | Patienten/Fälle | im Archiv | MB | Lizenz |
|---|---|---|---:|---:|---:|---:|---|
| 01 | NIH-CXR14 | `01_NIH-CXR14_katalog.csv` | 112,120 | 30805 | 46 | 14.6 | frei (NIH CC) |
| 10 | PAD-UFES-20 | `10_PAD-UFES-20_katalog.csv` | 2,298 | 1373 | 47 | 0.6 | CC BY 4.0 |
| 04 | FracAtlas | `04_FracAtlas_katalog.csv` | 4,083 | – | 19 | 0.8 | CC BY 4.0 |
| 32 | GRAZPEDWRI-DX | `32_GRAZPEDWRI-DX_katalog.csv` | 20,327 | 6091 | 15 | 5.9 | CC BY 4.0 |
| 17 | HyperKvasir | `17_HyperKvasir_katalog.csv` | 10,662 | – | 41 | 3.6 | CC BY 4.0 |
| 08 | FetalPlanes | `08_FetalPlanes_katalog.csv` | 12,400 | 1792 | 30 | 2.6 | CC BY 4.0 |
| 09 | HC18 | `09_HC18_katalog.csv` | 1,334 | 1141 | 5 | 0.3 | CC BY 4.0 |
| 18 | PTB-XL | `18_PTB-XL_katalog.csv` | 21,799 | 18869 | 31 | 6.9 | CC BY 4.0 |
| 07 | Kermany | `07_Kermany_katalog.csv` | 90,340 | 8836 | 51 | 11.3 | CC BY 4.0 |
| 16 | PBC | `16_PBC_katalog.csv` | 17,092 | – | 33 | 3.0 | CC BY 4.0 |
| 15 | NCT-CRC | `15_NCT-CRC_katalog.csv` | 107,180 | – | 27 | 9.4 | CC BY 4.0 |
| 11 | SCIN | `11_SCIN_katalog.csv` | 10,407 | 5033 | 50 | 4.0 | SCIN Data Use License |
| 12 | ISIC | `12_ISIC_katalog.csv` (98,617 Z., 29.7 MB) + `12_ISIC_TBP-Kacheln_katalog.csv.gz` (234,467 Z., 5.1 MB gzip) | 333,084 | 8127 | 50 | 34.8 | CC-BY 280,267 / CC-0 52,817 |
| 20 | CirCor | `20_CirCor_katalog.csv` | 3,163 | 942 | 5 | 0.8 | ODC-BY 1.0 |
| 19 | MIT-BIH | `19_MIT-BIH_katalog.csv` | 48 | 48 | 21 | 0.0 | ODC-BY 1.0 |
| 21 | CHB-MIT | `21_CHB-MIT_katalog.csv` | 676 | 24 | 3 | 0.1 | ODC-BY 1.0 |
| 03 | TotalSegmentator | `03_TotalSegmentator_katalog.csv` | 1,939 | 1939 | 2 | 0.5 | CC BY 4.0 |
| 06 | MSD | `06_MSD_katalog.csv` | 2,628 | 2628 | 19 | 0.6 | CC BY-SA 4.0 |

## Häufigste Diagnosen (diagnose_de)
- **NIH-CXR14**: ohne Befund (laut Label) (60,361); Infiltrat (19,894); Pleuraerguss (13,317); Atelektase (11,559); Rundherd (≤ 3 cm) (6,331); Raumforderung (> 3 cm) (5,782)
- **PAD-UFES-20**: Basalzellkarzinom (845); Aktinische Keratose (730); Melanozytärer Nävus (244); Seborrhoische Keratose (235); Plattenepithelkarzinom (inkl. Morbus Bowen) (192); Malignes Melanom (52)
- **FracAtlas**: keine Fraktur (laut Label) (3,364); Fraktur (1 Frakturbereich annotiert) (548); Fraktur (2 Frakturbereiche annotiert) (146); Fraktur (3 Frakturbereiche annotiert) (17); Fraktur (4 Frakturbereiche annotiert) (7); Fraktur (5 Frakturbereiche annotiert) (1)
- **GRAZPEDWRI-DX**: keine Fraktur klassifiziert (laut Datensatz) (6,169); komplette metaphysäre Fraktur – Radius, distaler Unterarm (5,178); inkomplette metaphysäre Fraktur (Wulst-/Grünholzfraktur) – Radius, distaler Unterarm (3,637); Ausrissfraktur des Processus styloideus ulnae (3,224); inkomplette metaphysäre Fraktur (Wulst-/Grünholzfraktur) – Ulna, distaler Unterarm (2,338); komplette metaphysäre Fraktur – Radius und Ulna, distaler Unterarm (1,669)
- **HyperKvasir**: gute Darmvorbereitung (BBPS 2–3) (1,148); Kolonpolyp (1,028); Zäkum (Landmarke) (1,009); angefärbter, unterspritzter Polyp (1,002); Pylorus (Landmarke) (999); angefärbte Resektionsränder nach Polypektomie (989)
- **FetalPlanes**: Sonstige Ebene (4,213); Fetaler Thorax (Standardebene) (1,718); Fetales Gehirn – transthalamische Ebene (1,638); Mütterliche Zervix (1,626); Fetaler Femur (Standardebene) (1,040); Fetales Gehirn – transzerebelläre Ebene (714)
- **HC18**: Fetaler Kopf – Messebene Kopfumfang (1,334)
- **PTB-XL**: Sinusrhythmus (16,748); Normal-EKG (9,514); abnormer QRS-Komplex (3,327); inferiorer Myokardinfarkt (2,676); anteroseptaler Myokardinfarkt (2,357); unspezifische T-Veränderungen (2,248)
- **Kermany**: Choroidale Neovaskularisation (feuchte AMD) (37,455); Normalbefund (Makula) (26,565); Diabetisches Makulaödem (11,598); Drusen (frühe AMD) (8,866); bakterielle Pneumonie (2,780); Normalbefund (Thorax) (1,583)
- **PBC**: Eosinophiler Granulozyt (3,117); Thrombozyt (2,348); Neutrophiler Granulozyt (segmentkernig) (1,646); Neutrophiler Granulozyt (stabkernig) (1,633); Erythroblast (1,551); Monozyt (1,420)
- **NCT-CRC**: Adenokarzinom-Epithel (15,550); glatte Muskulatur (14,128); Lymphozyten (12,191); Debris/Nekrose (11,851); Fettgewebe (11,745); Hintergrund (11,413)
- **SCIN**: ohne dermatologisches Label (3,889); Ekzem (802); allergische Kontaktdermatitis (490); Urtikaria (368); Insektenstich (314); Follikulitis (217)
- **ISIC**: benigne o. n. A. (270,345); melanozytärer Nävus (28,212); ohne Diagnose (17,556); Basalzellkarzinom (3,054); sonstige benigne Läsion o. n. A. (2,482); seborrhoische Keratose (2,124); aktinische Keratose (1,353); Melanoma in situ (1,283); Melanom o. n. A. (1,225); invasives Melanom (1,030)
- **CirCor**: kein Herzgeräusch (2,391); Herzgeräusch unklar (laut Label) (156); Herzgeräusch an anderer Stelle (hier laut Label nicht hörbar) (117); Herzgeräusch hörbar: systolisch holosystolisch bandförmig III/VI hochfrequent rau (48); Herzgeräusch hörbar: systolisch holosystolisch bandförmig I/VI tieffrequent blasend (32); Herzgeräusch hörbar: systolisch frühsystolisch Decrescendo I/VI tieffrequent blasend (27)
- **MIT-BIH**: Sinusrhythmus (42); ventrikulärer Bigeminus (10); ventrikulärer Trigeminus (9); Vorhofflimmern (8); ventrikuläre Tachykardie (5); Schrittmacherrhythmus (4)
- **CHB-MIT**: kein Anfall (535); mit Anfall (141)
- **TotalSegmentator**: keine Angabe zur Pathologie (735); ohne Pathologie (no_location) (404); unklarer Befund (154); vaskuläre Pathologie (thorax) (77); Tumor (thorax) (57); Tumor (abdomen) (52)
- **MSD**: Hirntumor (Gliom: Glioblastom/niedriggradiges Gliom) (750); Lebergefäße und Lebertumoren (443); Pankreas und Pankreas-Raumforderung (420); Hippocampus (Segmentierung) (390); Leber und Lebertumoren (201); Kolonkarzinom (190)

(NIH, GRAZPEDWRI-DX, PTB-XL: Mehrfach-Labels einzeln gezählt; MIT-BIH: Rhythmen je Aufnahme; CHB-MIT: EDF-Dateien mit/ohne Anfall; ISIC: Hauptdiagnose ohne Subtyp – in `diagnose_de` folgt der Subtyp nach „–“; „benigne o. n. A.“ = im Archiv nur als benigne eingestuft, ohne nähere Diagnose.)

## Alle Bilder in voller Zahl laden
Spalte `download` = Pfad innerhalb der unten genannten Archivdatei (bzw. URL); aus Platzgründen steht bei NIH nur das Archiv (Datei `images/<bild_id>`), bei NCT-CRC nur das ZIP (Pfad `<Set-Ordner>/<Klasse>/<bild_id>`, Klasse = diagnose_original) und bei Kermany-OCT nur `OCT2017.tar.gz` (Pfad `OCT2017/<Split>/<Klasse>/<bild_id>`; Spectralis-OCT der Makula). Große Archive am besten auf dem Mac (Google Drive for desktop o. ä.) laden und nur benötigte Dateien entpacken, z. B. `unzip archiv.zip 'pfad/datei.png'` bzw. `tar -xzf images_001.tar.gz images/00000001_000.png`.

| Quelle | Downloadweg | Größe | Hinweis |
|---|---|---|---|
| NIH-CXR14 | https://nihcc.app.box.com/v/ChestXray-NIHCC – images_001…012.tar.gz (Ordner images/) | ca. 42 GB | Box-Direktlinks auch in batch_download_zips.py (scratchpad raw/NIH-CXR14) |
| PAD-UFES-20 | https://data.mendeley.com/public-api/zip/zr7vgbcyr2/download/1 – darin images/imgs_part_1…3.zip | 3 × ca. 1,2 GB | „#“ trennt inneres ZIP und Datei |
| FracAtlas | https://doi.org/10.6084/m9.figshare.22363012 (ZIP: ndownloader.figshare.com/files/65518038) | s. Figshare |  |
| GRAZPEDWRI-DX | https://doi.org/10.6084/m9.figshare.14825193 – images_part1…4.zip | s. Figshare |  |
| HyperKvasir | https://osf.io/mh9sj/ – hyper-kvasir-labeled-images.zip | s. OSF | zusätzlich ca. 99 000 unbeschriftete Bilder, Videos und 1 000 Polyp-Segmentierungen (nicht katalogisiert) |
| FetalPlanes | https://zenodo.org/records/3904280 – FETAL_PLANES_ZENODO.zip | s. Zenodo |  |
| HC18 | https://zenodo.org/records/1327317 – training_set.zip, test_set.zip | s. Zenodo | Trainingsteil mit Ellipsen-Annotation |
| PTB-XL | https://physionet.org/content/ptb-xl/1.0.3/ (S3: physionet-open/ptb-xl/1.0.3/) – WFDB-Signale, als EKG gerendert | ca. 3 GB entpackt | Bild = gerendertes 12-Kanal-EKG (wie im Archiv) |
| Kermany | https://data.mendeley.com/datasets/rscbjbr9sj/2 – ChestXRay2017.zip, OCT2017.tar.gz | 1,2 GB + 5,8 GB |  |
| PBC | https://data.mendeley.com/datasets/snkd93bnjr/1 – PBC_dataset_normal_DIB.zip | s. Mendeley |  |
| NCT-CRC | https://zenodo.org/records/1214456 – NCT-CRC-HE-100K.zip, CRC-VAL-HE-7K.zip | 11,7 GB + ca. 0,8 GB |  |
| SCIN | öffentlicher GCS-Bucket gs://dx-scin-public-data/dataset/images/ (URL in Spalte download) | ca. 10 400 PNG | z. B. gsutil -m cp -r gs://dx-scin-public-data/dataset . |
| ISIC | Bildseite https://api.isic-archive.com/images/<bild_id>/ (Spalte download); Bilddatei laut https://api.isic-archive.com/api/v2/images/<bild_id>/ → files.full.url (Stand 12/2026 meist https://isic-archive.s3.us-east-1.amazonaws.com/images/<bild_id>.jpg, vereinzelt .png/.tif) | zusammen ca. 106 GB (dermatoskopisch 85 GB, 85 RCM-Mosaike 17 GB, TBP-Kacheln 1,7 GB) | Massendownload mit dem offiziellen isic-cli, Suche `copyright_license:CC-0 OR copyright_license:CC-BY` |
| CirCor | https://physionet.org/content/circor-heart-sound/1.0.3/ – training_data/*.wav (+ .hea/.tsv) | ca. 0,5 GB | Bild = gerendertes Phonokardiogramm |
| MIT-BIH | https://physionet.org/content/mitdb/1.0.0/ | ca. 0,1 GB | Bild = gerenderter EKG-Ausschnitt |
| CHB-MIT | https://physionet.org/content/chbmit/1.0.0/ | ca. 43 GB | Bild = gerenderter EEG-Ausschnitt |
| TotalSegmentator | https://zenodo.org/records/22688904 – Totalsegmentator_dataset_v300.zip | s. Zenodo | je Fall ct.nii.gz + Segmentierungen |
| MSD | https://msd-for-monai.s3-us-west-2.amazonaws.com/<Task>.tar (http://medicaldecathlon.com/) | zusammen ca. 50 GB | CC BY-SA 4.0 = Weitergabe unter gleicher Lizenz |

## Lizenzhinweise
- CC BY 4.0 / ODC-BY 1.0: kommerzielle Nutzung erlaubt, **Namensnennung** (Datensatz + Zitation) auf jeder Fallseite.
- NIH ChestX-ray14: keine Nutzungsbeschränkung laut NIH Clinical Center (FAQ); Zitation erbeten.
- MSD: **CC BY-SA 4.0** – abgeleitete Bilder unter gleicher Lizenz weitergeben.
- SCIN: SCIN Data Use License – kommerziell erlaubt, Namensnennung; umfasst **keine** Persönlichkeits-/Bildrechte,
  Re-Identifikation verboten → Gesichtsanteile verpixeln.
- ISIC: Lizenz **je Bild** (Spalte `lizenz` wörtlich aus dem API-Feld `copyright_license`: `CC-0` = CC0 1.0,
  `CC-BY` = CC BY 4.0). Katalogisiert sind nur diese beiden; Bilder mit `CC-BY-NC` sind ausgeschlossen. Namensnennung:
  `attribution` (in `merkmale` als „Beitrag: …“, lange Angaben gekürzt – Volltext unten) + „ISIC Archive“ + Bild-ID;
  vor Übernahme Lizenz und attribution über die API erneut abrufen.
- Labels stammen aus den Datensätzen (teils automatisch/NLP, z. B. NIH) – vor Lehreinsatz ärztlich prüfen.

## ISIC – Lesehilfe
- Zwei Dateien (wegen der Dateigröße geteilt, gleiches Format, Archiv-Abgleich `im_archiv` in beiden):
  - `12_ISIC_katalog.csv`: 98,617 Bilder, 29.7 MB – dermatoskopische, klinische (Nahaufnahme/Übersicht) und RCM-Bilder; häufigste Diagnosen: benigne o. n. A. (53,609); melanozytärer Nävus (27,969); Basalzellkarzinom (2,925).
  - `12_ISIC_TBP-Kacheln_katalog.csv.gz`: 234,467 Bilder, 5.1 MB (gzip, entpackt 54.6 MB) – nur Kacheln aus der 3D-Ganzkörperfotografie (TBP-Kacheln und TBP-Übersichtskacheln), je Bild nur ca. 100–150 px – für Lehrfälle meist zu klein; häufigste Diagnosen: benigne o. n. A. (216,736); ohne Diagnose (16,990); melanozytärer Nävus (243).
  Die `.gz`-Datei vor dem Öffnen entpacken (Mac: Doppelklick im Finder oder `gunzip -k <datei>.csv.gz`; Windows: 7-Zip), dann die `.csv` in Excel öffnen.
- Bildtyp: dermatoskopisch (mit Kontakt/Polarisation, falls angegeben), klinisch (Nahaufnahme/Übersicht),
  **TBP-Kachel** = Ausschnitt aus einer 3D-Ganzkörperfotografie (Total Body Photography, ca. 100–150 px, Weißlicht oder
  kreuzpolarisiert; Übersichtskachel = größerer Ausschnitt), RCM = konfokale Reflexionsmikroskopie.
- Alter = `age_approx` (auf 5 Jahre gerundet). „Aufnahmetag“ = `acquisition_day` (Bezugspunkt im Archiv nicht
  angegeben, teils fünfstellig) – nur als Abstand zwischen Bildern derselben Person/Läsion verwenden (Verlaufsserien).
  „Ø“ = größter klinischer Durchmesser, „Breslow“ = Tumordicke, „Sicherung“ = `diagnosis_confirm_type`.
- „vermutlich Dublette zu PAD-UFES-20“: Bilder der Universidade Federal do Espírito Santo (2 298 – genau so viele wie
  Katalog 10, PAD-UFES-20; nicht bildweise abgeglichen) – nur aus einer der beiden Quellen verwenden.
- Kurzformen in „Beitrag: …“ (für die Namensnennung den Volltext verwenden):
  - MSKCC = „Memorial Sloan Kettering Cancer Center“
  - UQ Frazer = „Frazer Institute, The University of Queensland, Dermatology Research Centre“
  - UQ Diamantina = „The University of Queensland Diamantina Institute, The University of Queensland, Dermatology Research Centre“
  - Clínic Barcelona + UQ Frazer = „Department of Dermatology, Hospital Clínic de Barcelona and Frazer Institute, The University of Queensland, Dermatology Research Centre“
  - Univ. Athen/Syggros = „Department of Dermatology, University of Athens, Andreas Syggros Hospital of Skin and Venereal Diseases, Alexander Stratigos, Konstantinos Liopyris“
  - MEL-SELF = „MEL-SELF Trial, https://www.sydney.edu.au/medicine-health/our-research/research-centres/melself-project.html“
  - UFES = „Federal University of Espírito Santo (UFES)“

## Weitere Quellen ohne Einzelbild-Katalog (Übersicht)
| Quelle | Umfang (ca.) | Zugang | Lizenz |
|---|---|---|---|
| TCIA | > 200 Sammlungen, viele TB | NBIA Data Retriever / TCIA-REST-API je Sammlung | je Sammlung (CC BY 4.0, CC BY-NC, eingeschränkt) – einzeln prüfen |
| OpenNeuro | > 1 000 Datensätze (BIDS, MRT/EEG) | openneuro CLI oder `s3://openneuro.org/<ds>` | überwiegend CC0 |
| CAMELYON16/17 | 399 + 1 000 Ganzschnitte (WSI), mehrere 100 GB | AWS Open Data `s3://camelyon-dataset` | CC0 |
| Visible Human | Mann/Frau: Kryoschnitte, CT, MRT (mehrere 10 GB) | NLM-Server (https://www.nlm.nih.gov/research/visible/) | NLM-Nutzungsbedingungen |
| Wikimedia Commons | Millionen Dateien, Kategorien „Medical images“ u. a. | Kategorie-/Such-API | je Datei (CC0/CC BY/CC BY-SA …) |
| PMC Open Access | Millionen Abbildungen | OA-Web-Service/FTP, nur „commercial use“-Teilmenge (CC0/CC BY) | je Artikel |
| CDC PHIL | > 20 000 Bilder | https://phil.cdc.gov (Suche je Thema) | meist gemeinfrei, einzeln prüfen |
| Servier Medical Art | > 3 000 Illustrationen | https://smart.servier.com | CC BY 4.0 |
| OpenStax Anatomy & Physiology 2e | ca. 1 300 Abbildungen | GitHub-Repository des Buchs (media/) | CC BY 4.0 (Einzelabbildungen prüfen) |
| NIH BioArt | > 2 000 Illustrationen | https://bioart.niaid.nih.gov | gemeinfrei (Namensnennung erbeten) |
| PhysioNet (weitere) | > 300 Datensätze | https://physionet.org | je Datensatz (ODC-BY, CC BY, eingeschränkt) |
