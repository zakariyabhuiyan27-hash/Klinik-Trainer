"""GRAZPEDWRI-DX (figshare 14825193): Handgelenk-Röntgen von Kindern/Jugendlichen nach Trauma, mit AO-Klassifikation. Lizenz UNKLAR."""
import kat, pandas as pd, os
D = os.path.join(kat.DL, 'grazped'); d = pd.read_csv(f'{D}/dataset.csv')
parts = {}
for p, fid, size in [(1, 34268828, 4046496654), (2, 34268849, 4122307169), (3, 34268864, 3851047067), (4, 34268891, 4207646096)]:
    for n in kat.remote_zip_names(f'https://ndownloader.figshare.com/files/{fid}', size):
        if n[0].lower().endswith('.png'): parts[n[0].split('/')[-1][:-4]] = f'images_part{p}.zip → {n[0]}'
yn = lambda s: s.map({1.0: 'ja', 0.0: 'nein'})
B = pd.DataFrame({'Bild-Datei': d['filestem'] + '.png', 'Patient-ID': d['patient_id'], 'Untersuchung Nr.': d['study_number'], 'Alter (Jahre)': d['age'], 'Geschlecht (M/F)': d['gender'],
 'Seite (L/R)': d['laterality'], 'Projektion (1 = a.-p., 2 = seitlich, 3 = schräg)': d['projection'], 'Erstuntersuchung': yn(d['initial_exam']),
 'AO-Klassifikation (Frakturtyp)': d['ao_classification'], 'Fraktur sichtbar': yn(d['fracture_visible']), 'Gips (cast)': yn(d['cast']), 'Metall (Osteosynthese)': yn(d['metal']),
 'Osteopenie (verminderte Knochendichte)': yn(d['osteopenia']), 'Diagnose unsicher': yn(d['diagnosis_uncertain']), 'Gerätehersteller': d['device_manufacturer'],
 'Pfad im Datensatz': d['filestem'].map(parts)})
info = [('Katalog-ID', 'B32'), ('Datenbank', 'GRAZPEDWRI-DX – pädiatrische Handgelenk-Röntgenbilder (Universitätsklinik für Kinder- und Jugendchirurgie Graz)'),
 ('Was ist das?', 'Röntgenbilder des Handgelenks von Kindern und Jugendlichen nach Unfällen (2008–2018), mit Frakturtyp nach AO-Klassifikation, Gips, Metall und weiteren Merkmalen; Markierungen im YOLO-Format im Ordner folder_structure.zip.'),
 ('Umfang laut Quelle', f'{len(B):,} Bilder von {d.patient_id.nunique():,} Patienten'.replace(',', '.')),
 ('Lizenz', 'UNKLAR: Die figshare-Seite zeigt in der Programmierschnittstelle keine Lizenz. Vor jeder Nutzung im Datensatz-Artikel (Nagy E, et al. Scientific Data 9, 222 (2022)) nachlesen oder beim Autorenteam anfragen. Bis dahin: Für Klinik Trainer nutzbar = Unklar.'),
 ('Zitieren', 'Nagy E, Janisch M, Hržić F, Sorantin E, Tschauner S. A pediatric wrist trauma X-ray dataset (GRAZPEDWRI-DX) for machine learning. Scientific Data 9, 222 (2022). https://doi.org/10.6084/m9.figshare.14825193'),
 ('Startseite', 'https://figshare.com/articles/dataset/GRAZPEDWRI-DX/14825193'), ('Stand der Abfrage', kat.STAND),
 ('Quelle der Metadaten', 'dataset.csv (figshare) und Inhaltsverzeichnisse von images_part1–4.zip')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B32_GRAZPEDWRI-DX-Handgelenk-Kinder-LIZENZ-UNKLAR.xlsx'), info, [dict(name='Bilder', df=B, widths={'Bild-Datei': 38, 'Pfad im Datensatz': 70})])
kat.register('B32', [('fracture_visible = 1 (Fraktur sichtbar)', int((d.fracture_visible == 1).sum()), 'Fraktur sichtbar', 'kindliche Handgelenksfraktur (Lizenz unklar)')])
print('ohne Pfad:', B['Pfad im Datensatz'].isna().sum())
