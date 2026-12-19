"""Medical Segmentation Decathlon (CC BY-SA 4.0): 10 Aufgaben CT/MRT. Liest dataset.json aus den .tar-Dateien
per HTTP-Range (Tar-Kopfzeilen nacheinander), ohne die Archive herunterzuladen."""
import kat, pandas as pd, os, json, re
from concurrent.futures import ThreadPoolExecutor
U = 'https://msd-for-monai.s3-us-west-2.amazonaws.com/'
TASKS = ['Task01_BrainTumour', 'Task02_Heart', 'Task03_Liver', 'Task04_Hippocampus', 'Task05_Prostate', 'Task06_Lung',
         'Task07_Pancreas', 'Task08_HepaticVessel', 'Task09_Spleen', 'Task10_Colon']
def find_json(task):
    cache = os.path.join(kat.DL, 'msd', task + '.json')
    if os.path.exists(cache): return json.load(open(cache))
    url, off, longname = U + task + '.tar', 0, None
    for _ in range(5000):
        h = kat._rng(url, off, off + 511)
        if not h.strip(b'\0'): break
        name = h[0:100].split(b'\0')[0].decode('utf-8', 'replace'); typ = h[156:157]
        pre = h[345:500].split(b'\0')[0].decode() if h[257:262] == b'ustar' else ''
        size = int(h[124:136].split(b'\0')[0].strip() or b'0', 8); data_off = off + 512
        if typ in (b'L', b'x'):
            data = kat._rng(url, data_off, data_off + size - 1)
            if typ == b'L': longname = data.split(b'\0')[0].decode()
            else:
                m = re.search(rb'\d+ path=([^\n]+)\n', data); longname = m.group(1).decode() if m else None
        else:
            full = longname or ((pre + '/' if pre else '') + name); longname = None
            if full.endswith('dataset.json') and '/._' not in full:
                d = json.loads(kat._rng(url, data_off, data_off + size - 1))
                os.makedirs(os.path.dirname(cache), exist_ok=True); json.dump(d, open(cache, 'w')); return d
        off = data_off + ((size + 511) // 512) * 512
    raise RuntimeError('dataset.json nicht gefunden: ' + task)
with ThreadPoolExecutor(10) as ex: J = dict(zip(TASKS, ex.map(find_json, TASKS)))
DE = {'Task01_BrainTumour': 'Hirntumor (Gliom)', 'Task02_Heart': 'Herz (linker Vorhof)', 'Task03_Liver': 'Leber und Lebertumor', 'Task04_Hippocampus': 'Hippocampus (Gedächtnisregion im Gehirn)',
      'Task05_Prostate': 'Prostata (Übergangs- und periphere Zone)', 'Task06_Lung': 'Lungentumor', 'Task07_Pancreas': 'Bauchspeicheldrüse und Pankreastumor',
      'Task08_HepaticVessel': 'Lebergefäße und Lebertumor', 'Task09_Spleen': 'Milz', 'Task10_Colon': 'Dickdarmkrebs (Kolonkarzinom)'}
rows, task_rows = [], []
for t, d in J.items():
    mod = '; '.join(f'{k}: {v}' for k, v in d.get('modality', {}).items()); lab = '; '.join(f'{k}: {v}' for k, v in d.get('labels', {}).items())
    task_rows.append({'Aufgabe': t, 'Thema deutsch': DE[t], 'Name laut Quelle': d.get('name'), 'Beschreibung laut Quelle': d.get('description'),
        'Bildgebung (modality)': mod, 'Beschriftete Strukturen (labels)': lab, 'Trainingsfälle (mit Segmentierung)': d.get('numTraining'),
        'Testfälle (ohne Segmentierung)': d.get('numTest'), 'Lizenz (licence)': d.get('licence'), 'Referenz': d.get('reference'), 'Veröffentlicht': d.get('release'),
        'Archiv': t + '.tar', 'Direkter Download': U + t + '.tar'})
    for e in d.get('training', []):
        rows.append({'Fall (Datei)': e['image'].split('/')[-1], 'Aufgabe': t, 'Thema deutsch': DE[t], 'Teil': 'Training (mit Segmentierung)',
            'Bildgebung': mod, 'Beschriftete Strukturen': lab, 'Pfad Bild': f"{t}.tar → {t}/{e['image'].lstrip('./')}", 'Pfad Segmentierung': f"{t}.tar → {t}/{e['label'].lstrip('./')}"})
    for e in d.get('test', []):
        e = e if isinstance(e, str) else e.get('image')
        rows.append({'Fall (Datei)': e.split('/')[-1], 'Aufgabe': t, 'Thema deutsch': DE[t], 'Teil': 'Test (ohne Segmentierung)',
            'Bildgebung': mod, 'Beschriftete Strukturen': lab, 'Pfad Bild': f"{t}.tar → {t}/{e.lstrip('./')}", 'Pfad Segmentierung': None})
info = [('Katalog-ID', 'B04'), ('Datenbank', 'Medical Segmentation Decathlon (MSD)'),
 ('Was ist das?', '10 Teildatensätze mit 3D-CT- und MRT-Untersuchungen, in denen Organe oder Tumoren Schicht für Schicht eingezeichnet sind (Segmentierung). Format NIfTI (.nii.gz).'),
 ('Umfang laut Quelle', f'{len(rows):,} Untersuchungen in 10 Aufgaben'.replace(',', '.')),
 ('Lizenz', 'CC BY-SA 4.0 (Angabe „licence“ in jeder dataset.json) → nutzbar: Ja. Share-Alike: bearbeitete Bilder (z. B. mit Pfeilen) wieder unter CC BY-SA 4.0 weitergeben.'),
 ('Zitieren', 'Antonelli M, Reinke A, Bakas S, et al. The Medical Segmentation Decathlon. Nature Communications 13, 4128 (2022); Simpson AL, et al. arXiv:1902.09063 (2019).'),
 ('Startseite / Download', 'http://medicaldecathlon.com/ (Download-Spiegel ohne Anmeldung: https://msd-for-monai.s3-us-west-2.amazonaws.com/)'),
 ('So finde ich ein Bild', 'Blatt „Aufgaben“ zeigt, was jede Aufgabe enthält; Blatt „Fälle“ listet jede Untersuchung mit Pfad im .tar-Archiv.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'dataset.json aus jedem Task-Archiv (per Range-Abruf gelesen)')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B04_Medical-Segmentation-Decathlon-CT-MRT.xlsx'), info, [
 dict(name='Aufgaben', df=pd.DataFrame(task_rows), url=['Direkter Download'], widths={'Beschreibung laut Quelle': 50, 'Beschriftete Strukturen (labels)': 40, 'Referenz': 40, 'Direkter Download': 60}),
 dict(name='Fälle', df=pd.DataFrame(rows), widths={'Bildgebung': 30, 'Beschriftete Strukturen': 40, 'Pfad Bild': 60, 'Pfad Segmentierung': 60})])
kat.register('B04', [(r['Name laut Quelle'] or r['Aufgabe'], int((r['Trainingsfälle (mit Segmentierung)'] or 0) + (r['Testfälle (ohne Segmentierung)'] or 0)), 'Aufgabe', r['Thema deutsch']) for r in task_rows])
