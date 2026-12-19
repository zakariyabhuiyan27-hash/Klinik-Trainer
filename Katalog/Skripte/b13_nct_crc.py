"""NCT-CRC-HE-100K und CRC-VAL-HE-7K (Kather et al., Zenodo 1214456, CC BY 4.0): HE-Bildausschnitte Darmkrebs/gesund."""
import kat, pandas as pd, os
CL = {'ADI': ('adipose tissue', 'Fettgewebe'), 'BACK': ('background', 'Hintergrund (kein Gewebe)'), 'DEB': ('debris', 'Zelltrümmer/Nekrose'),
      'LYM': ('lymphocytes', 'Lymphozyten (Abwehrzellen)'), 'MUC': ('mucus', 'Schleim'), 'MUS': ('smooth muscle', 'glatte Muskulatur'),
      'NORM': ('normal colon mucosa', 'normale Dickdarmschleimhaut'), 'STR': ('cancer-associated stroma', 'tumorassoziiertes Bindegewebe (Stroma)'),
      'TUM': ('colorectal adenocarcinoma epithelium', 'Darmkrebs-Epithel (kolorektales Adenokarzinom)')}
rows = []
for z, size in [('NCT-CRC-HE-100K.zip', 11690284003), ('CRC-VAL-HE-7K.zip', 800276929)]:
    u = f'https://zenodo.org/api/records/1214456/files/{z}/content'
    for n in kat.remote_zip_names(u, size):
        if not n[0].lower().endswith('.tif'): continue
        c = n[0].split('/')[-2]
        rows.append({'Bild-Datei': n[0].split('/')[-1], 'Klasse (Kürzel)': c, 'Klasse laut Quelle': CL.get(c, ('?',))[0], 'Klasse deutsch': CL.get(c, (None, None))[1],
                     'Datensatz': z[:-4], 'Pfad im Datensatz': f'{z} → {n[0]}'})
B = pd.DataFrame(rows).sort_values(['Datensatz', 'Bild-Datei'], ascending=[False, True])
info = [('Katalog-ID', 'B13'), ('Datenbank', '100,000 histological images of human colorectal cancer and healthy tissue (NCT-CRC-HE-100K) + Validierungsset CRC-VAL-HE-7K'),
 ('Was ist das?', 'Kleine Bildausschnitte (224 × 224 Pixel, 0,5 µm pro Pixel) aus HE-gefärbten Gewebeschnitten (Hämatoxylin-Eosin) von Darmkrebs und gesundem Darmgewebe, 9 Gewebeklassen, farbnormalisiert (Macenko). NCT-CRC-HE-100K-NONORM enthält dieselben Bilder ohne Farbnormalisierung.'),
 ('Umfang laut Quelle', '100.000 Ausschnitte von 86 Schnitten (NCT Biobank und UMM Pathologie) + 7.180 Ausschnitte von 50 Patienten (CRC-VAL-HE-7K)'),
 ('Lizenz', 'CC BY 4.0 → nutzbar: Ja'),
 ('Zitieren', 'Kather JN, Halama N, Marx A. 100,000 histological images of human colorectal cancer and healthy tissue. Zenodo 2018. https://doi.org/10.5281/zenodo.1214456'),
 ('Startseite / Download', 'https://zenodo.org/records/1214456'),
 ('So finde ich ein Bild', 'Spalte „Klasse deutsch“ filtern, ZIP laden (11,7 GB bzw. 0,8 GB), Datei unter dem Pfad öffnen. Hinweis: kleine Ausschnitte, für Großansichten eher ungeeignet.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'Inhaltsverzeichnis der ZIP-Dateien auf Zenodo (Ordnername = Klasse)')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B13_NCT-CRC-HE-Darmkrebs-Histologie.xlsx'), info,
  [dict(name='Bilder', df=B, widths={'Bild-Datei': 24, 'Klasse laut Quelle': 32, 'Klasse deutsch': 40, 'Pfad im Datensatz': 60})])
kat.register('B13', [(f'{c} – {CL[c][0]}', int(v), 'Klasse (Kürzel)', CL[c][1]) for c, v in B['Klasse (Kürzel)'].value_counts().items() if c in CL])
