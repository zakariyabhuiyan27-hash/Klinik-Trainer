"""PhysioNet: alle frei zugänglichen Datenbanken im AWS-Spiegel physionet-open (eine Zeile pro Datenbank, neueste Version, Lizenz aus LICENSE.txt)."""
import kat, pandas as pd, os, re, json
from concurrent.futures import ThreadPoolExecutor
S3 = 'https://physionet-open.s3.amazonaws.com/'; D = os.path.join(kat.DL, 'physionet'); dbs = json.load(open(f'{D}/dbs.json'))
def ls(prefix):
    x = kat.get(S3 + '?list-type=2&delimiter=/&max-keys=1000&prefix=' + prefix).text
    return re.findall(r'<Key>([^<]+)</Key>', x), re.findall(r'<Size>(\d+)</Size>', x), re.findall(r'<Prefix>([^<]+)</Prefix>', x)[1:], '<IsTruncated>true' in x
def vkey(v):
    return [int(p) if p.isdigit() else p for p in re.split(r'[.\-]', v)]
def one(db):
    _, _, vers, _ = ls(db + '/')
    vers = sorted([v.rstrip('/').split('/')[-1] for v in vers], key=vkey)
    if not vers: return None
    v = vers[-1]; keys, sizes, subs, trunc = ls(f'{db}/{v}/')
    names = [k.split('/')[-1] for k in keys]
    lic = None
    for cand in ['LICENSE.txt', 'LICENSE', 'license.txt']:
        if cand in names:
            t = kat.get(f'{S3}{db}/{v}/{cand}').text.strip().splitlines(); lic = next((l.strip() for l in t if l.strip()), None); break
    return {'Datenbank (Kurzname)': db, 'Neueste Version': v, 'Alle Versionen': ', '.join(vers), 'Lizenz (erste Zeile von LICENSE.txt)': lic,
            'Für Klinik Trainer nutzbar': kat.nutzbar(lic) if lic else 'Unklar (Lizenz auf der Webseite prüfen)',
            'Dateien in der obersten Ebene': ', '.join(names[:25]) + (' …' if len(names) > 25 or trunc else ''), 'Unterordner (Anzahl)': len(subs),
            'Webseite (Titel, Beschreibung)': f'https://physionet.org/content/{db}/{v}/', 'Download ohne Anmeldung (AWS)': f'{S3}{db}/{v}/'}
with ThreadPoolExecutor(12) as ex: R = [r for r in ex.map(one, dbs) if r]
B = pd.DataFrame(R)
info = [('Katalog-ID', 'B28'), ('Datenbank', 'PhysioNet – frei zugängliche Datenbanken (Open Access) im AWS-Spiegel'),
 ('Was ist das?', 'Biosignale und klinische Daten: EKG, EEG, Blutdruck- und Atemkurven, Schlaflabor, Herztöne, Intensivdaten. Hier nur die frei zugänglichen Datenbanken (ohne Anmeldung); Datenbanken mit Zugangsbeschränkung (z. B. MIMIC) fehlen bewusst.'),
 ('Umfang in diesem Katalog', f'{len(B)} Datenbanken'), ('Lizenz', 'Je Datenbank (Spalte „Lizenz“). Steht keine LICENSE.txt im Spiegel, Lizenz auf der Webseite prüfen. Häufig: ODC-BY 1.0, CC BY 4.0, ODbL.'),
 ('Zitieren', 'Datenbank laut ihrer Webseite + Goldberger AL, et al. PhysioBank, PhysioToolkit, and PhysioNet. Circulation 2000;101(23):e215–e220.'),
 ('Startseite', 'https://physionet.org/about/database/'), ('Einzelkataloge', 'PTB-XL (B16), MIT-BIH (B17), CirCor (B18), CHB-MIT (B19) sind einzeln mit jeder Aufnahme katalogisiert.'),
 ('Hinweis', 'Titel und Beschreibung stehen auf der Webseite (Spalte „Webseite“), da diese von hier aus nicht abrufbar war; der Kurzname ist meist selbsterklärend.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'Ordnerliste und LICENSE.txt im AWS-Bucket physionet-open')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B28_PhysioNet-offene-Datenbanken.xlsx'), info, [dict(name='Datenbanken', df=B.sort_values('Datenbank (Kurzname)'),
  url=['Webseite (Titel, Beschreibung)', 'Download ohne Anmeldung (AWS)'], widths={'Datenbank (Kurzname)': 30, 'Lizenz (erste Zeile von LICENSE.txt)': 45, 'Dateien in der obersten Ebene': 50,
  'Webseite (Titel, Beschreibung)': 55, 'Download ohne Anmeldung (AWS)': 60})])
print(B['Für Klinik Trainer nutzbar'].value_counts().to_dict())
