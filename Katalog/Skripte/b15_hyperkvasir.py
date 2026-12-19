"""HyperKvasir (Simula, OSF mh9sj, CC BY 4.0): Endoskopie-Bilder und -Videos aus Magen- und Darmspiegelungen."""
import kat, de, pandas as pd, os, json
D = os.path.join(kat.DL, 'hyperkvasir')
def walk(url, out):
    url += ('&' if '?' in url else '?') + 'page[size]=100'
    while url:
        d = kat.get(url).json()
        for f in d['data']:
            a = f['attributes']
            if a['kind'] == 'folder': walk(f['relationships']['files']['links']['related']['href'], out)
            else: out[a['name']] = (a['materialized_path'], f['links']['download'], a.get('size'))
        url = d['links'].get('next')
cache = f'{D}/osf_files.json'
if not os.path.exists(cache):
    root = kat.get('https://api.osf.io/v2/nodes/mh9sj/files/osfstorage/?page[size]=100').json()['data']
    files = {}
    for f in root:
        if f['attributes']['kind'] == 'folder' and f['attributes']['name'] != 'unlabeled-images':
            walk(f['relationships']['files']['links']['related']['href'], files)
    json.dump(files, open(cache, 'w'))
files = json.load(open(cache))
L = pd.read_csv(f'{D}/image-labels.csv')
p = lambda n: files.get(n + '.jpg', (None, None, None))
B = pd.DataFrame({'Bild-Datei': L['Video file'] + '.jpg', 'Organbereich (Organ)': L['Organ'], 'Befund (Finding)': L['Finding'],
 'Befund deutsch': L['Finding'].map(de.de), 'Kategorie (Classification)': L['Classification'], 'Kategorie deutsch': L['Classification'].map(de.de),
 'Pfad im Datensatz (OSF-Ordner)': [p(n)[0] for n in L['Video file']], 'Direkter Download (OSF)': [p(n)[1] for n in L['Video file']]})
V = pd.read_csv(f'{D}/video-labels.csv')
V = pd.DataFrame({'Video-Datei': V['Video file'] + '.avi', 'Organbereich (Organ)': V['Organ'], 'Befund 1 (Finding 1)': V['Finding 1'], 'Befund 1 deutsch': V['Finding 1'].map(de.de),
 'Kategorie 1': V['Classification 1'], 'Beschreibung laut Quelle (Detailed description)': V['Detailed description of finding'],
 'Befund 2 (Finding 2)': V['Finding 2'], 'Kategorie 2': V['Classification 2'],
 'Direkter Download (OSF)': [files.get(n + '.avi', (None, None))[1] for n in V['Video file']]})
bb = json.load(open(f'{D}/bounding-boxes.json'))
S = pd.DataFrame([{'Bild-Datei': k + '.jpg', 'Befund': 'polyp (Polyp)', 'Bildgröße (B × H)': f"{v['width']} × {v['height']}",
  'Rahmen um Polyp (xmin, ymin, xmax, ymax)': '; '.join(f"{b['xmin']}, {b['ymin']}, {b['xmax']}, {b['ymax']}" for b in v['bbox']),
  'Pfad im Datensatz (OSF-Ordner)': '/segmented-images/images/' + k + '.jpg', 'Maske (Umriss)': '/segmented-images/masks/' + k + '.jpg'} for k, v in bb.items()])
info = [('Katalog-ID', 'B15'), ('Datenbank', 'HyperKvasir (Simula Research Laboratory / Bærum Hospital, Norwegen)'),
 ('Was ist das?', 'Bilder und Videos aus Magenspiegelungen (Gastroskopie) und Darmspiegelungen (Koloskopie). 10.662 Bilder sind von Ärzten einem Befund zugeordnet (23 Klassen), dazu 374 Videos mit Befund, 1.000 Polypen-Bilder mit eingezeichnetem Umriss und 99.417 Bilder ohne Befund-Label.'),
 ('Umfang laut Quelle', f'110.079 Bilder und 374 Videos; in diesem Katalog: {len(B):,} Bilder mit Befund, {len(V)} Videos, {len(S):,} segmentierte Polypen'.replace(',', '.')),
 ('Ohne Befund-Label (nicht einzeln gelistet)', '99.417 Bilder im OSF-Ordner „unlabeled-images“ (keine Angaben zum Inhalt): https://osf.io/mh9sj/files/osfstorage'),
 ('Lizenz', 'CC BY 4.0 → nutzbar: Ja'),
 ('Zitieren', 'Borgli H, Thambawita V, Smedsrud PH, et al. HyperKvasir, a comprehensive multi-class image and video dataset for gastrointestinal endoscopy. Scientific Data 7, 283 (2020). https://doi.org/10.1038/s41597-020-00622-y'),
 ('Startseite / Download', 'https://osf.io/mh9sj/ (Alternative: https://datasets.simula.no/hyper-kvasir/)'),
 ('So finde ich ein Bild', 'Spalte „Befund deutsch“ filtern und „Direkter Download (OSF)“ öffnen – jedes Bild einzeln abrufbar.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'image-labels.csv, video-labels.csv, bounding-boxes.json und Dateiliste über die OSF-Programmierschnittstelle')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B15_HyperKvasir-Endoskopie.xlsx'), info, [
 dict(name='Bilder mit Befund', df=B, url=['Direkter Download (OSF)'], widths={'Bild-Datei': 42, 'Befund deutsch': 45, 'Pfad im Datensatz (OSF-Ordner)': 70, 'Direkter Download (OSF)': 50}),
 dict(name='Videos', df=V, url=['Direkter Download (OSF)'], widths={'Video-Datei': 42, 'Beschreibung laut Quelle (Detailed description)': 50, 'Direkter Download (OSF)': 50}),
 dict(name='Polypen segmentiert', df=S, widths={'Pfad im Datensatz (OSF-Ordner)': 55, 'Maske (Umriss)': 50})])
kat.register('B15', [(k, int(v), 'Befund (Finding)', de.de(k)) for k, v in L['Finding'].value_counts().items()] +
  [(k + ' (Video)', int(v), 'Videos: Befund 1', de.de(k)) for k, v in V['Befund 1 (Finding 1)'].value_counts().items()])
print('ohne Link:', B['Direkter Download (OSF)'].isna().sum(), V['Direkter Download (OSF)'].isna().sum())
