"""Weitere frei lizenzierte medizinische Bild-/Fall-Datensätze automatisch finden (Zenodo, figshare, Mendeley Data):
nur Metadaten der Repositorien (Titel, Lizenz, Größe, Schlagwörter, Link), ungeprüft."""
import kat, pandas as pd, os, re, json, html, time
from concurrent.futures import ThreadPoolExecutor
D = os.path.join(kat.DL, 'discovery'); os.makedirs(D, exist_ok=True)
Q = ['chest x-ray dataset', 'chest radiograph dataset', 'computed tomography dataset', 'CT scans dataset annotated', 'MRI dataset brain', 'MRI dataset segmentation',
     'ultrasound images dataset', 'echocardiography dataset', 'fetal ultrasound dataset', 'breast ultrasound dataset', 'mammography dataset', 'histopathology images dataset',
     'whole slide images dataset', 'cytology images dataset', 'blood smear images dataset', 'bone marrow cell images', 'malaria microscopy dataset', 'dermoscopy images dataset',
     'skin lesion images dataset', 'clinical photographs dataset', 'fundus images dataset', 'retina OCT dataset', 'endoscopy images dataset', 'colonoscopy polyp dataset',
     'capsule endoscopy dataset', 'dental radiographs dataset', 'panoramic radiograph dataset', 'fracture radiographs dataset', 'knee radiograph dataset', 'spine CT dataset',
     'pediatric radiograph dataset', 'ECG dataset 12-lead', 'EEG dataset patients', 'heart sound dataset', 'lung sound dataset', 'surgical video dataset', 'otoscopy images dataset',
     'thyroid ultrasound dataset', 'liver CT dataset', 'kidney CT dataset', 'stroke MRI dataset', 'brain tumor MRI dataset', 'COVID-19 CT dataset', 'tuberculosis chest x-ray',
     'pneumonia chest x-ray dataset', 'medical image segmentation dataset', 'radiology report dataset', 'clinical case reports dataset', 'patient case descriptions dataset', 'cervical cytology dataset']
rows = {}
def zget(params):
    import requests as rq
    for i in range(12):
        c = os.path.join(D, 'zen_' + re.sub(r'\W', '_', params['q']) + f"_{params['page']}.json")
        if os.path.exists(c): return json.load(open(c))
        r = rq.get('https://zenodo.org/api/records', params=params, headers={'User-Agent': 'Mozilla/5.0 (catalog script)'}, timeout=120)
        if r.status_code == 429: time.sleep(int(r.headers.get('retry-after', 60)) + 5); continue
        time.sleep(2.5)
        if r.status_code == 200: json.dump(r.json(), open(c, 'w')); return r.json()
    return {}
def zen(q):
    out = []
    for page in (1, 2, 3, 4):   # ohne Anmeldung höchstens 25 Treffer je Seite
        j = zget({'q': q, 'type': 'dataset', 'size': 25, 'page': page, 'sort': 'bestmatch'})
        out += j.get('hits', {}).get('hits', [])
        if len(j.get('hits', {}).get('hits', [])) < 25: break
    return q, out
res = [zen(q) for q in Q]
for q, hits in res:
    for h in hits:
        m = h['metadata']; lic = (m.get('license') or {}).get('id', '')
        key = 'zenodo:' + str(h['id'])
        if key in rows: rows[key]['Gefunden mit Suchbegriff'] += '; ' + q; continue
        rows[key] = {'Repositorium': 'Zenodo', 'Titel': m.get('title'), 'Lizenz': lic, 'Für Klinik Trainer nutzbar': kat.nutzbar(lic.replace('cc-', 'CC ').replace('-4.0', '').replace('-3.0', '').upper().replace('CC ZERO', 'CC0').replace('CC0 1.0', 'CC0')),
          'Veröffentlicht': m.get('publication_date'), 'Dateien': len(h.get('files', [])), 'Größe (GB)': round(sum(f.get('size', 0) for f in h.get('files', [])) / 1e9, 2),
          'Schlagwörter': '; '.join(m.get('keywords', []) or []), 'Beschreibung (Anfang)': kat.anfang(html.unescape(re.sub(r'<[^>]+>', ' ', m.get('description') or '')), 300),
          'Autoren': '; '.join(c.get('name', '') for c in (m.get('creators') or [])[:4]), 'DOI': h.get('doi'), 'Link': h.get('links', {}).get('self_html') or f"https://zenodo.org/records/{h['id']}",
          'Gefunden mit Suchbegriff': q}
def fig(q):
    r = kat.S.post('https://api.figshare.com/v2/articles/search', json={'search_for': q, 'item_type': 3, 'page_size': 100}, timeout=120)
    return q, (r.json() if r.status_code == 200 else [])
with ThreadPoolExecutor(3) as ex: res = list(ex.map(fig, Q))
fids = {}
for q, hits in res:
    for h in hits: fids.setdefault(h['id'], []).append(q)
def fdet(i):
    c = f'{D}/fig_{i}.json'
    if os.path.exists(c): return json.load(open(c))
    try: d = kat.get(f'https://api.figshare.com/v2/articles/{i}').json()
    except Exception: return None
    json.dump(d, open(c, 'w')); return d
with ThreadPoolExecutor(6) as ex: dets = list(ex.map(fdet, list(fids)))
for d in dets:
    if not d or 'id' not in d: continue
    lic = (d.get('license') or {}).get('name') or ''
    rows['figshare:' + str(d['id'])] = {'Repositorium': 'figshare', 'Titel': d.get('title'), 'Lizenz': lic, 'Für Klinik Trainer nutzbar': kat.nutzbar(lic),
      'Veröffentlicht': (d.get('published_date') or '')[:10], 'Dateien': len(d.get('files', [])), 'Größe (GB)': round(sum(f.get('size', 0) for f in d.get('files', [])) / 1e9, 2),
      'Schlagwörter': '; '.join(d.get('tags', []) or []), 'Beschreibung (Anfang)': kat.anfang(html.unescape(re.sub(r'<[^>]+>', ' ', d.get('description') or '')), 300),
      'Autoren': '; '.join(a.get('full_name', '') for a in (d.get('authors') or [])[:4]), 'DOI': d.get('doi'), 'Link': d.get('url_public_html'), 'Gefunden mit Suchbegriff': '; '.join(fids[d['id']])}
B = pd.DataFrame(rows.values())
B = B[B['Für Klinik Trainer nutzbar'].str.startswith('Ja')].sort_values(['Repositorium', 'Titel'])
info = [('Katalog-ID', 'B40'), ('Was ist das?', 'Automatisch gefundene weitere Datensätze mit freier Lizenz (CC0, CC BY, CC BY-SA, CC BY-ND u. a.) auf Zenodo und figshare, über die Suchfunktionen der Repositorien mit medizinischen Suchbegriffen (Spalte „Gefunden mit Suchbegriff“).'),
 ('Umfang', f'{len(B):,} Datensätze (nur kommerziell nutzbare Lizenzen; NC und ohne Lizenz weggelassen)'.replace(',', '.')),
 ('Wichtig', 'UNGEPRÜFT: Treffer können auch Nicht-Bilddaten, Modelle oder fachfremde Daten sein. Lizenz und Inhalt vor Nutzung auf der Seite prüfen. Nur Metadaten der Repositorien, nichts analysiert.'),
 ('Hinweis Mendeley', 'Mendeley Data hat keine öffentlich nutzbare Suchschnittstelle; dort direkt im Browser suchen: https://data.mendeley.com/'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'Zenodo-API (records, 4 × 25 Treffer je Suchbegriff), figshare-API (articles/search + Details, 100 Treffer je Suchbegriff)')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B40_Weitere-Datensaetze-automatisch-gefunden.xlsx'), info, [dict(name='Datensätze', df=B, url=['Link'],
  widths={'Titel': 60, 'Schlagwörter': 40, 'Beschreibung (Anfang)': 70, 'Autoren': 35, 'Link': 45, 'Gefunden mit Suchbegriff': 40})])
print(B['Repositorium'].value_counts().to_dict())
