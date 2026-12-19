"""NIH ChestX-ray14 (NIH Clinical Center): 112.120 Röntgen-Thorax-Bilder mit 14 Befund-Labels."""
import kat, de, pandas as pd, os
D = os.path.join(kat.DL, 'nih')
d = pd.read_csv(f'{D}/Data_Entry_2017_v2020.csv')
bb = pd.read_csv(f'{D}/BBox_List_2017.csv')
bb.columns = ['img', 'lab', 'x', 'y', 'w', 'h'] + list(bb.columns[6:])
bbs = bb.groupby('img').apply(lambda g: '; '.join(f"{r.lab} [x={r.x:.0f}, y={r.y:.0f}, b={r.w:.0f}, h={r.h:.0f}]" for r in g.itertuples()))
ids = {'001': 219764235225, '002': 219767703471, '003': 219770039352, '004': 221185642661, '005': 219776556743, '006': 219777758783,
       '007': 220610700915, '008': 219776273384, '009': 219782291318, '010': 219781375034, '011': 219777519815, '012': 219778785923}
s = sorted(d['Image Index']); arch = {}; a = 0
for k, n in zip(sorted(ids), [4999] + [10000] * 10 + [7121]):
    for f in s[a:a + n]: arch[f] = k
    a += n
d = d.sort_values('Image Index')
lab = d['Finding Labels'].str.replace('|', '; ', regex=False)
B = pd.DataFrame({
 'Bild-Datei (Image Index)': d['Image Index'].values,
 'Befunde (Finding Labels)': lab.values,
 'Befunde deutsch': lab.map(lambda x: '; '.join(de.de(t) or t for t in x.split('; '))).values,
 'Patient-ID': d['Patient ID'].values, 'Folgeaufnahme Nr. (Follow-up #)': d['Follow-up #'].values,
 'Alter (Jahre)': d['Patient Age'].values, 'Geschlecht (M/F)': d['Patient Sex'].values,
 'Aufnahmerichtung (PA = von hinten nach vorn, AP = von vorn nach hinten)': d['View Position'].values,
 'Bildgröße (Pixel B × H)': (d.iloc[:, 7].astype(str) + ' × ' + d.iloc[:, 8].astype(str)).values,
 'Befund eingezeichnet (Rahmen aus BBox_List_2017)': d['Image Index'].map(bbs).values,
 'Archiv': ['images_%s.tar.gz' % arch[f] for f in d['Image Index']],
 'Pfad im Datensatz': ['images_%s.tar.gz → images/%s' % (arch[f], f) for f in d['Image Index']],
 'Link zum Archiv (Box)': ['https://nihcc.app.box.com/v/ChestXray-NIHCC/file/%d' % ids[arch[f]] for f in d['Image Index']],
})
info = [
 ('Katalog-ID', 'B01'), ('Datenbank', 'NIH ChestX-ray14 (ChestX-ray8, NIH Clinical Center)'),
 ('Was ist das?', 'Röntgen-Thorax-Bilder (Brustkorb) von 30.805 Patienten mit bis zu 14 Befund-Labels je Bild, im PNG-Format (1024 × 1024 Pixel).'),
 ('Umfang laut Quelle', '112.120 Bilder, 30.805 Patienten; 984 eingezeichnete Befundrahmen auf 880 Bildern'),
 ('Lizenz', 'Keine Nutzungsbeschränkung (NIH Clinical Center). Für Klinik Trainer nutzbar: Ja.'),
 ('Zitieren', 'Wang X, Peng Y, Lu L, Lu Z, Bagheri M, Summers RM. ChestX-ray8: Hospital-scale Chest X-ray Database and Benchmarks… IEEE CVPR 2017. Quelle: NIH Clinical Center, https://nihcc.app.box.com/v/ChestXray-NIHCC'),
 ('Startseite / Download', 'https://nihcc.app.box.com/v/ChestXray-NIHCC'),
 ('So finde ich ein Bild', 'Blatt „Bilder“: Spalte „Befunde deutsch“ oder „Befunde (Finding Labels)“ filtern (z. B. enthält „Pneumonie“). Dann das Archiv aus Spalte „Archiv“ im Box-Ordner „images“ herunterladen und die Datei aus „Bild-Datei“ darin öffnen.'),
 ('Wichtiger Hinweis der Quelle', 'Die Labels wurden automatisch aus den Befundtexten gewonnen (Textauswertung) und sind teilweise falsch. Jedes Bild vor Nutzung selbst befunden.'),
 ('Archiv-Zuordnung', 'Die 12 Archive enthalten die Bilder in aufsteigenden Nummernbereichen (images_001: 00000001_000 bis 00001335_006 usw.). Geprüft: erstes Bild jedes Archivs liegt im erwarteten Bereich; images_001 vollständig geprüft (siehe Skript).'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'Data_Entry_2017_v2020.csv und BBox_List_2017.csv aus dem Box-Ordner (unverändert, nur Trennzeichen „|“ → „; “)'),
]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B01_NIH-ChestX-ray14.xlsx'), info,
  [dict(name='Bilder', df=B, url=['Link zum Archiv (Box)'], widths={'Befunde (Finding Labels)': 30, 'Befunde deutsch': 45, 'Pfad im Datensatz': 40, 'Link zum Archiv (Box)': 52, 'Befund eingezeichnet (Rahmen aus BBox_List_2017)': 30})])
kat.register('B01', [(k, int(v), 'Befunde (Finding Labels)', de.de(k)) for k, v in kat.label_counts(lab, '; ').items()])
