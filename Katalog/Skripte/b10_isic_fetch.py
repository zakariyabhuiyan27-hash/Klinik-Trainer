"""ISIC Archive: Metadaten aller Bilder mit Lizenz CC-0 oder CC-BY über die offizielle API holen (Zwischenablage JSONL)."""
import kat, json, os, sys
from concurrent.futures import ThreadPoolExecutor
D = os.path.join(kat.DL, 'isic'); os.makedirs(D, exist_ok=True)
def fetch(lic):
    out = f'{D}/{lic}.jsonl'
    if os.path.exists(out + '.done'): return lic
    url = 'https://api.isic-archive.com/api/v2/images/search/?limit=100&query=copyright_license%3A' + lic
    n = 0
    with open(out, 'w') as f:
        while url:
            j = kat.get(url, timeout=120).json()
            for x in j['results']:
                fl = x.pop('files', {}) or {}; x['url_full'] = (fl.get('full') or {}).get('url'); f.write(json.dumps(x) + '\n'); n += 1
            url = j.get('next')
    open(out + '.done', 'w').write(str(n)); return lic
with ThreadPoolExecutor(2) as ex: print(list(ex.map(fetch, ['CC-0', 'CC-BY'])))
