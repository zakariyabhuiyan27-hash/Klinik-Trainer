"""FracAtlas (B02), TotalSegmentator (B03), FETAL_PLANES_DB (B06), HC18 (B07)."""
import kat, pandas as pd, os
D = kat.DL; K = os.path.join(kat.KAT, 'Bilder')
# ---------- B02 FracAtlas ----------
u = 'https://ndownloader.figshare.com/files/65518038'
names = [n[0] for n in kat.remote_zip_names(u, 338436460) if n[0].lower().endswith('.jpg')]
where = {n.split('/')[-1]: n for n in names if '/images/' in n.lower()}
d = pd.read_csv(f'{D}/fracatlas/dataset.csv')
reg = {'hand': 'Hand', 'leg': 'Bein', 'hip': 'Hüfte', 'shoulder': 'Schulter', 'mixed': 'gemischt (mehrere Regionen)'}
view = {'frontal': 'frontal (von vorn)', 'lateral': 'seitlich', 'oblique': 'schräg'}
B = pd.DataFrame({
 'Bild-Datei (image_id)': d['image_id'],
 'Fraktur (fractured)': d['fractured'].map({1: 'ja', 0: 'nein'}),
 'Anzahl Frakturen (fracture_count)': d['fracture_count'],
 'Körperregion (hand/leg/hip/shoulder/mixed)': d.apply(lambda r: '; '.join(v for k, v in reg.items() if r[k] == 1), axis=1),
 'Ansicht (frontal/lateral/oblique)': d.apply(lambda r: '; '.join(v for k, v in view.items() if r[k] == 1), axis=1),
 'Metall/Implantat sichtbar (hardware)': d['hardware'].map({1: 'ja', 0: 'nein'}),
 'Mehrere Aufnahmen im Bild (multiscan)': d['multiscan'].map({1: 'ja', 0: 'nein'}),
 'Pfad im Datensatz': ['FracAtlas.zip → ' + where.get(f, '?') for f in d['image_id']],
 'Frakturmarkierung (bei Frakturen)': ['FracAtlas.zip → FracAtlas/Annotations/ (COCO JSON, PASCAL VOC, YOLO) zu ' + f if x == 1 else None for f, x in zip(d['image_id'], d['fractured'])],
})
info = [('Katalog-ID', 'B02'), ('Datenbank', 'FracAtlas: A Dataset for Fracture Classification, Localization and Segmentation of Musculoskeletal Radiographs'),
 ('Was ist das?', 'Röntgenbilder von Hand, Schulter, Hüfte und Bein aus drei Kliniken in Bangladesch; Frakturen sind mit Rahmen und Umriss markiert.'),
 ('Umfang laut Quelle', f'{len(d):,} Röntgenbilder, davon {int(d.fractured.sum()):,} mit Fraktur'.replace(',', '.')),
 ('Lizenz', 'CC BY 4.0 laut Datensatz-Artikel (Abedeen et al., Scientific Data 2023). Hinweis: Die figshare-Seite zeigt in der Programmierschnittstelle kein Lizenzfeld an (Stand der Abfrage) – vor Veröffentlichung auf der Seite kurz gegenprüfen.'),
 ('Zitieren', 'Abedeen I, Rahman MA, Prottyasha FZ, et al. FracAtlas: A Dataset for Fracture Classification, Localization and Segmentation of Musculoskeletal Radiographs. Scientific Data 10, 521 (2023). https://doi.org/10.6084/m9.figshare.22363012'),
 ('Startseite / Download', 'https://figshare.com/articles/dataset/The_dataset/22363012'),
 ('So finde ich ein Bild', 'Spalte „Fraktur“ = ja und „Körperregion“ filtern. Datei FracAtlas.zip (338 MB) herunterladen, Bild unter dem Pfad öffnen.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'FracAtlas/dataset.csv aus FracAtlas.zip (figshare Version 7), Spalten 1:1 übernommen, 0/1 als nein/ja geschrieben')]
kat.write_book(f'{K}/B02_FracAtlas.xlsx', info, [dict(name='Bilder', df=B, widths={'Pfad im Datensatz': 55, 'Frakturmarkierung (bei Frakturen)': 60})])
kat.register('B02', [('fractured = 1 (Fraktur)', int(d.fractured.sum()), 'Fraktur (fractured)', 'Fraktur (Knochenbruch)')] +
  [(f'{k} (Fraktur)', int(((d[k] == 1) & (d.fractured == 1)).sum()), 'Körperregion + Fraktur', f'Fraktur {v}') for k, v in reg.items()] +
  [('hardware', int(d.hardware.sum()), 'Metall/Implantat sichtbar (hardware)', 'Osteosynthese-Material/Implantat im Röntgen')])
# ---------- B03 TotalSegmentator ----------
t = pd.read_csv(f'{D}/totalseg/meta.csv', sep=';', encoding='utf-8-sig').sort_values('image_id')
B = pd.DataFrame({'Fall-ID (image_id)': t['image_id'], 'Alter': t['age'], 'Geschlecht (m/f)': t['gender'],
 'Untersuchungsart (study_type)': t['study_type'], 'Krankhafter Befund (pathology)': t['pathology'],
 'Ort des Befunds (pathology_location)': t['pathology_location'], 'Klinik (institute)': t['institute'],
 'Hersteller': t['manufacturer'], 'Gerät': t['scanner_model'], 'Röhrenspannung kVp': t['kvp'], 'Datensatz-Teil (split)': t['split'],
 'Pfad im Datensatz': ['Totalsegmentator_dataset_v201.zip → %s/ct.nii.gz (+ Ordner segmentations/ mit 117 Strukturen)' % i for i in t['image_id']]})
info = [('Katalog-ID', 'B03'), ('Datenbank', 'TotalSegmentator: Dataset with segmentations of 117 important anatomical structures in 1228 CT images (Version 2.0.1)'),
 ('Was ist das?', 'CT-Untersuchungen aus dem Klinikalltag (Universitätsspital Basel) mit 117 beschrifteten Strukturen (Organe, Knochen, Muskeln, Gefäße). Format NIfTI (.nii.gz, 3D-Volumen, z. B. mit 3D Slicer oder ITK-SNAP öffnen).'),
 ('Umfang laut Quelle', f'{len(t):,} CT-Untersuchungen'.replace(',', '.')), ('Lizenz', 'CC BY 4.0 → nutzbar: Ja'),
 ('Zitieren', 'Wasserthal J, Breit HC, Meyer MT, et al. TotalSegmentator: Robust Segmentation of 104 Anatomic Structures in CT Images. Radiology: Artificial Intelligence 2023. Datensatz: https://doi.org/10.5281/zenodo.10047292'),
 ('Startseite / Download', 'https://zenodo.org/records/10047292'),
 ('So finde ich ein Bild', 'Spalten „Untersuchungsart“ und „Krankhafter Befund“ filtern. Achtung: ZIP ist 23,6 GB groß.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'meta.csv aus Totalsegmentator_dataset_v201.zip, Spalten 1:1 übernommen')]
kat.write_book(f'{K}/B03_TotalSegmentator-CT.xlsx', info, [dict(name='CT-Fälle', df=B, widths={'Pfad im Datensatz': 80, 'Untersuchungsart (study_type)': 30})])
kat.register('B03', [(k, int(v), 'Krankhafter Befund (pathology)', None) for k, v in t['pathology'].value_counts().items()] +
  [(k, int(v), 'Untersuchungsart (study_type)', None) for k, v in t['study_type'].value_counts().items()])
# ---------- B06 FETAL_PLANES_DB ----------
f = pd.read_csv(f'{D}/fetal/FETAL_PLANES_DB_data.csv', sep=';'); f.columns = [c.strip() for c in f.columns]
f = f.apply(lambda c: c.str.strip() if c.dtype == object or str(c.dtype).startswith('str') else c)
pde = {'Fetal abdomen': 'Bauch des Fetus', 'Fetal brain': 'Gehirn des Fetus', 'Fetal femur': 'Oberschenkelknochen des Fetus', 'Fetal thorax': 'Brustkorb des Fetus',
       'Maternal cervix': 'Gebärmutterhals der Mutter', 'Other': 'andere Ebene'}
bde = {'Trans-thalamic': 'transthalamische Ebene', 'Trans-cerebellum': 'transzerebelläre Ebene (Kleinhirn)', 'Trans-ventricular': 'transventrikuläre Ebene', 'Not A Brain': '–', 'Other': 'andere Hirnebene'}
B = pd.DataFrame({'Bild-Datei': f['Image_name'] + '.png', 'Patientin Nr.': f['Patient_num'], 'Ebene (Plane)': f['Plane'], 'Ebene deutsch': f['Plane'].map(pde),
 'Hirnebene (Brain_plane)': f['Brain_plane'], 'Hirnebene deutsch': f['Brain_plane'].map(bde), 'Untersucher (Operator)': f['Operator'], 'Ultraschallgerät': f['US_Machine'],
 'Pfad im Datensatz': 'FETAL_PLANES_ZENODO.zip → Images/' + f['Image_name'] + '.png'})
info = [('Katalog-ID', 'B06'), ('Datenbank', 'FETAL_PLANES_DB: Common maternal-fetal ultrasound images'),
 ('Was ist das? (Text der Quelle)', 'A large dataset of routinely acquired maternal-fetal screening ultrasound images collected from two different hospitals by several operators and ultrasound machines. All images were manually labeled by an expert maternal fetal clinician. 6 classes: Abdomen, Brain, Femur, Thorax, maternal cervix, other; brain images further split into Trans-thalamic, Trans-cerebellum, Trans-ventricular.'),
 ('Umfang laut Quelle', f'{len(f):,} Ultraschallbilder von {f.Patient_num.nunique():,} Patientinnen'.replace(',', '.')), ('Lizenz', 'CC BY 4.0 → nutzbar: Ja'),
 ('Zitieren', 'Burgos-Artizzu XP, Coronado-Gutiérrez D, Valenzuela-Alcaraz B, et al. Evaluation of deep convolutional neural networks for automatic classification of common maternal fetal ultrasound planes. Sci Rep 10, 10200 (2020). Datensatz: https://doi.org/10.5281/zenodo.3904280'),
 ('Startseite / Download', 'https://zenodo.org/records/3904280'), ('So finde ich ein Bild', 'Spalte „Ebene deutsch“ filtern; ZIP (2,1 GB) laden, Bild unter dem Pfad öffnen.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'FETAL_PLANES_DB_data.csv aus FETAL_PLANES_ZENODO.zip')]
kat.write_book(f'{K}/B06_FETAL-PLANES-DB-Ultraschall.xlsx', info, [dict(name='Bilder', df=B, widths={'Bild-Datei': 34, 'Pfad im Datensatz': 60})])
kat.register('B06', [(k, int(v), 'Ebene (Plane)', pde.get(k)) for k, v in f['Plane'].value_counts().items()] +
  [(k, int(v), 'Hirnebene (Brain_plane)', bde.get(k)) for k, v in f['Brain_plane'].value_counts().items() if k != 'Not A Brain'])
# ---------- B07 HC18 ----------
tr = pd.read_csv(kat.dl('https://zenodo.org/api/records/1327317/files/training_set_pixel_size_and_HC.csv/content', f'{D}/hc18/train.csv'))
te = pd.read_csv(kat.dl('https://zenodo.org/api/records/1327317/files/test_set_pixel_size.csv/content', f'{D}/hc18/test.csv'))
B = pd.concat([pd.DataFrame({'Bild-Datei': tr.iloc[:, 0], 'Pixelgröße (mm)': tr.iloc[:, 1], 'Kopfumfang laut Quelle (mm)': tr.iloc[:, 2],
   'Umriss eingezeichnet': 'ja (Datei …_Annotation.png)', 'Pfad im Datensatz': 'training_set.zip → training_set/' + tr.iloc[:, 0]}),
  pd.DataFrame({'Bild-Datei': te.iloc[:, 0], 'Pixelgröße (mm)': te.iloc[:, 1], 'Kopfumfang laut Quelle (mm)': None,
   'Umriss eingezeichnet': 'nein (Testteil)', 'Pfad im Datensatz': 'test_set.zip → test_set/' + te.iloc[:, 0]})])
info = [('Katalog-ID', 'B07'), ('Datenbank', 'HC18 – Automated measurement of fetal head circumference using 2D ultrasound images'),
 ('Was ist das?', 'Ultraschallbilder des kindlichen Kopfes in der Standardebene zur Kopfumfang-Messung (Schwangerschaft), mit eingezeichneter Kopf-Ellipse und gemessenem Kopfumfang.'),
 ('Umfang laut Quelle', f'{len(tr)} Trainingsbilder (mit Umriss und Kopfumfang) + {len(te)} Testbilder'), ('Lizenz', 'CC BY 4.0 → nutzbar: Ja'),
 ('Zitieren', 'van den Heuvel TLA, de Bruijn D, de Korte CL, van Ginneken B. Automated measurement of fetal head circumference using 2D ultrasound images. PLOS ONE 2018. Datensatz: https://doi.org/10.5281/zenodo.1327317'),
 ('Startseite / Download', 'https://zenodo.org/records/1327317'), ('Stand der Abfrage', kat.STAND),
 ('Quelle der Metadaten', 'training_set_pixel_size_and_HC.csv und test_set_pixel_size.csv (Zenodo)')]
kat.write_book(f'{K}/B07_HC18-Kopfumfang-Ultraschall.xlsx', info, [dict(name='Bilder', df=B, widths={'Pfad im Datensatz': 45})])
kat.register('B07', [('fetal head circumference (Kopfumfang)', len(B), 'alle', 'Kopfumfang des Fetus (Ultraschall-Biometrie)')])
