"""OpenNeuro (öffentliche Hirn-Datensätze: MRT, fMRT, EEG, MEG, PET): eine Zeile pro Datensatz, gelesen aus dem öffentlichen AWS-Bucket."""
import kat, pandas as pd, os, re, json, io, collections
from concurrent.futures import ThreadPoolExecutor
B3 = 'https://s3.amazonaws.com/openneuro.org/'; D = os.path.join(kat.DL, 'openneuro'); os.makedirs(D, exist_ok=True)
def ls(prefix, delim=True):
    keys, pres, tok = [], [], None
    while True:
        u = B3 + '?list-type=2&prefix=' + prefix + ('&delimiter=/' if delim else '') + ('&continuation-token=' + requests.utils.quote(tok) if tok else '')
        x = kat.get(u).text
        keys += re.findall(r'<Key>([^<]+)</Key>', x); pres += re.findall(r'<Prefix>([^<]+)</Prefix>', x)[1:] if prefix else re.findall(r'<Prefix>([^<]+)</Prefix>', x)
        m = re.search(r'<NextContinuationToken>([^<]+)<', x)
        if not m: return keys, pres
        tok = m.group(1)
import requests
_, ds = ls('')
ds = sorted(p.strip('/') for p in ds if re.match(r'ds\d+/', p))
def one(d):
    c = f'{D}/{d}.json'
    if os.path.exists(c): return json.load(open(c))
    keys, pres = ls(d + '/')
    subs = [p for p in pres if '/sub-' in p]
    r = {'id': d, 'n_sub': len(subs), 'files': [k.split('/')[-1] for k in keys]}
    try: r['desc'] = kat.get(B3 + d + '/dataset_description.json').json()
    except Exception: r['desc'] = {}
    mods = set()
    if subs:
        k2, p2 = ls(subs[0])
        for p in p2:
            last = p.rstrip('/').split('/')[-1]
            if last.startswith('ses-'):
                _, p3 = ls(p); mods |= {q.rstrip('/').split('/')[-1] for q in p3}
            else: mods.add(last)
    r['mods'] = sorted(mods)
    if 'participants.tsv' in r['files']:
        try:
            t = pd.read_csv(io.StringIO(kat.get(B3 + d + '/participants.tsv').text), sep='\t')
            r['pcols'] = [c for c in t.columns if c != 'participant_id']
            r['groups'] = {c: t[c].astype(str).value_counts().head(6).to_dict() for c in t.columns if c.lower() in ('group', 'diagnosis', 'dx', 'condition', 'disease', 'patient', 'status', 'clinical_group')}
        except Exception: pass
    json.dump(r, open(c, 'w')); return r
with ThreadPoolExecutor(16) as ex: R = list(ex.map(one, ds))
MOD = {'anat': 'MRT (Anatomie)', 'func': 'fMRT (funktionell)', 'dwi': 'Diffusions-MRT', 'fmap': 'Feldkarten', 'eeg': 'EEG', 'meg': 'MEG', 'ieeg': 'intrakranielles EEG', 'pet': 'PET', 'beh': 'Verhalten', 'perf': 'Perfusions-MRT', 'micr': 'Mikroskopie', 'nirs': 'NIRS', 'motion': 'Bewegung'}
rows = []
for r in R:
    d = r.get('desc') or {}
    au = d.get('Authors'); au = '; '.join(au[:6]) + (' u. a.' if len(au) > 6 else '') if isinstance(au, list) else au
    rows.append({'Datensatz-ID': r['id'], 'Name laut Quelle': d.get('Name'), 'Lizenz (License)': d.get('License'), 'Für Klinik Trainer nutzbar': kat.nutzbar(d.get('License')),
      'Anzahl Personen (sub-Ordner)': r['n_sub'], 'Messarten (BIDS-Ordner)': '; '.join(MOD.get(m, m) for m in r['mods']),
      'Gruppen/Diagnosen laut participants.tsv': '; '.join(f"{k}: " + ', '.join(f'{a} ({b})' for a, b in v.items()) for k, v in (r.get('groups') or {}).items()) or None,
      'Spalten in participants.tsv': ', '.join(r.get('pcols', [])) or None, 'Autoren': au, 'DOI': d.get('DatasetDOI'),
      'Webseite': f"https://openneuro.org/datasets/{r['id']}", 'Download ohne Anmeldung (AWS)': f"s3://openneuro.org/{r['id']}/"})
B = pd.DataFrame(rows)
info = [('Katalog-ID', 'B26'), ('Datenbank', 'OpenNeuro (offene Plattform für Hirn-Datensätze, Stanford/Poldrack Lab)'),
 ('Was ist das?', 'Öffentliche Datensätze im BIDS-Format: Gehirn-MRT, funktionelle MRT (fMRT), Diffusions-MRT, EEG, MEG, PET. Meist gesunde Probanden, teils Patientengruppen (z. B. Schlaganfall, Epilepsie, Parkinson, Tumor). Gesichter sind aus den MRT-Bildern entfernt.'),
 ('Umfang in diesem Katalog', f'{len(B):,} Datensätze mit zusammen {int(B["Anzahl Personen (sub-Ordner)"].sum()):,} Personen'.replace(',', '.')),
 ('Lizenz', 'Je Datensatz (Spalte „Lizenz“); Standard ist CC0. Nur „Ja“ verwenden.'),
 ('Zitieren', 'Datensatz mit DOI zitieren + Markiewicz CJ, et al. The OpenNeuro resource for sharing of neuroscience data. eLife 2021;10:e71774.'),
 ('Startseite', 'https://openneuro.org/'), ('So finde ich Daten', 'Spalten „Name“ und „Gruppen/Diagnosen“ filtern (englisch, z. B. „stroke“, „epilepsy“), dann „Webseite“ öffnen. Download: openneuro-cli oder „aws s3 sync --no-sign-request s3://openneuro.org/dsXXXXXX/ ordner/“.'),
 ('Hinweis', 'Messarten wurden aus der Ordnerstruktur der ersten Person gelesen. Gruppen nur, wenn participants.tsv eine Spalte wie group/diagnosis/condition hat (je Spalte die häufigsten 6 Werte).'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'dataset_description.json, participants.tsv und Ordnerliste im AWS-Bucket openneuro.org')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B26_OpenNeuro-Hirn-Datensaetze.xlsx'), info, [dict(name='Datensätze', df=B, url=['Webseite'],
  widths={'Name laut Quelle': 55, 'Messarten (BIDS-Ordner)': 35, 'Gruppen/Diagnosen laut participants.tsv': 50, 'Spalten in participants.tsv': 40, 'Autoren': 40, 'Webseite': 42})])
kat.register('B26', [(m, int(B['Messarten (BIDS-Ordner)'].fillna('').str.contains(m, regex=False).sum()), 'Messarten (Anzahl Datensätze)', None) for m in MOD.values()])
